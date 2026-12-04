# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the media player features of AmazonMediaHandler and AmazonEchoApi."""

import dataclasses
from collections.abc import Awaitable, Callable
from http import HTTPMethod
from typing import Any, cast
from unittest.mock import AsyncMock, call

import pytest
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.http import (
    ARRAY_WRAPPER,
    URI_DEVICE_VOLUMES,
    URI_MEDIA_CONTROL,
    URI_MEDIA_STATE,
    URI_MUSIC_PROVIDERS,
)
from aioamazondevices.exceptions import (
    CannotConnect,
    CannotRetrieveData,
    InvalidInputError,
)
from aioamazondevices.structures import (
    AmazonDevice,
    AmazonMediaControls,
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
)

MARKER = "synthetic-private-media-marker"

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
async def test_get_media_states_maps_sessions_by_serial(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
) -> None:
    """Each endpoint in a session is mapped to that session by its serial."""
    media_device = make_device(TEST_SERIAL_1, media_player_supported=True)
    group_session = {
        "endpointList": [
            {"id": {"deviceSerialNumber": TEST_SERIAL_1}},
            {"id": {"deviceSerialNumber": TEST_SERIAL_2}},
        ],
        "nowPlayingData": {"playerState": "PLAYING"},
    }
    session_request = mock_json_response(
        {"mediaSessionList": [group_session, {"endpointList": None}]}
    )
    handler = api._media_handler

    sessions = await handler._get_media_states(media_device)

    assert sessions == {TEST_SERIAL_1: group_session, TEST_SERIAL_2: group_session}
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
async def test_get_media_states_without_sessions(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
    response: dict[str, Any],
) -> None:
    """A missing or null session list returns no sessions."""
    mock_json_response(response)
    media_device = make_device(TEST_SERIAL_1, media_player_supported=True)

    assert await api._media_handler._get_media_states(media_device) == {}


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
        "mainArt": {"largeUrl": "https://example.com/art.jpg"},
        "infoText": {"title": "Song", "subText1": "Artist", "subText2": "Album"},
        "transport": {
            "next": "ENABLED",
            "previous": "DISABLED",
            "playPause": "ENABLED",
            "seekForward": "ENABLED",
            "seekBack": "HIDDEN",
            "shuffle": "ENABLED",
            "repeat": "DISABLED",
        },
        "progress": {"mediaLength": "245500", "mediaProgress": "61999"},
        "provider": {
            "providerName": "Amazon Music",
            "providerLogo": {"url": "https://example.com/logo.png"},
        },
    }
    get_media_states = AsyncMock(
        return_value={TEST_SERIAL_1: {"nowPlayingData": now_playing}}
    )
    handler = api._media_handler
    monkeypatch.setattr(handler, "_get_media_states", get_media_states)

    await handler.sync_media_state(
        {
            TEST_SERIAL_3: non_media_device,
            TEST_SERIAL_1: media_device,
            TEST_SERIAL_2: idle_device,
        }
    )

    get_media_states.assert_awaited_once_with(media_device)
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
        seek_back_enabled=False,
        shuffle_enabled=True,
        repeat_enabled=False,
        media_length=245,
        media_position=61,
        media_position_updated_at=None,
        media_provider="Amazon Music",
        media_provider_url="https://example.com/logo.png",
    )
    assert (
        dataclasses.replace(media_states[TEST_SERIAL_2], media_position_updated_at=None)
        == EMPTY_MEDIA_STATE
    )


@pytest.mark.anyio
async def test_sync_media_state_without_media_devices_skips_request(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    make_device: Callable[..., AmazonDevice],
) -> None:
    """With no media player devices the states are cleared without a request."""
    get_media_states = AsyncMock()
    handler = api._media_handler
    monkeypatch.setattr(handler, "_get_media_states", get_media_states)
    handler._media_states = {TEST_SERIAL_1: EMPTY_MEDIA_STATE}

    await handler.sync_media_state({TEST_SERIAL_1: make_device(TEST_SERIAL_1)})

    get_media_states.assert_not_awaited()
    assert await handler.media_states == {}


@pytest.mark.anyio
async def test_sync_media_state_without_sessions_clears_states(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    make_device: Callable[..., AmazonDevice],
) -> None:
    """When no media sessions are returned the states are cleared."""
    handler = api._media_handler
    monkeypatch.setattr(handler, "_get_media_states", AsyncMock(return_value={}))
    handler._media_states = {TEST_SERIAL_1: EMPTY_MEDIA_STATE}

    await handler.sync_media_state(
        {TEST_SERIAL_1: make_device(TEST_SERIAL_1, media_player_supported=True)}
    )

    assert await handler.media_states == {}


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
        fail_fast=True,
        follow_redirects=False,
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
    "command",
    [
        pytest.param(AmazonMediaControls.Play, id="play"),
        pytest.param(AmazonMediaControls.Pause, id="pause"),
        pytest.param(AmazonMediaControls.Next, id="next"),
        pytest.param(AmazonMediaControls.Previous, id="previous"),
        pytest.param(AmazonMediaControls.Rewind, id="rewind"),
        pytest.param(AmazonMediaControls.FastForward, id="fast-forward"),
    ],
)
async def test_send_media_command_delegates_to_handler(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    send_message: AsyncMock,
    make_device: Callable[..., AmazonDevice],
    command: AmazonMediaControls,
) -> None:
    """Commands other than Stop go to the media control endpoint."""
    handler_command = AsyncMock()
    media_device = make_device(TEST_SERIAL_1, media_player_supported=True)
    monkeypatch.setattr(api._media_handler, "send_media_command", handler_command)

    await api.send_media_command(media_device, command)

    handler_command.assert_awaited_once_with(media_device, command)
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

    with pytest.raises(
        InvalidInputError, match="Requested music provider is not available"
    ):
        await api.call_alexa_music(
            make_device(TEST_SERIAL_1, media_player_supported=True), "jazz", "SPOTIFY"
        )

    send_message.assert_not_awaited()


@pytest.mark.anyio
async def test_api_music_providers_returns_handler_providers(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """The API exposes the music providers fetched by the media handler."""
    mock_json_response({ARRAY_WRAPPER: [_music_provider(TEST_MUSIC_PROVIDER_ID)]})

    assert list(await api.music_providers) == [TEST_MUSIC_PROVIDER_ID]


@pytest.mark.anyio
async def test_music_provider_metadata_not_logged(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Keep valid providers and suppress private response data in diagnostics."""
    valid = _music_provider(MARKER, display_name=MARKER)
    mock_json_response(
        {
            ARRAY_WRAPPER: [
                None,
                MARKER,
                {**valid, "supportedProperties": AmazonSequenceType.Music},
                {**valid, "supportedProperties": []},
                {**valid, "id": []},
                {**valid, "displayName": {}},
                {**valid, "availability": MARKER},
                {**valid, "id": "missing-data", "providerData": None},
                {
                    **valid,
                    "id": "invalid-default",
                    "providerData": {"isDefaultMusicProvider": "true"},
                },
                valid,
            ],
            "private": MARKER,
        }
    )
    providers = await api.music_providers
    assert providers == {
        key: AmazonMusicProvider(key, MARKER, "AVAILABLE", False)
        for key in (MARKER, "missing-data", "invalid-default")
    }
    assert "Music providers updated" in debug_logs.text
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
@pytest.mark.parametrize("response", [{}, {ARRAY_WRAPPER: MARKER}])
async def test_invalid_provider_envelope_preserves_cache(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
    response: dict[str, Any],
) -> None:
    """A malformed provider envelope must not overwrite the existing cache."""
    handler = api._media_handler
    original = {MARKER: AmazonMusicProvider(MARKER, MARKER, "AVAILABLE", True)}
    handler._music_providers = original
    mock_json_response(response)
    with pytest.raises(CannotRetrieveData, match="Invalid Amazon music providers"):
        await handler.update_music_providers()
    assert handler._music_providers is original
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
@pytest.mark.parametrize("value", [None, MARKER, {}])
async def test_invalid_volume_envelope_preserves_cache(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    value: object,
) -> None:
    """An invalid volume collection is not a successful empty sync."""
    handler = api._media_handler
    original = {TEST_SERIAL_1: AmazonVolumeState(10, False)}
    handler._device_volumes = original
    mock_json_response({"volumes": value})
    with pytest.raises(CannotRetrieveData, match="Invalid Amazon device volumes"):
        await handler.sync_device_volumes()
    assert handler._device_volumes is original


@pytest.mark.anyio
async def test_malformed_volume_entries_are_skipped(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Reject invalid serials, numeric types, ranges and mute flags."""
    invalid: dict[str, Any] = {
        "dsn": MARKER,
        "speakerVolume": 30,
        "speakerMuted": False,
    }
    mock_json_response(
        {
            "volumes": [
                None,
                {**invalid, "dsn": []},
                {**invalid, "dsn": " "},
                {"dsn": MARKER, "speakerMuted": False},
                {"dsn": MARKER, "speakerVolume": 30},
                {**invalid, "speakerVolume": True},
                {**invalid, "speakerVolume": "30"},
                {**invalid, "speakerVolume": 30.0},
                {**invalid, "speakerVolume": -1},
                {**invalid, "speakerVolume": 101},
                {**invalid, "speakerMuted": MARKER},
                {**invalid, "dsn": TEST_SERIAL_1},
                {"dsn": TEST_SERIAL_2, "speakerVolume": 0, "speakerMuted": True},
                {"dsn": TEST_SERIAL_3, "speakerVolume": None, "speakerMuted": None},
            ]
        }
    )
    assert await api._media_handler.device_volumes == {
        TEST_SERIAL_1: AmazonVolumeState(30, False),
        TEST_SERIAL_2: AmazonVolumeState(0, True),
        TEST_SERIAL_3: AmazonVolumeState(None, None),
    }
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_malformed_media_sessions_preserve_valid_endpoints(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
) -> None:
    """Only valid serial identifiers can become session keys."""
    session: dict[str, Any] = {
        "endpointList": [
            None,
            {"id": MARKER},
            {"id": {"deviceSerialNumber": []}},
            {"id": {"deviceSerialNumber": " "}},
            {"id": {"deviceSerialNumber": TEST_SERIAL_1}},
        ],
        "nowPlayingData": {"playerState": "PLAYING"},
    }
    mock_json_response({"mediaSessionList": [None, {"endpointList": MARKER}, session]})
    assert await api._media_handler._get_media_states(make_device(TEST_SERIAL_1)) == {
        TEST_SERIAL_1: session
    }


@pytest.mark.anyio
async def test_invalid_media_envelope_preserves_cache(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
) -> None:
    """Do not clear known states on an invalid session collection."""
    handler = api._media_handler
    original = {TEST_SERIAL_1: EMPTY_MEDIA_STATE}
    handler._media_states = original
    mock_json_response({"mediaSessionList": MARKER})
    with pytest.raises(CannotRetrieveData, match="Invalid Amazon media sessions"):
        await handler.sync_media_state(
            {TEST_SERIAL_1: make_device(TEST_SERIAL_1, media_player_supported=True)}
        )
    assert handler._media_states is original


@pytest.mark.anyio
@pytest.mark.parametrize("value", [True, 1.5, "invalid", -1, "-1", [], None, "1.5"])
async def test_invalid_media_progress_does_not_hide_other_metadata(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
    debug_logs: pytest.LogCaptureFixture,
    value: object,
) -> None:
    """Reject invalid durations while preserving valid media and zero progress."""
    mock_json_response(
        {
            "mediaSessionList": [
                {
                    "endpointList": [{"id": {"deviceSerialNumber": TEST_SERIAL_1}}],
                    "nowPlayingData": {
                        "playerState": "PLAYING",
                        "mainArt": {"largeUrl": []},
                        "infoText": {"title": MARKER, "subText1": []},
                        "progress": {"mediaLength": value, "mediaProgress": 0},
                        "transport": {"next": ["ENABLED"], "playPause": "ENABLED"},
                        "provider": {"providerName": MARKER, "providerLogo": None},
                    },
                }
            ]
        }
    )
    handler = api._media_handler
    await handler.sync_media_state(
        {TEST_SERIAL_1: make_device(TEST_SERIAL_1, media_player_supported=True)}
    )
    state = (await handler.media_states)[TEST_SERIAL_1]
    assert state.player_state == "PLAYING"
    assert state.now_playing_title == MARKER
    assert state.media_provider == MARKER
    assert state.media_length is None
    assert state.media_position == 0
    assert state.now_playing_url is None
    assert state.now_playing_line1 is None
    assert state.media_provider_url is None
    assert state.pause_enabled
    assert not state.next_enabled
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_malformed_nested_media_metadata_is_ignored(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
) -> None:
    """Optional nested values must not break another device's media state."""
    mock_json_response(
        {
            "mediaSessionList": [
                {
                    "endpointList": [{"id": {"deviceSerialNumber": TEST_SERIAL_1}}],
                    "nowPlayingData": MARKER,
                },
                {
                    "endpointList": [{"id": {"deviceSerialNumber": TEST_SERIAL_2}}],
                    "nowPlayingData": {
                        "playerState": "PLAYING",
                        "progress": [],
                        "transport": None,
                        "provider": MARKER,
                        "infoText": 42,
                        "mainArt": [],
                    },
                },
            ]
        }
    )
    handler = api._media_handler
    await handler.sync_media_state(
        {
            serial: make_device(serial, media_player_supported=True)
            for serial in (TEST_SERIAL_1, TEST_SERIAL_2)
        }
    )
    states = await handler.media_states
    assert (
        dataclasses.replace(states[TEST_SERIAL_1], media_position_updated_at=None)
        == EMPTY_MEDIA_STATE
    )
    assert (
        dataclasses.replace(
            states[TEST_SERIAL_2], media_position_updated_at=None, player_state=None
        )
        == EMPTY_MEDIA_STATE
    )
    assert states[TEST_SERIAL_2].player_state == "PLAYING"


@pytest.mark.anyio
@pytest.mark.parametrize("operation", ["volumes", "sessions", "providers", "command"])
async def test_media_rejects_non_alexa_origin(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    """Every media HTTP request is confined to the Alexa role."""
    monkeypatch.setattr(
        type(api._session_state_data),
        "alexa_website_url",
        property(lambda _: URL("https://www.amazon.com")),
    )
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    handler = api._media_handler
    device = make_device(TEST_SERIAL_1)
    operations: dict[str, Callable[[], Awaitable[object]]] = {
        "volumes": handler.sync_device_volumes,
        "sessions": lambda: handler._get_media_states(device),
        "providers": handler.update_music_providers,
        "command": lambda: handler.send_media_command(
            device, AmazonMediaControls.Pause
        ),
    }
    with pytest.raises(CannotConnect):
        await operations[operation]()
    request.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(("serial", "device_type"), [("", "valid"), ("valid", " ")])
async def test_media_invalid_device_identifiers(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    serial: str,
    device_type: str,
) -> None:
    """Invalid target identifiers are rejected before either device request."""
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    handler = api._media_handler
    device = make_device(serial, device_type=device_type)
    with pytest.raises(
        InvalidInputError, match="Invalid Amazon media device identifier"
    ):
        await handler._get_media_states(device)
    with pytest.raises(
        InvalidInputError, match="Invalid Amazon media device identifier"
    ):
        await handler.send_media_command(device, AmazonMediaControls.Pause)
    request.assert_not_awaited()


@pytest.mark.anyio
async def test_media_invalid_command(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reject a malformed command without contacting the media endpoint."""
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    with pytest.raises(InvalidInputError, match="Invalid Amazon media command"):
        await api._media_handler.send_media_command(
            make_device(TEST_SERIAL_1), cast("AmazonMediaControls", MARKER)
        )
    request.assert_not_awaited()
