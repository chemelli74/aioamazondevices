# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Notification module for Amazon devices."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from http import HTTPMethod
from typing import Any, cast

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

    async def _fetch_notifications(self) -> list[dict[str, Any]]:
        """Fetch the raw notifications list from the endpoint.

        Raises CannotRetrieveData if the request fails, so the caller can skip
        the update and keep the current notification and timer state.
        """
        _, raw_resp = await self._http_wrapper.session_request(
            HTTPMethod.GET,
            url=URL.joinpath(
                self._session_state_data.alexa_website_url, URI_NOTIFICATIONS
            ),
            extended_headers={"User-Agent": REQUEST_AGENT["Browser"]},
        )
        notifications = await self._http_wrapper.response_to_json(
            raw_resp, "notifications"
        )
        return cast("list[dict[str, Any]]", notifications["notifications"])

    async def get_notifications(
        self,
    ) -> tuple[dict[str, dict[str, AmazonSchedule]], dict[str, list[AmazonTimer]]]:
        """Get notification state from a single endpoint fetch.

        Timers are a kind of notification, so both are parsed from the same
        response and one request feeds both the notification and the timer
        state. The first map keeps the next active alarm, reminder or timer of
        each type per device; the second lists every running and paused timer
        per device, so consumers can show the full timer list.

        Raises CannotRetrieveData if the fetch fails.
        """
        schedules = await self._fetch_notifications()
        return self._parse_notifications(schedules), self._parse_timers(schedules)

    def _parse_notifications(
        self, schedules: list[dict[str, Any]]
    ) -> dict[str, dict[str, AmazonSchedule]]:
        """Keep the next active notification of each type, per device."""
        final_notifications: dict[str, dict[str, AmazonSchedule]] = {}

        for schedule in schedules:
            schedule_type = schedule.get("type")
            schedule_device_type = schedule.get("deviceType")
            schedule_device_serial = schedule.get("deviceSerialNumber")
            # a record missing its type or deviceType, or whose serial is not a
            # string (which would raise when used as a device key below), would
            # otherwise withhold the whole response; skip just that record
            if (
                not isinstance(schedule_type, str)
                or not isinstance(schedule_device_type, str)
                or not isinstance(schedule_device_serial, str)
            ):
                continue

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
            # enforce label is a string
            schedule_label = schedule.get(label_desc)
            if not isinstance(schedule_label, str):
                schedule_label = ""
            if (schedule_status := schedule.get("status")) == "ON" and (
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
                                        label=schedule_label,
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
        """Return every running and paused timer, keyed by device serial.

        Timers share the one notifications response with alarms and reminders,
        so a record missing the fields we need is skipped rather than failing
        the whole parse and dropping that shared data.
        """
        timers: dict[str, list[AmazonTimer]] = defaultdict(list)
        for schedule in schedules:
            serial = schedule.get("deviceSerialNumber")
            if (
                not isinstance(serial, str)
                or schedule.get("type") != NOTIFICATION_TIMER
                or not isinstance(device_type := schedule.get("deviceType"), str)
                or device_type in DEVICE_TYPES_TO_IGNORE
                or schedule.get("status") not in TIMER_STATUSES_ACTIVE
            ):
                continue

            if (timer := self._parse_timer(schedule)) is not None:
                timers[serial].append(timer)

        # deterministic order: oldest timer first
        return {
            serial: sorted(device_timers, key=lambda timer: timer.created_at)
            for serial, device_timers in timers.items()
        }

    def _skip_timer(self, schedule: dict[str, Any]) -> None:
        """Log a timer record that cannot be parsed; returns None to skip it."""
        # log a malformed id by type only: it bypasses the JSON logger's
        # redaction, so a non-string value (e.g. an object) is never formatted
        timer_id = schedule.get("id")
        _LOGGER.debug(
            "Skipping timer with missing or invalid fields on device %s: %s",
            schedule.get("deviceSerialNumber"),
            timer_id if isinstance(timer_id, str) else type(timer_id).__name__,
        )

    def _parse_timer(self, schedule: dict[str, Any]) -> AmazonTimer | None:
        """Build one active timer, or None if its record cannot be read.

        A running or paused timer is expected to carry an id, a creation date,
        an original duration and either a trigger or remaining time. A record
        that is missing or has an invalid value for any of these is logged and
        skipped so the rest of the response is still delivered.
        """
        finishes_at: datetime | None = None
        remaining_duration: int | None = None
        # a null or non-string id is as unusable as a missing field below, and
        # would also give AmazonTimer an invalid key
        timer_id = schedule.get("id")
        if not isinstance(timer_id, str):
            self._skip_timer(schedule)
            return None
        # only the field reads and timestamp conversions can fail; build the
        # timer below, outside the guard
        try:
            status = schedule["status"]
            original_duration = round(schedule["originalDurationInMillis"] / 1000)
            # astimezone() per timestamp, so the offset (incl. DST) is the one
            # in effect at that instant, not today's.
            created_at = datetime.fromtimestamp(
                schedule["createdDate"] / 1000, tz=UTC
            ).astimezone()
            if status == TIMER_STATUS_RUNNING:
                finishes_at = datetime.fromtimestamp(
                    schedule["triggerTime"] / 1000, tz=UTC
                ).astimezone()
            else:  # the only other active status is PAUSED
                remaining_duration = round(schedule["remainingTime"] / 1000)
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            # OverflowError/OSError: datetime.fromtimestamp rejects a timestamp
            # outside the platform range, so skip it like any invalid value.
            self._skip_timer(schedule)
            return None

        # enforce label is a string
        label = schedule.get("timerLabel")
        return AmazonTimer(
            id=timer_id,
            status=status,
            label=label if isinstance(label, str) else "",
            original_duration=original_duration,
            created_at=created_at,
            finishes_at=finishes_at,
            remaining_duration=remaining_duration,
        )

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
            try:
                timestamp = datetime.fromtimestamp(
                    schedule["triggerTime"] / 1000, tz=tzinfo
                )
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                # Skip only this timer on a bad triggerTime (as _parse_timer
                # does), so one bad record does not abort the whole parse.
                # Log a malformed id by type only, as _skip_timer does: it
                # bypasses the JSON logger's redaction, so a non-string value
                # (e.g. a nested object) is never formatted into the log.
                timer_id = schedule.get("id")
                _LOGGER.debug(
                    "Skipping timer with missing or invalid triggerTime "
                    "on device %s: %s",
                    schedule.get("deviceSerialNumber"),
                    timer_id if isinstance(timer_id, str) else type(timer_id).__name__,
                )
                return None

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
