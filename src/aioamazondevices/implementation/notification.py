# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Notification module for Amazon devices."""

from datetime import datetime, timedelta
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
    NOTIFICATION_TASK,
    NOTIFICATION_TIMER,
    NOTIFICATIONS_SUPPORTED,
    RECURRING_PATTERNS,
    WEEKEND_EXCEPTIONS,
)
from aioamazondevices.exceptions import CannotRetrieveData, InvalidInputError
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.structures import AmazonPerson, AmazonSchedule
from aioamazondevices.utils import _LOGGER

ACCOUNT_ID_PREFIX = "amzn1.account."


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
        self._todo_assignees: dict[str, AmazonPerson | None] = {}
        self._known_persons: set[AmazonPerson] = set()

    @property
    def todo_assignees(self) -> dict[str, AmazonPerson | None]:
        """Return the assignee of each to-do task, None meaning everyone."""
        return self._todo_assignees

    @property
    def known_persons(self) -> set[AmazonPerson]:
        """Return the persons seen so far on tasks and reminders."""
        return self._known_persons

    async def _fetch_notifications(self) -> list[dict[str, Any]]:
        """Fetch the raw notifications."""
        _, raw_resp = await self._http_wrapper.session_request(
            HTTPMethod.GET,
            url=URL.joinpath(
                self._session_state_data.alexa_website_url, URI_NOTIFICATIONS
            ),
            extended_headers={"User-Agent": REQUEST_AGENT["Browser"]},
        )
        response = await self._http_wrapper.response_to_json(raw_resp, "notifications")
        return cast("list[dict[str, Any]]", response["notifications"])

    def _update_assignees(self, notifications: list[dict[str, Any]]) -> None:
        """Update task assignees and known persons from raw notifications."""
        assignees: dict[str, AmazonPerson | None] = {}
        for item in notifications:
            if item["type"] not in (NOTIFICATION_TASK, NOTIFICATION_REMINDER):
                continue

            assignee = self._parse_person(
                item.get("personProfile"), "personId", "personIdV2"
            )
            assigner_data = item.get("assigner")
            assigner = (
                self._parse_person(assigner_data.get("person"), "id", "idV2")
                if isinstance(assigner_data, dict)
                else None
            )
            self._known_persons.update(
                person for person in (assignee, assigner) if person
            )
            item_id = item.get("notificationIndex")
            if (
                item["type"] == NOTIFICATION_TASK
                and isinstance(item_id, str)
                and item_id
            ):
                assignees[item_id] = assignee

        self._todo_assignees = assignees

    def _parse_person(
        self, data: object, account_id_key: str, person_id_key: str
    ) -> AmazonPerson | None:
        """Return the person, None if not in the form used by the Alexa app.

        The app shows a task as assigned to everyone, unless it is stored
        with an account id.
        """
        if not isinstance(data, dict):
            return None
        account_id = data.get(account_id_key)
        person_id = data.get(person_id_key)
        if not isinstance(account_id, str) or not isinstance(person_id, str):
            return None
        if not person_id or not account_id.startswith(ACCOUNT_ID_PREFIX):
            return None
        return AmazonPerson(account_id=account_id, person_id=person_id)

    async def set_todo_assignee(
        self, item_id: str, person: AmazonPerson | None
    ) -> None:
        """Assign a to-do task to a person, None meaning everyone."""
        # The whole task is sent back, so start from its current state
        notifications = await self._fetch_notifications()
        task = next(
            (
                item
                for item in notifications
                if item["type"] == NOTIFICATION_TASK
                and item.get("notificationIndex") == item_id
            ),
            None,
        )
        if task is None:
            raise InvalidInputError(f"No to-do task found for item {item_id}")

        # Only change the person: Amazon drops the item from the to-do list
        # when taskMetadata is changed through this endpoint
        task["personProfile"] = (
            {
                "firstName": None,
                "lastName": None,
                "personId": person.account_id,
                "personIdV2": person.person_id,
                "speakerId": None,
            }
            if person
            else None
        )

        await self._http_wrapper.session_request(
            method=HTTPMethod.PUT,
            url=URL.joinpath(
                self._session_state_data.alexa_website_url,
                URI_NOTIFICATIONS,
                task["id"],
            ),
            input_data=task,
            json_data=True,
        )
        self._update_assignees(notifications)

    async def get_notifications(self) -> dict[str, dict[str, AmazonSchedule]] | None:
        """Get all notifications."""
        final_notifications: dict[str, dict[str, AmazonSchedule]] = {}

        try:
            notifications = await self._fetch_notifications()
        except CannotRetrieveData:
            _LOGGER.warning(
                "Failed to obtain notification data.  Timers and alarms have not been updated"  # noqa: E501
            )
            return None

        self._update_assignees(notifications)

        for schedule in notifications:
            schedule_type: str = schedule["type"]
            if schedule_type == NOTIFICATION_TASK:
                continue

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
