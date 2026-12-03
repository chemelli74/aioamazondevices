# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Sensor module for Amazon devices."""

import math
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPMethod
from typing import Any

from aioamazondevices.const.devices import SPEAKER_GROUP_FAMILY
from aioamazondevices.const.http import REQUEST_AGENT, URI_NEXUS_GRAPHQL
from aioamazondevices.const.queries import QUERY_POLLED_SENSOR_STATE
from aioamazondevices.const.sensors import (
    POLLED_SENSOR_FEATURES,
    TEMPERATURE_CALIBRATION_VALUE,
)
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.implementation.feature_property_definitions import (
    FeaturePropertyDefinition,
    resolve_feature_property_definition,
)
from aioamazondevices.security import ALEXA_HOSTS, validate_https_url
from aioamazondevices.structures import AmazonDevice, AmazonDeviceSensor
from aioamazondevices.utils import (
    _LOGGER,
    check_and_log_graphql_errors,
    validate_graphql_endpoint_shape,
)

# How Amazon identifies a sensor: (endpoint ID, feature, instance, property)
type SensorId = tuple[str, str, str, str]


@dataclass(frozen=True)
class _TrackedSensor:
    """A sensor we track, resolved once per sync.

    Holds the resolved definition so we don't need to reprocess
    the sensor templates when applying an update.
    """

    serial_number: str
    feature_name: str
    definition: FeaturePropertyDefinition


@dataclass(frozen=True)
class SensorValue:
    """A parsed value of a tracked sensor, not yet stored."""

    serial_number: str
    sensor: AmazonDeviceSensor


def _parse_sample_timestamp(raw_timestamp: object) -> datetime | None:
    """Parse sample timestamps without exposing their contents."""
    if raw_timestamp is None or raw_timestamp == "":
        return None
    if not isinstance(raw_timestamp, str):
        _LOGGER.warning("Sensor has an unparsable timeOfSample")
        return None
    try:
        timestamp = datetime.fromisoformat(raw_timestamp)
    except ValueError:
        _LOGGER.warning("Sensor has an unparsable timeOfSample")
        return None
    # Treat zone-less samples as UTC to keep comparisons with zoned samples safe.
    return timestamp.replace(tzinfo=UTC) if timestamp.tzinfo is None else timestamp


def _iter_endpoint_properties(
    endpoint: dict[str, Any],
) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """Yield only well-formed feature and property identifiers."""
    features = endpoint.get("features")
    if not isinstance(features, list):
        return
    for feature in features:
        if not isinstance(feature, dict):
            continue
        feature_name = feature.get("name")
        instance = feature.get("instance")
        properties = feature.get("properties")
        if not (
            isinstance(feature_name, str)
            and feature_name.strip()
            and (instance is None or isinstance(instance, str))
            and isinstance(properties, list)
        ):
            continue
        for feature_property in properties:
            if not isinstance(feature_property, dict):
                continue
            name = feature_property.get("name")
            if isinstance(name, str) and name.strip():
                yield feature_name, instance or "", feature_property


def _valid_sensor_value(value: object, property_name: str) -> bool:
    """Accept scalar values and the two existing structured value types."""
    if property_name in {"color", "allowedTemperatureRange"}:
        return isinstance(value, dict) and bool(value)
    if property_name in {
        "temperature",
        "illuminance",
        "rangeValue",
        "brightness",
        "targetSetpoint",
        "upperSetpoint",
        "lowerSetpoint",
    }:
        if isinstance(value, bool):
            return False
        if isinstance(value, float):
            return math.isfinite(value)
        return isinstance(value, int)
    return isinstance(value, str) and bool(value)


def _parse_property(
    feature_property: dict[str, Any],
    *,
    feature_name: str,
    instance: str,
    definition: FeaturePropertyDefinition,
) -> AmazonDeviceSensor | None:
    """Parse a single GraphQL property into a sensor, None if it cannot be used."""
    property_name: str = feature_property.get("name") or ""
    template = definition.template
    value: str | int | float | None = None
    scale: str | None = None
    time_of_sample = _parse_sample_timestamp(feature_property.get("timeOfSample"))

    # "error" can be None, missing, or a dict. Preserve typed remote error
    # metadata for consumers, but never include it in diagnostics.
    api_error = feature_property.get("error")
    if api_error is not None and not isinstance(api_error, dict):
        _LOGGER.warning("Sensor ignored due to malformed error metadata")
        return None
    error_type = None
    error_msg = None
    if not api_error:
        try:
            value_raw = feature_property[template["value_key"]]
            if value_raw is None or value_raw in ("", {}):
                _LOGGER.warning("Sensor ignored due to empty value")
                return None
            scale = (
                value_raw[scale_template]
                if (scale_template := template.get("value_scale_key"))
                else None
            )
            value = (
                value_raw[subkey_template]
                if (subkey_template := template.get("value_subkey"))
                else value_raw
            )
        except (KeyError, TypeError, ValueError):
            _LOGGER.warning("Sensor ignored due to errors in feature")
            return None
        if not _valid_sensor_value(value, property_name) or (
            scale is not None and not isinstance(scale, str)
        ):
            _LOGGER.warning("Sensor ignored due to invalid value or scale")
            return None
    else:
        raw_type = api_error.get("type")
        raw_message = api_error.get("message")
        error_type = raw_type if isinstance(raw_type, str) else None
        error_msg = raw_message if isinstance(raw_message, str) else None
        _LOGGER.debug("Error reported for sensor")

    if temperature_error := (
        feature_name == "temperatureSensor"
        and isinstance(value, int | float)
        and value <= TEMPERATURE_CALIBRATION_VALUE
    ):
        # Amazon placeholder for "no reading yet", not a measurement
        error_type = "INVALID_TEMPERATURE"
        error_msg = f"{value} {scale} is invalid."
        _LOGGER.debug("Invalid temperature calibration value")

    # an override without a scale keeps the one read from the value
    if definition.override is not None:
        scale = definition.override.get("scale", scale)

    return AmazonDeviceSensor(
        definition.key,
        value,
        bool(api_error) or temperature_error,
        error_type,
        error_msg,
        scale,
        feature_name=feature_name,
        property_name=property_name,
        instance=instance,
        time_of_sample=time_of_sample,
    )


def _tracked_sensors(device: AmazonDevice) -> Iterator[tuple[SensorId, _TrackedSensor]]:
    """Yield (sensor ID, tracked sensor) for each supported feature property.

    Support comes from the device features, not from the current values, so a
    sensor without a value or with a NOT_FOUND error is still tracked.
    """
    for feature_name, instances in device.features.items():
        for instance, feature in instances.items():
            for property_name in feature.sensor_keys:
                if (
                    definition := resolve_feature_property_definition(
                        device.device_type, feature_name, instance, property_name
                    )
                ) is None:
                    continue
                sensor_id: SensorId = (
                    device.endpoint_id or "",
                    feature_name,
                    instance,
                    property_name,
                )
                yield (
                    sensor_id,
                    _TrackedSensor(device.serial_number, feature_name, definition),
                )


def _parse_tracked_values(
    endpoint_id: str,
    endpoint_state: dict[str, Any],
    tracked_sensors: dict[SensorId, _TrackedSensor],
) -> list[SensorValue]:
    """Parse the values of tracked sensors from an endpoint state."""
    sensor_values: list[SensorValue] = []
    for feature_name, instance, feature_property in _iter_endpoint_properties(
        endpoint_state
    ):
        sensor_id: SensorId = (
            endpoint_id,
            feature_name,
            instance,
            feature_property.get("name") or "",
        )
        if (tracked := tracked_sensors.get(sensor_id)) is None:
            continue
        if (
            sensor := _parse_property(
                feature_property,
                feature_name=feature_name,
                instance=instance,
                definition=tracked.definition,
            )
        ) is None:
            continue
        sensor_values.append(SensorValue(tracked.serial_number, sensor))
    return sensor_values


def _is_older(sensor: AmazonDeviceSensor, current: AmazonDeviceSensor | None) -> bool:
    """Return True if a value was sampled before the one already held."""
    return bool(
        current is not None
        and sensor.time_of_sample
        and current.time_of_sample
        and sensor.time_of_sample < current.time_of_sample
    )


def _is_change(sensor: AmazonDeviceSensor, current: AmazonDeviceSensor | None) -> bool:
    """Return True if a value differs from the one already held.

    The sample time is ignored, so a newer sample of the same value is not a change.
    """
    return current is None or (
        sensor.value,
        sensor.error,
        sensor.error_type,
        sensor.error_msg,
        sensor.scale,
    ) != (
        current.value,
        current.error,
        current.error_type,
        current.error_msg,
        current.scale,
    )


class AmazonSensorHandler:
    """Class to handle Amazon sensor functionality."""

    def __init__(
        self,
        http_wrapper: AmazonHttpWrapper,
        session_state_data: AmazonSessionStateData,
    ) -> None:
        """Initialize AmazonSensorHandler class."""
        self._session_state_data = session_state_data
        self._http_wrapper = http_wrapper

        self._sensors: dict[str, dict[str, AmazonDeviceSensor]] = {}
        # sensors we track, keyed by how Amazon identifies them
        self._tracked_sensors: dict[SensorId, _TrackedSensor] = {}
        # endpoints with at least one tracked sensor, to drop push events early
        self._endpoints: frozenset[str] = frozenset()
        # endpoints with at least one sensor Amazon does not push
        self._polled_endpoints: frozenset[str] = frozenset()
        # (serial number, sensor key) of every sensor Amazon does not push
        self._polled_sensors: frozenset[tuple[str, str]] = frozenset()

    @property
    def sensors(self) -> dict[str, dict[str, AmazonDeviceSensor]]:
        """Return sensors keyed by serial number, then sensor key."""
        return self._sensors

    def full_sensor_sync(
        self,
        devices: dict[str, AmazonDevice],
        endpoint_states: dict[str, dict[str, Any]],
    ) -> None:
        """Rebuild the sensors and tracked sensors from full endpoint states.

        Tracked sensors are the supported features of each device, values are
        filled in from the endpoint states.
        """
        sensors: dict[str, dict[str, AmazonDeviceSensor]] = {}
        tracked_sensors: dict[SensorId, _TrackedSensor] = {}
        missing: list[str] = []
        for serial_number, device in devices.items():
            if not device.endpoint_id:
                continue
            if not isinstance(
                endpoint_state := endpoint_states.get(device.endpoint_id), dict
            ):
                missing.append(serial_number)
                continue

            device_tracked = dict(_tracked_sensors(device))
            tracked_sensors.update(device_tracked)

            previous = self._sensors.get(serial_number, {})
            device_sensors: dict[str, AmazonDeviceSensor] = {}
            for sensor_value in _parse_tracked_values(
                device.endpoint_id, endpoint_state, device_tracked
            ):
                sensor = sensor_value.sensor
                current = previous.get(sensor.name)
                device_sensors[sensor.name] = (
                    current if current and _is_older(sensor, current) else sensor
                )
            if device_sensors:
                sensors[serial_number] = device_sensors

        if missing:
            _LOGGER.error("Devices missing from sensor sync: %d", len(missing))

        polled = [
            (sensor_id[0], tracked)
            for sensor_id, tracked in tracked_sensors.items()
            if tracked.feature_name in POLLED_SENSOR_FEATURES
        ]
        self._sensors = sensors
        self._tracked_sensors = tracked_sensors
        self._endpoints = frozenset(sensor_id[0] for sensor_id in tracked_sensors)
        self._polled_endpoints = frozenset(endpoint_id for endpoint_id, _ in polled)
        self._polled_sensors = frozenset(
            (tracked.serial_number, tracked.definition.key) for _, tracked in polled
        )

    async def update_polled_sensors(self) -> None:
        """Update the sensors Amazon does not push."""
        if not (polled_endpoints := self._polled_endpoints):
            return

        endpoint_states = await self._get_polled_sensor_states(list(polled_endpoints))
        polled: set[tuple[str, str]] = set()
        for endpoint_id, endpoint_state in endpoint_states.items():
            sensor_values = self.parse_endpoint_state(endpoint_id, endpoint_state)
            self.store_values(sensor_values)
            polled.update((v.serial_number, v.sensor.name) for v in sensor_values)

        if missing := self._polled_sensors - polled:
            _LOGGER.warning("Sensors missing from poll: %d", len(missing))
            for serial_number, sensor_key in missing:
                if sensor := self._sensors.get(serial_number, {}).get(sensor_key):
                    sensor.error = True

    def is_tracked_endpoint(self, endpoint_id: str) -> bool:
        """Return True if the endpoint has at least one tracked sensor."""
        return endpoint_id in self._endpoints

    def parse_endpoint_state(
        self, endpoint_id: str, endpoint_state: dict[str, Any]
    ) -> list[SensorValue]:
        """Parse the values of tracked sensors from an endpoint state."""
        return _parse_tracked_values(endpoint_id, endpoint_state, self._tracked_sensors)

    def store_values(self, sensor_values: list[SensorValue]) -> bool:
        """Store values, skipping any sampled before the sensor currently held.

        Returns True if any stored value changed. A newer sample of the same
        value is stored, but is not a change.
        """
        changed = False
        for sensor_value in sensor_values:
            sensor = sensor_value.sensor
            device_sensors = self._sensors.setdefault(sensor_value.serial_number, {})
            current = device_sensors.get(sensor.name)
            if _is_older(sensor, current):
                continue
            device_sensors[sensor.name] = sensor
            changed = changed or _is_change(sensor, current)
        return changed

    def update_device_online_statuses(self, devices: dict[str, AmazonDevice]) -> None:
        """Derive device online status from the reachability sensors."""
        for serial_number, device in devices.items():
            # a failed refresh keeps the last value, so it says nothing new
            reachability = self._sensors.get(serial_number, {}).get("reachability")
            if reachability and not reachability.error:
                device.online = reachability.value == "OK"

        # base online status of speaker groups on their members
        for device in devices.values():
            if device.device_family == SPEAKER_GROUP_FAMILY:
                device.online = all(
                    d.online
                    for d in devices.values()
                    if d.serial_number in device.device_cluster_members
                )

    async def _get_polled_sensor_states(
        self, endpoint_ids: list[str]
    ) -> dict[str, dict[str, Any]]:
        """Retrieve the polled sensor states of the given endpoints, keyed by ID."""
        payload = [
            {
                "operationName": "getPolledSensorState",
                "variables": {
                    "endpointIds": endpoint_ids,
                },
                "query": QUERY_POLLED_SENSOR_STATE,
            }
        ]

        origin = validate_https_url(
            self._session_state_data.alexa_website_url,
            allowed_hosts=ALEXA_HOSTS,
            origin_only=True,
        )
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.POST,
            url=origin.joinpath(URI_NEXUS_GRAPHQL),
            input_data=payload,
            json_data=True,
            extended_headers={"User-Agent": REQUEST_AGENT["Amazon"]},
        )

        sensors_state = await self._http_wrapper.response_to_json(raw_resp, "sensors")

        if check_and_log_graphql_errors("QUERY_POLLED_SENSOR_STATE", sensors_state):
            # Explicit error in returned data
            return {}

        if not (
            endpoints := validate_graphql_endpoint_shape(
                "QUERY_POLLED_SENSOR_STATE", sensors_state
            )
        ):
            return {}

        return {
            endpoint_id: endpoint
            for endpoint in endpoints
            if isinstance(endpoint_id := endpoint.get("endpointId"), str)
            and endpoint_id in endpoint_ids
        }
