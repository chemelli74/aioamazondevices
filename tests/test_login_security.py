# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Security regression tests for the Amazon login flow."""

from asyncio import CancelledError
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from bs4 import BeautifulSoup
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.http import REFRESH_ACCESS_TOKEN
from aioamazondevices.exceptions import (
    CannotAuthenticate,
    CannotRegisterDevice,
    CannotRetrieveData,
)

MARKER = "synthetic-marker"
SIGNIN = URL("https://www.amazon.com/ap/signin")
CALLBACK = URL("https://www.amazon.com/ap/maplanding")
CODE_KEY = "openid.oa2.authorization_code"
MFA_FORM = (
    '<form method="post" action="/ap/signin">'
    '<input id="auth-mfa-otpcode" name="otpCode" type="tel"></form>'
)
OAUTH_DATA = {"authorization_code": MARKER, "code_verifier": b"VERIFIER"}


def _page(html: str, url: URL) -> tuple[BeautifulSoup, MagicMock]:
    """Create a simulated login response."""
    return BeautifulSoup(html, "html.parser"), MagicMock(url=url)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method", "action"),
    [
        ("get", "/ap/signin"),
        ("put", "/ap/signin"),
        ("post", ""),
        ("post", "http://www.amazon.com/ap/signin"),
        ("post", "https://example.invalid/"),
        ("post", "https://api.amazon.com/ap/signin"),
        ("post", "https://alexa.amazon.com/ap/signin"),
        ("post", "https://www.amazon.com:444/ap/signin"),
        ("post", "https://user@www.amazon.com/ap/signin"),
        ("post", "//example.invalid/"),
        ("post", "https://[invalid"),
    ],
)
async def test_reject_untrusted_login_form(
    api: AmazonEchoApi, method: str, action: str
) -> None:
    """Reject non-POST and untrusted form actions before a submission."""
    soup = BeautifulSoup(
        f'<form name="signIn" method="{method}" action="{action}"></form>',
        "html.parser",
    )
    with pytest.raises(CannotAuthenticate) as caught:
        api._login._get_request_from_soup(soup, SIGNIN)
    assert caught.value.__context__ is None


@pytest.mark.anyio
async def test_form_base_must_be_retail(api: AmazonEchoApi) -> None:
    """Even an absolute trusted action needs a trusted source page."""
    soup = BeautifulSoup(MFA_FORM, "html.parser")
    with pytest.raises(CannotAuthenticate):
        api._login._get_request_from_soup(soup, URL("https://example.invalid/"))


@pytest.mark.anyio
async def test_form_method_case_insensitive(api: AmazonEchoApi) -> None:
    """Preserve supported relative form actions and normalize POST."""
    soup = BeautifulSoup(
        MFA_FORM.replace('method="post"', 'method="POST"'), "html.parser"
    )
    assert api._login._get_request_from_soup(soup, SIGNIN) == ("post", SIGNIN)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "url",
    [
        SIGNIN.with_query({CODE_KEY: MARKER}),
        URL("https://www.amazon.de/ap/maplanding").with_query({CODE_KEY: MARKER}),
        URL("https://example.invalid/ap/maplanding").with_query({CODE_KEY: MARKER}),
        URL("http://www.amazon.com/ap/maplanding").with_query({CODE_KEY: MARKER}),
        CALLBACK.with_query({CODE_KEY: ""}),
        CALLBACK.with_query({CODE_KEY: " "}),
        CALLBACK.with_query([(CODE_KEY, MARKER), (CODE_KEY, MARKER)]),
    ],
)
async def test_reject_invalid_oauth_callback(api: AmazonEchoApi, url: URL) -> None:
    """Accept only the configured callback and one nonempty code."""
    with pytest.raises(CannotAuthenticate) as caught:
        api._login._extract_code_from_url(url)
    assert MARKER not in str(caught.value)
    assert caught.value.__context__ is None


@pytest.mark.anyio
@pytest.mark.parametrize("error", [CannotAuthenticate(MARKER), CancelledError()])
async def test_password_cleared_on_interactive_failure(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    """Failure and cancellation release the password and require a new instance."""
    login = api._login
    oauth = AsyncMock(side_effect=error)
    monkeypatch.setattr(login, "_login_mode_interactive_oauth", oauth)
    with pytest.raises(type(error)):
        await login.login_mode_interactive("123456")
    assert api._session_state_data.login_password == ""
    with pytest.raises(CannotAuthenticate, match="Missing Amazon login credentials"):
        await login.login_mode_interactive("123456")
    oauth.assert_awaited_once()


@pytest.mark.anyio
async def test_password_cleared_before_otp_and_code_not_logged(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Release the password before OTP submission and never log the code."""
    login = api._login
    monkeypatch.setattr(
        login,
        "_oauth_login",
        AsyncMock(return_value=(SIGNIN, BeautifulSoup(MFA_FORM, "html.parser"))),
    )

    async def submit(
        *,
        method: str,
        url: URL,
        input_data: dict[str, str],
        fail_fast: bool,
    ) -> tuple[BeautifulSoup, MagicMock]:
        assert fail_fast is True
        assert api._session_state_data.login_password == ""
        assert method == "post"
        assert url == SIGNIN
        assert input_data["otpCode"] == MARKER
        return _page("", CALLBACK.with_query({CODE_KEY: MARKER}))

    monkeypatch.setattr(api._http_wrapper, "session_request", submit)
    result = await login._login_mode_interactive_oauth(MARKER)
    assert result["authorization_code"] == MARKER
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_login_error_does_not_expose_server_text(
    api: AmazonEchoApi, debug_logs: pytest.LogCaptureFixture
) -> None:
    """Do not propagate arbitrary HTML error messages."""
    soup = BeautifulSoup(
        f'<div id="auth-error-message-box">{MARKER}</div>', "html.parser"
    )
    with pytest.raises(CannotAuthenticate) as caught:
        api._login._check_login_error(soup)
    assert MARKER not in str(caught.value)
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_credential_not_in_selected_form(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Do not post credentials based on a field in an unrelated form."""
    html = (
        '<form name="signIn" method="post" action="/ap/signin"></form>'
        '<form><input name="email"></form>'
    )
    request = AsyncMock(return_value=_page(html, SIGNIN))
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    await api._login._oauth_login(b"VERIFIER")
    request.assert_awaited_once()


@pytest.mark.anyio
async def test_missing_credential_not_submitted(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reject a missing password before submitting its form."""
    email_form = '<form method="post" action="/ap/signin"><input name="email"></form>'
    credential_form = (
        '<form method="post" action="/ap/signin">'
        '<input type="password" name="password"></form>'
    )
    request = AsyncMock(
        side_effect=[_page(email_form, SIGNIN), _page(credential_form, SIGNIN)]
    )
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    api._session_state_data.clear_login_password()
    with pytest.raises(CannotAuthenticate, match="Missing Amazon login credentials"):
        await api._login._oauth_login(b"VERIFIER")
    _, email = request.await_args_list
    assert "email" in email.kwargs["input_data"]
    assert "password" not in email.kwargs["input_data"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "hostname",
    [None, "example.invalid", "https://alexa.amazon.com", "www.amazon.com"],
)
async def test_reject_invalid_alexa_hostname(
    api: AmazonEchoApi,
    mock_json_response: Callable[..., AsyncMock],
    hostname: object,
) -> None:
    """Accept only hostnames in the Alexa role."""
    mock_json_response({"alexaHostName": hostname})
    with pytest.raises(CannotAuthenticate, match="Untrusted Amazon Alexa hostname"):
        await api._login._get_alexa_domain()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("refreshed", "token"), [(False, MARKER), (True, None), (True, " ")]
)
async def test_no_capabilities_request_without_token(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, refreshed: bool, token: object
) -> None:
    """Do not send a capability request with an invalid refreshed token."""
    monkeypatch.setattr(
        api._http_wrapper,
        "refresh_data",
        AsyncMock(return_value=(refreshed, {REFRESH_ACCESS_TOKEN: token})),
    )
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    with pytest.raises(
        CannotRegisterDevice, match="Unable to refresh Amazon access token"
    ):
        await api._login._register_device_capabilities()
    request.assert_not_awaited()


def _registration() -> dict[str, Any]:
    """Create a registration response containing only synthetic values."""
    return {
        "response": {
            "success": {
                "tokens": {
                    "mac_dms": {"adp_token": MARKER, "device_private_key": MARKER},
                    "bearer": {
                        "access_token": MARKER,
                        "refresh_token": MARKER,
                        "expires_in": "3600",
                    },
                    "store_authentication_cookie": {"cookie": MARKER},
                    "website_cookies": [{"Name": "session-token", "Value": MARKER}],
                },
                "extensions": {
                    "device_info": {"device_serial_number": MARKER},
                    "customer_info": {"home_region": "NA"},
                },
            }
        }
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("mac_dms", None),
        ("bearer", {"expires_in": "0"}),
        ("bearer", {"expires_in": "invalid"}),
        (
            "bearer",
            {
                "expires_in": "999999999999999999999",
                "access_token": MARKER,
                "refresh_token": MARKER,
            },
        ),
        ("store_authentication_cookie", {"cookie": ""}),
        ("store_authentication_cookie", {"cookie": None}),
        ("website_cookies", {}),
        ("website_cookies", [{"Name": "session-token", "Value": None}]),
        ("website_cookies", [{"Name": "invalid cookie name", "Value": MARKER}]),
    ],
)
async def test_invalid_registration_response(
    api: AmazonEchoApi,
    mock_json_response: Callable[..., AsyncMock],
    field: str,
    value: object,
) -> None:
    """Malformed token or cookie responses never enter stored login data."""
    response = _registration()
    response["response"]["success"]["tokens"][field] = value
    mock_json_response(response)
    with pytest.raises(
        CannotRegisterDevice, match="Invalid Amazon registration response"
    ) as caught:
        await api._login._register_device(OAUTH_DATA)
    assert caught.value.__context__ is None
    assert not api._session_state_data.login_stored_data


@pytest.mark.anyio
async def test_registration_transport_rejection(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Map a rejected HTTP registration to a sanitized registration error."""
    monkeypatch.setattr(
        api._http_wrapper,
        "session_request",
        AsyncMock(side_effect=CannotRetrieveData(MARKER)),
    )
    with pytest.raises(
        CannotRegisterDevice, match="Amazon device registration failed"
    ) as caught:
        await api._login._register_device(OAUTH_DATA)
    assert caught.value.__context__ is None


@pytest.mark.anyio
async def test_registration_success_does_not_log_secrets(
    api: AmazonEchoApi,
    mock_json_response: Callable[..., AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Successful registration returns tokens but does not log the dictionary."""
    mock_json_response(_registration())
    result = await api._login._register_device(OAUTH_DATA)
    assert result["access_token"] == MARKER
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("refreshed", "cookies"),
    [
        (False, {}),
        (True, None),
        (True, {}),
        (True, {"example.invalid": []}),
        (True, {".amazon.de": []}),
        (True, {".amazon.com": [{"Name": "invalid name", "Value": MARKER}]}),
        (
            True,
            {
                ".amazon.com": [{"Name": "session-token", "Value": MARKER}],
                ".amazon.de": [],
            },
        ),
    ],
)
async def test_invalid_refresh_preserves_old_cookies(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    refreshed: bool,
    cookies: object,
) -> None:
    """Validate the entire response before clearing or replacing existing cookies."""
    stored = {"website_cookies": {"old": MARKER}}
    api._session_state_data.login_stored_data = stored
    response = {"response": {"tokens": {"cookies": cookies}}}
    monkeypatch.setattr(
        api._http_wrapper, "refresh_data", AsyncMock(return_value=(refreshed, response))
    )
    clear = AsyncMock()
    install = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "clear_cookies", clear)
    monkeypatch.setattr(api._http_wrapper, "set_cookies", install)
    with pytest.raises(CannotAuthenticate) as caught:
        await api._login._refresh_auth_cookies()
    assert caught.value.__context__ is None
    assert stored == {"website_cookies": {"old": MARKER}}
    clear.assert_not_awaited()
    install.assert_not_awaited()


@pytest.mark.anyio
async def test_refresh_without_new_session_token(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep the old store authentication cookie when none was returned."""
    api._session_state_data.login_stored_data = {
        "website_cookies": {},
        "store_authentication_cookie": {"cookie": MARKER},
    }
    cookies = {".amazon.com": [{"Name": "ubid-main", "Value": "UBID"}]}
    response = {"response": {"tokens": {"cookies": cookies}}}
    monkeypatch.setattr(
        api._http_wrapper, "refresh_data", AsyncMock(return_value=(True, response))
    )
    monkeypatch.setattr(api._http_wrapper, "clear_cookies", AsyncMock())
    monkeypatch.setattr(api._http_wrapper, "set_cookies", AsyncMock())
    await api._login._refresh_auth_cookies()
    assert api._session_state_data.login_stored_data == {
        "website_cookies": {"ubid-main": "UBID"},
        "store_authentication_cookie": {"cookie": MARKER},
    }


@pytest.mark.anyio
async def test_invalid_customer_id(
    api: AmazonEchoApi, mock_json_response: Callable[..., AsyncMock]
) -> None:
    """Do not save malformed account identifiers."""
    mock_json_response({"countryOfResidence": "US", "id": None})
    with pytest.raises(CannotAuthenticate, match="Invalid Amazon account identifier"):
        await api._login.obtain_account_customer_id()


@pytest.mark.anyio
async def test_untrusted_credential_action_not_submitted(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The public login rejects an invalid form before sending credentials."""
    html = (
        '<form method="post" action="https://example.invalid/">'
        '<input name="email"></form>'
    )
    request = AsyncMock(return_value=_page(html, SIGNIN))
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    with pytest.raises(CannotAuthenticate, match="Untrusted Amazon login URL"):
        await api._login.login_mode_interactive(MARKER)
    request.assert_awaited_once()
    assert api._session_state_data.login_password == ""


@pytest.mark.anyio
async def test_untrusted_otp_action_not_submitted(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The OTP submission is blocked even on a trusted retail source page."""
    soup = BeautifulSoup(
        MFA_FORM.replace("/ap/signin", "https://api.amazon.com/"), "html.parser"
    )
    monkeypatch.setattr(
        api._login, "_oauth_login", AsyncMock(return_value=(SIGNIN, soup))
    )
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    with pytest.raises(CannotAuthenticate, match="Untrusted Amazon login URL"):
        await api._login.login_mode_interactive(MARKER)
    request.assert_not_awaited()
    assert api._session_state_data.login_password == ""


@pytest.mark.anyio
async def test_captcha_retry_retains_password_until_otp(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Do not clear the password before the optional Japanese retry."""
    login = api._login

    async def login_page(
        verifier: bytes, registration_language: str = "en-US"
    ) -> tuple[URL, BeautifulSoup]:
        assert verifier
        assert api._session_state_data.login_password
        html = (
            '<form id="cvf-aamation-challenge-form"></form>'
            if registration_language == "en-US"
            else MFA_FORM
        )
        return SIGNIN, BeautifulSoup(html, "html.parser")

    monkeypatch.setattr(login, "_oauth_login", login_page)
    monkeypatch.setattr(
        api._http_wrapper,
        "session_request",
        AsyncMock(return_value=_page("", CALLBACK.with_query({CODE_KEY: MARKER}))),
    )
    result = await login._login_mode_interactive_oauth(MARKER)
    assert result["authorization_code"] == MARKER
    assert api._session_state_data.login_password == ""


@pytest.mark.anyio
async def test_domain_change_back_to_default(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refresh cookies when a non-US starting region resolves back to the US."""
    api._session_state_data.country_specific_data("https://www.amazon.de")
    api._session_state_data.login_stored_data = {"customer_info": {"home_region": "NA"}}
    monkeypatch.setattr(
        api._login, "_get_alexa_domain", AsyncMock(return_value="alexa.amazon.com")
    )
    refresh = AsyncMock()
    monkeypatch.setattr(api._login, "_refresh_auth_cookies", refresh)
    await api._login._domain_refresh_auth_cookies()
    assert api._session_state_data.domain == "com"
    refresh.assert_awaited_once()
