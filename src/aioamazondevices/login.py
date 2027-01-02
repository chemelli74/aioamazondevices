# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Login module for Amazon devices."""

import asyncio
import base64
import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from http import HTTPMethod, HTTPStatus
from typing import Any, cast

from bs4 import BeautifulSoup, Tag
from yarl import URL

from .capabilities import DEVICE_CAPABILITIES
from .const.http import (
    AMAZON_APP_VERSION,
    AMAZON_CLIENT_OS,
    AMAZON_DEVICE_TYPE,
    CODEPAIR_DEFAULT_POLLING_INTERVAL,
    CODEPAIR_DURATION,
    CODEPAIR_LENGTH,
    DEFAULT_SITE,
    FE_SITE,
    LIBRARY_APP_NAME,
    REFRESH_ACCESS_TOKEN,
    REFRESH_AUTH_COOKIES,
    URI_CAPABILITIES,
    URI_CODE,
    URI_CREATE_CODEPAIR,
    URI_REGISTER,
    URI_SIGNIN,
    URI_USERS_ME,
    URI_WELCOME,
)
from .exceptions import (
    CannotAuthenticate,
    CannotConnect,
    CannotRegisterDevice,
    MissingCountryError,
    TemporarilyUnavailable,
    WrongMethod,
)
from .http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from .structures import AmazonCodePair
from .utils import _LOGGER, obfuscate_email, scrub_fields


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
            "openid.return_to": "https://www.amazon.com/ap/maplanding",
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
        return url.with_query(oauth_params)

    def _get_inputs_from_soup(self, soup: BeautifulSoup) -> dict[str, str]:
        """Extract hidden form input fields from a Amazon login page."""
        form = soup.find("form", {"name": "signIn"}) or soup.find("form")

        if not isinstance(form, Tag):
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
        _LOGGER.debug("Get request data from HTML source")
        form = soup.find("form", {"name": "signIn"}) or soup.find("form")
        if isinstance(form, Tag):
            method = form.get("method")
            url = form.get("action")
            if isinstance(method, str) and isinstance(url, str):
                # Form action may be relative to the page it was served from
                return method, base_url.join(URL(url))
        raise CannotAuthenticate("Unable to extract form data from response")

    def _check_login_error(self, soup: BeautifulSoup) -> None:
        """Raise if the login page reports an error (wrong email, OTP, etc.)."""
        for box_id in ("auth-error-message-box", "auth-warning-message-box"):
            if box := soup.find(id=box_id):
                message = " ".join(box.get_text().split())
                _LOGGER.debug("Login error reported by Amazon: %s", message)
                raise CannotAuthenticate(message)

    def _extract_code_from_url(self, url: URL) -> str:
        """Extract the access token from url query after login."""
        code: str | None = url.query.get("openid.oa2.authorization_code")
        if code is None:
            raise CannotAuthenticate(
                f"Unable to extract authorization code from url: {url}"
            )
        return code

    def _build_register_body(self, auth_data: dict[str, Any]) -> dict[str, Any]:
        """Build the request payload for device registration."""
        return {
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
                    f"%FIRST_NAME%\u0027s%DUPE_STRATEGY_1ST%{LIBRARY_APP_NAME}"
                ),
                "os_version": AMAZON_CLIENT_OS,
                "device_serial": self._serial,
                "device_model": "iPhone",
                "app_name": LIBRARY_APP_NAME,
                "software_version": "1",
            },
            "auth_data": auth_data,
            "user_context_map": {"frc": self._http_wrapper.cookies["frc"]},
            "requested_token_type": [
                "bearer",
                "mac_dms",
                "website_cookies",
                "store_authentication_cookie",
            ],
        }

    async def _register_device_with_auth_data(
        self,
        auth_data: dict[str, Any],
    ) -> dict[str, Any]:
        """Register a dummy Alexa device with the given auth_data."""
        body = self._build_register_body(auth_data)

        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.POST,
            url=URL.joinpath(
                self._session_state_data.global_amazon_api_url, URI_REGISTER
            ),
            input_data=body,
            json_data=True,
        )
        resp_json = await self._http_wrapper.response_to_json(raw_resp, "register")

        if raw_resp.status != HTTPStatus.OK:
            msg = resp_json["response"]["error"]["message"]
            _LOGGER.error(
                "Cannot register device for %s: %s",
                obfuscate_email(self._session_state_data.login_email),
                msg,
            )
            raise CannotRegisterDevice(
                f"{await self._http_wrapper.http_phrase_error(raw_resp.status)}: {msg}"
            )

        success_response = resp_json["response"]["success"]

        tokens = success_response["tokens"]
        adp_token = tokens["mac_dms"]["adp_token"]
        device_private_key = tokens["mac_dms"]["device_private_key"]
        store_authentication_cookie = tokens["store_authentication_cookie"]
        access_token = tokens["bearer"]["access_token"]
        refresh_token = tokens["bearer"]["refresh_token"]
        expires_s = int(tokens["bearer"]["expires_in"])
        expires = (datetime.now(UTC) + timedelta(seconds=expires_s)).timestamp()

        extensions = success_response["extensions"]
        device_info = extensions["device_info"]
        customer_info = extensions["customer_info"]

        website_cookies = {}
        for cookie in tokens["website_cookies"]:
            website_cookies[cookie["Name"]] = cookie["Value"].replace(r'"', r"")

        login_data = {
            "adp_token": adp_token,
            "device_private_key": device_private_key,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires": expires,
            "website_cookies": website_cookies,
            "store_authentication_cookie": store_authentication_cookie,
            "device_info": device_info,
            "customer_info": customer_info,
        }
        _LOGGER.info("Register device: %s", scrub_fields(login_data))
        return login_data

    async def _register_device(
        self,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Register a dummy Alexa device."""
        authorization_code: str = data["authorization_code"]
        code_verifier: bytes = data["code_verifier"]

        auth_data = {
            "use_global_authentication": "true",
            "client_id": self._build_client_id(),
            "authorization_code": authorization_code,
            "code_verifier": code_verifier.decode(),
            "code_algorithm": "SHA-256",
            "client_domain": "DeviceLegacy",
        }
        return await self._register_device_with_auth_data(auth_data)

    async def _register_device_capabilities(self) -> None:
        """Register device capabilities."""
        _LOGGER.debug("Device capabilities for HTTP2: started registration")

        _, json_token_resp = await self._http_wrapper.refresh_data(REFRESH_ACCESS_TOKEN)
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.PUT,
            url=URL.joinpath(
                self._session_state_data.global_alexa_api_url, URI_CAPABILITIES
            ),
            input_data=DEVICE_CAPABILITIES,
            json_data=True,
            extended_headers={
                "Authorization": f"Bearer {json_token_resp.get(REFRESH_ACCESS_TOKEN)}"
            },
        )

        if raw_resp.status != HTTPStatus.NO_CONTENT:
            raise CannotRegisterDevice(
                f"Register capabilities returned {raw_resp.status} (expected 204)"
            )

        _LOGGER.debug("Device capabilities for HTTP2: completed registration")

    async def _finalize_login(self, login_data: dict[str, Any]) -> dict[str, Any]:
        """Finish post-registration login setup."""
        self._session_state_data.login_stored_data = login_data

        await self._domain_refresh_auth_cookies()

        await self._register_device_capabilities()

        await self.obtain_account_customer_id()

        self._session_state_data.login_stored_data.update(
            {"site": self._session_state_data.retail_site_url.human_repr().rstrip("/")}
        )

        return self._session_state_data.login_stored_data

    async def login_mode_interactive(self, otp_code: str) -> dict[str, Any]:
        """Login to Amazon interactively via OTP."""
        _LOGGER.debug(
            "Logging-in for %s [otp code: %s]",
            obfuscate_email(self._session_state_data.login_email),
            bool(otp_code),
        )

        device_login_data = await self._login_mode_interactive_oauth(otp_code)

        login_data = await self._register_device(device_login_data)
        return await self._finalize_login(login_data)

    async def login_mode_codepair_start(self) -> AmazonCodePair:
        """Start device-code (codepair) login and return the user code."""
        _LOGGER.debug("Requesting device-code pair from Amazon")

        body = {
            "code_data": {
                "device_serial": self._serial,
                "device_type": AMAZON_DEVICE_TYPE,
                "domain": "Device",
            },
            "code_properties": {
                "code_duration": str(CODEPAIR_DURATION),
                "code_length": str(CODEPAIR_LENGTH),
            },
        }

        requested_at = datetime.now(UTC)
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.POST,
            url=URL.joinpath(
                self._session_state_data.global_amazon_api_url, URI_CREATE_CODEPAIR
            ),
            input_data=body,
            json_data=True,
        )
        resp_json = await self._http_wrapper.response_to_json(
            raw_resp, "create_codepair"
        )

        public_code = resp_json.get("public_code")
        private_code = resp_json.get("private_code")
        if not isinstance(public_code, str) or not isinstance(private_code, str):
            raise CannotRegisterDevice(
                "Invalid create/codepair response: missing public_code or private_code"
            )

        expires_at = requested_at + timedelta(
            seconds=int(resp_json.get("expires_in", CODEPAIR_DURATION))
        )
        polling_interval = int(
            resp_json.get(
                "polling_interval_in_seconds", CODEPAIR_DEFAULT_POLLING_INTERVAL
            )
        )
        verification_uri = str(
            URL.joinpath(self._session_state_data.retail_site_url, URI_CODE)
        )

        return AmazonCodePair(
            public_code=public_code,
            private_code=private_code,
            verification_uri=verification_uri,
            expires_at=expires_at,
            polling_interval=polling_interval,
        )

    async def login_mode_codepair_complete(
        self, code_pair: AmazonCodePair
    ) -> dict[str, Any]:
        """Poll until the user confirms the codepair and finish device registration."""
        _LOGGER.debug("Polling Amazon for device-code confirmation")

        auth_data = {
            "code_pair": {
                "public_code": code_pair.public_code,
                "private_code": code_pair.private_code,
            },
            "use_global_authentication": "true",
        }

        while (
            remaining := (code_pair.expires_at - datetime.now(UTC)).total_seconds()
        ) > 0:
            try:
                login_data = await asyncio.wait_for(
                    self._register_device_with_auth_data(auth_data),
                    timeout=remaining,
                )
            except (
                CannotAuthenticate,
                CannotConnect,
                TemporarilyUnavailable,
                TimeoutError,
            ) as exc:
                _LOGGER.debug("Device code not confirmed yet: %s", repr(exc))
                remaining = (code_pair.expires_at - datetime.now(UTC)).total_seconds()
                await asyncio.sleep(min(code_pair.polling_interval, max(remaining, 0)))
            else:
                return await self._finalize_login(login_data)

        raise CannotAuthenticate("Device code expired before confirmation")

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

        if not login_soup.find("input", id="auth-mfa-otpcode"):
            # e.g. captcha, email verification or an unsupported MFA method
            title = login_soup.title.get_text(strip=True) if login_soup.title else ""
            _LOGGER.debug(
                'Cannot find "auth-mfa-otpcode" in html source [%s]', login_url
            )
            raise CannotAuthenticate(
                f"Unexpected login page '{title or 'unknown'}', expected OTP code entry"
            )

        login_method, login_url = self._get_request_from_soup(login_soup, login_url)

        login_inputs = self._get_inputs_from_soup(login_soup)
        login_inputs["otpCode"] = otp_code
        login_inputs["mfaSubmit"] = "Submit"
        login_inputs["rememberDevice"] = "false"

        login_soup, login_resp = await self._http_wrapper.session_request(
            method=login_method,
            url=login_url,
            input_data=login_inputs,
        )
        _LOGGER.debug("Login response url:%s", login_resp.url)

        try:
            authcode = self._extract_code_from_url(login_resp.url)
        except CannotAuthenticate:
            # Prefer Amazon's own message (e.g. invalid OTP) when available
            self._check_login_error(login_soup)
            raise
        _LOGGER.debug("Login extracted authcode: %s", authcode)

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

        # Email and password are now collected on separate pages
        for field, value in (
            ("email", self._session_state_data.login_email),
            ("password", self._session_state_data.login_password),
        ):
            # Stop if Amazon returned a different page (captcha, verification...)
            if not login_soup.find("input", {"name": field}):
                _LOGGER.debug("Login page does not ask for %s", field)
                break

            login_method, login_url = self._get_request_from_soup(
                login_soup, login_resp.url
            )
            login_inputs = self._get_inputs_from_soup(login_soup)
            login_inputs[field] = value

            _LOGGER.debug("Submit %s at %s", field, login_url)
            login_soup, login_resp = await self._http_wrapper.session_request(
                method=login_method,
                url=login_url,
                input_data=login_inputs,
            )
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

        _LOGGER.debug(
            "Logging-in for %s with stored data",
            obfuscate_email(self._session_state_data.login_email),
        )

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
        return cast(
            "str",
            json_data.get(
                "alexaHostName", self._session_state_data.alexa_website_url.host
            ),
        )

    async def _refresh_auth_cookies(self) -> None:
        """Refresh cookies after domain swap."""
        _, json_token_resp = await self._http_wrapper.refresh_data(REFRESH_AUTH_COOKIES)

        # Need to take cookies from response and create them as cookies
        website_cookies = self._session_state_data.login_stored_data[
            "website_cookies"
        ] = {}
        await self._http_wrapper.clear_cookies()

        cookie_json = json_token_resp["response"]["tokens"]["cookies"]
        for cookie_domain in cookie_json:
            for cookie in cookie_json[cookie_domain]:
                new_cookie_value = cookie["Value"].replace(r'"', r"")
                new_cookie = {cookie["Name"]: new_cookie_value}
                await self._http_wrapper.set_cookies(
                    new_cookie, URL.build(scheme="https", host=cookie_domain)
                )
                website_cookies.update(new_cookie)
                if cookie["Name"] == "session-token":
                    self._session_state_data.login_stored_data[
                        "store_authentication_cookie"
                    ] = {"cookie": new_cookie_value}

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
            login_site = (await self._get_alexa_domain()).replace(
                "alexa", "https://www"
            )
        if login_site != DEFAULT_SITE:
            _LOGGER.debug("User domain changed to %s", login_site)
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

        self._session_state_data.account_customer_id = json_data["id"]
