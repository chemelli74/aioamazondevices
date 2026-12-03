# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Module to handle Alexa vocal history setting."""

import asyncio
from datetime import UTC, datetime, timedelta
from http import HTTPMethod
from typing import Any, TypeGuard

from bs4 import Tag
from yarl import URL

from aioamazondevices.const.http import (
    CSRF_A2Z,
    REFRESH_ACCESS_TOKEN,
    URI_HISTORY_DATA,
    URI_HISTORY_FRONTEND,
)
from aioamazondevices.exceptions import CannotAuthenticate, CannotRetrieveData
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.security import RETAIL_HOSTS, validate_https_url
from aioamazondevices.structures import AmazonVocalRecord
from aioamazondevices.utils import _LOGGER

BACKEND_REFRESH_WAIT_SECONDS = 2


def _valid_header_value(value: object) -> TypeGuard[str]:
    """Accept only nonempty, printable ASCII tokens without whitespace."""
    return (
        isinstance(value, str)
        and bool(value)
        and value.isascii()
        and value.isprintable()
        and " " not in value
    )


def _optional_text(value: object) -> str | None:
    """Return text or None without coercing arbitrary response objects."""
    return value if isinstance(value, str) else None


def _first_object(value: object) -> dict[str, Any]:
    """Accept an object or the first object of a list, as in the original API."""
    if isinstance(value, list):
        value = value[0] if value else None
    return value if isinstance(value, dict) else {}


def _parse_record(value: object) -> tuple[str, AmazonVocalRecord] | None:
    """Ignore malformed records without disclosing their contents."""
    if not isinstance(value, dict):
        return None
    utterance_type = _optional_text(value.get("utteranceType"))
    if utterance_type in {
        "ASR_TIMEOUT",
        "DEVICE_ARBITRATION",
        "NO_EXPRESSED_INTENT",
        "WAKE_WORD_ONLY",
    }:
        return None
    # InvokeRoutineIntent and AddToListIntent need not be linked to a device.
    serial = _first_object(value.get("deviceInfo")).get("deviceSerialNumber")
    timestamp = value.get("timestamp")
    title = value.get("title")
    sub_title = value.get("subTitle")
    if not (
        isinstance(serial, str)
        and serial.strip()
        and isinstance(timestamp, int)
        and not isinstance(timestamp, bool)
        and timestamp >= 0
        and isinstance(title, str)
        and isinstance(sub_title, str)
    ):
        return None
    person = _first_object(value.get("personsInfo"))
    return serial, AmazonVocalRecord(
        timestamp=timestamp,
        history_type=(
            utterance_type or _optional_text(value.get("recordType")) or "Unknown"
        ),
        intent=_optional_text(value.get("intent")) or "Unknown",
        title=title,
        sub_title=sub_title,
        person_first_name=_optional_text(person.get("personFirstName")),
        person_type=_optional_text(person.get("personType")),
    )


class AmazonHistoryHandler:
    """Class to handle Alexa vocal history functionality."""

    def __init__(
        self,
        http_wrapper: AmazonHttpWrapper,
        session_state_data: AmazonSessionStateData,
    ) -> None:
        """Initialize AmazonHistoryHandler class."""
        self._session_state_data = session_state_data
        self._http_wrapper = http_wrapper
        self._csrf_a2z_token: str = ""
        self._csrf_a2z_origin: URL | None = None
        # force initial refresh
        self._csrf_a2z_refresh_time = datetime.now(UTC) - timedelta(days=2)

    async def _vocal_history_json(self) -> dict[str, Any]:
        """Request vocal history data."""
        await self._update_vocal_history_token()

        try:
            refresh_successful, _ = await self._http_wrapper.refresh_data(
                REFRESH_ACCESS_TOKEN
            )
        except KeyError:
            refresh_successful = False
        if not refresh_successful:
            _LOGGER.warning("Access token refresh failed")

        token = self._session_state_data.login_stored_data.get(REFRESH_ACCESS_TOKEN)
        if not _valid_header_value(token):
            raise CannotAuthenticate("Invalid Amazon history access token")
        origin = self._retail_origin()
        if origin != self._csrf_a2z_origin:
            raise CannotRetrieveData("Amazon history origin changed")

        start_time = (
            datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)
            - timedelta(days=7)
        ).timestamp() * 1000
        end_time = datetime.now(UTC).timestamp() * 1000
        query_string = {
            "startTime": int(start_time),
            "endTime": int(end_time),
        }
        url = origin.joinpath(URI_HISTORY_DATA)
        url = url.with_query(query_string)
        _, raw_res = await self._http_wrapper.session_request(
            method=HTTPMethod.POST,
            url=url,
            input_data={"previousRequestToken": None},
            json_data=True,
            extended_headers={
                "Authorization": f"Bearer {token}",
                CSRF_A2Z: self._csrf_a2z_token,
            },
        )
        return await self._http_wrapper.response_to_json(raw_res, "history")

    async def get_vocal_history(self) -> dict[str, AmazonVocalRecord]:
        """Get vocal history."""
        # Give backend the time to update
        await asyncio.sleep(BACKEND_REFRESH_WAIT_SECONDS)

        history_json = await self._vocal_history_json()

        entries = history_json.get("alexaHistoryRecords")
        if not isinstance(entries, list):
            raise CannotRetrieveData("Invalid Amazon history response")
        records: dict[str, AmazonVocalRecord] = {}
        for entry in entries:
            parsed = _parse_record(entry)
            if parsed is None:
                continue
            serial, record = parsed
            # Store only the latest record per serial number.
            if serial not in records or record.timestamp > records[serial].timestamp:
                records[serial] = record
        return records

    def _retail_origin(self) -> URL:
        """Limit history requests to a validated retail origin."""
        return validate_https_url(
            self._session_state_data.retail_site_url,
            allowed_hosts=RETAIL_HOSTS,
            origin_only=True,
        ).origin()

    async def _update_vocal_history_token(self) -> None:
        """Find anti-csrftoken-a2z token."""
        origin = self._retail_origin()
        csrf_token_age = datetime.now(UTC) - self._csrf_a2z_refresh_time
        if (
            origin == self._csrf_a2z_origin
            and _valid_header_value(self._csrf_a2z_token)
            and timedelta(0) <= csrf_token_age < timedelta(hours=12)
        ):
            return

        bs_resp, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=origin.joinpath(URI_HISTORY_FRONTEND),
        )
        response_origin = validate_https_url(
            raw_resp.url, allowed_hosts=RETAIL_HOSTS
        ).origin()
        if response_origin != origin:
            raise CannotRetrieveData("Amazon history origin changed")
        token_meta = bs_resp.find("meta", attrs={"name": "csrf-token"})
        if isinstance(token_meta, Tag):
            token = token_meta.get("content")
            if _valid_header_value(token):
                self._csrf_a2z_token = token
                self._csrf_a2z_origin = origin
                self._csrf_a2z_refresh_time = datetime.now(UTC)
                return
        raise CannotRetrieveData("Cannot find anti-csrftoken-a2z token")
