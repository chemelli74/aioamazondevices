# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Media module for Amazon devices."""

import asyncio
import math
from datetime import UTC, datetime
from http import HTTPMethod
from statistics import fmean
from typing import Any

from yarl import URL

from aioamazondevices.const.http import (
    ARRAY_WRAPPER,
    HTTP_CONTENT_TYPE_STREAM,
    URI_DEVICE_SPEAKER_VOLUME,
    URI_DEVICE_VOLUMES,
    URI_MEDIA_CONTROL,
    URI_MEDIA_STATE,
    URI_MUSIC_PROVIDERS,
)
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.structures import (
    AmazonDevice,
    AmazonMediaControls,
    AmazonMediaSession,
    AmazonMediaState,
    AmazonMusicProvider,
    AmazonSequenceType,
    AmazonVolumeState,
)
from aioamazondevices.utils import _LOGGER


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
        self._media_sessions: dict[str, AmazonMediaSession] = {}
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
        """Return media states, keyed by device serial."""
        return self._media_states

    @property
    def media_sessions(self) -> dict[str, AmazonMediaSession]:
        """Return the tracked media sessions, keyed by session id."""
        return self._media_sessions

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

    async def sync_device_volumes(self) -> None:
        """Sync all device volumes."""
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=URL.joinpath(
                self._session_state_data.alexa_website_url, URI_DEVICE_VOLUMES
            ),
        )

        _volumes: dict[str, AmazonVolumeState] = {}

        json_data = await self._http_wrapper.response_to_json(
            raw_resp, "device volumes"
        )
        for device_volume_data in json_data.get("volumes", []):
            _volumes[device_volume_data["dsn"]] = AmazonVolumeState(
                device_volume_data["speakerVolume"], device_volume_data["speakerMuted"]
            )

        self._device_volumes = _volumes

    async def set_device_volume(self, device: AmazonDevice, volume: int) -> None:
        """Set device volume."""
        # The endpoint takes a relative step: on a speaker group it would shift
        # every member by the same amount instead of setting them all to volume.
        if not self._device_volumes.keys() >= device.device_cluster_members.keys():
            # Nothing synced yet, or a member was discovered since the last sync.
            await self.sync_device_volumes()
        device_volumes = self._device_volumes

        members: list[tuple[str, str, AmazonVolumeState]] = []
        for member_serial, member_type in device.device_cluster_members.items():
            member_volume = device_volumes.get(member_serial)
            if not member_type or not member_volume:
                raise ValueError(
                    f"Device <{member_serial}> not found in device volumes"
                )
            members.append((member_serial, member_type, member_volume))

        for member_serial, member_type, member_volume in members:
            payload = {
                "dsn": member_serial,
                "deviceType": member_type,
                "amount": volume - (member_volume.volume or 0),
                "volume": volume,
                "muted": bool(member_volume.is_muted),
                "synchronous": True,
            }
            await self._http_wrapper.session_request(
                method=HTTPMethod.PUT,
                url=URL.joinpath(
                    self._session_state_data.alexa_website_url,
                    URI_DEVICE_SPEAKER_VOLUME.format(
                        device_type=member_type, serial_number=member_serial
                    ),
                ),
                input_data=payload,
                json_data=True,
            )
            self.update_cached_device_volume(
                member_serial, AmazonVolumeState(volume, member_volume.is_muted)
            )

    @staticmethod
    def _parse_now_playing(now_playing: dict[str, Any]) -> AmazonMediaState:
        """Parse a nowPlayingData block into an AmazonMediaState."""
        str_media_length = now_playing.get("progress", {}).get("mediaLength")
        str_media_progress = now_playing.get("progress", {}).get("mediaProgress")
        transport = now_playing.get("transport", {})
        provider = now_playing.get("provider", {})
        return AmazonMediaState(
            player_state=now_playing.get("playerState"),
            now_playing_url=now_playing.get("mainArt", {}).get("largeUrl"),
            now_playing_title=now_playing.get("infoText", {}).get("title"),
            now_playing_line1=now_playing.get("infoText", {}).get("subText1"),
            now_playing_line2=now_playing.get("infoText", {}).get("subText2"),
            next_enabled=transport.get("next") == "ENABLED",
            previous_enabled=transport.get("previous") == "ENABLED",
            pause_enabled=transport.get("playPause") == "ENABLED",
            seek_forward_enabled=transport.get("seekForward") == "ENABLED",
            seek_back_enabled=transport.get("seekBackward") == "ENABLED",
            shuffle_enabled=transport.get("shuffle") == "ENABLED",
            repeat_enabled=transport.get("repeat") == "ENABLED",
            media_length=(
                int(str_media_length) // 1000 if str_media_length is not None else None
            ),
            media_position=(
                int(str_media_progress) // 1000
                if str_media_progress is not None
                else None
            ),
            media_position_updated_at=datetime.now(UTC),
            media_provider=provider.get("providerName"),
            media_provider_url=provider.get("providerLogo", {}).get("url"),
        )

    @classmethod
    def _build_session(cls, session: dict[str, Any]) -> AmazonMediaSession | None:
        """Build a media session from one ``mediaSessionList`` entry."""
        session_id = session.get("taskSessionId")
        if not session_id:
            return None

        serials: list[str] = []
        for endpoint in session.get("endpointList") or []:
            serial = endpoint.get("id", {}).get("deviceSerialNumber")
            if serial and serial not in serials:
                serials.append(serial)
            for member in endpoint.get("memberList") or []:
                member_serial = member.get("deviceSerialNumber")
                if member_serial and member_serial not in serials:
                    serials.append(member_serial)

        return AmazonMediaSession(
            session_id=session_id,
            device_serials=serials,
            media_state=cls._parse_now_playing(session.get("nowPlayingData") or {}),
        )

    async def _fetch_media_sessions(self, device: AmazonDevice) -> list[dict[str, Any]]:
        """Fetch the raw media session list.

        Whilst this takes a device as input it actually returns the sessions
        for all devices.
        """
        query_string = {
            "deviceSerialNumber": device.serial_number,
            "deviceType": device.device_type,
        }
        url = URL.joinpath(self._session_state_data.alexa_website_url, URI_MEDIA_STATE)
        url = url.with_query(query_string)
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=url,
        )

        json_data = await self._http_wrapper.response_to_json(raw_resp, "media state")
        return json_data.get("mediaSessionList") or []

    def _resolve_media_states(self, devices: dict[str, AmazonDevice]) -> None:
        """Recompute the serial-keyed media states from the tracked sessions.

        Every media player device gets an entry, idle ones an empty state. A
        device can appear in more than one session (for example grouped and
        standalone), but only one can be playing, so a PLAYING session takes
        priority over any other for that device. Only serials of known devices
        are kept.
        """
        states: dict[str, AmazonMediaState] = {
            serial: self._parse_now_playing({})
            for serial, device in devices.items()
            if device.media_player_supported
        }
        for session in self._media_sessions.values():
            is_playing = session.media_state.player_state == "PLAYING"
            for serial in session.device_serials:
                if serial not in devices:
                    continue
                existing = states.get(serial)
                if existing is None or is_playing or existing.player_state != "PLAYING":
                    states[serial] = session.media_state
        self._media_states = states

    async def sync_media_state(self, devices: dict[str, AmazonDevice]) -> None:
        """Fully sync media sessions and states from the endpoint."""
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
            self._media_sessions = {}
            self._media_states = {}
            return

        # the endpoint needs a device type / serial but returns all sessions
        session_list = await self._fetch_media_sessions(media_devices[0])
        self._media_sessions = {
            session.session_id: session
            for raw_session in session_list
            if (session := self._build_session(raw_session)) is not None
        }
        self._resolve_media_states(devices)

    async def apply_now_playing_update(
        self, payload: dict[str, Any], devices: dict[str, AmazonDevice]
    ) -> None:
        """Apply a NotifyNowPlayingUpdated push event."""
        async with self._media_states_lock:
            update = payload.get("update", {})
            now_playing = update.get("update", {}).get("nowPlayingData")
            session = self._media_sessions.get(update.get("taskSessionId"))
            if session is None or not now_playing:
                await self._sync_media_state(devices)
                return
            session.media_state = self._parse_now_playing(now_playing)
            self._resolve_media_states(devices)

    async def update_music_providers(self) -> None:
        """Update availables music providers."""
        query_string = {
            "skillId": "amzn1.ask.1p.music",
        }
        url = URL.joinpath(
            self._session_state_data.alexa_website_url, URI_MUSIC_PROVIDERS
        )
        url = url.with_query(query_string)
        _, resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=url,
        )
        provider_json = await self._http_wrapper.response_to_json(
            resp, "music providers", content_type=HTTP_CONTENT_TYPE_STREAM
        )
        _LOGGER.debug(
            "Music providers data received: %s",
            provider_json,
        )
        self._music_providers = {
            provider["id"]: AmazonMusicProvider(
                provider_id=provider["id"],
                provider_name=provider["displayName"],
                availability=provider["availability"],
                default_provider=provider["providerData"].get("isDefaultMusicProvider"),
            )
            for provider in provider_json[ARRAY_WRAPPER]
            if AmazonSequenceType.Music in provider["supportedProperties"]
            and provider.get("id")
            and provider["displayName"]
            and provider["availability"] == "AVAILABLE"
        }

    async def send_media_command(
        self, device: AmazonDevice, command: AmazonMediaControls
    ) -> None:
        """Send media control command."""
        query_string = {
            "deviceSerialNumber": device.serial_number,
            "deviceType": device.device_type,
        }
        url = URL.joinpath(
            self._session_state_data.alexa_website_url, URI_MEDIA_CONTROL
        )
        url = url.with_query(query_string)
        payload = {"type": command.value}
        await self._http_wrapper.session_request(
            method=HTTPMethod.POST,
            url=url,
            input_data=payload,
            json_data=True,
        )
