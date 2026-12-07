# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Network info module for Amazon devices."""

from dataclasses import dataclass
from http import HTTPMethod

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
from aioamazondevices.structures import AmazonDevice
from aioamazondevices.utils import _LOGGER

# other devices (e.g. Fire TV, speaker groups) get a 403 from the endpoint
NETWORK_INFO_CAPABILITY = "ALEXA_NETWORKING"


@dataclass
class AmazonNetworkInfo:
    """Network info of a device."""

    ip_address: str | None
    mac_address: str | None
    connection_type: str | None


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

    async def update_network_info(self, devices: list[AmazonDevice]) -> None:
        """Update network info of the online devices that support it."""
        # an offline device cannot report it, so it keeps its cached values
        supported = [
            device
            for device in devices
            if device.online and NETWORK_INFO_CAPABILITY in device.capabilities
        ]
        if not supported:
            return

        try:
            refresh_successful, _ = await self._http_wrapper.refresh_data(
                REFRESH_ACCESS_TOKEN
            )
        except (CannotConnect, CannotRetrieveData, ValueError):
            # network info is optional, so a failure must not abort the refresh;
            # CannotAuthenticate still propagates, as it needs a new login
            _LOGGER.warning("Access token refresh failed, network info not updated")
            return
        if not refresh_successful:
            _LOGGER.warning("Access token refresh failed")
        access_token = self._session_state_data.login_stored_data[REFRESH_ACCESS_TOKEN]

        for device in supported:
            url = URL.joinpath(
                self._session_state_data.alexa_website_url,
                URI_NETWORK_INFO.format(
                    device_type=device.device_type,
                    serial_number=device.serial_number,
                ),
            )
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
            # a 403 here is per device (e.g. unsupported or offline), not a
            # session failure, which the device list request already surfaces
            except (CannotAuthenticate, CannotConnect, CannotRetrieveData, ValueError):
                _LOGGER.warning(
                    "Failed to refresh network info for device %s, used cached values.",
                    device.account_name,
                )
                continue

            interfaces = resp_json.get("interfaces") or [{}]
            interface = interfaces[0]
            addresses = interface.get("addresses") or [{}]
            self._network_info[device.serial_number] = AmazonNetworkInfo(
                ip_address=addresses[0].get("ip"),
                mac_address=interface.get("macAddress"),
                connection_type=interface.get("type"),
            )

    def apply_network_info(self, devices: dict[str, AmazonDevice]) -> None:
        """Set the cached network info on the devices."""
        for serial_number, info in self._network_info.items():
            if device := devices.get(serial_number):
                device.ip_address = info.ip_address
                device.mac_address = info.mac_address
                device.connection_type = info.connection_type
