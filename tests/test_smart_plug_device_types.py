# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Test Amazon Smart Plug device type support."""

import pytest

from aioamazondevices.const.devices import (
    DEVICE_TYPES_HARDCODED_METADATA,
    ENDPOINT_ONLY_DEVICES,
)
from aioamazondevices.const.sensors import SPECIFIC_SENSORS


@pytest.mark.parametrize(
    ("device_type", "model"),
    [
        ("ANH27KST2WA2G", "Smart Plug (1st Gen)"),
        ("A78UMGU60DBEC", "Smart Plug (2nd Gen)"),
        ("AAHH7CT8OW5NA", "Smart Plug [JP] (1st Gen)"),
    ],
    ids=["first-generation", "second-generation", "japanese-smart-plug"],
)
def test_smart_plug_device_type(device_type: str, model: str) -> None:
    """Verify endpoint detection, metadata and power sensor mapping."""
    assert device_type in ENDPOINT_ONLY_DEVICES

    metadata = DEVICE_TYPES_HARDCODED_METADATA[device_type]
    assert metadata["model"] == model
    assert metadata["manufacturer"] == "Amazon"

    power_sensor = SPECIFIC_SENSORS[device_type]["power"][""]
    assert power_sensor["sensor_key_override"] == "plug_power"
