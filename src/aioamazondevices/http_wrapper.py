# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""HTTP wrapper module for Amazon devices."""

import asyncio
import base64
import secrets
from http import HTTPMethod, HTTPStatus
from http.cookies import CookieError, SimpleCookie
from typing import Any, cast

import orjson
from aiohttp import (
    ClientError,
    ClientResponse,
    ClientSession,
    ContentTypeError,
)
from bs4 import BeautifulSoup
from langcodes import Language, standardize_tag
from yarl import URL

from . import __version__
from .const.http import (
    AMAZON_APP_BUNDLE_ID,
    AMAZON_APP_ID,
    AMAZON_APP_NAME,
    AMAZON_APP_VERSION,
    AMAZON_CLIENT_OS,
    AMAZON_DEVICE_SOFTWARE_VERSION,
    ARRAY_WRAPPER,
    CSRF_COOKIE,
    DEFAULT_HEADERS,
    HTTP_CONTENT_TYPE_JSON,
    HTTP_ERROR_199,
    HTTP_ERROR_299,
    REFRESH_ACCESS_TOKEN,
    REFRESH_AUTH_COOKIES,
    REQUEST_AGENT,
    URI_CAPABILITIES,
    URI_SIGNIN,
    URI_TOKEN,
)
from .exceptions import (
    CannotAuthenticate,
    CannotConnect,
    CannotRetrieveData,
)
from .security import (
    ALEXA_API_HOSTS,
    ALEXA_HOSTS,
    AMAZON_API_HOSTS,
    COMMUNICATION_HOSTS,
    COOKIE_DOMAINS,
    RETAIL_HOSTS,
    validate_cookie_domain,
    validate_https_url,
)
from .structures import AmazonSaveDataConfig
from .utils import _LOGGER

_MAX_REDIRECTS = 10
_REDIRECT_STATUSES = frozenset(
    {
        HTTPStatus.MOVED_PERMANENTLY,
        HTTPStatus.FOUND,
        HTTPStatus.SEE_OTHER,
        HTTPStatus.TEMPORARY_REDIRECT,
        HTTPStatus.PERMANENT_REDIRECT,
    }
)
_RETRY_STATUSES = frozenset(
    {
        HTTPStatus.TOO_MANY_REQUESTS,
        HTTPStatus.INTERNAL_SERVER_ERROR,
        HTTPStatus.SERVICE_UNAVAILABLE,
    }
)
_REQUEST_HOSTS = (
    RETAIL_HOSTS
    | ALEXA_HOSTS
    | AMAZON_API_HOSTS
    | ALEXA_API_HOSTS
    | COMMUNICATION_HOSTS
)
_UNSUPPORTED_HEADERS = frozenset(
    {"host", "cookie", "proxy-authorization", "content-length", "transfer-encoding"}
)
_SAFE_SESSION_REDIRECT_HEADERS = frozenset(
    {
        "user-agent",
        "accept",
        "accept-encoding",
        "accept-language",
        "accept-charset",
        "connection",
    }
)


class AmazonSessionStateData:
    """Amazon session state data class."""

    def __init__(
        self,
        login_site: str,
        login_email: str,
        login_password: str,
        login_data: dict[str, Any] | None = None,
    ) -> None:
        """Init state class."""
        self._login_email: str = login_email
        self._login_password: str = login_password
        self._login_stored_data: dict[str, Any] = login_data or {}
        self.country_specific_data(login_site)

    @property
    def country_code(self) -> str:
        """Return country code."""
        return self._country_code

    @property
    def domain(self) -> str:
        """Return domain."""
        return self._domain

    @property
    def alexa_website_url(self) -> URL:
        """Return Alexa website URL."""
        return URL.build(scheme="https", host=f"alexa.amazon.{self._domain}")

    @property
    def retail_site_url(self) -> URL:
        """Return Retail site URL."""
        return URL.build(scheme="https", host=f"www.amazon.{self._domain}")

    @property
    def global_amazon_api_url(self) -> URL:
        """Return Global Amazon API URL."""
        return URL.build(scheme="https", host="api.amazon.com")

    @property
    def global_alexa_api_url(self) -> URL:
        """Return Global Alexa API URL."""
        return URL.build(scheme="https", host="api.amazonalexa.com")

    @property
    def language(self) -> str:
        """Return language."""
        return self._language

    @property
    def login_email(self) -> str:
        """Return login email."""
        return self._login_email

    @property
    def login_password(self) -> str:
        """Return login password."""
        return self._login_password

    def clear_login_password(self) -> None:
        """Release the stored password reference after an interactive attempt."""
        self._login_password = ""

    @property
    def login_stored_data(self) -> dict[str, Any]:
        """Return login stored data."""
        return self._login_stored_data

    @login_stored_data.setter
    def login_stored_data(self, data: dict[str, Any]) -> None:
        """Set login stored data."""
        self._login_stored_data = data

    @property
    def account_customer_id(self) -> str | None:
        """Return account customer id."""
        return self._login_stored_data.get("account_customer_id")

    @account_customer_id.setter
    def account_customer_id(self, customer_id: str | None) -> None:
        """Set account customer id."""
        self._login_stored_data["account_customer_id"] = customer_id

    def country_specific_data(self, login_site: str) -> None:
        """Set country specific data."""
        site = validate_https_url(
            login_site, allowed_hosts=RETAIL_HOSTS, origin_only=True
        )
        domain = (site.raw_host or "").removeprefix("www.amazon.")
        country_code = domain.split(".")[-1] if domain != "com" else "us"

        lang_object = Language.make(territory=country_code.upper())
        lang_maximized = lang_object.maximize()

        self._country_code: str = country_code
        self._domain: str = domain
        language = f"{lang_maximized.language}-{lang_maximized.territory}"
        self._language: str = standardize_tag(language)

        _LOGGER.debug(
            "Initialize country <%s>: domain <amazon.%s>, language <%s>",
            country_code.upper(),
            self._domain,
            self._language,
        )


class AmazonHttpWrapper:
    """Amazon HTTP wrapper class."""

    def __init__(
        self,
        client_session: ClientSession,
        session_state_data: AmazonSessionStateData,
        save_data: AmazonSaveDataConfig,
    ) -> None:
        """Initialize HTTP wrapper."""
        self._session = client_session
        self._session_state_data: AmazonSessionStateData = session_state_data
        self._save_data = save_data

        self._csrf_cookie: str | None = None
        self._csrf_origin: URL | None = None
        self._cookies: dict[str, str] = self._build_init_cookies()

    @property
    def cookies(self) -> dict[str, str]:
        """Return the current cookies."""
        return self._cookies

    def _load_website_cookies(self, language: str) -> dict[str, str]:
        """Get website cookies, only called once logged in."""
        stored = self._session_state_data.login_stored_data
        website_cookies = stored.get("website_cookies")
        store_auth = stored.get("store_authentication_cookie")
        token = store_auth.get("cookie") if isinstance(store_auth, dict) else None
        if not isinstance(website_cookies, dict) or not isinstance(token, str):
            raise CannotAuthenticate("Invalid stored Amazon cookies")
        return {**website_cookies, "session-token": token, "lc-acbit": language}

    def _build_init_cookies(self) -> dict[str, str]:
        """Build initial cookies to prevent captcha in most cases."""
        token_bytes = secrets.token_bytes(313)
        frc = base64.b64encode(token_bytes).decode("ascii").rstrip("=")

        map_md_dict = {
            "device_user_dictionary": [],
            "device_registration_data": {
                "software_version": AMAZON_DEVICE_SOFTWARE_VERSION,
            },
            "app_identifier": {
                "app_version": AMAZON_APP_VERSION,
                "bundle_id": AMAZON_APP_BUNDLE_ID,
            },
        }
        map_md_str = orjson.dumps(map_md_dict).decode("utf-8")
        map_md = base64.b64encode(map_md_str.encode()).decode().rstrip("=")

        return {"amzn-app-id": AMAZON_APP_ID, "frc": frc, "map-md": map_md}

    async def _ignore_ap_signin_error(
        self, response: ClientResponse, initial_url: URL, *, redirected: bool
    ) -> bool:
        """Return true for the expected sign-in redirect to a missing page."""
        return (
            redirected
            and response.status == HTTPStatus.NOT_FOUND
            and initial_url.path == f"/{URI_SIGNIN}"
        )

    async def _ignore_capabilities_error(self, response: ClientResponse) -> bool:
        """Return true if error is due to capabilities endpoint."""
        # Endpoint SELF Capabilities replies with error 204
        return (
            response.url.path == f"/{URI_CAPABILITIES}"
            and response.status == HTTPStatus.NO_CONTENT
        )

    async def http_phrase_error(self, error: int) -> str:
        """Convert numeric error in human phrase."""
        if error == HTTP_ERROR_199:
            return "Miscellaneous Warning"

        if error == HTTP_ERROR_299:
            return "Miscellaneous Persistent Warning"

        try:
            return HTTPStatus(error).phrase
        except ValueError:
            return "Unknown HTTP status"

    async def refresh_data(self, data_type: str) -> tuple[bool, dict[str, Any]]:
        """Refresh data."""
        if not self._session_state_data.login_stored_data:
            _LOGGER.debug("No login data available, cannot refresh")
            return False, {}

        data = {
            "app_name": AMAZON_APP_NAME,
            "app_version": AMAZON_APP_VERSION,
            "di.sdk.version": "6.12.4",
            "source_token": self._session_state_data.login_stored_data["refresh_token"],
            "package_name": AMAZON_APP_BUNDLE_ID,
            "di.hw.version": "iPhone",
            "platform": "iOS",
            "requested_token_type": data_type,
            "source_token_type": "refresh_token",
            "di.os.name": "iOS",
            "di.os.version": AMAZON_CLIENT_OS,
            "current_version": "6.12.4",
            "previous_version": "6.12.4",
            "domain": self._session_state_data.retail_site_url.host,
        }

        if data_type == REFRESH_ACCESS_TOKEN:
            _LOGGER.debug("Amazon access token refresh requested")

        _, raw_resp = await self.session_request(
            method=HTTPMethod.POST,
            url=URL.joinpath(self._session_state_data.global_amazon_api_url, URI_TOKEN),
            input_data=data,
            json_data=False,
            fail_fast=True,
            follow_redirects=False,
        )

        if raw_resp.status != HTTPStatus.OK:
            _LOGGER.debug("Failed to refresh data")
            return False, {}

        json_response = await self.response_to_json(raw_resp, data_type)

        if (
            data_type == REFRESH_ACCESS_TOKEN
            and isinstance(new_token := json_response.get(REFRESH_ACCESS_TOKEN), str)
            and new_token.strip()
        ):
            self._session_state_data.login_stored_data[REFRESH_ACCESS_TOKEN] = new_token
            _LOGGER.debug("Amazon access token refresh response accepted")
            return True, json_response

        if data_type == REFRESH_AUTH_COOKIES:
            return True, json_response

        _LOGGER.debug("Unexpected refresh data response")
        return False, {}

    @staticmethod
    def _validate_request_url(url: URL) -> URL:
        """Validate the common HTTP transport destination set."""
        return validate_https_url(url, allowed_hosts=_REQUEST_HOSTS)

    def _request_headers(
        self, extended_headers: dict[str, str] | None
    ) -> dict[str, str]:
        headers = DEFAULT_HEADERS.copy()
        headers.update(
            {
                "User-Agent": REQUEST_AGENT["Browser"],
                "Accept-Language": self._session_state_data.language,
                "x-amzn-client": "github.com/chemelli74/aioamazondevices",
                "x-amzn-build-version": __version__,
            }
        )
        if extended_headers:
            headers.update(extended_headers)
        if any(
            key.lower() in _UNSUPPORTED_HEADERS
            for key in (*self._session.headers, *headers)
        ):
            raise CannotConnect("Unsupported Amazon request header")
        return headers

    async def _prepare_cookies(self) -> None:
        cookies = (
            self._load_website_cookies(self._session_state_data.language)
            if self._session_state_data.login_stored_data
            else self._cookies
        )
        await self.set_cookies(
            cookies,
            URL.build(
                scheme="https", host=f".amazon.{self._session_state_data.domain}"
            ),
        )
        if self._session_state_data.domain != "com":
            await self.set_cookies(
                cookies, URL.build(scheme="https", host=".amazon.com")
            )

    def _redirect_target(self, url: URL, location: str | None) -> URL:
        target = None
        if location:
            try:
                target = self._validate_request_url(url.join(URL(location)))
            except ValueError:
                target = None
        if target is None:
            raise CannotConnect("Invalid Amazon redirect")
        return target

    @staticmethod
    def _redirect_method(method: str, status: int) -> str:
        if (status == HTTPStatus.SEE_OTHER and method != HTTPMethod.HEAD) or (
            status in {HTTPStatus.MOVED_PERMANENTLY, HTTPStatus.FOUND}
            and method == HTTPMethod.POST
        ):
            return HTTPMethod.GET
        return method

    async def _request_with_redirects(  # noqa: PLR0913
        self,
        method: str,
        url: URL,
        data: dict[str, Any] | list[dict[str, Any]] | bytes | None,
        headers: dict[str, str],
        *,
        has_extended_headers: bool,
        follow_redirects: bool,
    ) -> tuple[ClientResponse, bool]:
        """Follow validated redirects only when explicitly permitted."""
        hop = 0
        while True:
            request_headers = headers.copy()
            if self._csrf_cookie and self._csrf_origin == url.origin():
                request_headers[CSRF_COOKIE] = self._csrf_cookie
            response = await self._session.request(
                method,
                url,
                data=data,
                headers=request_headers,
                allow_redirects=False,
                raise_for_status=False,
            )
            if response.status not in _REDIRECT_STATUSES:
                return response, hop > 0

            try:
                if hop == _MAX_REDIRECTS:
                    raise CannotConnect("Too many Amazon redirects")
                target = self._redirect_target(url, response.headers.get("Location"))
                next_method = self._redirect_method(method, response.status)
                if next_method != method:
                    data = None
                    headers = {
                        key: value
                        for key, value in headers.items()
                        if key.lower()
                        not in {"content-type", "content-length", "transfer-encoding"}
                    }
                if target.origin() != url.origin():
                    if (
                        url.raw_host in ALEXA_HOSTS
                        and target.raw_host in RETAIL_HOSTS
                        and target.path == f"/{URI_SIGNIN}"
                    ):
                        raise CannotAuthenticate("Amazon authentication required")
                    # Only retail navigation can cross origins. Never forward a body,
                    # caller-supplied headers or our CSRF header to another origin.
                    if (
                        url.raw_host not in RETAIL_HOSTS
                        or target.raw_host not in RETAIL_HOSTS
                        or next_method != HTTPMethod.GET
                        or data is not None
                        or has_extended_headers
                        or getattr(self._session, "auth", None) is not None
                        or self._session.trust_env
                        or any(
                            key.lower() not in _SAFE_SESSION_REDIRECT_HEADERS
                            for key in self._session.headers
                        )
                    ):
                        raise CannotConnect("Untrusted cross-origin Amazon redirect")
                    headers = self._request_headers(None)
                if not follow_redirects:
                    raise CannotConnect("Amazon redirect not followed")
                method, url = next_method, target
                hop += 1
            finally:
                response.release()

    async def _request_with_retries(  # noqa: PLR0913
        self,
        method: str,
        url: URL,
        data: dict[str, Any] | list[dict[str, Any]] | bytes | None,
        headers: dict[str, str],
        *,
        fail_fast: bool,
        has_extended_headers: bool,
        follow_redirects: bool,
    ) -> tuple[ClientResponse, bool]:
        for delay in () if fail_fast else (2, 5):
            response, redirected = await self._request_with_redirects(
                method,
                url,
                data,
                headers,
                has_extended_headers=has_extended_headers,
                follow_redirects=follow_redirects,
            )
            if response.status not in _RETRY_STATUSES:
                return response, redirected
            response.release()
            _LOGGER.debug("Sleeping before retrying Amazon API call")
            await asyncio.sleep(delay)
        return await self._request_with_redirects(
            method,
            url,
            data,
            headers,
            has_extended_headers=has_extended_headers,
            follow_redirects=follow_redirects,
        )

    async def _check_response_status(
        self, response: ClientResponse, initial_url: URL, *, redirected: bool
    ) -> None:
        if response.status == HTTPStatus.OK:
            return
        if response.status in {
            HTTPStatus.FORBIDDEN,
            HTTPStatus.PROXY_AUTHENTICATION_REQUIRED,
            HTTPStatus.UNAUTHORIZED,
        }:
            raise CannotAuthenticate(await self.http_phrase_error(response.status))
        if not await self._ignore_ap_signin_error(
            response, initial_url, redirected=redirected
        ) and not await self._ignore_capabilities_error(response):
            raise CannotRetrieveData(
                f"Request failed: {await self.http_phrase_error(response.status)}"
            )

    def _update_csrf_cookie(self, response: ClientResponse) -> None:
        cookie = response.cookies.get(CSRF_COOKIE)
        if cookie is None:
            return
        if cookie["domain"]:
            try:
                domain = validate_cookie_domain(cookie["domain"])
            except CannotConnect:
                return
            host = response.url.raw_host or ""
            if host != domain and not host.endswith(f".{domain}"):
                return
        self._csrf_cookie = cookie.value or None
        self._csrf_origin = response.url.origin() if self._csrf_cookie else None

    async def _save_diagnostics(self, response: ClientResponse) -> None:
        if self._save_data.callback:
            await self._save_data.callback(
                self._save_data.path,
                orjson.dumps({"status": response.status}).decode("ascii"),
                str(response.url.origin()),
                HTTP_CONTENT_TYPE_JSON,
            )

    async def session_request(  # noqa: PLR0913
        self,
        method: str,
        url: URL,
        input_data: dict[str, Any] | list[dict[str, Any]] | None = None,
        json_data: bool = False,
        extended_headers: dict[str, str] | None = None,
        *,
        fail_fast: bool = False,
        follow_redirects: bool = True,
    ) -> tuple[BeautifulSoup, ClientResponse]:
        """Return parsed HTML and a fully read response.

        Set fail_fast to disable status-based retries.
        Set follow_redirects to False to prevent redirect follow-up requests.
        Authentication redirects still raise CannotAuthenticate.
        """
        url = self._validate_request_url(url)
        method = method.upper()
        if method not in {
            HTTPMethod.GET,
            HTTPMethod.HEAD,
            HTTPMethod.POST,
            HTTPMethod.PUT,
            HTTPMethod.PATCH,
            HTTPMethod.DELETE,
            HTTPMethod.OPTIONS,
        }:
            raise CannotConnect("Unsupported Amazon request method")
        _LOGGER.debug("Request to Amazon origin %s", url.origin())
        headers = self._request_headers(extended_headers)
        if json_data:
            headers["Content-Type"] = "application/json; charset=utf-8"
        await self._prepare_cookies()
        try:
            response, redirected = await self._request_with_retries(
                method,
                url,
                orjson.dumps(input_data) if json_data else input_data,
                headers,
                fail_fast=fail_fast,
                has_extended_headers=bool(extended_headers),
                follow_redirects=follow_redirects,
            )
            try:
                await self._check_response_status(response, url, redirected=redirected)
                self._update_csrf_cookie(response)
                raw_content = await response.read()
            except BaseException:
                response.release()
                raise
        except (TimeoutError, ClientError, TypeError, ValueError):
            _LOGGER.debug("Amazon HTTP connection error")
        else:
            _LOGGER.debug("Amazon HTTP response status: %s", response.status)
            await self._save_diagnostics(response)
            return BeautifulSoup(raw_content or "", "html.parser"), response
        raise CannotConnect("Amazon HTTP connection error")

    async def response_to_json(
        self,
        raw_resp: ClientResponse,
        description: str,
        content_type: str | None = HTTP_CONTENT_TYPE_JSON,
    ) -> dict[str, Any]:
        """Convert response to JSON, without logging response data."""
        try:
            data = await raw_resp.json(loads=orjson.loads, content_type=content_type)
        except ContentTypeError:
            if URI_SIGNIN in raw_resp.url.path:
                error: Exception = CannotAuthenticate(
                    "Authentication failed, check credentials"
                )
            else:
                error = ValueError("Response not in JSON format")
        except (orjson.JSONDecodeError, UnicodeError):
            error = ValueError("Response with corrupted JSON format")
        else:
            return self._normalize_json(data, description)
        raise error

    @staticmethod
    def _normalize_json(data: Any, description: str) -> dict[str, Any]:  # noqa: ANN401
        if not data:
            if not isinstance(data, list):
                _LOGGER.warning("Empty JSON data received")
            return {}
        if isinstance(data, list):
            return {ARRAY_WRAPPER: data}
        if not isinstance(data, dict):
            raise ValueError("Expected JSON object or array")  # noqa: TRY004
        if description:
            _LOGGER.debug("Amazon JSON response parsed")
        return cast("dict[str, Any]", data)

    async def clear_cookies(self) -> None:
        """Clear session cookies."""
        self._session.cookie_jar.clear()
        await self.clear_csrf_cookie()

    async def clear_csrf_cookie(self) -> None:
        """Clear CSRF cookie."""
        self._csrf_cookie = None
        self._csrf_origin = None

    async def set_cookies(self, cookies: dict[str, str], domain_url: URL) -> None:
        """Set session cookies."""
        # Set an explicit domain attribute so cookies match all subdomains.
        # aiohttp 3.14.4 changed how it handles cookies domains
        domain = validate_cookie_domain(domain_url.raw_host)
        validate_https_url(
            domain_url.with_host(domain), allowed_hosts=COOKIE_DOMAINS, origin_only=True
        )
        current_domain = f"amazon.{self._session_state_data.domain}"
        if not any(
            domain == root or domain in {f"www.{root}", f"alexa.{root}"}
            for root in {current_domain, "amazon.com"}
        ):
            raise CannotConnect("Cookie domain outside current Amazon region")
        jar_cookies: SimpleCookie = SimpleCookie()
        try:
            for name, value in cookies.items():
                jar_cookies[name] = value
                jar_cookies[name]["domain"] = f".{domain}"
                jar_cookies[name]["path"] = "/"
                jar_cookies[name]["secure"] = True
        except (CookieError, TypeError, ValueError):
            raise CannotConnect("Invalid Amazon cookie data") from None
        self._session.cookie_jar.update_cookies(
            jar_cookies, URL.build(scheme="https", host=domain)
        )
