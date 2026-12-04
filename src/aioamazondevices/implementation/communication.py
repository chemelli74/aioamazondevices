# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Communication module for Amazon devices."""

import re
from http import HTTPMethod

from yarl import URL

from aioamazondevices.const.devices import (
    ENDPOINT_ONLY_DEVICES,
    SPEAKER_GROUP_FAMILY,
)
from aioamazondevices.const.http import COMM_SITE, REQUEST_AGENT, URI_COMM_PREFERENCES
from aioamazondevices.exceptions import CannotRetrieveData, InvalidInputError
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.security import COMMUNICATION_HOSTS, validate_https_url
from aioamazondevices.structures import AmazonDevice, AmazonDropInStatus
from aioamazondevices.utils import _LOGGER


def _path_identifier(value: object) -> bool:
    """Accept only the observed device identifier alphabet in path segments."""
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]+", value) is not None


def _device_path(device: AmazonDevice) -> str:
    """Validate device identifiers before inserting them into a request path."""
    if not (
        _path_identifier(device.device_type) and _path_identifier(device.serial_number)
    ):
        raise InvalidInputError("Invalid Amazon communication device identifier")
    return URI_COMM_PREFERENCES.format(
        device_type=device.device_type, serial_number=device.serial_number
    )


def _boolean_state(state: object) -> str:
    """Avoid treating arbitrary truthy values as an enable command."""
    if not isinstance(state, bool):
        raise InvalidInputError("Invalid Amazon communication state")
    return "ON" if state else "OFF"


def _dropin_state(state: object) -> str:
    """Accept only the public drop-in enum."""
    if not isinstance(state, AmazonDropInStatus):
        raise InvalidInputError("Invalid Amazon drop-in state")
    return state.value


class AlexaCommunicationsHandler:
    """Class to handle Alexa communications."""

    def __init__(
        self,
        http_wrapper: AmazonHttpWrapper,
        session_state_data: AmazonSessionStateData,
    ) -> None:
        """Initialize AlexaCommunicationsHandler class."""
        self._session_state_data = session_state_data
        self._http_wrapper = http_wrapper
        self._communication_site = URL(COMM_SITE)
        self._communication_preferences: dict[str, dict[str, str]] = {}

    def _communication_origin(self) -> URL:
        """Restrict requests to the communications service role."""
        return validate_https_url(
            self._communication_site,
            allowed_hosts=COMMUNICATION_HOSTS,
            origin_only=True,
        )

    async def _set_communications_state(
        self, preference: str, device: AmazonDevice, state: str
    ) -> None:
        payload = {"state": state}
        url = self._communication_origin().joinpath(_device_path(device), preference)
        await self._http_wrapper.session_request(
            method=HTTPMethod.PATCH,
            url=url,
            input_data=payload,
            json_data=True,
            fail_fast=True,
            follow_redirects=False,
            extended_headers={"User-Agent": REQUEST_AGENT["Amazon"]},
        )

    async def set_communication_status(self, device: AmazonDevice, state: bool) -> None:
        """Enable / disable communications for device."""
        await self._set_communications_state(
            "communications", device, _boolean_state(state)
        )

    async def set_announcement_status(self, device: AmazonDevice, state: bool) -> None:
        """Enable / disable announcements for device."""
        await self._set_communications_state(
            "announcements", device, _boolean_state(state)
        )

    async def set_dropin_status(
        self, device: AmazonDevice, state: AmazonDropInStatus
    ) -> None:
        """Set allowed dropin state for device."""
        await self._set_communications_state("dropin", device, _dropin_state(state))

    async def get_communication_preferences(
        self, devices: list[AmazonDevice]
    ) -> dict[str, dict[str, str]]:
        """Get communication preferences for a device."""
        for device in devices:
            try:
                path = _device_path(device)
            except InvalidInputError:
                _LOGGER.warning("Skipping invalid communication device identifier")
                continue
            if (
                device.device_family == SPEAKER_GROUP_FAMILY
                or device.device_type in ENDPOINT_ONLY_DEVICES
            ):
                # avoid unnecessary call for devices that don't support communications
                continue

            query_string = {
                "devicePreferences": [
                    "communications",
                    "dropin",
                    "announcements",
                ]
            }
            url = self._communication_origin().joinpath(path)
            url = url.with_query(query_string)
            try:
                _, resp = await self._http_wrapper.session_request(
                    method=HTTPMethod.GET,
                    url=url,
                    fail_fast=True,
                    extended_headers={"User-Agent": REQUEST_AGENT["Amazon"]},
                )
                resp_json = await self._http_wrapper.response_to_json(
                    resp, "devicesTypes(preferences)"
                )
            except (CannotRetrieveData, ValueError):
                _LOGGER.warning(
                    "Failed to refresh communications settings; using cache"
                )
                continue

            entries = resp_json.get("devicePermissionsPreferences")
            if not isinstance(entries, list):
                _LOGGER.warning("Invalid communications settings response; using cache")
                continue

            device_communication_preferences: dict[str, str] = {}
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                preference = entry.get("devicePreference")
                state = entry.get("state")
                if (
                    entry.get("allowed") is True
                    and isinstance(preference, str)
                    and preference in query_string["devicePreferences"]
                    and isinstance(state, str)
                    and state.strip()
                ):
                    device_communication_preferences[preference] = state

            self._communication_preferences[device.serial_number] = (
                device_communication_preferences
            )

        return self._communication_preferences
