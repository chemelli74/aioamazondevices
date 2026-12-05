# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for endpoint feature control in AmazonFeatureHandler."""

import re
from collections.abc import Callable
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

import orjson
import pytest
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.http import ARRAY_WRAPPER
from aioamazondevices.exceptions import (
    CannotAuthenticate,
    CannotConnect,
    CannotSetFeature,
)
from aioamazondevices.implementation.feature import OPERATION_NAME
from aioamazondevices.structures import AmazonDevice, AmazonDeviceFeature

from .const import FIXTURES_DIR, TEST_SERIAL_1

ENDPOINT_ID = "amzn1.alexa.endpoint.00000000-0000-0000-0000-000000000000"
INVALID_ENDPOINT_ID = "amzn1.alexa.endpoint.123"
MALFORMED = "Malformed response received setting"
REJECTED = "Cannot set endpoint feature"
UNCONFIRMED = "Endpoint feature operation not confirmed successful"
MARKER = "synthetic-feature-marker"

type JsonBody = dict[str, Any] | list[dict[str, Any]]


def _fixture(name: str) -> list[dict[str, Any]]:
    """Load a captured setEndpointFeatures response."""
    path = FIXTURES_DIR / "set_feature" / f"{name}.json"
    return cast("list[dict[str, Any]]", orjson.loads(path.read_text()))


def _result(result: dict[str, Any] | list[Any] | None) -> list[dict[str, Any]]:
    """Wrap a setEndpointFeatures result in a GraphQL response."""
    return [{"data": {OPERATION_NAME: result}}]


def _feature(*operations: str) -> AmazonDeviceFeature:
    """Build a feature supporting the given operations."""
    return AmazonDeviceFeature(
        properties=[],
        sensor_keys={},
        supported_operations=list(operations),
        supported_modes={},
        friendly_name=None,
        minimum_value=None,
        maximum_value=None,
        precision=None,
        unit_of_measure=None,
        raw_configuration={},
    )


@pytest.fixture
def device(make_device: Callable[..., AmazonDevice]) -> AmazonDevice:
    """Return a device exposing a toggle (with instances) and a power feature."""
    device = make_device(TEST_SERIAL_1)
    device.endpoint_id = ENDPOINT_ID
    # turnEgg is declared so Amazon's rejection of it can still be exercised
    toggle = _feature("turnOn", "turnOff", "turnEgg")
    device.features = {
        "toggle": {"11": toggle, "21": toggle},
        "power": {"": _feature("turnOn", "turnOff")},
    }
    return device


@pytest.fixture
def mock_feature_response(
    api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch
) -> Callable[[JsonBody], AsyncMock]:
    """Return a setter making every request return the given JSON body.

    Only the request is replaced, so the response is still converted by the real
    response_to_json. The setter returns the session_request mock.
    """

    def _mock_feature_response(response: JsonBody) -> AsyncMock:
        raw_resp = MagicMock()
        raw_resp.json = AsyncMock(return_value=response)
        session_request = AsyncMock(return_value=(None, raw_resp))
        monkeypatch.setattr(api._http_wrapper, "session_request", session_request)
        return session_request

    return _mock_feature_response


def _sent_request(session_request: AsyncMock) -> dict[str, Any]:
    """Return the single feature control request that was sent."""
    (request,) = session_request.await_args_list
    assert request.kwargs["fail_fast"] is True
    assert request.kwargs["follow_redirects"] is False
    payload = request.kwargs["input_data"]
    variables = payload[0]["variables"]["setEndpointFeaturesInput"]
    return dict(variables["featureControlRequests"][0])


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("request_args", "expected_request"),
    [
        pytest.param(
            ("turn_on", "toggle", "turnOn", "11"),
            {
                "featureName": "toggle",
                "featureOperationName": "turnOn",
                "instance": "11",
            },
            id="turn-on-instance",
        ),
        pytest.param(
            ("turn_off", "toggle", "turnOff", "11"),
            {
                "featureName": "toggle",
                "featureOperationName": "turnOff",
                "instance": "11",
            },
            id="turn-off-instance",
        ),
        pytest.param(
            ("power_on", "power", "turnOn", None),
            {"featureName": "power", "featureOperationName": "turnOn"},
            id="no-instance",
        ),
    ],
)
async def test_set_feature_success(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
    request_args: tuple[str, str, str, str | None],
    expected_request: dict[str, str],
) -> None:
    """A successful operation sends the request for the feature and instance."""
    fixture, feature, operation, instance = request_args
    session_request = mock_feature_response(_fixture(fixture))

    await api.call_feature_operation(device, feature, operation, instance=instance)

    assert _sent_request(session_request) == {
        "endpointId": ENDPOINT_ID,
        **expected_request,
    }


@pytest.mark.anyio
async def test_set_feature_success_is_logged(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """A successful operation logs only a fixed message."""
    mock_feature_response(_fixture("power_on"))

    await api.call_feature_operation(device, "power", "turnOn")

    assert "Endpoint feature operation succeeded" in debug_logs.text
    assert ENDPOINT_ID not in debug_logs.text


@pytest.mark.anyio
async def test_set_feature_sends_payload(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
) -> None:
    """A command payload is sent with the request."""
    session_request = mock_feature_response(_fixture("turn_on"))

    await api.call_feature_operation(
        device, "toggle", "turnOn", command_payload={"value": 1}, instance="11"
    )

    assert _sent_request(session_request)["payload"] == {"value": 1}


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("request_args", "message"),
    [
        pytest.param(
            ("invalid_instance", ENDPOINT_ID, "turnOff", "21"),
            REJECTED,
            id="invalid-instance",
        ),
        pytest.param(
            ("invalid_operation", ENDPOINT_ID, "turnEgg", "11"),
            REJECTED,
            id="invalid-operation",
        ),
        pytest.param(
            ("invalid_endpoint", INVALID_ENDPOINT_ID, "turnOn", "11"),
            REJECTED,
            id="invalid-endpoint",
        ),
    ],
)
async def test_set_feature_rejected(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
    request_args: tuple[str, str, str, str],
    message: str,
) -> None:
    """Each rejection Amazon returns raises CannotSetFeature."""
    fixture, device.endpoint_id, operation, instance = request_args
    mock_feature_response(_fixture(fixture))

    with pytest.raises(CannotSetFeature, match=re.escape(message)):
        await api.call_feature_operation(device, "toggle", operation, instance=instance)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response", "message"),
    [
        pytest.param({}, MALFORMED, id="empty-body"),
        pytest.param([{}], MALFORMED, id="no-data"),
        pytest.param(_result(None), MALFORMED, id="no-result"),
        pytest.param(_result([]), MALFORMED, id="result-not-dict"),
        pytest.param([None], MALFORMED, id="entry-not-dict"),
        pytest.param([{"data": []}], MALFORMED, id="data-not-dict"),
        pytest.param(_result({"errors": [None]}), MALFORMED, id="error-not-dict"),
        pytest.param(
            _result({"featureControlResponses": [None]}),
            MALFORMED,
            id="control-response-not-dict",
        ),
        pytest.param(
            _result({"errors": [{}]}),
            REJECTED,
            id="error-without-details",
        ),
        pytest.param(
            _result({"featureControlResponses": []}),
            "No response received setting",
            id="no-responses",
        ),
    ],
)
async def test_set_feature_malformed_responses_raise(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
    response: JsonBody,
    message: str,
) -> None:
    """Responses missing expected fields raise CannotSetFeature."""
    mock_feature_response(response)

    with pytest.raises(CannotSetFeature, match=re.escape(message)):
        await api.call_feature_operation(device, "toggle", "turnOn", instance="11")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("request_args", "message"),
    [
        pytest.param(
            ("light", "turnOn", None),
            "Device does not have the requested feature.",
            id="unknown-feature",
        ),
        pytest.param(
            ("toggle", "turnOn", "99"),
            "Device does not have the requested feature.",
            id="unknown-instance",
        ),
        pytest.param(
            ("toggle", "turnOn", None),
            "Device does not have the requested feature.",
            id="missing-instance",
        ),
        pytest.param(
            ("toggle", "setColor", "11"),
            "Operation not valid for the requested feature.",
            id="unsupported-operation-with-instance",
        ),
        pytest.param(
            ("power", "setColor", None),
            "Operation not valid for the requested feature.",
            id="unsupported-operation",
        ),
    ],
)
async def test_set_feature_invalid_request_raises(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
    request_args: tuple[str, str, str | None],
    message: str,
) -> None:
    """Requests the device does not support raise without contacting Amazon."""
    feature, operation, instance = request_args
    session_request = mock_feature_response(_fixture("turn_on"))

    with pytest.raises(CannotSetFeature, match=re.escape(message)):
        await api.call_feature_operation(device, feature, operation, instance=instance)

    session_request.assert_not_awaited()


@pytest.mark.anyio
async def test_set_feature_without_endpoint_raises(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
) -> None:
    """A device without an endpoint ID raises without contacting Amazon."""
    device.endpoint_id = None
    session_request = mock_feature_response(_fixture("turn_on"))

    with pytest.raises(
        CannotSetFeature,
        match=re.escape("Device does not have an endpoint ID."),
    ):
        await api.call_feature_operation(device, "toggle", "turnOn", instance="11")

    session_request.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "response",
    [
        pytest.param({ARRAY_WRAPPER: {}}, id="non-list-envelope"),
        pytest.param([{"data": {OPERATION_NAME: {}}}, {}], id="extra-envelope"),
        pytest.param(_result({"errors": MARKER}), id="non-list-errors"),
        pytest.param(_result({"errors": None}), id="null-errors"),
        pytest.param(
            _result({"featureControlResponses": {"code": "SUCCESS"}}),
            id="non-list-control-responses",
        ),
        pytest.param(
            _result({"featureControlResponses": [MARKER]}), id="non-object-control"
        ),
    ],
)
async def test_feature_malformed_shapes_safe(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
    response: JsonBody,
) -> None:
    """Reject malformed response structures without leaking contents or IDs."""
    device.endpoint_id = MARKER
    mock_feature_response(response)
    with pytest.raises(CannotSetFeature, match=MALFORMED) as caught:
        await api.call_feature_operation(device, "power", "turnOn")
    assert MARKER not in str(caught.value)
    assert caught.value.__context__ is None
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "details",
    [
        pytest.param({}, id="missing-code"),
        pytest.param({"code": None}, id="null-code"),
        pytest.param({"code": 200}, id="numeric-code"),
        pytest.param({"code": ["SUCCESS"]}, id="list-code"),
        pytest.param({"code": "FAILURE"}, id="failure-code"),
        pytest.param({"code": "success"}, id="wrong-case"),
        pytest.param({"code": MARKER}, id="unknown-code"),
    ],
)
async def test_feature_requires_explicit_success(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
    details: dict[str, Any],
) -> None:
    """The single matching response must explicitly confirm success."""
    device.endpoint_id = MARKER
    control = {
        "endpointId": MARKER,
        "featureName": "power",
        "instance": None,
        "featureOperationName": "turnOn",
        **details,
    }
    mock_feature_response(_result({"featureControlResponses": [control]}))
    with pytest.raises(CannotSetFeature, match=UNCONFIRMED) as caught:
        await api.call_feature_operation(device, "power", "turnOn")
    assert MARKER not in str(caught.value)
    assert MARKER not in debug_logs.text
    assert "Endpoint feature operation succeeded" not in debug_logs.text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "response",
    [
        pytest.param([{"errors": [{"message": MARKER}]}], id="graphql-error"),
        pytest.param([{"errors": MARKER}], id="malformed-graphql-errors"),
        pytest.param(
            _result(
                {
                    "errors": [{"code": MARKER, "message": MARKER}],
                    "featureControlResponses": [{"code": "SUCCESS"}],
                }
            ),
            id="mutation-error-despite-success",
        ),
    ],
)
async def test_feature_remote_errors_redacted(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
    response: JsonBody,
) -> None:
    """Remote error texts, codes, identifiers and payloads stay out of diagnostics."""
    device.endpoint_id = MARKER
    mock_feature_response(response)
    with pytest.raises(CannotSetFeature, match=REJECTED) as caught:
        await api.call_feature_operation(
            device, "power", "turnOn", command_payload={"value": MARKER}
        )
    assert MARKER not in str(caught.value)
    assert caught.value.__context__ is None
    assert MARKER not in debug_logs.text
    assert "Endpoint feature operation succeeded" not in debug_logs.text


@pytest.mark.anyio
async def test_feature_missing_responses(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
) -> None:
    """An otherwise valid result cannot imply a successful operation."""
    mock_feature_response(_result({"errors": []}))
    with pytest.raises(CannotSetFeature, match="No response received setting"):
        await api.call_feature_operation(device, "power", "turnOn")


@pytest.mark.anyio
async def test_feature_success_without_private_diagnostics(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Keep successful request contents intact but emit only a fixed log message."""
    device.endpoint_id = MARKER
    request = mock_feature_response(
        _result(
            {
                "featureControlResponses": [
                    {
                        "code": "SUCCESS",
                        "endpointId": MARKER,
                        "featureName": "power",
                        "instance": None,
                        "featureOperationName": "turnOn",
                        "message": MARKER,
                    },
                ]
            }
        )
    )
    await api.call_feature_operation(
        device, "power", "turnOn", command_payload={"value": MARKER}
    )
    assert _sent_request(request) == {
        "endpointId": MARKER,
        "featureName": "power",
        "featureOperationName": "turnOn",
        "payload": {"value": MARKER},
    }
    assert "Endpoint feature operation succeeded" in debug_logs.text
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "case",
    [
        (field, missing, instance)
        for field in ("endpointId", "featureName", "instance", "featureOperationName")
        for missing in (False, True)
        for instance in (None, "11")
    ],
)
async def test_feature_response_must_match_request(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
    case: tuple[str, bool, str | None],
) -> None:
    """Even SUCCESS cannot confirm an absent or different request identity."""
    field, missing, instance = case
    feature = "power" if instance is None else "toggle"
    control = {
        "endpointId": ENDPOINT_ID,
        "featureName": feature,
        "instance": instance,
        "featureOperationName": "turnOn",
        "code": "SUCCESS",
    }
    if missing:
        del control[field]
    else:
        control[field] = MARKER
    request = mock_feature_response(_result({"featureControlResponses": [control]}))
    with pytest.raises(
        CannotSetFeature, match="response does not match request"
    ) as caught:
        await api.call_feature_operation(device, feature, "turnOn", instance=instance)
    request.assert_awaited_once()
    assert MARKER not in str(caught.value)
    assert MARKER not in debug_logs.text
    assert "Endpoint feature operation succeeded" not in debug_logs.text


@pytest.mark.anyio
@pytest.mark.parametrize("duplicate", [False, True])
async def test_feature_rejects_multiple_success_responses(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
    duplicate: bool,
) -> None:
    """Two successful results cannot confirm a single submitted operation."""
    first = {
        "endpointId": ENDPOINT_ID,
        "featureName": "power",
        "instance": None,
        "featureOperationName": "turnOn",
        "code": "SUCCESS",
    }
    second = dict(first)
    if not duplicate:
        second["endpointId"] = MARKER
    request = mock_feature_response(
        _result({"featureControlResponses": [first, second]})
    )
    with pytest.raises(CannotSetFeature, match=MALFORMED) as caught:
        await api.call_feature_operation(device, "power", "turnOn")
    request.assert_awaited_once()
    assert MARKER not in str(caught.value)
    assert MARKER not in debug_logs.text
    assert "Endpoint feature operation succeeded" not in debug_logs.text


@pytest.mark.anyio
async def test_feature_invalid_json_shape(
    api: AmazonEchoApi,
    device: AmazonDevice,
    mock_feature_response: Callable[[JsonBody], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """A non-object JSON body raises a neutral feature exception without a cause."""
    mock_feature_response(cast("JsonBody", MARKER))
    with pytest.raises(CannotSetFeature, match=MALFORMED) as caught:
        await api.call_feature_operation(device, "power", "turnOn")
    assert caught.value.__context__ is None
    assert MARKER not in str(caught.value)
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
async def test_feature_authentication_error_preserved(
    api: AmazonEchoApi, device: AmazonDevice, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Authentication failures must remain distinguishable for reauthentication."""
    monkeypatch.setattr(
        api._http_wrapper,
        "session_request",
        AsyncMock(return_value=(None, MagicMock())),
    )
    monkeypatch.setattr(
        api._http_wrapper,
        "response_to_json",
        AsyncMock(side_effect=CannotAuthenticate("Authentication failed")),
    )
    with pytest.raises(CannotAuthenticate):
        await api.call_feature_operation(device, "power", "turnOn")


@pytest.mark.anyio
async def test_feature_rejects_non_alexa_origin(
    api: AmazonEchoApi, device: AmazonDevice, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Do not submit a feature mutation to a different Amazon service."""
    monkeypatch.setattr(
        type(api._session_state_data),
        "alexa_website_url",
        property(lambda _: URL("https://www.amazon.com")),
    )
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    with pytest.raises(CannotConnect):
        await api.call_feature_operation(device, "power", "turnOn")
    request.assert_not_awaited()
