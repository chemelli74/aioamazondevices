# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the device network info handler."""

from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock

import pytest

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.exceptions import (
    CannotAuthenticate,
    CannotConnect,
    CannotRetrieveData,
)
from aioamazondevices.implementation.network import NETWORK_INFO_CAPABILITY
from aioamazondevices.structures import AmazonNetworkInfo

from .const import TEST_ACCESS_TOKEN, TEST_DEVICE_TYPE, TEST_SERIAL_1, TEST_SERIAL_2

TEST_IP_ADDRESS = "192.0.2.10"
TEST_MAC_ADDRESS = "00:11:22:33:44:55"

# trimmed from a real v1/alexa/networking/info response, addresses replaced
NETWORK_INFO = {
    "interfaces": [
        {
            "addresses": [
                {
                    "assignmentType": "DYNAMIC",
                    "dhcpServer": "192.0.2.1",
                    "dnsServers": ["192.0.2.1"],
                    "gateway": "192.0.2.1",
                    "ip": TEST_IP_ADDRESS,
                }
            ],
            "captivePortal": "NOT_DETECTED",
            "macAddress": TEST_MAC_ADDRESS,
            "metering": "NOT_METERED",
            "name": "wlan0",
            "type": "WIFI",
        }
    ]
}


def _base_device(
    *, online: bool = True, capabilities: list[str] | None = None
) -> dict[str, Any]:
    """Build the `api/devices-v2/device` fields the handler reads."""
    return {
        "accountName": "Echo",
        "capabilities": [NETWORK_INFO_CAPABILITY]
        if capabilities is None
        else capabilities,
        "deviceType": TEST_DEVICE_TYPE,
        "online": online,
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response", "expected"),
    [
        pytest.param(
            NETWORK_INFO,
            AmazonNetworkInfo([TEST_IP_ADDRESS], TEST_MAC_ADDRESS, "WIFI"),
            id="full",
        ),
        pytest.param({}, AmazonNetworkInfo([], None, None), id="no-interfaces"),
        pytest.param(
            {"interfaces": [{"macAddress": TEST_MAC_ADDRESS, "type": "WIFI"}]},
            AmazonNetworkInfo([], TEST_MAC_ADDRESS, "WIFI"),
            id="no-addresses",
        ),
        pytest.param(
            {
                "interfaces": [
                    {
                        "addresses": [
                            {"ip": "fe80::1/64"},
                            {"ip": "fd00::1/64"},
                            {"ip": f"{TEST_IP_ADDRESS}/24"},
                            {"assignmentType": "DYNAMIC"},
                        ],
                        "macAddress": TEST_MAC_ADDRESS,
                        "type": "WIFI",
                    }
                ]
            },
            AmazonNetworkInfo(
                ["fe80::1", "fd00::1", TEST_IP_ADDRESS], TEST_MAC_ADDRESS, "WIFI"
            ),
            id="multiple-addresses-with-prefix",
        ),
    ],
)
async def test_update_network_info_sets_info(
    logged_in: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    response: dict[str, Any],
    expected: AmazonNetworkInfo,
) -> None:
    """The first interface gives all IP addresses, the MAC address and the type."""
    mock_json_response(response)
    handler = logged_in._network_handler

    await handler.update_network_info({TEST_SERIAL_1: _base_device()})

    assert handler.network_info == {TEST_SERIAL_1: expected}


@pytest.mark.anyio
async def test_update_network_info_request(
    logged_in: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """The request uses the access token and does not retry."""
    session_request = mock_json_response(NETWORK_INFO)

    await logged_in._network_handler.update_network_info(
        {TEST_SERIAL_1: _base_device()}
    )

    session_request.assert_awaited_once()
    assert session_request.await_args is not None
    kwargs = session_request.await_args.kwargs
    assert kwargs["url"].path == (
        f"/v1/alexa/networking/info/{TEST_DEVICE_TYPE}/{TEST_SERIAL_1}"
    )
    assert kwargs["fail_fast"] is True
    assert kwargs["extended_headers"]["Authorization"] == f"Bearer {TEST_ACCESS_TOKEN}"


@pytest.mark.anyio
async def test_update_network_info_failed_token_refresh(
    logged_in: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failed token refresh is logged, and the stored token is still used."""
    session_request = mock_json_response(NETWORK_INFO)
    monkeypatch.setattr(
        logged_in._http_wrapper, "refresh_data", AsyncMock(return_value=(False, {}))
    )

    await logged_in._network_handler.update_network_info(
        {TEST_SERIAL_1: _base_device()}
    )

    assert "Access token refresh failed" in caplog.text
    assert session_request.await_args is not None
    assert session_request.await_args.kwargs["extended_headers"]["Authorization"] == (
        f"Bearer {TEST_ACCESS_TOKEN}"
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "base_device",
    [
        pytest.param(_base_device(capabilities=[]), id="no-capability"),
        pytest.param(_base_device(online=False), id="offline"),
    ],
)
async def test_update_network_info_skips_unsupported_devices(
    logged_in: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
    base_device: dict[str, Any],
) -> None:
    """Unsupported devices are not requested, and the token is not refreshed."""
    session_request = mock_json_response(NETWORK_INFO)
    refresh_data = AsyncMock(return_value=(True, {}))
    monkeypatch.setattr(logged_in._http_wrapper, "refresh_data", refresh_data)

    await logged_in._network_handler.update_network_info({TEST_SERIAL_1: base_device})

    session_request.assert_not_awaited()
    refresh_data.assert_not_awaited()
    assert logged_in._network_handler.network_info == {}


@pytest.mark.anyio
@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(
            ("session_request", CannotRetrieveData("boom")), id="request-failed"
        ),
        pytest.param(("session_request", CannotConnect("boom")), id="request-timeout"),
        pytest.param(
            ("session_request", CannotAuthenticate("Forbidden")), id="request-403"
        ),
        pytest.param(
            ("response_to_json", ValueError("Response not in JSON format")),
            id="malformed-response",
        ),
        pytest.param(
            ("refresh_data", CannotConnect("boom")), id="token-refresh-timeout"
        ),
        pytest.param(
            ("refresh_data", CannotRetrieveData("boom")), id="token-refresh-failed"
        ),
        pytest.param(
            ("refresh_data", ValueError("Response with corrupted JSON format")),
            id="token-refresh-malformed",
        ),
    ],
)
async def test_update_network_info_keeps_cached_values(
    logged_in: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
    failure: tuple[str, Exception],
) -> None:
    """A failure keeps the device's previous values instead of raising."""
    mock_json_response(NETWORK_INFO)
    handler = logged_in._network_handler
    await handler.update_network_info({TEST_SERIAL_1: _base_device()})

    method, error = failure
    monkeypatch.setattr(logged_in._http_wrapper, method, AsyncMock(side_effect=error))
    await handler.update_network_info({TEST_SERIAL_1: _base_device()})

    assert handler.network_info[TEST_SERIAL_1].ip_addresses == [TEST_IP_ADDRESS]


@pytest.mark.anyio
async def test_update_network_info_failed_request_continues(
    logged_in: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """A device whose request fails does not stop the next device being updated."""
    session_request = mock_json_response(NETWORK_INFO)
    session_request.side_effect = [
        CannotAuthenticate("Forbidden"),
        session_request.return_value,
    ]
    handler = logged_in._network_handler

    await handler.update_network_info(
        {TEST_SERIAL_1: _base_device(), TEST_SERIAL_2: _base_device()}
    )

    assert list(handler.network_info) == [TEST_SERIAL_2]


@pytest.mark.anyio
async def test_update_network_info_token_refresh_auth_error_raises(
    logged_in: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A rejected refresh token still raises, as it needs a new login."""
    monkeypatch.setattr(
        logged_in._http_wrapper,
        "refresh_data",
        AsyncMock(side_effect=CannotAuthenticate("Unauthorized")),
    )

    with pytest.raises(CannotAuthenticate):
        await logged_in._network_handler.update_network_info(
            {TEST_SERIAL_1: _base_device()}
        )
