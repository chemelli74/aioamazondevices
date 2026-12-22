# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Shared test data constants for aioamazondevices tests."""

from pathlib import Path

FIXTURES_DIR = Path(__file__).parent / "fixtures"

TEST_EMAIL = "test@example.com"
TEST_PASSWORD = "password"  # noqa: S105

TEST_SERIAL_1 = "1234"
TEST_SERIAL_2 = "5678"
TEST_SERIAL_3 = "9012"
TEST_SERIAL_GROUP = "GROUP-1"

TEST_CUSTOMER_ID = "CUSTOMER_ID"
TEST_DEVICE_TYPE = "A1B2C3"
TEST_MUSIC_PROVIDER_ID = "AMAZON_MUSIC"

TEST_SESSION_1 = "amzn1.echo-api.session.session-1"
TEST_SESSION_2 = "amzn1.echo-api.session.session-2"

TEST_CSRF = "csrf-token"
TEST_ACCESS_TOKEN = "access-token"  # noqa: S105
