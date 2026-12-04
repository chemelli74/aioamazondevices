# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Implementation of device handling for Amazon devices."""

import re
from dataclasses import replace
from http import HTTPMethod
from typing import Any, TypeGuard

from yarl import URL

from aioamazondevices.const.devices import (
    DEVICE_TYPES_HARDCODED_METADATA,
    DEVICE_TYPES_TO_IGNORE,
    ENDPOINT_ONLY_DEVICES,
    SPEAKER_GROUP_FAMILY,
)
from aioamazondevices.const.http import (
    REFRESH_ACCESS_TOKEN,
    REQUEST_AGENT,
    URI_DEVICES,
    URI_NEXUS_GRAPHQL,
    URI_REBOOT,
)
from aioamazondevices.const.queries import QUERY_DEVICE_DATA, QUERY_DEVICE_FEATURES
from aioamazondevices.exceptions import (
    CannotAuthenticate,
    CannotRestartDevice,
    CannotRetrieveData,
)
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.implementation.feature_property_definitions import (
    resolve_feature_property_definition,
)
from aioamazondevices.security import ALEXA_HOSTS, validate_https_url
from aioamazondevices.structures import AmazonDevice, AmazonDeviceFeature
from aioamazondevices.utils import (
    _LOGGER,
    check_and_log_graphql_errors,
    parse_device_details,
    validate_graphql_endpoint_shape,
)


def _object(value: object) -> dict[str, Any]:
    """Use only JSON objects as nested containers."""
    return value if isinstance(value, dict) else {}


def _items(value: object) -> list[Any]:
    """Use only JSON arrays as collections."""
    return value if isinstance(value, list) else []


def _text(value: object) -> str | None:
    """Accept only text, without coercing untrusted objects."""
    return value if isinstance(value, str) else None


def _identifier(value: object) -> TypeGuard[str]:
    """Require a nonempty string for dictionary keys."""
    return isinstance(value, str) and bool(value.strip())


def _identifiers(value: object) -> list[str]:
    """Keep valid string identifiers in a JSON array."""
    return [item for item in _items(value) if _identifier(item)]


def _cluster_members(value: object, serial: str) -> dict[str, str | None]:
    """Reject malformed memberships rather than dispatch to a partial group."""
    if value is None or value == []:
        return {serial: None}
    if not isinstance(value, list) or not all(_identifier(item) for item in value):
        raise CannotRetrieveData("Invalid Amazon device cluster membership")
    return dict.fromkeys(value)


def _number(value: object) -> float | None:
    """Accept numeric range metadata, excluding boolean values."""
    return (
        value
        if isinstance(value, (int, float)) and not isinstance(value, bool)
        else None
    )


def _path_identifier(value: object) -> TypeGuard[str]:
    """Restrict reboot path segments to the observed identifier alphabet."""
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]+", value) is not None


def _valid_bearer(value: object) -> TypeGuard[str]:
    """Require a nonempty printable ASCII header value without spaces."""
    return (
        isinstance(value, str)
        and bool(value)
        and value.isascii()
        and value.isprintable()
        and " " not in value
    )


def _endpoint_text(endpoint: dict[str, Any], key: str) -> str | None:
    """Return the text of a GraphQL endpoint attribute."""
    return _text(_object(_object(endpoint.get(key)).get("value")).get("text"))


def _endpoint_device_type(endpoint: dict[str, Any]) -> str | None:
    """Return the legacy device type of a GraphQL endpoint."""
    legacy_identifiers = _object(endpoint.get("legacyIdentifiers"))
    return _endpoint_text(
        _object(legacy_identifiers.get("dmsIdentifier")), "deviceType"
    )


def _device_type(endpoint: dict[str, Any], base_device: dict[str, Any] | None) -> str:
    """Return the device type, preferring the GraphQL endpoint one."""
    return (
        _endpoint_device_type(endpoint)
        or _text(_object(base_device).get("deviceType"))
        or ""
    )


def _endpoint_primary_display_category(endpoint: dict[str, Any]) -> str:
    """Return the primary display category of a GraphQL endpoint."""
    display_categories = _object(endpoint.get("displayCategories"))
    return _text(_object(display_categories.get("primary")).get("value")) or "UNKNOWN"


def _endpoint_entity_id(endpoint: dict[str, Any]) -> str | None:
    """Return the legacy entity ID of a GraphQL endpoint."""
    legacy_identifiers = _object(endpoint.get("legacyIdentifiers"))
    return _text(_object(legacy_identifiers.get("chrsIdentifier")).get("entityId"))


def _named_items(value: object) -> list[str]:
    """Extract valid names from property and operation arrays."""
    return [
        name for item in _items(value) if _identifier(name := _object(item).get("name"))
    ]


def _parse_features(
    endpoint_state: dict[str, Any], device_type: str
) -> tuple[
    dict[str, dict[str, AmazonDeviceFeature]],
    dict[str, dict[str, AmazonDeviceFeature]],
]:
    """Return the supported and unsupported features of an endpoint.

    Both are keyed by feature name and instance; features without an instance
    are keyed by an empty string, so the result only has string keys.

    This is at property level so a feature with multiple properties could
    appear in both sets (with different properties).
    """
    features: dict[str, dict[str, AmazonDeviceFeature]] = {}
    unsupported_features: dict[str, dict[str, AmazonDeviceFeature]] = {}
    for entry in _items(endpoint_state.get("features")):
        feature = _object(entry)
        if not _identifier(name := feature.get("name")):
            continue

        configuration = _object(feature.get("configuration"))
        # mode features list their options with friendly names,
        # thermostats only their supported mode IDs; names fall back to the ID
        supported_modes = {
            mode: _endpoint_text(_object(option.get("modeResources")), "friendlyName")
            or mode
            for entry in _items(configuration.get("modeOptions"))
            if _identifier(mode := (option := _object(entry)).get("value"))
        } or {mode: mode for mode in _identifiers(configuration.get("supportedModes"))}
        supported_range = _object(configuration.get("supportedRange"))

        raw_instance = feature.get("instance")
        if raw_instance is not None and not isinstance(raw_instance, str):
            continue
        instance = raw_instance or ""
        properties = _named_items(feature.get("properties"))
        sensor_keys = {
            prop: definition.key
            for prop in properties
            if (
                definition := resolve_feature_property_definition(
                    device_type, name, instance, prop
                )
            )
        }
        parsed_feature = AmazonDeviceFeature(
            supported_operations=_named_items(feature.get("operations")),
            properties=properties,
            supported_modes=supported_modes,
            friendly_name=_endpoint_text(configuration, "friendlyName"),
            minimum_value=_number(supported_range.get("minimumValue")),
            maximum_value=_number(supported_range.get("maximumValue")),
            precision=_number(supported_range.get("precision")),
            unit_of_measure=_endpoint_text(configuration, "unitOfMeasure"),
            raw_configuration=configuration,
            sensor_keys={},
        )

        supported = []
        unsupported = []

        for prop in properties:
            if prop in sensor_keys:
                supported.append(prop)
            else:
                unsupported.append(prop)

        if supported:
            features.setdefault(name, {})[instance] = replace(
                parsed_feature, properties=supported, sensor_keys=sensor_keys
            )

        if unsupported or not supported:
            unsupported_features.setdefault(name, {})[instance] = replace(
                parsed_feature, properties=unsupported
            )

    return features, unsupported_features


def _resolve_model_details(
    device_type: str, model: str | None, manufacturer: str | None
) -> tuple[str | None, str | None, str | None]:
    """Normalize a model and split its hardware revision off.

    Returns the model, its hardware version and the manufacturer, falling back
    to hardcoded metadata for devices that report no usable model.
    """
    hardcoded_data = DEVICE_TYPES_HARDCODED_METADATA.get(device_type, {})

    if not model:
        _LOGGER.debug("Looking up fallback device model")
        model = hardcoded_data.get("model")

    device_model, hardware_version = parse_device_details(model)

    if not device_model:
        _LOGGER.warning(
            "Unknown device type: please read "
            "https://github.com/chemelli74/aioamazondevices/wiki/Unknown-Device-Types"
        )
        return model, None, manufacturer

    return (
        device_model,
        hardware_version,
        manufacturer or hardcoded_data.get("manufacturer"),
    )


class AmazonDeviceHandler:
    """Class to handle Amazon device functionality."""

    def __init__(
        self,
        http_wrapper: AmazonHttpWrapper,
        session_state_data: AmazonSessionStateData,
    ) -> None:
        """Initialize AmazonDeviceHandler class."""
        self._session_state_data = session_state_data
        self._http_wrapper = http_wrapper
        self._final_devices: dict[str, AmazonDevice] = {}
        self._endpoint_states: dict[str, dict[str, Any]] = {}

    @property
    def devices(self) -> dict[str, AmazonDevice]:
        """Return the final devices list."""
        return self._final_devices

    @property
    def endpoint_states(self) -> dict[str, dict[str, Any]]:
        """Return the raw endpoint features of the last refresh.

        keyed by endpoint ID.
        """
        return self._endpoint_states

    async def update_devices(self) -> None:
        """Build the list of devices we are interested in.

        GraphQL endpoint data is the driving side: every device is built from
        its endpoint and enriched with `api/devices-v2/device` data when there
        is some. Speaker groups are the exception, as they only exist in the
        devices-v2 data.

        Raises CannotRetrieveData when the endpoint data cannot be retrieved,
        leaving the known devices untouched.
        """
        devices_endpoints = await self._get_devices_endpoint_data()

        base_devices = await self._get_base_devices_data()

        # serial number -> (endpoint, devices-v2 data) of the devices we want
        selected_devices: dict[str, tuple[dict[str, Any], dict[str, Any] | None]] = {}

        for serial_number, endpoint in devices_endpoints.items():
            # Devices without devices-v2 data are built from their endpoint
            # alone, one branch per device type we support that way
            if base_device := base_devices.get(serial_number):
                selected_devices[serial_number] = (endpoint, base_device)
            elif _endpoint_device_type(endpoint) in ENDPOINT_ONLY_DEVICES:
                selected_devices[serial_number] = (endpoint, None)
            else:
                _LOGGER.debug("Skipping endpoint without devices-v2 data")

        endpoints_features = await self._get_endpoints_features(
            [
                endpoint_id
                for endpoint, _ in selected_devices.values()
                if _identifier(endpoint_id := endpoint.get("endpointId"))
            ]
        )

        devices: dict[str, AmazonDevice] = {}

        for serial_number, (endpoint, base_device) in selected_devices.items():
            if endpoint_features := endpoints_features.get(
                _text(endpoint.get("endpointId")) or ""
            ):
                features, unsupported_features = _parse_features(
                    endpoint_features, _device_type(endpoint, base_device)
                )
            elif known_device := self._final_devices.get(serial_number):
                # keep the last known features when the lookup fails
                features = known_device.features
                unsupported_features = known_device.unsupported_features
            else:
                features, unsupported_features = {}, {}

            devices[serial_number] = self._build_device(
                serial_number,
                endpoint,
                base_device,
                features,
                unsupported_features,
            )

        # Speaker groups are not exposed as endpoints by GraphQL
        for serial_number, base_device in base_devices.items():
            if (
                serial_number in devices
                or base_device.get("deviceFamily") != SPEAKER_GROUP_FAMILY
            ):
                continue

            devices[serial_number] = self._build_device(
                serial_number, {}, base_device, {}, {}
            )

        # backfill device types for cluster members, now that they are all built
        for device in devices.values():
            for member_serial in device.device_cluster_members:
                member = devices.get(member_serial)
                device.device_cluster_members[member_serial] = (
                    member.device_type if member else None
                )

        self._final_devices = devices
        self._endpoint_states = endpoints_features

    async def update_endpoint_states(self) -> None:
        """Refresh the endpoint states of the known devices only.

        Unlike update_devices, the devices are not rebuilt, so this is safe
        to call outside a poll, e.g. to resync sensors after missed pushes.
        """
        self._endpoint_states = await self._get_endpoints_features(
            [
                device.endpoint_id
                for device in self._final_devices.values()
                if device.endpoint_id
            ]
        )

    def _build_device(
        self,
        serial_number: str,
        endpoint: dict[str, Any],
        base_device: dict[str, Any] | None,
        features: dict[str, dict[str, AmazonDeviceFeature]],
        unsupported_features: dict[str, dict[str, AmazonDeviceFeature]],
    ) -> AmazonDevice:
        """Build a device from its GraphQL endpoint and devices-v2 data.

        The endpoint is the primary source and devices-v2 provides what it does
        not have, so a device without devices-v2 data (e.g. an air quality
        monitor) is built from its endpoint alone, and a speaker group, which
        has no endpoint, from its devices-v2 data alone. Both sources are keyed
        by serial number, so it is passed in rather than read again here.
        """
        base = base_device or {}
        account_customer_id = _text(self._session_state_data.account_customer_id)
        capabilities = _identifiers(base.get("capabilities"))
        owner_customer_id = _text(base.get("deviceOwnerCustomerId"))

        account_name = (
            _endpoint_text(endpoint, "friendlyNameObject")
            or _text(base.get("accountName"))
            or ""
        )
        device_type = _device_type(endpoint, base_device)
        # devices-v2 is the only source of a device family, so a device that
        # has no devices-v2 data at all is a different case to one whose data
        # does not name a family
        family = (
            (_text(base.get("deviceFamily")) or "Unknown") if base else "Endpoint Only"
        )

        model, hardware_version, manufacturer = _resolve_model_details(
            device_type,
            _endpoint_text(endpoint, "model")
            or _text(base.get("deviceTypeFriendlyName")),
            _endpoint_text(endpoint, "manufacturer"),
        )

        endpoint_id = endpoint.get("endpointId")
        return AmazonDevice(
            account_name=account_name,
            capabilities=capabilities,
            device_family=family,
            device_type=device_type,
            primary_display_category=_endpoint_primary_display_category(endpoint),
            device_owner_customer_id=owner_customer_id or account_customer_id or "n/a",
            household_device=bool(owner_customer_id)
            and owner_customer_id == account_customer_id,
            device_cluster_members=_cluster_members(
                base.get("clusterMembers"), serial_number
            ),
            parent_clusters=_identifiers(base.get("parentClusters")),
            online=base.get("online", True) is True,
            serial_number=serial_number,
            software_version=_endpoint_text(endpoint, "softwareVersion")
            or (
                _text(base.get("softwareVersion"))
                if "SUPPORTS_SOFTWARE_VERSION" in capabilities
                else None
            ),
            manufacturer=manufacturer,
            model=model,
            hardware_version=hardware_version,
            entity_id=_endpoint_entity_id(endpoint),
            endpoint_id=endpoint_id if _identifier(endpoint_id) else None,
            notifications_supported=any(
                capability in capabilities
                for capability in ["REMINDERS", "TIMERS_AND_ALARMS"]
            ),
            media_player_supported="AUDIO_PLAYER" in capabilities,
            communication_settings={},
            # only devices-v2 devices can be spoken to, speaker groups aside
            voice_control_supported=bool(base) and family != SPEAKER_GROUP_FAMILY,
            features=features,
            unsupported_features=unsupported_features,
        )

    def _alexa_origin(self) -> URL:
        """Restrict device requests to a validated Alexa origin."""
        return validate_https_url(
            self._session_state_data.alexa_website_url,
            allowed_hosts=ALEXA_HOSTS,
            origin_only=True,
        )

    async def _get_base_devices_data(self) -> dict[str, dict[str, Any]]:
        """Get the raw devices-v2 data, keyed by serial number.

        This will not include devices that exist in the GraphQL data only,
        like AQM devices.
        """
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=self._alexa_origin().joinpath(URI_DEVICES),
        )

        json_data = await self._http_wrapper.response_to_json(raw_resp, "devices")

        entries = json_data.get("devices")
        if not isinstance(entries, list):
            raise CannotRetrieveData("Invalid Amazon devices response")
        base_devices: dict[str, dict[str, Any]] = {}
        for entry in entries:
            device = _object(entry)
            if not _identifier(serial := device.get("serialNumber")):
                continue
            if not _identifier(device_type := device.get("deviceType")):
                continue
            if device_type in DEVICE_TYPES_TO_IGNORE:
                continue

            # Skip devices that cannot be used with voice features.
            if "MICROPHONE" not in _identifiers(device.get("capabilities")):
                _LOGGER.debug("Skipping device without microphone capabilities")
                continue

            base_devices[serial] = device

        return base_devices

    async def _get_devices_endpoint_data(self) -> dict[str, dict[str, Any]]:
        """Get devices endpoint data, keyed by serial number."""
        payload = {
            "operationName": "getDevicesBaseData",
            "query": QUERY_DEVICE_DATA,
        }

        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.POST,
            url=self._alexa_origin().joinpath(URI_NEXUS_GRAPHQL),
            input_data=payload,
            json_data=True,
            extended_headers={"User-Agent": REQUEST_AGENT["Amazon"]},
        )

        endpoint_data = await self._http_wrapper.response_to_json(raw_resp, "endpoint")

        if check_and_log_graphql_errors("QUERY_DEVICE_DATA", endpoint_data):
            raise CannotRetrieveData("Error retrieving device endpoint data")

        if not (
            endpoints := validate_graphql_endpoint_shape(
                "QUERY_DEVICE_DATA", endpoint_data
            )
        ):
            raise CannotRetrieveData("No device endpoint data received")

        devices_endpoints: dict[str, dict[str, Any]] = {}
        for endpoint in endpoints:
            # save looking up sensor data on apps
            if _object(endpoint.get("alexaEnabledMetadata")).get("category") == "APP":
                continue

            if not _identifier(
                serial_number := _endpoint_text(endpoint, "serialNumber")
            ):
                continue

            devices_endpoints[serial_number] = endpoint

        # an empty device list would make callers drop all the known devices
        if not devices_endpoints:
            raise CannotRetrieveData("No usable device endpoint data received")

        return devices_endpoints

    async def _get_endpoints_features(
        self, endpoint_ids: list[str]
    ) -> dict[str, dict[str, Any]]:
        """Retrieve the features of the given endpoints, keyed by endpoint ID."""
        if not endpoint_ids:
            return {}

        payload = [
            {
                "operationName": "getEndpointFeatures",
                "variables": {
                    "endpointIds": endpoint_ids,
                },
                "query": QUERY_DEVICE_FEATURES,
            }
        ]

        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.POST,
            url=self._alexa_origin().joinpath(URI_NEXUS_GRAPHQL),
            input_data=payload,
            json_data=True,
            extended_headers={"User-Agent": REQUEST_AGENT["Amazon"]},
        )

        endpoints_features = await self._http_wrapper.response_to_json(
            raw_resp, "endpoint features"
        )

        if check_and_log_graphql_errors("QUERY_DEVICE_FEATURES", endpoints_features):
            raise CannotRetrieveData("Error retrieving endpoint features")

        if not (
            endpoints := validate_graphql_endpoint_shape(
                "QUERY_DEVICE_FEATURES", endpoints_features
            )
        ):
            raise CannotRetrieveData("No endpoint features received")

        return {
            endpoint_id: endpoint
            for endpoint in endpoints
            if _identifier(endpoint_id := endpoint.get("endpointId"))
            and endpoint_id in endpoint_ids
        }

    async def restart_device(self, device: AmazonDevice) -> None:
        """Restart a device."""
        if not (
            _path_identifier(device.device_type)
            and _path_identifier(device.serial_number)
        ):
            raise CannotRestartDevice("Invalid Amazon reboot device identifier")
        url = self._alexa_origin().joinpath(
            URI_REBOOT.format(
                device_type=device.device_type, serial_number=device.serial_number
            ),
        )
        payload = {
            "deviceSerialNumber": device.serial_number,
            "deviceType": device.device_type,
        }

        access_token = self._session_state_data.login_stored_data.get(
            REFRESH_ACCESS_TOKEN
        )
        if not _valid_bearer(access_token):
            raise CannotAuthenticate("Invalid Amazon reboot access token")

        try:
            await self._http_wrapper.session_request(
                method=HTTPMethod.POST,
                url=url,
                input_data=payload,
                json_data=True,
                fail_fast=True,
                follow_redirects=False,
                extended_headers={
                    "Authorization": f"Bearer {access_token}",
                    "User-Agent": REQUEST_AGENT["Amazon"],
                },
            )
        except CannotRetrieveData:
            error = CannotRestartDevice("Failed to restart device")
        else:
            return
        raise error
