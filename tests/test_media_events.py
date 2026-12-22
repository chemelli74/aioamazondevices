# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the session-based media state handling in AmazonMediaHandler."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import AsyncMock

import pytest

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.structures import (
    AmazonDevice,
    AmazonMediaState,
    AmazonVolumeState,
)

from .const import (
    TEST_SERIAL_1,
    TEST_SERIAL_2,
    TEST_SERIAL_GROUP,
    TEST_SESSION_1,
    TEST_SESSION_2,
)

VOLUME = AmazonVolumeState(30, False)


def _now_playing(state: str) -> dict[str, Any]:
    """Build a nowPlayingData block with the given player state."""
    return {
        "playerState": state,
        "mainArt": {"largeUrl": "https://example.com/art.jpg"},
        "infoText": {"title": "Song", "subText1": "Artist", "subText2": "Album"},
        "transport": {
            "next": "ENABLED",
            "previous": "DISABLED",
            "playPause": "ENABLED",
            "seekForward": "ENABLED",
            "seekBackward": "HIDDEN",
            "shuffle": "ENABLED",
            "repeat": "DISABLED",
        },
        "progress": {"mediaLength": 245500, "mediaProgress": 61999},
        "provider": {
            "providerName": "Amazon Music",
            "providerLogo": {"url": "https://example.com/logo.png"},
        },
    }


def _session(
    session_id: str,
    serials: list[str],
    *,
    state: str = "PLAYING",
    group: tuple[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Build one mediaSessionList entry.

    ``serials`` are individual endpoints. ``group`` adds a cluster endpoint as
    ``(group_serial, member_serials)``.
    """
    endpoints: list[dict[str, Any]] = [
        {"id": {"deviceSerialNumber": serial}} for serial in serials
    ]
    if group is not None:
        group_serial, members = group
        endpoints.append(
            {
                "id": {"deviceSerialNumber": group_serial},
                "memberList": [{"deviceSerialNumber": member} for member in members],
            }
        )
    return {
        "taskSessionId": session_id,
        "endpointList": endpoints,
        "nowPlayingData": _now_playing(state),
    }


def _now_playing_event(session_id: str, state: str) -> dict[str, Any]:
    """Build a NotifyNowPlayingUpdated push payload."""
    return {
        "update": {
            "type": "SessionUpdate",
            "taskSessionId": session_id,
            "update": {
                "type": "NotifyNowPlayingUpdated",
                "nowPlayingData": _now_playing(state),
            },
        },
        "name": "NotifyNowPlayingUpdated",
    }


@pytest.fixture
def loaded_devices(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, AmazonDevice]:
    """Two media devices, with a single PLAYING session on SERIAL_1."""
    devices = {
        TEST_SERIAL_1: make_device(TEST_SERIAL_1, media_player_supported=True),
        TEST_SERIAL_2: make_device(TEST_SERIAL_2, media_player_supported=True),
    }
    api._device_handler._final_devices = devices
    monkeypatch.setattr(
        api._media_handler,
        "_fetch_media_sessions",
        AsyncMock(return_value=[_session(TEST_SESSION_1, [TEST_SERIAL_1])]),
    )
    return devices


@pytest.mark.anyio
@pytest.mark.usefixtures("loaded_devices")
async def test_media_sessions_event_tracks_sessions_and_states(
    api: AmazonEchoApi,
) -> None:
    """The event syncs sessions and resolves per-device states, idle ones empty."""
    await api._handle_media_sessions_updated_event()

    sessions = api._media_handler.media_sessions
    assert list(sessions) == [TEST_SESSION_1]
    assert sessions[TEST_SESSION_1].device_serials == [TEST_SERIAL_1]

    states = await api._media_handler.media_states
    assert states[TEST_SERIAL_1].player_state == "PLAYING"
    assert states[TEST_SERIAL_2].player_state is None


@pytest.mark.anyio
@pytest.mark.usefixtures("loaded_devices")
async def test_media_sessions_event_emits_to_subscribers(api: AmazonEchoApi) -> None:
    """The resolved media state is emitted to subscribers."""
    received: list[dict[str, AmazonMediaState]] = []

    async def on_media_state(media_states: dict[str, AmazonMediaState]) -> None:
        received.append(media_states)

    api.on_media_state_event.append(on_media_state)
    api.on_media_state_event.freeze()

    await api._handle_media_sessions_updated_event()

    states = await api._media_handler.media_states
    assert received == [states]


@pytest.mark.anyio
async def test_group_session_maps_members_and_group_serial(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A group session's state is applied to each member and the group serial."""
    devices = {
        serial: make_device(serial, media_player_supported=True)
        for serial in (TEST_SERIAL_1, TEST_SERIAL_2, TEST_SERIAL_GROUP)
    }
    api._device_handler._final_devices = devices
    monkeypatch.setattr(
        api._media_handler,
        "_fetch_media_sessions",
        AsyncMock(
            return_value=[
                _session(
                    TEST_SESSION_1,
                    [TEST_SERIAL_1, TEST_SERIAL_2],
                    group=(TEST_SERIAL_GROUP, [TEST_SERIAL_1, TEST_SERIAL_2]),
                )
            ]
        ),
    )

    await api._handle_media_sessions_updated_event()

    states = await api._media_handler.media_states
    assert states[TEST_SERIAL_1].player_state == "PLAYING"
    assert states[TEST_SERIAL_2].player_state == "PLAYING"
    assert states[TEST_SERIAL_GROUP].player_state == "PLAYING"


@pytest.mark.anyio
@pytest.mark.usefixtures("loaded_devices")
async def test_now_playing_event_updates_known_session_without_fetch(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A known session is updated in place, with no further endpoint fetch."""
    await api._handle_media_sessions_updated_event()

    fetch = AsyncMock()
    monkeypatch.setattr(api._media_handler, "_fetch_media_sessions", fetch)

    await api._handle_now_playing_updated_event(
        _now_playing_event(TEST_SESSION_1, "PAUSED")
    )

    fetch.assert_not_awaited()
    states = await api._media_handler.media_states
    assert states[TEST_SERIAL_1].player_state == "PAUSED"


@pytest.mark.anyio
@pytest.mark.usefixtures("loaded_devices")
async def test_now_playing_event_unknown_session_resyncs(api: AmazonEchoApi) -> None:
    """A now playing event for an unknown session falls back to a full sync."""
    await api._handle_now_playing_updated_event(
        _now_playing_event("unknown-session", "PLAYING")
    )

    # the full sync (loaded_devices fetch) learned the real session
    assert list(api._media_handler.media_sessions) == [TEST_SESSION_1]
    states = await api._media_handler.media_states
    assert states[TEST_SERIAL_1].player_state == "PLAYING"


@pytest.mark.anyio
@pytest.mark.usefixtures("loaded_devices")
async def test_now_playing_event_resyncs_when_not_initialized(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A now playing event is not trusted against a stale session cache.

    After a reconnect resync fails ``_media_state_initialized`` stays False, so
    a membership change missed while disconnected could leave the cache naming
    the wrong devices. The handler must run a full sync before applying the
    update rather than resolving it against the stale serials.
    """
    # Prime the cache with the pre-change membership (session on SERIAL_1).
    await api._handle_media_sessions_updated_event()
    assert api._media_handler.media_sessions[TEST_SESSION_1].device_serials == [
        TEST_SERIAL_1
    ]

    # A failed reconnect resync leaves the flag cleared, and while disconnected
    # the session moved to SERIAL_2.
    api._media_state_initialized = False
    fetch = AsyncMock(return_value=[_session(TEST_SESSION_1, [TEST_SERIAL_2])])
    monkeypatch.setattr(api._media_handler, "_fetch_media_sessions", fetch)

    await api._handle_now_playing_updated_event(
        _now_playing_event(TEST_SESSION_1, "PLAYING")
    )

    # The full sync ran and picked up the new membership instead of trusting
    # the stale serials.
    fetch.assert_awaited_once()
    states = await api._media_handler.media_states
    assert states[TEST_SERIAL_2].player_state == "PLAYING"
    assert states[TEST_SERIAL_1].player_state is None


@pytest.mark.anyio
@pytest.mark.usefixtures("loaded_devices")
async def test_media_sessions_event_failure_clears_initialized_flag(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed sessions sync leaves the flag cleared so the cache is re-synced.

    The failed fetch keeps the stale session cache in place, so the flag must
    not stay True: the next now-playing push has to run a full sync before
    applying the update rather than trusting the stale serials.
    """
    # Prime the cache and the flag with a successful sync (session on SERIAL_1).
    await api._handle_media_sessions_updated_event()
    primed = bool(api._media_state_initialized)
    assert primed

    # The next sessions sync fails while the session has moved to SERIAL_2.
    failing_fetch = AsyncMock(side_effect=RuntimeError("boom"))
    monkeypatch.setattr(api._media_handler, "_fetch_media_sessions", failing_fetch)

    with pytest.raises(RuntimeError, match="boom"):
        await api._handle_media_sessions_updated_event()

    after_failure = bool(api._media_state_initialized)
    assert not after_failure

    # A following now-playing push is not trusted against the stale cache: it
    # runs a full sync, which now picks up the new membership.
    recovered_fetch = AsyncMock(
        return_value=[_session(TEST_SESSION_1, [TEST_SERIAL_2])]
    )
    monkeypatch.setattr(api._media_handler, "_fetch_media_sessions", recovered_fetch)

    await api._handle_now_playing_updated_event(
        _now_playing_event(TEST_SESSION_1, "PLAYING")
    )

    recovered_fetch.assert_awaited_once()
    states = await api._media_handler.media_states
    assert states[TEST_SERIAL_2].player_state == "PLAYING"
    assert states[TEST_SERIAL_1].player_state is None


@pytest.mark.anyio
@pytest.mark.usefixtures("loaded_devices")
async def test_overlapping_sync_failure_does_not_keep_flag_set(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A completed sync must not leave the flag True for a failed overlapping one.

    Sync A finishes with a pre-change snapshot while sync B -- launched for a
    later membership change -- is still waiting on the media lock. A setting the
    flag True must not mask B's failure: once B's refresh fails the flag has to
    end up False, so the next now-playing push runs a full sync rather than
    trusting A's stale serials.
    """
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_success(_device: AmazonDevice) -> list[dict[str, Any]]:
        # Sync A: a pre-change snapshot that succeeds once released.
        started.set()
        await release.wait()
        return [_session(TEST_SESSION_1, [TEST_SERIAL_1])]

    async def failing(_device: AmazonDevice) -> list[dict[str, Any]]:
        # Sync B: the refresh meant to pick up the newer membership fails.
        raise RuntimeError("boom")

    responses = iter((slow_success, failing))

    async def fetch_media_sessions(device: AmazonDevice) -> list[dict[str, Any]]:
        return await next(responses)(device)

    monkeypatch.setattr(
        api._media_handler, "_fetch_media_sessions", fetch_media_sessions
    )

    # Sync A takes the lock and parks mid-fetch.
    sync_a = asyncio.create_task(api._sync_media_state())
    await started.wait()

    # Sync B starts, clears the flag, and blocks on the lock behind A.
    sync_b = asyncio.create_task(api._sync_media_state())
    await asyncio.sleep(0)

    # A completes and sets the flag True; B then fails under the lock.
    release.set()
    await sync_a
    with pytest.raises(RuntimeError, match="boom"):
        await sync_b

    # B's failure wins: the flag is cleared even though A succeeded, and the
    # cache still holds A's pre-change snapshot (so the next push resyncs).
    assert api._media_state_initialized is False
    assert api._media_handler.media_sessions[TEST_SESSION_1].device_serials == [
        TEST_SERIAL_1
    ]


@pytest.mark.anyio
async def test_playing_session_takes_priority_over_paused(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When a device is in two sessions, the PLAYING one wins."""
    devices = {
        TEST_SERIAL_1: make_device(TEST_SERIAL_1, media_player_supported=True),
    }
    api._device_handler._final_devices = devices
    monkeypatch.setattr(
        api._media_handler,
        "_fetch_media_sessions",
        AsyncMock(
            return_value=[
                _session(TEST_SESSION_1, [TEST_SERIAL_1], state="PLAYING"),
                _session(TEST_SESSION_2, [TEST_SERIAL_1], state="PAUSED"),
            ]
        ),
    )

    await api._handle_media_sessions_updated_event()

    states = await api._media_handler.media_states
    assert states[TEST_SERIAL_1].player_state == "PLAYING"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "event",
    [
        pytest.param(
            lambda api: api._handle_media_sessions_updated_event(), id="sessions"
        ),
        pytest.param(
            lambda api: api._handle_now_playing_updated_event(
                _now_playing_event(TEST_SESSION_1, "PLAYING")
            ),
            id="now-playing",
        ),
    ],
)
async def test_event_skipped_before_devices_load(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    event: Callable[[AmazonEchoApi], Awaitable[None]],
) -> None:
    """A push event before the device list is loaded does nothing."""
    sync = AsyncMock()
    apply = AsyncMock()
    monkeypatch.setattr(api._media_handler, "sync_media_state", sync)
    monkeypatch.setattr(api._media_handler, "apply_now_playing_update", apply)

    await event(api)

    sync.assert_not_awaited()
    apply.assert_not_awaited()


@pytest.mark.anyio
async def test_media_state_not_overwritten_by_in_flight_sync(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A sync started mid-sync survives the stale response of the first one."""
    devices = {TEST_SERIAL_1: make_device(TEST_SERIAL_1, media_player_supported=True)}

    started = asyncio.Event()
    release = asyncio.Event()

    async def stale_sessions() -> list[dict[str, Any]]:
        # Snapshot taken before the push event: old state.
        started.set()
        await release.wait()
        return [_session(TEST_SESSION_1, [TEST_SERIAL_1], state="PAUSED")]

    async def fresh_sessions() -> list[dict[str, Any]]:
        return [_session(TEST_SESSION_1, [TEST_SERIAL_1], state="PLAYING")]

    responses = iter((stale_sessions, fresh_sessions))

    async def fetch_media_sessions(_device: AmazonDevice) -> list[dict[str, Any]]:
        return await next(responses)()

    monkeypatch.setattr(
        api._media_handler, "_fetch_media_sessions", fetch_media_sessions
    )

    sync_task = asyncio.create_task(api._media_handler.sync_media_state(devices))
    await started.wait()

    # The push event lands while the first sync response is still in flight.
    event_task = asyncio.create_task(api._media_handler.sync_media_state(devices))
    await asyncio.sleep(0)

    release.set()
    await asyncio.gather(sync_task, event_task)

    states = await api._media_handler.media_states
    assert states[TEST_SERIAL_1].player_state == "PLAYING"


@pytest.mark.anyio
async def test_sync_media_state_emits_volumes_and_media_states(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A full sync emits the device volumes and then the media states."""

    async def sync_device_volumes() -> None:
        api._media_handler.update_cached_device_volume(TEST_SERIAL_1, VOLUME)

    monkeypatch.setattr(api._media_handler, "sync_device_volumes", sync_device_volumes)
    monkeypatch.setattr(api._media_handler, "sync_media_state", AsyncMock())

    received: list[tuple[str, dict[str, Any]]] = []

    async def on_volume_state(volumes: dict[str, AmazonVolumeState]) -> None:
        received.append(("volume", volumes))

    async def on_media_state(media_states: dict[str, AmazonMediaState]) -> None:
        received.append(("media", media_states))

    api.on_volume_state_event.append(on_volume_state)
    api.on_volume_state_event.freeze()
    api.on_media_state_event.append(on_media_state)
    api.on_media_state_event.freeze()

    await api.sync_media_state()

    assert api._device_volumes_initialized
    assert received == [("volume", {TEST_SERIAL_1: VOLUME}), ("media", {})]
