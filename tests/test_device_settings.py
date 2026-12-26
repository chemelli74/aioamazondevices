# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for applying communication settings to devices."""

import asyncio
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, Mock, call

import pytest

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.structures import AmazonDevice

from .const import TEST_SERIAL_1, TEST_SERIAL_2

COMMUNICATIONS = {TEST_SERIAL_1: {"communicationsEnabled": "true"}}


@pytest.mark.anyio
async def test_communication_settings_are_applied(
    api: AmazonEchoApi, make_device: Callable[..., AmazonDevice]
) -> None:
    """Communication settings are set, and cleared for devices without any."""
    device = make_device(TEST_SERIAL_1)
    other = make_device(TEST_SERIAL_2)
    other.communication_settings = {"communicationsEnabled": "false"}

    api._update_device_settings(
        {TEST_SERIAL_1: device, TEST_SERIAL_2: other}, COMMUNICATIONS
    )

    assert device.communication_settings == COMMUNICATIONS[TEST_SERIAL_1]
    assert other.communication_settings == {}


@pytest.mark.anyio
async def test_get_devices_data_applies_settings(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A poll applies communication settings, then sensors."""
    device = make_device(TEST_SERIAL_1)
    devices = {TEST_SERIAL_1: device}
    api._device_handler._final_devices = devices
    get_communications = AsyncMock(return_value=COMMUNICATIONS)
    update_polled_sensors = AsyncMock()
    update_online_statuses = Mock()
    monkeypatch.setattr(api, "_refresh_basic_data", AsyncMock(return_value=False))
    monkeypatch.setattr(
        api._communication_handler,
        "get_communication_preferences",
        get_communications,
    )
    monkeypatch.setattr(
        api._sensor_handler, "update_polled_sensors", update_polled_sensors
    )
    monkeypatch.setattr(
        api._sensor_handler, "update_device_online_statuses", update_online_statuses
    )

    assert await api.get_devices_data() is devices

    get_communications.assert_awaited_once_with([device])
    update_polled_sensors.assert_awaited_once_with()
    update_online_statuses.assert_called_once_with(devices)
    assert device.communication_settings == COMMUNICATIONS[TEST_SERIAL_1]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("daily_refreshed", "resync_required", "expected"),
    [
        pytest.param(False, False, ([], [call()]), id="no-full-sync"),
        pytest.param(True, False, ([], []), id="daily-refresh"),
        pytest.param(False, True, ([call()], []), id="resync-retry"),
    ],
)
async def test_get_devices_data_skips_poll_after_full_sync(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    *,
    daily_refreshed: bool,
    resync_required: bool,
    expected: tuple[list[Any], list[Any]],
) -> None:
    """A full sensor sync in the same poll makes the polled query redundant."""
    update_polled_sensors = AsyncMock()
    resync_sensors = AsyncMock()
    api._sensor_resync_required = resync_required
    monkeypatch.setattr(
        api, "_refresh_basic_data", AsyncMock(return_value=daily_refreshed)
    )
    monkeypatch.setattr(api, "_resync_sensors", resync_sensors)
    monkeypatch.setattr(
        api._notification_handler,
        "get_notifications",
        AsyncMock(return_value=({}, {})),
    )
    monkeypatch.setattr(
        api._communication_handler,
        "get_communication_preferences",
        AsyncMock(return_value={}),
    )
    monkeypatch.setattr(
        api._sensor_handler, "update_polled_sensors", update_polled_sensors
    )

    expected_resyncs, expected_polls = expected

    await api.get_devices_data()

    assert resync_sensors.await_args_list == expected_resyncs
    assert update_polled_sensors.await_args_list == expected_polls


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("resync_required", "expected"),
    [
        pytest.param(False, [], id="no-retry"),
        pytest.param(True, [call()], id="failed-fetch-retry"),
    ],
)
async def test_get_devices_data_schedules_failed_notification_sync(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    *,
    resync_required: bool,
    expected: list[Any],
) -> None:
    """A notification sync that failed is retried by the next poll.

    The poll requests the retry on a detached task rather than awaiting it:
    notifications reach consumers through their events, so the poll's return
    value gains nothing by blocking on it.
    """
    request_notification_sync = Mock()
    api._notification_resync_required = resync_required
    monkeypatch.setattr(api, "_refresh_basic_data", AsyncMock(return_value=True))
    monkeypatch.setattr(api, "_request_notification_sync", request_notification_sync)
    monkeypatch.setattr(
        api._communication_handler,
        "get_communication_preferences",
        AsyncMock(return_value={}),
    )

    await api.get_devices_data()

    assert request_notification_sync.call_args_list == expected


@pytest.mark.anyio
async def test_get_devices_data_resync_does_not_block_on_running_sync(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The poll's resync never waits on an in-progress sync, so it can't hang.

    The sync lock is held to model one in progress: the poll only requests a
    detached sync, so it returns at once rather than awaiting the lock. wait_for
    turns a regression (awaiting the sync, hence deadlock) into a failure, not a
    hang.
    """
    request_notification_sync = Mock()
    api._notification_resync_required = True
    monkeypatch.setattr(api, "_refresh_basic_data", AsyncMock(return_value=True))
    monkeypatch.setattr(api, "_request_notification_sync", request_notification_sync)
    monkeypatch.setattr(
        api._communication_handler,
        "get_communication_preferences",
        AsyncMock(return_value={}),
    )

    async with api._notification_lock:
        await asyncio.wait_for(api.get_devices_data(), timeout=1)

    request_notification_sync.assert_called_once_with()


@pytest.mark.anyio
async def test_get_devices_data_keeps_pending_notification_sync(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The poll leaves an already pending sync alone, so it is not starved.

    Requesting a sync cancel-replaces the debounce, so if the poll did so on
    every tick a burst of polls would keep cancelling the pending one before it
    fetched. A debounce already pending suppresses the request.
    """
    request_notification_sync = Mock()
    api._notification_resync_required = True

    async def pending() -> None:
        await asyncio.sleep(0)

    debounce = asyncio.get_running_loop().create_task(pending())
    api._notification_debounce_task = debounce
    monkeypatch.setattr(api, "_refresh_basic_data", AsyncMock(return_value=True))
    monkeypatch.setattr(api, "_request_notification_sync", request_notification_sync)
    monkeypatch.setattr(
        api._communication_handler,
        "get_communication_preferences",
        AsyncMock(return_value={}),
    )

    await api.get_devices_data()

    request_notification_sync.assert_not_called()
    await debounce
