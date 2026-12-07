# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Module to handle Alexa vocal history setting."""

import asyncio
from datetime import UTC, datetime, timedelta
from http import HTTPMethod
from typing import Any

from bs4 import Tag
from yarl import URL

from aioamazondevices.const.http import (
    CSRF_A2Z,
    REFRESH_ACCESS_TOKEN,
    URI_HISTORY_DATA,
    URI_HISTORY_FRONTEND,
)
from aioamazondevices.exceptions import CannotConnect, CannotRetrieveData
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.structures import AmazonVocalRecord
from aioamazondevices.utils import _LOGGER

BACKEND_REFRESH_WAIT_SECONDS = 2
# Amazon may return the newest record before it is complete (no title nor
# subTitle yet), so it is fetched again after each of these waits
INCOMPLETE_RECORD_RETRY_WAIT_SECONDS = (2, 3, 5)
# Only records this recent are retried, so older empty ones cause no delay
INCOMPLETE_RECORD_MAX_AGE = timedelta(minutes=2)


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
        # force initial refresh
        self._csrf_a2z_refresh_time = datetime.now(UTC) - timedelta(days=2)

    async def _vocal_history_json(self) -> dict[str, Any]:
        """Request vocal history data."""
        await self._update_vocal_history_token()

        refresh_successful, _ = await self._http_wrapper.refresh_data(
            REFRESH_ACCESS_TOKEN
        )
        if not refresh_successful:
            _LOGGER.warning("Access token refresh failed")

        access_token = self._session_state_data.login_stored_data[REFRESH_ACCESS_TOKEN]

        start_time = (
            datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)
            - timedelta(days=7)
        ).timestamp() * 1000
        end_time = datetime.now(UTC).timestamp() * 1000
        query_string = {
            "startTime": int(start_time),
            "endTime": int(end_time),
        }
        url = URL.joinpath(self._session_state_data.retail_site_url, URI_HISTORY_DATA)
        url = url.with_query(query_string)
        _, raw_res = await self._http_wrapper.session_request(
            method=HTTPMethod.POST,
            url=url,
            input_data={"previousRequestToken": None},
            json_data=True,
            extended_headers={
                "Authorization": f"Bearer {access_token}",
                CSRF_A2Z: self._csrf_a2z_token,
            },
        )
        history = await self._http_wrapper.response_to_json(raw_res, "history")
        _LOGGER.debug("Vocal history data: %s", history)
        return history

    async def get_vocal_history(self) -> dict[str, AmazonVocalRecord]:
        """Get vocal history."""
        # Give backend the time to update
        await asyncio.sleep(BACKEND_REFRESH_WAIT_SECONDS)

        records = self._parse_vocal_history(await self._vocal_history_json())
        for wait in INCOMPLETE_RECORD_RETRY_WAIT_SECONDS:
            incomplete = _recent_incomplete_serials(records)
            if not incomplete:
                break
            _LOGGER.debug(
                "Latest vocal record still incomplete for %s, retrying in %s s",
                incomplete,
                wait,
            )
            await asyncio.sleep(wait)
            try:
                history_json = await self._vocal_history_json()
            except (CannotConnect, CannotRetrieveData) as err:
                # Keep what the earlier read returned rather than losing it
                _LOGGER.warning("Vocal history retry failed: %s", err)
                break
            records = self._parse_vocal_history(history_json)

        return records

    def _parse_vocal_history(
        self, history_json: dict[str, Any]
    ) -> dict[str, AmazonVocalRecord]:
        """Return the latest vocal record of each device."""
        records: dict[str, AmazonVocalRecord] = {}
        for record in history_json["alexaHistoryRecords"]:
            _LOGGER.debug("Processing vocal history record: %s", record)
            utterance_type = record.get("utteranceType")
            device_info = record.get("deviceInfo")
            if (
                utterance_type
                in [
                    "ASR_TIMEOUT",
                    "DEVICE_ARBITRATION",
                    "NO_EXPRESSED_INTENT",
                    "WAKE_WORD_ONLY",
                ]
                # InvokeRoutineIntent, AddToListIntent are not linked to a device
                or device_info is None
            ):
                continue

            if isinstance(device_info, list):
                device_info = device_info[0] if device_info else None
            if not isinstance(device_info, dict):
                continue
            serial = device_info["deviceSerialNumber"]
            timestamp = record["timestamp"]
            person_info = record.get("personsInfo")
            if isinstance(person_info, list):
                person_info = person_info[0] if person_info else None
            if not isinstance(person_info, dict):
                person_info = {}
            new_record = AmazonVocalRecord(
                timestamp=timestamp,
                history_type=utterance_type or record.get("recordType") or "Unknown",
                intent=record.get("intent") or "Unknown",
                title=record["title"],
                sub_title=record["subTitle"],
                person_first_name=person_info.get("personFirstName"),
                person_type=person_info.get("personType"),
            )
            # Store only the latest record per serial number
            if serial not in records or timestamp > records[serial].timestamp:
                records[serial] = new_record

        return records

    async def _update_vocal_history_token(self) -> None:
        """Find anti-csrftoken-a2z token."""
        csrf_token_age = datetime.now(UTC) - self._csrf_a2z_refresh_time
        if csrf_token_age < timedelta(hours=12):
            return

        bs_resp, _ = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=URL.joinpath(
                self._session_state_data.retail_site_url, URI_HISTORY_FRONTEND
            ),
        )
        token_meta = bs_resp.find("meta", attrs={"name": "csrf-token"})
        if isinstance(token_meta, Tag):
            token = token_meta.get("content")
            if token:
                self._csrf_a2z_token = str(token)
                self._csrf_a2z_refresh_time = datetime.now(UTC)
                return
        raise CannotRetrieveData("Cannot find anti-csrftoken-a2z token")


def _recent_incomplete_serials(records: dict[str, AmazonVocalRecord]) -> list[str]:
    """Return the devices whose latest record is recent but still incomplete."""
    min_timestamp = (datetime.now(UTC) - INCOMPLETE_RECORD_MAX_AGE).timestamp() * 1000
    return [
        serial
        for serial, record in records.items()
        if not record.title
        and not record.sub_title
        and record.timestamp >= min_timestamp
    ]
