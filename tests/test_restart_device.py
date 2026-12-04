# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for restarting a device."""

from collections.abc import Callable
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.http import REFRESH_ACCESS_TOKEN, URI_REBOOT
from aioamazondevices.exceptions import (
    CannotAuthenticate,
    CannotConnect,
    CannotRestartDevice,
    CannotRetrieveData,
)
from aioamazondevices.structures import AmazonDevice

from .const import TEST_ACCESS_TOKEN, TEST_DEVICE_TYPE, TEST_SERIAL_1

MARKER = "synthetic-reboot-marker"


@pytest.mark.anyio
async def test_restart_device(
    logged_in: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """The restart request names the device and carries the access token."""
    session_request = mock_json_response({})

    await logged_in.restart_device(make_device(TEST_SERIAL_1))

    assert session_request.await_args is not None
    kwargs = session_request.await_args.kwargs
    assert kwargs["fail_fast"] is True
    assert kwargs["follow_redirects"] is False
    assert kwargs["url"] == logged_in._session_state_data.alexa_website_url.joinpath(
        URI_REBOOT.format(device_type=TEST_DEVICE_TYPE, serial_number=TEST_SERIAL_1)
    )
    assert kwargs["input_data"] == {
        "deviceSerialNumber": TEST_SERIAL_1,
        "deviceType": TEST_DEVICE_TYPE,
    }
    assert kwargs["extended_headers"]["Authorization"] == (
        f"Bearer {TEST_ACCESS_TOKEN}"
    )


@pytest.mark.anyio
async def test_restart_device_fails(
    logged_in: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed restart request is raised as CannotRestartDevice."""
    monkeypatch.setattr(
        logged_in._http_wrapper,
        "session_request",
        AsyncMock(side_effect=CannotRetrieveData(MARKER)),
    )

    with pytest.raises(
        CannotRestartDevice, match=r"^Failed to restart device$"
    ) as caught:
        await logged_in.restart_device(make_device(MARKER))
    assert MARKER not in str(caught.value)
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("device_type", "serial"),
    [
        pytest.param("../other", TEST_SERIAL_1, id="type-path"),
        pytest.param(TEST_DEVICE_TYPE, "../other", id="serial-path"),
        pytest.param(TEST_DEVICE_TYPE, "x%2fy", id="encoded-separator"),
        pytest.param(TEST_DEVICE_TYPE, "x?query", id="query"),
        pytest.param(TEST_DEVICE_TYPE, "x#fragment", id="fragment"),
        pytest.param(TEST_DEVICE_TYPE, "", id="empty"),
        pytest.param(None, TEST_SERIAL_1, id="non-string"),
    ],
)
async def test_restart_rejects_unsafe_path_identifiers(
    logged_in: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    device_type: object,
    serial: str,
) -> None:
    """A reboot identifier must not alter the request path structure."""
    request = AsyncMock()
    monkeypatch.setattr(logged_in._http_wrapper, "session_request", request)
    device = make_device(serial, device_type=cast("str", device_type))
    with pytest.raises(
        CannotRestartDevice, match="Invalid Amazon reboot device identifier"
    ):
        await logged_in.restart_device(device)
    request.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "value",
    [None, 42, "", "x y", "x\r\ny", "x\x7f", "\u00e9"],
)
async def test_restart_rejects_invalid_access_header(
    logged_in: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    value: object,
) -> None:
    """Invalid access values are rejected before the request is sent."""
    logged_in._session_state_data.login_stored_data[REFRESH_ACCESS_TOKEN] = value
    request = AsyncMock()
    monkeypatch.setattr(logged_in._http_wrapper, "session_request", request)
    with pytest.raises(CannotAuthenticate, match="Invalid Amazon reboot access token"):
        await logged_in.restart_device(make_device(TEST_SERIAL_1))
    request.assert_not_awaited()


@pytest.mark.anyio
async def test_restart_without_access_token(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing access data raises an authentication error, not KeyError."""
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    with pytest.raises(CannotAuthenticate, match="Invalid Amazon reboot access token"):
        await api.restart_device(make_device(TEST_SERIAL_1))
    request.assert_not_awaited()


@pytest.mark.anyio
async def test_restart_rejects_wrong_origin(
    logged_in: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A reboot bearer is never submitted to a different service role."""
    monkeypatch.setattr(
        type(logged_in._session_state_data),
        "alexa_website_url",
        property(lambda _: URL("https://www.amazon.com")),
    )
    request = AsyncMock()
    monkeypatch.setattr(logged_in._http_wrapper, "session_request", request)
    with pytest.raises(CannotConnect):
        await logged_in.restart_device(make_device(TEST_SERIAL_1))
    request.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("error_type", [CannotConnect, CannotAuthenticate])
async def test_restart_preserves_transport_and_auth_errors(
    logged_in: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
) -> None:
    """Do not convert transport or authentication failures into reboot errors."""
    monkeypatch.setattr(
        logged_in._http_wrapper,
        "session_request",
        AsyncMock(side_effect=error_type("Request failed")),
    )
    with pytest.raises(error_type):
        await logged_in.restart_device(make_device(TEST_SERIAL_1))
