# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Login module for Amazon devices."""

import base64
import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from http import HTTPMethod, HTTPStatus
from http.cookies import CookieError, SimpleCookie
from typing import Any, cast

from bs4 import BeautifulSoup, Tag
from yarl import URL

from .capabilities import DEVICE_CAPABILITIES
from .const.http import (
    AMAZON_APP_NAME,
    AMAZON_APP_VERSION,
    AMAZON_CLIENT_OS,
    AMAZON_DEVICE_SOFTWARE_VERSION,
    AMAZON_DEVICE_TYPE,
    DEFAULT_SITE,
    FE_SITE,
    REFRESH_ACCESS_TOKEN,
    REFRESH_AUTH_COOKIES,
    URI_CAPABILITIES,
    URI_REGISTER,
    URI_SIGNIN,
    URI_USERS_ME,
    URI_WELCOME,
)
from .exceptions import (
    CannotAuthenticate,
    CannotConnect,
    CannotRegisterDevice,
    CannotRetrieveData,
    MissingCountryError,
    WrongMethod,
)
from .http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from .security import (
    ALEXA_HOSTS,
    RETAIL_HOSTS,
    validate_cookie_domain,
    validate_hostname,
    validate_https_url,
)
from .utils import _LOGGER

_RETURN_URL = URL("https://www.amazon.com/ap/maplanding")
_AUTH_CODE = "openid.oa2.authorization_code"


def _required_text(value: object) -> str:
    """Return a nonempty string, without exposing malformed data."""
    if not isinstance(value, str):
        raise TypeError("Invalid Amazon response field")
    if not value.strip():
        raise ValueError("Invalid Amazon response field")
    return value


def _parse_cookie_list(value: object) -> dict[str, str]:
    """Validate cookie entries before using or storing them."""
    if not isinstance(value, list):
        raise TypeError("Invalid Amazon cookie list")
    cookies: dict[str, str] = {}
    for entry in value:
        name = _required_text(entry["Name"])
        content = entry["Value"]
        if not isinstance(content, str):
            raise TypeError("Invalid Amazon cookie value")
        cookies[name] = content.replace('"', "")
    # Validate cookie syntax before changing the live jar.
    checked: SimpleCookie = SimpleCookie()
    for name, content in cookies.items():
        checked[name] = content
    return cookies


def _login_form(soup: BeautifulSoup) -> Tag | None:
    """Select the same form for field detection and submission."""
    form = soup.find("form", {"name": "signIn"}) or soup.find("form")
    return form if isinstance(form, Tag) else None


def _validate_login_url(value: URL) -> URL:
    """Limit credentials and authorization responses to retail hosts."""
    try:
        url = validate_https_url(value, allowed_hosts=RETAIL_HOSTS)
    except CannotConnect:
        url = None
    if url is None:
        raise CannotAuthenticate("Untrusted Amazon login URL")
    return url


class AmazonLogin:
    """Amazon login for Echo devices."""

    def __init__(
        self,
        http_wrapper: AmazonHttpWrapper,
        session_state_data: AmazonSessionStateData,
    ) -> None:
        """Login to Amazon."""
        self._session_state_data = session_state_data
        self._http_wrapper = http_wrapper

        self._serial = self._serial_number()

    def _serial_number(self) -> str:
        """Get or calculate device serial number."""
        if not self._session_state_data.login_stored_data:
            # Create a new serial number
            _LOGGER.debug("Cannot find previous login data, creating new serial number")
            return uuid.uuid4().hex.upper()

        _LOGGER.debug("Found previous login data, loading serial number")
        return cast(
            "str",
            self._session_state_data.login_stored_data["device_info"][
                "device_serial_number"
            ],
        )

    def _create_code_verifier(self, length: int = 32) -> bytes:
        """Create code verifier."""
        verifier = secrets.token_bytes(length)
        return base64.urlsafe_b64encode(verifier).rstrip(b"=")

    def _create_s256_code_challenge(self, verifier: bytes) -> bytes:
        """Create S256 code challenge."""
        m = hashlib.sha256(verifier)
        return base64.urlsafe_b64encode(m.digest()).rstrip(b"=")

    def _build_client_id(self) -> str:
        """Build client ID."""
        client_id = self._serial.encode() + b"#" + AMAZON_DEVICE_TYPE.encode("utf-8")
        return client_id.hex()

    def _build_oauth_url(
        self,
        code_verifier: bytes,
        client_id: str,
        registration_language: str = "en-US",
    ) -> URL:
        """Build the url to login to Amazon as a Mobile device."""
        code_challenge = self._create_s256_code_challenge(code_verifier)

        oauth_params = {
            "openid.return_to": str(_RETURN_URL),
            "openid.oa2.code_challenge_method": "S256",
            "openid.assoc_handle": "amzn_dp_project_dee_ios",
            "openid.identity": "http://specs.openid.net/auth/2.0/identifier_select",
            "pageId": "amzn_dp_project_dee_ios",
            "accountStatusPolicy": "P1",
            "openid.claimed_id": "http://specs.openid.net/auth/2.0/identifier_select",
            "openid.mode": "checkid_setup",
            "openid.ns.oa2": "http://www.amazon.com/ap/ext/oauth/2",
            "openid.oa2.client_id": f"device:{client_id}",
            "language": registration_language,
            "openid.ns.pape": "http://specs.openid.net/extensions/pape/1.0",
            "openid.oa2.code_challenge": code_challenge.decode(),
            "openid.oa2.scope": "device_auth_access",
            "openid.ns": "http://specs.openid.net/auth/2.0",
            "openid.pape.max_auth_age": "0",
            "openid.oa2.response_type": "code",
        }

        url = URL.joinpath(self._session_state_data.retail_site_url, URI_SIGNIN)
        return _validate_login_url(url.with_query(oauth_params))

    def _get_inputs_from_soup(self, soup: BeautifulSoup) -> dict[str, str]:
        """Extract hidden form input fields from a Amazon login page."""
        form = _login_form(soup)

        if form is None:
            raise CannotAuthenticate("Unable to find form in login response")

        inputs: dict[str, str] = {}
        for field in form.find_all("input"):
            if isinstance(field, Tag) and field.get("type", "") == "hidden":
                name = field.get("name")
                value = field.get("value", "")
                if isinstance(name, str) and isinstance(value, str):
                    inputs[name] = value

        return inputs

    def _get_request_from_soup(
        self, soup: BeautifulSoup, base_url: URL
    ) -> tuple[str, URL]:
        """Extract URL and method for the next request."""
        form = _login_form(soup)
        if form is not None:
            method = form.get("method")
            action = form.get("action")
            if isinstance(method, str) and isinstance(action, str):
                if method.lower() != "post" or not action.strip():
                    raise CannotAuthenticate("Invalid Amazon login form")
                base_url = _validate_login_url(base_url)
                try:
                    target = base_url.join(URL(action))
                except ValueError:
                    target = None
                if target is not None:
                    return "post", _validate_login_url(target)
        raise CannotAuthenticate("Unable to extract form data from response")

    def _check_login_error(self, soup: BeautifulSoup) -> None:
        """Reject login errors without exposing server-controlled text."""
        for box_id in ("auth-error-message-box", "auth-warning-message-box"):
            if soup.find(id=box_id):
                raise CannotAuthenticate("Amazon rejected login credentials or OTP")

    def _extract_code_from_url(self, url: URL) -> str:
        """Extract a single nonempty code from the configured OAuth callback."""
        url = _validate_login_url(url)
        if url.origin() != _RETURN_URL.origin() or url.raw_path != _RETURN_URL.raw_path:
            raise CannotAuthenticate(
                "Unable to extract authorization code from callback"
            )
        codes = url.query.getall(_AUTH_CODE, [])
        if len(codes) != 1 or not codes[0].strip():
            raise CannotAuthenticate(
                "Unable to extract authorization code from callback"
            )
        return codes[0]

    async def _register_device(
        self,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Register a dummy Alexa device."""
        authorization_code: str = data["authorization_code"]
        code_verifier: bytes = data["code_verifier"]

        body = {
            "requested_extensions": ["device_info", "customer_info"],
            "cookies": {
                "website_cookies": [],
                "domain": f".amazon.{self._session_state_data.domain}",
            },
            "registration_data": {
                "domain": "Device",
                "app_version": AMAZON_APP_VERSION,
                "device_type": AMAZON_DEVICE_TYPE,
                "device_name": (
                    f"%FIRST_NAME%\u0027s%DUPE_STRATEGY_1ST%{AMAZON_APP_NAME}"
                ),
                "os_version": AMAZON_CLIENT_OS,
                "device_serial": self._serial,
                "device_model": "iPhone",
                "app_name": AMAZON_APP_NAME,
                "software_version": AMAZON_DEVICE_SOFTWARE_VERSION,
            },
            "auth_data": {
                "use_global_authentication": "true",
                "client_id": self._build_client_id(),
                "authorization_code": authorization_code,
                "code_verifier": code_verifier.decode(),
                "code_algorithm": "SHA-256",
                "client_domain": "DeviceLegacy",
            },
            "user_context_map": {"frc": self._http_wrapper.cookies["frc"]},
            "requested_token_type": [
                "bearer",
                "mac_dms",
                "website_cookies",
                "store_authentication_cookie",
            ],
        }

        try:
            _, raw_resp = await self._http_wrapper.session_request(
                method=HTTPMethod.POST,
                url=URL.joinpath(
                    self._session_state_data.global_amazon_api_url, URI_REGISTER
                ),
                input_data=body,
                json_data=True,
                fail_fast=True,
                follow_redirects=False,
            )
        except CannotRetrieveData:
            raw_resp = None
        if raw_resp is None or raw_resp.status != HTTPStatus.OK:
            raise CannotRegisterDevice("Amazon device registration failed")
        try:
            resp_json = await self._http_wrapper.response_to_json(raw_resp, "register")
            login_data = self._parse_registration_response(resp_json)
        except (KeyError, TypeError, ValueError, OverflowError, CookieError):
            login_data = None
        if login_data is None:
            raise CannotRegisterDevice("Invalid Amazon registration response")
        return login_data

    @staticmethod
    def _parse_registration_response(response: dict[str, Any]) -> dict[str, Any]:
        """Extract the existing login-data format from a validated response."""
        success = response["response"]["success"]
        tokens = success["tokens"]
        bearer = tokens["bearer"]
        mac_dms = tokens["mac_dms"]
        store_auth = tokens["store_authentication_cookie"]
        _required_text(store_auth["cookie"])
        expires_s = int(bearer["expires_in"])
        if expires_s <= 0:
            raise ValueError("Invalid Amazon token expiration")
        extensions = success["extensions"]
        device_info = extensions["device_info"]
        customer_info = extensions["customer_info"]
        _required_text(device_info["device_serial_number"])
        _required_text(customer_info["home_region"])
        return {
            "adp_token": _required_text(mac_dms["adp_token"]),
            "device_private_key": _required_text(mac_dms["device_private_key"]),
            "access_token": _required_text(bearer["access_token"]),
            "refresh_token": _required_text(bearer["refresh_token"]),
            "expires": (datetime.now(UTC) + timedelta(seconds=expires_s)).timestamp(),
            "website_cookies": _parse_cookie_list(tokens["website_cookies"]),
            "store_authentication_cookie": store_auth,
            "device_info": device_info,
            "customer_info": customer_info,
        }

    async def _register_device_capabilities(self) -> None:
        """Register device capabilities."""
        _LOGGER.debug("Device capabilities for HTTP2: started registration")

        refreshed, json_token_resp = await self._http_wrapper.refresh_data(
            REFRESH_ACCESS_TOKEN
        )
        token = json_token_resp.get(REFRESH_ACCESS_TOKEN)
        if not refreshed or not isinstance(token, str) or not token.strip():
            raise CannotRegisterDevice("Unable to refresh Amazon access token")
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.PUT,
            url=URL.joinpath(
                self._session_state_data.global_alexa_api_url, URI_CAPABILITIES
            ),
            input_data=DEVICE_CAPABILITIES,
            json_data=True,
            fail_fast=True,
            follow_redirects=False,
            extended_headers={"Authorization": f"Bearer {token}"},
        )

        if raw_resp.status != HTTPStatus.NO_CONTENT:
            raise CannotRegisterDevice(
                f"Register capabilities returned {raw_resp.status} (expected 204)"
            )

        _LOGGER.debug("Device capabilities for HTTP2: completed registration")

    async def login_mode_interactive(self, otp_code: str) -> dict[str, Any]:
        """Login to Amazon interactively via OTP.

        The password reference is cleared after the credential phase, or on
        failure. A new interactive attempt requires a new login instance.
        """
        if not self._session_state_data.login_password:
            raise CannotAuthenticate("Missing Amazon login credentials")
        _LOGGER.debug("Starting interactive Amazon login")
        try:
            device_login_data = await self._login_mode_interactive_oauth(otp_code)
        finally:
            self._session_state_data.clear_login_password()
            del otp_code

        login_data = await self._register_device(device_login_data)
        del device_login_data
        self._session_state_data.login_stored_data = login_data

        await self._domain_refresh_auth_cookies()

        await self._register_device_capabilities()

        await self.obtain_account_customer_id()

        self._session_state_data.login_stored_data.update(
            {"site": self._session_state_data.retail_site_url.human_repr().rstrip("/")}
        )

        return self._session_state_data.login_stored_data

    async def _login_mode_interactive_oauth(
        self, otp_code: str
    ) -> dict[str, str | bytes]:
        """Login interactive via oauth URL."""
        code_verifier = self._create_code_verifier()
        login_url, login_soup = await self._oauth_login(code_verifier)

        # appears that if users in Japan login with english set as language
        # in OAuth URL, they get a captcha challenge.
        # so if we detect this captcha then retry with Japanese language
        if login_soup.find("form", id="cvf-aamation-challenge-form"):
            _LOGGER.debug("Captcha challenge found, retrying with Japanese")
            login_url, login_soup = await self._oauth_login(
                code_verifier, registration_language="ja_JP"
            )

        # No more credential submissions after the optional language retry.
        self._session_state_data.clear_login_password()
        form = _login_form(login_soup)
        if form is None or not form.find("input", id="auth-mfa-otpcode"):
            raise CannotAuthenticate("Unexpected login page, expected OTP code entry")

        login_method, login_url = self._get_request_from_soup(login_soup, login_url)

        login_inputs = self._get_inputs_from_soup(login_soup)
        login_inputs["otpCode"] = otp_code
        login_inputs["mfaSubmit"] = "Submit"
        login_inputs["rememberDevice"] = "false"

        login_soup, login_resp = await self._http_wrapper.session_request(
            method=login_method,
            url=login_url,
            input_data=login_inputs,
            fail_fast=True,
        )

        del login_inputs
        try:
            authcode = self._extract_code_from_url(login_resp.url)
        except CannotAuthenticate:
            # Prefer the generic login rejection when an error box is present.
            self._check_login_error(login_soup)
            raise

        return {
            "authorization_code": authcode,
            "code_verifier": code_verifier,
            "domain": self._session_state_data.domain,
        }

    async def _oauth_login(
        self, code_verifier: bytes, registration_language: str = "en-US"
    ) -> tuple[URL, BeautifulSoup]:
        client_id = self._build_client_id()

        _LOGGER.debug("Build oauth URL")
        login_url = self._build_oauth_url(
            code_verifier, client_id, registration_language
        )

        login_soup, login_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=login_url,
        )

        # Email and password are collected on separate pages.
        for field in ("email", "password"):
            form = _login_form(login_soup)
            if form is None or not form.find(
                "input",
                attrs=(
                    {"name": field, "type": "password"}
                    if field == "password"
                    else {"name": field}
                ),
            ):
                _LOGGER.debug("Expected Amazon credential field not present")
                break

            login_method, login_url = self._get_request_from_soup(
                login_soup, login_resp.url
            )
            login_inputs = self._get_inputs_from_soup(login_soup)
            login_inputs[field] = (
                self._session_state_data.login_email
                if field == "email"
                else self._session_state_data.login_password
            )
            if not login_inputs[field]:
                raise CannotAuthenticate("Missing Amazon login credentials")

            login_soup, login_resp = await self._http_wrapper.session_request(
                method=login_method,
                url=login_url,
                input_data=login_inputs,
                fail_fast=True,
            )
            del login_inputs
            self._check_login_error(login_soup)

        return login_resp.url, login_soup

    async def login_mode_stored_data(self) -> dict[str, Any]:
        """Login to Amazon using previously stored data."""
        if not self._session_state_data.login_stored_data:
            _LOGGER.debug(
                "Cannot find previous login data,\
                    use login_mode_interactive() method instead",
            )
            raise WrongMethod

        self._session_state_data.clear_login_password()
        _LOGGER.debug("Starting Amazon login with stored data")

        if not self._session_state_data.account_customer_id:
            await self.obtain_account_customer_id()

        # Register device capabilities each time as they can be updated over time
        await self._register_device_capabilities()

        return self._session_state_data.login_stored_data

    async def _get_alexa_domain(self) -> str:
        """Get the Alexa domain."""
        _LOGGER.debug("Retrieve Alexa domain")
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=URL.joinpath(self._session_state_data.alexa_website_url, URI_WELCOME),
        )
        json_data = await self._http_wrapper.response_to_json(raw_resp, "welcome")
        host = json_data.get(
            "alexaHostName", self._session_state_data.alexa_website_url.host
        )
        try:
            trusted_host = validate_hostname(host, allowed_hosts=ALEXA_HOSTS)
        except CannotConnect:
            trusted_host = None
        if trusted_host is None:
            raise CannotAuthenticate("Untrusted Amazon Alexa hostname")
        return trusted_host

    def _parse_refreshed_cookies(
        self, response: dict[str, Any]
    ) -> list[tuple[URL, dict[str, str]]]:
        """Validate all refreshed cookie groups before touching session state."""
        groups = response["response"]["tokens"]["cookies"]
        if not isinstance(groups, dict):
            raise TypeError("Invalid Amazon cookie response")
        if not groups:
            raise ValueError("Invalid Amazon cookie response")
        current = f"amazon.{self._session_state_data.domain}"
        allowed = {
            host
            for root in (current, "amazon.com")
            for host in (root, f"www.{root}", f"alexa.{root}")
        }
        result: list[tuple[URL, dict[str, str]]] = []
        for raw_domain, entries in groups.items():
            domain = validate_cookie_domain(raw_domain)
            if domain not in allowed:
                raise CannotConnect("Cookie domain outside current Amazon region")
            url = URL.build(scheme="https", host=f".{domain}")
            result.append((url, _parse_cookie_list(entries)))
        return result

    async def _refresh_auth_cookies(self) -> None:
        """Refresh cookies after validating the complete response."""
        refreshed, response = await self._http_wrapper.refresh_data(
            REFRESH_AUTH_COOKIES
        )
        if not refreshed:
            raise CannotAuthenticate("Unable to refresh Amazon cookies")
        try:
            groups = self._parse_refreshed_cookies(response)
        except (CannotConnect, KeyError, TypeError, ValueError, CookieError):
            groups = None
        if groups is None:
            raise CannotAuthenticate("Invalid Amazon cookie response")

        website_cookies: dict[str, str] = {}
        await self._http_wrapper.clear_cookies()
        for url, cookies in groups:
            for name, value in cookies.items():
                await self._http_wrapper.set_cookies({name: value}, url)
                website_cookies[name] = value
        stored = self._session_state_data.login_stored_data
        stored["website_cookies"] = website_cookies
        if "session-token" in website_cookies:
            stored["store_authentication_cookie"] = {
                "cookie": website_cookies["session-token"]
            }

    async def _domain_refresh_auth_cookies(self) -> None:
        """Refresh cookies after domain swap."""
        _LOGGER.debug("Refreshing auth cookies after domain change")

        # Get the new Alexa domain
        if (
            self._session_state_data.login_stored_data["customer_info"]["home_region"]
            == "FE"
        ):
            login_site = FE_SITE
        else:
            host = await self._get_alexa_domain()
            login_site = f"https://www.{host.removeprefix('alexa.')}"
        if (
            login_site != DEFAULT_SITE
            or str(self._session_state_data.retail_site_url) != DEFAULT_SITE
        ):
            _LOGGER.debug("Applying Amazon account region")
            self._session_state_data.country_specific_data(login_site)
            await self._http_wrapper.clear_csrf_cookie()
            await self._refresh_auth_cookies()

    async def obtain_account_customer_id(self) -> None:
        """Find account customer id."""
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=URL.joinpath(self._session_state_data.alexa_website_url, URI_USERS_ME),
        )

        json_data = await self._http_wrapper.response_to_json(raw_resp, "users/me")

        if not json_data.get("countryOfResidence"):
            raise MissingCountryError

        customer_id = json_data.get("id")
        if not isinstance(customer_id, str) or not customer_id.strip():
            raise CannotAuthenticate("Invalid Amazon account identifier")
        self._session_state_data.account_customer_id = customer_id
