# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Endpoint feature control module for Amazon devices."""

from http import HTTPMethod
from typing import Any

from aioamazondevices.const.http import ARRAY_WRAPPER, REQUEST_AGENT, URI_NEXUS_GRAPHQL
from aioamazondevices.const.queries import MUTATION_SET_ENDPOINT_FEATURES
from aioamazondevices.exceptions import CannotSetFeature
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.security import ALEXA_HOSTS, validate_https_url
from aioamazondevices.utils import _LOGGER, check_and_log_graphql_errors

OPERATION_NAME = "setEndpointFeatures"
_MALFORMED_RESPONSE = "Malformed response received setting endpoint feature"


class AmazonFeatureHandler:
    """Class to handle Alexa endpoint feature control."""

    def __init__(
        self,
        http_wrapper: AmazonHttpWrapper,
        session_state_data: AmazonSessionStateData,
    ) -> None:
        """Initialize AmazonFeatureHandler class."""
        self._session_state_data = session_state_data
        self._http_wrapper = http_wrapper

    async def set_feature(
        self,
        endpoint_id: str,
        feature_name: str,
        operation_name: str,
        command_payload: dict[str, Any] | None = None,
        instance: str | None = None,
    ) -> None:
        """Invoke a feature operation on an endpoint.

        Raises CannotSetFeature if the operation is rejected.
        """
        request: dict[str, Any] = {
            "endpointId": endpoint_id,
            "featureName": feature_name,
            "featureOperationName": operation_name,
        }
        if instance is not None:
            request["instance"] = instance
        if command_payload is not None:
            request["payload"] = command_payload

        payload = [
            {
                "operationName": OPERATION_NAME,
                "variables": {
                    "setEndpointFeaturesInput": {"featureControlRequests": [request]}
                },
                "query": MUTATION_SET_ENDPOINT_FEATURES,
            }
        ]

        origin = validate_https_url(
            self._session_state_data.alexa_website_url,
            allowed_hosts=ALEXA_HOSTS,
            origin_only=True,
        )
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.POST,
            url=origin.joinpath(URI_NEXUS_GRAPHQL),
            input_data=payload,
            json_data=True,
            fail_fast=True,
            follow_redirects=False,
            extended_headers={"User-Agent": REQUEST_AGENT["Amazon"]},
        )

        try:
            response = await self._http_wrapper.response_to_json(
                raw_resp, "set_feature"
            )
        except ValueError:
            error = CannotSetFeature(_MALFORMED_RESPONSE)
        else:
            self._check_response(response, request)
            return
        raise error

    @staticmethod
    def _check_response(response: dict[str, Any], request: dict[str, Any]) -> None:
        """Require one matching successful result without exposing private data."""
        if check_and_log_graphql_errors("MUTATION_SET_ENDPOINT_FEATURES", response):
            raise CannotSetFeature("Cannot set endpoint feature")

        arr = response.get(ARRAY_WRAPPER)
        # Exactly one GraphQL operation was submitted in this request.
        if not isinstance(arr, list) or len(arr) != 1 or not isinstance(arr[0], dict):
            raise CannotSetFeature(_MALFORMED_RESPONSE)
        data = arr[0].get("data")
        if not isinstance(data, dict):
            raise CannotSetFeature(_MALFORMED_RESPONSE)
        result = data.get(OPERATION_NAME)
        if not isinstance(result, dict):
            raise CannotSetFeature(_MALFORMED_RESPONSE)

        failures = result.get("errors", [])
        if not isinstance(failures, list) or not all(
            isinstance(failure, dict) for failure in failures
        ):
            raise CannotSetFeature(_MALFORMED_RESPONSE)
        if failures:
            raise CannotSetFeature("Cannot set endpoint feature")

        responses = result.get("featureControlResponses")
        if responses is None or responses == []:
            raise CannotSetFeature("No response received setting endpoint feature")
        if not isinstance(responses, list) or len(responses) != 1:
            raise CannotSetFeature(_MALFORMED_RESPONSE)
        details = responses[0]
        if not isinstance(details, dict):
            raise CannotSetFeature(_MALFORMED_RESPONSE)
        # Only SUCCESS is confirmed by the captured successful responses.
        if details.get("code") != "SUCCESS":
            raise CannotSetFeature(
                "Endpoint feature operation not confirmed successful"
            )
        expected = {
            "endpointId": request["endpointId"],
            "featureName": request["featureName"],
            "instance": request.get("instance"),
            "featureOperationName": request["featureOperationName"],
        }
        if any(
            key not in details or details[key] != value
            for key, value in expected.items()
        ):
            raise CannotSetFeature("Endpoint feature response does not match request")
        _LOGGER.debug("Endpoint feature operation succeeded")
