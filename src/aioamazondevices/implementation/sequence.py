# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Sequence module for Amazon devices."""

import asyncio
from collections.abc import Generator
from copy import deepcopy
from http import HTTPMethod
from itertools import groupby
from typing import Any

import meteorjson
from yarl import URL

from aioamazondevices.const.http import (
    ARRAY_WRAPPER,
    HTTP_CONTENT_TYPE_STREAM,
    URI_BEHAVIORS_AUTOMATIONS,
    URI_BEHAVIORS_PREVIEW,
)
from aioamazondevices.const.metadata import (
    ALEXA_INFO_SKILLS,
    SEQUENCE_BATCH_DELAY,
    VOLUME_BATCH_DELAY,
)
from aioamazondevices.exceptions import CannotConnect
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.structures import (
    AmazonDevice,
    AmazonSequenceNode,
    AmazonSequenceType,
)
from aioamazondevices.utils import _LOGGER, replace_routine_placeholders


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
        self._batch_deadline = 0.0
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def routines(self) -> list[str]:
        """Return routines."""
        return list(self._routines.keys())

    def _loop_time(self) -> float:
        """Return the current event loop time (isolated so tests can control it)."""
        return asyncio.get_running_loop().time()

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
            "sequenceJson": meteorjson.dumps(sequence).decode("utf-8"),
            "status": "ENABLED",
        }

        _LOGGER.debug("Sending sequence with %s operations", len(sequences))
        await self._http_wrapper.session_request(
            method=HTTPMethod.POST,
            url=URL.joinpath(
                self._session_state_data.alexa_website_url, URI_BEHAVIORS_PREVIEW
            ),
            input_data=node_data,
            json_data=True,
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
            raise CannotConnect(
                f"Cannot perform {message_type} on {device.serial_number} as not logged in"  # noqa: E501
            )
        payload: dict[str, Any]

        if message_type == AmazonSequenceType.Routines:
            if payload := deepcopy(self._routines[str(message_body)].get("startNode")):
                _LOGGER.debug("Replacing routine sequence placeholders")
                payload = replace_routine_placeholders(payload, device)
            return payload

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
            raise ValueError(f"Message type <{message_type}> is not recognised")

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
        delay = (
            VOLUME_BATCH_DELAY
            if sequence.message_type == AmazonSequenceType.Volume
            else SEQUENCE_BATCH_DELAY
        )
        deadline = self._loop_time() + delay

        async with self._lock:
            self._buffer.append(sequence)
            if not self._batch_pending:
                self._batch_pending = True
                self._batch_deadline = deadline
                task = asyncio.create_task(self._process_batch())
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
            else:
                # extend the window from this node's arrival if it wants longer
                self._batch_deadline = max(self._batch_deadline, deadline)

    async def _process_batch(self) -> None:
        """Wait until the batch deadline, then send all accumulated operations.

        The deadline may be extended while waiting (for example when a volume
        node is enqueued), so wait in a loop until it is reached.
        """
        while True:
            async with self._lock:
                remaining = self._batch_deadline - self._loop_time()
            if remaining <= 0:
                break
            await asyncio.sleep(remaining)

        async with self._lock:
            nodes = self._buffer
            self._buffer = []
            self._batch_pending = False

        if nodes:
            _LOGGER.debug("Processing batch of %d sequence operations", len(nodes))
            try:
                await self._post_sequences(nodes)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Failed to send batch of %d operations", len(nodes))

    async def update_routines(self) -> None:
        """Update list of enabled routines for the account."""
        _, raw_resp = await self._http_wrapper.session_request(
            method=HTTPMethod.GET,
            url=URL.joinpath(
                self._session_state_data.alexa_website_url, URI_BEHAVIORS_AUTOMATIONS
            ),
        )
        resp_json = await self._http_wrapper.response_to_json(
            raw_resp, "routines", content_type=HTTP_CONTENT_TYPE_STREAM
        )
        self._routines = {
            routine["name"]: routine["sequence"]
            for routine in resp_json.get(ARRAY_WRAPPER, [])
            if routine["status"] == "ENABLED"
        }
