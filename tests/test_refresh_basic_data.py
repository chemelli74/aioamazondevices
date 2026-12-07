# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for _refresh_basic_data ordering in AmazonEchoApi."""

from collections.abc import Callable
from unittest.mock import AsyncMock

import pytest

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.structures import AmazonDevice

from .const import TEST_SERIAL_1


@pytest.mark.anyio
async def test_refresh_resolves_default_device_from_endpoint_only_account(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Endpoint-only devices (e.g. Air Quality Monitor) resolve as default device.

    Regression test: the Air Quality Monitor is created by update_devices(), so
    resolving the default device before that call aborted the whole refresh with
    NoOnlineDevicesError on accounts without an Echo device.
    """
    call_order: list[str] = []

    async def _update_devices() -> None:
        call_order.append("update_devices")
        api._device_handler._final_devices[TEST_SERIAL_1] = make_device(
            TEST_SERIAL_1, online=True
        )

    monkeypatch.setattr(api._device_handler, "update_devices", _update_devices)
    monkeypatch.setattr(api._media_handler, "update_music_providers", AsyncMock())
    monkeypatch.setattr(api._sequence_handler, "update_routines", AsyncMock())
    monkeypatch.setattr(api._todo_handler, "update_lists", AsyncMock())

    assert await api._refresh_basic_data() is True

    assert call_order == ["update_devices"]
    default_device = await api.get_default_device()
    assert default_device.serial_number == TEST_SERIAL_1

    # not due again, so no refresh and no full sensor sync
    assert await api._refresh_basic_data() is False
    assert call_order == ["update_devices"]


@pytest.mark.anyio
async def test_refresh_updates_network_info_of_refreshed_devices(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Network info is requested once a day, for the devices just refreshed."""
    device = make_device(TEST_SERIAL_1)

    async def update_devices() -> None:
        api._device_handler._final_devices[TEST_SERIAL_1] = device

    update_network_info = AsyncMock()
    monkeypatch.setattr(api._device_handler, "update_devices", update_devices)
    monkeypatch.setattr(
        api._network_handler, "update_network_info", update_network_info
    )
    monkeypatch.setattr(api._media_handler, "update_music_providers", AsyncMock())
    monkeypatch.setattr(api._sequence_handler, "update_routines", AsyncMock())
    monkeypatch.setattr(api._todo_handler, "update_lists", AsyncMock())

    await api._refresh_basic_data()
    await api._refresh_basic_data()

    update_network_info.assert_awaited_once_with([device])
