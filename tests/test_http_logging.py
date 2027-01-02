# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for metadata-only HTTP wrapper logging."""

from http import HTTPMethod, HTTPStatus
from http.cookies import SimpleCookie
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientConnectionError
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.http import CSRF_COOKIE
from aioamazondevices.exceptions import CannotConnect

MARKER = "synthetic-http-marker"


@pytest.mark.anyio
async def test_http_logs_exclude_payloads(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Do not write raw request or response data to the wrapper's logs."""
    url = URL("https://www.amazon.com") / MARKER
    url = url.with_query(secret=MARKER)
    response = MagicMock(status=HTTPStatus.OK, url=url)
    response.cookies = SimpleCookie()
    response.cookies[CSRF_COOKIE] = MARKER
    response.headers = {"Content-Type": MARKER}
    response.read = AsyncMock(return_value=b"{}")
    response.json = AsyncMock(return_value={"unknown": MARKER})
    request = AsyncMock(return_value=response)
    wrapper = api._http_wrapper
    wrapper._csrf_cookie = MARKER
    monkeypatch.setattr(wrapper._session, "request", request)

    _, result = await wrapper.session_request(
        HTTPMethod.POST, url, {"unknown": MARKER}, extended_headers={"X-Test": MARKER}
    )

    assert result is response
    assert await wrapper.response_to_json(result, MARKER) == {"unknown": MARKER}
    assert request.await_args is not None
    assert request.await_args.args == (HTTPMethod.POST, url)
    assert request.await_args.kwargs["data"] == {"unknown": MARKER}
    assert request.await_args.kwargs["headers"][CSRF_COOKIE] == MARKER
    assert "Amazon HTTP response status: 200" in debug_logs.text
    assert "Amazon JSON response parsed" in debug_logs.text
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_http_connection_log_excludes_details(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Log the failure without the URL or exception's free-form text."""
    request = AsyncMock(side_effect=ClientConnectionError(MARKER))
    monkeypatch.setattr(api._http_wrapper._session, "request", request)

    with pytest.raises(CannotConnect):
        await api._http_wrapper.session_request(
            HTTPMethod.GET, URL("https://www.amazon.com") / MARKER
        )

    request.assert_awaited_once()
    assert "Amazon HTTP connection error" in debug_logs.text
    assert MARKER not in debug_logs.text
