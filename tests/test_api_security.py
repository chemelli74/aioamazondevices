# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Security regression tests for API input, event and settings boundaries."""

import asyncio
import os
import stat
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

import orjson
import pytest
from aiohttp import ClientSession

from aioamazondevices import api as api_module
from aioamazondevices.api import (
    SETTINGS_DEFAULT_DEVICE,
    SETTINGS_FILENAME,
    AmazonEchoApi,
)
from aioamazondevices.exceptions import (
    CannotAuthenticate,
    CannotConnect,
    CannotSetFeature,
    InvalidInputError,
    NoOnlineDevicesError,
)
from aioamazondevices.structures import (
    AmazonDevice,
    AmazonListEvent,
    AmazonListEventType,
    AmazonSaveDataConfig,
)

MARKER = "synthetic-marker"
PRIVATE_MODE = 0o600


@pytest.mark.anyio
async def test_login_data_copied_on_input(
    client_session: ClientSession, tmp_path: Path
) -> None:
    """Session refreshes must not mutate the caller's nested token snapshot."""
    stored: dict[str, Any] = {
        "site": "https://www.amazon.com",
        "website_cookies": {"token": MARKER},
        "device_info": {"device_serial_number": MARKER},
    }
    api = AmazonEchoApi(
        client_session,
        "test@example.invalid",
        "",
        login_data=stored,
        save_data=AmazonSaveDataConfig(path=tmp_path),
    )
    internal = api._session_state_data.login_stored_data
    updated_cookie = "updated"
    updated_value = "new"
    internal["website_cookies"]["token"] = updated_cookie
    internal["access_token"] = updated_value
    assert stored == {
        "site": "https://www.amazon.com",
        "website_cookies": {"token": MARKER},
        "device_info": {"device_serial_number": MARKER},
    }
    await api.stop_http2_processing()
    assert not client_session.closed


@pytest.mark.anyio
async def test_invalid_site_not_logged(
    client_session: ClientSession, tmp_path: Path, debug_logs: pytest.LogCaptureFixture
) -> None:
    """Untrusted stored sites must not appear in debug output."""
    with pytest.raises(CannotConnect):
        AmazonEchoApi(
            client_session,
            "test@example.invalid",
            "",
            login_data={
                "site": f"https://example.invalid/{MARKER}",
                "device_info": {"device_serial_number": MARKER},
            },
            save_data=AmazonSaveDataConfig(path=tmp_path),
        )
    assert MARKER not in debug_logs.text


@pytest.mark.parametrize(
    "body",
    [
        b"{}",
        b'{"default_device":[]}',
        b'{"default_device":{}}',
        b'{"default_device":" "}',
        b"x" * (64 * 1024 + 1),
    ],
)
def test_invalid_settings_ignored(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, body: bytes
) -> None:
    """Reject invalid serials and excessive files without disclosing their path."""
    path = tmp_path / MARKER
    path.write_bytes(body)
    assert api_module._read_settings(path) == {}
    assert "Ignoring invalid settings file" in caplog.text
    assert MARKER not in caplog.text


def test_read_settings_only_known_field(tmp_path: Path) -> None:
    """Ignore unrelated keys without persisting or returning them."""
    path = tmp_path / SETTINGS_FILENAME
    path.write_bytes(orjson.dumps({SETTINGS_DEFAULT_DEVICE: "device", "token": MARKER}))
    assert api_module._read_settings(path) == {SETTINGS_DEFAULT_DEVICE: "device"}


@pytest.mark.skipif(os.name != "posix", reason="POSIX symlink semantics")
def test_settings_symlink_rejected(tmp_path: Path) -> None:
    """Do not read or overwrite a target reached via the settings symlink."""
    target = tmp_path / "target.json"
    data = orjson.dumps({SETTINGS_DEFAULT_DEVICE: MARKER})
    target.write_bytes(data)
    path = tmp_path / SETTINGS_FILENAME
    path.symlink_to(target)
    assert api_module._read_settings(path) == {}
    with pytest.raises(OSError, match="Invalid settings destination"):
        api_module._write_settings(path, {SETTINGS_DEFAULT_DEVICE: "device"})
    assert path.is_symlink()
    assert target.read_bytes() == data


@pytest.mark.skipif(os.name != "posix", reason="POSIX FIFO semantics")
def test_settings_fifo_rejected(tmp_path: Path) -> None:
    """Never wait for a writer on a FIFO supplied as the settings file."""
    path = tmp_path / SETTINGS_FILENAME
    os.mkfifo(path)
    assert api_module._read_settings(path) == {}
    with pytest.raises(OSError, match="Invalid settings destination"):
        api_module._write_settings(path, {SETTINGS_DEFAULT_DEVICE: "device"})
    assert stat.S_ISFIFO(path.lstat().st_mode)


def test_settings_changed_after_lstat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify the opened descriptor too, not only the path's initial type."""
    path = tmp_path / SETTINGS_FILENAME
    path.write_bytes(b"{}")
    with monkeypatch.context() as patch:
        patch.setattr(api_module.os, "fstat", lambda _fd: SimpleNamespace(st_mode=0))
        assert api_module._read_settings(path) == {}


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_atomic_settings_replacement(tmp_path: Path) -> None:
    """Replace a legacy file with a private file, without rewriting the old inode."""
    path = tmp_path / SETTINGS_FILENAME
    old = orjson.dumps({SETTINGS_DEFAULT_DEVICE: "old"})
    path.write_bytes(old)
    path.chmod(0o644)
    with path.open("rb") as previous:
        api_module._write_settings(
            path, {SETTINGS_DEFAULT_DEVICE: "new", "token": MARKER}
        )
        assert previous.read() == old
    assert stat.S_IMODE(path.stat().st_mode) == PRIVATE_MODE
    assert orjson.loads(path.read_bytes()) == {SETTINGS_DEFAULT_DEVICE: "new"}
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("serial", [None, " ", "x" * (64 * 1024 + 1)])
def test_invalid_settings_not_written(tmp_path: Path, serial: object) -> None:
    """Reject invalid or oversized settings without creating a file."""
    path = tmp_path / SETTINGS_FILENAME
    with pytest.raises(InvalidInputError):
        api_module._write_settings(path, {SETTINGS_DEFAULT_DEVICE: serial})
    assert not path.exists()


def test_failed_settings_write_removes_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Remove a partial temporary file without replacing existing settings."""
    path = tmp_path / SETTINGS_FILENAME
    old = orjson.dumps({SETTINGS_DEFAULT_DEVICE: "old"})
    path.write_bytes(old)
    temporary = tmp_path / "temporary"
    temporary.write_bytes(b"partial")
    file = MagicMock()
    file.name = str(temporary)
    file.__enter__.return_value = file
    file.write.side_effect = OSError("write failed")
    monkeypatch.setattr(
        api_module.tempfile, "NamedTemporaryFile", MagicMock(return_value=file)
    )
    with pytest.raises(OSError, match="write failed"):
        api_module._write_settings(path, {SETTINGS_DEFAULT_DEVICE: "new"})
    file.__exit__.assert_called_once()
    assert path.read_bytes() == old
    assert not temporary.exists()


@pytest.mark.anyio
async def test_failed_replace_preserves_settings(
    api: AmazonEchoApi,
    tmp_path: Path,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed atomic replacement keeps the old file and in-memory default."""
    old_device = make_device("old")
    await api.set_default_device(old_device)
    path = tmp_path / SETTINGS_FILENAME
    old = await asyncio.to_thread(path.read_bytes)
    monkeypatch.setattr(Path, "replace", MagicMock(side_effect=OSError(MARKER)))
    with pytest.raises(
        InvalidInputError, match="Unable to persist device settings"
    ) as caught:
        await api.set_default_device(make_device("new"))
    assert MARKER not in str(caught.value)
    assert caught.value.__context__ is None
    assert api._default_device_serial == "old"
    assert await asyncio.to_thread(path.read_bytes) == old
    assert await asyncio.to_thread(lambda: list(tmp_path.iterdir())) == [path]


@pytest.mark.anyio
async def test_missing_default_has_safe_error(api: AmazonEchoApi) -> None:
    """Missing default device does not expose a serial through KeyError."""
    api._default_device_serial = MARKER
    with pytest.raises(NoOnlineDevicesError) as exc_info:
        await api.get_default_device()
    assert exc_info.value.devices_count == len(api._device_handler.devices)
    assert MARKER not in str(exc_info.value)


@pytest.mark.anyio
async def test_push_logs_do_not_include_payload_or_unknown_type(
    api: AmazonEchoApi, debug_logs: pytest.LogCaptureFixture
) -> None:
    """Unknown event names and payload values are not diagnostics."""
    await api._http2_push_event_handler(MARKER, {"unknown": MARKER})
    await api._handle_smart_home_event({"entity": MARKER})
    await api._handle_dnd_event({"enabled": MARKER})
    await api._handle_item_change_event({"listId": MARKER})
    await api._handle_item_change_event(
        {"listId": MARKER, "listItemId": MARKER, "eventName": MARKER}
    )
    assert MARKER not in debug_logs.text


@pytest.mark.parametrize("doppler", [None, [], MARKER, {"deviceSerialNumber": []}])
@pytest.mark.anyio
async def test_malformed_doppler_ignored(api: AmazonEchoApi, doppler: object) -> None:
    """Malformed device identifiers cannot be used as cache keys."""
    api._device_volumes_initialized = True
    await api._handle_volume_change_event({"dopplerId": doppler, "volumeSetting": 10})
    await api._handle_dnd_event({"dopplerId": doppler, "enabled": True})
    assert not api._media_handler._device_volumes
    assert not api._dnd_handler.dnd_states


@pytest.mark.parametrize(
    ("volume", "muted"),
    [(True, False), ("10", False), (101, False), (10, MARKER)],
)
@pytest.mark.anyio
async def test_invalid_volume_event_ignored(
    api: AmazonEchoApi, volume: object, muted: object, caplog: pytest.LogCaptureFixture
) -> None:
    """Invalid volume values are not cached or logged verbatim."""
    api._device_volumes_initialized = True
    await api._handle_volume_change_event(
        {
            "dopplerId": {"deviceSerialNumber": MARKER},
            "volumeSetting": volume,
            "isMuted": muted,
        }
    )
    assert not api._media_handler._device_volumes
    assert MARKER not in caplog.text


@pytest.mark.anyio
async def test_nullable_volume_event_preserved(api: AmazonEchoApi) -> None:
    """Missing volume and mute values retain their existing optional semantics."""
    api._device_volumes_initialized = True
    await api._handle_volume_change_event(
        {"dopplerId": {"deviceSerialNumber": "device"}}
    )
    state = api._media_handler._device_volumes["device"]
    assert state.volume is None
    assert state.is_muted is None


@pytest.mark.anyio
async def test_missing_todo_item_is_ignored(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A removed item between push and fetch does not cause a raw KeyError."""
    callback = AsyncMock()
    api.on_todo_event.append(callback)
    api.on_todo_event.freeze()
    monkeypatch.setattr(api, "get_todo_list_items", AsyncMock(return_value={}))
    await api._handle_item_change_event(
        {"listId": MARKER, "listItemId": MARKER, "eventName": "itemUpdated"}
    )
    callback.assert_not_awaited()


@pytest.mark.anyio
async def test_todo_emit_not_logged(
    api: AmazonEchoApi, debug_logs: pytest.LogCaptureFixture
) -> None:
    """Subscribers get the original event, but log output never contains it."""
    callback = AsyncMock()
    api.on_todo_event.append(callback)
    api.on_todo_event.freeze()
    event = AmazonListEvent(MARKER, MARKER, AmazonListEventType.DELETED)
    await api._emit_todo_event(event)
    callback.assert_awaited_once_with(event)
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_background_notification_failure_is_safe(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A detached notification task consumes the exception and remains retryable."""
    monkeypatch.setattr(api_module, "NOTIFICATION_DEBOUNCE_DELAY", 0)
    monkeypatch.setattr(
        api._notification_handler,
        "get_notifications",
        AsyncMock(side_effect=RuntimeError(MARKER)),
    )
    api.on_notification_event.append(AsyncMock())
    api.on_notification_event.freeze()
    await api._handle_notification_change_event()
    task = api._notification_debounce_task
    assert task is not None
    await task
    assert api._notification_resync_required
    assert not api._notification_lock.locked()
    assert "Notification push sync failed" in caplog.text
    assert MARKER not in caplog.text


@pytest.mark.anyio
async def test_resync_failure_logs_exclude_details(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Reconnect failures log the operation, not a remote exception."""
    for name in ("_resync_sensors", "sync_dnd_state", "sync_media_state"):
        mock = AsyncMock(side_effect=RuntimeError(MARKER))
        mock.__name__ = name
        monkeypatch.setattr(api, name, mock)
    await api._resync_after_reconnect()
    assert api._sensor_resync_required
    assert MARKER not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


@pytest.mark.anyio
async def test_stop_failure_still_drains_tasks(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed transport stop still cancels API-owned tasks; the error propagates."""
    transport = MagicMock()
    transport.stop_processing = AsyncMock(side_effect=CannotConnect("stop failed"))
    monkeypatch.setattr(api, "_http2_client", transport)
    api.on_notification_event.append(AsyncMock())
    api.on_notification_event.freeze()
    await api._handle_notification_change_event()
    task = api._notification_debounce_task
    assert task is not None
    with pytest.raises(CannotConnect, match="stop failed"):
        await api.stop_http2_processing()
    assert task.done()
    assert api._notification_debounce_task is None
    assert not api._notification_tasks


@pytest.mark.parametrize("volume", [True, 1.5, "10", -1])
@pytest.mark.anyio
async def test_public_volume_invalid_type(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    volume: object,
) -> None:
    """Do not send unsupported volume types as commands."""
    send = AsyncMock()
    monkeypatch.setattr(api._sequence_handler, "send_message", send)
    with pytest.raises(InvalidInputError, match="Volume must be between"):
        await api.set_device_volume(make_device(MARKER), cast("int", volume))
    send.assert_not_awaited()


@pytest.mark.anyio
async def test_missing_cluster_member_blocks_dispatch(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing cluster member raises without leaking its ID or sending a subset."""
    device = make_device("device")
    device.device_cluster_members = {"device": None, MARKER: None}
    api._device_handler._final_devices = {"device": device}
    send = AsyncMock()
    monkeypatch.setattr(api._sequence_handler, "send_message", send)
    with pytest.raises(
        InvalidInputError, match="Device cluster member is unavailable"
    ) as caught:
        await api.call_alexa_sound(device, "sound")
    assert MARKER not in str(caught.value)
    send.assert_not_awaited()


@pytest.mark.parametrize(
    "params",
    [
        (None, "op", None, None),
        ("f", "", None, None),
        ("f", "op", None, []),
        ("f", "op", [], None),
    ],
)
@pytest.mark.anyio
async def test_feature_rejects_malformed_params(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    params: tuple[Any, Any, Any, Any],
) -> None:
    """Malformed feature inputs are rejected before reaching the request handler."""
    device = make_device(MARKER)
    device.endpoint_id = MARKER
    send = AsyncMock()
    monkeypatch.setattr(api._feature_handler, "set_feature", send)
    feature, operation, payload, instance = params
    with pytest.raises(
        CannotSetFeature, match="Invalid feature operation parameters"
    ) as caught:
        await api.call_feature_operation(device, feature, operation, payload, instance)
    assert MARKER not in str(caught.value)
    send.assert_not_awaited()


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"site": MARKER},
        {"device_info": []},
        {"device_info": {"device_serial_number": " "}},
    ],
)
def test_invalid_stored_login_data(data: object) -> None:
    """Reject non-object data and missing or malformed registration identifiers."""
    with pytest.raises(CannotAuthenticate) as caught:
        api_module._copy_login_data(data)
    assert MARKER not in str(caught.value)


def test_empty_stored_login_data() -> None:
    """An empty stored object retains the fresh-login behavior."""
    assert api_module._copy_login_data({}) == {}


@pytest.mark.anyio
async def test_invalid_music_provider_type(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reject malformed provider IDs before calling the media handler."""
    send = AsyncMock()
    monkeypatch.setattr(api._sequence_handler, "send_message", send)
    with pytest.raises(
        InvalidInputError, match="Requested music provider is not available"
    ):
        await api.call_alexa_music(make_device(MARKER), "song", cast("str", []))
    send.assert_not_awaited()


@pytest.mark.anyio
async def test_invalid_info_skill_type(
    api: AmazonEchoApi, make_device: Callable[..., AmazonDevice]
) -> None:
    """Reject non-string skill identifiers with a fixed message."""
    with pytest.raises(InvalidInputError, match="Unsupported info skill"):
        await api.call_alexa_info_skill(make_device(MARKER), cast("str", []))


def test_settings_directory_rejected(tmp_path: Path) -> None:
    """A directory is not a valid settings file or write destination."""
    path = tmp_path / SETTINGS_FILENAME
    path.mkdir()
    assert api_module._read_settings(path) == {}
    with pytest.raises(OSError, match="Invalid settings destination"):
        api_module._write_settings(path, {SETTINGS_DEFAULT_DEVICE: "device"})
    assert path.is_dir()
