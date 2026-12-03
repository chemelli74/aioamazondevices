# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Validate trusted Amazon network destinations."""

from yarl import URL

from .exceptions import CannotConnect

_HTTPS_PORT = 443

MARKETPLACE_DOMAINS = frozenset(
    {
        "amazon.ca",
        "amazon.co.jp",
        "amazon.co.uk",
        "amazon.com",
        "amazon.com.au",
        "amazon.com.br",
        "amazon.de",
        "amazon.es",
        "amazon.fr",
        "amazon.in",
        "amazon.it",
    }
)
RETAIL_HOSTS = frozenset(f"www.{domain}" for domain in MARKETPLACE_DOMAINS)
ALEXA_HOSTS = frozenset(f"alexa.{domain}" for domain in MARKETPLACE_DOMAINS)
AMAZON_API_HOSTS = frozenset({"api.amazon.com"})
ALEXA_API_HOSTS = frozenset({"api.amazonalexa.com"})
COMMUNICATION_HOSTS = frozenset({"alexa-comms-mobile-service.amazon.com"})
AVS_HOSTS = frozenset(
    {
        "bob-dispatch-prod-eu.amazon.com",
        "bob-dispatch-prod-fe.amazon.com",
        "bob-dispatch-prod-na.amazon.com",
    }
)
COOKIE_DOMAINS = MARKETPLACE_DOMAINS | RETAIL_HOSTS | ALEXA_HOSTS


def validate_hostname(value: object, *, allowed_hosts: frozenset[str]) -> str:
    """Return a canonical hostname from a trusted host set."""
    if not isinstance(value, str) or not value.isascii():
        raise CannotConnect("Untrusted Amazon hostname")

    host = value.lower()
    if host not in allowed_hosts:
        raise CannotConnect("Untrusted Amazon hostname")

    return host


def validate_https_url(
    value: object,
    *,
    allowed_hosts: frozenset[str],
    origin_only: bool = False,
) -> URL:
    """Return a validated HTTPS URL for the selected destination role."""
    if not isinstance(value, (str, URL)):
        raise CannotConnect("Untrusted Amazon URL")

    try:
        url = URL(value)
        port = url.port
    except ValueError:
        url = None
        port = None

    if (
        url is None
        or url.scheme != "https"
        or url.raw_host not in allowed_hosts
        or port != _HTTPS_PORT
        or url.raw_user is not None
        or url.raw_password is not None
    ):
        raise CannotConnect("Untrusted Amazon URL")

    if origin_only and (url.raw_path != "/" or url.query_string or url.fragment):
        raise CannotConnect("Untrusted Amazon URL")

    return url


def validate_cookie_domain(value: object) -> str:
    """Return a trusted cookie domain without its optional leading dot."""
    if not isinstance(value, str):
        raise CannotConnect("Untrusted Amazon cookie domain")

    return validate_hostname(value.removeprefix("."), allowed_hosts=COOKIE_DOMAINS)
