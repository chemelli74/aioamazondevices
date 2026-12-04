# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Media module for Amazon devices."""

import asyncio
import math
from datetime import UTC, datetime
from http import HTTPMethod
from statistics import fmean
from typing import Any, TypeGuard

from yarl import URL

from aioamazondevices.const.http import (
    ARRAY_WRAPPER,
    HTTP_CONTENT_TYPE_STREAM,
    URI_DEVICE_VOLUMES,
    URI_MEDIA_CONTROL,
    URI_MEDIA_STATE,
    URI_MUSIC_PROVIDERS,
)
from aioamazondevices.const.metadata import VOLUME_MAX, VOLUME_MIN
from aioamazondevices.exceptions import CannotRetrieveData, InvalidInputError
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.security import ALEXA_HOSTS, validate_https_url
from aioamazondevices.structures import (
    AmazonDevice,
    AmazonMediaControls,
    AmazonMediaState,
    AmazonMusicProvider,
    AmazonSequenceType,
    AmazonVolumeState,
)
from aioamazondevices.utils import _LOGGER


def _object(value: object) -> dict[str, Any]:
    """Use only JSON objects for nested media metadata."""
    return value if isinstance(value, dict) else {}


def _text(value: object) -> str | None:
    """Preserve optional text without coercing response objects."""
    return value if isinstance(value, str) else None


def _identifier(value: object) -> TypeGuard[str]:
    """Require a nonempty string for identifiers."""
    return isinstance(value, str) and bool(value.strip())


def _seconds(value: object) -> int | None:
    """Convert nonnegative millisecond integers or integer strings to seconds."""
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    try:
        milliseconds = int(value)
    except ValueError:
        return None
    return milliseconds // 1000 if milliseconds >= 0 else None


def _valid_volume(value: object) -> bool:
    """Allow an unknown volume or an integer in the supported range."""
    return value is None or (
        isinstance(value, int)
        and not isinstance(value, bool)
        and VOLUME_MIN <= value <= VOLUME_MAX
    )


def _device_query(device: AmazonDevice) -> dict[str, str]:
    """Validate media request identifiers before constructing a query."""
    if not (_identifier(device.serial_number) and _identifier(device.device_type)):
        raise InvalidInputError("Invalid Amazon media device identifier")
    return {
        "deviceSerialNumber": device.serial_number,
        "deviceType": device.device_type,
    }


def _command_value(command: object) -> str:
    """Accept only the existing media command enum."""
    if not isinstance(command, AmazonMediaControls):
        raise InvalidInputError("Invalid Amazon media command")
    return command.value


class AmazonMediaHandler:
    """Class to handle Alexa media functionality."""

    def __init__(
        self,
        http_wrapper: AmazonHttpWrapper,
        session_state_data: AmazonSessionStateData,
    ) -> None:
        """Initialize AmazonMediaHandler class."""
        self._session_state_data = session_state_data
        self._http_wrapper = http_wrapper
        self._music_providers: dict[str, AmazonMusicProvider] = {}
        self._device_volumes: dict[str, AmazonVolumeState] = {}
        self._media_states: dict[str, AmazonMediaState] = {}
        self._media_states_lock = asyncio.Lock()

    @property
    async def music_providers(self) -> dict[str, AmazonMusicProvider]:
        """Return music providers."""
        if not self._music_providers:
            await self.update_music_providers()
        return self._music_providers

    @property
    async def device_volumes(self) -> dict[str, AmazonVolumeState]:
        """Return device volumes."""
        if not self._device_volumes:
            await self.sync_device_volumes()
        return self._device_volumes

    @property
    async def media_states(self) -> dict[str, AmazonMediaState]:
        """Return media states."""
        return self._media_states

    def update_cached_device_volume(
        self, device_serial: str, volume: AmazonVolumeState
    ) -> None:
        """Update cached device volume."""
        self._device_volumes[device_serial] = volume

    def update_cached_speaker_group_volume(
        self, speaker_group_serial: str, cluster_members: list[str]
    ) -> None:
        """Set the speaker group volume to the average of its members' volumes."""
        member_volumes = [
            member_vol
            for member_serial in cluster_members
            if (member_vol := self._device_volumes.get(member_serial)) is not None
            and member_vol.volume is not None
        ]
        if not member_volumes:
            return

        # Alexa reports a speaker group's volume as the floored member average.
        self._device_volumes[speaker_group_serial] = AmazonVolumeState(
            volume=math.floor(
                fmean(
                    vol
                    for member_vol in member_volumes
                    if (vol := member_vol.volume) is not None
                )
            ),
            is_muted=all(member_vol.is_muted for member_vol in member_volumes),
        )

    def _alexa_origin(self) -> URL:
        """Restrict media requests to a validated Alexa origin."""
        return validate_https_url(
            self._session_state_data.alexa_website_url,
            allowed_hosts=ALEXA_HOSTS,
            origin_only=True,
        )

    async def sync_device_volumes(self) -> None:
        """Sync all device volumes."""
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=self._alexa_origin().joinpath(URI_DEVICE_VOLUMES),
        )

        _volumes: dict[str, AmazonVolumeState] = {}

        json_data = await self._http_wrapper.response_to_json(
            raw_resp, "device volumes"
        )
        entries = json_data.get("volumes", [])
        if not isinstance(entries, list):
            raise CannotRetrieveData("Invalid Amazon device volumes response")
        for entry in entries:
            data = _object(entry)
            if not _identifier(serial := data.get("dsn")):
                continue
            if "speakerVolume" not in data or "speakerMuted" not in data:
                continue
            volume = data["speakerVolume"]
            muted = data["speakerMuted"]
            if not _valid_volume(volume) or (
                muted is not None and not isinstance(muted, bool)
            ):
                continue
            _volumes[serial] = AmazonVolumeState(volume, muted)

        self._device_volumes = _volumes

    async def _get_media_states(self, device: AmazonDevice) -> dict[str, Any]:
        """Get media state for devices.

        Whilst this takes a device as input it actually returns state for all devices.
        """
        query_string = _device_query(device)
        url = self._alexa_origin().joinpath(URI_MEDIA_STATE)
        url = url.with_query(query_string)
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=url,
        )

        json_data = await self._http_wrapper.response_to_json(raw_resp, "media state")

        entries = json_data.get("mediaSessionList")
        if entries is None:
            return {}
        if not isinstance(entries, list):
            raise CannotRetrieveData("Invalid Amazon media sessions response")
        media_sessions: dict[str, Any] = {}
        for entry in entries:
            session = _object(entry)
            endpoints = session.get("endpointList")
            if not isinstance(endpoints, list):
                continue
            for endpoint in endpoints:
                identifier = _object(_object(endpoint).get("id"))
                if _identifier(serial := identifier.get("deviceSerialNumber")):
                    media_sessions[serial] = session

        return media_sessions

    async def sync_media_state(self, devices: dict[str, AmazonDevice]) -> None:
        """Sync media states."""
        # serialize syncs (e.g. reconnect resync and push event), so that an
        # older response cannot replace the state from a newer one
        async with self._media_states_lock:
            await self._sync_media_state(devices)

    async def _sync_media_state(self, devices: dict[str, AmazonDevice]) -> None:
        if not (
            media_devices := tuple(
                device for device in devices.values() if device.media_player_supported
            )
        ):
            self._media_states = {}
            return

        # the endpoint needs a device type / serial but returns all sessions
        media_sessions = await self._get_media_states(media_devices[0])
        if not media_sessions:
            self._media_states = {}
            return

        media_states: dict[str, AmazonMediaState] = {}
        for device in media_devices:
            serial_number = device.serial_number
            now_playing = _object(
                _object(media_sessions.get(serial_number)).get("nowPlayingData")
            )
            progress = _object(now_playing.get("progress"))
            transport = _object(now_playing.get("transport"))
            provider = _object(now_playing.get("provider"))
            info = _object(now_playing.get("infoText"))
            media_states[serial_number] = AmazonMediaState(
                player_state=_text(now_playing.get("playerState")),
                now_playing_url=_text(
                    _object(now_playing.get("mainArt")).get("largeUrl")
                ),
                now_playing_title=_text(info.get("title")),
                now_playing_line1=_text(info.get("subText1")),
                now_playing_line2=_text(info.get("subText2")),
                next_enabled=transport.get("next") == "ENABLED",
                previous_enabled=transport.get("previous") == "ENABLED",
                pause_enabled=transport.get("playPause") == "ENABLED",
                seek_forward_enabled=transport.get("seekForward") == "ENABLED",
                seek_back_enabled=transport.get("seekBack") == "ENABLED",
                shuffle_enabled=transport.get("shuffle") == "ENABLED",
                repeat_enabled=transport.get("repeat") == "ENABLED",
                media_length=_seconds(progress.get("mediaLength")),
                media_position=_seconds(progress.get("mediaProgress")),
                media_position_updated_at=datetime.now(UTC),
                media_provider=_text(provider.get("providerName")),
                media_provider_url=_text(
                    _object(provider.get("providerLogo")).get("url")
                ),
            )

        self._media_states = media_states

    async def update_music_providers(self) -> None:
        """Update availables music providers."""
        query_string = {
            "skillId": "amzn1.ask.1p.music",
        }
        url = self._alexa_origin().joinpath(URI_MUSIC_PROVIDERS)
        url = url.with_query(query_string)
        _, resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=url,
        )
        provider_json = await self._http_wrapper.response_to_json(
            resp, "music providers", content_type=HTTP_CONTENT_TYPE_STREAM
        )
        entries = provider_json.get(ARRAY_WRAPPER)
        if not isinstance(entries, list):
            raise CannotRetrieveData("Invalid Amazon music providers response")
        providers: dict[str, AmazonMusicProvider] = {}
        for entry in entries:
            provider = _object(entry)
            supported = provider.get("supportedProperties")
            if not (
                isinstance(supported, list)
                and AmazonSequenceType.Music in supported
                and _identifier(provider_id := provider.get("id"))
                and _identifier(name := provider.get("displayName"))
                and provider.get("availability") == "AVAILABLE"
            ):
                continue
            providers[provider_id] = AmazonMusicProvider(
                provider_id=provider_id,
                provider_name=name,
                availability="AVAILABLE",
                default_provider=(
                    _object(provider.get("providerData")).get("isDefaultMusicProvider")
                    is True
                ),
            )
        self._music_providers = providers
        _LOGGER.debug("Music providers updated")

    async def send_media_command(
        self, device: AmazonDevice, command: AmazonMediaControls
    ) -> None:
        """Send media control command."""
        query_string = _device_query(device)
        payload = {"type": _command_value(command)}
        url = self._alexa_origin().joinpath(URI_MEDIA_CONTROL)
        url = url.with_query(query_string)
        await self._http_wrapper.session_request(
            method=HTTPMethod.POST,
            url=url,
            input_data=payload,
            json_data=True,
            fail_fast=True,
            follow_redirects=False,
        )
