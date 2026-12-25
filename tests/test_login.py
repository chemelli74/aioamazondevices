# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the Amazon login flow."""

import asyncio
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime, timedelta
from http import HTTPMethod, HTTPStatus
from typing import Any
from unittest.mock import AsyncMock, MagicMock, call

import pytest
from bs4 import BeautifulSoup
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.capabilities import DEVICE_CAPABILITIES
from aioamazondevices.const.http import (
    AMAZON_DEVICE_TYPE,
    REFRESH_ACCESS_TOKEN,
    REFRESH_AUTH_COOKIES,
)
from aioamazondevices.exceptions import (
    CannotAuthenticate,
    CannotConnect,
    CannotRegisterDevice,
    CannotRetrieveData,
    MissingCountryError,
    WrongMethod,
)
from aioamazondevices.login import AmazonLogin
from aioamazondevices.structures import AmazonCodePair

from .const import FIXTURES_DIR, TEST_CUSTOMER_ID, TEST_EMAIL, TEST_PASSWORD

MAPLANDING_URL = URL("https://www.amazon.com/ap/maplanding")
AUTH_CODE_URL = MAPLANDING_URL.with_query({"openid.oa2.authorization_code": "AN1"})
SIGNIN_URL = URL("https://www.amazon.com/ap/signin")
OAUTH_DATA = {"authorization_code": "AUTH_CODE", "code_verifier": b"VERIFIER"}
LOGIN_FIXTURES = FIXTURES_DIR / "login"
CODEPAIR_CREATED = datetime(2026, 1, 1, tzinfo=UTC)
CODEPAIR = AmazonCodePair(
    public_code="AB12C",
    private_code="PRIVATE_CODE",
    verification_uri="https://www.amazon.com/code",
    expires_at=CODEPAIR_CREATED + timedelta(seconds=600),
    polling_interval=5,
)


def _read_page(name: str) -> str:
    """Return the HTML of a login page fixture."""
    return (LOGIN_FIXTURES / f"{name}.html").read_text(encoding="utf-8")


EMAIL_PAGE = _read_page("email")
PASSWORD_PAGE = _read_page("password")
MFA_PAGE = _read_page("mfa")
ERROR_BOX = _read_page("error_box")


def _page(html: str, url: URL) -> tuple[BeautifulSoup, MagicMock]:
    """Build a session_request result for a page served from url."""
    resp = MagicMock()
    resp.url = url
    return BeautifulSoup(html, "html.parser"), resp


def _register_response() -> dict[str, Any]:
    """Build a successful device registration response."""
    return {
        "response": {
            "success": {
                "tokens": {
                    "mac_dms": {
                        "adp_token": "ADP_TOKEN",
                        "device_private_key": "PRIVATE_KEY",
                    },
                    "store_authentication_cookie": {"cookie": "STORE_COOKIE"},
                    "bearer": {
                        "access_token": "ACCESS",
                        "refresh_token": "REFRESH",
                        "expires_in": "3600",
                    },
                    "website_cookies": [
                        {"Name": "session-id", "Value": '"SESSION_ID"'},
                        {"Name": "ubid-main", "Value": "UBID"},
                    ],
                },
                "extensions": {
                    "device_info": {"device_serial_number": "SERIAL"},
                    "customer_info": {"home_region": "NA"},
                },
            }
        }
    }


@pytest.fixture
def codepair_clock(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Freeze the login clock at code creation; sleeping moves it forward."""
    clock = MagicMock()
    clock.now.return_value = CODEPAIR_CREATED

    async def sleep(seconds: float) -> None:
        clock.now.return_value += timedelta(seconds=seconds)

    clock.sleep = AsyncMock(side_effect=sleep)
    monkeypatch.setattr("aioamazondevices.login.datetime", clock)
    monkeypatch.setattr("aioamazondevices.login.asyncio.sleep", clock.sleep)
    return clock


@pytest.mark.anyio
async def test_extract_code_from_url(api: AmazonEchoApi) -> None:
    """The authorization code is read from the post-login redirect query."""
    url = MAPLANDING_URL.with_query(
        {"openid.oa2.authorization_code": "ANabcdef", "openid.mode": "id_res"}
    )

    assert api._login._extract_code_from_url(url) == "ANabcdef"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "url",
    [
        pytest.param(MAPLANDING_URL, id="no-query"),
        pytest.param(
            MAPLANDING_URL.with_query({"openid.mode": "id_res"}), id="missing-code"
        ),
    ],
)
async def test_extract_code_from_url_missing_code(api: AmazonEchoApi, url: URL) -> None:
    """A redirect without an authorization code fails authentication."""
    with pytest.raises(CannotAuthenticate):
        api._login._extract_code_from_url(url)


@pytest.mark.anyio
async def test_get_inputs_from_soup(api: AmazonEchoApi) -> None:
    """Only the hidden inputs of the sign-in form are collected."""
    soup = BeautifulSoup(_read_page("ap_signin"), "html.parser")

    assert api._login._get_inputs_from_soup(soup) == {
        "appActionToken": "APP_ACTION_TOKEN",
        "appAction": "SIGNIN_PWD_COLLECT",
        "openid.return_to": "ape:aHR0cHM6Ly93d3cuYW1hem9uLmNvbS9hcC9tYXBsYW5kaW5n",
        "prevRID": "ape:UFJFVklPVVNfUkVRVUVTVF9JRA==",
        "workflowState": "WORKFLOW_STATE",
        "anti-csrftoken-a2z": "ANTI_CSRF_TOKEN",
        "useRecyclingRule": "false",
        "subPageType": "SignInClaimCollect",
        "shouldShowPersistentLabels": "true",
    }


@pytest.mark.anyio
async def test_get_inputs_from_soup_without_form(api: AmazonEchoApi) -> None:
    """A page without a form fails authentication."""
    soup = BeautifulSoup("<html><body>No form</body></html>", "html.parser")

    with pytest.raises(CannotAuthenticate):
        api._login._get_inputs_from_soup(soup)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("action", "expected"),
    [
        pytest.param(
            "/ax/claim?arb=ARB",
            URL("https://www.amazon.com/ax/claim?arb=ARB"),
            id="relative",
        ),
        pytest.param(
            "https://www.amazon.co.uk/ap/signin",
            URL("https://www.amazon.co.uk/ap/signin"),
            id="absolute",
        ),
    ],
)
async def test_get_request_from_soup(
    api: AmazonEchoApi, action: str, expected: URL
) -> None:
    """Form actions are resolved against the URL of the page serving them."""
    soup = BeautifulSoup(
        f'<form name="signIn" method="post" action="{action}"></form>',
        "html.parser",
    )

    assert api._login._get_request_from_soup(soup, SIGNIN_URL) == ("post", expected)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "html",
    [
        pytest.param("<html><body>No form</body></html>", id="no-form"),
        pytest.param('<form name="signIn" method="post"></form>', id="no-action"),
    ],
)
async def test_get_request_from_soup_without_form(
    api: AmazonEchoApi, html: str
) -> None:
    """A page without a usable form fails authentication."""
    soup = BeautifulSoup(html, "html.parser")

    with pytest.raises(CannotAuthenticate):
        api._login._get_request_from_soup(soup, SIGNIN_URL)


@pytest.mark.anyio
@pytest.mark.parametrize("kind", ["error", "warning"])
async def test_check_login_error(api: AmazonEchoApi, kind: str) -> None:
    """An Amazon error or warning box fails authentication with its text."""
    soup = BeautifulSoup(
        ERROR_BOX.format(kind=kind, message="Something is wrong"), "html.parser"
    )

    with pytest.raises(
        CannotAuthenticate, match="There was a problem Something is wrong"
    ):
        api._login._check_login_error(soup)


@pytest.mark.anyio
async def test_check_login_error_without_error(api: AmazonEchoApi) -> None:
    """A page without an error box passes."""
    api._login._check_login_error(BeautifulSoup(MFA_PAGE, "html.parser"))


@pytest.mark.anyio
async def test_login_interactive_oauth(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Email, password and OTP are each submitted to the page asking for them."""
    login = api._login
    session_request = AsyncMock(
        side_effect=[
            _page(EMAIL_PAGE, SIGNIN_URL),
            _page(PASSWORD_PAGE, URL("https://www.amazon.com/ax/claim")),
            _page(MFA_PAGE, SIGNIN_URL),
            _page("", AUTH_CODE_URL),
        ]
    )
    monkeypatch.setattr(login._http_wrapper, "session_request", session_request)

    result = await login._login_mode_interactive_oauth("123456")

    assert result["authorization_code"] == "AN1"
    _, email, password, otp = session_request.await_args_list
    assert email.kwargs["url"] == URL("https://www.amazon.com/ax/claim?arb=ARB")
    assert email.kwargs["input_data"]["email"] == TEST_EMAIL
    assert "password" not in email.kwargs["input_data"]
    assert password.kwargs["url"] == SIGNIN_URL
    assert password.kwargs["input_data"]["password"] == TEST_PASSWORD
    assert otp.kwargs["input_data"]["otpCode"] == "123456"


@pytest.mark.anyio
async def test_login_interactive_oauth_wrong_email(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rejected email stops the login before the password is sent."""
    login = api._login
    session_request = AsyncMock(
        side_effect=[
            _page(EMAIL_PAGE, SIGNIN_URL),
            _page(
                ERROR_BOX.format(kind="warning", message="No account found")
                + EMAIL_PAGE,
                SIGNIN_URL,
            ),
        ]
    )
    monkeypatch.setattr(login._http_wrapper, "session_request", session_request)

    with pytest.raises(CannotAuthenticate, match="No account found"):
        await login._login_mode_interactive_oauth("123456")

    # The last request made was the email submission
    assert "email" in session_request.await_args_list[-1].kwargs["input_data"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("final_page", "match"),
    [
        pytest.param(
            ERROR_BOX.format(kind="error", message="The code is not valid") + MFA_PAGE,
            "The code is not valid",
            id="error-box",
        ),
        pytest.param("", "Unable to extract authorization code", id="no-error-box"),
    ],
)
async def test_login_interactive_oauth_no_code(
    api: AmazonEchoApi, final_page: str, match: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without an authorization code, Amazon's message is used when present."""
    login = api._login
    session_request = AsyncMock(
        side_effect=[
            _page(EMAIL_PAGE, SIGNIN_URL),
            _page(PASSWORD_PAGE, URL("https://www.amazon.com/ax/claim")),
            _page(MFA_PAGE, SIGNIN_URL),
            _page(final_page, SIGNIN_URL),
        ]
    )
    monkeypatch.setattr(login._http_wrapper, "session_request", session_request)

    with pytest.raises(CannotAuthenticate, match=match):
        await login._login_mode_interactive_oauth("123456")


@pytest.mark.anyio
async def test_login_interactive_oauth_unexpected_page(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The password is not posted to a page that does not ask for it."""
    login = api._login
    session_request = AsyncMock(
        side_effect=[
            _page(EMAIL_PAGE, SIGNIN_URL),
            _page(
                "<title>Verify it's you</title>"
                '<form id="verify-form" method="post" action="verify"></form>',
                SIGNIN_URL,
            ),
        ]
    )
    monkeypatch.setattr(login._http_wrapper, "session_request", session_request)

    with pytest.raises(
        CannotAuthenticate, match="Unexpected login page 'Verify it's you'"
    ):
        await login._login_mode_interactive_oauth("123456")

    _, email = session_request.await_args_list
    assert "password" not in email.kwargs["input_data"]


@pytest.mark.anyio
async def test_login_interactive_oauth_code_with_warning(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An authorization code wins over a warning box on the final page."""
    login = api._login
    session_request = AsyncMock(
        side_effect=[
            _page(EMAIL_PAGE, SIGNIN_URL),
            _page(PASSWORD_PAGE, URL("https://www.amazon.com/ax/claim")),
            _page(MFA_PAGE, SIGNIN_URL),
            _page(
                ERROR_BOX.format(kind="warning", message="Enable cookies"),
                AUTH_CODE_URL,
            ),
        ]
    )
    monkeypatch.setattr(login._http_wrapper, "session_request", session_request)

    result = await login._login_mode_interactive_oauth("123456")

    assert result["authorization_code"] == "AN1"


@pytest.mark.anyio
async def test_login_stored_data_registers_capabilities(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stored-data login re-registers device capabilities."""
    state = api._login._session_state_data
    state.login_stored_data = {"customer_info": {}}
    state.account_customer_id = TEST_CUSTOMER_ID
    register_device_capabilities = AsyncMock()
    monkeypatch.setattr(
        api._login, "_register_device_capabilities", register_device_capabilities
    )

    await api._login.login_mode_stored_data()

    register_device_capabilities.assert_awaited_once()


@pytest.mark.anyio
async def test_login_stored_data_without_data_raises(api: AmazonEchoApi) -> None:
    """Stored-data login without stored data raises WrongMethod."""
    api._login._session_state_data.login_stored_data = {}

    with pytest.raises(WrongMethod):
        await api._login.login_mode_stored_data()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response", "expected_customer_id", "expectation"),
    [
        pytest.param(
            {"id": TEST_CUSTOMER_ID, "countryOfResidence": "US"},
            TEST_CUSTOMER_ID,
            nullcontext(),
            id="country-set",
        ),
        pytest.param(
            {"id": TEST_CUSTOMER_ID},
            None,
            pytest.raises(MissingCountryError),
            id="country-missing",
        ),
        pytest.param(
            {"id": TEST_CUSTOMER_ID, "countryOfResidence": None},
            None,
            pytest.raises(MissingCountryError),
            id="country-none",
        ),
        pytest.param(
            {"id": TEST_CUSTOMER_ID, "countryOfResidence": ""},
            None,
            pytest.raises(MissingCountryError),
            id="country-empty",
        ),
    ],
)
async def test_obtain_account_customer_id(
    api: AmazonEchoApi,
    response: dict[str, str | None],
    expected_customer_id: str | None,
    expectation: AbstractContextManager[object],
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
) -> None:
    """The customer id is stored only when a country of residence is set."""
    login = api._login
    mock_json_response(response)

    with expectation:
        await login.obtain_account_customer_id()

    assert login._session_state_data.account_customer_id == expected_customer_id


@pytest.mark.anyio
async def test_serial_number_is_loaded_from_stored_data(api: AmazonEchoApi) -> None:
    """A login with stored data reuses the registered device serial number."""
    api._session_state_data.login_stored_data = {
        "device_info": {"device_serial_number": "STORED_SERIAL"}
    }

    login = AmazonLogin(api._http_wrapper, api._session_state_data)

    assert login._serial == "STORED_SERIAL"


@pytest.mark.anyio
async def test_get_inputs_from_soup_skips_unnamed_inputs(api: AmazonEchoApi) -> None:
    """Hidden inputs without a name are not collected."""
    soup = BeautifulSoup(
        '<form><input type="hidden" value="ORPHAN" />'
        '<input type="hidden" name="kept" value="VALUE" /></form>',
        "html.parser",
    )

    assert api._login._get_inputs_from_soup(soup) == {"kept": "VALUE"}


@pytest.mark.anyio
async def test_register_device(
    api: AmazonEchoApi, mock_json_response: Callable[..., AsyncMock]
) -> None:
    """A registered device returns its tokens, cookies and account details."""
    session_request = mock_json_response(_register_response())
    api._http_wrapper.cookies["frc"] = "FRC"
    login = api._login
    before = datetime.now(UTC).timestamp()

    login_data = await login._register_device(OAUTH_DATA)

    expires = login_data.pop("expires")
    assert before + 3600 <= expires <= datetime.now(UTC).timestamp() + 3600
    assert login_data == {
        "adp_token": "ADP_TOKEN",
        "device_private_key": "PRIVATE_KEY",
        "access_token": "ACCESS",
        "refresh_token": "REFRESH",
        "website_cookies": {"session-id": "SESSION_ID", "ubid-main": "UBID"},
        "store_authentication_cookie": {"cookie": "STORE_COOKIE"},
        "device_info": {"device_serial_number": "SERIAL"},
        "customer_info": {"home_region": "NA"},
    }
    (request,) = session_request.await_args_list
    assert request.kwargs["method"] == HTTPMethod.POST
    assert request.kwargs["url"] == URL("https://api.amazon.com/auth/register")
    body = request.kwargs["input_data"]
    assert body["auth_data"]["authorization_code"] == "AUTH_CODE"
    assert body["auth_data"]["code_verifier"] == "VERIFIER"
    assert body["auth_data"]["client_id"] == login._build_client_id()
    assert body["registration_data"]["device_serial"] == login._serial
    assert body["user_context_map"] == {"frc": "FRC"}
    assert body["cookies"]["domain"] == ".amazon.com"


@pytest.mark.anyio
async def test_register_device_failure_raises(
    api: AmazonEchoApi, mock_json_response: Callable[..., AsyncMock]
) -> None:
    """A rejected registration raises with Amazon's message."""
    mock_json_response(
        {"response": {"error": {"message": "Invalid authorization code"}}},
        status=HTTPStatus.BAD_REQUEST,
    )
    api._http_wrapper.cookies["frc"] = "FRC"

    with pytest.raises(
        CannotRegisterDevice, match="Bad Request: Invalid authorization code"
    ):
        await api._login._register_device(OAUTH_DATA)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "expectation"),
    [
        pytest.param(HTTPStatus.NO_CONTENT, nullcontext(), id="registered"),
        pytest.param(
            HTTPStatus.BAD_REQUEST,
            pytest.raises(CannotRegisterDevice, match="returned 400"),
            id="rejected",
        ),
    ],
)
async def test_register_device_capabilities(
    api: AmazonEchoApi,
    mock_json_response: Callable[..., AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
    status: HTTPStatus,
    expectation: AbstractContextManager[object],
) -> None:
    """Capabilities are sent with a fresh access token and must return 204."""
    session_request = mock_json_response({}, status=status)
    refresh_data = AsyncMock(return_value=(True, {REFRESH_ACCESS_TOKEN: "FRESH"}))
    monkeypatch.setattr(api._http_wrapper, "refresh_data", refresh_data)

    with expectation:
        await api._login._register_device_capabilities()

    refresh_data.assert_awaited_once_with(REFRESH_ACCESS_TOKEN)
    session_request.assert_awaited_once_with(
        method=HTTPMethod.PUT,
        url=URL("https://api.amazonalexa.com/v1/devices/@self/capabilities"),
        input_data=DEVICE_CAPABILITIES,
        json_data=True,
        extended_headers={"Authorization": "Bearer FRESH"},
    )


@pytest.mark.anyio
async def test_login_interactive_runs_each_step(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interactive login registers the device and stores its login data."""
    login = api._login
    steps = MagicMock()
    for name, mock in (
        ("_login_mode_interactive_oauth", AsyncMock(return_value=OAUTH_DATA)),
        ("_register_device", AsyncMock(return_value={"access_token": "ACCESS"})),
        ("_domain_refresh_auth_cookies", AsyncMock()),
        ("_register_device_capabilities", AsyncMock()),
        ("obtain_account_customer_id", AsyncMock()),
    ):
        monkeypatch.setattr(login, name, mock)
        steps.attach_mock(mock, name)

    login_data = await login.login_mode_interactive("123456")

    assert steps.mock_calls == [
        call._login_mode_interactive_oauth("123456"),
        call._register_device(OAUTH_DATA),
        call._domain_refresh_auth_cookies(),
        call._register_device_capabilities(),
        call.obtain_account_customer_id(),
    ]
    assert login_data == {
        "access_token": "ACCESS",
        "site": "https://www.amazon.com",
    }
    assert login._session_state_data.login_stored_data is login_data


@pytest.mark.anyio
async def test_login_interactive_oauth_retries_captcha_in_japanese(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A captcha on the first sign-in is retried with Japanese as the language."""
    login = api._login
    oauth_login = AsyncMock(
        side_effect=[
            (
                SIGNIN_URL,
                BeautifulSoup('<form id="cvf-aamation-challenge-form">', "html.parser"),
            ),
            (SIGNIN_URL, BeautifulSoup(MFA_PAGE, "html.parser")),
        ]
    )
    monkeypatch.setattr(login, "_oauth_login", oauth_login)
    monkeypatch.setattr(
        login._http_wrapper,
        "session_request",
        AsyncMock(return_value=_page("", AUTH_CODE_URL)),
    )

    result = await login._login_mode_interactive_oauth("123456")

    assert result["authorization_code"] == "AN1"
    first, retry = oauth_login.await_args_list
    assert first.kwargs == {}
    assert retry.kwargs == {"registration_language": "ja_JP"}
    assert retry.args == first.args


@pytest.mark.anyio
async def test_login_stored_data_obtains_missing_customer_id(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stored-data login looks up the customer id when it is not stored."""
    api._session_state_data.login_stored_data = {"customer_info": {}}
    obtain_account_customer_id = AsyncMock()
    monkeypatch.setattr(
        api._login, "obtain_account_customer_id", obtain_account_customer_id
    )
    monkeypatch.setattr(api._login, "_register_device_capabilities", AsyncMock())

    await api._login.login_mode_stored_data()

    obtain_account_customer_id.assert_awaited_once()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response", "expected"),
    [
        pytest.param(
            {"alexaHostName": "alexa.amazon.co.uk"}, "alexa.amazon.co.uk", id="named"
        ),
        pytest.param({}, "alexa.amazon.com", id="default"),
    ],
)
async def test_get_alexa_domain(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    response: dict[str, Any],
    expected: str,
) -> None:
    """The Alexa host name is read from the welcome page, else the current one."""
    session_request = mock_json_response(response)

    assert await api._login._get_alexa_domain() == expected
    session_request.assert_awaited_once_with(
        method=HTTPMethod.GET, url=URL("https://alexa.amazon.com/api/welcome")
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("home_region", "alexa_host", "expected"),
    [
        pytest.param("FE", None, ([], [call()], "co.jp"), id="far-east"),
        pytest.param(
            "EU",
            "alexa.amazon.co.uk",
            ([call()], [call()], "co.uk"),
            id="other-domain",
        ),
        pytest.param(
            "NA", "alexa.amazon.com", ([call()], [], "com"), id="default-domain"
        ),
    ],
)
async def test_domain_refresh_auth_cookies(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    home_region: str,
    alexa_host: str | None,
    expected: tuple[list[Any], list[Any], str],
) -> None:
    """Cookies are refreshed for the account's own site when it is not .com."""
    expected_domain_lookups, expected_refreshes, expected_domain = expected
    login = api._login
    login._session_state_data.login_stored_data = {
        "customer_info": {"home_region": home_region}
    }
    get_alexa_domain = AsyncMock(return_value=alexa_host)
    refresh_auth_cookies = AsyncMock()
    monkeypatch.setattr(login, "_get_alexa_domain", get_alexa_domain)
    monkeypatch.setattr(login, "_refresh_auth_cookies", refresh_auth_cookies)
    monkeypatch.setattr(login._http_wrapper, "clear_csrf_cookie", AsyncMock())

    await login._domain_refresh_auth_cookies()

    assert get_alexa_domain.await_args_list == expected_domain_lookups
    assert refresh_auth_cookies.await_args_list == expected_refreshes
    assert login._session_state_data.domain == expected_domain


@pytest.mark.anyio
async def test_refresh_auth_cookies(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refreshed cookies replace the old ones for each of their domains."""
    login = api._login
    login._session_state_data.login_stored_data = {
        "website_cookies": {"old": "OLD"},
        "store_authentication_cookie": {"cookie": "OLD_SESSION"},
    }
    refresh_data = AsyncMock(
        return_value=(
            True,
            {
                "response": {
                    "tokens": {
                        "cookies": {
                            ".amazon.co.uk": [
                                {"Name": "session-token", "Value": '"NEW_SESSION"'},
                                {"Name": "ubid-acbuk", "Value": "UBID"},
                            ],
                            ".amazon.com": [{"Name": "at-main", "Value": "AT"}],
                        }
                    }
                }
            },
        )
    )
    clear_cookies = AsyncMock()
    set_cookies = AsyncMock()
    monkeypatch.setattr(login._http_wrapper, "refresh_data", refresh_data)
    monkeypatch.setattr(login._http_wrapper, "clear_cookies", clear_cookies)
    monkeypatch.setattr(login._http_wrapper, "set_cookies", set_cookies)

    await login._refresh_auth_cookies()

    refresh_data.assert_awaited_once_with(REFRESH_AUTH_COOKIES)
    clear_cookies.assert_awaited_once()
    uk = URL.build(scheme="https", host=".amazon.co.uk")
    com = URL.build(scheme="https", host=".amazon.com")
    assert set_cookies.await_args_list == [
        call({"session-token": "NEW_SESSION"}, uk),
        call({"ubid-acbuk": "UBID"}, uk),
        call({"at-main": "AT"}, com),
    ]
    assert login._session_state_data.login_stored_data == {
        "website_cookies": {
            "session-token": "NEW_SESSION",
            "ubid-acbuk": "UBID",
            "at-main": "AT",
        },
        "store_authentication_cookie": {"cookie": "NEW_SESSION"},
    }


@pytest.mark.anyio
@pytest.mark.usefixtures("codepair_clock")
async def test_login_mode_codepair_start(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Starting codepair login returns the code and when it expires."""
    session_request = mock_json_response(
        {
            "public_code": "AB12C",
            "private_code": "PRIVATE_CODE",
            "expires_in": 600,
            "polling_interval_in_seconds": 5,
        }
    )
    login = api._login

    assert await login.login_mode_codepair_start() == CODEPAIR

    assert session_request.await_args_list == [
        call(
            method=HTTPMethod.POST,
            url=URL("https://api.amazon.com/auth/create/codepair"),
            input_data={
                "code_data": {
                    "device_serial": login._serial,
                    "device_type": AMAZON_DEVICE_TYPE,
                    "domain": "Device",
                },
                "code_properties": {"code_duration": "600", "code_length": "5"},
            },
            json_data=True,
        )
    ]


@pytest.mark.anyio
async def test_login_mode_codepair_start_expiry_starts_at_request(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, codepair_clock: MagicMock
) -> None:
    """Time spent handling the response does not extend the code lifetime."""

    async def session_request(**_kwargs: object) -> tuple[None, MagicMock]:
        """Move the clock on while the response is handled."""
        codepair_clock.now.return_value += timedelta(seconds=30)
        return None, MagicMock(status=HTTPStatus.OK)

    monkeypatch.setattr(api._http_wrapper, "session_request", session_request)
    monkeypatch.setattr(
        api._http_wrapper,
        "response_to_json",
        AsyncMock(
            return_value={
                "public_code": "AB12C",
                "private_code": "PRIVATE_CODE",
                "expires_in": 600,
                "polling_interval_in_seconds": 5,
            }
        ),
    )

    assert await api._login.login_mode_codepair_start() == CODEPAIR


@pytest.mark.anyio
async def test_login_mode_codepair_start_invalid_response(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """A codepair response without public/private codes raises CannotRegisterDevice."""
    mock_json_response({})

    with pytest.raises(CannotRegisterDevice):
        await api._login.login_mode_codepair_start()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "error",
    [
        pytest.param(CannotAuthenticate("Unauthorized"), id="not-confirmed"),
        pytest.param(CannotConnect("Connection error"), id="connection-error"),
    ],
)
async def test_login_mode_codepair_complete_polls_until_confirmed(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    codepair_clock: MagicMock,
    error: Exception,
) -> None:
    """Codepair completion keeps polling until Amazon returns the tokens."""
    login = api._login
    login_data = {"customer_info": {"home_region": "NA"}}
    register = AsyncMock(side_effect=[error, login_data])
    monkeypatch.setattr(login, "_register_device_with_auth_data", register)
    monkeypatch.setattr(login, "_domain_refresh_auth_cookies", AsyncMock())
    monkeypatch.setattr(login, "_register_device_capabilities", AsyncMock())
    monkeypatch.setattr(login, "obtain_account_customer_id", AsyncMock())

    result = await login.login_mode_codepair_complete(CODEPAIR)

    assert result == {
        "customer_info": {"home_region": "NA"},
        "site": "https://www.amazon.com",
    }
    poll = call(
        {
            "code_pair": {"public_code": "AB12C", "private_code": "PRIVATE_CODE"},
            "use_global_authentication": "true",
        }
    )
    assert register.await_args_list == [poll, poll]
    assert codepair_clock.sleep.await_args_list == [call(5)]


@pytest.mark.anyio
async def test_login_mode_codepair_complete_keeps_original_expiry(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, codepair_clock: MagicMock
) -> None:
    """Completing late only polls for the time the code has left."""
    codepair_clock.now.return_value += timedelta(seconds=592)
    monkeypatch.setattr(
        api._http_wrapper,
        "session_request",
        AsyncMock(side_effect=CannotAuthenticate("Unauthorized")),
    )

    with pytest.raises(CannotAuthenticate, match="expired"):
        await api._login.login_mode_codepair_complete(CODEPAIR)

    assert codepair_clock.sleep.await_args_list == [call(5), call(3)]


@pytest.mark.anyio
async def test_login_mode_codepair_complete_already_expired(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, codepair_clock: MagicMock
) -> None:
    """An expired code raises without polling Amazon."""
    codepair_clock.now.return_value = CODEPAIR.expires_at
    session_request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", session_request)

    with pytest.raises(CannotAuthenticate, match="expired"):
        await api._login.login_mode_codepair_complete(CODEPAIR)

    session_request.assert_not_awaited()


@pytest.mark.anyio
async def test_login_mode_codepair_complete_retry_waits_count_towards_expiry(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, codepair_clock: MagicMock
) -> None:
    """The wrapper's retry delays use up the time left to confirm the code."""
    codepair_clock.now.return_value += timedelta(seconds=592)
    unavailable = MagicMock(
        status=HTTPStatus.SERVICE_UNAVAILABLE, cookies={}, headers={}
    )
    monkeypatch.setattr(
        api._http_wrapper._session,
        "request",
        AsyncMock(side_effect=[unavailable, unavailable, unavailable]),
    )

    with pytest.raises(CannotAuthenticate, match="expired"):
        await api._login.login_mode_codepair_complete(CODEPAIR)

    # The wrapper's two retry delays, then only the second left before expiry
    assert codepair_clock.sleep.await_args_list == [call(2), call(5), call(1)]


@pytest.mark.anyio
async def test_login_mode_codepair_complete_pending_request_hits_expiry(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, codepair_clock: MagicMock
) -> None:
    """A request still pending at expiry is cut short at the expiry."""
    login = api._login
    codepair_clock.now.return_value = CODEPAIR.expires_at - timedelta(milliseconds=200)

    async def register_device_with_auth_data(
        _auth_data: dict[str, Any],
    ) -> dict[str, Any]:
        """Stay pending until cancelled."""
        await asyncio.Event().wait()
        return {}

    register = AsyncMock(side_effect=register_device_with_auth_data)
    monkeypatch.setattr(login, "_register_device_with_auth_data", register)

    with pytest.raises(CannotAuthenticate, match="expired"):
        await login.login_mode_codepair_complete(CODEPAIR)

    register.assert_awaited_once()
    assert codepair_clock.sleep.await_args_list == [call(0.2)]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "status",
    [
        pytest.param(HTTPStatus.BAD_GATEWAY, id="bad-gateway"),
        pytest.param(HTTPStatus.SERVICE_UNAVAILABLE, id="service-unavailable"),
        pytest.param(HTTPStatus.GATEWAY_TIMEOUT, id="gateway-timeout"),
    ],
)
async def test_login_mode_codepair_complete_survives_server_errors(
    api: AmazonEchoApi,
    monkeypatch: pytest.MonkeyPatch,
    codepair_clock: MagicMock,
    status: HTTPStatus,
) -> None:
    """Polling continues after the wrapper's own retries of a server error run out."""
    login = api._login
    unavailable = MagicMock(status=status, cookies={}, headers={})
    success = MagicMock(
        status=HTTPStatus.OK, cookies={}, headers={}, read=AsyncMock(return_value=b"")
    )
    monkeypatch.setattr(
        api._http_wrapper._session,
        "request",
        AsyncMock(side_effect=[unavailable, unavailable, unavailable, success]),
    )
    monkeypatch.setattr(
        api._http_wrapper,
        "response_to_json",
        AsyncMock(return_value=_register_response()),
    )
    monkeypatch.setattr(login, "_domain_refresh_auth_cookies", AsyncMock())
    monkeypatch.setattr(login, "_register_device_capabilities", AsyncMock())
    monkeypatch.setattr(login, "obtain_account_customer_id", AsyncMock())

    result = await login.login_mode_codepair_complete(CODEPAIR)

    assert result["customer_info"] == {"home_region": "NA"}
    # The wrapper's two retry delays, then the polling interval
    assert codepair_clock.sleep.await_args_list == [call(2), call(5), call(5)]


@pytest.mark.anyio
async def test_login_mode_codepair_complete_stops_on_permanent_error(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch, codepair_clock: MagicMock
) -> None:
    """An error that retrying can't fix is raised right away."""
    response = MagicMock(status=HTTPStatus.BAD_REQUEST, cookies={}, headers={})
    monkeypatch.setattr(
        api._http_wrapper._session, "request", AsyncMock(return_value=response)
    )

    with pytest.raises(CannotRetrieveData, match="Bad Request"):
        await api._login.login_mode_codepair_complete(CODEPAIR)

    codepair_clock.sleep.assert_not_awaited()
