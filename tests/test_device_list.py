# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the GraphQL driven device list."""

from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import AsyncMock

import pytest
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.devices import (
    DEVICE_TYPE_AQM,
    DEVICE_TYPE_THERMOSTAT,
    DEVICE_TYPES_TO_IGNORE,
    SPEAKER_GROUP_FAMILY,
)
from aioamazondevices.const.http import ARRAY_WRAPPER
from aioamazondevices.exceptions import CannotConnect, CannotRetrieveData
from aioamazondevices.implementation import device as device_module
from aioamazondevices.implementation.device import AmazonDeviceHandler
from aioamazondevices.structures import AmazonDeviceFeature

from .const import TEST_CUSTOMER_ID, TEST_SERIAL_1, TEST_SERIAL_2, TEST_SERIAL_GROUP

TEST_SERIAL_AQM = "AQM-1"
TEST_SERIAL_THERMOSTAT = "THERMOSTAT-1"
MARKER = "synthetic-device-marker"

# the autouse fixture below replaces the lookup, keep the real one to test it
_get_endpoints_features = AmazonDeviceHandler._get_endpoints_features


def _text(value: str | None) -> dict[str, Any]:
    return {"value": {"text": value}}


def _base_device(
    serial_number: str,
    *,
    device_type: str = "ECHO_TYPE",
    device_family: str | None = "ECHO",
    capabilities: list[str] | None = None,
    cluster_members: list[str] | None = None,
) -> dict[str, Any]:
    """Build a raw `api/devices-v2/device` entry."""
    return {
        "accountName": f"Device {serial_number}",
        "capabilities": capabilities
        if capabilities is not None
        else ["MICROPHONE", "AUDIO_PLAYER"],
        "deviceFamily": device_family,
        "deviceType": device_type,
        "deviceOwnerCustomerId": TEST_CUSTOMER_ID,
        "serialNumber": serial_number,
        "clusterMembers": cluster_members,
        "parentClusters": [],
        "online": True,
        "softwareVersion": "1234",
        "deviceTypeFriendlyName": None,
    }


def _endpoint(
    serial_number: str,
    *,
    device_type: str = "ECHO_TYPE",
    model: str | None = "Echo Dot (5th Gen)",
    manufacturer: str = "Amazon",
    display_category: str = "ALEXA_VOICE_ENABLED",
) -> dict[str, Any]:
    """Build a GraphQL endpoint entry."""
    return {
        "endpointId": f"endpoint-{serial_number}",
        "displayCategories": {
            "all": [{"value": display_category}],
            "primary": {"value": display_category},
        },
        "friendlyNameObject": _text(f"Device {serial_number}"),
        "manufacturer": _text(manufacturer),
        "model": _text(model),
        "serialNumber": _text(serial_number),
        "softwareVersion": _text("1234"),
        "legacyIdentifiers": {
            "dmsIdentifier": {"deviceType": _text(device_type)},
            "chrsIdentifier": {"entityId": f"entity-{serial_number}"},
        },
    }


def _patch_sources(
    monkeypatch: pytest.MonkeyPatch,
    handler: AmazonDeviceHandler,
    devices_endpoints: dict[str, dict[str, Any]],
    base_devices: dict[str, dict[str, Any]],
) -> None:
    """Replace the two data sources of the device handler."""
    monkeypatch.setattr(
        handler,
        "_get_devices_endpoint_data",
        AsyncMock(return_value=devices_endpoints),
    )
    monkeypatch.setattr(
        handler,
        "_get_base_devices_data",
        AsyncMock(return_value=base_devices),
    )


def _feature(**overrides: object) -> AmazonDeviceFeature:
    """Build a feature with empty defaults, overriding the given fields."""
    fields: dict[str, Any] = {
        "supported_operations": [],
        "properties": [],
        "supported_modes": {},
        "friendly_name": None,
        "minimum_value": None,
        "maximum_value": None,
        "precision": None,
        "unit_of_measure": None,
        "raw_configuration": {},
        "sensor_keys": {},
    }
    return AmazonDeviceFeature(**(fields | overrides))


@pytest.fixture(autouse=True)
def endpoints_features(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """Replace the endpoint features lookup, returning no features by default."""
    get_endpoints_features = AsyncMock(return_value={})
    monkeypatch.setattr(
        AmazonDeviceHandler, "_get_endpoints_features", get_endpoints_features
    )
    return get_endpoints_features


@pytest.mark.anyio
async def test_graphql_drives_the_device_list(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only endpoints backed by devices-v2 data become voice devices."""
    handler = api._device_handler
    _patch_sources(
        monkeypatch,
        handler,
        devices_endpoints={
            TEST_SERIAL_1: _endpoint(TEST_SERIAL_1),
            # endpoint without devices-v2 data and unknown on its own
            "UNKNOWN": _endpoint("UNKNOWN"),
        },
        base_devices={
            TEST_SERIAL_1: _base_device(TEST_SERIAL_1),
            # known to devices-v2 but not exposed as an endpoint
            TEST_SERIAL_2: _base_device(TEST_SERIAL_2),
        },
    )

    await handler.update_devices()

    assert list(handler.devices) == [TEST_SERIAL_1]

    device = handler.devices[TEST_SERIAL_1]
    assert device.endpoint_id == f"endpoint-{TEST_SERIAL_1}"
    assert device.entity_id == f"entity-{TEST_SERIAL_1}"
    assert device.model == "Echo Dot"
    assert device.hardware_version == "5th Gen"
    assert device.manufacturer == "Amazon"
    assert device.primary_display_category == "ALEXA_VOICE_ENABLED"
    assert device.media_player_supported
    assert device.voice_control_supported


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("serial_number", "device_type", "model"),
    [
        pytest.param(
            TEST_SERIAL_AQM,
            DEVICE_TYPE_AQM,
            "Amazon Smart Air Quality Monitor",
            id="air-quality",
        ),
        pytest.param(
            TEST_SERIAL_THERMOSTAT, DEVICE_TYPE_THERMOSTAT, "s6ed3r", id="thermostat"
        ),
    ],
)
async def test_endpoint_only_devices_are_created(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    serial_number: str,
    device_type: str,
    model: str,
) -> None:
    """Devices that exist in the GraphQL data only are still created."""
    handler = api._device_handler
    _patch_sources(
        monkeypatch,
        handler,
        devices_endpoints={
            serial_number: _endpoint(
                serial_number,
                device_type=device_type,
                model=model,
            )
        },
        base_devices={},
    )

    await handler.update_devices()

    device = handler.devices[serial_number]
    assert device.device_type == device_type
    assert device.device_family == "Endpoint Only"
    assert device.manufacturer == "Amazon"
    assert device.model == model
    assert device.software_version == "1234"
    assert not device.voice_control_supported
    assert device.endpoint_id == f"endpoint-{serial_number}"


@pytest.mark.anyio
async def test_speaker_groups_are_added_from_devices_v2(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Speaker groups have no endpoint, so they come from devices-v2 data."""
    handler = api._device_handler
    _patch_sources(
        monkeypatch,
        handler,
        devices_endpoints={TEST_SERIAL_1: _endpoint(TEST_SERIAL_1)},
        base_devices={
            TEST_SERIAL_1: _base_device(TEST_SERIAL_1),
            TEST_SERIAL_GROUP: _base_device(
                TEST_SERIAL_GROUP,
                device_type="GROUP_TYPE",
                device_family=SPEAKER_GROUP_FAMILY,
                cluster_members=[TEST_SERIAL_1],
            ),
        },
    )

    await handler.update_devices()

    group = handler.devices[TEST_SERIAL_GROUP]
    assert group.device_family == SPEAKER_GROUP_FAMILY
    assert not group.voice_control_supported
    assert group.endpoint_id is None
    assert group.entity_id is None
    # no endpoint means no display category
    assert group.primary_display_category == "UNKNOWN"
    # cluster member device types are backfilled
    assert group.device_cluster_members == {TEST_SERIAL_1: "ECHO_TYPE"}
    # speaker groups have no endpoint to query sensors on
    assert group.endpoint_id is None


@pytest.mark.anyio
async def test_device_without_a_family_is_unknown(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A devices-v2 device with no family is unknown, not endpoint only."""
    handler = api._device_handler
    _patch_sources(
        monkeypatch,
        handler,
        devices_endpoints={TEST_SERIAL_1: _endpoint(TEST_SERIAL_1)},
        base_devices={TEST_SERIAL_1: _base_device(TEST_SERIAL_1, device_family=None)},
    )

    await handler.update_devices()

    assert handler.devices[TEST_SERIAL_1].device_family == "Unknown"


@pytest.mark.anyio
async def test_unsupported_endpoint_only_device_is_skipped(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Endpoint-only devices of an unhandled device type are not created."""
    handler = api._device_handler
    _patch_sources(
        monkeypatch,
        handler,
        devices_endpoints={
            TEST_SERIAL_AQM: _endpoint(
                TEST_SERIAL_AQM,
                device_type="ACME_AIR_QUALITY_MONITOR",
                manufacturer="ACME",
            )
        },
        base_devices={},
    )

    await handler.update_devices()

    assert not handler.devices


@pytest.mark.anyio
async def test_endpoint_data_reads_a_single_endpoints_list(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """All devices are returned as one list, keyed by serial number."""
    handler = api._device_handler
    app_endpoint = _endpoint("APP-1")
    app_endpoint["alexaEnabledMetadata"] = {"category": "APP"}
    serial_less_endpoint = _endpoint("NO-SERIAL")
    serial_less_endpoint["serialNumber"] = None
    response = {
        "data": {
            "listEndpoints": {
                "endpoints": [
                    _endpoint(TEST_SERIAL_1),
                    _endpoint(TEST_SERIAL_AQM, device_type=DEVICE_TYPE_AQM),
                    app_endpoint,
                    serial_less_endpoint,
                ]
            }
        }
    }
    mock_json_response(response)

    devices_endpoints = await handler._get_devices_endpoint_data()

    assert list(devices_endpoints) == [TEST_SERIAL_1, TEST_SERIAL_AQM]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response", "message"),
    [
        pytest.param(
            {"errors": [{"message": "Boom", "path": ["listEndpoints"]}]},
            "Error running query: QUERY_DEVICE_DATA",
            id="graphql-errors",
        ),
        pytest.param(
            {"data": {"listEndpoints": None}},
            "Malformed endpoint data received",
            id="malformed",
        ),
        pytest.param(
            {"data": {"listEndpoints": {"endpoints": []}}},
            "",
            id="no-endpoints",
        ),
        pytest.param(
            {
                "data": {
                    "listEndpoints": {
                        "endpoints": [
                            {**_endpoint("NO-SERIAL"), "serialNumber": None},
                            {
                                **_endpoint("APP-1"),
                                "alexaEnabledMetadata": {"category": "APP"},
                            },
                        ]
                    }
                }
            },
            "",
            id="no-usable-endpoints",
        ),
    ],
)
async def test_bad_endpoint_data_response_raises(
    api: AmazonEchoApi,
    caplog: pytest.LogCaptureFixture,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    response: dict[str, Any],
    message: str,
) -> None:
    """GraphQL errors and malformed or empty data fail the refresh."""
    mock_json_response(response)

    with pytest.raises(CannotRetrieveData):
        await api._device_handler._get_devices_endpoint_data()
    assert message in caplog.text


@pytest.mark.anyio
async def test_devices_v2_data_enriches_the_endpoint_device(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Voice specific data comes from devices-v2, the rest from the endpoint."""
    handler = api._device_handler
    base_device = _base_device(
        TEST_SERIAL_1,
        capabilities=["MICROPHONE", "REMINDERS", "SUPPORTS_SOFTWARE_VERSION"],
    )
    base_device["accountName"] = "This Device"
    # only used when the endpoint reports no model at all
    base_device["deviceTypeFriendlyName"] = "Echo Show 8 (2nd Gen)"
    _patch_sources(
        monkeypatch,
        handler,
        devices_endpoints={TEST_SERIAL_1: _endpoint(TEST_SERIAL_1, model=None)},
        base_devices={TEST_SERIAL_1: base_device},
    )

    await handler.update_devices()

    device = handler.devices[TEST_SERIAL_1]
    # devices-v2 only
    assert device.capabilities == [
        "MICROPHONE",
        "REMINDERS",
        "SUPPORTS_SOFTWARE_VERSION",
    ]
    assert device.device_family == "ECHO"
    assert device.notifications_supported
    assert not device.media_player_supported
    # a device without an endpoint model falls back to the friendly name
    assert device.model == "Echo Show 8"
    assert device.hardware_version == "2nd Gen"
    # the endpoint wins over devices-v2 for everything both of them have
    assert device.account_name == f"Device {TEST_SERIAL_1}"
    assert device.endpoint_id == f"endpoint-{TEST_SERIAL_1}"
    assert device.entity_id == f"entity-{TEST_SERIAL_1}"
    assert device.manufacturer == "Amazon"
    assert device.software_version == "1234"


@pytest.mark.anyio
async def test_known_devices_survive_a_failed_endpoint_lookup(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed GraphQL call fails the refresh, keeping the devices we know."""
    handler = api._device_handler
    _patch_sources(
        monkeypatch,
        handler,
        devices_endpoints={TEST_SERIAL_1: _endpoint(TEST_SERIAL_1)},
        base_devices={TEST_SERIAL_1: _base_device(TEST_SERIAL_1)},
    )
    await handler.update_devices()
    known_devices = handler.devices
    assert list(known_devices) == [TEST_SERIAL_1]

    # the GraphQL call now fails, devices-v2 is still fine
    base_devices = AsyncMock(return_value={TEST_SERIAL_1: _base_device(TEST_SERIAL_1)})
    monkeypatch.setattr(handler, "_get_base_devices_data", base_devices)
    monkeypatch.setattr(
        handler,
        "_get_devices_endpoint_data",
        AsyncMock(side_effect=CannotRetrieveData("No device endpoint data received")),
    )

    with pytest.raises(CannotRetrieveData):
        await handler.update_devices()

    assert handler.devices == known_devices
    base_devices.assert_not_awaited()


@pytest.mark.anyio
async def test_features_are_read_for_the_built_devices(
    api: AmazonEchoApi,
    endpoints_features: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Feature properties are split by sensor template, by name and instance."""
    handler = api._device_handler
    range_configuration = {
        "friendlyName": _text("Fan level"),
        "supportedRange": {"minimumValue": 1, "maximumValue": 10, "precision": 1},
        "unitOfMeasure": _text("Alexa.Unit.Percent"),
        "presets": None,
    }
    # light modes have numeric IDs, only the friendly names are meaningful
    mode_configuration = {
        "friendlyName": _text("Mode"),
        "order": "UNORDERED",
        "modeOptions": [
            {"value": "4", "modeResources": {"friendlyName": _text("Campfire")}},
            {"value": "6", "modeResources": {"friendlyName": _text("Christmas")}},
            # options without a friendly name fall back to the ID
            {"value": "3", "modeResources": None},
        ],
    }
    features: list[dict[str, Any]] = [
        {
            "name": "power",
            "instance": None,
            "operations": [{"name": "turnOn"}, {"name": "turnOff"}],
            "configuration": None,
        },
        {
            "name": "mode",
            "instance": "1",
            "operations": [{"name": "setMode"}],
            "configuration": mode_configuration,
        },
        {
            "name": "thermostat",
            "instance": None,
            "operations": None,
            "configuration": {"supportedModes": ["HEAT", "OFF"]},
        },
        {
            "name": "range",
            "instance": "Fan.Level",
            "operations": [{"name": "setRangeValue"}],
            "configuration": range_configuration,
        },
        # common sensor features are supported on every device type
        {
            "name": "temperatureSensor",
            "instance": None,
            "properties": [{"name": "temperature"}],
            "configuration": None,
        },
        # only the templated properties of a feature are supported
        {
            "name": "motionSensor",
            "instance": None,
            "properties": [{"name": "detectionState"}, {"name": "sensitivity"}],
            "configuration": None,
        },
        # features without a name are skipped
        {"name": None, "instance": None, "operations": None, "configuration": None},
    ]
    aqm_features: list[dict[str, Any]] = [
        # an instance with a specific sensor template for the device type
        {"name": "range", "instance": "4", "properties": [{"name": "rangeValue"}]},
        # the same feature on an instance without one
        {"name": "range", "instance": "1", "properties": [{"name": "rangeValue"}]},
    ]
    _patch_sources(
        monkeypatch,
        handler,
        devices_endpoints={
            TEST_SERIAL_1: _endpoint(TEST_SERIAL_1),
            TEST_SERIAL_AQM: _endpoint(TEST_SERIAL_AQM, device_type=DEVICE_TYPE_AQM),
            "UNKNOWN": _endpoint("UNKNOWN"),
        },
        base_devices={TEST_SERIAL_1: _base_device(TEST_SERIAL_1)},
    )
    endpoints_features.return_value = {
        f"endpoint-{TEST_SERIAL_1}": {
            "endpointId": f"endpoint-{TEST_SERIAL_1}",
            "features": features,
        },
        f"endpoint-{TEST_SERIAL_AQM}": {
            "endpointId": f"endpoint-{TEST_SERIAL_AQM}",
            "features": aqm_features,
        },
    }

    await handler.update_devices()

    # only the devices we build are queried
    endpoints_features.assert_awaited_once_with(
        [f"endpoint-{TEST_SERIAL_1}", f"endpoint-{TEST_SERIAL_AQM}"]
    )

    assert handler.devices[TEST_SERIAL_1].features == {
        "temperatureSensor": {
            "": _feature(
                properties=["temperature"], sensor_keys={"temperature": "temperature"}
            )
        },
        "motionSensor": {
            "": _feature(
                properties=["detectionState"],
                sensor_keys={"detectionState": "detectionState"},
            )
        },
    }
    assert handler.devices[TEST_SERIAL_1].unsupported_features == {
        "motionSensor": {"": _feature(properties=["sensitivity"])},
        "power": {"": _feature(supported_operations=["turnOn", "turnOff"])},
        "mode": {
            "1": _feature(
                supported_operations=["setMode"],
                supported_modes={"4": "Campfire", "6": "Christmas", "3": "3"},
                friendly_name="Mode",
                raw_configuration=mode_configuration,
            )
        },
        "thermostat": {
            "": _feature(
                supported_modes={"HEAT": "HEAT", "OFF": "OFF"},
                raw_configuration={"supportedModes": ["HEAT", "OFF"]},
            )
        },
        "range": {
            "Fan.Level": _feature(
                supported_operations=["setRangeValue"],
                friendly_name="Fan level",
                minimum_value=1,
                maximum_value=10,
                precision=1,
                unit_of_measure="Alexa.Unit.Percent",
                raw_configuration=range_configuration,
            )
        },
    }
    assert handler.devices[TEST_SERIAL_AQM].features == {
        "range": {
            "4": _feature(
                properties=["rangeValue"], sensor_keys={"rangeValue": "Humidity"}
            )
        },
    }
    assert handler.devices[TEST_SERIAL_AQM].unsupported_features == {
        "range": {"1": _feature(properties=["rangeValue"])},
    }


@pytest.mark.anyio
async def test_known_features_survive_a_failed_features_lookup(
    api: AmazonEchoApi,
    endpoints_features: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed features lookup must not drop the features we already know."""
    handler = api._device_handler
    _patch_sources(
        monkeypatch,
        handler,
        devices_endpoints={TEST_SERIAL_1: _endpoint(TEST_SERIAL_1)},
        base_devices={TEST_SERIAL_1: _base_device(TEST_SERIAL_1)},
    )
    endpoints_features.return_value = {
        f"endpoint-{TEST_SERIAL_1}": {
            "features": [{"name": "power", "operations": [{"name": "turnOn"}]}],
        }
    }
    await handler.update_devices()
    known_device = handler.devices[TEST_SERIAL_1]
    assert known_device.features == {}
    assert known_device.unsupported_features == {
        "power": {"": _feature(supported_operations=["turnOn"])}
    }

    endpoints_features.return_value = {}
    await handler.update_devices()

    device = handler.devices[TEST_SERIAL_1]
    assert device.features == known_device.features
    assert device.unsupported_features == known_device.unsupported_features


@pytest.mark.anyio
async def test_endpoints_features_are_keyed_by_endpoint_id(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Endpoint features are read from the wrapped GraphQL response."""
    handler = api._device_handler
    endpoint = {"endpointId": f"endpoint-{TEST_SERIAL_1}", "features": []}
    response = {
        ARRAY_WRAPPER: [
            {
                "data": {
                    "listEndpoints": {
                        "endpoints": [endpoint, {"endpointId": None, "features": []}]
                    }
                }
            }
        ]
    }
    session_request = mock_json_response(response)

    endpoints_features = await _get_endpoints_features(
        handler, [f"endpoint-{TEST_SERIAL_1}"]
    )

    assert endpoints_features == {f"endpoint-{TEST_SERIAL_1}": endpoint}
    assert session_request.await_args
    payload = session_request.await_args.kwargs["input_data"]
    assert payload[0]["variables"] == {"endpointIds": [f"endpoint-{TEST_SERIAL_1}"]}


@pytest.mark.anyio
@pytest.mark.parametrize(
    "response",
    [
        pytest.param(
            {ARRAY_WRAPPER: [{"errors": [{"message": "boom", "path": ["x"]}]}]},
            id="graphql-errors",
        ),
        pytest.param({}, id="empty-response"),
        pytest.param({ARRAY_WRAPPER: [{"data": None}]}, id="null-data"),
        pytest.param(
            {ARRAY_WRAPPER: [{"data": {"listEndpoints": None}}]},
            id="null-list-endpoints",
        ),
        pytest.param(
            {ARRAY_WRAPPER: [{"data": {"listEndpoints": {"endpoints": []}}}]},
            id="no-endpoints",
        ),
    ],
)
async def test_bad_endpoints_features_response_raises(
    api: AmazonEchoApi,
    response: dict[str, Any],
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """GraphQL errors and malformed or empty data fail the refresh."""
    handler = api._device_handler
    mock_json_response(response)

    with pytest.raises(CannotRetrieveData):
        await _get_endpoints_features(handler, ["endpoint-1"])


@pytest.mark.anyio
async def test_no_endpoints_skips_the_features_request(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing is requested when there are no endpoints to query."""
    handler = api._device_handler
    session_request = AsyncMock()
    monkeypatch.setattr(handler._http_wrapper, "session_request", session_request)

    assert await _get_endpoints_features(handler, []) == {}
    session_request.assert_not_awaited()


@pytest.mark.anyio
async def test_base_devices_data_skips_unusable_devices(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Empty, ignored and microphone-less devices are left out of devices-v2 data."""
    device = _base_device(TEST_SERIAL_1)
    mock_json_response(
        {
            "devices": [
                {},
                _base_device("IGNORED", device_type=DEVICE_TYPES_TO_IGNORE[0]),
                _base_device("NO-MIC", capabilities=["AUDIO_PLAYER"]),
                device,
            ]
        }
    )

    assert await api._device_handler._get_base_devices_data() == {TEST_SERIAL_1: device}


@pytest.mark.anyio
async def test_device_diagnostics_do_not_log_private_metadata(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Unknown models and skipped endpoints do not expose names or type IDs."""
    handler = api._device_handler
    _patch_sources(
        monkeypatch,
        handler,
        devices_endpoints={
            TEST_SERIAL_1: _endpoint(TEST_SERIAL_1, device_type=MARKER, model=None),
            MARKER: _endpoint(MARKER),
        },
        base_devices={TEST_SERIAL_1: _base_device(TEST_SERIAL_1, device_type=MARKER)},
    )
    await handler.update_devices()
    assert handler.devices[TEST_SERIAL_1].device_type == MARKER
    assert "Unknown device type:" in debug_logs.text
    assert "Unknown-Device-Types" in debug_logs.text
    assert "Skipping endpoint without devices-v2 data" in debug_logs.text
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "response",
    [
        pytest.param({}, id="missing-devices"),
        pytest.param({"devices": None}, id="null-devices"),
        pytest.param({"devices": {"name": MARKER}}, id="non-array-devices"),
    ],
)
async def test_invalid_base_devices_envelope(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
    response: dict[str, Any],
) -> None:
    """A malformed device collection fails without reporting response contents."""
    mock_json_response(response)
    with pytest.raises(
        CannotRetrieveData, match="Invalid Amazon devices response"
    ) as caught:
        await api._device_handler._get_base_devices_data()
    assert MARKER not in str(caught.value)
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_malformed_base_devices_do_not_hide_valid_devices(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Skip malformed entries and never log the name of a skipped device."""
    valid = _base_device(TEST_SERIAL_1)
    mock_json_response(
        {
            "devices": [
                None,
                MARKER,
                {"serialNumber": [], "deviceType": "ECHO_TYPE"},
                {**_base_device(MARKER), "deviceType": {}},
                {**_base_device(MARKER), "capabilities": "MICROPHONE"},
                _base_device(MARKER, capabilities=["AUDIO_PLAYER"]),
                valid,
            ]
        }
    )
    assert await api._device_handler._get_base_devices_data() == {TEST_SERIAL_1: valid}
    assert "Skipping device without microphone capabilities" in debug_logs.text
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_malformed_endpoint_metadata_is_not_used_as_key(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """Skip invalid serials and accept a valid endpoint with optional bad metadata."""
    valid = {**_endpoint(TEST_SERIAL_1), "alexaEnabledMetadata": [MARKER]}
    mock_json_response(
        {
            "data": {
                "listEndpoints": {
                    "endpoints": [
                        {**_endpoint(MARKER), "serialNumber": {"value": {"text": []}}},
                        {**_endpoint(MARKER), "serialNumber": {"value": MARKER}},
                        {**_endpoint(MARKER), "serialNumber": "wrong"},
                        {**_endpoint(MARKER), "serialNumber": _text(" ")},
                        valid,
                    ]
                }
            }
        }
    )
    assert await api._device_handler._get_devices_endpoint_data() == {
        TEST_SERIAL_1: valid
    }


@pytest.mark.anyio
async def test_malformed_device_fields_are_not_coerced(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    endpoints_features: AsyncMock,
) -> None:
    """Malformed optional fields cannot become keys, flags or dataclass text."""
    endpoint = _endpoint(TEST_SERIAL_1)
    endpoint.update(
        {
            "endpointId": [MARKER],
            "friendlyNameObject": [MARKER],
            "displayCategories": {"primary": {"value": [MARKER]}},
            "legacyIdentifiers": {
                "dmsIdentifier": [],
                "chrsIdentifier": {"entityId": []},
            },
            "model": {"value": {"text": []}},
            "manufacturer": {"value": {"text": {}}},
            "softwareVersion": {"value": "wrong"},
        }
    )
    base = _base_device(TEST_SERIAL_1)
    base.update(
        {
            "accountName": [],
            "deviceFamily": {},
            "capabilities": ["MICROPHONE", "SUPPORTS_SOFTWARE_VERSION", []],
            "deviceOwnerCustomerId": {},
            "deviceTypeFriendlyName": [],
            "softwareVersion": [],
            "clusterMembers": [TEST_SERIAL_1],
            "parentClusters": MARKER,
            "online": "false",
        }
    )
    handler = api._device_handler
    _patch_sources(
        monkeypatch, handler, {TEST_SERIAL_1: endpoint}, {TEST_SERIAL_1: base}
    )
    await handler.update_devices()
    endpoints_features.assert_awaited_once_with([])
    device = handler.devices[TEST_SERIAL_1]
    assert device.account_name == ""
    assert device.device_type == "ECHO_TYPE"
    assert device.device_family == "Unknown"
    assert device.primary_display_category == "UNKNOWN"
    assert device.capabilities == ["MICROPHONE", "SUPPORTS_SOFTWARE_VERSION"]
    assert device.device_cluster_members == {TEST_SERIAL_1: "ECHO_TYPE"}
    assert device.parent_clusters == []
    assert not device.online
    assert device.endpoint_id is None
    assert device.entity_id is None
    assert device.model is None
    assert device.software_version is None
    assert device.manufacturer is None


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(None, id="null"),
        pytest.param({}, id="object"),
        pytest.param(MARKER, id="text"),
    ],
)
def test_non_array_features_ignored(value: object) -> None:
    """Do not iterate a malformed features container as a collection."""
    assert device_module._parse_features({"features": value}, "ECHO_TYPE") == ({}, {})


def test_malformed_feature_fields_are_filtered() -> None:
    """Keep valid property and mode metadata while skipping invalid entries."""
    configuration: dict[str, Any] = {
        "modeOptions": [None, {"value": []}, {"value": "valid", "modeResources": []}],
        "supportedRange": {"minimumValue": True, "maximumValue": "9", "precision": 0.5},
        "friendlyName": {"value": {"text": []}},
        "unitOfMeasure": [MARKER],
    }
    supported, unsupported = device_module._parse_features(
        {
            "features": [
                None,
                {"name": []},
                {"name": "invalid-instance", "instance": [MARKER]},
                {
                    "name": "range",
                    "instance": "test-range",
                    "properties": [None, {"name": []}, {"name": "rangeValue"}],
                    "operations": [None, {"name": []}, {"name": "setRangeValue"}],
                    "configuration": configuration,
                },
                {"name": "mode", "configuration": {"supportedModes": [[], "ON", " "]}},
                {
                    "name": "power",
                    "configuration": [],
                    "properties": MARKER,
                    "operations": {},
                },
            ]
        },
        "ECHO_TYPE",
    )
    assert supported == {}
    assert unsupported == {
        "range": {
            "test-range": _feature(
                properties=["rangeValue"],
                supported_operations=["setRangeValue"],
                supported_modes={"valid": "valid"},
                precision=0.5,
                raw_configuration=configuration,
            )
        },
        "mode": {
            "": _feature(
                supported_modes={"ON": "ON"},
                raw_configuration={"supportedModes": [[], "ON", " "]},
            )
        },
        "power": {"": _feature()},
    }


@pytest.mark.anyio
async def test_unrequested_endpoint_features_are_ignored(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Do not insert unsolicited or malformed endpoint IDs into the state cache."""
    valid = {"endpointId": TEST_SERIAL_1, "features": []}
    mock_json_response(
        {
            ARRAY_WRAPPER: [
                {
                    "data": {
                        "listEndpoints": {
                            "endpoints": [
                                {"endpointId": [MARKER], "features": []},
                                {"endpointId": MARKER, "features": []},
                                valid,
                            ]
                        }
                    }
                }
            ]
        }
    )
    assert await _get_endpoints_features(api._device_handler, [TEST_SERIAL_1]) == {
        TEST_SERIAL_1: valid
    }


@pytest.mark.anyio
@pytest.mark.parametrize("method", ["base", "endpoints", "features"])
async def test_device_queries_reject_wrong_origin(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    """All device discovery requests are constrained to the Alexa role."""
    monkeypatch.setattr(
        type(api._session_state_data),
        "alexa_website_url",
        property(lambda _: URL("https://www.amazon.com")),
    )
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    handler = api._device_handler
    queries: dict[str, Callable[[], Awaitable[dict[str, dict[str, Any]]]]] = {
        "base": handler._get_base_devices_data,
        "endpoints": handler._get_devices_endpoint_data,
        "features": lambda: _get_endpoints_features(handler, [TEST_SERIAL_1]),
    }
    with pytest.raises(CannotConnect):
        await queries[method]()
    request.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "members",
    [
        pytest.param([TEST_SERIAL_1, {}], id="invalid-member"),
        pytest.param(MARKER, id="non-array"),
    ],
)
async def test_invalid_cluster_membership_preserves_previous_devices(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    members: object,
) -> None:
    """Never replace known devices with a partial speaker group membership."""
    handler = api._device_handler
    endpoints = {TEST_SERIAL_1: _endpoint(TEST_SERIAL_1)}
    base = _base_device(TEST_SERIAL_1)
    _patch_sources(monkeypatch, handler, endpoints, {TEST_SERIAL_1: base})
    await handler.update_devices()
    known = handler.devices
    base["clusterMembers"] = members
    with pytest.raises(
        CannotRetrieveData, match="Invalid Amazon device cluster membership"
    ):
        await handler.update_devices()
    assert handler.devices is known


def test_empty_cluster_membership_preserves_self_target() -> None:
    """An explicitly empty membership retains the existing single-device default."""
    assert device_module._cluster_members([], TEST_SERIAL_1) == {TEST_SERIAL_1: None}
