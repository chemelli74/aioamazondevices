# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the media player features of AmazonMediaHandler and AmazonEchoApi."""

import dataclasses
from collections.abc import Callable
from http import HTTPMethod
from typing import Any
from unittest.mock import AsyncMock, call

import pytest
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.devices import SPEAKER_GROUP_FAMILY
from aioamazondevices.const.http import (
    ARRAY_WRAPPER,
    URI_DEVICE_VOLUMES,
    URI_MEDIA_CONTROL,
    URI_MEDIA_STATE,
    URI_MUSIC_PROVIDERS,
)
from aioamazondevices.exceptions import InvalidInputError
from aioamazondevices.implementation.media import AmazonMediaHandler
from aioamazondevices.structures import (
    AmazonDevice,
    AmazonMediaControls,
    AmazonMediaSession,
    AmazonMediaState,
    AmazonMusicProvider,
    AmazonSequenceType,
    AmazonVolumeState,
)

from .const import (
    TEST_MUSIC_PROVIDER_ID,
    TEST_SERIAL_1,
    TEST_SERIAL_2,
    TEST_SERIAL_3,
    TEST_SERIAL_GROUP,
    TEST_SESSION_1,
)

EMPTY_MEDIA_STATE = AmazonMediaState(
    player_state=None,
    now_playing_url=None,
    now_playing_title=None,
    now_playing_line1=None,
    now_playing_line2=None,
    next_enabled=False,
    previous_enabled=False,
    pause_enabled=False,
    seek_forward_enabled=False,
    seek_back_enabled=False,
    shuffle_enabled=False,
    shuffle_on=False,
    repeat_enabled=False,
    media_length=None,
    media_position=None,
    media_position_updated_at=None,
    media_provider=None,
    media_provider_url=None,
)


def _music_provider(
    provider_id: str | None,
    *,
    display_name: str = "Provider",
    availability: str = "AVAILABLE",
    supported: tuple[str, ...] = (AmazonSequenceType.Music,),
) -> dict[str, Any]:
    """Build a music provider entry as returned by the behaviors API."""
    return {
        "id": provider_id,
        "displayName": display_name,
        "availability": availability,
        "supportedProperties": list(supported),
        "providerData": {
            "isDefaultMusicProvider": provider_id == TEST_MUSIC_PROVIDER_ID
        },
    }


@pytest.mark.anyio
async def test_music_providers_are_fetched_once_and_filtered(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Only available music providers with an id and a name are kept."""
    session_request = mock_json_response(
        {
            ARRAY_WRAPPER: [
                _music_provider(TEST_MUSIC_PROVIDER_ID, display_name="Amazon Music"),
                _music_provider("SPOTIFY", display_name="Spotify"),
                _music_provider("NOT_MUSIC", supported=("Alexa.Other",)),
                _music_provider(None),
                _music_provider("NO_NAME", display_name=""),
                _music_provider("OFFLINE", availability="UNAVAILABLE"),
            ]
        }
    )
    handler = api._media_handler

    providers = await handler.music_providers
    assert await handler.music_providers is providers

    assert providers == {
        TEST_MUSIC_PROVIDER_ID: AmazonMusicProvider(
            provider_id=TEST_MUSIC_PROVIDER_ID,
            provider_name="Amazon Music",
            availability="AVAILABLE",
            default_provider=True,
        ),
        "SPOTIFY": AmazonMusicProvider(
            provider_id="SPOTIFY",
            provider_name="Spotify",
            availability="AVAILABLE",
            default_provider=False,
        ),
    }
    session_request.assert_awaited_once_with(
        method=HTTPMethod.GET,
        url=URL.joinpath(
            handler._session_state_data.alexa_website_url, URI_MUSIC_PROVIDERS
        ).with_query({"skillId": "amzn1.ask.1p.music"}),
    )


@pytest.mark.anyio
async def test_device_volumes_are_fetched_once(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Device volumes are synced on first access and then served from cache."""
    session_request = mock_json_response(
        {
            "volumes": [
                {"dsn": TEST_SERIAL_1, "speakerVolume": 30, "speakerMuted": False},
                {"dsn": TEST_SERIAL_2, "speakerVolume": 0, "speakerMuted": True},
            ]
        }
    )
    handler = api._media_handler

    volumes = await handler.device_volumes
    assert await handler.device_volumes is volumes

    assert volumes == {
        TEST_SERIAL_1: AmazonVolumeState(30, False),
        TEST_SERIAL_2: AmazonVolumeState(0, True),
    }
    session_request.assert_awaited_once_with(
        method=HTTPMethod.GET,
        url=URL.joinpath(
            handler._session_state_data.alexa_website_url, URI_DEVICE_VOLUMES
        ),
    )


@pytest.mark.anyio
async def test_sync_device_volumes_without_volumes_clears_cache(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """A response with no volumes list replaces the cache with an empty one."""
    mock_json_response({})
    handler = api._media_handler
    handler.update_cached_device_volume(TEST_SERIAL_1, AmazonVolumeState(10, False))

    await handler.sync_device_volumes()

    assert handler._device_volumes == {}


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("member_volumes", "expected"),
    [
        pytest.param(
            {
                TEST_SERIAL_1: AmazonVolumeState(50, False),
                TEST_SERIAL_2: AmazonVolumeState(33, True),
            },
            AmazonVolumeState(41, False),
            id="floored-average-partly-muted",
        ),
        pytest.param(
            {
                TEST_SERIAL_1: AmazonVolumeState(20, True),
                TEST_SERIAL_2: AmazonVolumeState(40, True),
            },
            AmazonVolumeState(30, True),
            id="all-muted",
        ),
        pytest.param(
            {
                TEST_SERIAL_1: AmazonVolumeState(20, False),
                TEST_SERIAL_2: AmazonVolumeState(None, True),
            },
            AmazonVolumeState(20, False),
            id="member-without-volume-ignored",
        ),
        pytest.param(
            {TEST_SERIAL_1: AmazonVolumeState(None, False)},
            None,
            id="no-member-volumes",
        ),
        pytest.param({}, None, id="no-cached-members"),
    ],
)
async def test_update_cached_speaker_group_volume(
    api: AmazonEchoApi,
    member_volumes: dict[str, AmazonVolumeState],
    expected: AmazonVolumeState | None,
) -> None:
    """The group volume is the floored member average, muted only if all are."""
    handler = api._media_handler
    for serial, volume in member_volumes.items():
        handler.update_cached_device_volume(serial, volume)

    handler.update_cached_speaker_group_volume(
        TEST_SERIAL_GROUP, [TEST_SERIAL_1, TEST_SERIAL_2]
    )

    assert handler._device_volumes.get(TEST_SERIAL_GROUP) == expected


@pytest.mark.anyio
async def test_fetch_media_sessions_returns_session_list(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
) -> None:
    """The raw media session list is returned and the request is well formed."""
    media_device = make_device(TEST_SERIAL_1, media_player_supported=True)
    session_payload = {
        "taskSessionId": TEST_SESSION_1,
        "endpointList": [{"id": {"deviceSerialNumber": TEST_SERIAL_1}}],
        "nowPlayingData": {"playerState": "PLAYING"},
    }
    session_request = mock_json_response({"mediaSessionList": [session_payload]})
    handler = api._media_handler

    sessions = await handler._fetch_media_sessions(media_device)

    assert sessions == [session_payload]
    session_request.assert_awaited_once_with(
        method=HTTPMethod.GET,
        url=URL.joinpath(
            handler._session_state_data.alexa_website_url, URI_MEDIA_STATE
        ).with_query(
            {
                "deviceSerialNumber": TEST_SERIAL_1,
                "deviceType": media_device.device_type,
            }
        ),
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "response",
    [
        pytest.param({}, id="missing"),
        pytest.param({"mediaSessionList": None}, id="null"),
    ],
)
async def test_fetch_media_sessions_without_sessions(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
    response: dict[str, Any],
) -> None:
    """A missing or null session list returns an empty list."""
    mock_json_response(response)
    media_device = make_device(TEST_SERIAL_1, media_player_supported=True)

    assert await api._media_handler._fetch_media_sessions(media_device) == []


def test_build_session_maps_members_and_group() -> None:
    """A session's serials cover every endpoint plus cluster members, deduped."""
    session = AmazonMediaHandler._build_session(
        {
            "taskSessionId": TEST_SESSION_1,
            "endpointList": [
                {"id": {"deviceSerialNumber": TEST_SERIAL_1}},
                {"id": {}},  # endpoint without a serial is ignored
                {"id": {"deviceSerialNumber": TEST_SERIAL_1}},  # duplicate is deduped
                {
                    "id": {"deviceSerialNumber": TEST_SERIAL_GROUP},
                    "memberList": [
                        {"deviceSerialNumber": TEST_SERIAL_1},
                        {"deviceSerialNumber": TEST_SERIAL_2},
                    ],
                },
            ],
            "nowPlayingData": {"playerState": "PLAYING"},
        }
    )

    assert session is not None
    assert session.session_id == TEST_SESSION_1
    assert session.device_serials == [TEST_SERIAL_1, TEST_SERIAL_GROUP, TEST_SERIAL_2]
    assert session.media_state.player_state == "PLAYING"


@pytest.mark.parametrize(
    "session",
    [
        pytest.param({"endpointList": []}, id="missing-id"),
        pytest.param({"taskSessionId": ""}, id="empty-id"),
    ],
)
def test_build_session_without_id_returns_none(session: dict[str, Any]) -> None:
    """A session without a task session id is dropped."""
    assert AmazonMediaHandler._build_session(session) is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    "states_in_order",
    [
        pytest.param(["PLAYING", "PAUSED"], id="playing-first"),
        pytest.param(["PAUSED", "PLAYING"], id="paused-first"),
    ],
)
async def test_resolve_media_states_prefers_playing(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    states_in_order: list[str],
) -> None:
    """A PLAYING session wins over a paused one for a device in both."""
    handler = api._media_handler
    handler._media_sessions = {
        f"session-{index}": AmazonMediaSession(
            session_id=f"session-{index}",
            device_serials=[TEST_SERIAL_1],
            media_state=AmazonMediaHandler._parse_now_playing({"playerState": state}),
        )
        for index, state in enumerate(states_in_order)
    }

    handler._resolve_media_states(
        {TEST_SERIAL_1: make_device(TEST_SERIAL_1, media_player_supported=True)}
    )

    media_states = await handler.media_states
    assert media_states[TEST_SERIAL_1].player_state == "PLAYING"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "states_in_order",
    [
        pytest.param(["PAUSED", "STOPPED"], id="paused-first"),
        pytest.param(["STOPPED", "PAUSED"], id="stopped-first"),
    ],
)
async def test_resolve_media_states_prefers_paused_over_stopped(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    states_in_order: list[str],
) -> None:
    """A PAUSED session wins over a STOPPED one, whatever the session order."""
    handler = api._media_handler
    handler._media_sessions = {
        f"session-{index}": AmazonMediaSession(
            session_id=f"session-{index}",
            device_serials=[TEST_SERIAL_1],
            media_state=AmazonMediaHandler._parse_now_playing({"playerState": state}),
        )
        for index, state in enumerate(states_in_order)
    }

    handler._resolve_media_states(
        {TEST_SERIAL_1: make_device(TEST_SERIAL_1, media_player_supported=True)}
    )

    media_states = await handler.media_states
    assert media_states[TEST_SERIAL_1].player_state == "PAUSED"


@pytest.mark.anyio
async def test_resolve_media_states_ignores_unknown_serials(
    api: AmazonEchoApi, make_device: Callable[..., AmazonDevice]
) -> None:
    """A session serial that is not a known device is left out of the states."""
    handler = api._media_handler
    handler._media_sessions = {
        TEST_SESSION_1: AmazonMediaSession(
            session_id=TEST_SESSION_1,
            device_serials=[TEST_SERIAL_1, TEST_SERIAL_2],
            media_state=AmazonMediaHandler._parse_now_playing(
                {"playerState": "PLAYING"}
            ),
        )
    }

    handler._resolve_media_states(
        {TEST_SERIAL_1: make_device(TEST_SERIAL_1, media_player_supported=True)}
    )

    media_states = await handler.media_states
    assert list(media_states) == [TEST_SERIAL_1]


@pytest.mark.anyio
async def test_sync_media_state_parses_now_playing(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    make_device: Callable[..., AmazonDevice],
) -> None:
    """Now playing data is parsed, and media devices without a session are empty."""
    media_device = make_device(TEST_SERIAL_1, media_player_supported=True)
    idle_device = make_device(TEST_SERIAL_2, media_player_supported=True)
    non_media_device = make_device(TEST_SERIAL_3)
    now_playing = {
        "playerState": "PLAYING",
        "mediaId": "spotify:track:1",
        "mainArt": {"largeUrl": "https://example.com/art.jpg"},
        "infoText": {"title": "Song", "subText1": "Artist", "subText2": "Album"},
        "transport": {
            "next": "ENABLED",
            "previous": "DISABLED",
            "playPause": "ENABLED",
            "seekForward": "ENABLED",
            "seekBackward": "ENABLED",
            "shuffle": "ENABLED",
            "repeat": "DISABLED",
        },
        "progress": {"mediaLength": "245500", "mediaProgress": "61999"},
        "provider": {
            "providerName": "Amazon Music",
            "providerLogo": {"url": "https://example.com/logo.png"},
        },
    }
    session_payload = {
        "taskSessionId": TEST_SESSION_1,
        "endpointList": [{"id": {"deviceSerialNumber": TEST_SERIAL_1}}],
        "nowPlayingData": now_playing,
    }
    fetch_media_sessions = AsyncMock(return_value=[session_payload])
    handler = api._media_handler
    monkeypatch.setattr(handler, "_fetch_media_sessions", fetch_media_sessions)

    await handler.sync_media_state(
        {
            TEST_SERIAL_3: non_media_device,
            TEST_SERIAL_1: media_device,
            TEST_SERIAL_2: idle_device,
        }
    )

    fetch_media_sessions.assert_awaited_once_with(media_device)
    media_states = await handler.media_states
    assert list(media_states) == [TEST_SERIAL_1, TEST_SERIAL_2]
    assert all(
        state.media_position_updated_at is not None for state in media_states.values()
    )
    assert dataclasses.replace(
        media_states[TEST_SERIAL_1], media_position_updated_at=None
    ) == AmazonMediaState(
        player_state="PLAYING",
        now_playing_url="https://example.com/art.jpg",
        now_playing_title="Song",
        now_playing_line1="Artist",
        now_playing_line2="Album",
        next_enabled=True,
        previous_enabled=False,
        pause_enabled=True,
        seek_forward_enabled=True,
        seek_back_enabled=True,
        shuffle_enabled=True,
        shuffle_on=False,
        repeat_enabled=False,
        media_length=245,
        media_position=61,
        media_position_updated_at=None,
        media_provider="Amazon Music",
        media_provider_url="https://example.com/logo.png",
        media_id="spotify:track:1",
    )
    assert (
        dataclasses.replace(media_states[TEST_SERIAL_2], media_position_updated_at=None)
        == EMPTY_MEDIA_STATE
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("transport", "expected_enabled_on"),
    [
        pytest.param({"shuffle": "SELECTED"}, (True, True), id="selected"),
        pytest.param({"shuffle": "ENABLED"}, (True, False), id="enabled"),
        pytest.param({"shuffle": "DISABLED"}, (False, False), id="disabled"),
        pytest.param({"shuffle": "HIDDEN"}, (False, False), id="hidden"),
        pytest.param({}, (False, False), id="missing"),
    ],
)
async def test_sync_media_state_parses_shuffle(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    make_device: Callable[..., AmazonDevice],
    transport: dict[str, str],
    expected_enabled_on: tuple[bool, bool | None],
) -> None:
    """The shuffle transport value maps to shuffle_enabled and shuffle_on."""
    now_playing = {"playerState": "PLAYING", "transport": transport}
    session_payload = {
        "taskSessionId": TEST_SESSION_1,
        "endpointList": [{"id": {"deviceSerialNumber": TEST_SERIAL_1}}],
        "nowPlayingData": now_playing,
    }
    fetch_media_sessions = AsyncMock(return_value=[session_payload])
    handler = api._media_handler
    monkeypatch.setattr(handler, "_fetch_media_sessions", fetch_media_sessions)

    await handler.sync_media_state(
        {TEST_SERIAL_1: make_device(TEST_SERIAL_1, media_player_supported=True)}
    )

    state = (await handler.media_states)[TEST_SERIAL_1]
    assert (state.shuffle_enabled, state.shuffle_on) == expected_enabled_on


@pytest.mark.anyio
async def test_sync_media_state_without_media_devices_skips_request(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    make_device: Callable[..., AmazonDevice],
) -> None:
    """With no media player devices the sessions and states are cleared."""
    fetch_media_sessions = AsyncMock()
    handler = api._media_handler
    monkeypatch.setattr(handler, "_fetch_media_sessions", fetch_media_sessions)
    handler._media_states = {TEST_SERIAL_1: EMPTY_MEDIA_STATE}

    await handler.sync_media_state({TEST_SERIAL_1: make_device(TEST_SERIAL_1)})

    fetch_media_sessions.assert_not_awaited()
    assert await handler.media_states == {}
    assert handler.media_sessions == {}


@pytest.mark.anyio
async def test_sync_media_state_without_sessions_sets_idle_states(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    make_device: Callable[..., AmazonDevice],
) -> None:
    """When no sessions are returned each media device gets an idle state."""
    handler = api._media_handler
    monkeypatch.setattr(handler, "_fetch_media_sessions", AsyncMock(return_value=[]))

    await handler.sync_media_state(
        {TEST_SERIAL_1: make_device(TEST_SERIAL_1, media_player_supported=True)}
    )

    media_states = await handler.media_states
    assert list(media_states) == [TEST_SERIAL_1]
    assert (
        dataclasses.replace(media_states[TEST_SERIAL_1], media_position_updated_at=None)
        == EMPTY_MEDIA_STATE
    )
    assert handler.media_sessions == {}


@pytest.mark.anyio
async def test_handler_send_media_command_posts_command(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
) -> None:
    """The command is posted as JSON to the device's media control endpoint."""
    session_request = mock_json_response({})
    media_device = make_device(TEST_SERIAL_1, media_player_supported=True)
    handler = api._media_handler

    await handler.send_media_command(media_device, AmazonMediaControls.Pause)

    session_request.assert_awaited_once_with(
        method=HTTPMethod.POST,
        url=URL.joinpath(
            handler._session_state_data.alexa_website_url, URI_MEDIA_CONTROL
        ).with_query(
            {
                "deviceSerialNumber": TEST_SERIAL_1,
                "deviceType": media_device.device_type,
            }
        ),
        input_data={"type": "PauseCommand"},
        json_data=True,
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("command_setting", "expected_payload"),
    [
        pytest.param(
            True,
            {"type": "ShuffleCommand", "shuffle": True},
            id="shuffle-on",
        ),
        pytest.param(
            False,
            {"type": "ShuffleCommand", "shuffle": False},
            id="shuffle-off",
        ),
    ],
)
async def test_handler_send_media_command_posts_setting(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
    command_setting: bool,
    expected_payload: dict[str, Any],
) -> None:
    """A setting is added to the payload under the lower-cased command name."""
    session_request = mock_json_response({})
    media_device = make_device(TEST_SERIAL_1, media_player_supported=True)
    handler = api._media_handler

    await handler.send_media_command(
        media_device, AmazonMediaControls.Shuffle, command_setting
    )

    session_request.assert_awaited_once_with(
        method=HTTPMethod.POST,
        url=URL.joinpath(
            handler._session_state_data.alexa_website_url, URI_MEDIA_CONTROL
        ).with_query(
            {
                "deviceSerialNumber": TEST_SERIAL_1,
                "deviceType": media_device.device_type,
            }
        ),
        input_data=expected_payload,
        json_data=True,
    )


@pytest.mark.anyio
async def test_handler_send_media_command_omits_setting_when_none(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
) -> None:
    """Without a setting the payload carries only the command type."""
    session_request = mock_json_response({})
    media_device = make_device(TEST_SERIAL_1, media_player_supported=True)
    handler = api._media_handler

    await handler.send_media_command(media_device, AmazonMediaControls.Shuffle)

    session_request.assert_awaited_once_with(
        method=HTTPMethod.POST,
        url=URL.joinpath(
            handler._session_state_data.alexa_website_url, URI_MEDIA_CONTROL
        ).with_query(
            {
                "deviceSerialNumber": TEST_SERIAL_1,
                "deviceType": media_device.device_type,
            }
        ),
        input_data={"type": "ShuffleCommand"},
        json_data=True,
    )


@pytest.mark.anyio
async def test_send_media_command_stop_uses_sequence_per_member(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    send_message: AsyncMock,
    speaker_group: AmazonDevice,
) -> None:
    """Stop is sent as a sequence to every cluster member, not as a command."""
    handler_command = AsyncMock()
    monkeypatch.setattr(api._media_handler, "send_media_command", handler_command)
    devices = api._device_handler.devices

    await api.send_media_command(speaker_group, AmazonMediaControls.Stop)

    handler_command.assert_not_awaited()
    assert send_message.await_args_list == [
        call(devices[TEST_SERIAL_1], AmazonSequenceType.Stop, "", None),
        call(devices[TEST_SERIAL_2], AmazonSequenceType.Stop, "", None),
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "command_tuple",
    [
        pytest.param((AmazonMediaControls.Play, None), id="play"),
        pytest.param((AmazonMediaControls.Pause, None), id="pause"),
        pytest.param((AmazonMediaControls.Next, None), id="next"),
        pytest.param((AmazonMediaControls.Previous, None), id="previous"),
        pytest.param((AmazonMediaControls.Rewind, None), id="rewind"),
        pytest.param((AmazonMediaControls.FastForward, None), id="fast-forward"),
        pytest.param((AmazonMediaControls.Shuffle, True), id="shuffle-on"),
        pytest.param((AmazonMediaControls.Shuffle, False), id="shuffle-off"),
    ],
)
async def test_send_media_command_delegates_to_handler(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    send_message: AsyncMock,
    make_device: Callable[..., AmazonDevice],
    command_tuple: tuple[AmazonMediaControls, bool | None],
) -> None:
    """Commands other than Stop go to the media control endpoint with the setting."""
    command, command_setting = command_tuple
    handler_command = AsyncMock()
    media_device = make_device(TEST_SERIAL_1, media_player_supported=True)
    monkeypatch.setattr(api._media_handler, "send_media_command", handler_command)

    await api.send_media_command(media_device, command, command_setting=command_setting)

    handler_command.assert_awaited_once_with(media_device, command, command_setting)
    send_message.assert_not_awaited()


@pytest.mark.anyio
async def test_set_device_volume_sends_to_each_member(
    api: AmazonEchoApi, send_message: AsyncMock, speaker_group: AmazonDevice
) -> None:
    """The volume is sent as a sequence to every cluster member."""
    devices = api._device_handler.devices

    await api.set_device_volume(speaker_group, 35)

    assert send_message.await_args_list == [
        call(devices[TEST_SERIAL_1], AmazonSequenceType.Volume, "35", None),
        call(devices[TEST_SERIAL_2], AmazonSequenceType.Volume, "35", None),
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "addressable_members",
    [
        pytest.param((TEST_SERIAL_1, TEST_SERIAL_2), id="some_addressable"),
        pytest.param((), id="none_addressable"),
    ],
)
async def test_set_device_volume_skips_unaddressable_cluster_members(
    api: AmazonEchoApi,
    send_message: AsyncMock,
    speaker_group: AmazonDevice,
    debug_logs: pytest.LogCaptureFixture,
    addressable_members: tuple[str, ...],
) -> None:
    """A non-addressable Echo Sub does not prevent setting the other volumes."""
    devices = api._device_handler.devices
    # Amazon includes an Echo Sub in the cluster, but excludes it from devices.
    speaker_group.device_cluster_members = dict.fromkeys(
        (*addressable_members, TEST_SERIAL_3)
    )
    assert TEST_SERIAL_3 not in devices

    await api.set_device_volume(speaker_group, 35)

    assert send_message.await_args_list == [
        call(devices[serial], AmazonSequenceType.Volume, "35", None)
        for serial in addressable_members
    ]
    assert (
        f"Skipping cluster member {TEST_SERIAL_3}: device is not addressable"
        in debug_logs.text
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "volume",
    [
        pytest.param(-1, id="below-min"),
        pytest.param(101, id="above-max"),
    ],
)
async def test_set_device_volume_out_of_range_raises(
    api: AmazonEchoApi,
    send_message: AsyncMock,
    speaker_group: AmazonDevice,
    volume: int,
) -> None:
    """A volume outside 0-100 is rejected before anything is sent."""
    with pytest.raises(InvalidInputError, match="Volume must be between"):
        await api.set_device_volume(speaker_group, volume)

    send_message.assert_not_awaited()


@pytest.mark.anyio
async def test_call_alexa_music_sends_search_phrase(
    api: AmazonEchoApi,
    send_message: AsyncMock,
    make_device: Callable[..., AmazonDevice],
) -> None:
    """A known provider plays the search phrase on the device."""
    media_device = make_device(TEST_SERIAL_1, media_player_supported=True)
    api._media_handler._music_providers = {
        TEST_MUSIC_PROVIDER_ID: AmazonMusicProvider(
            TEST_MUSIC_PROVIDER_ID, "Amazon Music", "AVAILABLE", default_provider=True
        )
    }

    await api.call_alexa_music(media_device, "jazz", TEST_MUSIC_PROVIDER_ID)

    send_message.assert_awaited_once_with(
        media_device, AmazonSequenceType.Music, "jazz", TEST_MUSIC_PROVIDER_ID
    )


@pytest.mark.anyio
async def test_call_alexa_music_unknown_provider_raises(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    send_message: AsyncMock,
    make_device: Callable[..., AmazonDevice],
) -> None:
    """An unavailable provider is rejected before anything is sent."""
    mock_json_response({ARRAY_WRAPPER: [_music_provider(TEST_MUSIC_PROVIDER_ID)]})

    with pytest.raises(InvalidInputError, match="SPOTIFY is not available"):
        await api.call_alexa_music(
            make_device(TEST_SERIAL_1, media_player_supported=True), "jazz", "SPOTIFY"
        )

    send_message.assert_not_awaited()


@pytest.mark.anyio
async def test_call_alexa_music_on_speaker_group_raises(
    api: AmazonEchoApi,
    send_message: AsyncMock,
    make_device: Callable[..., AmazonDevice],
) -> None:
    """Music playback is rejected for speaker groups before anything is sent."""
    group = make_device(TEST_SERIAL_GROUP, device_family=SPEAKER_GROUP_FAMILY)
    api._media_handler._music_providers = {
        TEST_MUSIC_PROVIDER_ID: AmazonMusicProvider(
            TEST_MUSIC_PROVIDER_ID, "Amazon Music", "AVAILABLE", default_provider=True
        )
    }

    with pytest.raises(
        InvalidInputError, match="Music playback is not supported for speaker groups"
    ):
        await api.call_alexa_music(group, "jazz", TEST_MUSIC_PROVIDER_ID)

    send_message.assert_not_awaited()


@pytest.mark.anyio
async def test_api_music_providers_returns_handler_providers(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """The API exposes the music providers fetched by the media handler."""
    mock_json_response({ARRAY_WRAPPER: [_music_provider(TEST_MUSIC_PROVIDER_ID)]})

    assert list(await api.music_providers) == [TEST_MUSIC_PROVIDER_ID]
