# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the Alexa communications handler."""

from collections.abc import Callable
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.devices import DEVICE_TYPE_AQM, SPEAKER_GROUP_FAMILY
from aioamazondevices.exceptions import (
    CannotAuthenticate,
    CannotConnect,
    CannotRetrieveData,
    InvalidInputError,
)
from aioamazondevices.structures import AmazonDevice, AmazonDropInStatus

from .const import TEST_DEVICE_TYPE, TEST_SERIAL_1, TEST_SERIAL_2

MARKER = "synthetic-private-communication-marker"


def _preferences(state: str) -> dict[str, Any]:
    return {
        "devicePermissionsPreferences": [
            {"devicePreference": "announcements", "state": state, "allowed": True}
        ]
    }


@pytest.mark.anyio
async def test_get_communication_preferences_fails_fast(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preference requests do not retry, as there is one for every device."""
    wrapper = api._http_wrapper
    session_request = AsyncMock(return_value=(None, None))
    monkeypatch.setattr(wrapper, "session_request", session_request)
    monkeypatch.setattr(
        wrapper, "response_to_json", AsyncMock(return_value=_preferences("ON"))
    )

    await api._communication_handler.get_communication_preferences(
        [make_device(TEST_SERIAL_1)]
    )

    session_request.assert_awaited_once()
    assert session_request.await_args is not None
    assert session_request.await_args.kwargs["fail_fast"] is True


@pytest.mark.anyio
async def test_get_communication_preferences_keeps_cached_values(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed preferences call keeps the device's previous values."""
    wrapper = api._http_wrapper
    handler = api._communication_handler
    devices = [make_device(TEST_SERIAL_1)]
    expected = {TEST_SERIAL_1: {"announcements": "OFF"}}

    monkeypatch.setattr(
        wrapper, "session_request", AsyncMock(return_value=(None, None))
    )
    monkeypatch.setattr(
        wrapper, "response_to_json", AsyncMock(return_value=_preferences("OFF"))
    )
    assert await handler.get_communication_preferences(devices) == expected

    monkeypatch.setattr(
        wrapper, "session_request", AsyncMock(side_effect=CannotRetrieveData("boom"))
    )
    assert await handler.get_communication_preferences(devices) == expected


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("device_family", "device_type"),
    [
        pytest.param(SPEAKER_GROUP_FAMILY, TEST_DEVICE_TYPE, id="speaker-group"),
        pytest.param("ECHO", DEVICE_TYPE_AQM, id="air-quality-monitor"),
    ],
)
async def test_get_communication_preferences_skips_unsupported_devices(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    device_family: str,
    device_type: str,
) -> None:
    """Unsupported devices are not requested, and later devices still are."""
    session_request = mock_json_response(_preferences("ON"))
    unsupported = make_device(
        TEST_SERIAL_1, device_family=device_family, device_type=device_type
    )

    result = await api._communication_handler.get_communication_preferences(
        [unsupported, make_device(TEST_SERIAL_2)]
    )

    assert result == {TEST_SERIAL_2: {"announcements": "ON"}}
    session_request.assert_awaited_once()


@pytest.mark.anyio
async def test_get_communication_preferences_ignores_disallowed_preferences(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """Only preferences explicitly marked as allowed are returned."""
    mock_json_response(
        {
            "devicePermissionsPreferences": [
                {"devicePreference": "announcements", "state": "ON", "allowed": True},
                {"devicePreference": "dropin", "state": "ON", "allowed": False},
                {"devicePreference": "communications", "state": "ON"},
            ]
        }
    )

    result = await api._communication_handler.get_communication_preferences(
        [make_device(TEST_SERIAL_1)]
    )

    assert result == {TEST_SERIAL_1: {"announcements": "ON"}}


@pytest.mark.anyio
@pytest.mark.parametrize("error_type", [CannotRetrieveData, ValueError])
async def test_communication_failed_read_keeps_cache_without_private_logs(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    debug_logs: pytest.LogCaptureFixture,
    error_type: type[Exception],
) -> None:
    """Retain cached settings on request or JSON failure without raw diagnostics."""
    handler = api._communication_handler
    original = {MARKER: {"announcements": "OFF"}}
    handler._communication_preferences = original
    wrapper = api._http_wrapper
    request = AsyncMock(return_value=(None, None))
    response = AsyncMock(return_value=_preferences("ON"))
    if error_type is CannotRetrieveData:
        request.side_effect = error_type(MARKER)
    else:
        response.side_effect = error_type(MARKER)
    monkeypatch.setattr(wrapper, "session_request", request)
    monkeypatch.setattr(wrapper, "response_to_json", response)

    assert (
        await handler.get_communication_preferences([make_device(MARKER)]) == original
    )
    assert handler._communication_preferences is original
    assert "Failed to refresh communications settings; using cache" in debug_logs.text
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "response",
    [
        {},
        {"devicePermissionsPreferences": None},
        {"devicePermissionsPreferences": {}},
        {"devicePermissionsPreferences": MARKER},
    ],
)
async def test_invalid_communication_envelope_preserves_cache(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
    response: dict[str, Any],
) -> None:
    """Missing or malformed collections are not successful empty responses."""
    handler = api._communication_handler
    original = {TEST_SERIAL_1: {"announcements": "OFF"}}
    handler._communication_preferences = original.copy()
    mock_json_response(response)
    assert (
        await handler.get_communication_preferences([make_device(TEST_SERIAL_1)])
        == original
    )
    assert "Invalid communications settings response; using cache" in debug_logs.text
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_communication_malformed_entries_do_not_hide_valid_entries(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Only requested preferences with allowed, textual states enter the cache."""
    valid = {"devicePreference": "communications", "state": "ON", "allowed": True}
    mock_json_response(
        {
            "devicePermissionsPreferences": [
                None,
                MARKER,
                {},
                {**valid, "devicePreference": []},
                {**valid, "devicePreference": MARKER},
                {**valid, "allowed": 1},
                {**valid, "state": None},
                {**valid, "state": []},
                {**valid, "state": True},
                {**valid, "state": " "},
                valid,
                {"devicePreference": "dropin", "state": "Home", "allowed": True},
                {"devicePreference": "announcements", "state": "OFF", "allowed": True},
            ]
        }
    )
    assert await api._communication_handler.get_communication_preferences(
        [make_device(TEST_SERIAL_1)]
    ) == {
        TEST_SERIAL_1: {
            "communications": "ON",
            "dropin": "Home",
            "announcements": "OFF",
        }
    }
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_empty_communication_collection_clears_previous_settings(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """A valid empty list still replaces the previous device settings."""
    handler = api._communication_handler
    handler._communication_preferences = {TEST_SERIAL_1: {"announcements": "OFF"}}
    mock_json_response({"devicePermissionsPreferences": []})
    assert await handler.get_communication_preferences(
        [make_device(TEST_SERIAL_1)]
    ) == {TEST_SERIAL_1: {}}


@pytest.mark.anyio
async def test_communication_failure_does_not_prevent_later_devices(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A JSON failure leaves the failed device unchanged and continues polling."""
    handler = api._communication_handler
    handler._communication_preferences = {TEST_SERIAL_1: {"announcements": "OFF"}}
    monkeypatch.setattr(
        api._http_wrapper, "session_request", AsyncMock(return_value=(None, None))
    )
    monkeypatch.setattr(
        api._http_wrapper,
        "response_to_json",
        AsyncMock(side_effect=[ValueError(MARKER), _preferences("ON")]),
    )
    assert await handler.get_communication_preferences(
        [make_device(TEST_SERIAL_1), make_device(TEST_SERIAL_2)]
    ) == {
        TEST_SERIAL_1: {"announcements": "OFF"},
        TEST_SERIAL_2: {"announcements": "ON"},
    }


@pytest.mark.anyio
@pytest.mark.parametrize("error_type", [CannotConnect, CannotAuthenticate])
async def test_communication_preserves_connection_and_auth_errors(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
) -> None:
    """Connection and authentication errors are not hidden by the cache fallback."""
    monkeypatch.setattr(
        api._http_wrapper,
        "session_request",
        AsyncMock(side_effect=error_type("Request failed")),
    )
    with pytest.raises(error_type):
        await api._communication_handler.get_communication_preferences(
            [make_device(TEST_SERIAL_1)]
        )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "origin",
    [
        "https://alexa.amazon.com",
        "http://alexa-comms-mobile-service.amazon.com",
        "https://alexa-comms-mobile-service.amazon.com/path",
    ],
)
async def test_communication_rejects_wrong_origin(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    origin: str,
) -> None:
    """Both request types require a trusted communications origin."""
    handler = api._communication_handler
    handler._communication_site = URL(origin)
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    device = make_device(TEST_SERIAL_1)
    with pytest.raises(CannotConnect):
        await handler.get_communication_preferences([device])
    with pytest.raises(CannotConnect):
        await handler.set_communication_status(device, True)
    request.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("device_type", "serial"),
    [
        ("../other", TEST_SERIAL_1),
        (TEST_DEVICE_TYPE, "../other"),
        (TEST_DEVICE_TYPE, "x%2fy"),
        (TEST_DEVICE_TYPE, "x?query"),
        (TEST_DEVICE_TYPE, ""),
        (None, TEST_SERIAL_1),
    ],
)
async def test_communication_rejects_invalid_device_identifiers(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    device_type: object,
    serial: str,
) -> None:
    """Invalid device identifiers must never become URL path components."""
    handler = api._communication_handler
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    device = make_device(serial, device_type=cast("str", device_type))
    assert await handler.get_communication_preferences([device]) == {}
    with pytest.raises(
        InvalidInputError, match="Invalid Amazon communication device identifier"
    ):
        await handler.set_communication_status(device, True)
    request.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method", "state"),
    [
        ("set_communication_status", "false"),
        ("set_announcement_status", 1),
        ("set_dropin_status", "Home"),
    ],
)
async def test_communication_rejects_invalid_state(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    state: object,
) -> None:
    """Do not coerce untrusted state values into enable or drop-in commands."""
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    with pytest.raises(InvalidInputError, match="Invalid Amazon"):
        await getattr(api._communication_handler, method)(
            make_device(TEST_SERIAL_1), state
        )
    request.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("state", list(AmazonDropInStatus))
async def test_communication_accepts_all_dropin_enum_values(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    state: AmazonDropInStatus,
) -> None:
    """All existing enum values remain valid write payloads."""
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    await api._communication_handler.set_dropin_status(
        make_device(TEST_SERIAL_1), state
    )
    request.assert_awaited_once()
    assert request.await_args is not None
    assert request.await_args.kwargs["fail_fast"] is True
    assert request.await_args.kwargs["follow_redirects"] is False
    assert request.await_args.kwargs["input_data"] == {"state": state.value}
