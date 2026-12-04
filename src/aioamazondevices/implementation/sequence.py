# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Sequence module for Amazon devices."""

import asyncio
from collections.abc import Generator
from copy import deepcopy
from http import HTTPMethod
from itertools import groupby
from typing import Any, TypeGuard

import orjson
from yarl import URL

from aioamazondevices.const.http import (
    ARRAY_WRAPPER,
    HTTP_CONTENT_TYPE_STREAM,
    URI_BEHAVIORS_AUTOMATIONS,
    URI_BEHAVIORS_PREVIEW,
)
from aioamazondevices.const.metadata import ALEXA_INFO_SKILLS, SEQUENCE_BATCH_DELAY
from aioamazondevices.exceptions import (
    CannotConnect,
    CannotRetrieveData,
    InvalidInputError,
)
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.security import ALEXA_HOSTS, validate_https_url
from aioamazondevices.structures import (
    AmazonDevice,
    AmazonSequenceNode,
    AmazonSequenceType,
)
from aioamazondevices.utils import _LOGGER, replace_routine_placeholders


def _identifier(value: object) -> TypeGuard[str]:
    """Require textual, nonempty device and provider identifiers."""
    return isinstance(value, str) and bool(value.strip())


def _validate_message(
    device: AmazonDevice, message_type: object, message_body: object
) -> None:
    """Validate common message inputs without coercing text operations."""
    if not _identifier(message_type):
        raise ValueError("Message type is not recognised")
    if not (_identifier(device.serial_number) and _identifier(device.device_type)):
        raise InvalidInputError("Invalid Amazon sequence device identifier")
    if message_type in (
        AmazonSequenceType.Speak,
        AmazonSequenceType.Announcement,
        AmazonSequenceType.Sound,
        AmazonSequenceType.Music,
        AmazonSequenceType.TextCommand,
        AmazonSequenceType.LaunchSkill,
        AmazonSequenceType.Routines,
    ) and not isinstance(message_body, str):
        raise InvalidInputError("Invalid Amazon sequence message body")


class AmazonSequenceHandler:
    """Class to handle Alexa sequence (steps in Alexa routine) operations.

    Flow is:

    `send_message` - call to send message
      -> `_build_operation_node` - generates the JSON payload for message
      -> `_enqueue_sequence` - adds sequence to pending list
    `_process_batch` - sends all pending messages and clears pending list
      -> `_post_sequences` - handles actual HTTP request
        -> `_optimise_sequence_nodes` - wraps the same message to different devices in
                                        a parallel block
    """

    def __init__(
        self,
        http_wrapper: AmazonHttpWrapper,
        session_state_data: AmazonSessionStateData,
    ) -> None:
        """Initialize AmazonSequenceHandler."""
        self._http_wrapper = http_wrapper
        self._session_state_data = session_state_data
        self._routines: dict[str, Any] = {}

        # batching variables
        self._buffer: list[AmazonSequenceNode] = []
        self._lock = asyncio.Lock()
        self._batch_pending = False
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def routines(self) -> list[str]:
        """Return routines."""
        return list(self._routines.keys())

    def _alexa_origin(self) -> URL:
        """Restrict sequence requests to the Alexa service role."""
        return validate_https_url(
            self._session_state_data.alexa_website_url,
            allowed_hosts=ALEXA_HOSTS,
            origin_only=True,
        )

    async def _post_sequences(self, sequences: list[AmazonSequenceNode]) -> None:
        """Send batched sequence operations to Amazon API.

        Args:
            sequences: List of sequence nodes to execute in sequence

        """
        if not self._session_state_data.login_stored_data:
            _LOGGER.warning("No login data available, cannot send sequences")
            return

        operation_nodes = list(self._optimise_sequence_nodes(sequences))

        sequence = {
            "@type": "com.amazon.alexa.behaviors.model.Sequence",
            "startNode": {
                "@type": "com.amazon.alexa.behaviors.model.SerialNode",
                "nodesToExecute": operation_nodes,
            },
        }

        node_data = {
            "behaviorId": "PREVIEW",
            "sequenceJson": orjson.dumps(sequence).decode("utf-8"),
            "status": "ENABLED",
        }

        _LOGGER.debug("Sending sequence with %s operations", len(sequences))
        await self._http_wrapper.session_request(
            method=HTTPMethod.POST,
            url=self._alexa_origin().joinpath(URI_BEHAVIORS_PREVIEW),
            input_data=node_data,
            json_data=True,
            fail_fast=True,
            follow_redirects=False,
        )

    def _optimise_sequence_nodes(
        self, sequences: list[AmazonSequenceNode]
    ) -> Generator[dict[str, Any]]:
        """Optimise sequence nodes by wrapping similar operations in parallel nodes.

        Args:
            sequences: List of sequence nodes to optimise

        """
        # list will be in the order nodes were added
        # group by message type, body and music provider id to find similar operations
        # then wrap in parallel node if for different devices
        for _, group_iter in groupby(
            sequences,
            key=lambda x: (x.message_type, x.message_body, x.music_provider_id),
        ):
            group = list(group_iter)
            if len(group) > 1 and len(
                {sequence.device.serial_number for sequence in group}
            ) == len(group):
                yield {
                    "@type": "com.amazon.alexa.behaviors.model.ParallelNode",
                    "nodesToExecute": [sequence.operation_node for sequence in group],
                }
            else:
                yield from (sequence.operation_node for sequence in group)

    def _routine_node(self, device: AmazonDevice, routine_name: str) -> dict[str, Any]:
        """Resolve an enabled routine without exposing missing names."""
        routine = self._routines.get(routine_name)
        if not isinstance(routine, dict) or not isinstance(
            start_node := routine.get("startNode"), dict
        ):
            raise InvalidInputError("Amazon routine is unavailable or invalid")
        payload = deepcopy(start_node)
        if payload:
            _LOGGER.debug("Replacing routine sequence placeholders")
            payload = replace_routine_placeholders(payload, device)
        return payload

    def _build_operation_node(
        self,
        device: AmazonDevice,
        message_type: str,
        message_body: str | float | None = None,
        music_provider_id: str | None = None,
        display_text: str | None = None,
    ) -> dict[str, Any]:
        """Build operation node JSON payload for message.

        For announcements, an omitted, None, or empty display_text uses message_body.
        """
        if not self._session_state_data.login_stored_data:
            _LOGGER.warning("No login data available, cannot send message")
            raise CannotConnect("Cannot send message as not logged in")
        _validate_message(device, message_type, message_body)
        payload: dict[str, Any]

        if message_type == AmazonSequenceType.Routines:
            return self._routine_node(device, str(message_body))

        base_payload = {
            "deviceType": device.device_type,
            "deviceSerialNumber": device.serial_number,
            "locale": self._session_state_data.language,
            "customerId": self._session_state_data.account_customer_id,
        }

        if message_type == AmazonSequenceType.Speak:
            payload = {
                **base_payload,
                "textToSpeak": message_body,
                "target": {
                    "customerId": self._session_state_data.account_customer_id,
                    "devices": [
                        {
                            "deviceSerialNumber": device.serial_number,
                            "deviceTypeId": device.device_type,
                        },
                    ],
                },
                "skillId": "amzn1.ask.1p.saysomething",
            }
        elif message_type == AmazonSequenceType.Announcement:
            if display_text is not None and not isinstance(display_text, str):
                raise InvalidInputError("Invalid Amazon announcement display text")
            if not all(
                _identifier(serial) and (kind is None or _identifier(kind))
                for serial, kind in device.device_cluster_members.items()
            ):
                raise InvalidInputError("Invalid Amazon announcement target")
            playback_devices: list[dict[str, str | None]] = [
                {
                    "deviceSerialNumber": serial,
                    "deviceTypeId": device.device_cluster_members[serial],
                }
                for serial in device.device_cluster_members
            ]

            payload = {
                **base_payload,
                "expireAfter": "PT5S",
                "content": [
                    {
                        "locale": self._session_state_data.language,
                        "display": {
                            "title": "Home Assistant",
                            "body": display_text or message_body,
                        },
                        "speak": {
                            "type": "text",
                            "value": message_body,
                        },
                    }
                ],
                "target": {
                    "customerId": self._session_state_data.account_customer_id,
                    "devices": playback_devices,
                },
                "skillId": "amzn1.ask.1p.routines.messaging",
            }
        elif message_type == AmazonSequenceType.Sound:
            payload = {
                **base_payload,
                "soundStringId": message_body,
                "skillId": "amzn1.ask.1p.sound",
            }
        elif message_type == AmazonSequenceType.Music:
            if not _identifier(music_provider_id):
                raise InvalidInputError("Invalid Amazon music provider identifier")
            payload = {
                **base_payload,
                "searchPhrase": message_body,
                "sanitizedSearchPhrase": message_body,
                "musicProviderId": music_provider_id,
            }
        elif message_type == AmazonSequenceType.TextCommand:
            payload = {
                **base_payload,
                "skillId": "amzn1.ask.1p.tellalexa",
                "text": message_body,
            }
        elif message_type == AmazonSequenceType.LaunchSkill:
            payload = {
                **base_payload,
                "targetDevice": {
                    "deviceType": device.device_type,
                    "deviceSerialNumber": device.serial_number,
                },
                "connectionRequest": {
                    "uri": "connection://AMAZON.Launch/" + str(message_body),
                },
            }
        elif message_type in ALEXA_INFO_SKILLS:
            payload = {
                **base_payload,
            }
        elif message_type == AmazonSequenceType.Volume:
            payload = {**base_payload, "value": message_body}
        elif message_type == AmazonSequenceType.Stop:
            payload = {
                **base_payload,
                "devices": [
                    {
                        "deviceSerialNumber": device.serial_number,
                        "deviceType": device.device_type,
                    },
                ],
                "skillId": "amzn1.ask.1p.alexadevicecontrols",
            }
        else:
            raise ValueError("Message type is not recognised")

        return {
            "@type": "com.amazon.alexa.behaviors.model.OpaquePayloadOperationNode",
            "type": message_type,
            "operationPayload": payload,
        }

    async def send_message(
        self,
        device: AmazonDevice,
        message_type: str,
        message_body: str | float | None = None,
        music_provider_id: str | None = None,
        display_text: str | None = None,
    ) -> None:
        """Parse and enqueue message to specific device.

        The optional display_text changes only announcement screen text.
        """
        node = self._build_operation_node(
            device,
            message_type,
            message_body,
            music_provider_id,
            display_text=display_text,
        )
        await self._enqueue_sequence(
            AmazonSequenceNode(
                message_type=message_type,
                message_body=message_body,
                music_provider_id=music_provider_id,
                device=device,
                operation_node=node,
            )
        )

    async def _enqueue_sequence(self, sequence: AmazonSequenceNode) -> None:
        """Add an operation node to the batch queue.

        Args:
            sequence: The sequence node to enqueue

        """
        async with self._lock:
            self._buffer.append(sequence)
            if not self._batch_pending:
                self._batch_pending = True
                task = asyncio.create_task(self._process_batch())
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)

    async def _process_batch(self) -> None:
        """Wait for batch delay, then send all accumulated operations."""
        await asyncio.sleep(SEQUENCE_BATCH_DELAY)

        async with self._lock:
            nodes = self._buffer
            self._buffer = []
            self._batch_pending = False

        if nodes:
            _LOGGER.debug("Processing batch of %d sequence operations", len(nodes))
            try:
                await self._post_sequences(nodes)
            except Exception:  # noqa: BLE001
                _LOGGER.error("Failed to send batch of %d operations", len(nodes))

    async def update_routines(self) -> None:
        """Update list of enabled routines for the account."""
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=self._alexa_origin().joinpath(URI_BEHAVIORS_AUTOMATIONS),
        )
        resp_json = await self._http_wrapper.response_to_json(
            raw_resp, "routines", content_type=HTTP_CONTENT_TYPE_STREAM
        )
        entries = resp_json.get(ARRAY_WRAPPER, [])
        if not isinstance(entries, list):
            raise CannotRetrieveData("Invalid Amazon routines response")
        routines: dict[str, Any] = {}
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("status") != "ENABLED":
                continue
            if _identifier(name := entry.get("name")) and isinstance(
                routine := entry.get("sequence"), dict
            ):
                routines[name] = routine
        self._routines = routines
