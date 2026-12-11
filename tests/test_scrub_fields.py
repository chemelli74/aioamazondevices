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
        pytest.param("antiCsrfTokenA2z", id="anticsrftokena2z"),
        pytest.param("AuthorizationCode", id="authorization-code"),
        pytest.param("Code-Verifier", id="code-verifier"),
        pytest.param("PASSWORD", id="password"),
        pytest.param("OTP_CODE", id="otp-code"),
        pytest.param("DEVICE-PRIVATE-KEY", id="device-private-key"),
        pytest.param("ADP.TOKEN", id="adp-token"),
        pytest.param("WebsiteCookies", id="website-cookies"),
        pytest.param("StoreAuthenticationCookie", id="store-authentication-cookie"),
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
        "CUSTOMER_ID": "A1B2C3D4E5F6G7",
        "CustomerInfo": {"NAME": MARKER, "home_region": "EU"},
        "name": "volume",
    }
    assert scrub_fields(payload) == {
        "EMAIL": "[REDACTED]",
        "CUSTOMER_ID": "A1B********6G7",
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


def test_scrub_preserves_device_identifiers() -> None:
    """Keep identifiers needed to correlate devices and events in logs."""
    payload = {
        "serialNumber": "device-1",
        "deviceSerialNumber": "device-2",
        "device_serial": "device-3",
        "serial_number": "device-4",
        "device_serial_number": "device-5",
        "endpointId": "endpoint-1",
        "endpoint_id": "endpoint-2",
        "entityId": "entity-1",
        "entity_id": "entity-2",
        "nested": [{"deviceSerialNumber": "device-6", "accessToken": MARKER}],
    }
    expected = {
        **payload,
        "nested": [{"deviceSerialNumber": "device-6", "accessToken": "[REDACTED]"}],
    }
    assert scrub_fields(payload) == expected
    assert payload["nested"] == [
        {"deviceSerialNumber": "device-6", "accessToken": MARKER}
    ]


def test_scrub_registration_token_structure() -> None:
    """Redact known authentication fields in a registration-shaped response."""
    payload = {
        "response": {
            "success": {
                "tokens": {
                    "mac_dms": {"adp_token": MARKER, "device_private_key": MARKER},
                    "bearer": {"access_token": MARKER, "refresh_token": MARKER},
                    "store_authentication_cookie": {"cookie": MARKER},
                    "website_cookies": [{"Name": "session-token", "Value": MARKER}],
                }
            }
        }
    }
    assert scrub_fields(payload) == {
        "response": {
            "success": {
                "tokens": {
                    "mac_dms": {
                        "adp_token": "[REDACTED]",
                        "device_private_key": "[REDACTED]",
                    },
                    "bearer": {
                        "access_token": "[REDACTED]",
                        "refresh_token": "[REDACTED]",
                    },
                    "store_authentication_cookie": "[REDACTED]",
                    "website_cookies": "[REDACTED]",
                }
            }
        }
    }


def test_scrub_cyclic_data() -> None:
    """Replace deeply nested data rather than recurse without a limit."""
    payload: dict[str, Any] = {}
    payload["nested"] = payload
    result = scrub_fields(payload)
    for _ in range(32):
        result = result["nested"]
    assert result == "[REDACTED]"
    assert payload["nested"] is payload
