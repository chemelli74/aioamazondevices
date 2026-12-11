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
        "amazon.co.za",
        "amazon.com",
        "amazon.com.au",
        "amazon.com.be",
        "amazon.com.br",
        "amazon.com.mx",
        "amazon.com.tr",
        "amazon.de",
        "amazon.es",
        "amazon.fr",
        "amazon.in",
        "amazon.it",
    }
)
RETAIL_HOSTS = frozenset(f"www.{domain}" for domain in MARKETPLACE_DOMAINS)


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
