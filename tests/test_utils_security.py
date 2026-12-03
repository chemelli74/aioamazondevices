# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Security regression tests for utility helpers."""

from typing import Any

import pytest

from aioamazondevices.const.http import ARRAY_WRAPPER
from aioamazondevices.exceptions import CannotRetrieveData
from aioamazondevices.utils import (
    check_and_log_graphql_errors,
    http2_extract_json_from_part,
    http2_parse_boundary_delimiter,
    scrub_fields,
    validate_graphql_endpoint_shape,
)

MARKER = "synthetic-marker"


@pytest.mark.parametrize(
    "key",
    [
        "AUTHORIZATION",
        "access-token",
        "RefreshToken",
        "Set-Cookie",
        "Cookie",
        "CsrfToken",
        "antiCsrfTokenA2z",
        "openid.oa2.authorization_code",
        "OPENID.OA2.CODE_CHALLENGE",
        "clientSecret",
        "LOGIN_PASSWORD",
        "encryptedPassword",
        "OTP",
        "mfaCode",
        "session-token",
        "x-adp-signature",
        "X-ADP-TOKEN",
        "X-Amz-Access-Token",
        "x-amzn-authorization",
        "devicePrivateKey",
        "deviceSecret",
        "mac_dms",
        "identityToken",
        "idToken",
        "proxyAuthorization",
        "bearerToken",
        "sessionId",
        "signature",
        "serialNumber",
        "deviceSerialNumber",
        "endpointId",
        "entityId",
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


@pytest.mark.parametrize(
    "part",
    [
        b"Content-Type: text/plain\r\n\r\nsynthetic-marker",
        b"Content-Type: application/json\r\n\r\n{synthetic-marker",
        b'Content-Type: application/json\r\n\r\n["synthetic-marker"]',
    ],
)
def test_multipart_failure_does_not_log_payload(
    part: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    """Malformed MIME parts never appear in logs or tracebacks."""
    assert http2_extract_json_from_part(part) is None
    [record] = caplog.records
    assert record.getMessage() == "Failed to parse multipart section"
    assert record.exc_info is None
    assert MARKER not in caplog.text


def test_multipart_valid_json_preserved() -> None:
    """Parsing still returns the original data for legitimate requests."""
    assert http2_extract_json_from_part(
        b'Content-Type: application/json\r\n\r\n{"password":"synthetic-marker"}'
    ) == {"password": MARKER}


@pytest.mark.parametrize(
    "content_type",
    [
        "multipart/related; boundary=avs-boundary",
        'multipart/related; boundary="avs-boundary"',
    ],
)
def test_multipart_boundary_valid(content_type: str) -> None:
    """Accept both standard forms of the boundary parameter."""
    assert http2_parse_boundary_delimiter(content_type) == b"--avs-boundary"


@pytest.mark.parametrize(
    ("content_type", "message"),
    [
        ("text/plain", "Missing multipart boundary"),
        ("multipart/related\nsynthetic-marker", "Missing multipart boundary"),
        (
            'multipart/related; boundary="synthetic-marker!"',
            "Invalid multipart boundary",
        ),
        (f'multipart/related; boundary="{MARKER * 6}"', "Invalid multipart boundary"),
    ],
)
def test_multipart_boundary_invalid(content_type: str, message: str) -> None:
    """Reject malformed headers without echoing their contents."""
    with pytest.raises(CannotRetrieveData) as error:
        http2_parse_boundary_delimiter(content_type)
    assert str(error.value) == message
    assert error.value.__context__ is None


@pytest.mark.parametrize(
    "errors",
    [None, MARKER, {"message": MARKER}],
)
def test_graphql_malformed_errors_are_safe(
    errors: object, caplog: pytest.LogCaptureFixture
) -> None:
    """A malformed errors field fails safely with a static diagnostic."""
    assert check_and_log_graphql_errors("TEST_QUERY", {"errors": errors})
    assert MARKER not in caplog.text
    assert [record.getMessage() for record in caplog.records] == [
        "Malformed GraphQL errors in TEST_QUERY"
    ]


def test_graphql_error_details_are_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    """Error messages, paths, extensions and invalid entries are not logged."""
    response = {
        ARRAY_WRAPPER: [
            {
                "errors": [
                    {"message": MARKER, "path": [MARKER], "extensions": {"x": MARKER}},
                    MARKER,
                    None,
                ]
            }
        ]
    }
    assert check_and_log_graphql_errors("TEST_QUERY", response)
    assert MARKER not in caplog.text
    assert [record.getMessage() for record in caplog.records] == [
        "Error running query: TEST_QUERY"
    ] * 3


@pytest.mark.parametrize(
    "response",
    [
        None,
        {ARRAY_WRAPPER: None},
        {ARRAY_WRAPPER: []},
        {ARRAY_WRAPPER: [MARKER]},
        {ARRAY_WRAPPER: {0: {"data": {}}}},
    ],
)
def test_graphql_malformed_envelope(
    response: Any,  # noqa: ANN401
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Leave envelope validation to the structural check, never log the payload."""
    assert not check_and_log_graphql_errors("TEST_QUERY", response)
    assert validate_graphql_endpoint_shape("TEST_QUERY", response) is None
    assert [record.getMessage() for record in caplog.records] == [
        "Malformed endpoint data received in TEST_QUERY"
    ]
    assert MARKER not in caplog.text


def test_graphql_malformed_endpoint_entry(caplog: pytest.LogCaptureFixture) -> None:
    """A list containing a nonobject endpoint is rejected without logging its data."""
    response = {"data": {"listEndpoints": {"endpoints": [{}, MARKER]}}}
    assert validate_graphql_endpoint_shape("TEST_QUERY", response) is None
    assert MARKER not in caplog.text
    assert [record.getMessage() for record in caplog.records] == [
        "Malformed endpoint data received in TEST_QUERY"
    ]
