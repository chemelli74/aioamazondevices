# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Security regression tests for the HTTP transport."""

import json
from http import HTTPMethod, HTTPStatus
from http.cookies import SimpleCookie
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientConnectionError, ClientPayloadError, ContentTypeError
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.exceptions import (
    CannotAuthenticate,
    CannotConnect,
    CannotRetrieveData,
)
from aioamazondevices.http_wrapper import AmazonSessionStateData

MARKER = "synthetic-marker"
MAX_REDIRECT_REQUESTS = 11
RETAIL = URL("https://www.amazon.com/ap/signin")
OTHER_RETAIL = URL("https://www.amazon.de/ap/signin")
ALEXA = URL("https://alexa.amazon.com/api/devices")


def _response(
    url: URL,
    status: int = HTTPStatus.OK,
    *,
    location: str | None = None,
    body: bytes = b"{}",
) -> MagicMock:
    response = MagicMock()
    response.url = url
    response.status = status
    response.headers = {"Location": location} if location is not None else {}
    response.cookies = SimpleCookie()
    response.read = AsyncMock(return_value=body)
    return response


@pytest.mark.parametrize(
    "site",
    [
        "http://www.amazon.com",
        "https://example.invalid",
        "https://www.amazon.com/path",
        "https://www.amazon.com?x=1",
        "https://www.amazon.com:444",
        "https://user@www.amazon.com",
        "https://www.amazon.co.il",
        "https://www.amazon.ir",
    ],
)
def test_invalid_stored_site(site: str) -> None:
    """Reject invalid saved sites before using them to construct other hosts."""
    with pytest.raises(CannotConnect):
        AmazonSessionStateData(site, "test@example.invalid", MARKER)


def test_release_password_reference() -> None:
    """Clearing the password preserves other session state."""
    state = AmazonSessionStateData(
        "https://www.amazon.com", "test@example.invalid", MARKER
    )
    state.clear_login_password()
    assert state.login_password == ""
    assert state.login_email == "test@example.invalid"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "url",
    ["http://www.amazon.com", "https://example.invalid", "https://www.amazon.com:444"],
)
async def test_untrusted_initial_url(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    """Reject the destination before any network request."""
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper._session, "request", request)
    with pytest.raises(CannotConnect):
        await api._http_wrapper.session_request(
            HTTPMethod.POST, URL(url), {"password": MARKER}
        )
    request.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "location",
    [
        None,
        "https://example.invalid/",
        "http://www.amazon.com/",
        "https://www.amazon.com:444/",
        "https://[invalid",
        str(ALEXA),
    ],
)
async def test_reject_redirect_before_request(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, location: str | None
) -> None:
    """Do not follow invalid targets, including a change of destination role."""
    first = _response(RETAIL, HTTPStatus.FOUND, location=location)
    request = AsyncMock(return_value=first)
    monkeypatch.setattr(api._http_wrapper._session, "request", request)
    with pytest.raises(CannotConnect):
        await api._http_wrapper.session_request(
            HTTPMethod.POST, RETAIL, {"password": MARKER}
        )
    assert request.await_count == 1
    assert request.await_args is not None
    assert request.await_args.kwargs["allow_redirects"] is False
    first.release.assert_called_once()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "status", [HTTPStatus.TEMPORARY_REDIRECT, HTTPStatus.PERMANENT_REDIRECT]
)
async def test_no_cross_origin_body_replay(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    """Reject cross-region redirects that would replay a request body."""
    first = _response(RETAIL, status, location=str(OTHER_RETAIL))
    request = AsyncMock(return_value=first)
    monkeypatch.setattr(api._http_wrapper._session, "request", request)
    with pytest.raises(CannotConnect):
        await api._http_wrapper.session_request(
            HTTPMethod.POST, RETAIL, {"password": MARKER}
        )
    assert request.await_count == 1
    first.release.assert_called_once()


@pytest.mark.anyio
async def test_cross_region_post_redirect_becomes_get(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Allow a retail region change only when no body or custom headers follow."""
    first = _response(RETAIL, HTTPStatus.FOUND, location=str(OTHER_RETAIL))
    last = _response(OTHER_RETAIL)
    request = AsyncMock(side_effect=[first, last])
    wrapper = api._http_wrapper
    wrapper._csrf_cookie = MARKER
    wrapper._csrf_origin = RETAIL.origin()
    monkeypatch.setattr(wrapper._session, "request", request)
    await wrapper.session_request(
        HTTPMethod.POST, RETAIL, {"password": MARKER}, json_data=True
    )
    initial, follow = request.await_args_list
    assert initial.args == (HTTPMethod.POST, RETAIL)
    assert initial.kwargs["headers"]["csrf"] == MARKER
    assert follow.args == (HTTPMethod.GET, OTHER_RETAIL)
    assert follow.kwargs["data"] is None
    assert "csrf" not in follow.kwargs["headers"]
    assert "Content-Type" not in follow.kwargs["headers"]
    first.release.assert_called_once()
    last.release.assert_not_called()


@pytest.mark.anyio
async def test_cross_origin_custom_headers_rejected(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Do not forward authorization or other custom headers across origins."""
    first = _response(RETAIL, HTTPStatus.FOUND, location=str(OTHER_RETAIL))
    request = AsyncMock(return_value=first)
    monkeypatch.setattr(api._http_wrapper._session, "request", request)
    with pytest.raises(CannotConnect):
        await api._http_wrapper.session_request(
            HTTPMethod.GET, RETAIL, extended_headers={"Authorization": MARKER}
        )
    assert request.await_count == 1


@pytest.mark.anyio
@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
async def test_same_origin_redirect(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    """Preserve same-origin redirect method semantics."""
    target = RETAIL.join(URL("/ap/maplanding"))
    first = _response(RETAIL, status, location="/ap/maplanding")
    last = _response(target)
    request = AsyncMock(side_effect=[first, last])
    monkeypatch.setattr(api._http_wrapper._session, "request", request)
    data = {"password": MARKER}
    await api._http_wrapper.session_request(HTTPMethod.POST, RETAIL, data)
    follow = request.await_args_list[1]
    if status in {301, 302, 303}:
        assert follow.args == (HTTPMethod.GET, target)
        assert follow.kwargs["data"] is None
    else:
        assert follow.args == (HTTPMethod.POST, target)
        assert follow.kwargs["data"] == data
    first.release.assert_called_once()
    last.release.assert_not_called()


@pytest.mark.anyio
async def test_redirect_limit(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bound redirect loops and release every intermediate response."""
    responses = [
        _response(RETAIL, 302, location="/ap/signin")
        for _ in range(MAX_REDIRECT_REQUESTS)
    ]
    request = AsyncMock(side_effect=responses)
    monkeypatch.setattr(api._http_wrapper._session, "request", request)
    with pytest.raises(CannotConnect, match="Too many Amazon redirects"):
        await api._http_wrapper.session_request(HTTPMethod.GET, RETAIL)
    assert request.await_count == MAX_REDIRECT_REQUESTS
    for response in responses:
        response.release.assert_called_once()


@pytest.mark.anyio
async def test_no_csrf_header_for_other_origin(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bind a captured CSRF header to its original HTTPS origin."""
    first = _response(RETAIL)
    first.cookies["csrf"] = MARKER
    last = _response(ALEXA)
    request = AsyncMock(side_effect=[first, last])
    wrapper = api._http_wrapper
    monkeypatch.setattr(wrapper._session, "request", request)
    await wrapper.session_request(HTTPMethod.GET, RETAIL)
    await wrapper.session_request(HTTPMethod.GET, ALEXA)
    assert "csrf" not in request.await_args_list[1].kwargs["headers"]
    await wrapper.clear_csrf_cookie()
    assert wrapper._csrf_origin is None
    assert wrapper._csrf_cookie is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    "domain",
    [
        "https://example.invalid",
        "https://.com",
        "https://amazon.de",
        "http://amazon.com",
        "https://amazon.com/path",
        "https://amazon.com:444",
    ],
)
async def test_invalid_cookie_scope(api: AmazonEchoApi, domain: str) -> None:
    """Reject invalid and unrelated marketplace cookie domains."""
    with pytest.raises(CannotConnect):
        await api._http_wrapper.set_cookies({"session-token": MARKER}, URL(domain))
    assert len(api._http_wrapper._session.cookie_jar) == 0


@pytest.mark.anyio
async def test_secure_cookie(api: AmazonEchoApi) -> None:
    """Cookies set by the wrapper must not be sent over plain HTTP."""
    wrapper = api._http_wrapper
    await wrapper.set_cookies({"session-token": MARKER}, URL("https://.amazon.com"))
    jar = wrapper._session.cookie_jar
    assert jar.filter_cookies(RETAIL)["session-token"].value == MARKER
    assert "session-token" not in jar.filter_cookies(URL("http://www.amazon.com"))


@pytest.mark.anyio
async def test_website_cookies_not_mutated(api: AmazonEchoApi) -> None:
    """Preparing cookies does not mutate the caller's stored dictionary."""
    state = api._session_state_data
    state.login_stored_data = {
        "website_cookies": {"name": "value"},
        "store_authentication_cookie": {"cookie": MARKER},
    }
    cookies = api._http_wrapper._load_website_cookies("en-US")
    assert cookies["session-token"] == MARKER
    assert state.login_stored_data["website_cookies"] == {"name": "value"}


@pytest.mark.anyio
async def test_diagnostics_and_logs_exclude_payload(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Keep raw inputs, URL paths, response data and cookies out of diagnostics."""
    url = RETAIL / MARKER
    url = url.with_query(secret=MARKER)
    response = _response(url, body=b'{"unknown":"synthetic-marker"}')
    response.cookies["csrf"] = MARKER
    response.headers["Content-Type"] = MARKER
    response.json = AsyncMock(return_value={"unknown": MARKER})
    wrapper = api._http_wrapper
    request = AsyncMock(return_value=response)
    callback = AsyncMock()
    monkeypatch.setattr(wrapper._session, "request", request)
    monkeypatch.setattr(wrapper._save_data, "callback", callback)
    _, result = await wrapper.session_request(
        HTTPMethod.POST, url, {"unknown": MARKER}, extended_headers={"X-Custom": MARKER}
    )
    assert result is response
    assert await wrapper.response_to_json(result, MARKER) == {"unknown": MARKER}
    assert MARKER not in debug_logs.text
    assert callback.await_args is not None
    _, data, target, content_type = callback.await_args.args
    assert json.loads(data) == {"status": 200}
    assert target == str(RETAIL.origin())
    assert content_type == "application/json"


@pytest.mark.anyio
async def test_retry_releases_all_responses(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Release retryable responses before the next attempt."""
    responses = [_response(RETAIL, 503), _response(RETAIL, 429), _response(RETAIL)]
    request = AsyncMock(side_effect=responses)
    monkeypatch.setattr(api._http_wrapper._session, "request", request)
    monkeypatch.setattr("aioamazondevices.http_wrapper.asyncio.sleep", AsyncMock())
    await api._http_wrapper.session_request(HTTPMethod.GET, RETAIL)
    for response in responses[:-1]:
        response.release.assert_called_once()
    responses[-1].release.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "error"),
    [(401, CannotAuthenticate), (418, CannotRetrieveData), (599, CannotRetrieveData)],
)
async def test_error_responses_released(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    error: type[Exception],
) -> None:
    """Release rejected responses and handle unknown numeric status codes."""
    response = _response(RETAIL, status)
    monkeypatch.setattr(
        api._http_wrapper._session, "request", AsyncMock(return_value=response)
    )
    with pytest.raises(error):
        await api._http_wrapper.session_request(HTTPMethod.GET, RETAIL)
    response.release.assert_called_once()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "error",
    [TimeoutError(MARKER), ClientConnectionError(MARKER), ClientPayloadError(MARKER)],
)
async def test_transport_failure_safe(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    debug_logs: pytest.LogCaptureFixture,
    error: Exception,
) -> None:
    """Connection and read errors expose no untrusted exception message."""
    response = _response(RETAIL)
    response.read.side_effect = error
    monkeypatch.setattr(
        api._http_wrapper._session, "request", AsyncMock(return_value=response)
    )
    with pytest.raises(CannotConnect) as caught:
        await api._http_wrapper.session_request(HTTPMethod.GET, RETAIL)
    assert MARKER not in str(caught.value)
    assert caught.value.__context__ is None
    assert MARKER not in debug_logs.text
    response.release.assert_called_once()


@pytest.mark.anyio
async def test_request_connection_failure(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An exception during request creation is translated safely."""
    monkeypatch.setattr(
        api._http_wrapper._session,
        "request",
        AsyncMock(side_effect=ClientConnectionError(MARKER)),
    )
    with pytest.raises(CannotConnect) as caught:
        await api._http_wrapper.session_request(HTTPMethod.GET, RETAIL)
    assert MARKER not in str(caught.value)


@pytest.mark.anyio
async def test_json_scalar_rejected(api: AmazonEchoApi) -> None:
    """Nonempty scalar JSON cannot be returned as a dictionary."""
    response = _response(RETAIL)
    response.json = AsyncMock(return_value=MARKER)
    with pytest.raises(ValueError, match="Expected JSON object or array"):
        await api._http_wrapper.response_to_json(response, "")


@pytest.mark.anyio
async def test_alexa_login_redirect_requests_reauthentication(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An expired Alexa session is reported without forwarding its request."""
    first = _response(ALEXA, 302, location=str(RETAIL))
    request = AsyncMock(return_value=first)
    monkeypatch.setattr(api._http_wrapper._session, "request", request)
    with pytest.raises(CannotAuthenticate):
        await api._http_wrapper.session_request(HTTPMethod.GET, ALEXA)
    assert request.await_count == 1
    first.release.assert_called_once()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "header",
    ["Host", "Cookie", "Proxy-Authorization", "Content-Length", "Transfer-Encoding"],
)
async def test_reject_unsafe_headers(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, header: str
) -> None:
    """Reject overrides that can bypass the intended transport destination."""
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper._session, "request", request)
    with pytest.raises(CannotConnect):
        await api._http_wrapper.session_request(
            HTTPMethod.GET, RETAIL, extended_headers={header: MARKER}
        )
    request.assert_not_awaited()


@pytest.mark.anyio
async def test_reject_invalid_method(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Do not pass an arbitrary method string into the HTTP client."""
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper._session, "request", request)
    with pytest.raises(CannotConnect):
        await api._http_wrapper.session_request(MARKER, RETAIL)
    request.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("header", ["X-Private", "Authorization"])
async def test_reject_cross_region_session_headers(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, header: str
) -> None:
    """Prevent a session-level confidential header from crossing origins."""
    first = _response(RETAIL, 302, location=str(OTHER_RETAIL))
    request = AsyncMock(return_value=first)
    wrapper = api._http_wrapper
    wrapper._session.headers[header] = MARKER
    monkeypatch.setattr(wrapper._session, "request", request)
    with pytest.raises(CannotConnect):
        await wrapper.session_request(HTTPMethod.GET, RETAIL)
    assert request.await_count == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    "stored",
    [{"website_cookies": {}}, {"store_authentication_cookie": {"cookie": MARKER}}],
)
async def test_invalid_stored_cookies(
    api: AmazonEchoApi, stored: dict[str, object]
) -> None:
    """Malformed persisted cookie data is not used for a request."""
    api._session_state_data.login_stored_data = stored
    with pytest.raises(CannotAuthenticate):
        api._http_wrapper._load_website_cookies("en-US")


@pytest.mark.anyio
async def test_invalid_cookie_name(api: AmazonEchoApi) -> None:
    """Reject an invalid cookie without echoing its name or value."""
    with pytest.raises(CannotConnect) as caught:
        await api._http_wrapper.set_cookies(
            {f"invalid name {MARKER}": MARKER}, URL("https://amazon.com")
        )
    assert MARKER not in str(caught.value)
    assert len(api._http_wrapper._session.cookie_jar) == 0


@pytest.mark.anyio
async def test_json_without_description(api: AmazonEchoApi) -> None:
    """Keep the valid JSON return value even without a diagnostic label."""
    response = _response(RETAIL)
    response.json = AsyncMock(return_value={"value": 1})
    assert await api._http_wrapper.response_to_json(response, "") == {"value": 1}


@pytest.mark.anyio
@pytest.mark.parametrize("domain", [".amazon.com", "example.invalid", "amazon.de"])
async def test_csrf_response_domain(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, domain: str
) -> None:
    """Do not import a CSRF cookie from a nonmatching explicit domain."""
    response = _response(RETAIL)
    response.cookies["csrf"] = MARKER
    response.cookies["csrf"]["domain"] = domain
    wrapper = api._http_wrapper
    monkeypatch.setattr(wrapper._session, "request", AsyncMock(return_value=response))
    await wrapper.session_request(HTTPMethod.GET, RETAIL)
    assert wrapper._csrf_cookie == (MARKER if domain == ".amazon.com" else None)


@pytest.mark.anyio
async def test_empty_csrf_cookie_clears_previous_value(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty CSRF cookie removes the previously captured header."""
    response = _response(RETAIL)
    response.cookies["csrf"] = ""

    wrapper = api._http_wrapper
    monkeypatch.setattr(wrapper, "_csrf_cookie", MARKER)
    monkeypatch.setattr(wrapper, "_csrf_origin", RETAIL.origin())
    monkeypatch.setattr(wrapper._session, "request", AsyncMock(return_value=response))

    await wrapper.session_request(HTTPMethod.GET, RETAIL)

    assert wrapper._csrf_cookie is None
    assert wrapper._csrf_origin is None


@pytest.mark.anyio
async def test_json_error_does_not_retain_raw_exception(api: AmazonEchoApi) -> None:
    """Do not attach the response's raw ContentTypeError to a public error."""
    response = _response(ALEXA)
    response.json = AsyncMock(
        side_effect=ContentTypeError(MagicMock(), (), message=MARKER)
    )
    with pytest.raises(ValueError, match=r"^Response not in JSON format$") as caught:
        await api._http_wrapper.response_to_json(response, MARKER)
    assert str(caught.value) == "Response not in JSON format"
    assert caught.value.__context__ is None


@pytest.mark.anyio
@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
@pytest.mark.parametrize("fail_fast", [False, True])
async def test_redirect_policy_blocks_follow_up(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    *,
    fail_fast: bool,
) -> None:
    """Redirect blocking is independent of status-based retries."""
    first = _response(ALEXA, status, location="/redirected")
    request = AsyncMock(return_value=first)
    wrapper = api._http_wrapper
    monkeypatch.setattr(wrapper._session, "request", request)

    with pytest.raises(CannotConnect, match="Amazon redirect not followed"):
        await wrapper.session_request(
            HTTPMethod.POST,
            ALEXA,
            {"value": MARKER},
            json_data=True,
            fail_fast=fail_fast,
            follow_redirects=False,
        )

    request.assert_awaited_once()
    first.release.assert_called_once()
    first.read.assert_not_awaited()

    assert request.await_args is not None
    assert request.await_args.kwargs["allow_redirects"] is False


@pytest.mark.anyio
async def test_redirect_policy_preserves_reauthentication(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Blocking redirects still recognizes an expired Alexa session."""
    first = _response(ALEXA, 302, location=str(RETAIL))
    request = AsyncMock(return_value=first)
    wrapper = api._http_wrapper
    monkeypatch.setattr(wrapper._session, "request", request)

    with pytest.raises(CannotAuthenticate):
        await wrapper.session_request(
            HTTPMethod.POST,
            ALEXA,
            {"value": MARKER},
            json_data=True,
            fail_fast=True,
            follow_redirects=False,
        )

    request.assert_awaited_once()
    first.release.assert_called_once()
    first.read.assert_not_awaited()


@pytest.mark.anyio
async def test_redirect_policy_accepts_direct_success(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A direct successful response remains usable."""
    response = _response(ALEXA)
    request = AsyncMock(return_value=response)
    wrapper = api._http_wrapper
    monkeypatch.setattr(wrapper._session, "request", request)

    _, result = await wrapper.session_request(
        HTTPMethod.POST,
        ALEXA,
        {"value": MARKER},
        json_data=True,
        fail_fast=True,
        follow_redirects=False,
    )

    assert result is response
    request.assert_awaited_once()
    response.read.assert_awaited_once()
    response.release.assert_not_called()
