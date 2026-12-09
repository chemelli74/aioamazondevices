# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Main module for Amazon devices."""

import asyncio
import os
import stat
import tempfile
from collections.abc import Callable, Coroutine
from contextlib import ExitStack
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, TypeGuard

import httpx
import orjson
from aiohttp import ClientSession
from aiosignal import Signal
from anyio import to_thread

from aioamazondevices.implementation.communication import AlexaCommunicationsHandler
from aioamazondevices.implementation.device import AmazonDeviceHandler
from aioamazondevices.implementation.feature import AmazonFeatureHandler
from aioamazondevices.implementation.media import AmazonMediaHandler
from aioamazondevices.implementation.sensor import AmazonSensorHandler
from aioamazondevices.implementation.todo import AmazonToDoHandler

from . import __version__
from .const.http import (
    DEFAULT_SITE,
)
from .const.metadata import (
    ALEXA_INFO_SKILLS,
    VOLUME_MAX,
    VOLUME_MIN,
)
from .const.schedules import NOTIFICATION_DEBOUNCE_DELAY
from .exceptions import (
    CannotAuthenticate,
    CannotSetFeature,
    InvalidInputError,
    NoOnlineDevicesError,
)
from .http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from .implementation.dnd import AmazonDnDHandler
from .implementation.history import AmazonHistoryHandler
from .implementation.http2 import AmazonHTTP2Client
from .implementation.notification import AmazonNotificationHandler
from .implementation.sequence import AmazonSequenceHandler
from .login import AmazonLogin
from .structures import (
    AmazonDevice,
    AmazonDeviceSensor,
    AmazonDropInStatus,
    AmazonListEvent,
    AmazonListEventType,
    AmazonListInfo,
    AmazonListItem,
    AmazonMediaControls,
    AmazonMediaState,
    AmazonMusicProvider,
    AmazonPushMessage,
    AmazonSaveDataConfig,
    AmazonSchedule,
    AmazonSequenceType,
    AmazonVocalRecord,
    AmazonVolumeState,
)
from .utils import _LOGGER

SETTINGS_FILENAME = "settings.json"
SETTINGS_DEFAULT_DEVICE = "default_device"
_MAX_SETTINGS_BYTES = 64 * 1024


def _valid_identifier(value: object) -> TypeGuard[str]:
    """Check that an identifier is a nonempty string."""
    return isinstance(value, str) and bool(value.strip())


def _copy_login_data(value: object) -> dict[str, Any]:
    """Own a snapshot of stored login data and validate the required serial."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise CannotAuthenticate("Invalid stored Amazon login data")
    if value:
        device_info = value.get("device_info")
        serial = (
            device_info.get("device_serial_number")
            if isinstance(device_info, dict)
            else None
        )
        if not _valid_identifier(serial):
            raise CannotAuthenticate("Invalid stored Amazon device identifier")
    return deepcopy(value)


def _valid_volume(value: object) -> TypeGuard[int]:
    """Accept only integer volumes in the supported range, excluding bool."""
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and VOLUME_MIN <= value <= VOLUME_MAX
    )


def _valid_payload(value: object) -> bool:
    """Check the public feature payload container, not feature-specific values."""
    return value is None or isinstance(value, dict)


def _device_serial(payload: dict[str, Any]) -> str | None:
    """Extract a valid serial from a possibly malformed push payload."""
    doppler = payload.get("dopplerId")
    serial = doppler.get("deviceSerialNumber") if isinstance(doppler, dict) else None
    return serial if _valid_identifier(serial) else None


def _read_settings_bytes(path: Path) -> bytes:
    """Read only a bounded regular file, without following its final symlink."""
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Invalid settings file")
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Invalid settings file")
        with os.fdopen(fd, "rb", closefd=False) as file:
            raw = file.read(_MAX_SETTINGS_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > _MAX_SETTINGS_BYTES:
        raise ValueError("Settings file exceeds size limit")
    return raw


def _read_settings(path: Path) -> dict[str, Any]:
    """Read only the default device setting, ignoring malformed files safely."""
    try:
        settings = orjson.loads(_read_settings_bytes(path))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        _LOGGER.warning("Ignoring invalid settings file")
        return {}
    if not isinstance(settings, dict) or not _valid_identifier(
        serial := settings.get(SETTINGS_DEFAULT_DEVICE)
    ):
        _LOGGER.warning("Ignoring invalid settings file")
        return {}
    return {SETTINGS_DEFAULT_DEVICE: serial}


def _check_settings_destination(path: Path) -> None:
    """Allow a new file or an existing regular file, never a special file."""
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return
    if not stat.S_ISREG(mode):
        raise OSError("Invalid settings destination")


def _write_settings(path: Path, settings: dict[str, Any]) -> None:
    """Replace settings atomically, writing only the default device identifier."""
    serial = settings.get(SETTINGS_DEFAULT_DEVICE)
    if not _valid_identifier(serial):
        raise InvalidInputError("Invalid default device setting")
    data = orjson.dumps({SETTINGS_DEFAULT_DEVICE: serial})
    if len(data) > _MAX_SETTINGS_BYTES:
        raise InvalidInputError("Settings file exceeds size limit")

    path.parent.mkdir(parents=True, exist_ok=True)
    _check_settings_destination(path)

    # NamedTemporaryFile creates a private file on POSIX. Closing before
    # replacement also permits the normal Windows file-sharing semantics.
    with ExitStack() as cleanup:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            cleanup.callback(temporary.unlink, missing_ok=True)
            file.write(data)
        temporary.replace(path)
        cleanup.pop_all()


class AmazonEchoApi:
    """Queries Amazon for Echo devices."""

    def __init__(
        self,
        client_session: ClientSession,
        login_email: str,
        login_password: str,
        *,
        save_data: AmazonSaveDataConfig,
        login_data: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the scanner with a caller-owned HTTP session.

        Stored login data is copied on input. Login results remain live session
        data; callers should copy them before persisting a separate snapshot.
        The settings directory is supplied and trusted by the caller.
        """
        _LOGGER.debug("Initialize library v%s", __version__)

        self._settings_file = Path(save_data.path, SETTINGS_FILENAME)
        self._default_device_serial: str = ""
        self._settings_lock = asyncio.Lock()

        # Check if there is a previous login, otherwise use default (US)
        stored = _copy_login_data(login_data)
        site = stored.get("site", DEFAULT_SITE)
        self._session_state_data = AmazonSessionStateData(
            site, login_email, login_password, stored
        )

        self._http_wrapper = AmazonHttpWrapper(
            client_session,
            self._session_state_data,
            save_data,
        )

        self._login = AmazonLogin(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
        )

        self._device_handler = AmazonDeviceHandler(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
        )

        self._sensor_handler = AmazonSensorHandler(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
        )

        self._notification_handler = AmazonNotificationHandler(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
        )

        self._sequence_handler = AmazonSequenceHandler(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
        )

        self._dnd_handler = AmazonDnDHandler(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
        )

        self._media_handler = AmazonMediaHandler(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
        )

        self._feature_handler = AmazonFeatureHandler(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
        )

        self._history_handler = AmazonHistoryHandler(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
        )

        self._todo_handler = AmazonToDoHandler(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
        )

        self._communication_handler = AlexaCommunicationsHandler(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
        )

        self._device_volumes_initialized: bool = False
        self._dnd_initialized: bool = False
        self._dnd_lock = asyncio.Lock()
        self._device_volumes_lock = asyncio.Lock()
        # keeps an older snapshot from reaching subscribers after a newer one
        self._notification_lock = asyncio.Lock()
        # the sync still inside its debounce window, and so still cancellable
        self._notification_debounce_task: asyncio.Task[None] | None = None
        # a debounced sync waiting for the lock, its fetch covers later pushes
        self._notification_sync_queued: bool = False
        # strong refs, so a running sync cannot be garbage collected
        self._notification_tasks: set[asyncio.Task[None]] = set()
        # serializes the daily device refresh with a resync after reconnect,
        # so a resync cannot apply endpoint states of an outdated device list
        self._sensor_sync_lock = asyncio.Lock()
        self._http2_client: AmazonHTTP2Client | None = None
        # resync of pushed state after the HTTP2 stream reconnects
        self._resync_task: asyncio.Task[None] | None = None
        self._resync_pending: bool = False
        # set when a sensor resync failed, so the next poll retries it
        self._sensor_resync_required: bool = False
        # retried by the next poll, as no push replays a missed change
        self._notification_resync_required: bool = False

        # force initial refresh
        initial_time = datetime.now(UTC) - timedelta(days=2)
        self._last_daily_refresh: datetime = initial_time

        self.on_media_state_event = Signal[dict[str, AmazonMediaState]](self)
        self.on_volume_state_event = Signal[dict[str, AmazonVolumeState]](self)
        self.on_history_event = Signal[dict[str, AmazonVocalRecord]](self)
        self.on_todo_event = Signal[AmazonListEvent](self)
        self.on_dnd_event = Signal[dict[str, bool]](self)
        self.on_notification_event = Signal[dict[str, dict[str, AmazonSchedule]]](self)
        self.on_sensor_event: Signal[()] = Signal(self)

    @property
    def domain(self) -> str:
        """Return current Amazon domain."""
        return self._session_state_data.domain

    @property
    def login(self) -> AmazonLogin:
        """Return login."""
        return self._login

    @property
    def routines(self) -> list[str]:
        """Return routines."""
        return self._sequence_handler.routines

    @property
    def todo_lists(self) -> list[AmazonListInfo]:
        """Return ToDo lists."""
        return self._todo_handler.lists

    @property
    def sensors(self) -> dict[str, dict[str, AmazonDeviceSensor]]:
        """Return sensors keyed by serial number, then sensor key."""
        return self._sensor_handler.sensors

    async def get_default_device(self) -> AmazonDevice:
        """Return default device."""
        device = self._device_handler.devices.get(self._default_device_serial)
        if device is None:
            raise NoOnlineDevicesError(len(self._device_handler.devices))
        return device

    async def set_default_device(self, device: AmazonDevice) -> None:
        """Set default device and persist its serial number."""
        async with self._settings_lock:
            serial = device.serial_number
            await self._save_settings({SETTINGS_DEFAULT_DEVICE: serial})
            self._default_device_serial = serial

    async def _init_default_device(self) -> None:
        """Resolve default device serial from settings or the first online device.

        Online devices that can be spoken to are preferred, as voice commands
        and routines are sent to the default device.
        """
        if self._default_device_serial in self._device_handler.devices:
            return
        self._default_device_serial = ""

        settings = await self._load_settings()
        if (
            serial_number := settings.get(SETTINGS_DEFAULT_DEVICE)
        ) and serial_number in self._device_handler.devices:
            self._default_device_serial = serial_number
            return

        # Use first online device as default if no default device has been set yet
        online_devices = [
            device for device in self._device_handler.devices.values() if device.online
        ]
        if not online_devices:
            raise NoOnlineDevicesError(len(self._device_handler.devices))

        # accounts without a voice device (e.g. thermostat only) still need one
        device = next(
            (device for device in online_devices if device.voice_control_supported),
            online_devices[0],
        )
        self._default_device_serial = device.serial_number

    async def _load_settings(self) -> dict[str, Any]:
        """Load persisted settings from disk."""
        return await to_thread.run_sync(_read_settings, self._settings_file)

    async def _save_settings(self, settings: dict[str, Any]) -> None:
        """Persist settings to disk without exposing local paths in errors."""
        try:
            await to_thread.run_sync(_write_settings, self._settings_file, settings)
        except (OSError, ValueError):
            error = InvalidInputError("Unable to persist device settings")
        else:
            return
        raise error

    @property
    async def music_providers(self) -> dict[str, AmazonMusicProvider]:
        """Return music providers."""
        return await self._media_handler.music_providers

    async def _refresh_basic_data(self) -> bool:
        """Refresh base data if interval has passed.

        Returns True if the refresh ran, which includes a full sensor sync.
        """
        refreshed = False
        delta_daily = datetime.now(UTC) - self._last_daily_refresh
        if delta_daily >= timedelta(days=1):
            _LOGGER.debug(
                "Refreshing devices data after %s",
                str(timedelta(minutes=round(delta_daily.total_seconds() / 60))),
            )
            # Request various data that doesn't change that often
            async with self._sensor_sync_lock:
                await self._device_handler.update_devices()
                # device query has all initial state to sync sensors
                self._sensor_handler.full_sensor_sync(
                    self._device_handler.devices, self._device_handler.endpoint_states
                )
                self._sensor_resync_required = False
            await self._media_handler.update_music_providers()
            await self._sequence_handler.update_routines()
            await self._todo_handler.update_lists()

            self._last_daily_refresh = datetime.now(UTC)
            refreshed = True

        # Resolve the default device only once devices are loaded: sensor-only
        # devices (e.g. Amazon Air Quality Monitor) are created by
        # update_devices() and would otherwise be missed, aborting the refresh
        # with NoOnlineDevicesError.
        await self._init_default_device()

        return refreshed

    async def get_devices_data(
        self,
    ) -> dict[str, AmazonDevice]:
        """Get Amazon devices data.

        Only sensors Amazon does not push (e.g. motion, light, connectivity) are
        refreshed by each call. Pushed sensors (e.g. temperature, air quality)
        are refreshed by HTTP2 push events, so need start_http2_processing.
        """
        # Perform a refresh to ensure your data is as up-to-date as possible.
        sensors_synced = await self._refresh_basic_data()

        devices = self._device_handler.devices
        communications = (
            await self._communication_handler.get_communication_preferences(
                list(devices.values())
            )
        )
        self._update_device_settings(devices, communications)

        # retry a resync that failed after an HTTP2 reconnect
        if self._sensor_resync_required:
            await self._resync_sensors()
            sensors_synced = True

        if self._notification_resync_required:
            await self.sync_notifications()

        # a full sync already fetched every sensor, so polling again straight
        # after only adds an API call that Amazon may rate limit
        if not sensors_synced:
            await self._sensor_handler.update_polled_sensors()
        # devices are rebuilt by a refresh, so always reapply online status
        self._sensor_handler.update_device_online_statuses(devices)

        return devices

    def _update_device_settings(
        self,
        devices: dict[str, AmazonDevice],
        communications: dict[str, dict[str, str]],
    ) -> None:
        """Update communication settings of all devices."""
        for device in devices.values():
            device.communication_settings = (
                communications.get(device.serial_number) or {}
            )

    async def start_http2_processing(
        self,
        httpx_client: httpx.AsyncClient,
        on_reauth_required: Callable[[], Coroutine[Any, Any, None]] | None = None,
        *,
        on_smart_home_change: Callable[[str | None], Coroutine[Any, Any, None]]
        | None = None,
    ) -> asyncio.Task[None]:
        """Start HTTP2 background processing.

        returns as Task so callers can decide how to handle it.
        awaiting task will block until http2 processing is stopped or errors
        to capture errors without blocking, callers can add a done callback to the task.

        httpx client must have http2 enabled and a timeout of None to
        allow for long-lived connections.
        Caller is responsible for ensuring its properly configured and closed after use.

        Required for pushed sensors (e.g. temperature, air quality), which are
        only refreshed by push events.

        With on_smart_home_change, only endpoint invalidations are delivered.
        None signals a connection or reconnection. No unrelated device data
        is fetched. Stop processing before changing the callback or mode.
        """
        if not self._http2_client:
            self._http2_client = AmazonHTTP2Client(
                http_wrapper=self._http_wrapper,
                session_state_data=self._session_state_data,
                httpx_client=httpx_client,
                on_reauth_required=on_reauth_required,
            )
            if on_smart_home_change is None:
                self._http2_client.on_push_event.append(self._http2_push_event_handler)
                self._http2_client.on_connected.append(
                    self._handle_notification_change_event
                )
                self._http2_client.on_reconnected.append(
                    self._http2_reconnected_handler
                )
            else:
                self._http2_client.on_push_event.append(
                    partial(self._forward_smart_home_change, on_smart_home_change)
                )
                self._http2_client.on_connected.append(
                    partial(on_smart_home_change, None)
                )
                self._http2_client.on_reconnected.append(
                    partial(on_smart_home_change, None)
                )
            self._http2_client.on_push_event.freeze()
            self._http2_client.on_connected.freeze()
            self._http2_client.on_reconnected.freeze()

        return await self._http2_client.start_processing()

    @staticmethod
    async def _forward_smart_home_change(
        callback: Callable[[str | None], Coroutine[Any, Any, None]],
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        """Forward only endpoint identifiers, never trust pushed property values."""
        if event_type != AmazonPushMessage.SmartHome.value:
            return
        entity = payload.get("entity")
        endpoint_id = entity.get("id") if isinstance(entity, dict) else None
        state = payload.get("data")
        if not _valid_identifier(endpoint_id) or not isinstance(state, dict):
            return
        if not isinstance(state.get("features"), list):
            return
        await callback(endpoint_id)

    def login_data_snapshot(self) -> dict[str, Any]:
        """Return an owned copy of current login data, including refreshed tokens.

        The caller must protect these bearer credentials from logs and exports.
        """
        return deepcopy(self._session_state_data.login_stored_data)

    async def stop_http2_processing(self) -> None:
        """Stop HTTP2 background processing."""
        # stop push events first, so no new notification task can start
        # while the existing ones are drained
        try:
            if self._http2_client:
                await self._http2_client.stop_processing()
                self._http2_client = None
        finally:
            await self._stop_background_tasks()

    async def _stop_background_tasks(self) -> None:
        """Cancel and drain API-owned tasks without closing caller-owned clients."""
        tasks = tuple(self._notification_tasks)
        for task in tasks:
            task.cancel()
        # wait, so no sync is still using the session once we return
        await asyncio.gather(*tasks, return_exceptions=True)
        self._notification_debounce_task = None

        if (resync_task := self._resync_task) and not resync_task.done():
            resync_task.cancel()
            try:
                await resync_task
            except asyncio.CancelledError:
                if (t := asyncio.current_task()) and t.cancelling():
                    raise
        self._resync_task = None
        self._resync_pending = False

    async def _http2_reconnected_handler(self) -> None:
        """Resync pushed state in the background, as pushes may have been missed.

        Runs as a separate task so the stream is not blocked by the queries,
        and a failed query cannot take the stream down.
        """
        if self._resync_task and not self._resync_task.done():
            # reconnected again mid-resync, run once more when it completes
            self._resync_pending = True
            return
        self._resync_task = asyncio.create_task(
            self._resync_after_reconnect(), name="aioamazondevices_resync"
        )

    async def _resync_after_reconnect(self) -> None:
        """Resync all pushed state, best effort."""
        while True:
            self._resync_pending = False
            _LOGGER.debug("HTTP2 stream reconnected, resyncing pushed state")

            try:
                await self._resync_sensors()
            except Exception:  # noqa: BLE001
                _LOGGER.warning(
                    "Sensor resync after HTTP2 reconnect failed, retrying on next poll"
                )
                self._sensor_resync_required = True

            # on failure the flags stay cleared, so the next push event
            # triggers the full sync before applying its update
            self._dnd_initialized = False
            self._device_volumes_initialized = False
            sync_calls = [self.sync_dnd_state, self.sync_media_state]
            # notification changes are not sent in the push, so only refetch
            # them for subscribers
            if self.on_notification_event.frozen:
                sync_calls.append(self.sync_notifications)
            for sync_call in sync_calls:
                try:
                    await sync_call()
                except Exception:  # noqa: BLE001
                    _LOGGER.warning(
                        "%s after HTTP2 reconnect failed", sync_call.__name__
                    )

            if not self._resync_pending:
                return

    async def _resync_sensors(self) -> None:
        """Resync sensors from the endpoint states of the known devices."""
        async with self._sensor_sync_lock:
            await self._device_handler.update_endpoint_states()
            self._sensor_handler.full_sensor_sync(
                self._device_handler.devices, self._device_handler.endpoint_states
            )
            self._sensor_resync_required = False
        await self._emit_sensor_event()

    async def _http2_push_event_handler(
        self, event_type: str, payload: dict[str, Any]
    ) -> None:
        _LOGGER.debug("Received HTTP2 push event")

        match event_type:
            case AmazonPushMessage.VolumeChange.value:
                await self._handle_volume_change_event(payload)
            case AmazonPushMessage.EqualizerStateChange.value:
                await self._handle_eq_event_as_history_proxy()
            case AmazonPushMessage.AudioPlayerState.value:
                await self._handle_audio_player_state_event()
            case AmazonPushMessage.ItemChange.value:
                await self._handle_item_change_event(payload)
            case AmazonPushMessage.DoNotDisturbChange.value:
                await self._handle_dnd_event(payload)
            case AmazonPushMessage.NotificationChange.value:
                await self._handle_notification_change_event()
            case AmazonPushMessage.SmartHome.value:
                await self._handle_smart_home_event(payload)
            case _:
                _LOGGER.debug("Unhandled push event type")

    async def _handle_smart_home_event(self, payload: dict[str, Any]) -> None:
        # the endpoint ID is under "entity" and "data" holds the changed
        # features, in the same shape as a GraphQL endpoint state
        entity = payload.get("entity")
        endpoint_id = entity.get("id") if isinstance(entity, dict) else None
        endpoint_state = payload.get("data")
        if not isinstance(endpoint_id, str) or not isinstance(endpoint_state, dict):
            _LOGGER.warning("Received malformed smart home event")
            return
        if not self._sensor_handler.is_tracked_endpoint(endpoint_id):
            _LOGGER.debug("Ignoring smart home event for untracked endpoint")
            return
        sensor_values = self._sensor_handler.parse_endpoint_state(
            endpoint_id, endpoint_state
        )
        if not self._sensor_handler.store_values(sensor_values):
            # value has not changed so do not notify subscribers
            return
        await self._emit_sensor_event()

    async def _emit_sensor_event(self) -> None:
        """Notify subscribers that sensor state has changed."""
        if self.on_sensor_event.frozen:
            _LOGGER.debug("Emitting sensor state event to subscribers")
            await self.on_sensor_event.send()

    async def _handle_volume_change_event(self, payload: dict[str, Any]) -> None:
        # The lock serializes the full sync with incremental updates, so that a
        # sync response predating this event cannot overwrite it.
        async with self._device_volumes_lock:
            # Ensure initial full sync happens before applying incremental updates
            if not self._device_volumes_initialized:
                await self._media_handler.sync_device_volumes()
                self._device_volumes_initialized = True

            if serial := _device_serial(payload):
                setting = payload.get("volumeSetting")
                muted = payload.get("isMuted")
                if (setting is not None and not _valid_volume(setting)) or (
                    muted is not None and not isinstance(muted, bool)
                ):
                    _LOGGER.warning("Received malformed volume event")
                    return
                volume = AmazonVolumeState(setting, muted)
                # check if device is part of a cluster
                self._media_handler.update_cached_device_volume(serial, volume)
                if volume_device := self._device_handler.devices.get(serial):
                    for parent_serial in volume_device.parent_clusters:
                        if parent_cluster := self._device_handler.devices.get(
                            parent_serial
                        ):
                            self._media_handler.update_cached_speaker_group_volume(
                                parent_serial,
                                list(parent_cluster.device_cluster_members),
                            )

        await self._emit_volume_state_event()

    async def _handle_eq_event_as_history_proxy(self) -> None:
        if not self.on_history_event.frozen:
            _LOGGER.debug("No vocal history subscribers, skipping fetch")
            return
        vocal_history = await self._history_handler.get_vocal_history()
        await self._emit_history_event(vocal_history)

    async def _handle_audio_player_state_event(self) -> None:
        if not self._device_handler.devices:
            _LOGGER.debug(
                "Skipping media state sync for push event because devices "
                "have not been loaded yet"
            )
            return

        await self._media_handler.sync_media_state(self._device_handler.devices)
        await self._emit_media_state_event()

    async def _handle_notification_change_event(self) -> None:
        if not self.on_notification_event.frozen:
            _LOGGER.debug("No notification subscribers, skipping fetch")
            return
        # Amazon sends a burst of these for a single timer/alarm/reminder change,
        # so collapse them into one call to the notifications endpoint.
        if self._notification_debounce_task:
            self._notification_debounce_task.cancel()

        task = asyncio.create_task(self._debounced_notification_sync())
        self._notification_debounce_task = task
        self._notification_tasks.add(task)
        task.add_done_callback(self._notification_tasks.discard)

    async def _debounced_notification_sync(self) -> None:
        """Sync notifications once the push event burst has settled."""
        try:
            await asyncio.sleep(NOTIFICATION_DEBOUNCE_DELAY)
        except asyncio.CancelledError:
            # Superseded by a newer push event
            return
        self._notification_debounce_task = None

        if self._notification_sync_queued:
            return
        self._notification_sync_queued = True
        try:
            await self._notification_lock.acquire()
        finally:
            # cleared once fetching, so a push during the fetch queues another
            self._notification_sync_queued = False
        try:
            await self._sync_notifications_locked()
        except Exception:  # noqa: BLE001
            # A detached task must not expose unhandled exception details.
            self._notification_resync_required = True
            _LOGGER.warning("Notification push sync failed, retrying on next poll")
        finally:
            self._notification_lock.release()

    async def _handle_item_change_event(self, payload: dict[str, Any]) -> None:
        list_id = payload.get("listId")
        item_id = payload.get("listItemId")
        event_name = payload.get("eventName")

        if not (
            _valid_identifier(list_id)
            and _valid_identifier(item_id)
            and _valid_identifier(event_name)
        ):
            _LOGGER.warning("Received malformed ItemChange payload")
            return

        if event_name not in AmazonListEventType:
            _LOGGER.warning("Received unsupported list event type")
            return

        list_event_type = AmazonListEventType(event_name)

        items = None
        if list_event_type != AmazonListEventType.DELETED:
            list_items = await self.get_todo_list_items(list_id)
            items = list_items.get(item_id)
            if items is None:
                _LOGGER.debug("Ignoring list event for missing item")
                return

        list_event = AmazonListEvent(list_id, item_id, list_event_type, items=items)

        await self._emit_todo_event(list_event)

    async def call_alexa_speak(
        self,
        device: AmazonDevice,
        text_to_speak: str,
    ) -> None:
        """Call Alexa.Speak to send a message."""
        await self._sequence_handler.send_message(
            device, AmazonSequenceType.Speak, text_to_speak
        )

    async def call_alexa_announcement(
        self,
        device: AmazonDevice,
        text_to_announce: str,
        display_text: str | None = None,
    ) -> None:
        """Send an announcement with an optional display body.

        An omitted, None, or empty display_text uses the spoken text.
        The spoken text and display title stay unchanged.
        The optional display_text accepts positional or keyword use.
        """
        await self._sequence_handler.send_message(
            device,
            AmazonSequenceType.Announcement,
            text_to_announce,
            display_text=display_text,
        )

    async def call_alexa_sound(
        self,
        device: AmazonDevice,
        sound_name: str,
    ) -> None:
        """Call Alexa.Sound to play sound."""
        await self._call_alexa_command_per_cluster_member(
            device, AmazonSequenceType.Sound, sound_name
        )

    async def call_alexa_music(
        self,
        device: AmazonDevice,
        search_phrase: str,
        provider_id: str,
    ) -> None:
        """Call Alexa.Music.PlaySearchPhrase to play music."""
        if not _valid_identifier(provider_id) or not (
            await self._media_handler.music_providers
        ).get(provider_id):
            raise InvalidInputError("Requested music provider is not available")

        await self._sequence_handler.send_message(
            device, AmazonSequenceType.Music, search_phrase, provider_id
        )

    async def call_alexa_text_command(
        self,
        device: AmazonDevice,
        text_command: str,
    ) -> None:
        """Call Alexa.TextCommand to issue command."""
        await self._call_alexa_command_per_cluster_member(
            device, AmazonSequenceType.TextCommand, text_command
        )

    async def call_alexa_skill(
        self,
        device: AmazonDevice,
        skill_name: str,
    ) -> None:
        """Call Alexa.LaunchSkill to launch a skill."""
        await self._call_alexa_command_per_cluster_member(
            device, AmazonSequenceType.LaunchSkill, skill_name
        )

    async def call_alexa_info_skill(
        self,
        device: AmazonDevice,
        info_skill: str,
    ) -> None:
        """Call Info skill."""
        if not _valid_identifier(info_skill) or info_skill not in ALEXA_INFO_SKILLS:
            raise InvalidInputError("Unsupported info skill")
        await self._call_alexa_command_per_cluster_member(device, info_skill, "")

    async def call_routine(
        self,
        routine_name: str,
    ) -> None:
        """Call routine."""
        # Routines are not device specific
        # but a device is needed to call them anyway.
        await self._call_alexa_command_per_cluster_member(
            await self.get_default_device(),
            AmazonSequenceType.Routines,
            routine_name,
        )

    async def set_device_volume(self, device: AmazonDevice, volume: int) -> None:
        """Set device volume."""
        if not _valid_volume(volume):
            raise InvalidInputError(
                f"Volume must be between {VOLUME_MIN} and {VOLUME_MAX}"
            )
        await self._call_alexa_command_per_cluster_member(
            device, AmazonSequenceType.Volume, str(volume)
        )

    async def _call_alexa_command_per_cluster_member(
        self,
        device: AmazonDevice,
        message_type: str,
        message_body: str,
        music_provider_id: str | None = None,
    ) -> None:
        """Call Alexa command per cluster member."""
        members = self._device_handler.devices
        targets: list[AmazonDevice] | None
        try:
            targets = [members[serial] for serial in device.device_cluster_members]
        except KeyError:
            targets = None
        if targets is None:
            raise InvalidInputError("Device cluster member is unavailable")
        for target in targets:
            await self._sequence_handler.send_message(
                target,
                message_type,
                message_body,
                music_provider_id,
            )

    async def update_routines(self) -> None:
        """Update routines."""
        await self._sequence_handler.update_routines()

    async def send_media_command(
        self, device: AmazonDevice, command: AmazonMediaControls
    ) -> None:
        """Send media control command."""
        if command == AmazonMediaControls.Stop:
            await self._call_alexa_command_per_cluster_member(
                device, AmazonSequenceType.Stop, ""
            )
            return
        await self._media_handler.send_media_command(device, command)

    async def set_do_not_disturb(self, device: AmazonDevice, enable: bool) -> None:
        """Set Do Not Disturb status for a device."""
        await self._dnd_handler.set_do_not_disturb(device, enable)
        # Amazon sends no push event for some devices, e.g. Echo Show
        await self._apply_dnd_state(device.serial_number, enable)

    async def call_feature_operation(
        self,
        device: AmazonDevice,
        feature_name: str,
        operation_name: str,
        command_payload: dict[str, Any] | None = None,
        instance: str | None = None,
    ) -> None:
        """Invoke a feature operation on a device endpoint.

        Raises CannotSetFeature if the operation fails.
        """
        if not _valid_identifier(device.endpoint_id):
            raise CannotSetFeature("Device does not have an endpoint ID.")
        if not (
            _valid_identifier(feature_name)
            and _valid_identifier(operation_name)
            and (instance is None or instance == "" or _valid_identifier(instance))
            and _valid_payload(command_payload)
        ):
            raise CannotSetFeature("Invalid feature operation parameters.")
        if not (feat := device.features.get(feature_name)) or not (
            feat_instance := feat.get(instance or "")
        ):
            raise CannotSetFeature("Device does not have the requested feature.")

        if operation_name not in feat_instance.supported_operations:
            raise CannotSetFeature("Operation not valid for the requested feature.")

        await self._feature_handler.set_feature(
            endpoint_id=device.endpoint_id,
            feature_name=feature_name,
            operation_name=operation_name,
            command_payload=command_payload,
            instance=instance,
        )

    async def set_communication_status(
        self, device: AmazonDevice, enable: bool
    ) -> None:
        """Set communication enabled status for a device."""
        await self._communication_handler.set_communication_status(device, enable)

    async def set_dropin_status(
        self, device: AmazonDevice, dropin: AmazonDropInStatus
    ) -> None:
        """Set communication drop-in enabled status for a device."""
        await self._communication_handler.set_dropin_status(device, dropin)

    async def set_announcement_status(self, device: AmazonDevice, enable: bool) -> None:
        """Set announcements enabled status for a device."""
        await self._communication_handler.set_announcement_status(device, enable)

    async def sync_media_state(self) -> None:
        """Sync media state.

        This will be called at startup to sync media state of all devices
        and can be called later to refresh media state.
        """
        async with self._device_volumes_lock:
            await self._media_handler.sync_device_volumes()
            self._device_volumes_initialized = True

        await self._emit_volume_state_event()
        await self._media_handler.sync_media_state(self._device_handler.devices)
        await self._emit_media_state_event()

    async def _emit_media_state_event(self) -> None:
        """Emit media state data to subscribers."""
        if self.on_media_state_event.frozen:
            _LOGGER.debug("Emitting media state event to subscribers")
            await self.on_media_state_event.send(await self._media_handler.media_states)

    async def _emit_volume_state_event(self) -> None:
        """Emit volume event to subscribers."""
        if self.on_volume_state_event.frozen:
            _LOGGER.debug("Emitting volume state event to subscribers")
            await self.on_volume_state_event.send(
                await self._media_handler.device_volumes
            )

    async def _emit_notification_event(
        self, notifications: dict[str, dict[str, AmazonSchedule]]
    ) -> None:
        """Emit notification event to subscribers."""
        if self.on_notification_event.frozen:
            _LOGGER.debug("Emitting notification event to subscribers")
            await self.on_notification_event.send(notifications)

    async def _emit_todo_event(self, list_event: AmazonListEvent) -> None:
        """Emit todo event to subscribers."""
        if self.on_todo_event.frozen:
            _LOGGER.debug("Emitting todo event to subscribers")
            await self.on_todo_event.send(list_event)

    async def sync_history_state(self) -> dict[str, AmazonVocalRecord]:
        """Sync history state.

        This will be called at startup to sync history state of all devices
        and can be called later to refresh history state.
        """
        return await self._history_handler.get_vocal_history()

    async def _emit_history_event(
        self, vocal_history: dict[str, AmazonVocalRecord]
    ) -> None:
        """Emit vocal history event to subscribers."""
        # Unlike the other emit helpers, there is no check for subscribers here,
        # as the only caller already returns early without them.
        _LOGGER.debug("Emitting vocal history event to subscribers")
        await self.on_history_event.send(vocal_history)

    async def set_todo_list_item_checked_status(
        self, list_id: str, item_id: str, checked: bool, version: int
    ) -> None:
        """Set ToDo list item checked status."""
        await self._todo_handler.set_item_checked_status(
            list_id, item_id, checked, version
        )

    async def add_todo_list_item(self, list_id: str, item_name: str) -> None:
        """Add item to a ToDo list."""
        await self._todo_handler.add_item(list_id, item_name)

    async def delete_todo_list_item(
        self, list_id: str, item_id: str, version: int
    ) -> None:
        """Delete item from a ToDo list."""
        await self._todo_handler.delete_item(list_id, item_id, version)

    async def rename_todo_list_item(
        self, list_id: str, item_id: str, new_name: str, version: int
    ) -> None:
        """Rename ToDo list item."""
        await self._todo_handler.rename_item(list_id, item_id, new_name, version)

    async def get_todo_list_items(self, list_id: str) -> dict[str, AmazonListItem]:
        """Return ToDo all list items."""
        items = await self._todo_handler.get_list_items(list_id)

        return {item.id: item for item in items}

    async def restart_device(self, device: AmazonDevice) -> None:
        """Restart a device."""
        await self._device_handler.restart_device(device)

    async def sync_notifications(self) -> None:
        """Sync notifications state.

        This will be called at startup to sync alarms, timers and reminders
        of all devices and can be called later to refresh them.
        Must not be awaited from an on_notification_event subscriber,
        as the lock is held while subscribers run.
        """
        async with self._notification_lock:
            await self._sync_notifications_locked()

    async def _sync_notifications_locked(self) -> None:
        """Fetch and emit notifications, with _notification_lock held."""
        # set first, so a raised fetch error is retried too
        self._notification_resync_required = True
        notifications = await self._notification_handler.get_notifications()
        if notifications is None:
            _LOGGER.debug("Notification fetch returned None, skipping update")
            return

        self._notification_resync_required = False
        await self._emit_notification_event(notifications)

    async def sync_dnd_state(self) -> None:
        """Sync Do Not Disturb state for all devices."""
        async with self._dnd_lock:
            await self._dnd_handler.sync_do_not_disturb_status()
            self._dnd_initialized = True

        await self._emit_dnd_state_event()

    async def _handle_dnd_event(self, payload: dict[str, Any]) -> None:
        serial = _device_serial(payload)
        enabled = payload.get("enabled")
        if not isinstance(enabled, bool):
            _LOGGER.warning("Received DND event with no valid 'enabled' field")
            return
        if not serial:
            return

        await self._apply_dnd_state(serial, enabled)

    async def _apply_dnd_state(self, serial: str, enabled: bool) -> None:
        """Update the cached DND state of a device and emit all states."""
        # The lock serializes the full sync with incremental updates, so that a
        # sync response predating this update cannot overwrite it.
        async with self._dnd_lock:
            # Ensure initial full sync happens before applying incremental updates
            synced = not self._dnd_initialized
            if synced:
                await self._dnd_handler.sync_do_not_disturb_status()
                self._dnd_initialized = True
            # A push event echoing a set already applied carries nothing new
            elif self._dnd_handler.dnd_states.get(serial) == enabled:
                return

            self._dnd_handler.update_cached_dnd_state(serial, enabled)

        await self._emit_dnd_state_event()

    async def _emit_dnd_state_event(self) -> None:
        """Emit dnd event to subscribers."""
        if self.on_dnd_event.frozen:
            _LOGGER.debug("Emitting dnd state event to subscribers")
            await self.on_dnd_event.send(self._dnd_handler.dnd_states)
