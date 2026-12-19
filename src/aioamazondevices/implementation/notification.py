# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Notification module for Amazon devices."""

from datetime import UTC, datetime, timedelta
from http import HTTPMethod
from typing import Any

from dateutil.parser import parse
from dateutil.rrule import rrulestr
from yarl import URL

from aioamazondevices.const.devices import DEVICE_TYPES_TO_IGNORE
from aioamazondevices.const.http import REQUEST_AGENT, URI_NOTIFICATIONS
from aioamazondevices.const.schedules import (
    COUNTRY_GROUPS,
    NOTIFICATION_ALARM,
    NOTIFICATION_MUSIC_ALARM,
    NOTIFICATION_REMINDER,
    NOTIFICATION_TIMER,
    NOTIFICATIONS_SUPPORTED,
    RECURRING_PATTERNS,
    TIMER_STATUS_RUNNING,
    TIMER_STATUSES_ACTIVE,
    WEEKEND_EXCEPTIONS,
)
from aioamazondevices.exceptions import CannotRetrieveData, InvalidInputError
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.structures import AmazonSchedule, AmazonTimer
from aioamazondevices.utils import _LOGGER

# Amazon rejects a timer whose resulting trigger time is not in the future
# ("Cannot set a notification in the past"), so a change can't take the
# remaining time to zero or below; floor it at one second.
MIN_TIMER_REMAINING_MS = 1000


class AmazonNotificationHandler:
    """Class to handle Alexa notifications."""

    def __init__(
        self,
        http_wrapper: AmazonHttpWrapper,
        session_state_data: AmazonSessionStateData,
    ) -> None:
        """Initialize AmazonNotificationHandler class."""
        self._session_state_data = session_state_data
        self._http_wrapper = http_wrapper
        # the last raw list fetched, kept so the timer mutators can address a
        # notification by id without an extra round trip: every push-driven sync
        # refreshes it through this same method
        self._raw_notifications: list[dict[str, Any]] = []

    async def _fetch_notifications(self) -> list[dict[str, Any]] | None:
        """Fetch the raw notifications list from the endpoint, caching it."""
        try:
            _, raw_resp = await self._http_wrapper.session_request(
                HTTPMethod.GET,
                url=URL.joinpath(
                    self._session_state_data.alexa_website_url, URI_NOTIFICATIONS
                ),
                extended_headers={"User-Agent": REQUEST_AGENT["Browser"]},
            )
        except CannotRetrieveData:
            _LOGGER.warning(
                "Failed to obtain notification data.  Timers and alarms have not been updated"  # noqa: E501
            )
            return None

        notifications = await self._http_wrapper.response_to_json(
            raw_resp, "notifications"
        )
        schedules: list[dict[str, Any]] = notifications["notifications"]
        self._raw_notifications = schedules
        return schedules

    async def get_notifications(
        self,
    ) -> (
        tuple[dict[str, dict[str, AmazonSchedule]], dict[str, list[AmazonTimer]]] | None
    ):
        """Get notification state from a single endpoint fetch.

        Timers are a kind of notification, so both are parsed from the same
        response and one request feeds both the notification and the timer
        state. The first map keeps the next active alarm, reminder or timer of
        each type per device; the second lists every running and paused timer
        per device, so consumers can show the full timer list.
        """
        schedules = await self._fetch_notifications()
        if schedules is None:
            return None
        return self._parse_notifications(schedules), self._parse_timers(schedules)

    def _parse_notifications(
        self, schedules: list[dict[str, Any]]
    ) -> dict[str, dict[str, AmazonSchedule]]:
        """Keep the next active notification of each type, per device."""
        final_notifications: dict[str, dict[str, AmazonSchedule]] = {}

        for schedule in schedules:
            schedule_type: str = schedule["type"]
            schedule_device_type = schedule["deviceType"]
            schedule_device_serial = schedule["deviceSerialNumber"]

            if schedule_device_type in DEVICE_TYPES_TO_IGNORE:
                continue

            if schedule_type not in NOTIFICATIONS_SUPPORTED:
                _LOGGER.debug(
                    "Unsupported schedule type %s for device %s",
                    schedule_type,
                    schedule_device_serial,
                )
                continue

            if schedule_type == NOTIFICATION_MUSIC_ALARM:
                # Structure is the same as standard Alarm
                schedule_type = NOTIFICATION_ALARM
                schedule["type"] = NOTIFICATION_ALARM
            label_desc = schedule_type.lower() + "Label"
            if (schedule_status := schedule["status"]) == "ON" and (
                next_occurrence := self._parse_next_occurrence(schedule)
            ):
                schedule_notification_list = final_notifications.get(
                    schedule_device_serial, {}
                )
                schedule_notification_by_type = schedule_notification_list.get(
                    schedule_type
                )
                # Replace if no existing notification
                # or if existing.next_occurrence is None
                # or if new next_occurrence is earlier
                if (
                    not schedule_notification_by_type
                    or schedule_notification_by_type.next_occurrence is None
                    or next_occurrence < schedule_notification_by_type.next_occurrence
                ):
                    final_notifications.update(
                        {
                            schedule_device_serial: {
                                **schedule_notification_list
                                | {
                                    schedule_type: AmazonSchedule(
                                        type=schedule_type,
                                        status=schedule_status,
                                        label=schedule[label_desc],
                                        next_occurrence=next_occurrence,
                                    ),
                                }
                            }
                        }
                    )

        return final_notifications

    def _parse_timers(
        self, schedules: list[dict[str, Any]]
    ) -> dict[str, list[AmazonTimer]]:
        """Return every running and paused timer, keyed by device serial."""
        timers: dict[str, list[AmazonTimer]] = {}
        for schedule in schedules:
            if schedule["type"] != NOTIFICATION_TIMER:
                continue
            if schedule["deviceType"] in DEVICE_TYPES_TO_IGNORE:
                continue
            if (status := schedule["status"]) not in TIMER_STATUSES_ACTIVE:
                continue

            finishes_at: datetime | None = None
            remaining_duration: int | None = None
            if status == TIMER_STATUS_RUNNING:
                # astimezone() per timestamp, so the offset (incl. DST) is the
                # one in effect at that instant, not today's.
                finishes_at = datetime.fromtimestamp(
                    schedule["triggerTime"] / 1000, tz=UTC
                ).astimezone()
            else:  # the only other active status is PAUSED
                remaining_duration = round(schedule["remainingTime"] / 1000)

            serial = schedule["deviceSerialNumber"]
            timers.setdefault(serial, []).append(
                AmazonTimer(
                    id=schedule["id"],
                    status=status,
                    label=schedule.get("timerLabel"),
                    original_duration=round(
                        schedule["originalDurationInMillis"] / 1000
                    ),
                    created_at=datetime.fromtimestamp(
                        schedule["createdDate"] / 1000, tz=UTC
                    ).astimezone(),
                    finishes_at=finishes_at,
                    remaining_duration=remaining_duration,
                )
            )

        # deterministic order: oldest timer first
        for device_timers in timers.values():
            device_timers.sort(key=lambda timer: timer.created_at)

        return timers

    def _cached_notification(self, notification_id: str) -> dict[str, Any]:
        """Return the raw notification with the given id from the last sync.

        The timer mutators need the whole object to PUT back (Amazon echoes the
        full payload), but callers hold only the id (e.g. from an
        ``AmazonTimer``). A client only ever learns an id from the data a sync
        published, and that same sync fills this cache, so a live id is always
        present; an absent id is one that no longer exists.
        """
        for schedule in self._raw_notifications:
            if schedule.get("id") == notification_id:
                return schedule
        raise InvalidInputError(f"No notification found with id {notification_id}")

    async def _put_notification(
        self, notification: dict[str, Any], changes: dict[str, Any]
    ) -> None:
        """PUT a notification back with ``changes`` merged over it."""
        await self._http_wrapper.session_request(
            HTTPMethod.PUT,
            url=URL.joinpath(
                self._session_state_data.alexa_website_url,
                URI_NOTIFICATIONS,
                notification["id"],
            ),
            input_data={**notification, **changes},
            json_data=True,
        )

    @staticmethod
    def _timer_remaining_ms(notification: dict[str, Any]) -> int:
        """Milliseconds left on a timer.

        A running timer's authoritative state is its absolute ``triggerTime``,
        so derive the remaining time from that; fall back to the stored
        ``remainingTime`` (used by a paused timer, whose ``triggerTime`` is 0).
        """
        trigger_time = notification.get("triggerTime") or 0
        if trigger_time:
            now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
            return max(0, trigger_time - now_ms)
        return notification.get("remainingTime") or 0

    def _reconcile_running(
        self, notification: dict[str, Any], remaining_ms: int
    ) -> None:
        """Update the cached timer to a running state with an absolute deadline.

        A mutation re-arms the timer with ``triggerTime`` 0 and lets Amazon
        recompute the real deadline, but the cache keeps an absolute
        ``triggerTime`` so a second mutation before the next sync still counts
        down the elapsed time instead of recomputing from a frozen remaining.
        """
        now_ms = int(datetime.now(tz=UTC).timestamp() * 1000)
        notification.update(
            {"status": "ON", "triggerTime": now_ms + remaining_ms, "remainingTime": 0}
        )

    async def delete_timer(self, timer_id: str) -> None:
        """Delete a timer, completely removing it from the device and the app.

        ``DELETE api/notifications/{id}``. The endpoint also removes alarms and
        reminders, but this library exposes it only for timers.
        """
        await self._http_wrapper.session_request(
            HTTPMethod.DELETE,
            url=URL.joinpath(
                self._session_state_data.alexa_website_url,
                URI_NOTIFICATIONS,
                timer_id,
            ),
            extended_headers={"User-Agent": REQUEST_AGENT["Browser"]},
        )

    async def pause_timer(self, timer_id: str) -> None:
        """Pause a running timer, keeping its remaining time.

        Mirrors the app's pause: ``status`` becomes ``PAUSED``, ``triggerTime``
        is cleared and ``remainingTime`` holds the time left (computed from the
        running timer's ``triggerTime``). Pass the id of a running timer.
        """
        notification = self._cached_notification(timer_id)
        changes = {
            "status": "PAUSED",
            "triggerTime": 0,
            "remainingTime": self._timer_remaining_ms(notification),
        }
        await self._put_notification(notification, changes)
        # reconcile only after a successful PUT, so a later mutation sees the
        # paused state rather than recomputing from the stale running one
        notification.update(changes)

    async def resume_timer(self, timer_id: str) -> None:
        """Resume a paused timer.

        Inverse of :meth:`pause_timer`: ``status`` returns to ``ON`` while
        ``triggerTime`` stays ``0`` and the paused ``remainingTime`` is kept.
        Amazon recomputes the real trigger time from the remaining time. Pass
        the id of a paused timer.
        """
        notification = self._cached_notification(timer_id)
        remaining = self._timer_remaining_ms(notification)
        await self._put_notification(
            notification,
            {"status": "ON", "triggerTime": 0},
        )
        self._reconcile_running(notification, remaining)

    async def change_timer(self, timer_id: str, delta: timedelta) -> None:
        """Add (or, with a negative delta, subtract) time on a timer.

        There is no dedicated extend endpoint, but re-arming via the resume
        mechanism with an adjusted ``remainingTime`` works, even beyond the
        original duration: ``status`` ``ON``, ``triggerTime`` ``0`` and
        ``remainingTime`` shifted by ``delta``. (``originalDurationInMillis`` is
        server-controlled and ignored, so it is left untouched.) The new
        remaining is floored at ``MIN_TIMER_REMAINING_MS`` because Amazon rejects
        a trigger time that is not in the future; to end a timer, delete it
        instead. Works on a running or paused timer.
        """
        notification = self._cached_notification(timer_id)
        delta_ms = int(delta.total_seconds() * 1000)
        new_remaining = max(
            MIN_TIMER_REMAINING_MS, self._timer_remaining_ms(notification) + delta_ms
        )
        await self._put_notification(
            notification,
            {"status": "ON", "triggerTime": 0, "remainingTime": new_remaining},
        )
        self._reconcile_running(notification, new_remaining)

    def _parse_next_occurrence(
        self,
        schedule: dict[str, Any],
    ) -> datetime | None:
        """Parse RFC5545 rule set for next iteration."""
        # Local timezone
        tzinfo = datetime.now().astimezone().tzinfo
        # Current time
        actual_time = datetime.now(tz=tzinfo)
        # Reference start date
        reference_start_date = actual_time.replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        # Reference time (1 minute ago to avoid edge cases)
        now_reference = actual_time - timedelta(minutes=1)

        # Schedule data
        original_date = schedule.get("originalDate")
        original_time = schedule.get("originalTime")

        if original_date:
            reference_start_date = parse(original_date).replace(
                hour=0, minute=0, second=0, microsecond=0, tzinfo=tzinfo
            )

        recurring_rules: list[str] = []
        if schedule.get("rRuleData"):
            recurring_rules = schedule["rRuleData"]["recurrenceRules"]
        if schedule.get("recurringPattern"):
            recurring_rules.append(schedule["recurringPattern"])

        # Recurring events
        if recurring_rules:
            next_candidates: list[datetime] = []
            for recurring_rule in recurring_rules:
                # A rule containing FREQ= is already in RFC5545 format.
                rule = recurring_rule
                if "FREQ=" not in recurring_rule:
                    if recurring_rule not in RECURRING_PATTERNS:
                        _LOGGER.warning(
                            "Unknown recurring rule <%s> for schedule type <%s>",
                            recurring_rule,
                            schedule["type"],
                        )
                        return None

                    # Adjust recurring rules for country specific weekend exceptions
                    recurring_pattern = RECURRING_PATTERNS.copy()
                    for group, countries in COUNTRY_GROUPS.items():
                        if self._session_state_data.country_code in countries:
                            recurring_pattern |= WEEKEND_EXCEPTIONS[group]
                            break
                    rule = recurring_pattern[recurring_rule]

                rule = self._add_hours_minutes(rule, original_time)

                # `after` may return None when no next occurrence exists.
                candidate = rrulestr(rule, dtstart=reference_start_date).after(
                    now_reference, True
                )
                if candidate is not None:
                    next_candidates.append(candidate)

            return min(next_candidates) if next_candidates else None

        # Single events
        if schedule["type"] == NOTIFICATION_ALARM:
            timestamp = parse(f"{original_date} {original_time}").replace(tzinfo=tzinfo)

        elif schedule["type"] == NOTIFICATION_TIMER:
            # API returns triggerTime in milliseconds since epoch
            timestamp = datetime.fromtimestamp(
                schedule["triggerTime"] / 1000, tz=tzinfo
            )

        elif schedule["type"] == NOTIFICATION_REMINDER:
            # API returns alarmTime in milliseconds since epoch
            timestamp = datetime.fromtimestamp(schedule["alarmTime"] / 1000, tz=tzinfo)

        else:
            _LOGGER.warning(("Unknown schedule type: %s"), schedule["type"])
            return None

        if timestamp > now_reference:
            return timestamp

        return None

    def _add_hours_minutes(
        self,
        recurring_rule: str,
        original_time: str | None,
    ) -> str:
        """Add hours and minutes to a RFC5545 string."""
        rule = recurring_rule.removesuffix(";")

        if not original_time:
            return rule

        # Add missing BYHOUR, BYMINUTE if needed (Alarms only)
        if "BYHOUR=" not in recurring_rule:
            hour = int(original_time.split(":")[0])
            rule += f";BYHOUR={hour}"
        if "BYMINUTE=" not in recurring_rule:
            minute = int(original_time.split(":")[1])
            rule += f";BYMINUTE={minute}"

        return rule
