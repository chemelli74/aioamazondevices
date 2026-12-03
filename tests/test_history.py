# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for Alexa vocal history parsing."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from http import HTTPMethod
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from bs4 import BeautifulSoup
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.http import (
    CSRF_A2Z,
    REFRESH_ACCESS_TOKEN,
    URI_HISTORY_DATA,
    URI_HISTORY_FRONTEND,
)
from aioamazondevices.exceptions import (
    CannotAuthenticate,
    CannotConnect,
    CannotRetrieveData,
)
from aioamazondevices.implementation import history as history_module
from aioamazondevices.implementation.history import AmazonHistoryHandler
from aioamazondevices.structures import AmazonVocalRecord

from .const import (
    FIXTURES_DIR,
    TEST_ACCESS_TOKEN,
    TEST_CSRF,
    TEST_SERIAL_1,
    TEST_SERIAL_2,
)

NEW_CSRF = "new-csrf"
MARKER = "synthetic-history-marker"

TEST_PERSON = {
    "personId": "amzn1.actor.person.oid.PERSON_ID",
    "personFirstName": "Alice",
    "personType": "ADULT",
}


def _history_page(csrf_token: str) -> str:
    """Return the voice history page carrying the given CSRF token."""
    page = (FIXTURES_DIR / "history" / "history_page.html").read_text(encoding="utf-8")
    return page.format(csrf_token=csrf_token)


def _history_record(serial: str, timestamp: int, **fields: object) -> dict[str, Any]:
    """Build a vocal history record for a device, overriding any fields."""
    return {
        "timestamp": timestamp,
        "utteranceType": "GENERAL",
        "intent": "PlayMusicIntent",
        "title": f"record {timestamp}",
        "subTitle": "Echo Dot",
        "deviceInfo": {"deviceSerialNumber": serial},
        **fields,
    }


@pytest.fixture
def handler(monkeypatch: pytest.MonkeyPatch) -> AmazonHistoryHandler:
    """Return a history handler that skips the backend refresh wait."""
    monkeypatch.setattr(history_module, "BACKEND_REFRESH_WAIT_SECONDS", 0)
    return AmazonHistoryHandler(AsyncMock(), AsyncMock())


@pytest.fixture
def history_api(
    logged_in: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> AmazonEchoApi:
    """Return a logged in API that skips the backend refresh wait."""
    monkeypatch.setattr(history_module, "BACKEND_REFRESH_WAIT_SECONDS", 0)
    return logged_in


@pytest.fixture
def csrf_page(
    history_api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> Callable[[str], AsyncMock]:
    """Return a setter making every request return the given HTML page."""

    def _csrf_page(html: str) -> AsyncMock:
        session_request = AsyncMock(
            return_value=(
                BeautifulSoup(html, "html.parser"),
                MagicMock(
                    url=history_api._session_state_data.retail_site_url.joinpath(
                        URI_HISTORY_FRONTEND
                    )
                ),
            )
        )
        monkeypatch.setattr(
            history_api._http_wrapper, "session_request", session_request
        )
        return session_request

    return _csrf_page


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        pytest.param(
            {"personsInfo": TEST_PERSON},
            ("Alice", "ADULT"),
            id="recognised-speaker",
        ),
        pytest.param(
            {"personsInfo": [TEST_PERSON]},
            ("Alice", "ADULT"),
            id="recognised-speaker-as-list",
        ),
        pytest.param({"personsInfo": None}, (None, None), id="voice-not-recognised"),
        pytest.param({"personsInfo": []}, (None, None), id="empty-list"),
        pytest.param({}, (None, None), id="personsinfo-key-absent"),
    ],
)
async def test_vocal_history_exposes_speaker(
    handler: AmazonHistoryHandler,
    fields: dict[str, Any],
    expected: tuple[str | None, str | None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The recognised speaker is taken from personsInfo, absent when unknown."""
    history_record = _history_record(TEST_SERIAL_1, 1, **fields)
    monkeypatch.setattr(
        handler,
        "_vocal_history_json",
        AsyncMock(return_value={"alexaHistoryRecords": [history_record]}),
    )

    records = await handler.get_vocal_history()

    record = records[TEST_SERIAL_1]
    assert (record.person_first_name, record.person_type) == expected
    # personId is in the payload but account-scoped, so it is deliberately not exposed
    assert not hasattr(record, "person_id")


@pytest.mark.anyio
async def test_vocal_history_keeps_latest_record_per_device(
    handler: AmazonHistoryHandler, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the latest record linked to a device is kept for each device."""
    records = [
        _history_record(TEST_SERIAL_1, 2),
        _history_record(TEST_SERIAL_1, 3),
        _history_record(TEST_SERIAL_1, 1),
        _history_record(
            TEST_SERIAL_2,
            5,
            deviceInfo=[{"deviceSerialNumber": TEST_SERIAL_2}],
            utteranceType=None,
            recordType="VOICE_HISTORY",
            intent=None,
        ),
        _history_record(TEST_SERIAL_2, 4, utteranceType=None),
    ]
    monkeypatch.setattr(
        handler,
        "_vocal_history_json",
        AsyncMock(return_value={"alexaHistoryRecords": records}),
    )

    assert await handler.get_vocal_history() == {
        TEST_SERIAL_1: AmazonVocalRecord(
            timestamp=3,
            history_type="GENERAL",
            intent="PlayMusicIntent",
            title="record 3",
            sub_title="Echo Dot",
        ),
        TEST_SERIAL_2: AmazonVocalRecord(
            timestamp=5,
            history_type="VOICE_HISTORY",
            intent="Unknown",
            title="record 5",
            sub_title="Echo Dot",
        ),
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"utteranceType": "ASR_TIMEOUT"}, id="asr-timeout"),
        pytest.param({"utteranceType": "DEVICE_ARBITRATION"}, id="arbitration"),
        pytest.param({"utteranceType": "NO_EXPRESSED_INTENT"}, id="no-intent"),
        pytest.param({"utteranceType": "WAKE_WORD_ONLY"}, id="wake-word-only"),
        pytest.param({"deviceInfo": None}, id="no-device"),
        pytest.param({"deviceInfo": []}, id="empty-device-list"),
        pytest.param({"deviceInfo": "Echo"}, id="device-not-a-dict"),
    ],
)
async def test_vocal_history_skips_records(
    handler: AmazonHistoryHandler,
    monkeypatch: pytest.MonkeyPatch,
    fields: dict[str, Any],
) -> None:
    """Records with nothing said or no linked device are skipped."""
    monkeypatch.setattr(
        handler,
        "_vocal_history_json",
        AsyncMock(
            return_value={
                "alexaHistoryRecords": [_history_record(TEST_SERIAL_1, 1, **fields)]
            }
        ),
    )

    assert await handler.get_vocal_history() == {}


@pytest.mark.anyio
async def test_vocal_history_request(
    history_api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """The last week of history is requested with the access and CSRF tokens."""
    session_request = mock_json_response({"alexaHistoryRecords": []})
    handler = history_api._history_handler
    handler._csrf_a2z_token = TEST_CSRF
    handler._csrf_a2z_origin = history_api._session_state_data.retail_site_url.origin()
    handler._csrf_a2z_refresh_time = datetime.now(UTC)
    week_ago_noon = datetime.now(UTC).replace(
        hour=12, minute=0, second=0, microsecond=0
    ) - timedelta(days=7)

    assert await handler._vocal_history_json() == {"alexaHistoryRecords": []}

    (request,) = session_request.await_args_list
    kwargs = dict(request.kwargs)
    url = kwargs.pop("url")
    assert kwargs == {
        "method": HTTPMethod.POST,
        "input_data": {"previousRequestToken": None},
        "json_data": True,
        "extended_headers": {
            "Authorization": f"Bearer {TEST_ACCESS_TOKEN}",
            CSRF_A2Z: TEST_CSRF,
        },
    }
    assert url.with_query(None) == URL.joinpath(
        history_api._session_state_data.retail_site_url, URI_HISTORY_DATA
    )
    assert int(url.query["startTime"]) == int(week_ago_noon.timestamp() * 1000)
    assert int(url.query["startTime"]) < int(url.query["endTime"])


@pytest.mark.anyio
async def test_vocal_history_request_warns_on_refresh_failure(
    history_api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failed token refresh is logged and the stored token is still used."""
    request = mock_json_response({"alexaHistoryRecords": []})
    monkeypatch.setattr(
        history_api._http_wrapper, "refresh_data", AsyncMock(return_value=(False, {}))
    )
    handler = history_api._history_handler
    handler._csrf_a2z_token = TEST_CSRF
    handler._csrf_a2z_origin = history_api._session_state_data.retail_site_url.origin()
    handler._csrf_a2z_refresh_time = datetime.now(UTC)

    await handler._vocal_history_json()

    assert "Access token refresh failed" in caplog.text
    (call,) = request.await_args_list
    assert call.kwargs["extended_headers"] == {
        "Authorization": f"Bearer {TEST_ACCESS_TOKEN}",
        CSRF_A2Z: TEST_CSRF,
    }


@pytest.mark.anyio
async def test_csrf_token_is_read_and_cached(
    history_api: AmazonEchoApi, csrf_page: Callable[[str], AsyncMock]
) -> None:
    """The CSRF token is read from the history page and reused for 12 hours."""
    session_request = csrf_page(_history_page(TEST_CSRF))
    handler = history_api._history_handler

    await handler._update_vocal_history_token()
    await handler._update_vocal_history_token()

    assert handler._csrf_a2z_token == TEST_CSRF
    session_request.assert_awaited_once_with(
        method=HTTPMethod.GET,
        url=URL.joinpath(
            history_api._session_state_data.retail_site_url, URI_HISTORY_FRONTEND
        ),
    )


@pytest.mark.anyio
async def test_csrf_token_is_refreshed_when_stale(
    history_api: AmazonEchoApi, csrf_page: Callable[[str], AsyncMock]
) -> None:
    """A token older than 12 hours is read again."""
    session_request = csrf_page(_history_page(NEW_CSRF))
    handler = history_api._history_handler
    handler._csrf_a2z_token = TEST_CSRF
    handler._csrf_a2z_origin = history_api._session_state_data.retail_site_url.origin()
    handler._csrf_a2z_refresh_time = datetime.now(UTC) - timedelta(hours=13)

    await handler._update_vocal_history_token()

    session_request.assert_awaited_once()
    assert handler._csrf_a2z_token == NEW_CSRF


@pytest.mark.anyio
@pytest.mark.parametrize(
    "html",
    [
        pytest.param("<html></html>", id="no-meta"),
        pytest.param('<meta name="csrf-token">', id="no-content"),
        pytest.param('<meta name="csrf-token" content="">', id="empty-content"),
    ],
)
async def test_csrf_token_missing_raises(
    history_api: AmazonEchoApi, csrf_page: Callable[[str], AsyncMock], html: str
) -> None:
    """A history page without a CSRF token cannot be used."""
    csrf_page(html)

    with pytest.raises(CannotRetrieveData, match="Cannot find anti-csrftoken-a2z"):
        await history_api._history_handler._update_vocal_history_token()


@pytest.mark.anyio
async def test_history_private_contents_not_logged(
    history_api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Keep the intended history output but never log its private contents."""
    handler = history_api._history_handler
    handler._csrf_a2z_token = TEST_CSRF
    handler._csrf_a2z_origin = history_api._session_state_data.retail_site_url.origin()
    handler._csrf_a2z_refresh_time = datetime.now(UTC)
    mock_json_response(
        {
            "alexaHistoryRecords": [
                _history_record(
                    MARKER,
                    1,
                    title=MARKER,
                    subTitle=MARKER,
                    personsInfo={
                        "personFirstName": MARKER,
                        "personType": "ADULT",
                        "personId": MARKER,
                    },
                )
            ],
            "previousRequestToken": MARKER,
        }
    )
    records = await history_api.sync_history_state()
    assert records[MARKER].title == MARKER
    assert records[MARKER].person_first_name == MARKER
    assert not hasattr(records[MARKER], "person_id")
    assert MARKER not in debug_logs.text
    assert TEST_ACCESS_TOKEN not in debug_logs.text
    assert TEST_CSRF not in debug_logs.text


@pytest.mark.parametrize(
    "response", [{}, {"alexaHistoryRecords": None}, {"alexaHistoryRecords": {}}]
)
@pytest.mark.anyio
async def test_invalid_history_envelope(
    handler: AmazonHistoryHandler,
    monkeypatch: pytest.MonkeyPatch,
    response: dict[str, Any],
) -> None:
    """A malformed envelope is not a successful empty history response."""
    monkeypatch.setattr(
        handler, "_vocal_history_json", AsyncMock(return_value=response)
    )
    with pytest.raises(CannotRetrieveData, match="Invalid Amazon history response"):
        await handler.get_vocal_history()


@pytest.mark.parametrize(
    "fields",
    [
        {"deviceInfo": {}},
        {"deviceInfo": {"deviceSerialNumber": []}},
        {"deviceInfo": {"deviceSerialNumber": " "}},
        {"timestamp": "3"},
        {"timestamp": True},
        {"timestamp": -1},
        {"title": None},
        {"subTitle": [MARKER]},
    ],
)
@pytest.mark.anyio
async def test_malformed_record_does_not_hide_valid_history(
    handler: AmazonHistoryHandler,
    monkeypatch: pytest.MonkeyPatch,
    debug_logs: pytest.LogCaptureFixture,
    fields: dict[str, Any],
) -> None:
    """Skip malformed entries, including newer ones, without losing valid data."""
    valid = _history_record(TEST_SERIAL_1, 1, title=MARKER)
    malformed = _history_record(TEST_SERIAL_1, 3)
    malformed.update(fields)
    monkeypatch.setattr(
        handler,
        "_vocal_history_json",
        AsyncMock(return_value={"alexaHistoryRecords": [valid, None, malformed]}),
    )
    assert await handler.get_vocal_history() == {
        TEST_SERIAL_1: AmazonVocalRecord(
            timestamp=1,
            history_type="GENERAL",
            intent="PlayMusicIntent",
            title=MARKER,
            sub_title="Echo Dot",
        )
    }
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_history_optional_fields_are_typed(
    handler: AmazonHistoryHandler, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep optional text fallback without coercing response objects."""
    record = _history_record(
        TEST_SERIAL_1,
        0,
        utteranceType=[],
        recordType={},
        intent=[MARKER],
        title="",
        subTitle="",
        personsInfo={"personFirstName": [MARKER], "personType": 42},
    )
    monkeypatch.setattr(
        handler,
        "_vocal_history_json",
        AsyncMock(return_value={"alexaHistoryRecords": [record]}),
    )
    assert await handler.get_vocal_history() == {
        TEST_SERIAL_1: AmazonVocalRecord(
            timestamp=0,
            history_type="Unknown",
            intent="Unknown",
            title="",
            sub_title="",
        )
    }


@pytest.mark.parametrize("value", [None, 42, "", "x y", "x\r\ny", "x\x7f", "é"])
@pytest.mark.anyio
async def test_invalid_history_access_header(
    history_api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    debug_logs: pytest.LogCaptureFixture,
    value: object,
) -> None:
    """Reject unsafe bearer values before the history request."""
    handler = history_api._history_handler
    handler._csrf_a2z_token = TEST_CSRF
    handler._csrf_a2z_origin = history_api._session_state_data.retail_site_url.origin()
    handler._csrf_a2z_refresh_time = datetime.now(UTC)
    history_api._session_state_data.login_stored_data[REFRESH_ACCESS_TOKEN] = value
    request = AsyncMock()
    monkeypatch.setattr(history_api._http_wrapper, "session_request", request)
    with pytest.raises(CannotAuthenticate, match="Invalid Amazon history access token"):
        await handler._vocal_history_json()
    request.assert_not_awaited()
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_missing_refresh_field_uses_valid_cached_bearer(
    history_api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """A missing refresh field is reported without exposing a KeyError."""
    request = mock_json_response({"alexaHistoryRecords": []})
    monkeypatch.setattr(
        history_api._http_wrapper,
        "refresh_data",
        AsyncMock(side_effect=KeyError(MARKER)),
    )
    handler = history_api._history_handler
    handler._csrf_a2z_token = TEST_CSRF
    handler._csrf_a2z_origin = history_api._session_state_data.retail_site_url.origin()
    handler._csrf_a2z_refresh_time = datetime.now(UTC)
    await handler._vocal_history_json()
    (call,) = request.await_args_list
    assert call.kwargs["extended_headers"]["Authorization"] == (
        f"Bearer {TEST_ACCESS_TOKEN}"
    )
    assert "Access token refresh failed" in debug_logs.text
    assert MARKER not in debug_logs.text


@pytest.mark.parametrize("value", [" ", "x y", "x&#10;y", "é"])
@pytest.mark.anyio
async def test_invalid_csrf_header(
    history_api: AmazonEchoApi, csrf_page: Callable[[str], AsyncMock], value: str
) -> None:
    """Reject invalid CSRF metadata before storing it."""
    csrf_page(f'<meta name="csrf-token" content="{value}">')
    handler = history_api._history_handler
    with pytest.raises(CannotRetrieveData, match="Cannot find anti-csrftoken-a2z"):
        await handler._update_vocal_history_token()
    assert not handler._csrf_a2z_token
    assert handler._csrf_a2z_origin is None


@pytest.mark.anyio
async def test_csrf_cache_invalidated_on_region_change(
    history_api: AmazonEchoApi, csrf_page: Callable[[str], AsyncMock]
) -> None:
    """Never reuse a CSRF value obtained from a different retail origin."""
    handler = history_api._history_handler
    csrf_page(_history_page(TEST_CSRF))
    await handler._update_vocal_history_token()
    history_api._session_state_data.country_specific_data("https://www.amazon.de")
    request = csrf_page(_history_page(NEW_CSRF))
    await handler._update_vocal_history_token()
    assert handler._csrf_a2z_token == NEW_CSRF
    assert handler._csrf_a2z_origin == URL("https://www.amazon.de")
    request.assert_awaited_once_with(
        method=HTTPMethod.GET,
        url=URL("https://www.amazon.de").joinpath(URI_HISTORY_FRONTEND),
    )


@pytest.mark.parametrize("age", [timedelta(hours=-1), timedelta(hours=1)])
@pytest.mark.anyio
async def test_csrf_invalid_or_future_cache_refetched(
    history_api: AmazonEchoApi, csrf_page: Callable[[str], AsyncMock], age: timedelta
) -> None:
    """Refresh invalid cached values and reject future cache timestamps."""
    handler = history_api._history_handler
    handler._csrf_a2z_token = TEST_CSRF if age < timedelta(0) else ""
    handler._csrf_a2z_origin = history_api._session_state_data.retail_site_url.origin()
    handler._csrf_a2z_refresh_time = datetime.now(UTC) - age
    request = csrf_page(_history_page(NEW_CSRF))
    await handler._update_vocal_history_token()
    request.assert_awaited_once()
    assert handler._csrf_a2z_token == NEW_CSRF


@pytest.mark.anyio
async def test_csrf_cross_origin_response_rejected(
    history_api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A token from another allowed regional host cannot seed this cache."""
    handler = history_api._history_handler
    monkeypatch.setattr(
        history_api._http_wrapper,
        "session_request",
        AsyncMock(
            return_value=(
                BeautifulSoup(_history_page(TEST_CSRF), "html.parser"),
                MagicMock(url=URL("https://www.amazon.de/history")),
            )
        ),
    )
    with pytest.raises(CannotRetrieveData, match="Amazon history origin changed"):
        await handler._update_vocal_history_token()
    assert handler._csrf_a2z_origin is None
    assert not handler._csrf_a2z_token


@pytest.mark.anyio
async def test_history_region_change_during_refresh_blocks_post(
    history_api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Do not send an old CSRF token when the region changes during refresh."""
    handler = history_api._history_handler
    handler._csrf_a2z_token = TEST_CSRF
    handler._csrf_a2z_origin = history_api._session_state_data.retail_site_url.origin()
    handler._csrf_a2z_refresh_time = datetime.now(UTC)

    async def refresh(_kind: str) -> tuple[bool, dict[str, Any]]:
        history_api._session_state_data.country_specific_data("https://www.amazon.de")
        return True, {}

    request = AsyncMock()
    monkeypatch.setattr(history_api._http_wrapper, "refresh_data", refresh)
    monkeypatch.setattr(history_api._http_wrapper, "session_request", request)
    with pytest.raises(CannotRetrieveData, match="Amazon history origin changed"):
        await handler._vocal_history_json()
    request.assert_not_awaited()


@pytest.mark.anyio
async def test_history_rejects_non_retail_target(
    history_api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Do not contact a different Amazon service for retail history."""
    monkeypatch.setattr(
        type(history_api._session_state_data),
        "retail_site_url",
        property(lambda _: URL("https://api.amazon.com")),
    )
    request = AsyncMock()
    monkeypatch.setattr(history_api._http_wrapper, "session_request", request)
    with pytest.raises(CannotConnect):
        await history_api._history_handler._vocal_history_json()
    request.assert_not_awaited()
