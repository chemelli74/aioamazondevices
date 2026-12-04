# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Notification module for Amazon devices."""

import math
import re
from datetime import date, datetime, time, timedelta
from http import HTTPMethod
from typing import Any, TypeGuard

from dateutil.rrule import rrulestr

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
    WEEKEND_EXCEPTIONS,
)
from aioamazondevices.exceptions import CannotRetrieveData
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.security import ALEXA_HOSTS, validate_https_url
from aioamazondevices.structures import AmazonSchedule
from aioamazondevices.utils import _LOGGER

_MAX_RULES = 16
_MAX_RULE_LENGTH = 512
_MAX_DAILY_TIMES = 24


def _identifier(value: object) -> TypeGuard[str]:
    """Accept only nonempty textual device identifiers."""
    return isinstance(value, str) and bool(value.strip())


def _recurring_rules(schedule: dict[str, Any]) -> list[str]:
    """Read recurrence metadata without modifying the response objects."""
    data = schedule.get("rRuleData")
    if data is None or data == {}:
        data = {"recurrenceRules": []}
    if not isinstance(data, dict):
        raise TypeError("Invalid recurrence metadata")
    rules = data.get("recurrenceRules")
    if not isinstance(rules, list):
        raise TypeError("Invalid recurrence list")
    if len(rules) > _MAX_RULES or not all(isinstance(rule, str) for rule in rules):
        raise ValueError("Invalid recurrence list")
    pattern = schedule.get("recurringPattern")
    if pattern is not None and not isinstance(pattern, str):
        raise ValueError("Invalid recurrence pattern")
    result: list[str] = [*rules, pattern] if pattern else list(rules)
    if len(result) > _MAX_RULES:
        raise ValueError("Too many recurrence rules")
    return result


def _validate_rule(rule: str) -> str:
    """Limit recurrence complexity and reject malformed or multiline rules."""
    if len(rule) > _MAX_RULE_LENGTH:
        raise ValueError("Invalid recurrence rule length")
    rule = rule.removesuffix(";").removeprefix("RRULE:")
    if re.fullmatch(r"[A-Z]+=[A-Z0-9,+-]+(?:;[A-Z]+=[A-Z0-9,+-]+)*", rule) is None:
        raise ValueError("Invalid recurrence rule syntax")
    pairs = [part.partition("=") for part in rule.split(";")]
    fields = {key: value for key, _, value in pairs}
    if len(fields) != len(pairs) or fields.get("FREQ") not in {
        "DAILY",
        "WEEKLY",
        "MONTHLY",
        "YEARLY",
    }:
        raise ValueError("Unsupported recurrence frequency or repeated field")
    if any(int(fields.get(key, "1")) <= 0 for key in ("INTERVAL", "COUNT")):
        raise ValueError("Invalid recurrence interval or count")
    until = fields.get("UNTIL")
    if until is not None and (
        "COUNT" in fields or re.fullmatch(r"[0-9]{8}T[0-9]{6}Z", until) is None
    ):
        raise ValueError("Invalid recurrence end")
    if (
        math.prod(
            len(fields.get(key, "0").split(","))
            for key in ("BYHOUR", "BYMINUTE", "BYSECOND")
        )
        > _MAX_DAILY_TIMES
    ):
        raise ValueError("Too many recurrence times")
    return rule


def _parse_date(value: object) -> date | None:
    """Read ISO calendar dates without logging untrusted parser messages."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise TypeError("Invalid schedule date")
    return date.fromisoformat(value)


def _parse_time(value: object) -> time | None:
    """Read ISO local times without interpreting remote timezone names."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise TypeError("Invalid schedule time")
    parsed = time.fromisoformat(value)
    if parsed.tzinfo is not None:
        raise ValueError("Invalid local schedule time")
    return parsed


def _epoch_time(value: object) -> float:
    """Convert numeric milliseconds to seconds, excluding booleans."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("Invalid schedule timestamp")
    return value / 1000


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

    async def get_notifications(self) -> dict[str, dict[str, AmazonSchedule]] | None:
        """Get all notifications."""
        final_notifications: dict[str, dict[str, AmazonSchedule]] = {}

        origin = validate_https_url(
            self._session_state_data.alexa_website_url,
            allowed_hosts=ALEXA_HOSTS,
            origin_only=True,
        )
        try:
            _, raw_resp = await self._http_wrapper.session_request(
                HTTPMethod.GET,
                url=origin.joinpath(URI_NOTIFICATIONS),
                extended_headers={"User-Agent": REQUEST_AGENT["Browser"]},
            )
            notifications = await self._http_wrapper.response_to_json(
                raw_resp, "notifications"
            )
        except (CannotRetrieveData, ValueError):
            _LOGGER.warning(
                "Failed to obtain notification data.  Timers and alarms have not been updated"  # noqa: E501
            )
            return None

        entries = notifications.get("notifications")
        if not isinstance(entries, list):
            _LOGGER.warning("Invalid Amazon notifications response")
            return None

        for entry in entries:
            if not isinstance(entry, dict):
                continue
            schedule = entry
            schedule_type = schedule.get("type")
            schedule_device_type = schedule.get("deviceType")
            schedule_device_serial = schedule.get("deviceSerialNumber")
            if not (
                _identifier(schedule_device_type)
                and _identifier(schedule_device_serial)
            ):
                continue
            if schedule_device_type in DEVICE_TYPES_TO_IGNORE:
                continue

            if (
                not isinstance(schedule_type, str)
                or schedule_type not in NOTIFICATIONS_SUPPORTED
            ):
                _LOGGER.debug("Unsupported schedule type")
                continue

            if schedule_type == NOTIFICATION_MUSIC_ALARM:
                # Normalize without modifying the original response.
                schedule_type = NOTIFICATION_ALARM
                schedule = {**schedule, "type": schedule_type}
            label = schedule.get(schedule_type.lower() + "Label")
            if not isinstance(label, str) or schedule.get("status") != "ON":
                continue
            next_occurrence = self._parse_next_occurrence(schedule)
            if next_occurrence is None:
                continue
            device_schedules = final_notifications.setdefault(
                schedule_device_serial, {}
            )
            previous = device_schedules.get(schedule_type)
            if (
                previous is None
                or previous.next_occurrence is None
                or next_occurrence < previous.next_occurrence
            ):
                device_schedules[schedule_type] = AmazonSchedule(
                    type=schedule_type,
                    status="ON",
                    label=label,
                    next_occurrence=next_occurrence,
                )

        return final_notifications

    def _parse_next_occurrence(
        self,
        schedule: dict[str, Any],
    ) -> datetime | None:
        """Parse a schedule without disclosing invalid response contents."""
        try:
            return self._next_occurrence(schedule)
        except (ValueError, TypeError, OverflowError, OSError, IndexError):
            _LOGGER.warning("Invalid schedule recurrence or time")
            return None

    def _next_occurrence(self, schedule: dict[str, Any]) -> datetime | None:
        """Calculate the next occurrence using the existing local-time semantics."""
        tzinfo = datetime.now().astimezone().tzinfo
        actual_time = datetime.now(tz=tzinfo)
        now_reference = actual_time - timedelta(minutes=1)
        recurring_rules = _recurring_rules(schedule)
        if recurring_rules:
            reference_start_date = datetime.combine(
                _parse_date(schedule.get("originalDate")) or actual_time.date(),
                time.min,
                tzinfo=tzinfo,
            )
            return self._next_recurring_occurrence(
                recurring_rules,
                _parse_time(schedule.get("originalTime")),
                reference_start_date,
                now_reference,
            )

        schedule_type = schedule.get("type")
        if schedule_type == NOTIFICATION_ALARM:
            original_date = _parse_date(schedule.get("originalDate"))
            original_time = _parse_time(schedule.get("originalTime"))
            if original_date is None or original_time is None:
                return None
            timestamp = datetime.combine(original_date, original_time, tzinfo=tzinfo)
        elif schedule_type == NOTIFICATION_TIMER:
            timestamp = datetime.fromtimestamp(
                _epoch_time(schedule.get("triggerTime")), tz=tzinfo
            )
        elif schedule_type == NOTIFICATION_REMINDER:
            timestamp = datetime.fromtimestamp(
                _epoch_time(schedule.get("alarmTime")), tz=tzinfo
            )
        else:
            _LOGGER.warning("Unknown schedule type")
            return None

        return timestamp if timestamp > now_reference else None

    def _next_recurring_occurrence(
        self,
        recurring_rules: list[str],
        original_time: time | None,
        reference_start_date: datetime,
        now_reference: datetime,
    ) -> datetime | None:
        """Find the earliest candidate among supported recurring rules."""
        next_candidates: list[datetime] = []
        for recurring_rule in recurring_rules:
            rule = recurring_rule
            if "FREQ=" not in recurring_rule:
                if recurring_rule not in RECURRING_PATTERNS:
                    _LOGGER.warning("Unknown recurring rule")
                    return None

                # Preserve the country-specific weekend mappings.
                recurring_pattern = RECURRING_PATTERNS.copy()
                for group, countries in COUNTRY_GROUPS.items():
                    if self._session_state_data.country_code in countries:
                        recurring_pattern |= WEEKEND_EXCEPTIONS[group]
                        break
                rule = recurring_pattern[recurring_rule]

            rule = self._add_hours_minutes(_validate_rule(rule), original_time)
            candidate = rrulestr(rule, dtstart=reference_start_date).after(
                now_reference, True
            )
            if candidate is not None:
                next_candidates.append(candidate)

        return min(next_candidates) if next_candidates else None

    def _add_hours_minutes(
        self,
        recurring_rule: str,
        original_time: time | None,
    ) -> str:
        """Add missing hours and minutes to a validated RFC5545 string."""
        rule = recurring_rule
        if original_time is None:
            return rule
        if "BYHOUR=" not in recurring_rule:
            rule += f";BYHOUR={original_time.hour}"
        if "BYMINUTE=" not in recurring_rule:
            rule += f";BYMINUTE={original_time.minute}"
        return rule
