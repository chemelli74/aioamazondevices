# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for sensor sync, poll and push handling in AmazonSensorHandler."""

from collections.abc import Callable
from datetime import datetime
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.devices import DEVICE_TYPE_AQM, DEVICE_TYPE_THERMOSTAT
from aioamazondevices.const.sensors import TEMPERATURE_CALIBRATION_VALUE
from aioamazondevices.implementation.device import _parse_features
from aioamazondevices.implementation.sensor import AmazonSensorHandler
from aioamazondevices.structures import AmazonDevice

from .const import TEST_SERIAL_1, TEST_SERIAL_2

MARKER = "synthetic-sensor-marker"
ENDPOINT = "endpoint-1"
SYNCED_TEMPERATURE = 20.0
SYNCED_ILLUMINANCE = 5.0
POLLED_ILLUMINANCE = 7.0
PUSHED_TEMPERATURE = 22.5
EARLIER = "2026-10-15T10:00:00Z"
LATER = "2026-10-15T10:05:00Z"


def _temperature(value: float, time_of_sample: str | None = None) -> dict[str, Any]:
    return {
        "name": "temperatureSensor",
        "instance": None,
        "properties": [
            {
                "name": "temperature",
                "value": {"value": value, "scale": "CELSIUS"},
                "timeOfSample": time_of_sample,
            }
        ],
    }


def _illuminance(value: float) -> dict[str, Any]:
    return {
        "name": "lightSensor",
        "instance": None,
        "properties": [{"name": "illuminance", "illuminanceValue": {"value": value}}],
    }


def _reachability(status: str) -> dict[str, Any]:
    return {
        "name": "connectivity",
        "instance": None,
        "properties": [{"name": "reachability", "reachabilityStatusValue": status}],
    }


def _hvac_stage(property_name: str, stage: str) -> dict[str, Any]:
    return {
        "name": "hvac",
        "instance": None,
        "properties": [
            {"name": property_name, f"{property_name}Value": {"value": stage}}
        ],
    }


def _not_found(feature: dict[str, Any]) -> dict[str, Any]:
    """Return a feature whose properties Amazon reports as NOT_FOUND."""
    return feature | {
        "properties": [
            {"name": prop["name"], "error": {"type": "NOT_FOUND", "message": "x"}}
            for prop in feature["properties"]
        ]
    }


def _supports(device: AmazonDevice, *features: dict[str, Any]) -> AmazonDevice:
    """Set the supported features of a device, as the device handler does."""
    device.features, _ = _parse_features(
        {"features": list(features)}, device.device_type
    )
    return device


def _endpoint(*features: dict[str, Any]) -> dict[str, Any]:
    return {"endpointId": ENDPOINT, "features": list(features)}


def _push(*features: dict[str, Any], endpoint_id: str = ENDPOINT) -> dict[str, Any]:
    """Build an FDAL smart home push payload."""
    return {
        "data": {"__typename": "Endpoint", "features": list(features)},
        "entity": {"__typename": "Endpoint", "id": endpoint_id},
        "fragment": "fragment EndpointState on Endpoint{features{name}}",
    }


def _store(handler: AmazonSensorHandler, *features: dict[str, Any]) -> None:
    """Store the tracked values of the test endpoint."""
    handler.store_values(handler.parse_endpoint_state(ENDPOINT, _endpoint(*features)))


@pytest.fixture
def devices(make_device: Callable[..., AmazonDevice]) -> dict[str, AmazonDevice]:
    """Return a single device with an endpoint and temperature and illuminance."""
    device = make_device(TEST_SERIAL_1)
    device.endpoint_id = ENDPOINT
    _supports(device, _temperature(0), _illuminance(0))
    return {TEST_SERIAL_1: device}


@pytest.fixture
def handler(
    api: AmazonEchoApi, devices: dict[str, AmazonDevice]
) -> AmazonSensorHandler:
    """Return a handler synced with temperature and illuminance sensors."""
    handler = api._sensor_handler
    handler.full_sensor_sync(
        devices,
        {
            ENDPOINT: _endpoint(
                _temperature(SYNCED_TEMPERATURE), _illuminance(SYNCED_ILLUMINANCE)
            )
        },
    )
    return handler


def _stub_poll(
    monkeypatch: pytest.MonkeyPatch,
    handler: AmazonSensorHandler,
    response: dict[str, dict[str, Any]],
) -> AsyncMock:
    """Stub the poll query with a response, returning the mock to assert on."""
    get_polled_sensor_states = AsyncMock(return_value=response)
    monkeypatch.setattr(handler, "_get_polled_sensor_states", get_polled_sensor_states)
    return get_polled_sensor_states


@pytest.mark.anyio
@pytest.mark.usefixtures("handler")
async def test_sync_builds_store(api: AmazonEchoApi) -> None:
    """A sync fills the store keyed by serial and sensor key."""
    assert set(api.sensors[TEST_SERIAL_1]) == {"temperature", "illuminance"}


@pytest.mark.anyio
async def test_sync_missing_endpoint_drops_sensors(
    api: AmazonEchoApi,
    handler: AmazonSensorHandler,
    devices: dict[str, AmazonDevice],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A device missing from a sync loses its sensors and is logged as an error."""
    handler.full_sensor_sync(devices, {"other-endpoint": {"features": []}})

    assert TEST_SERIAL_1 not in api.sensors
    assert not handler.is_tracked_endpoint(ENDPOINT)
    assert "Devices missing from sensor sync: 1" in caplog.text
    assert TEST_SERIAL_1 not in caplog.text


@pytest.mark.anyio
async def test_older_sync_does_not_overwrite_push(
    api: AmazonEchoApi,
    handler: AmazonSensorHandler,
    devices: dict[str, AmazonDevice],
) -> None:
    """A device refresh fetched before a push does not revert it."""
    _store(handler, _temperature(PUSHED_TEMPERATURE, LATER))

    handler.full_sensor_sync(devices, {ENDPOINT: _endpoint(_temperature(1.0, EARLIER))})

    assert api.sensors[TEST_SERIAL_1]["temperature"].value == PUSHED_TEMPERATURE


@pytest.mark.anyio
async def test_poll_only_updates_polled_sensors(
    api: AmazonEchoApi,
    handler: AmazonSensorHandler,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A poll writes polled sensors and leaves pushed ones alone."""
    get_polled_sensor_states = _stub_poll(
        monkeypatch,
        handler,
        {ENDPOINT: _endpoint(_illuminance(POLLED_ILLUMINANCE))},
    )

    await handler.update_polled_sensors()

    get_polled_sensor_states.assert_awaited_once_with([ENDPOINT])
    assert api.sensors[TEST_SERIAL_1]["illuminance"].value == POLLED_ILLUMINANCE
    assert api.sensors[TEST_SERIAL_1]["temperature"].value == SYNCED_TEMPERATURE


@pytest.mark.anyio
@pytest.mark.parametrize(
    "property_name", ["coolerStage", "primaryHeaterStage", "fanStage"]
)
async def test_poll_updates_hvac_stage(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    property_name: str,
) -> None:
    """Amazon does not push HVAC stage changes, so they are polled."""
    thermostat = make_device(TEST_SERIAL_1)
    thermostat.device_type = DEVICE_TYPE_THERMOSTAT
    thermostat.endpoint_id = ENDPOINT
    _supports(thermostat, _hvac_stage(property_name, "OFF"))
    handler = api._sensor_handler
    handler.full_sensor_sync(
        {TEST_SERIAL_1: thermostat},
        {ENDPOINT: _endpoint(_hvac_stage(property_name, "OFF"))},
    )
    get_polled_sensor_states = _stub_poll(
        monkeypatch,
        handler,
        {ENDPOINT: _endpoint(_hvac_stage(property_name, "STAGE_1"))},
    )

    await handler.update_polled_sensors()

    get_polled_sensor_states.assert_awaited_once_with([ENDPOINT])
    assert api.sensors[TEST_SERIAL_1][property_name].value == "STAGE_1"


@pytest.mark.anyio
async def test_poll_only_requests_endpoints_with_polled_sensors(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Endpoints whose sensors are all pushed are left out of the poll."""
    polled = _supports(make_device(TEST_SERIAL_1), _illuminance(0))
    polled.endpoint_id = ENDPOINT
    pushed_only = _supports(make_device(TEST_SERIAL_2), _temperature(0))
    pushed_only.endpoint_id = "endpoint-2"
    handler = api._sensor_handler
    handler.full_sensor_sync(
        {TEST_SERIAL_1: polled, TEST_SERIAL_2: pushed_only},
        {
            ENDPOINT: _endpoint(_illuminance(SYNCED_ILLUMINANCE)),
            "endpoint-2": {
                "endpointId": "endpoint-2",
                "features": [_temperature(SYNCED_TEMPERATURE)],
            },
        },
    )
    get_polled_sensor_states = _stub_poll(monkeypatch, handler, {})

    await handler.update_polled_sensors()

    get_polled_sensor_states.assert_awaited_once_with([ENDPOINT])


@pytest.mark.anyio
async def test_poll_without_polled_sensors_makes_no_request(
    api: AmazonEchoApi,
    devices: dict[str, AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No query is sent when no endpoint has a polled sensor."""
    _supports(devices[TEST_SERIAL_1], _temperature(0))
    handler = api._sensor_handler
    handler.full_sensor_sync(
        devices, {ENDPOINT: _endpoint(_temperature(SYNCED_TEMPERATURE))}
    )
    get_polled_sensor_states = _stub_poll(monkeypatch, handler, {})

    await handler.update_polled_sensors()

    get_polled_sensor_states.assert_not_awaited()


@pytest.mark.anyio
async def test_poll_ignores_unselected_properties(
    api: AmazonEchoApi,
    handler: AmazonSensorHandler,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Properties outside the poll fragments come back empty and are skipped."""
    unselected: dict[str, Any] = {
        "name": "temperatureSensor",
        "instance": None,
        "properties": [{}],
    }
    _stub_poll(
        monkeypatch,
        handler,
        {ENDPOINT: _endpoint(unselected, _illuminance(POLLED_ILLUMINANCE))},
    )

    await handler.update_polled_sensors()

    assert api.sensors[TEST_SERIAL_1]["illuminance"].value == POLLED_ILLUMINANCE
    assert api.sensors[TEST_SERIAL_1]["temperature"].value == SYNCED_TEMPERATURE


@pytest.mark.anyio
@pytest.mark.parametrize(
    "response",
    [
        pytest.param({}, id="missing-endpoint"),
        pytest.param({ENDPOINT: _endpoint()}, id="missing-sensor"),
    ],
)
async def test_poll_missing_sensor_flags_errored(
    api: AmazonEchoApi,
    handler: AmazonSensorHandler,
    response: dict[str, dict[str, Any]],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Polled sensors missing from the response are flagged errored and logged."""
    _stub_poll(monkeypatch, handler, response)

    await handler.update_polled_sensors()

    assert api.sensors[TEST_SERIAL_1]["illuminance"].error
    assert not api.sensors[TEST_SERIAL_1]["temperature"].error
    assert "Sensors missing from poll: 1" in caplog.text
    assert TEST_SERIAL_1 not in caplog.text


@pytest.mark.anyio
async def test_poll_error_flags_errored(
    api: AmazonEchoApi,
    handler: AmazonSensorHandler,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A polled sensor Amazon reports an error for is stored as errored."""
    errored = {
        "name": "lightSensor",
        "instance": None,
        "properties": [
            {"name": "illuminance", "error": {"type": "TIMEOUT", "message": "x"}}
        ],
    }
    _stub_poll(monkeypatch, handler, {ENDPOINT: _endpoint(errored)})

    await handler.update_polled_sensors()

    assert api.sensors[TEST_SERIAL_1]["illuminance"].error
    assert api.sensors[TEST_SERIAL_1]["illuminance"].error_type == "TIMEOUT"


@pytest.mark.anyio
async def test_poll_not_found_flags_errored_without_warning(
    api: AmazonEchoApi,
    handler: AmazonSensorHandler,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A polled NOT_FOUND sensor is errored, not missing, and recovers on a value."""
    _stub_poll(monkeypatch, handler, {ENDPOINT: _endpoint(_not_found(_illuminance(0)))})

    await handler.update_polled_sensors()

    sensor = api.sensors[TEST_SERIAL_1]["illuminance"]
    assert sensor.error
    assert sensor.error_type == "NOT_FOUND"
    assert "Sensors missing from poll" not in caplog.text

    _stub_poll(
        monkeypatch, handler, {ENDPOINT: _endpoint(_illuminance(POLLED_ILLUMINANCE))}
    )
    await handler.update_polled_sensors()

    sensor = api.sensors[TEST_SERIAL_1]["illuminance"]
    assert not sensor.error
    assert sensor.value == POLLED_ILLUMINANCE


@pytest.mark.anyio
async def test_sync_keeps_not_found_supported_sensor(
    api: AmazonEchoApi,
    devices: dict[str, AmazonDevice],
) -> None:
    """A supported sensor that is NOT_FOUND at sync is stored as errored."""
    handler = api._sensor_handler
    handler.full_sensor_sync(
        devices,
        {
            ENDPOINT: _endpoint(
                _temperature(SYNCED_TEMPERATURE), _not_found(_illuminance(0))
            )
        },
    )

    sensor = api.sensors[TEST_SERIAL_1]["illuminance"]
    assert sensor.error
    assert sensor.error_type == "NOT_FOUND"

    _store(handler, _illuminance(POLLED_ILLUMINANCE))

    assert api.sensors[TEST_SERIAL_1]["illuminance"].value == POLLED_ILLUMINANCE


@pytest.mark.anyio
async def test_sync_tracks_supported_sensor_without_value(
    api: AmazonEchoApi,
    devices: dict[str, AmazonDevice],
) -> None:
    """A supported sensor absent from the sync is tracked, and filled by a push."""
    handler = api._sensor_handler
    handler.full_sensor_sync(
        devices, {ENDPOINT: _endpoint(_illuminance(SYNCED_ILLUMINANCE))}
    )
    assert "temperature" not in api.sensors[TEST_SERIAL_1]

    sensor_values = handler.parse_endpoint_state(
        ENDPOINT, _endpoint(_temperature(PUSHED_TEMPERATURE))
    )
    assert handler.store_values(sensor_values)

    assert api.sensors[TEST_SERIAL_1]["temperature"].value == PUSHED_TEMPERATURE


@pytest.mark.anyio
async def test_sync_only_tracks_supported_features(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
) -> None:
    """A templated property is not tracked unless it is a supported feature."""
    device = make_device(TEST_SERIAL_1)
    device.endpoint_id = ENDPOINT
    handler = api._sensor_handler
    handler.full_sensor_sync(
        {TEST_SERIAL_1: device},
        {ENDPOINT: _endpoint(_temperature(SYNCED_TEMPERATURE))},
    )

    assert TEST_SERIAL_1 not in api.sensors
    assert not handler.is_tracked_endpoint(ENDPOINT)


@pytest.mark.anyio
async def test_sync_skips_features_without_definition(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
) -> None:
    """A feature with no sensor definition for the device type is not tracked."""
    aqm_humidity = {
        "name": "range",
        "instance": "4",
        "properties": [{"name": "rangeValue", "rangeValue": {"value": 40}}],
    }
    device = make_device(TEST_SERIAL_1, device_type=DEVICE_TYPE_AQM)
    device.endpoint_id = ENDPOINT
    _supports(device, aqm_humidity)
    # Range sensors are only defined for the air quality monitor.
    device.device_type = "OTHER"

    handler = api._sensor_handler
    handler.full_sensor_sync({TEST_SERIAL_1: device}, {ENDPOINT: _endpoint()})

    assert not handler.is_tracked_endpoint(ENDPOINT)


@pytest.mark.anyio
async def test_poll_missing_sensor_without_value_is_not_created(
    api: AmazonEchoApi,
    devices: dict[str, AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A polled sensor that never had a value is not created by a failed poll."""
    handler = api._sensor_handler
    handler.full_sensor_sync(
        devices, {ENDPOINT: _endpoint(_temperature(SYNCED_TEMPERATURE))}
    )
    _stub_poll(monkeypatch, handler, {})

    await handler.update_polled_sensors()

    assert "illuminance" not in api.sensors[TEST_SERIAL_1]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"data": {"features": []}}, id="no-entity"),
        pytest.param({"entity": {"id": ENDPOINT}}, id="no-data"),
        pytest.param({"entity": None, "data": {}}, id="null-entity"),
    ],
)
@pytest.mark.usefixtures("handler")
async def test_malformed_smart_home_event_is_logged(
    api: AmazonEchoApi, payload: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    """Events without an entity ID or data are logged and change nothing."""
    await api._http2_push_event_handler("FDAL_UPDATE", payload)

    assert "Received malformed smart home event" in caplog.text
    assert api.sensors[TEST_SERIAL_1]["temperature"].value == SYNCED_TEMPERATURE


@pytest.mark.anyio
async def test_unknown_push_event_is_ignored(
    api: AmazonEchoApi, debug_logs: pytest.LogCaptureFixture
) -> None:
    """Push events of an unknown type are logged and otherwise ignored."""
    await api._http2_push_event_handler("UNKNOWN_EVENT", {})

    assert "Unhandled push event type" in debug_logs.text


@pytest.mark.anyio
async def test_is_tracked_endpoint(handler: AmazonSensorHandler) -> None:
    """Only endpoints with a tracked sensor are tracked."""
    assert handler.is_tracked_endpoint(ENDPOINT)
    assert not handler.is_tracked_endpoint("lightbulb")


@pytest.mark.anyio
async def test_push_for_untracked_property_is_dropped(
    api: AmazonEchoApi, handler: AmazonSensorHandler
) -> None:
    """Properties not in the device's supported features give no values."""
    assert handler.parse_endpoint_state(ENDPOINT, _endpoint(_reachability("OK"))) == []
    assert "reachability" not in api.sensors[TEST_SERIAL_1]


@pytest.mark.anyio
async def test_parse_endpoint_state_does_not_store(
    api: AmazonEchoApi, handler: AmazonSensorHandler
) -> None:
    """Parsing an endpoint state leaves the stored sensors alone."""
    sensor_values = handler.parse_endpoint_state(
        ENDPOINT, _endpoint(_temperature(PUSHED_TEMPERATURE))
    )

    assert [sensor_value.sensor.value for sensor_value in sensor_values] == [
        PUSHED_TEMPERATURE
    ]
    assert api.sensors[TEST_SERIAL_1]["temperature"].value == SYNCED_TEMPERATURE


@pytest.mark.anyio
async def test_push_updates_tracked_sensor(
    api: AmazonEchoApi, handler: AmazonSensorHandler
) -> None:
    """A new value is a change, and once stored a repeated value is not."""
    sensor_values = handler.parse_endpoint_state(
        ENDPOINT, _endpoint(_temperature(PUSHED_TEMPERATURE))
    )
    assert handler.store_values(sensor_values)
    assert api.sensors[TEST_SERIAL_1]["temperature"].value == PUSHED_TEMPERATURE
    assert not handler.store_values(sensor_values)


@pytest.mark.anyio
async def test_newer_sample_of_same_value_is_stored(
    api: AmazonEchoApi, handler: AmazonSensorHandler
) -> None:
    """A newer sample of the same value is not a change, but its time is kept."""
    _store(handler, _temperature(PUSHED_TEMPERATURE, EARLIER))
    sensor_values = handler.parse_endpoint_state(
        ENDPOINT, _endpoint(_temperature(PUSHED_TEMPERATURE, LATER))
    )

    assert not handler.store_values(sensor_values)

    sensor = api.sensors[TEST_SERIAL_1]["temperature"]
    assert sensor.time_of_sample == sensor_values[0].sensor.time_of_sample


@pytest.mark.anyio
async def test_older_push_is_ignored(
    api: AmazonEchoApi, handler: AmazonSensorHandler
) -> None:
    """A push sampled before the value already held is dropped."""
    _store(handler, _temperature(PUSHED_TEMPERATURE, LATER))
    sensor_values = handler.parse_endpoint_state(
        ENDPOINT, _endpoint(_temperature(1.0, EARLIER))
    )

    assert not handler.store_values(sensor_values)

    assert api.sensors[TEST_SERIAL_1]["temperature"].value == PUSHED_TEMPERATURE


@pytest.mark.anyio
@pytest.mark.usefixtures("handler")
async def test_smart_home_event_is_emitted(
    api: AmazonEchoApi,
    devices: dict[str, AmazonDevice],
) -> None:
    """Subscribers are notified of a changed sensor only.

    Repeated values, untracked endpoints and malformed events notify nothing.
    """
    api._device_handler._final_devices = devices
    on_sensor_event = AsyncMock()
    api.on_sensor_event.append(on_sensor_event)
    api.on_sensor_event.freeze()

    payload = _push(_temperature(PUSHED_TEMPERATURE))
    await api._http2_push_event_handler("FDAL_UPDATE", payload)
    await api._http2_push_event_handler("FDAL_UPDATE", payload)
    await api._http2_push_event_handler(
        "FDAL_UPDATE", _push(_temperature(1.0), endpoint_id="lightbulb")
    )
    await api._http2_push_event_handler("FDAL_UPDATE", {"data": {}})

    on_sensor_event.assert_awaited_once()
    assert api.sensors[TEST_SERIAL_1]["temperature"].value == PUSHED_TEMPERATURE


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("pushed_values", "value", "error", "error_type"),
    [
        pytest.param([-280], -280, True, "INVALID_TEMPERATURE", id="calibrating"),
        pytest.param([-280, 22.5], 22.5, False, None, id="calibrated"),
    ],
)
@pytest.mark.usefixtures("handler")
async def test_smart_home_calibration_push(
    api: AmazonEchoApi,
    pushed_values: list[float],
    value: float,
    error: bool,
    error_type: str | None,
) -> None:
    """A pushed calibration placeholder is an error, cleared by the next valid value."""
    for pushed_value in pushed_values:
        await api._http2_push_event_handler(
            "FDAL_UPDATE", _push(_temperature(pushed_value))
        )

    sensor = api.sensors[TEST_SERIAL_1]["temperature"]
    assert sensor.value == value
    assert sensor.error is error
    assert sensor.error_type == error_type


@pytest.mark.anyio
@pytest.mark.parametrize(
    "features",
    [
        None,
        MARKER,
        {},
        [None, MARKER, {"name": []}],
        [{"name": "temperatureSensor", "instance": {}, "properties": []}],
        [{"name": "temperatureSensor", "properties": MARKER}],
        [{"name": "temperatureSensor", "properties": [None, {"name": []}]}],
    ],
)
@pytest.mark.usefixtures("handler")
async def test_malformed_nested_push_is_ignored(
    api: AmazonEchoApi,
    debug_logs: pytest.LogCaptureFixture,
    features: object,
) -> None:
    """Malformed identifiers and containers never abort the push handler."""
    subscriber = AsyncMock()
    api.on_sensor_event.append(subscriber)
    api.on_sensor_event.freeze()
    await api._http2_push_event_handler(
        "FDAL_UPDATE", {"entity": {"id": ENDPOINT}, "data": {"features": features}}
    )
    subscriber.assert_not_awaited()
    assert api.sensors[TEST_SERIAL_1]["temperature"].value == SYNCED_TEMPERATURE
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "fields",
    [
        {"value": MARKER},
        {"value": {"value": [MARKER], "scale": "CELSIUS"}},
        {"value": {"value": True, "scale": "CELSIUS"}},
        {"value": {"value": float("inf"), "scale": "CELSIUS"}},
        {"value": {"value": float("nan"), "scale": "CELSIUS"}},
        {"value": {"value": MARKER, "scale": "CELSIUS"}},
        {"value": {"value": 20, "scale": [MARKER]}},
        {"error": MARKER},
        {"error": []},
    ],
)
async def test_bad_sensor_property_does_not_hide_valid_update(
    handler: AmazonSensorHandler,
    debug_logs: pytest.LogCaptureFixture,
    fields: dict[str, Any],
) -> None:
    """An invalid temperature cannot prevent processing another valid property."""
    malformed = _temperature(PUSHED_TEMPERATURE)
    malformed["properties"][0].update(fields)
    values = handler.parse_endpoint_state(
        ENDPOINT, _endpoint(malformed, _illuminance(POLLED_ILLUMINANCE))
    )
    assert handler.store_values(values)
    assert handler.sensors[TEST_SERIAL_1]["temperature"].value == SYNCED_TEMPERATURE
    assert handler.sensors[TEST_SERIAL_1]["illuminance"].value == POLLED_ILLUMINANCE
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_private_sensor_diagnostics_are_redacted(
    handler: AmazonSensorHandler, debug_logs: pytest.LogCaptureFixture
) -> None:
    """Remote error text, invalid timestamps and values are never logged."""
    feature = _temperature(TEMPERATURE_CALIBRATION_VALUE, MARKER)
    feature["properties"][0]["value"]["scale"] = MARKER
    _store(handler, feature)
    sensor = handler.sensors[TEST_SERIAL_1]["temperature"]
    assert sensor.error_type == "INVALID_TEMPERATURE"
    assert sensor.scale == MARKER
    assert sensor.value == TEMPERATURE_CALIBRATION_VALUE
    assert "Invalid temperature calibration value" in debug_logs.text
    feature["properties"][0]["error"] = {"type": "NOT_FOUND", "message": MARKER}
    _store(handler, feature)
    sensor = handler.sensors[TEST_SERIAL_1]["temperature"]
    assert sensor.error
    assert sensor.error_type == "NOT_FOUND"
    assert sensor.error_msg == MARKER
    assert "unparsable timeOfSample" in debug_logs.text
    assert "Error reported for sensor" in debug_logs.text
    assert MARKER not in debug_logs.text
    assert TEST_SERIAL_1 not in debug_logs.text


@pytest.mark.anyio
async def test_malformed_sensor_error_fields_are_not_coerced(
    handler: AmazonSensorHandler,
) -> None:
    """Keep the error flag, but never coerce malformed error metadata to text."""
    feature = _temperature(SYNCED_TEMPERATURE)
    feature["properties"][0]["error"] = {"type": [MARKER], "message": {}}
    _store(handler, feature)
    sensor = handler.sensors[TEST_SERIAL_1]["temperature"]
    assert sensor.error
    assert sensor.error_type is None
    assert sensor.error_msg is None


@pytest.mark.anyio
async def test_naive_timestamp_compares_as_utc(handler: AmazonSensorHandler) -> None:
    """An older zone-less sample cannot overwrite a newer zoned sample."""
    _store(handler, _temperature(PUSHED_TEMPERATURE, LATER))
    _store(handler, _temperature(SYNCED_TEMPERATURE, EARLIER.removesuffix("Z")))
    assert handler.sensors[TEST_SERIAL_1]["temperature"].value == PUSHED_TEMPERATURE


@pytest.mark.anyio
async def test_sync_malformed_endpoint_is_treated_as_missing(
    handler: AmazonSensorHandler,
    devices: dict[str, AmazonDevice],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A malformed endpoint has the same behavior as an absent endpoint."""
    handler.full_sensor_sync(devices, {ENDPOINT: cast("dict[str, Any]", MARKER)})
    assert TEST_SERIAL_1 not in handler.sensors
    assert "Devices missing from sensor sync: 1" in caplog.text
    assert MARKER not in caplog.text


@pytest.mark.anyio
async def test_new_naive_sample_retains_freshness(handler: AmazonSensorHandler) -> None:
    """A newer zone-less sample is stored as UTC and protects against stale data."""
    _store(handler, _temperature(PUSHED_TEMPERATURE, LATER.removesuffix("Z")))
    _store(handler, _temperature(SYNCED_TEMPERATURE, EARLIER))
    sensor = handler.sensors[TEST_SERIAL_1]["temperature"]
    assert sensor.value == PUSHED_TEMPERATURE
    assert sensor.time_of_sample == datetime.fromisoformat(LATER)


@pytest.mark.anyio
async def test_unknown_error_type_is_not_logged(
    handler: AmazonSensorHandler, debug_logs: pytest.LogCaptureFixture
) -> None:
    """Preserve typed error metadata in the public sensor, not the log."""
    feature = _temperature(SYNCED_TEMPERATURE)
    feature["properties"][0]["error"] = {"type": MARKER, "message": MARKER}
    _store(handler, feature)
    sensor = handler.sensors[TEST_SERIAL_1]["temperature"]
    assert sensor.error_type == MARKER
    assert sensor.error_msg == MARKER
    assert MARKER not in debug_logs.text
