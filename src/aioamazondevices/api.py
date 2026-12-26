# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Main module for Amazon devices."""

import asyncio
from collections.abc import Callable, Coroutine
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import httpx
import meteorjson
from aiohttp import ClientSession
from aiosignal import Signal
from anyio import Path

from aioamazondevices.const.devices import SPEAKER_GROUP_FAMILY
from aioamazondevices.implementation.communication import AlexaCommunicationsHandler
from aioamazondevices.implementation.device import AmazonDeviceHandler
from aioamazondevices.implementation.feature import AmazonFeatureHandler
from aioamazondevices.implementation.media import AmazonMediaHandler
from aioamazondevices.implementation.network import AmazonNetworkHandler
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
    CannotRetrieveData,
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
    AmazonTimer,
    AmazonVocalRecord,
    AmazonVolumeState,
)
from .utils import _LOGGER, scrub_fields

SETTINGS_FILENAME = "settings.json"
SETTINGS_DEFAULT_DEVICE = "default_device"

# set to the owning api while it emits notification events, so a subscriber
# that calls sync_notifications back in -- directly or from a task it spawns,
# which inherits this context -- is a no-op instead of deadlocking on the lock
_notification_emitting: ContextVar[object | None] = ContextVar(
    "aioamazondevices_notification_emitting", default=None
)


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
        """Initialize the scanner."""
        _LOGGER.debug("Initialize library v%s", __version__)

        self._settings_file = Path(save_data.path, SETTINGS_FILENAME)
        self._default_device_serial: str = ""

        # Check if there is a previous login, otherwise use default (US)
        site = login_data.get("site", DEFAULT_SITE) if login_data else DEFAULT_SITE
        _LOGGER.debug("Using site: %s", site)

        self._session_state_data = AmazonSessionStateData(
            site, login_email, login_password, login_data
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

        self._network_handler = AmazonNetworkHandler(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
        )

        self._device_handler = AmazonDeviceHandler(
            http_wrapper=self._http_wrapper,
            session_state_data=self._session_state_data,
            network_handler=self._network_handler,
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
        self._media_state_initialized: bool = False
        self._dnd_initialized: bool = False
        self._dnd_lock = asyncio.Lock()
        self._device_volumes_lock = asyncio.Lock()
        # serializes syncs, so independent callers each fetch and emit in turn
        # rather than overlapping (a re-entrant subscriber call skips it)
        self._notification_lock = asyncio.Lock()
        # the sync still inside its debounce window, and so still cancellable
        self._notification_debounce_task: asyncio.Task[None] | None = None
        # a background sync queued behind the lock but not yet fetching: bounds
        # the debounced path to one waiter, as queued syncs all fetch the same
        # current state (independent sync_notifications callers still serialize)
        self._notification_background_queued: bool = False
        # the debounced task that reserved that slot, so a stranded reservation
        # can be told apart from one a waiter still holds
        self._notification_background_owner: asyncio.Task[None] | None = None
        # strong refs, so a detached sync cannot be garbage collected mid-run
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
        self.on_timers_event = Signal[dict[str, list[AmazonTimer]]](self)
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
        return self._device_handler.devices[self._default_device_serial]

    async def set_default_device(self, device: AmazonDevice) -> None:
        """Set default device and persist its serial number."""
        self._default_device_serial = device.serial_number
        await self._save_settings(
            {SETTINGS_DEFAULT_DEVICE: self._default_device_serial}
        )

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
        if not await self._settings_file.exists():
            return {}

        try:
            settings = meteorjson.loads(await self._settings_file.read_bytes())
        except meteorjson.JSONDecodeError:
            _LOGGER.warning("Ignoring invalid settings file: %s", self._settings_file)
            return {}

        if not isinstance(settings, dict):
            _LOGGER.warning(
                "Ignoring non-object settings file: %s", self._settings_file
            )
            return {}

        return cast("dict[str, Any]", settings)

    async def _save_settings(self, settings: dict[str, Any]) -> None:
        """Persist settings to disk."""
        await self._settings_file.parent.mkdir(parents=True, exist_ok=True)
        await self._settings_file.write_bytes(meteorjson.dumps(settings))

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

        # retry a failed sync on a detached task: results reach consumers via
        # events, not a return value, so not awaiting keeps the poll from
        # blocking and safe to call from a subscriber. Skip when a sync is
        # already pending, so frequent polls don't keep cancelling its debounce
        # and starve the retry.
        if self._notification_resync_required and not self._notification_debounce_task:
            self._request_notification_sync()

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
        """
        if not self._http2_client:
            # repair a reservation stranded by a cancelled stop, so the debounce
            # path is not wedged; a waiter that still holds the slot keeps it
            if not self._background_waiter_is_live():
                self._notification_background_queued = False
            self._http2_client = AmazonHTTP2Client(
                http_wrapper=self._http_wrapper,
                session_state_data=self._session_state_data,
                httpx_client=httpx_client,
                on_reauth_required=on_reauth_required,
            )
            self._http2_client.on_push_event.append(self._http2_push_event_handler)
            self._http2_client.on_push_event.freeze()
            # changes made before the stream opened were never pushed
            self._http2_client.on_connected.append(
                self._handle_notification_change_event
            )
            self._http2_client.on_connected.freeze()
            self._http2_client.on_reconnected.append(self._http2_reconnected_handler)
            self._http2_client.on_reconnected.freeze()

        return await self._http2_client.start_processing()

    async def stop_http2_processing(self) -> None:
        """Stop HTTP2 background processing."""
        # stop push events first, so no new notification task can start
        # while the existing ones are drained
        if self._http2_client:
            await self._http2_client.stop_processing()
            self._http2_client = None

        tasks = tuple(self._notification_tasks)
        for task in tasks:
            task.cancel()
        # wait, so no sync is still using the session once we return
        await asyncio.gather(*tasks, return_exceptions=True)
        self._notification_debounce_task = None
        self._notification_background_queued = False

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

            # Clear this before the awaits below: until the post-reconnect media
            # sync runs, the cached session membership may be stale (a session
            # could have moved to another device while disconnected), so any
            # now-playing push must trigger a full sync before applying.
            self._media_state_initialized = False

            try:
                await self._resync_sensors()
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning(
                    "Sensor resync after HTTP2 reconnect failed, "
                    "retrying on next poll: %s",
                    err,
                )
                self._sensor_resync_required = True

            # on failure the flags stay cleared, so the next push event
            # triggers the full sync before applying its update
            self._dnd_initialized = False
            self._device_volumes_initialized = False
            for sync_call in (self.sync_dnd_state, self.sync_media_state):
                try:
                    await sync_call()
                except Exception as err:  # noqa: BLE001
                    _LOGGER.warning(
                        "%s after HTTP2 reconnect failed: %s", sync_call.__name__, err
                    )

            # Notification changes are not in the push, so only refetch when
            # something subscribes. The lock serializes this after any in-flight
            # sync, so it fetches afresh rather than relying on one that ran
            # before the reconnect and may have missed a change.
            if self.on_notification_event.frozen or self.on_timers_event.frozen:
                try:
                    await self._run_notification_sync()
                except asyncio.CancelledError:
                    # a subscriber's own future was cancelled, not this task, so
                    # don't abandon a pending resync; teardown cancels this task
                    # itself, which still propagates
                    if (t := asyncio.current_task()) and t.cancelling():
                        raise
                    _LOGGER.warning(
                        "sync_notifications after HTTP2 reconnect was cancelled"
                    )
                except Exception as err:  # noqa: BLE001
                    _LOGGER.warning(
                        "sync_notifications after HTTP2 reconnect failed: %s", err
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
        _LOGGER.debug("Event - %s : Payload - %s", event_type, scrub_fields(payload))

        match event_type:
            case AmazonPushMessage.VolumeChange.value:
                await self._handle_volume_change_event(payload)
            case AmazonPushMessage.EqualizerStateChange.value:
                await self._handle_eq_event_as_history_proxy()
            case AmazonPushMessage.MediaSessionsUpdated.value:
                await self._handle_media_sessions_updated_event()
            case AmazonPushMessage.NowPlayingUpdated.value:
                await self._handle_now_playing_updated_event(payload)
            case AmazonPushMessage.ItemChange.value:
                await self._handle_item_change_event(payload)
            case AmazonPushMessage.DoNotDisturbChange.value:
                await self._handle_dnd_event(payload)
            case AmazonPushMessage.NotificationChange.value:
                await self._handle_notification_change_event()
            case AmazonPushMessage.SmartHome.value:
                await self._handle_smart_home_event(payload)
            case _:
                _LOGGER.debug("Unhandled push event type: %s", event_type)

    async def _handle_smart_home_event(self, payload: dict[str, Any]) -> None:
        # the endpoint ID is under "entity" and "data" holds the changed
        # features, in the same shape as a GraphQL endpoint state
        entity = payload.get("entity")
        endpoint_id = entity.get("id") if isinstance(entity, dict) else None
        endpoint_state = payload.get("data")
        if not isinstance(endpoint_id, str) or not isinstance(endpoint_state, dict):
            _LOGGER.warning(
                "Received malformed smart home event: %s", scrub_fields(payload)
            )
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

            if serial := payload.get("dopplerId", {}).get("deviceSerialNumber"):
                volume = AmazonVolumeState(
                    payload.get("volumeSetting"), payload.get("isMuted")
                )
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

    async def _sync_media_state(self) -> None:
        """Run a full media sync, guarding the initialization flag.

        The flag is set from this sync's own outcome: cleared before the await
        and only set True once the await completes. If the sync raises or is
        cancelled the flag is left False, so the next now-playing push runs a
        full sync before applying its update rather than resolving it against
        possibly stale device serials.

        Deriving the flag from this call's outcome (rather than setting it True
        unconditionally after the await) also covers overlapping syncs: an
        earlier sync that completed with a pre-change snapshot cannot leave the
        flag True on behalf of a later, failed refresh that was meant to pick
        up the newer membership.
        """
        self._media_state_initialized = False
        success = False
        try:
            await self._media_handler.sync_media_state(self._device_handler.devices)
            success = True
        finally:
            self._media_state_initialized = success

    async def _handle_media_sessions_updated_event(self) -> None:
        if not self._device_handler.devices:
            _LOGGER.debug(
                "Skipping media state sync for push event because devices "
                "have not been loaded yet"
            )
            return

        await self._sync_media_state()
        await self._emit_media_state_event()

    async def _handle_now_playing_updated_event(self, payload: dict[str, Any]) -> None:
        if not self._device_handler.devices:
            _LOGGER.debug(
                "Skipping media state update for push event because devices "
                "have not been loaded yet"
            )
            return

        # A full sync must succeed before incremental updates can be trusted:
        # otherwise a stale session cache (e.g. a membership change missed while
        # disconnected, with the reconnect resync having failed) would resolve
        # the update against the wrong device serials.
        if not self._media_state_initialized:
            await self._sync_media_state()

        await self._media_handler.apply_now_playing_update(
            payload, self._device_handler.devices
        )
        await self._emit_media_state_event()

    async def _handle_notification_change_event(self) -> None:
        if not self.on_notification_event.frozen and not self.on_timers_event.frozen:
            _LOGGER.debug("No notification or timer subscribers, skipping fetch")
            return
        self._request_notification_sync()

    def _request_notification_sync(self) -> None:
        """Request a notifications sync on a detached, debounced task.

        The caller never awaits it, so it never blocks. Amazon bursts a push
        per change, so a pending request is cancelled and replaced to collapse
        the burst into one fetch.
        """
        if self._notification_debounce_task:
            self._notification_debounce_task.cancel()

        task = asyncio.create_task(self._debounced_notification_sync())
        self._notification_debounce_task = task
        self._notification_tasks.add(task)
        task.add_done_callback(self._on_notification_task_done)

    def _on_notification_task_done(self, task: asyncio.Task[None]) -> None:
        """Drop the finished task and surface any unexpected failure.

        The sync is detached, so nothing awaits it. Expected failures are
        handled inside it; retrieving the exception logs anything else and
        avoids asyncio's unretrieved-task warning.
        """
        self._notification_tasks.discard(task)
        if task.cancelled():
            return
        if (exc := task.exception()) is not None:
            _LOGGER.error(
                "Notification sync task failed unexpectedly: %s", exc, exc_info=exc
            )

    def _background_waiter_is_live(self) -> bool:
        """Whether a reserved background sync still holds the one-waiter slot.

        A reservation whose owner finished without releasing it -- cancelled
        between reserving and acquiring the lock -- is stranded, not live, so
        the debounce path takes it over rather than dropping work behind it.
        """
        owner = self._notification_background_owner
        return (
            self._notification_background_queued
            and owner is not None
            and not owner.done()
        )

    async def _debounced_notification_sync(self) -> None:
        """Run one notifications sync once the push event burst has settled."""
        try:
            await asyncio.sleep(NOTIFICATION_DEBOUNCE_DELAY)
        except asyncio.CancelledError:
            # Superseded by a newer request
            return
        self._notification_debounce_task = None
        if self._background_waiter_is_live():
            # a background sync is already waiting behind the lock; it will
            # fetch current state for this push too
            return
        self._notification_background_queued = True
        self._notification_background_owner = asyncio.current_task()
        await self._run_notification_sync(owns_reservation=True)

    async def _handle_item_change_event(self, payload: dict[str, Any]) -> None:
        list_id = payload.get("listId")
        item_id = payload.get("listItemId")
        event_name = payload.get("eventName")

        if list_id is None or item_id is None or event_name is None:
            _LOGGER.warning(
                "Received malformed ItemChange payload: %s", scrub_fields(payload)
            )
            return

        _LOGGER.debug("Received ItemChange for %s: %s", list_id, event_name)

        if event_name not in AmazonListEventType:
            _LOGGER.warning("Received unsupported list event type: %s", event_name)
            return

        list_event_type = AmazonListEventType(event_name)

        items = None
        if list_event_type != AmazonListEventType.DELETED:
            list_items = await self.get_todo_list_items(list_id)
            items = list_items[item_id]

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
        if device.device_family == SPEAKER_GROUP_FAMILY:
            raise InvalidInputError(
                "Music playback is not supported for speaker groups"
            )
        if not (await self._media_handler.music_providers).get(provider_id):
            raise InvalidInputError(
                f"{provider_id} is not available as a music provider"
            )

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
        if info_skill not in ALEXA_INFO_SKILLS:
            raise InvalidInputError(f"Unsupported info skill: {info_skill}")
        await self._call_alexa_command_per_cluster_member(device, info_skill, "")

    async def call_routine(
        self,
        routine_name: str,
    ) -> None:
        """Call routine."""
        # Routines are not device specific
        # but a device is needed to call them anyway.
        await self._call_alexa_command_per_cluster_member(
            self._device_handler.devices[self._default_device_serial],
            AmazonSequenceType.Routines,
            routine_name,
        )

    async def set_device_volume(self, device: AmazonDevice, volume: int) -> None:
        """Set device volume."""
        if not (VOLUME_MIN <= volume <= VOLUME_MAX):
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
        for cluster_member in device.device_cluster_members:
            if not (member := self._device_handler.devices.get(cluster_member)):
                _LOGGER.debug(
                    "Skipping cluster member %s: device is not addressable",
                    cluster_member,
                )
                continue
            await self._sequence_handler.send_message(
                member,
                message_type,
                message_body,
                music_provider_id,
            )

    async def update_routines(self) -> None:
        """Update routines."""
        await self._sequence_handler.update_routines()

    async def send_media_command(
        self,
        device: AmazonDevice,
        command: AmazonMediaControls,
        *,
        command_setting: bool | None = None,
    ) -> None:
        """Send media control command."""
        if command == AmazonMediaControls.Stop:
            await self._call_alexa_command_per_cluster_member(
                device, AmazonSequenceType.Stop, ""
            )
            return
        await self._media_handler.send_media_command(device, command, command_setting)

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
        if not device.endpoint_id:
            raise CannotSetFeature(
                f"Device ({device.account_name}) does not have an endpoint ID."
            )

        instance_text = f" instance: {instance}" if instance else ""
        if not (feat := device.features.get(feature_name)) or not (
            feat_instance := feat.get(instance or "")
        ):
            raise CannotSetFeature(
                f"Device ({device.account_name}) does not have"
                f" feature: {feature_name}{instance_text}."
            )

        if operation_name not in feat_instance.supported_operations:
            raise CannotSetFeature(
                f"Operation: {operation_name} not valid for"
                f" device ({device.account_name})"
                f" feature: {feature_name}{instance_text}."
            )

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
        await self._sync_media_state()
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

    async def _emit_timers_event(self, timers: dict[str, list[AmazonTimer]]) -> None:
        """Emit timers event to subscribers."""
        if self.on_timers_event.frozen:
            _LOGGER.debug("Emitting timers event to subscribers")
            await self.on_timers_event.send(timers)

    async def _emit_todo_event(self, list_event: AmazonListEvent) -> None:
        """Emit todo event to subscribers."""
        if self.on_todo_event.frozen:
            _LOGGER.debug("Emitting todo event: %s", list_event)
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

    async def delete_timer(self, timer_id: str) -> None:
        """Delete a timer, removing it from the device and the app.

        Pass the ``id`` of an :class:`AmazonTimer` (from an ``on_timers_event``
        update or :meth:`sync_notifications`). Takes the notification lock, so
        it must not be awaited from a notification or timer subscriber (see
        :meth:`sync_notifications`).
        """
        async with self._notification_lock:
            await self._notification_handler.delete_timer(timer_id)

    async def pause_timer(self, timer_id: str) -> None:
        """Pause a running timer, keeping its remaining time.

        Pass the ``id`` of a running :class:`AmazonTimer`. The paused state is
        delivered on the next ``on_timers_event`` push. Takes the notification
        lock, so it must not be awaited from a subscriber (see
        :meth:`sync_notifications`).
        """
        async with self._notification_lock:
            await self._notification_handler.pause_timer(timer_id)

    async def resume_timer(self, timer_id: str) -> None:
        """Resume a paused timer.

        Pass the ``id`` of a paused :class:`AmazonTimer`. The resumed state is
        delivered on the next ``on_timers_event`` push. Takes the notification
        lock, so it must not be awaited from a subscriber (see
        :meth:`sync_notifications`).
        """
        async with self._notification_lock:
            await self._notification_handler.resume_timer(timer_id)

    async def change_timer(self, timer_id: str, delta: timedelta) -> None:
        """Lengthen (or, with a negative delta, shorten) a timer.

        Pass the ``id`` of a running or paused :class:`AmazonTimer`. The new
        duration is delivered on the next ``on_timers_event`` push. A
        subtraction is floored at the one-second minimum. Takes the notification
        lock, so it must not be awaited from a subscriber (see
        :meth:`sync_notifications`).
        """
        async with self._notification_lock:
            await self._notification_handler.change_timer(timer_id, delta)

    async def sync_notifications(self) -> None:
        """Sync notification state (alarms, reminders and timers) now.

        Called at startup to prime state, on a device-list refresh, and after
        an HTTP2 reconnect. Awaiting it fetches once and delivers both events
        before returning; a subscriber may call it safely (see
        _run_notification_sync).
        """
        await self._run_notification_sync()

    async def _run_notification_sync(self, *, owns_reservation: bool = False) -> None:
        """Fetch the notifications endpoint once and emit both events.

        Alarms, reminders and timers share one endpoint, so one fetch feeds
        both events. The lock serializes independent callers, so each fetches
        and emits in turn and an older snapshot cannot land after a newer one.

        A subscriber calling back in while its events are emitted -- directly
        or from a task it spawns -- is a no-op: the sync in progress already
        delivers current state, and skipping the lock avoids a deadlock. (A
        task a subscriber spawns inherits that marker for its whole life, so it
        must not use sync_notifications to drive its own later refreshes. This
        also covers the get_devices_data retry path: a resync requested from
        such a task skips the fetch here and relies on a poll from an unmarked
        context to recover.)

        A failed fetch, or an emit that raises, leaves the resync flag set for
        the next poll to retry.

        owns_reservation is set only by the debounced push path, which reserves
        the one background-waiter slot: that caller frees it on acquiring the
        lock (or here, if it returns re-entrant without fetching), so a push can
        queue one more and the slot is never stranded. Independent callers must
        not touch the reservation, or they would release another's slot.
        """
        if _notification_emitting.get() is self:
            _LOGGER.debug(
                "Skipping notification sync: re-entered during event delivery"
            )
            # a reserved caller re-entered without fetching (e.g. its task
            # inherited the marker): free its slot so it is not stranded
            if owns_reservation:
                self._notification_background_queued = False
            return

        async with self._notification_lock:
            if owns_reservation:
                # the reserved background sync has started fetching: free its
                # slot so a push arriving during this fetch can queue one more
                self._notification_background_queued = False
            # set before the fetch, so any fetch error leaves the resync
            # pending for the next poll
            self._notification_resync_required = True
            try:
                (
                    notifications,
                    timers,
                ) = await self._notification_handler.get_notifications()
            except CannotRetrieveData:
                _LOGGER.warning(
                    "Failed to obtain notification data. "
                    "Timers and alarms have not been updated"
                )
                return

            # fetch ok: clear before emitting, so a subscriber polling
            # get_devices_data mid-delivery does not see one pending and loop
            self._notification_resync_required = False
            token = _notification_emitting.set(self)
            try:
                # deliver both feeds independently, so a notification subscriber
                # that raises cannot starve timer subscribers, and the reverse
                results = await asyncio.gather(
                    self._emit_notification_event(notifications),
                    self._emit_timers_event(timers),
                    return_exceptions=True,
                )
            except asyncio.CancelledError:
                # the whole delivery was cancelled, possibly after one feed
                # applied its snapshot and the other did not: re-arm so a later
                # poll repairs the split (harmless if this is teardown)
                self._notification_resync_required = True
                raise
            finally:
                _notification_emitting.reset(token)
            # BaseException, so a feed cancelled from within (not an outer
            # cancel, which raises out of the gather above) also counts as
            # incomplete rather than silently returning normal completion
            if errors := [r for r in results if isinstance(r, BaseException)]:
                # a raising or cancelled subscriber leaves delivery incomplete:
                # retry on the next poll, and surface the first failure
                self._notification_resync_required = True
                raise errors[0]

    async def sync_dnd_state(self) -> None:
        """Sync Do Not Disturb state for all devices."""
        async with self._dnd_lock:
            await self._dnd_handler.sync_do_not_disturb_status()
            self._dnd_initialized = True

        await self._emit_dnd_state_event()

    async def _handle_dnd_event(self, payload: dict[str, Any]) -> None:
        serial = payload.get("dopplerId", {}).get("deviceSerialNumber")
        enabled = payload.get("enabled")
        if not isinstance(enabled, bool):
            _LOGGER.warning(
                "Received DND event with no 'enabled' field: %s", scrub_fields(payload)
            )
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
