# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Regression tests for structured sensitive field redaction."""

from typing import Any

import pytest

from aioamazondevices.utils import scrub_fields

MARKER = "synthetic-marker"


@pytest.mark.parametrize(
    "key",
    [
        pytest.param("AUTHORIZATION", id="authorization"),
        pytest.param("access-token", id="access-token"),
        pytest.param("RefreshToken", id="refreshtoken"),
        pytest.param("Set-Cookie", id="set-cookie"),
        pytest.param("Cookie", id="cookie"),
        pytest.param("CsrfToken", id="csrftoken"),
        pytest.param("antiCsrfTokenA2z", id="anticsrftokena2z"),
        pytest.param(
            "openid.oa2.authorization_code", id="openid-oa2-authorization-code"
        ),
        pytest.param("OPENID.OA2.CODE_CHALLENGE", id="openid-oa2-code-challenge"),
        pytest.param("clientSecret", id="clientsecret"),
        pytest.param("LOGIN_PASSWORD", id="login-password"),
        pytest.param("encryptedPassword", id="encryptedpassword"),
        pytest.param("OTP", id="otp"),
        pytest.param("mfaCode", id="mfacode"),
        pytest.param("session-token", id="session-token"),
        pytest.param("x-adp-signature", id="x-adp-signature"),
        pytest.param("X-ADP-TOKEN", id="x-adp-token"),
        pytest.param("X-Amz-Access-Token", id="x-amz-access-token"),
        pytest.param("x-amzn-authorization", id="x-amzn-authorization"),
        pytest.param("devicePrivateKey", id="deviceprivatekey"),
        pytest.param("deviceSecret", id="devicesecret"),
        pytest.param("mac_dms", id="mac-dms"),
        pytest.param("identityToken", id="identitytoken"),
        pytest.param("idToken", id="idtoken"),
        pytest.param("proxyAuthorization", id="proxyauthorization"),
        pytest.param("bearerToken", id="bearertoken"),
        pytest.param("sessionId", id="sessionid"),
        pytest.param("signature", id="signature"),
        pytest.param("serialNumber", id="serialnumber"),
        pytest.param("deviceSerialNumber", id="deviceserialnumber"),
        pytest.param("endpointId", id="endpointid"),
        pytest.param("entityId", id="entityid"),
    ],
)
def test_scrub_sensitive_key_variants(key: str) -> None:
    """Redact sensitive field variants without mutating the source."""
    payload = {"nested": [{key: MARKER, "volume": 10}]}
    assert scrub_fields(payload) == {"nested": [{key: "[REDACTED]", "volume": 10}]}
    assert payload["nested"][0][key] == MARKER


def test_scrub_nested_account_fields() -> None:
    """Keep the existing masking policy for identifiers and email addresses."""
    payload = {
        "EMAIL": 42,
        "ACCOUNT_CUSTOMER_ID": "A1B2C3D4E5F6G7",
        "CustomerInfo": {"NAME": MARKER, "home_region": "EU"},
        "name": "volume",
    }
    assert scrub_fields(payload) == {
        "EMAIL": "[REDACTED]",
        "ACCOUNT_CUSTOMER_ID": "A1B********6G7",
        "CustomerInfo": {"NAME": "[REDACTED]", "home_region": "EU"},
        "name": "volume",
    }


def test_scrub_custom_fields() -> None:
    """Preserve the custom key and replacement contract, including nonstring keys."""
    assert scrub_fields(
        {1: {"My-Field": MARKER}, "volume": 10},
        {"my_field"},
        "hidden",
    ) == {1: {"My-Field": "hidden"}, "volume": 10}


def test_scrub_frozenset() -> None:
    """Preserve immutable container types."""
    assert scrub_fields(frozenset({"kept"})) == frozenset({"kept"})


def test_scrub_cyclic_data() -> None:
    """Replace deeply nested data rather than recurse without a limit."""
    payload: dict[str, Any] = {}
    payload["nested"] = payload
    result = scrub_fields(payload)
    for _ in range(32):
        result = result["nested"]
    assert result == "[REDACTED]"
    assert payload["nested"] is payload
