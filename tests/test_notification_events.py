# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the notification change push-event handling in AmazonEchoApi."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from aioamazondevices.api import AmazonEchoApi, _notification_emitting
from aioamazondevices.const.schedules import NOTIFICATION_TIMER
from aioamazondevices.exceptions import CannotConnect, CannotRetrieveData
from aioamazondevices.implementation.http2 import _process_rendering_update
from aioamazondevices.structures import AmazonPushMessage, AmazonSchedule, AmazonTimer

SERIAL = "SERIAL"
OTHER_SERIAL = "OTHER_SERIAL"

TIMER = AmazonSchedule(
    type=NOTIFICATION_TIMER,
    status="ON",
    label="pasta",
    next_occurrence=datetime(2026, 1, 1, tzinfo=UTC),
)

TIMER_ITEM = AmazonTimer(
    id="timer-id",
    status="ON",
    label="pasta",
    original_duration=3600,
    created_at=datetime(2026, 1, 1, tzinfo=UTC),
    finishes_at=datetime(2026, 1, 1, 1, tzinfo=UTC),
    remaining_duration=None,
)

NotificationMap = dict[str, dict[str, AmazonSchedule]]
TimersMap = dict[str, list[AmazonTimer]]


def _payload(serial: str | None) -> dict[str, object]:
    """Build a NotificationChange push payload."""
    if serial is None:
        return {}
    return {"dopplerId": {"deviceSerialNumber": serial}}


@pytest.fixture
def fast_debounce(monkeypatch: pytest.MonkeyPatch) -> None:
    """Shrink the debounce window so tests do not wait on real time."""
    monkeypatch.setattr("aioamazondevices.api.NOTIFICATION_DEBOUNCE_DELAY", 0.01)


@pytest.fixture
def received() -> list[NotificationMap]:
    """Collect every notification map emitted to subscribers."""
    return []


@pytest.fixture
def notified_api(api: AmazonEchoApi, received: list[NotificationMap]) -> AmazonEchoApi:
    """Build an API with a notification subscriber attached."""

    async def on_notification(data: NotificationMap) -> None:
        received.append(data)

    api.on_notification_event.append(on_notification)
    api.on_notification_event.freeze()
    return api


def _mock_fetch(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    notifications: NotificationMap | None,
    timers: TimersMap | None = None,
) -> AsyncMock:
    """Replace the combined notifications fetch (one request feeds both events).

    Pass ``notifications=None`` to model a failed fetch: the handler raises
    CannotRetrieveData, which the caller catches to skip the update.
    """
    if notifications is None:
        fetch = AsyncMock(side_effect=CannotRetrieveData("boom"))
    else:
        fetch = AsyncMock(return_value=(notifications, timers or {}))
    monkeypatch.setattr(api._notification_handler, "get_notifications", fetch)
    return fetch


async def _settle(api: AmazonEchoApi) -> None:
    """Wait for any pending debounced sync to finish."""
    if task := api._notification_debounce_task:
        await asyncio.gather(task, return_exceptions=True)
    # The task clears itself before fetching, so give the fetch a chance to land.
    await asyncio.sleep(0.05)


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_burst_collapses_into_single_fetch(
    notified_api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A burst of push events hits the notifications endpoint only once."""
    fetch = _mock_fetch(
        notified_api, monkeypatch, {SERIAL: {NOTIFICATION_TIMER: TIMER}}
    )

    for _ in range(3):
        await notified_api._handle_notification_change_event()
        # Let the debounce start sleeping, so the next event cancels it mid-wait.
        await asyncio.sleep(0)

    fetch.assert_not_awaited()
    await _settle(notified_api)

    fetch.assert_awaited_once()
    assert len(received) == 1


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_push_event_dispatches_through_handler(
    notified_api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A NotificationChange push event emits the full fetched snapshot."""
    notifications = {
        SERIAL: {NOTIFICATION_TIMER: TIMER},
        OTHER_SERIAL: {NOTIFICATION_TIMER: TIMER},
    }
    _mock_fetch(notified_api, monkeypatch, notifications)

    await notified_api._http2_push_event_handler(
        AmazonPushMessage.NotificationChange.value, _payload(SERIAL)
    )
    await _settle(notified_api)

    # The endpoint returns every device, not just the one that sent the event.
    assert received == [notifications]


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_cancelled_notification_emits_empty_map(
    notified_api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When nothing is scheduled any more, subscribers get an empty map."""
    _mock_fetch(notified_api, monkeypatch, {})

    await notified_api._handle_notification_change_event()
    await _settle(notified_api)

    assert received == [{}]


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_event_without_subscribers_is_skipped(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No subscribers means no fetch and no scheduled sync."""
    fetch = _mock_fetch(api, monkeypatch, {})

    await api._handle_notification_change_event()
    await _settle(api)

    fetch.assert_not_awaited()
    assert api._notification_debounce_task is None


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_failed_fetch_emits_nothing(
    notified_api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed fetch is not passed on to subscribers."""
    _mock_fetch(notified_api, monkeypatch, None)

    await notified_api._handle_notification_change_event()
    await _settle(notified_api)

    assert received == []


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_unexpected_sync_error_is_logged_not_swallowed(
    notified_api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unexpected error in the detached sync task is logged, not swallowed.

    The sync runs detached, so an error that is not an expected failed fetch
    would otherwise vanish into the task. The done callback surfaces it, and the
    lock is released so later syncs are not blocked.
    """
    monkeypatch.setattr(
        notified_api._notification_handler,
        "get_notifications",
        AsyncMock(side_effect=RuntimeError("boom")),
    )

    await notified_api._handle_notification_change_event()
    await _settle(notified_api)

    assert "Notification sync task failed unexpectedly" in caplog.text
    assert not notified_api._notification_lock.locked()


@pytest.mark.anyio
async def test_stop_http2_processing_cancels_pending_sync(
    notified_api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Shutting down drops a debounce still waiting to fire."""
    fetch = _mock_fetch(notified_api, monkeypatch, {})

    await notified_api._handle_notification_change_event()
    pending = notified_api._notification_debounce_task
    assert pending is not None

    await notified_api.stop_http2_processing()
    await asyncio.gather(pending, return_exceptions=True)

    fetch.assert_not_awaited()
    assert notified_api._notification_debounce_task is None


@pytest.mark.anyio
async def test_sync_notifications_primes_initial_state(
    notified_api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public sync emits the current state without a push event."""
    _mock_fetch(notified_api, monkeypatch, {SERIAL: {NOTIFICATION_TIMER: TIMER}})

    await notified_api.sync_notifications()

    assert received == [{SERIAL: {NOTIFICATION_TIMER: TIMER}}]
    assert notified_api._notification_debounce_task is None


@pytest.mark.anyio
async def test_sync_notifications_without_subscribers(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A sync with no subscribers fetches but has nobody to emit to."""
    fetch = _mock_fetch(api, monkeypatch, {SERIAL: {NOTIFICATION_TIMER: TIMER}})

    await api.sync_notifications()

    fetch.assert_awaited_once()


@pytest.mark.anyio
async def test_sync_notifications_survives_failed_fetch(
    notified_api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failed initial sync emits nothing, raises nothing and is retried."""
    _mock_fetch(notified_api, monkeypatch, None)

    await notified_api.sync_notifications()

    assert received == []
    assert notified_api._notification_resync_required
    assert "Failed to obtain notification data" in caplog.text

    _mock_fetch(notified_api, monkeypatch, {})

    await notified_api.sync_notifications()

    assert received == [{}]
    assert not notified_api._notification_resync_required


@pytest.mark.anyio
async def test_sync_notifications_connection_error_is_retried(
    notified_api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A connection error raised by the fetch still marks the sync for retry."""
    monkeypatch.setattr(
        notified_api._notification_handler,
        "get_notifications",
        AsyncMock(side_effect=CannotConnect("Connection error during GET")),
    )

    with pytest.raises(CannotConnect):
        await notified_api.sync_notifications()

    assert received == []
    assert notified_api._notification_resync_required


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("failing_event", "surviving_event"),
    [
        pytest.param(
            "on_notification_event", "on_timers_event", id="notification-fails"
        ),
        pytest.param("on_timers_event", "on_notification_event", id="timers-fails"),
    ],
)
async def test_sync_notifications_isolates_a_raising_subscriber(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    failing_event: str,
    surviving_event: str,
) -> None:
    """One feed's raising subscriber still lets the other feed deliver.

    The two events are independent, so a buggy subscriber on one does not
    starve the other. The exception still surfaces to the caller, and delivery
    is incomplete, so the resync flag stays set for the next poll to recover.
    """

    async def boom(_: object) -> None:
        raise RuntimeError("subscriber boom")

    survivor = AsyncMock()
    failing = getattr(api, failing_event)
    failing.append(boom)
    failing.freeze()
    surviving = getattr(api, surviving_event)
    surviving.append(survivor)
    surviving.freeze()
    _mock_fetch(
        api,
        monkeypatch,
        notifications={SERIAL: {NOTIFICATION_TIMER: TIMER}},
        timers={SERIAL: [TIMER_ITEM]},
    )

    with pytest.raises(RuntimeError, match="subscriber boom"):
        await api.sync_notifications()

    survivor.assert_awaited_once()
    assert api._notification_resync_required


@pytest.mark.anyio
async def test_sync_notifications_treats_cancelled_feed_as_incomplete(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A feed cancelled from within one delivery is incomplete, not complete.

    gather returns the child CancelledError as a result; it is a BaseException,
    not an Exception, so delivery must still count as incomplete -- resync left
    pending and the cancellation surfaced -- rather than returning normally.
    """

    async def cancel(_: object) -> None:
        raise asyncio.CancelledError

    survivor = AsyncMock()
    api.on_notification_event.append(cancel)
    api.on_notification_event.freeze()
    api.on_timers_event.append(survivor)
    api.on_timers_event.freeze()
    _mock_fetch(
        api,
        monkeypatch,
        notifications={SERIAL: {NOTIFICATION_TIMER: TIMER}},
        timers={SERIAL: [TIMER_ITEM]},
    )

    with pytest.raises(asyncio.CancelledError):
        await api.sync_notifications()

    survivor.assert_awaited_once()
    assert api._notification_resync_required


@pytest.mark.anyio
async def test_sync_notifications_cancelled_mid_delivery_rearms_resync(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancelling the whole sync during delivery re-arms the resync flag.

    One feed may already have applied its snapshot while the other is still in
    delivery, so a later poll must repair the split: the flag stays set even
    though whole-task cancellation still propagates.
    """
    reached = asyncio.Event()
    gate = asyncio.Event()

    async def block(_: object) -> None:
        reached.set()
        await gate.wait()

    api.on_notification_event.append(block)
    api.on_notification_event.freeze()
    _mock_fetch(
        api,
        monkeypatch,
        notifications={SERIAL: {NOTIFICATION_TIMER: TIMER}},
        timers={SERIAL: [TIMER_ITEM]},
    )

    task = asyncio.create_task(api.sync_notifications())
    await reached.wait()
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    assert api._notification_resync_required


@pytest.mark.anyio
async def test_sync_notifications_reentrant_subscriber_is_safe(
    api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Awaiting sync_notifications() from a subscriber is safe, not a deadlock.

    A re-entrant call made while the sync emits returns at once (it skips the
    lock the sync holds), so a subscriber neither overlaps, deadlocks nor drives
    a rerun loop: the fetch runs exactly once and the subscriber fires once.
    wait_for turns a regression (a deadlock) into a failure, not a hang.
    """

    async def on_notification(data: NotificationMap) -> None:
        received.append(data)
        await api.sync_notifications()

    api.on_notification_event.append(on_notification)
    api.on_notification_event.freeze()
    fetch = _mock_fetch(
        api, monkeypatch, notifications={SERIAL: {NOTIFICATION_TIMER: TIMER}}
    )

    await asyncio.wait_for(api.sync_notifications(), timeout=1)

    fetch.assert_awaited_once()
    assert received == [{SERIAL: {NOTIFICATION_TIMER: TIMER}}]
    assert not api._notification_lock.locked()


@pytest.mark.anyio
async def test_sync_notifications_child_task_reentry_is_safe(
    api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A subscriber spawning a task that re-syncs does not drive a fetch loop.

    The spawned task inherits the emitting context, so it is a no-op like a
    direct re-entry: the fetch runs once and the subscriber fires once, rather
    than each pass re-emitting and spawning another. wait_for turns a
    regression (a runaway loop) into a failure, not a hang.
    """

    async def on_notification(data: NotificationMap) -> None:
        received.append(data)
        await asyncio.create_task(api.sync_notifications())

    api.on_notification_event.append(on_notification)
    api.on_notification_event.freeze()
    fetch = _mock_fetch(
        api, monkeypatch, notifications={SERIAL: {NOTIFICATION_TIMER: TIMER}}
    )

    await asyncio.wait_for(api.sync_notifications(), timeout=1)

    fetch.assert_awaited_once()
    assert received == [{SERIAL: {NOTIFICATION_TIMER: TIMER}}]
    assert not api._notification_lock.locked()


@pytest.mark.anyio
async def test_resync_flag_is_clear_while_subscribers_run(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The resync flag is clear during delivery, so a polling subscriber cannot loop.

    A subscriber that calls get_devices_data() mid-emit would otherwise see the
    resync pending and request sync after sync without end.
    """
    seen: list[bool] = []

    async def on_notification(_: NotificationMap) -> None:
        seen.append(api._notification_resync_required)

    api.on_notification_event.append(on_notification)
    api.on_notification_event.freeze()
    _mock_fetch(api, monkeypatch, {})

    await api.sync_notifications()

    assert seen == [False]
    assert not api._notification_resync_required


@pytest.mark.anyio
async def test_notifications_are_not_filtered(
    notified_api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Notifications are emitted as fetched, even for unknown devices."""
    notifications = {"PLAIN": {NOTIFICATION_TIMER: TIMER}}
    _mock_fetch(notified_api, monkeypatch, notifications)

    await notified_api.sync_notifications()

    assert received == [notifications]


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_stop_http2_processing_waits_for_running_sync(
    notified_api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Shutting down does not return while a fetch is still in flight."""
    fetch_started = asyncio.Event()
    fetch_finished = False

    async def slow_fetch() -> tuple[NotificationMap, TimersMap]:
        nonlocal fetch_finished
        fetch_started.set()
        try:
            await asyncio.sleep(10)
        finally:
            fetch_finished = True
        return {}, {}

    monkeypatch.setattr(
        notified_api._notification_handler,
        "get_notifications",
        slow_fetch,
    )

    await notified_api._handle_notification_change_event()
    await fetch_started.wait()
    assert notified_api._notification_tasks

    await notified_api.stop_http2_processing()

    assert fetch_finished
    assert not notified_api._notification_tasks


def _gated_fetch(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> list[asyncio.Event]:
    """Block each fetch until its gate, in call order, is set."""
    gates: list[asyncio.Event] = []

    async def fetch() -> tuple[NotificationMap, TimersMap]:
        gate = asyncio.Event()
        gates.append(gate)
        await gate.wait()
        return {}, {}

    monkeypatch.setattr(api._notification_handler, "get_notifications", fetch)
    return gates


async def _push_past_debounce(api: AmazonEchoApi) -> None:
    """Send a push event and wait until its debounce window has passed."""
    await api._handle_notification_change_event()
    await asyncio.sleep(0.05)


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_pushes_during_slow_fetch_queue_one_follow_up(
    notified_api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pushes during a slow fetch queue at most one follow-up sync.

    The first push fetches; a push arriving during that fetch queues one more
    to capture its change; further pushes collapse into the one already
    waiting, so queued syncs cannot pile up behind the lock.
    """
    gates = _gated_fetch(notified_api, monkeypatch)

    for _ in range(3):
        await _push_past_debounce(notified_api)

    # only the first fetch has started; one follow-up waits on the lock and the
    # third push collapsed into it
    assert [gate.is_set() for gate in gates] == [False]

    gates[0].set()
    await asyncio.sleep(0.01)
    # the queued follow-up starts only once the first releases the lock
    assert [gate.is_set() for gate in gates] == [True, False]

    # a push arriving while the follow-up is fetching queues one more, as the
    # follow-up freed the slot when it started
    await _push_past_debounce(notified_api)

    gates[1].set()
    await asyncio.sleep(0.01)
    # the follow-up released the lock and the fetch queued during it has started
    assert [gate.is_set() for gate in gates] == [True, True, False]

    gates[2].set()
    await asyncio.gather(*notified_api._notification_tasks)

    # three fetches: the initial one, the queued follow-up, and the push that
    # arrived while the follow-up was fetching
    assert [gate.is_set() for gate in gates] == [True, True, True]
    assert received == [{}, {}, {}]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("owns_reservation", "expected_queued"),
    [
        pytest.param(False, True, id="independent-keeps-reservation"),
        pytest.param(True, False, id="owner-clears-reservation"),
    ],
)
async def test_sync_clears_background_reservation_only_for_owner(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    owns_reservation: bool,
    expected_queued: bool,
) -> None:
    """Only the background owner frees its one-waiter reservation.

    An independent sync_notifications() caller can acquire the lock ahead of a
    reserved background waiter; clearing the slot there would let another push
    queue a second background sync, so an independent run must leave it alone.
    The owner must free its slot before fetching, so a push arriving during the
    fetch can queue one more; clearing it only after the fetch would drop it.
    """
    api._notification_background_queued = True
    queued_at_fetch: list[bool] = []

    async def get_notifications() -> tuple[NotificationMap, TimersMap]:
        queued_at_fetch.append(api._notification_background_queued)
        return {}, {}

    monkeypatch.setattr(
        api._notification_handler, "get_notifications", get_notifications
    )

    await api._run_notification_sync(owns_reservation=owns_reservation)

    # checked at fetch time, not just after returning: the owner must have freed
    # the slot before fetching, while an independent run leaves it set
    assert queued_at_fetch == [expected_queued]
    assert api._notification_background_queued is expected_queued


@pytest.mark.anyio
async def test_reserved_reentrant_sync_frees_its_slot(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reserved background run that re-enters without fetching frees its slot.

    If its task inherited the emit marker it returns before the lock; it must
    still release the one-waiter reservation, or background syncs stall forever.
    """
    fetch = AsyncMock()
    monkeypatch.setattr(api._notification_handler, "get_notifications", fetch)
    api._notification_background_queued = True

    token = _notification_emitting.set(api)
    try:
        await api._run_notification_sync(owns_reservation=True)
    finally:
        _notification_emitting.reset(token)

    assert api._notification_background_queued is False
    fetch.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_debounced_sync_takes_over_a_stranded_reservation(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A debounced sync takes over a reservation whose owner is gone.

    An owner cancelled between reserving and releasing leaves the flag set; the
    gate trusts the owner's liveness, not the flag alone, so the next push
    fetches instead of being dropped behind a dead waiter.
    """

    async def done_owner() -> None:
        return

    owner = asyncio.create_task(done_owner())
    await owner
    api._notification_background_queued = True
    api._notification_background_owner = owner
    fetch = AsyncMock(return_value=({}, {}))
    monkeypatch.setattr(api._notification_handler, "get_notifications", fetch)

    await api._debounced_notification_sync()

    fetch.assert_awaited_once()


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_stop_http2_processing_cancels_queued_sync(
    notified_api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A queued sync cancelled while waiting does not block later ones."""
    gates = _gated_fetch(notified_api, monkeypatch)

    await _push_past_debounce(notified_api)
    await _push_past_debounce(notified_api)

    await notified_api.stop_http2_processing()

    assert [gate.is_set() for gate in gates] == [False]
    assert not notified_api._notification_lock.locked()


@pytest.mark.anyio
async def test_overlapping_syncs_emit_in_fetch_order(
    api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Overlapping independent syncs run serially and emit in fetch order.

    The second caller serializes on the lock behind the first, so its fetch
    follows the first and its delivery cannot begin until the first's delivery
    completes -- an older snapshot cannot land after a newer one.
    """
    older: NotificationMap = {}
    newer: NotificationMap = {SERIAL: {NOTIFICATION_TIMER: TIMER}}
    reached_delivery = asyncio.Event()
    release_delivery = asyncio.Event()

    async def on_notification(data: NotificationMap) -> None:
        # pause inside delivery: if the lock were released before delivering,
        # the second sync could fetch and emit the newer snapshot meanwhile
        received.append(data)
        reached_delivery.set()
        await release_delivery.wait()

    api.on_notification_event.append(on_notification)
    api.on_notification_event.freeze()

    fetch = AsyncMock(side_effect=[(older, {}), (newer, {})])
    monkeypatch.setattr(api._notification_handler, "get_notifications", fetch)

    first = asyncio.create_task(api.sync_notifications())
    second = asyncio.create_task(api.sync_notifications())
    await reached_delivery.wait()
    # let the second sync run; it must stay blocked on the lock
    await asyncio.sleep(0.01)
    # only the older snapshot has been delivered; the newer cannot land while
    # the first sync is still delivering
    assert received == [older]

    release_delivery.set()
    await asyncio.gather(first, second)

    assert received == [older, newer]


@pytest.mark.anyio
async def test_independent_sync_waits_for_its_own_delivery(
    notified_api: AmazonEchoApi,
    received: list[NotificationMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An independent caller overlapping an in-flight sync awaits its own fetch.

    It cannot return on the running sync's delivery: it serializes on the lock,
    fetches current state and awaits its own emit before completing, so a
    refresh requested after a change is not dropped.
    """
    older: NotificationMap = {}
    newer: NotificationMap = {SERIAL: {NOTIFICATION_TIMER: TIMER}}
    first_gate = asyncio.Event()
    second_gate = asyncio.Event()
    # each fetch, in call order, returns its snapshot only once its gate is set
    pending = iter([(first_gate, older), (second_gate, newer)])

    async def get_notifications() -> tuple[NotificationMap, TimersMap]:
        gate, snapshot = next(pending)
        await gate.wait()
        return snapshot, {}

    monkeypatch.setattr(
        notified_api._notification_handler, "get_notifications", get_notifications
    )

    first = asyncio.create_task(notified_api.sync_notifications())
    second = asyncio.create_task(notified_api.sync_notifications())
    # let the first acquire the lock and pause in its fetch; the second blocks
    # on the lock behind it
    await asyncio.sleep(0.01)
    assert not first.done()
    assert not second.done()

    first_gate.set()
    await first
    # the first has delivered its snapshot and released the lock; the second is
    # now paused in its own fetch rather than returning on the first's delivery
    assert received == [older]
    assert not second.done()

    second_gate.set()
    await second

    # the second returned only after fetching fresh state and emitting it
    assert received == [older, newer]


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_stop_http2_processing_ignores_pushes_during_shutdown(
    notified_api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A push arriving mid-shutdown cannot leave a sync running afterwards."""
    fetch_started = asyncio.Event()

    async def slow_fetch() -> tuple[NotificationMap, TimersMap]:
        fetch_started.set()
        try:
            await asyncio.sleep(10)
        finally:
            # slow cleanup, leaving a window for more pushes to arrive
            await asyncio.sleep(0.05)
        return {}, {}

    monkeypatch.setattr(
        notified_api._notification_handler,
        "get_notifications",
        slow_fetch,
    )

    class FakeHttp2Client:
        """Stands in for the push producer."""

        stopped = False

        async def stop_processing(self) -> None:
            self.stopped = True

    client = FakeHttp2Client()
    monkeypatch.setattr(notified_api, "_http2_client", client)

    async def producer() -> None:
        while not client.stopped:
            await notified_api._handle_notification_change_event()
            await asyncio.sleep(0.001)

    await notified_api._handle_notification_change_event()
    await fetch_started.wait()
    producer_task = asyncio.create_task(producer())

    await notified_api.stop_http2_processing()
    await producer_task

    assert not notified_api._notification_tasks


@pytest.mark.parametrize(
    ("notification_id", "version", "event_type"),
    [
        pytest.param("timer-id", 2, "UPDATE", id="timer-create-first-write"),
        pytest.param("timer-id", 3, "UPDATE", id="timer-create-second-write"),
        pytest.param("reminder-id_REMINDER", 2, "UPDATE", id="reminder-create"),
        pytest.param("reminder-id", 2, "DELETE", id="reminder-delete"),
        pytest.param("alarm-id", 4, "UPDATE", id="alarm-update"),
        pytest.param("alarm-id", 4, "DELETE", id="alarm-delete"),
    ],
)
def test_notification_change_is_never_dropped(
    notification_id: str, version: int, event_type: str
) -> None:
    """Every NotificationChange is a real change, whatever its version."""
    payload = {
        "dopplerId": {"deviceSerialNumber": SERIAL, "deviceType": "TYPE"},
        "notificationId": notification_id,
        "notificationVersion": version,
        "eventType": event_type,
    }
    rendering_update = {
        "route": "EventBus:tcomm::message",
        "resourceId": AmazonPushMessage.NotificationChange.value,
        "resourceMetadata": {
            "command": AmazonPushMessage.NotificationChange.value,
            "payload": payload,
        },
    }

    assert _process_rendering_update(rendering_update) == (
        AmazonPushMessage.NotificationChange.value,
        payload,
    )


@pytest.fixture
def timers_received() -> list[TimersMap]:
    """Collect every timers map emitted to subscribers."""
    return []


@pytest.fixture
def timers_api(api: AmazonEchoApi, timers_received: list[TimersMap]) -> AmazonEchoApi:
    """Build an API with a timers subscriber attached (no notification one)."""

    async def on_timers(data: TimersMap) -> None:
        timers_received.append(data)

    api.on_timers_event.append(on_timers)
    api.on_timers_event.freeze()
    return api


@pytest.mark.anyio
async def test_sync_notifications_emits_timers_for_timer_subscriber(
    timers_api: AmazonEchoApi,
    timers_received: list[TimersMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The single sync also feeds the timer event, as both share one fetch."""
    _mock_fetch(
        timers_api, monkeypatch, notifications={}, timers={SERIAL: [TIMER_ITEM]}
    )

    await timers_api.sync_notifications()

    assert timers_received == [{SERIAL: [TIMER_ITEM]}]


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_push_event_refreshes_timers_for_timer_subscriber(
    timers_api: AmazonEchoApi,
    timers_received: list[TimersMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A push refreshes timers even with no notification subscriber."""
    fetch = _mock_fetch(
        timers_api, monkeypatch, notifications={}, timers={SERIAL: [TIMER_ITEM]}
    )

    await timers_api._handle_notification_change_event()
    await _settle(timers_api)

    fetch.assert_awaited_once()
    assert timers_received == [{SERIAL: [TIMER_ITEM]}]


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_push_event_refreshes_both_with_single_fetch(
    notified_api: AmazonEchoApi,
    received: list[NotificationMap],
    timers_received: list[TimersMap],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One push fetch feeds both the notification and the timer event."""

    async def on_timers(data: TimersMap) -> None:
        timers_received.append(data)

    notified_api.on_timers_event.append(on_timers)
    notified_api.on_timers_event.freeze()

    fetch = _mock_fetch(
        notified_api,
        monkeypatch,
        notifications={SERIAL: {NOTIFICATION_TIMER: TIMER}},
        timers={SERIAL: [TIMER_ITEM]},
    )

    await notified_api._handle_notification_change_event()
    await _settle(notified_api)

    fetch.assert_awaited_once()
    assert received == [{SERIAL: {NOTIFICATION_TIMER: TIMER}}]
    assert timers_received == [{SERIAL: [TIMER_ITEM]}]


@pytest.mark.anyio
@pytest.mark.usefixtures("fast_debounce")
async def test_push_event_without_any_subscriber_is_skipped(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With neither notification nor timer subscribers, nothing is fetched."""
    fetch = _mock_fetch(api, monkeypatch, {})

    await api._handle_notification_change_event()
    await _settle(api)

    fetch.assert_not_awaited()
    assert api._notification_debounce_task is None
