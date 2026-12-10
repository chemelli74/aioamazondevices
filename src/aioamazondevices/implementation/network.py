# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Network info module for Amazon devices."""

from http import HTTPMethod
from typing import Any

from yarl import URL

from aioamazondevices.const.http import (
    REFRESH_ACCESS_TOKEN,
    REQUEST_AGENT,
    URI_NETWORK_INFO,
)
from aioamazondevices.exceptions import (
    CannotAuthenticate,
    CannotConnect,
    CannotRetrieveData,
)
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.structures import AmazonNetworkInfo
from aioamazondevices.utils import _LOGGER

# other devices (e.g. Fire TV, speaker groups) get a 403 from the endpoint
NETWORK_INFO_CAPABILITY = "ALEXA_NETWORKING"


class AmazonNetworkHandler:
    """Class to handle device network info."""

    def __init__(
        self,
        http_wrapper: AmazonHttpWrapper,
        session_state_data: AmazonSessionStateData,
    ) -> None:
        """Initialize AmazonNetworkHandler class."""
        self._session_state_data = session_state_data
        self._http_wrapper = http_wrapper
        self._network_info: dict[str, AmazonNetworkInfo] = {}

    @property
    def network_info(self) -> dict[str, AmazonNetworkInfo]:
        """Return the last known network info, keyed by serial number."""
        return self._network_info

    async def update_network_info(
        self, base_devices: dict[str, dict[str, Any]]
    ) -> None:
        """Update network info of the online devices that support it.

        The devices are given as their `api/devices-v2/device` data, keyed by
        serial number, so the info is known before the devices are built.
        """
        # an offline device cannot report it, so it keeps its cached values
        supported = {
            serial_number: base_device
            for serial_number, base_device in base_devices.items()
            if base_device.get("online", True)
            and NETWORK_INFO_CAPABILITY in (base_device.get("capabilities") or [])
        }
        if not supported:
            return

        # CannotAuthenticate is not caught, as a rejected refresh token needs a
        # new login; other failures only skip the optional network info
        try:
            refresh_successful, _ = await self._http_wrapper.refresh_data(
                REFRESH_ACCESS_TOKEN
            )
        except (CannotConnect, CannotRetrieveData, ValueError):
            _LOGGER.warning("Access token refresh failed, network info not updated")
            return
        if not refresh_successful:
            _LOGGER.warning("Access token refresh failed")
        access_token = self._session_state_data.login_stored_data[REFRESH_ACCESS_TOKEN]

        for serial_number, base_device in supported.items():
            url = URL.joinpath(
                self._session_state_data.alexa_website_url,
                URI_NETWORK_INFO.format(
                    device_type=base_device["deviceType"],
                    serial_number=serial_number,
                ),
            )
            # unlike the token refresh, a 403 here is per device (e.g. not
            # supported), so CannotAuthenticate is caught like other failures
            try:
                _, resp = await self._http_wrapper.session_request(
                    method=HTTPMethod.GET,
                    url=url,
                    fail_fast=True,
                    extended_headers={
                        "Authorization": f"Bearer {access_token}",
                        "User-Agent": REQUEST_AGENT["Amazon"],
                    },
                )
                resp_json = await self._http_wrapper.response_to_json(
                    resp, "network info"
                )
            except (CannotAuthenticate, CannotConnect, CannotRetrieveData, ValueError):
                _LOGGER.warning(
                    "Failed to refresh network info for device %s, used cached values.",
                    base_device.get("accountName"),
                )
                continue

            interfaces = resp_json.get("interfaces") or [{}]
            interface = interfaces[0]
            self._network_info[serial_number] = AmazonNetworkInfo(
                # some devices (e.g. Echo Show) report addresses with a prefix
                ip_addresses=[
                    address["ip"].partition("/")[0]
                    for address in interface.get("addresses") or []
                    if address.get("ip")
                ],
                mac_address=interface.get("macAddress"),
                connection_type=interface.get("type"),
            )
