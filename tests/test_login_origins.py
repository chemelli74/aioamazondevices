# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for trusted Amazon login origins."""

import pytest
from yarl import URL

from aioamazondevices.exceptions import CannotConnect
from aioamazondevices.http_wrapper import AmazonSessionStateData
from aioamazondevices.security import RETAIL_HOSTS, validate_https_url

from .const import TEST_EMAIL, TEST_PASSWORD


@pytest.mark.parametrize(
    ("site", "domain"),
    [
        pytest.param("https://www.amazon.com", "com", id="us"),
        pytest.param("https://WWW.AMAZON.DE:443/", "de", id="de"),
        pytest.param("https://www.amazon.co.uk", "co.uk", id="uk"),
        pytest.param("https://www.amazon.co.jp", "co.jp", id="jp"),
        pytest.param("https://www.amazon.com.au", "com.au", id="au"),
        pytest.param("https://www.amazon.com.br", "com.br", id="br"),
        pytest.param("https://www.amazon.com.be", "com.be", id="be"),
        pytest.param("https://www.amazon.com.mx", "com.mx", id="mx"),
        pytest.param("https://www.amazon.com.tr", "com.tr", id="tr"),
        pytest.param("https://www.amazon.co.za", "co.za", id="za"),
        pytest.param("https://www.amazon.ca", "ca", id="ca"),
        pytest.param("https://www.amazon.es", "es", id="es"),
        pytest.param("https://www.amazon.fr", "fr", id="fr"),
        pytest.param("https://www.amazon.in", "in", id="in"),
        pytest.param("https://www.amazon.it", "it", id="it"),
    ],
)
def test_trusted_login_origin(site: str, domain: str) -> None:
    """Derive retail and Alexa addresses from a supported HTTPS origin."""
    state = AmazonSessionStateData(site, TEST_EMAIL, TEST_PASSWORD)

    assert state.domain == domain
    assert state.retail_site_url == URL(f"https://www.amazon.{domain}")
    assert state.alexa_website_url == URL(f"https://alexa.amazon.{domain}")


@pytest.mark.parametrize(
    "site",
    [
        pytest.param("http://www.amazon.com", id="plain-http"),
        pytest.param("https://example.invalid", id="foreign-host"),
        pytest.param("https://www.amazon.com.example.invalid", id="host-suffix"),
        pytest.param("https://www.amazon.com:444", id="nonstandard-port"),
        pytest.param("https://user@www.amazon.com", id="userinfo"),
        pytest.param("https://www.amazon.com/path", id="path"),
        pytest.param("https://www.amazon.com?x=1", id="query"),
        pytest.param("https://www.amazon.com#fragment", id="fragment"),
        pytest.param("https://www.amazon.com.", id="trailing-dot"),
        pytest.param("https://alexa.amazon.com", id="wrong-role"),
        pytest.param("https://[invalid", id="malformed-url"),
    ],
)
def test_untrusted_login_origin(site: str) -> None:
    """Reject invalid configuration before deriving network destinations."""
    with pytest.raises(CannotConnect, match=r"^Untrusted Amazon URL$"):
        AmazonSessionStateData(site, TEST_EMAIL, TEST_PASSWORD)


def test_invalid_region_change_keeps_current_state() -> None:
    """An invalid region change must not overwrite existing state."""
    state = AmazonSessionStateData("https://www.amazon.com", TEST_EMAIL, TEST_PASSWORD)

    with pytest.raises(CannotConnect, match=r"^Untrusted Amazon URL$"):
        state.country_specific_data("https://example.invalid")

    assert state.domain == "com"
    assert state.retail_site_url == URL("https://www.amazon.com")


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(None, id="none"),
        pytest.param(123, id="integer"),
    ],
)
def test_invalid_login_origin_type(value: object) -> None:
    """Reject values that are not strings or URLs."""
    with pytest.raises(CannotConnect, match=r"^Untrusted Amazon URL$"):
        validate_https_url(value, allowed_hosts=RETAIL_HOSTS)
