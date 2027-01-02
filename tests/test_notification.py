# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the Alexa notifications handler."""

import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta, tzinfo
from http import HTTPMethod
from typing import Any
from unittest.mock import AsyncMock

import pytest
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.devices import DEVICE_TYPES_TO_IGNORE
from aioamazondevices.const.http import REQUEST_AGENT, URI_NOTIFICATIONS
from aioamazondevices.exceptions import CannotRetrieveData, InvalidInputError
from aioamazondevices.implementation import notification
from aioamazondevices.structures import AmazonSchedule, AmazonTimer

from .const import FIXTURES_DIR, TEST_DEVICE_TYPE, TEST_SERIAL_1, TEST_SERIAL_2

# A Wednesday, so weekday and weekend rules land on different days.
NOW = datetime(2026, 10, 28, 12, 0, tzinfo=UTC)
NOW_MS = int(NOW.timestamp() * 1000)
HOUR_MS = 3_600_000


class FrozenDatetime(datetime):
    """A datetime whose now() always returns the frozen time, NOW by default."""

    frozen = NOW

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> "FrozenDatetime":
        """Return the frozen time in the given timezone."""
        return cls.fromtimestamp(cls.frozen.timestamp(), tz=tz or UTC)

    def astimezone(self, tz: tzinfo | None = None) -> "FrozenDatetime":
        """Treat UTC as the host's local timezone."""
        return super().astimezone(tz or UTC)


@pytest.fixture(autouse=True)
def frozen_now(monkeypatch: pytest.MonkeyPatch) -> None:
    """Freeze the time seen by the notification module."""
    monkeypatch.setattr(notification, "datetime", FrozenDatetime)


def _at(day: int, hour: int, minute: int = 0) -> datetime:
    """Return a UTC datetime in the same month as NOW."""
    return datetime(2026, 10 if day >= NOW.day else 11, day, hour, minute, tzinfo=UTC)


def _schedule(
    schedule_type: str,
    *,
    serial: str = TEST_SERIAL_1,
    device_type: str = TEST_DEVICE_TYPE,
    status: str = "ON",
    label: str = "",
    **fields: object,
) -> dict[str, Any]:
    """Build a notification as returned by the notifications API."""
    label_type = "Alarm" if schedule_type == "MusicAlarm" else schedule_type
    return {
        "type": schedule_type,
        "deviceType": device_type,
        "deviceSerialNumber": serial,
        "status": status,
        f"{label_type.lower()}Label": label,
        **fields,
    }


def _timer(offset_ms: int, label: str, **fields: object) -> dict[str, Any]:
    """Build a timer that fires offset_ms after NOW.

    Extra keyword arguments are raw payload keys that override the defaults,
    e.g. status, deviceType, deviceSerialNumber, id, originalDurationInMillis,
    createdDate and remainingTime.
    """
    timer = _schedule("Timer", label=label)
    timer |= {
        "id": "timer-1",
        "triggerTime": NOW_MS + offset_ms,
        "originalDurationInMillis": HOUR_MS,
        "createdDate": NOW_MS,
        "remainingTime": 0,
        **fields,
    }
    return timer


def _load_notifications(name: str) -> dict[str, Any]:
    """Load a captured notifications response from tests/fixtures/notifications."""
    path = FIXTURES_DIR / "notifications" / name
    data: dict[str, Any] = json.loads(path.read_text())
    return data


async def _get_notifications(
    api: AmazonEchoApi,
) -> tuple[dict[str, dict[str, AmazonSchedule]], dict[str, list[AmazonTimer]]]:
    """Fetch notification state (schedules, timers) from one request."""
    return await api._notification_handler.get_notifications()


async def _assert_broken_record_skipped(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    missing: str,
) -> None:
    """Assert a record lacking `missing` is skipped, keeping a valid alarm and timer.

    The broken record shares the one response with a valid alarm and a running
    timer; dropping only the broken one proves neither parser aborts.
    """
    broken = _timer(HOUR_MS, label="broken", id="broken")
    del broken[missing]
    mock_json_response(
        {
            "notifications": [
                broken,
                _timer(2 * HOUR_MS, label="pasta", id="running"),
                _schedule(
                    "MusicAlarm",
                    label="wake up",
                    originalDate="2026-10-29",
                    originalTime="07:00:00.000",
                ),
            ]
        }
    )

    notifications, timers = await _get_notifications(api)

    assert notifications[TEST_SERIAL_1]["Alarm"] == AmazonSchedule(
        "Alarm", "ON", "wake up", _at(29, 7)
    )
    assert timers == {
        TEST_SERIAL_1: [
            AmazonTimer(
                id="running",
                status="ON",
                label="pasta",
                original_duration=3600,
                created_at=_at(28, 12),
                finishes_at=_at(28, 14),
                remaining_duration=None,
            ),
        ],
    }


# Timers addressable by id, for the timer mutation tests.
TIMER_ID = f"{TEST_DEVICE_TYPE}-{TEST_SERIAL_1}-timer"
BROWSER_UA = {"User-Agent": REQUEST_AGENT["Browser"]}


def _raw_timer(**overrides: object) -> dict[str, Any]:
    """Build a raw timer object with an id for the mutation tests.

    Defaults to a running timer with 10 minutes left of a 20-minute run.
    """
    return {
        "id": TIMER_ID,
        "type": "Timer",
        "deviceType": TEST_DEVICE_TYPE,
        "deviceSerialNumber": TEST_SERIAL_1,
        "timerLabel": "pasta",
        "status": "ON",
        "triggerTime": NOW_MS + 10 * 60_000,
        "remainingTime": 0,
        "originalDurationInMillis": 20 * 60_000,
        "createdDate": NOW_MS - 10 * 60_000,
        **overrides,
    }


RUNNING_TIMER = _raw_timer()
PAUSED_TIMER = _raw_timer(status="PAUSED", triggerTime=0, remainingTime=8 * 60_000)

# A second, unrelated running timer, for the deletion-suppression tests: it must
# stay visible while the deleted one is filtered out.
OTHER_TIMER_ID = f"{TEST_DEVICE_TYPE}-{TEST_SERIAL_1}-other"
OTHER_TIMER = _raw_timer(id=OTHER_TIMER_ID, timerLabel="eggs")


def _timer_ids(timers: dict[str, list[AmazonTimer]]) -> set[str]:
    """Flatten a timers snapshot to the set of timer ids it lists."""
    return {timer.id for device_timers in timers.values() for timer in device_timers}


def _timer_url(api: AmazonEchoApi) -> URL:
    """URL of the single timer addressed by TIMER_ID."""
    return URL.joinpath(
        api._session_state_data.alexa_website_url, URI_NOTIFICATIONS, TIMER_ID
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("schedule", "expected"),
    [
        pytest.param(
            {
                "type": "Alarm",
                "originalDate": "2026-10-28",
                "originalTime": "18:30:00.000",
            },
            _at(28, 18, 30),
            id="single-alarm",
        ),
        pytest.param(
            {
                "type": "Alarm",
                "originalDate": "2026-10-28",
                "originalTime": "07:00:00.000",
            },
            None,
            id="single-alarm-in-past",
        ),
        pytest.param(
            {"type": "Timer", "triggerTime": NOW_MS + HOUR_MS},
            _at(28, 13),
            id="timer",
        ),
        pytest.param(
            {"type": "Reminder", "alarmTime": NOW_MS + 2 * HOUR_MS},
            _at(28, 14),
            id="reminder",
        ),
        pytest.param(
            {"type": "Reminder", "alarmTime": NOW_MS - HOUR_MS},
            None,
            id="reminder-in-past",
        ),
        pytest.param(
            {"type": "Alarm", "recurringPattern": "P1D", "originalTime": "13:00"},
            _at(28, 13),
            id="daily-later-today",
        ),
        pytest.param(
            {"type": "Alarm", "recurringPattern": "P1D", "originalTime": "07:00"},
            _at(29, 7),
            id="daily-tomorrow",
        ),
        pytest.param(
            {"type": "Alarm", "recurringPattern": "XXXX-WD", "originalTime": "07:00"},
            _at(29, 7),
            id="weekdays",
        ),
        pytest.param(
            {"type": "Alarm", "recurringPattern": "XXXX-WE", "originalTime": "09:00"},
            _at(31, 9),
            id="weekends",
        ),
        pytest.param(
            {
                "type": "Alarm",
                "recurringPattern": "XXXX-WXX-1",
                "originalTime": "06:45",
            },
            _at(2, 6, 45),
            id="mondays",
        ),
        pytest.param(
            {
                "type": "Alarm",
                "rRuleData": {"recurrenceRules": ["FREQ=WEEKLY;BYDAY=FR;"]},
                "originalTime": "08:15",
            },
            _at(30, 8, 15),
            id="rfc5545-adds-time",
        ),
        pytest.param(
            {
                "type": "Reminder",
                "rRuleData": {"recurrenceRules": ["FREQ=DAILY;BYHOUR=6;BYMINUTE=30"]},
                "originalTime": "09:00",
            },
            _at(29, 6, 30),
            id="rfc5545-keeps-own-time",
        ),
        pytest.param(
            {"type": "Reminder", "rRuleData": {"recurrenceRules": ["FREQ=DAILY"]}},
            _at(29, 0),
            id="rfc5545-without-time",
        ),
        pytest.param(
            {
                "type": "Alarm",
                "rRuleData": {"recurrenceRules": ["FREQ=WEEKLY;BYDAY=SA"]},
                "recurringPattern": "XXXX-WXX-5",
                "originalTime": "10:00",
            },
            _at(30, 10),
            id="earliest-of-several-rules",
        ),
        pytest.param(
            {
                "type": "Alarm",
                "rRuleData": {"recurrenceRules": ["FREQ=DAILY;COUNT=3"]},
                "originalDate": "2026-10-01",
                "originalTime": "07:00",
            },
            None,
            id="rfc5545-finished",
        ),
    ],
)
async def test_parse_next_occurrence(
    api: AmazonEchoApi, schedule: dict[str, Any], expected: datetime | None
) -> None:
    """The next occurrence is found for single and recurring schedules."""
    assert api._notification_handler._parse_next_occurrence(schedule) == expected


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("site", "pattern", "expected"),
    [
        pytest.param("com", "XXXX-WD", _at(30, 7), id="default-weekdays"),
        pytest.param("com", "XXXX-WE", _at(31, 7), id="default-weekends"),
        pytest.param("co.il", "XXXX-WD", _at(1, 7), id="fri-sat-weekdays"),
        pytest.param("co.il", "XXXX-WE", _at(30, 7), id="fri-sat-weekends"),
        pytest.param("ir", "XXXX-WD", _at(31, 7), id="thu-fri-weekdays"),
        pytest.param("ir", "XXXX-WE", _at(30, 7), id="thu-fri-weekends"),
    ],
)
async def test_parse_next_occurrence_country_weekend(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    site: str,
    pattern: str,
    expected: datetime,
) -> None:
    """Weekday and weekend alarms follow the weekend of the account's country.

    From Thursday noon, a 07:00 weekday alarm next rings on Friday by default,
    but skips Friday where it is part of the weekend.
    """
    monkeypatch.setattr(FrozenDatetime, "frozen", _at(29, 12))
    api._session_state_data.country_specific_data(f"https://www.amazon.{site}")
    schedule = {"type": "Alarm", "recurringPattern": pattern, "originalTime": "07:00"}

    assert api._notification_handler._parse_next_occurrence(schedule) == expected


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("schedule", "message"),
    [
        pytest.param(
            {"type": "Alarm", "recurringPattern": "XXXX-WXX-9"},
            "Unknown recurring rule <XXXX-WXX-9> for schedule type <Alarm>",
            id="unknown-recurring-rule",
        ),
        pytest.param(
            {"type": "Birthday"},
            "Unknown schedule type: Birthday",
            id="unknown-type",
        ),
    ],
)
async def test_parse_next_occurrence_unknown_schedule_warns(
    api: AmazonEchoApi,
    caplog: pytest.LogCaptureFixture,
    schedule: dict[str, Any],
    message: str,
) -> None:
    """Schedules that cannot be understood have no next occurrence."""
    assert api._notification_handler._parse_next_occurrence(schedule) is None
    assert message in caplog.text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "trigger",
    [
        pytest.param({}, id="missing"),
        pytest.param({"triggerTime": "soon"}, id="non-numeric"),
        pytest.param({"triggerTime": 10**22}, id="out-of-range"),
    ],
)
async def test_parse_next_occurrence_skips_invalid_timer(
    api: AmazonEchoApi, trigger: dict[str, Any]
) -> None:
    """An ON timer with an unreadable triggerTime has no next occurrence.

    A missing, non-numeric or out-of-range value returns None rather than
    raising, so one bad timer does not abort the whole notification parse.
    """
    schedule = {"type": "Timer", **trigger}
    assert api._notification_handler._parse_next_occurrence(schedule) is None


@pytest.mark.anyio
async def test_parse_next_occurrence_logs_invalid_id_by_type(
    api: AmazonEchoApi, debug_logs: pytest.LogCaptureFixture
) -> None:
    """A non-string id on a bad-triggerTime timer is logged by type only.

    The id bypasses the JSON response logger's redaction, so a nested value
    (e.g. an object) must never be formatted into the log.
    """
    schedule = {
        "type": "Timer",
        "id": {"token": "s3cr3t"},
        "deviceSerialNumber": TEST_SERIAL_1,
    }
    assert api._notification_handler._parse_next_occurrence(schedule) is None
    assert "dict" in debug_logs.text
    assert "s3cr3t" not in debug_logs.text


@pytest.mark.anyio
async def test_get_notifications_request(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Notifications are requested with a browser user agent."""
    session_request = mock_json_response({"notifications": []})

    assert await api._notification_handler.get_notifications() == ({}, {})

    session_request.assert_awaited_once_with(
        HTTPMethod.GET,
        url=URL.joinpath(api._session_state_data.alexa_website_url, URI_NOTIFICATIONS),
        extended_headers={"User-Agent": REQUEST_AGENT["Browser"]},
    )


@pytest.mark.anyio
async def test_get_notifications_request_failure_raises(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed request propagates, so the caller can keep the current state."""
    monkeypatch.setattr(
        api._http_wrapper,
        "session_request",
        AsyncMock(side_effect=CannotRetrieveData("boom")),
    )

    with pytest.raises(CannotRetrieveData):
        await api._notification_handler.get_notifications()


@pytest.mark.anyio
async def test_get_notifications_keeps_next_of_each_type(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Each device keeps the next active notification of each supported type."""
    mock_json_response(
        {
            "notifications": [
                _timer(2 * HOUR_MS, label="later"),
                _timer(HOUR_MS, label="sooner"),
                _timer(3 * HOUR_MS, label="latest"),
                _timer(HOUR_MS // 2, label="off", status="OFF"),
                _timer(-HOUR_MS, label="expired"),
                _timer(
                    HOUR_MS // 2,
                    label="ignored device",
                    deviceType=DEVICE_TYPES_TO_IGNORE[0],
                ),
                _schedule(
                    "MusicAlarm",
                    label="wake up",
                    originalDate="2026-10-29",
                    originalTime="07:00:00.000",
                ),
                _schedule("Reminder", serial=TEST_SERIAL_2, alarmTime=NOW_MS + HOUR_MS),
                _schedule("Birthday"),
            ]
        }
    )

    notifications, _ = await _get_notifications(api)

    assert notifications == {
        TEST_SERIAL_1: {
            "Timer": AmazonSchedule("Timer", "ON", "sooner", _at(28, 13)),
            "Alarm": AmazonSchedule("Alarm", "ON", "wake up", _at(29, 7)),
        },
        TEST_SERIAL_2: {
            "Reminder": AmazonSchedule("Reminder", "ON", "", _at(28, 13)),
        },
    }


@pytest.mark.anyio
async def test_timer_without_label_keeps_both_maps(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """A running timer with no label is parsed, not aborting the whole response.

    Both maps require a string label, so a missing timerLabel defaults to ""
    rather than raising and dropping every alarm and timer.
    """
    timer = _timer(HOUR_MS, label="")
    del timer["timerLabel"]
    mock_json_response({"notifications": [timer]})

    notifications, timers = await _get_notifications(api)

    assert notifications[TEST_SERIAL_1]["Timer"] == AmazonSchedule(
        "Timer", "ON", "", _at(28, 13)
    )
    assert timers[TEST_SERIAL_1][0].label == ""


@pytest.mark.anyio
async def test_get_timers_returns_running_and_paused(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Every running and paused timer is surfaced, ordered oldest first.

    Fired (OFF) timers and ignored device types are dropped, and timers are
    grouped by device serial.
    """
    mock_json_response(
        {
            "notifications": [
                _timer(HOUR_MS, label="pasta", id="running"),
                _timer(
                    0,
                    label="candle",
                    status="PAUSED",
                    id="paused",
                    originalDurationInMillis=2 * HOUR_MS,
                    createdDate=NOW_MS - HOUR_MS,
                    remainingTime=HOUR_MS // 2,
                ),
                _timer(-HOUR_MS, label="done", status="OFF", id="off"),
                _timer(
                    HOUR_MS,
                    label="ignored",
                    id="ignored",
                    deviceType=DEVICE_TYPES_TO_IGNORE[0],
                ),
                _timer(
                    2 * HOUR_MS,
                    label="tea",
                    deviceSerialNumber=TEST_SERIAL_2,
                    id="other-device",
                    originalDurationInMillis=2 * HOUR_MS,
                ),
            ]
        }
    )

    _, timers = await _get_notifications(api)

    assert timers == {
        TEST_SERIAL_1: [
            AmazonTimer(
                id="paused",
                status="PAUSED",
                label="candle",
                original_duration=2 * 3600,
                created_at=_at(28, 11),
                finishes_at=None,
                remaining_duration=1800,
            ),
            AmazonTimer(
                id="running",
                status="ON",
                label="pasta",
                original_duration=3600,
                created_at=_at(28, 12),
                finishes_at=_at(28, 13),
                remaining_duration=None,
            ),
        ],
        TEST_SERIAL_2: [
            AmazonTimer(
                id="other-device",
                status="ON",
                label="tea",
                original_duration=2 * 3600,
                created_at=_at(28, 12),
                finishes_at=_at(28, 14),
                remaining_duration=None,
            ),
        ],
    }


@pytest.mark.anyio
async def test_get_timers_without_active_timers_is_empty(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """A device with only fired timers produces no entry."""
    mock_json_response(
        {"notifications": [_timer(-HOUR_MS, label="done", status="OFF")]}
    )

    _, timers = await _get_notifications(api)
    assert timers == {}


# ids as they appear in the captured fixtures below
_RUNNING_ID = "A1B2C3-1234-898de1c2-5805-3b9b-851c-c178b1083889"
_TWO_MIN_ID = "A1B2C3-1234-951a21d4-7eaa-3651-8b07-f35a41faed09"


@pytest.mark.anyio
async def test_get_timers_from_captured_response(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Parse a trimmed real response with running and paused timers.

    A running 5-minute and a paused 2-minute timer on one device, with a
    fired timer and an alarm that are both dropped.
    """
    mock_json_response(_load_notifications("timers_paused.json"))

    _, timers = await _get_notifications(api)

    assert timers == {
        TEST_SERIAL_1: [
            AmazonTimer(
                id=_RUNNING_ID,
                status="ON",
                label="",
                original_duration=300,
                created_at=datetime(2026, 12, 8, 10, 43, 5, 70000, tzinfo=UTC),
                finishes_at=datetime(2026, 12, 8, 10, 48, 5, 60000, tzinfo=UTC),
                remaining_duration=None,
            ),
            AmazonTimer(
                id=_TWO_MIN_ID,
                status="PAUSED",
                label="",
                original_duration=120,
                created_at=datetime(2026, 12, 8, 10, 43, 57, 979000, tzinfo=UTC),
                finishes_at=None,
                remaining_duration=93,
            ),
        ],
    }


@pytest.mark.anyio
async def test_get_timers_resume_keeps_id(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Resuming a paused timer keeps its id and flips it back to running.

    Captured before (paused) and after (resumed) the resume on a real device.
    """
    mock_json_response(_load_notifications("timers_paused.json"))
    _, before = await _get_notifications(api)

    mock_json_response(_load_notifications("timers_resumed.json"))
    _, after = await _get_notifications(api)

    two_min_before = before[TEST_SERIAL_1][1]
    assert two_min_before.id == _TWO_MIN_ID
    assert two_min_before.status == "PAUSED"
    assert two_min_before.finishes_at is None

    two_min_after = next(t for t in after[TEST_SERIAL_1] if t.id == _TWO_MIN_ID)
    assert two_min_after.status == "ON"
    assert two_min_after.finishes_at == datetime(
        2026, 12, 8, 10, 46, 5, 660000, tzinfo=UTC
    )
    assert two_min_after.remaining_duration is None


@pytest.mark.anyio
async def test_get_notifications_parses_schedules_and_timers(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Both the schedule map and the timer list are parsed from one request."""
    session_request = mock_json_response(
        {
            "notifications": [
                _timer(HOUR_MS, label="pasta", id="running"),
                _schedule(
                    "MusicAlarm",
                    label="wake up",
                    originalDate="2026-10-29",
                    originalTime="07:00:00.000",
                ),
            ]
        }
    )

    result = await api._notification_handler.get_notifications()

    assert result == (
        {
            TEST_SERIAL_1: {
                "Timer": AmazonSchedule("Timer", "ON", "pasta", _at(28, 13)),
                "Alarm": AmazonSchedule("Alarm", "ON", "wake up", _at(29, 7)),
            },
        },
        {
            TEST_SERIAL_1: [
                AmazonTimer(
                    id="running",
                    status="ON",
                    label="pasta",
                    original_duration=3600,
                    created_at=_at(28, 12),
                    finishes_at=_at(28, 13),
                    remaining_duration=None,
                ),
            ],
        },
    )
    session_request.assert_awaited_once()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "missing_field",
    [
        pytest.param("id", id="no-id"),
        pytest.param("createdDate", id="no-created-date"),
        pytest.param("originalDurationInMillis", id="no-original-duration"),
    ],
)
async def test_malformed_timer_is_skipped_keeping_other_data(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    missing_field: str,
) -> None:
    """A timer missing a timer-only field is skipped, not fatal.

    id, createdDate and originalDurationInMillis are read only by the timer
    parser, so a record missing one must not drop the alarm, nor the valid
    timer, parsed from the same response.
    """
    malformed = _timer(HOUR_MS, label="broken", id="broken")
    del malformed[missing_field]
    mock_json_response(
        {
            "notifications": [
                malformed,
                _timer(2 * HOUR_MS, label="pasta", id="running"),
                _schedule(
                    "MusicAlarm",
                    label="wake up",
                    originalDate="2026-10-29",
                    originalTime="07:00:00.000",
                ),
            ]
        }
    )

    notifications, timers = await _get_notifications(api)

    assert notifications[TEST_SERIAL_1]["Alarm"] == AmazonSchedule(
        "Alarm", "ON", "wake up", _at(29, 7)
    )
    assert timers == {
        TEST_SERIAL_1: [
            AmazonTimer(
                id="running",
                status="ON",
                label="pasta",
                original_duration=3600,
                created_at=_at(28, 12),
                finishes_at=_at(28, 14),
                remaining_duration=None,
            ),
        ],
    }


@pytest.mark.anyio
async def test_running_timer_with_non_string_serial_does_not_abort_parse(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """A running timer with a non-string serial must not abort the parse.

    The schedule parser runs first and uses the serial as a device key for an
    ON timer with a future triggerTime, so a non-string serial there must skip
    only that record rather than withholding the whole response.
    """
    broken = _timer(HOUR_MS, label="broken", id="broken")
    broken["deviceSerialNumber"] = ["x"]
    mock_json_response(
        {
            "notifications": [
                broken,
                _timer(2 * HOUR_MS, label="pasta", id="running"),
                _schedule(
                    "MusicAlarm",
                    label="wake up",
                    originalDate="2026-10-29",
                    originalTime="07:00:00.000",
                ),
            ]
        }
    )

    notifications, timers = await _get_notifications(api)

    assert notifications[TEST_SERIAL_1]["Alarm"] == AmazonSchedule(
        "Alarm", "ON", "wake up", _at(29, 7)
    )
    assert timers == {
        TEST_SERIAL_1: [
            AmazonTimer(
                id="running",
                status="ON",
                label="pasta",
                original_duration=3600,
                created_at=_at(28, 12),
                finishes_at=_at(28, 14),
                remaining_duration=None,
            ),
        ],
    }


@pytest.mark.anyio
async def test_timer_with_non_string_label_is_emitted_without_label(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """A non-string timerLabel is normalized to "", keeping the timer.

    AmazonTimer.label is typed str, so a structured provider value is dropped
    to "" rather than emitted and breaking the declared contract.
    """
    timer = _timer(HOUR_MS, label="pasta", id="running")
    timer["timerLabel"] = {"text": "pasta"}
    mock_json_response({"notifications": [timer]})

    _, timers = await _get_notifications(api)

    assert timers == {
        TEST_SERIAL_1: [
            AmazonTimer(
                id="running",
                status="ON",
                label="",
                original_duration=3600,
                created_at=_at(28, 12),
                finishes_at=_at(28, 13),
                remaining_duration=None,
            ),
        ],
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad_field",
    [
        pytest.param("createdDate", id="created-date"),
        pytest.param("triggerTime", id="trigger-time"),
    ],
)
async def test_out_of_range_timer_is_skipped_keeping_other_data(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    bad_field: str,
) -> None:
    """A timer with an out-of-range timestamp is skipped, not fatal.

    datetime.fromtimestamp raises OverflowError (OSError on some platforms) for
    a value beyond its range, so such a createdDate or triggerTime is skipped
    like any other invalid field, leaving the valid timer and alarm from the
    same response intact.
    """
    broken = _timer(HOUR_MS, label="broken", id="broken")
    broken[bad_field] = 10**22
    mock_json_response(
        {
            "notifications": [
                broken,
                _timer(2 * HOUR_MS, label="pasta", id="running"),
                _schedule(
                    "MusicAlarm",
                    label="wake up",
                    originalDate="2026-10-29",
                    originalTime="07:00:00.000",
                ),
            ]
        }
    )

    notifications, timers = await _get_notifications(api)

    assert notifications[TEST_SERIAL_1]["Alarm"] == AmazonSchedule(
        "Alarm", "ON", "wake up", _at(29, 7)
    )
    assert timers == {
        TEST_SERIAL_1: [
            AmazonTimer(
                id="running",
                status="ON",
                label="pasta",
                original_duration=3600,
                created_at=_at(28, 12),
                finishes_at=_at(28, 14),
                remaining_duration=None,
            ),
        ],
    }


@pytest.mark.anyio
async def test_timer_without_status_is_skipped_keeping_other_data(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """A record missing status is skipped by both parsers, not fatal.

    status is read while parsing notifications and timers alike, so a record
    without it is skipped there rather than aborting the whole parse and
    dropping the valid alarm and timer from the same response.
    """
    broken = _timer(HOUR_MS, label="broken", id="broken")
    del broken["status"]
    mock_json_response(
        {
            "notifications": [
                broken,
                _timer(2 * HOUR_MS, label="pasta", id="running"),
                _schedule(
                    "MusicAlarm",
                    label="wake up",
                    originalDate="2026-10-29",
                    originalTime="07:00:00.000",
                ),
            ]
        }
    )

    notifications, timers = await _get_notifications(api)

    assert notifications[TEST_SERIAL_1]["Alarm"] == AmazonSchedule(
        "Alarm", "ON", "wake up", _at(29, 7)
    )
    assert timers == {
        TEST_SERIAL_1: [
            AmazonTimer(
                id="running",
                status="ON",
                label="pasta",
                original_duration=3600,
                created_at=_at(28, 12),
                finishes_at=_at(28, 14),
                remaining_duration=None,
            ),
        ],
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("id", None, id="null-id"),
        pytest.param("id", 123, id="non-string-id"),
        pytest.param("deviceSerialNumber", ["x"], id="non-string-serial"),
    ],
)
async def test_timer_with_invalid_id_or_serial_is_skipped(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    field: str,
    value: object,
) -> None:
    """A null/non-string id or a non-string serial skips only that timer.

    Both are read before the timer is built, and the serial also keys the timer
    map, so an invalid value must skip that record rather than abort the parse
    and drop the valid timer and alarm from the same response. A paused record
    exercises the timer parser alone, as the schedule parser skips it.
    """
    broken = _timer(HOUR_MS, label="broken", id="broken", status="PAUSED")
    broken[field] = value
    mock_json_response(
        {
            "notifications": [
                broken,
                _timer(2 * HOUR_MS, label="pasta", id="running"),
                _schedule(
                    "MusicAlarm",
                    label="wake up",
                    originalDate="2026-10-29",
                    originalTime="07:00:00.000",
                ),
            ]
        }
    )

    notifications, timers = await _get_notifications(api)

    assert notifications[TEST_SERIAL_1]["Alarm"] == AmazonSchedule(
        "Alarm", "ON", "wake up", _at(29, 7)
    )
    assert timers == {
        TEST_SERIAL_1: [
            AmazonTimer(
                id="running",
                status="ON",
                label="pasta",
                original_duration=3600,
                created_at=_at(28, 12),
                finishes_at=_at(28, 14),
                remaining_duration=None,
            ),
        ],
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad_id",
    [
        pytest.param([], id="list-id"),
        pytest.param({}, id="object-id"),
    ],
)
@pytest.mark.parametrize(
    "pending",
    [
        pytest.param({}, id="no-pending"),
        pytest.param({"stale-id": 0}, id="with-pending"),
    ],
)
async def test_unhashable_timer_id_does_not_abort_snapshot(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    bad_id: object,
    pending: dict[str, int],
) -> None:
    """A fetched timer with an unhashable id must not break the snapshot.

    The deletion-suppression filter and reconcile hash ids, so a list- or
    object-valued id would raise TypeError and withhold both maps. It is skipped
    like any malformed record while a valid timer survives, whether or not a
    deletion is pending (which is what drives the reconcile lookup).
    """
    api._notification_handler._pending_deleted.update(pending)
    broken = _raw_timer(id=bad_id)
    mock_json_response({"notifications": [broken, OTHER_TIMER]})

    _, timers = await _get_notifications(api)

    assert _timer_ids(timers) == {OTHER_TIMER_ID}


@pytest.mark.anyio
async def test_record_without_serial_is_skipped_keeping_other_data(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """A record missing deviceSerialNumber is skipped by both parsers, not fatal.

    The serial is read while parsing notifications and timers alike, so a
    record without it is skipped there rather than aborting the whole parse and
    dropping the valid alarm and timer from the same response.
    """
    await _assert_broken_record_skipped(api, mock_json_response, "deviceSerialNumber")


@pytest.mark.anyio
async def test_delete_timer_request(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Deleting a timer DELETEs its notification URL, with no prior read."""
    session_request = mock_json_response({})

    await api._notification_handler.delete_timer(TIMER_ID)

    session_request.assert_awaited_once_with(
        HTTPMethod.DELETE,
        url=_timer_url(api),
        extended_headers=BROWSER_UA,
    )


@pytest.mark.anyio
async def test_delete_timer_records_pending_before_request_returns(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The id is suppressed from the moment the delete starts, not just after.

    A sync triggered while the DELETE is still in flight must not resurrect the
    timer, so the id is already in the pending set when the request runs.
    """
    handler = api._notification_handler
    pending_when_called: dict[str, int] = {}

    async def session_request(*_args: object, **_kwargs: object) -> tuple[None, object]:
        pending_when_called.update(handler._pending_deleted)
        return None, object()

    monkeypatch.setattr(api._http_wrapper, "session_request", session_request)

    await handler.delete_timer(TIMER_ID)

    assert pending_when_called == {TIMER_ID: 0}
    assert handler._pending_deleted == {TIMER_ID: 0}


@pytest.mark.anyio
async def test_delete_timer_suppressed_until_amazon_drops_it(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """A deleted timer is filtered from snapshots until the fetch stops listing it."""
    mock_json_response({})
    await api._notification_handler.delete_timer(TIMER_ID)

    # a fetch that still lists the deleted timer alongside a live one hides only it
    mock_json_response({"notifications": [RUNNING_TIMER, OTHER_TIMER]})
    _, timers = await _get_notifications(api)
    assert _timer_ids(timers) == {OTHER_TIMER_ID}

    # once Amazon drops it, suppression clears and the set empties
    mock_json_response({"notifications": [OTHER_TIMER]})
    _, timers = await _get_notifications(api)
    assert _timer_ids(timers) == {OTHER_TIMER_ID}
    assert api._notification_handler._pending_deleted == {}


@pytest.mark.anyio
async def test_delete_timer_resurfaces_if_delete_never_propagates(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """A timer still listed past the window is surfaced again, not hidden forever."""
    mock_json_response({})
    await api._notification_handler.delete_timer(TIMER_ID)

    # every fetch keeps listing it: suppressed throughout the window
    suppressed_fetches = []
    for _ in range(notification.DELETE_PROPAGATION_FETCHES):
        mock_json_response({"notifications": [RUNNING_TIMER]})
        _, timers = await _get_notifications(api)
        suppressed_fetches.append(_timer_ids(timers))
    assert suppressed_fetches == [set()] * notification.DELETE_PROPAGATION_FETCHES

    # one fetch past the window: the stuck timer surfaces again and clears
    mock_json_response({"notifications": [RUNNING_TIMER]})
    _, timers = await _get_notifications(api)
    assert _timer_ids(timers) == {TIMER_ID}
    assert api._notification_handler._pending_deleted == {}


@pytest.mark.anyio
async def test_delete_timer_failed_request_does_not_suppress(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed DELETE leaves nothing suppressed, so a live timer is never hidden."""
    monkeypatch.setattr(
        api._http_wrapper,
        "session_request",
        AsyncMock(side_effect=CannotRetrieveData("boom")),
    )

    with pytest.raises(CannotRetrieveData):
        await api._notification_handler.delete_timer(TIMER_ID)

    assert api._notification_handler._pending_deleted == {}


@pytest.mark.anyio
async def test_delete_timer_failed_retry_keeps_earlier_suppression(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed retry restores suppression an earlier successful delete set up."""
    api._notification_handler._pending_deleted[TIMER_ID] = 2
    monkeypatch.setattr(
        api._http_wrapper,
        "session_request",
        AsyncMock(side_effect=CannotRetrieveData("boom")),
    )

    with pytest.raises(CannotRetrieveData):
        await api._notification_handler.delete_timer(TIMER_ID)

    assert api._notification_handler._pending_deleted == {TIMER_ID: 2}


@pytest.mark.anyio
async def test_sync_populates_notification_cache(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """A sync caches the raw list so mutators can address a timer by id."""
    mock_json_response({"notifications": [RUNNING_TIMER]})

    await api._notification_handler.get_notifications()

    assert api._notification_handler._raw_notifications == [RUNNING_TIMER]


TimerMutation = tuple[
    dict[str, Any],
    Callable[["notification.AmazonNotificationHandler"], Awaitable[object]],
    dict[str, Any],
]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "missing",
    [
        pytest.param("type", id="no-type"),
        pytest.param("deviceType", id="no-device-type"),
    ],
)
async def test_record_without_type_is_skipped_keeping_other_data(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    missing: str,
) -> None:
    """A record missing type or deviceType is skipped by both parsers, not fatal.

    Both are read while parsing notifications and timers alike, so a record
    without either (which previously raised a KeyError) is skipped rather than
    aborting the whole parse and dropping the valid alarm and timer from the
    same response.
    """
    await _assert_broken_record_skipped(api, mock_json_response, missing)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            (
                RUNNING_TIMER,
                lambda handler: handler.pause_timer(TIMER_ID),
                {"status": "PAUSED", "triggerTime": 0, "remainingTime": 600_000},
            ),
            id="pause",
        ),
        pytest.param(
            (
                PAUSED_TIMER,
                lambda handler: handler.resume_timer(TIMER_ID),
                {"status": "ON", "triggerTime": 0},
            ),
            id="resume",
        ),
        pytest.param(
            (
                RUNNING_TIMER,
                lambda handler: handler.change_timer(TIMER_ID, timedelta(minutes=5)),
                {"status": "ON", "triggerTime": 0, "remainingTime": 900_000},
            ),
            id="extend-running",
        ),
        pytest.param(
            (
                RUNNING_TIMER,
                lambda handler: handler.change_timer(TIMER_ID, timedelta(minutes=-5)),
                {"status": "ON", "triggerTime": 0, "remainingTime": 300_000},
            ),
            id="reduce-running",
        ),
        pytest.param(
            (
                RUNNING_TIMER,
                lambda handler: handler.change_timer(TIMER_ID, timedelta(minutes=-15)),
                {"status": "ON", "triggerTime": 0, "remainingTime": 1_000},
            ),
            id="reduce-floored",
        ),
        pytest.param(
            (
                PAUSED_TIMER,
                lambda handler: handler.change_timer(TIMER_ID, timedelta(minutes=5)),
                {"status": "ON", "triggerTime": 0, "remainingTime": 780_000},
            ),
            id="extend-paused",
        ),
    ],
)
async def test_timer_mutation_puts_cached_object(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
    case: TimerMutation,
) -> None:
    """Each mutation PUTs the cached object merged with its changes, no re-read."""
    timer, action, expected_changes = case
    session_request = mock_json_response({})
    # a copy, as the mutation reconciles the cached object in place afterwards
    cached = dict(timer)
    monkeypatch.setattr(api._notification_handler, "_raw_notifications", [cached])
    expected_put = {**timer, **expected_changes}

    await action(api._notification_handler)

    session_request.assert_awaited_once_with(
        HTTPMethod.PUT,
        url=_timer_url(api),
        input_data=expected_put,
        json_data=True,
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "action",
    [
        pytest.param(lambda handler: handler.pause_timer(TIMER_ID), id="pause"),
        pytest.param(lambda handler: handler.resume_timer(TIMER_ID), id="resume"),
        pytest.param(
            lambda handler: handler.change_timer(TIMER_ID, timedelta(minutes=5)),
            id="change",
        ),
    ],
)
async def test_timer_mutation_unknown_id_raises(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
    action: Callable[[notification.AmazonNotificationHandler], Awaitable[object]],
) -> None:
    """An id absent from the cache raises without issuing any request."""
    session_request = mock_json_response({})
    monkeypatch.setattr(
        api._notification_handler,
        "_raw_notifications",
        [_raw_timer(id="some-other-timer")],
    )

    with pytest.raises(InvalidInputError):
        await action(api._notification_handler)

    session_request.assert_not_awaited()


@pytest.mark.anyio
async def test_change_timer_twice_stacks_on_reconciled_cache(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A second change extends again, as the cache is reconciled after the first.

    Without the reconciliation both calls would read the same cached remaining
    and send the same value, dropping the second extension.
    """
    session_request = mock_json_response({})
    monkeypatch.setattr(
        api._notification_handler,
        "_raw_notifications",
        [_raw_timer(status="PAUSED", triggerTime=0, remainingTime=8 * 60_000)],
    )

    await api._notification_handler.change_timer(TIMER_ID, timedelta(minutes=5))
    await api._notification_handler.change_timer(TIMER_ID, timedelta(minutes=5))

    first, second = session_request.await_args_list
    assert first.kwargs["input_data"]["remainingTime"] == 13 * 60_000
    assert second.kwargs["input_data"]["remainingTime"] == 18 * 60_000


@pytest.mark.anyio
async def test_resume_timer_twice_keeps_remaining(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A redundant resume re-arms with the time left, not a zeroed cache.

    Two callers racing the same paused snapshot both resume it. The first
    reconciles the cache to running with remainingTime cleared to 0, so the
    second must send the time still left rather than that 0, which would re-arm
    the timer with no time remaining.

    The clock advances two minutes between the resumes, so the second send also
    proves the time left is counted down from the reconciled deadline rather
    than frozen: it sends six minutes, not the original eight.
    """
    session_request = mock_json_response({})
    monkeypatch.setattr(
        api._notification_handler,
        "_raw_notifications",
        [_raw_timer(status="PAUSED", triggerTime=0, remainingTime=8 * 60_000)],
    )

    await api._notification_handler.resume_timer(TIMER_ID)
    monkeypatch.setattr(FrozenDatetime, "frozen", NOW + timedelta(minutes=2))
    await api._notification_handler.resume_timer(TIMER_ID)

    first, second = session_request.await_args_list
    assert first.kwargs["input_data"]["remainingTime"] == 8 * 60_000
    assert second.kwargs["input_data"]["remainingTime"] == 6 * 60_000


@pytest.mark.anyio
async def test_timer_mutation_failed_put_keeps_cache(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed PUT leaves the cached timer unchanged, so a retry is unaffected."""
    cached = _raw_timer(status="PAUSED", triggerTime=0, remainingTime=8 * 60_000)
    before = dict(cached)
    monkeypatch.setattr(api._notification_handler, "_raw_notifications", [cached])
    monkeypatch.setattr(
        api._http_wrapper,
        "session_request",
        AsyncMock(side_effect=CannotRetrieveData("boom")),
    )

    with pytest.raises(CannotRetrieveData):
        await api._notification_handler.change_timer(TIMER_ID, timedelta(minutes=5))

    assert cached == before


@pytest.mark.anyio
async def test_reconcile_anchors_deadline_to_put_completion(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cached deadline counts from when the PUT completes, not when issued.

    Amazon recomputes the real deadline from when it accepts the request, so a
    retry's back-off must count towards the deadline; anchoring to issue time
    would leave the cache early and later shorten the timer on the next change.
    """
    cached = _raw_timer(status="PAUSED", triggerTime=0, remainingTime=8 * 60_000)
    monkeypatch.setattr(api._notification_handler, "_raw_notifications", [cached])

    async def session_request(*_args: object, **_kwargs: object) -> tuple[None, None]:
        # the PUT retries, so its back-off "takes" five seconds before it lands
        monkeypatch.setattr(FrozenDatetime, "frozen", NOW + timedelta(seconds=5))
        return None, None

    monkeypatch.setattr(api._http_wrapper, "session_request", session_request)

    await api._notification_handler.resume_timer(TIMER_ID)

    # anchored to PUT completion (NOW + 5s) + 8 min, not the issue time NOW
    assert cached["triggerTime"] == NOW_MS + 5_000 + 8 * 60_000


@pytest.mark.anyio
@pytest.mark.parametrize(
    "action",
    [
        pytest.param(lambda api: api.delete_timer(TIMER_ID), id="delete"),
        pytest.param(lambda api: api.pause_timer(TIMER_ID), id="pause"),
        pytest.param(lambda api: api.resume_timer(TIMER_ID), id="resume"),
        pytest.param(
            lambda api: api.change_timer(TIMER_ID, timedelta(minutes=5)), id="change"
        ),
    ],
)
async def test_timer_mutation_holds_notification_lock(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    action: Callable[[AmazonEchoApi], Awaitable[object]],
) -> None:
    """A public timer mutation holds the notification lock across its request.

    The lock also guards every cache-replacing fetch, so holding it for the
    whole read-modify-write stops a concurrent sync (or another mutation) from
    swapping the cache mid-change.
    """
    locked: dict[str, bool] = {}

    async def session_request(*_args: object, **_kwargs: object) -> tuple[None, None]:
        locked["during"] = api._notification_lock.locked()
        return None, None

    monkeypatch.setattr(api._http_wrapper, "session_request", session_request)
    monkeypatch.setattr(
        api._notification_handler, "_raw_notifications", [dict(RUNNING_TIMER)]
    )

    await action(api)

    assert locked["during"] is True
    assert not api._notification_lock.locked()
