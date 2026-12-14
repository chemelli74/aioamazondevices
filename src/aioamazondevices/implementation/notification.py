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
from aioamazondevices.exceptions import CannotRetrieveData
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.structures import AmazonSchedule, AmazonTimer
from aioamazondevices.utils import _LOGGER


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

    async def _fetch_notifications(self) -> list[dict[str, Any]] | None:
        """Fetch the raw notifications list from the endpoint."""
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
        return schedules

    async def get_notifications(self) -> dict[str, dict[str, AmazonSchedule]] | None:
        """Get all notifications."""
        schedules = await self._fetch_notifications()
        if schedules is None:
            return None
        return self._parse_notifications(schedules)

    async def get_timers(self) -> dict[str, list[AmazonTimer]] | None:
        """Get all running and paused timers, keyed by device serial.

        Unlike get_notifications, every active timer is returned (not just the
        next one), so consumers can display the full timer list.
        """
        schedules = await self._fetch_notifications()
        if schedules is None:
            return None
        return self._parse_timers(schedules)

    async def get_notifications_and_timers(
        self,
    ) -> (
        tuple[dict[str, dict[str, AmazonSchedule]], dict[str, list[AmazonTimer]]] | None
    ):
        """Get notifications and timers from a single endpoint fetch.

        Both are parsed from the same response, so a push event (which does
        not say whether a timer, alarm or reminder changed) refreshes both
        with one request.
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
