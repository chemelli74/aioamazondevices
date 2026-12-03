# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for trusted Amazon network destinations."""

import pytest
from yarl import URL

from aioamazondevices.exceptions import CannotConnect
from aioamazondevices.security import (
    ALEXA_API_HOSTS,
    ALEXA_HOSTS,
    AMAZON_API_HOSTS,
    AVS_HOSTS,
    COMMUNICATION_HOSTS,
    RETAIL_HOSTS,
    validate_cookie_domain,
    validate_hostname,
    validate_https_url,
)


@pytest.mark.parametrize(
    ("host", "allowed_hosts"),
    [
        ("www.amazon.com", RETAIL_HOSTS),
        ("www.amazon.de", RETAIL_HOSTS),
        ("www.amazon.co.uk", RETAIL_HOSTS),
        ("www.amazon.co.jp", RETAIL_HOSTS),
        ("www.amazon.com.au", RETAIL_HOSTS),
        ("www.amazon.com.br", RETAIL_HOSTS),
        ("www.amazon.ca", RETAIL_HOSTS),
        ("www.amazon.es", RETAIL_HOSTS),
        ("www.amazon.fr", RETAIL_HOSTS),
        ("www.amazon.in", RETAIL_HOSTS),
        ("www.amazon.it", RETAIL_HOSTS),
        ("alexa.amazon.de", ALEXA_HOSTS),
        ("api.amazon.com", AMAZON_API_HOSTS),
        ("api.amazonalexa.com", ALEXA_API_HOSTS),
        ("alexa-comms-mobile-service.amazon.com", COMMUNICATION_HOSTS),
        ("bob-dispatch-prod-eu.amazon.com", AVS_HOSTS),
        ("bob-dispatch-prod-fe.amazon.com", AVS_HOSTS),
        ("bob-dispatch-prod-na.amazon.com", AVS_HOSTS),
    ],
)
def test_validate_https_url_trusted(host: str, allowed_hosts: frozenset[str]) -> None:
    """Accept only known HTTPS destinations for the selected role."""
    url = URL(f"https://{host}/")
    assert validate_https_url(url, allowed_hosts=allowed_hosts) == url
    assert validate_https_url(str(url), allowed_hosts=allowed_hosts) == url


def test_validate_https_url_preserves_request() -> None:
    """Keep the trusted request path and query unchanged."""
    url = URL("https://WWW.AMAZON.DE:443/ap/signin?test=1")
    assert validate_https_url(url, allowed_hosts=RETAIL_HOSTS) == url


@pytest.mark.parametrize(
    "value",
    [
        None,
        42,
        "http://www.amazon.de",
        "/ap/signin",
        "//www.amazon.de/ap/signin",
        "https://example.invalid",
        "https://www.amazon.de.example.invalid",
        "https://www.amazon.de.",
        "https://www.amazon.de@example.invalid",
        "https://user@www.amazon.de",
        "https://:synthetic-marker@www.amazon.de",
        "https://www.amazon.de:444",
        "https://www.amazon.de:0",
        "https://www.amazon.de:99999",
        "https://[invalid",
        "https://127.0.0.1",
        "https://alexa.amazon.de",
        "https://api.amazon.com",
        "https://bob-dispatch-prod-eu.amazon.com",
        "https://example.invalid/?test=synthetic-marker",
    ],
)
def test_validate_https_url_untrusted(value: object) -> None:
    """Reject unsafe URLs without echoing their contents."""
    with pytest.raises(CannotConnect) as error:
        validate_https_url(value, allowed_hosts=RETAIL_HOSTS)

    assert str(error.value) == "Untrusted Amazon URL"
    assert error.value.__context__ is None


def test_validate_https_url_origin() -> None:
    """Accept a trusted origin without a request path or query."""
    url = URL("https://www.amazon.de")
    assert validate_https_url(url, allowed_hosts=RETAIL_HOSTS, origin_only=True) == url


@pytest.mark.parametrize("suffix", ["/path", "?test=1", "#fragment"])
def test_validate_https_url_reject_non_origin(suffix: str) -> None:
    """Reject paths, queries and fragments when only an origin is expected."""
    with pytest.raises(CannotConnect, match=r"^Untrusted Amazon URL$"):
        validate_https_url(
            f"https://www.amazon.de{suffix}",
            allowed_hosts=RETAIL_HOSTS,
            origin_only=True,
        )


def test_validate_hostname_trusted() -> None:
    """Normalize a trusted hostname without accepting a URL."""
    assert (
        validate_hostname("ALEXA.AMAZON.DE", allowed_hosts=ALEXA_HOSTS)
        == "alexa.amazon.de"
    )


@pytest.mark.parametrize(
    "value", [None, "https://alexa.amazon.de", "alexa.amazon.de.", "alexa.amazön.de"]
)
def test_validate_hostname_untrusted(value: object) -> None:
    """Reject invalid or untrusted hostnames."""
    with pytest.raises(CannotConnect, match=r"^Untrusted Amazon hostname$"):
        validate_hostname(value, allowed_hosts=ALEXA_HOSTS)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (".amazon.de", "amazon.de"),
        ("AMAZON.COM", "amazon.com"),
        (".amazon.co.uk", "amazon.co.uk"),
        ("www.amazon.com", "www.amazon.com"),
        (".alexa.amazon.de", "alexa.amazon.de"),
    ],
)
def test_validate_cookie_domain_trusted(value: str, expected: str) -> None:
    """Normalize known cookie domains without broadening their scope."""
    assert validate_cookie_domain(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        None,
        "..amazon.de",
        ".com",
        ".co.uk",
        "amazon.de.example.invalid",
        "amazon.de:443",
        "https://amazon.de",
        "api.amazonalexa.com",
        "amazon.de.",
    ],
)
def test_validate_cookie_domain_untrusted(value: object) -> None:
    """Reject foreign domains, public suffixes and malformed domains."""
    with pytest.raises(CannotConnect):
        validate_cookie_domain(value)
