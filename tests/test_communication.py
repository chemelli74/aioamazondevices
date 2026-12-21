# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the Alexa communications handler."""

from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock

import meteorjson
import pytest

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.devices import AMAZON_MANUFACTURER, DEVICE_TYPE_AQM
from aioamazondevices.exceptions import CannotRetrieveData
from aioamazondevices.structures import AmazonDevice

from .const import FIXTURES_DIR

# devices-v2 fixture (one model each), its manufacturer and whether its
# preferences are requested
DEVICES_V2_REQUESTED: dict[str, tuple[str, bool]] = {
    "alexa_app_ios": (AMAZON_MANUFACTURER, False),
    "alexa_app_pc": (AMAZON_MANUFACTURER, False),
    "echo_dot_3rd_gen": (AMAZON_MANUFACTURER, True),
    "echo_dot_5th_gen": (AMAZON_MANUFACTURER, True),
    "echo_dot_5th_gen_with_clock": (AMAZON_MANUFACTURER, True),
    "echo_pop": (AMAZON_MANUFACTURER, True),
    "fire_tv_stick_4k_2nd_gen": (AMAZON_MANUFACTURER, True),
    "lenovo_show_mode": ("Lenovo", False),
    "sony_wf_1000xm4": ("Sony", False),
    "speaker_group": (AMAZON_MANUFACTURER, False),
}
DEVICES_V2: dict[str, dict[str, Any]] = {
    name: meteorjson.loads((FIXTURES_DIR / "devices_v2" / f"{name}.json").read_text())
    for name in DEVICES_V2_REQUESTED
}
SERIAL = "REDACTED_SERIAL_01"

ANNOUNCEMENTS_ON = {"announcements": "ON"}


def _raw(model: str) -> dict[str, Any]:
    """Return the device of a devices-v2 fixture."""
    device: dict[str, Any] = DEVICES_V2[model]["devices"][0]
    return device


def _device(
    make_device: Callable[..., AmazonDevice],
    model: str,
    overrides: dict[str, Any] | None = None,
) -> AmazonDevice:
    """Build the device of a devices-v2 fixture."""
    raw = _raw(model)
    kwargs = {
        "online": raw["online"],
        "device_family": raw["deviceFamily"],
        "device_type": raw["deviceType"],
        "capabilities": raw["capabilities"],
        "manufacturer": DEVICES_V2_REQUESTED[model][0],
    }
    return make_device(raw["serialNumber"], **(kwargs | (overrides or {})))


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
        [_device(make_device, "echo_dot_3rd_gen")]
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
    devices = [_device(make_device, "echo_dot_3rd_gen")]
    expected = {SERIAL: {"announcements": "OFF"}}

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
    ("model", "requested"),
    [
        pytest.param(model, requested, id=model)
        for model, (_, requested) in DEVICES_V2_REQUESTED.items()
    ],
)
async def test_get_communication_preferences_models(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    model: str,
    requested: bool,
) -> None:
    """Preferences are only requested for models that support communications.

    The device goes through the devices-v2 filtering first, as in a refresh.
    """
    mock_json_response(DEVICES_V2[model])
    base_devices = await api._device_handler._get_base_devices_data()
    session_request = mock_json_response(_preferences("ON"))

    result = await api._communication_handler.get_communication_preferences(
        [_device(make_device, model) for _ in base_devices]
    )

    assert result == dict.fromkeys([SERIAL] * requested, ANNOUNCEMENTS_ON)
    assert session_request.await_count == requested


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("variant", "expected"),
    [
        pytest.param(
            ("echo_dot_3rd_gen", {"device_type": DEVICE_TYPE_AQM}),
            {},
            id="air-quality-monitor",
        ),
        pytest.param(
            ("echo_dot_3rd_gen", {"manufacturer": None}),
            {SERIAL: ANNOUNCEMENTS_ON},
            id="unknown-manufacturer",
        ),
    ],
)
async def test_get_communication_preferences_variant_devices(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    variant: tuple[str, dict[str, Any]],
    expected: dict[str, dict[str, str]],
) -> None:
    """Models without a fixture are handled by device type and manufacturer."""
    session_request = mock_json_response(_preferences("ON"))

    result = await api._communication_handler.get_communication_preferences(
        [_device(make_device, *variant)]
    )

    assert result == expected
    assert session_request.await_count == len(expected)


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
        [_device(make_device, "echo_dot_3rd_gen")]
    )

    assert result == {SERIAL: ANNOUNCEMENTS_ON}
