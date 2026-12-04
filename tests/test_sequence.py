# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the Alexa sequence handler and the API calls that use it."""

import asyncio
from collections.abc import Callable
from http import HTTPMethod
from typing import Any, cast
from unittest.mock import AsyncMock, call

import orjson
import pytest
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.http import ARRAY_WRAPPER, URI_BEHAVIORS_PREVIEW
from aioamazondevices.const.metadata import ALEXA_INFO_SKILLS
from aioamazondevices.exceptions import (
    CannotConnect,
    CannotRetrieveData,
    InvalidInputError,
)
from aioamazondevices.implementation import sequence
from aioamazondevices.structures import (
    AmazonDevice,
    AmazonSequenceNode,
    AmazonSequenceType,
)

from .const import (
    TEST_CUSTOMER_ID,
    TEST_DEVICE_TYPE,
    TEST_MUSIC_PROVIDER_ID,
    TEST_SERIAL_1,
    TEST_SERIAL_2,
)

MARKER = "synthetic-private-sequence-marker"
OPAQUE_NODE = "com.amazon.alexa.behaviors.model.OpaquePayloadOperationNode"
PARALLEL_NODE = "com.amazon.alexa.behaviors.model.ParallelNode"


@pytest.fixture
def post_sequences(api: AmazonEchoApi, monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """Send batches immediately and replace posting them, returning the mock."""
    monkeypatch.setattr(sequence, "SEQUENCE_BATCH_DELAY", 0)
    post_sequences = AsyncMock()
    monkeypatch.setattr(api._sequence_handler, "_post_sequences", post_sequences)
    return post_sequences


def _node(
    device: AmazonDevice, message_type: str, message_body: str
) -> AmazonSequenceNode:
    """Build a sequence node whose operation node identifies its inputs."""
    return AmazonSequenceNode(
        message_type=message_type,
        message_body=message_body,
        music_provider_id=None,
        device=device,
        operation_node={"device": device.serial_number, "body": message_body},
    )


async def _wait_for_batches(api: AmazonEchoApi) -> None:
    """Wait for all pending batches to be processed."""
    await asyncio.gather(*api._sequence_handler._tasks)


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(
    ("message_type", "message_body", "expected"),
    [
        pytest.param(
            AmazonSequenceType.Speak,
            "Hello",
            {
                "textToSpeak": "Hello",
                "target": {
                    "customerId": TEST_CUSTOMER_ID,
                    "devices": [
                        {
                            "deviceSerialNumber": TEST_SERIAL_1,
                            "deviceTypeId": TEST_DEVICE_TYPE,
                        }
                    ],
                },
                "skillId": "amzn1.ask.1p.saysomething",
            },
            id="speak",
        ),
        pytest.param(
            AmazonSequenceType.Sound,
            "bell_02",
            {"soundStringId": "bell_02", "skillId": "amzn1.ask.1p.sound"},
            id="sound",
        ),
        pytest.param(
            AmazonSequenceType.Music,
            "jazz",
            {
                "searchPhrase": "jazz",
                "sanitizedSearchPhrase": "jazz",
                "musicProviderId": TEST_MUSIC_PROVIDER_ID,
            },
            id="music",
        ),
        pytest.param(
            AmazonSequenceType.TextCommand,
            "turn on the lights",
            {"skillId": "amzn1.ask.1p.tellalexa", "text": "turn on the lights"},
            id="text-command",
        ),
        pytest.param(
            AmazonSequenceType.LaunchSkill,
            "amzn1.ask.skill.123",
            {
                "targetDevice": {
                    "deviceType": TEST_DEVICE_TYPE,
                    "deviceSerialNumber": TEST_SERIAL_1,
                },
                "connectionRequest": {
                    "uri": "connection://AMAZON.Launch/amzn1.ask.skill.123"
                },
            },
            id="launch-skill",
        ),
        pytest.param(ALEXA_INFO_SKILLS[0], "", {}, id="info-skill"),
        pytest.param(AmazonSequenceType.Volume, "35", {"value": "35"}, id="volume"),
        pytest.param(
            AmazonSequenceType.Stop,
            "",
            {
                "devices": [
                    {
                        "deviceSerialNumber": TEST_SERIAL_1,
                        "deviceType": TEST_DEVICE_TYPE,
                    }
                ],
                "skillId": "amzn1.ask.1p.alexadevicecontrols",
            },
            id="stop",
        ),
    ],
)
async def test_build_operation_node(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    message_type: str,
    message_body: str,
    expected: dict[str, Any],
) -> None:
    """Each message type builds its own payload on top of the device details.

    The music provider is passed to every type but used only by music.
    """
    node = api._sequence_handler._build_operation_node(
        make_device(TEST_SERIAL_1), message_type, message_body, TEST_MUSIC_PROVIDER_ID
    )

    assert node == {
        "@type": OPAQUE_NODE,
        "type": message_type,
        "operationPayload": {
            "deviceType": TEST_DEVICE_TYPE,
            "deviceSerialNumber": TEST_SERIAL_1,
            "locale": api._session_state_data.language,
            "customerId": TEST_CUSTOMER_ID,
            **expected,
        },
    }


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
async def test_build_operation_node_unknown_type_raises(
    api: AmazonEchoApi, make_device: Callable[..., AmazonDevice]
) -> None:
    """An unrecognised message type is rejected."""
    with pytest.raises(ValueError, match="is not recognised"):
        api._sequence_handler._build_operation_node(
            make_device(TEST_SERIAL_1), "Alexa.Unknown", ""
        )


@pytest.mark.anyio
async def test_build_operation_node_requires_login(
    api: AmazonEchoApi, make_device: Callable[..., AmazonDevice]
) -> None:
    """A message cannot be built before logging in."""
    with pytest.raises(CannotConnect, match="as not logged in"):
        api._sequence_handler._build_operation_node(
            make_device(TEST_SERIAL_1), AmazonSequenceType.Speak, "Hello"
        )


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
async def test_build_operation_node_routine_replaces_placeholders(
    api: AmazonEchoApi, make_device: Callable[..., AmazonDevice]
) -> None:
    """A routine's start node is used with its device placeholders filled in."""
    start_node = {
        "nodesToExecute": [
            {
                "operationPayload": {
                    "deviceSerialNumber": "ALEXA_CURRENT_DSN",
                    "deviceType": "ALEXA_CURRENT_DEVICE_TYPE",
                    "text": "Good morning",
                }
            }
        ]
    }
    handler = api._sequence_handler
    handler._routines = {"Morning": {"startNode": start_node}}

    node = handler._build_operation_node(
        make_device(TEST_SERIAL_1), AmazonSequenceType.Routines, "Morning"
    )

    assert node == {
        "nodesToExecute": [
            {
                "operationPayload": {
                    "deviceSerialNumber": TEST_SERIAL_1,
                    "deviceType": TEST_DEVICE_TYPE,
                    "text": "Good morning",
                }
            }
        ]
    }
    # The stored routine is left unchanged for the next device.
    payload = start_node["nodesToExecute"][0]["operationPayload"]
    assert payload["deviceSerialNumber"] == "ALEXA_CURRENT_DSN"


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
async def test_build_operation_node_routine_with_empty_start_node(
    api: AmazonEchoApi, make_device: Callable[..., AmazonDevice]
) -> None:
    """A routine with an empty start node has no placeholders to replace."""
    handler = api._sequence_handler
    handler._routines = {"Morning": {"startNode": {}}}

    node = handler._build_operation_node(
        make_device(TEST_SERIAL_1), AmazonSequenceType.Routines, "Morning"
    )

    assert node == {}


@pytest.mark.anyio
async def test_update_routines_keeps_enabled_routines(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """Only enabled routines are stored, keyed by name."""
    mock_json_response(
        {
            ARRAY_WRAPPER: [
                {"name": "Morning", "status": "ENABLED", "sequence": {"id": 1}},
                {"name": "Night", "status": "DISABLED", "sequence": {"id": 2}},
                {"name": "Evening", "status": "ENABLED", "sequence": {"id": 3}},
            ]
        }
    )

    await api.update_routines()

    assert api.routines == ["Morning", "Evening"]
    assert api._sequence_handler._routines["Evening"] == {"id": 3}


@pytest.mark.anyio
async def test_update_routines_without_routines(
    api: AmazonEchoApi, mock_json_response: Callable[[dict[str, Any]], AsyncMock]
) -> None:
    """A response with no routines list clears the routines."""
    mock_json_response({})
    api._sequence_handler._routines = {"Morning": {}}

    await api.update_routines()

    assert api.routines == []


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
async def test_post_sequences_groups_devices_in_parallel(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
) -> None:
    """The same message to different devices runs in parallel, others in series."""
    session_request = mock_json_response({})
    device = make_device(TEST_SERIAL_1)
    other_device = make_device(TEST_SERIAL_2)
    nodes = [
        _node(device, AmazonSequenceType.Speak, "Hello"),
        _node(other_device, AmazonSequenceType.Speak, "Hello"),
        _node(device, AmazonSequenceType.Speak, "Goodbye"),
    ]

    await api._sequence_handler._post_sequences(nodes)

    (request,) = session_request.await_args_list
    kwargs = request.kwargs
    assert kwargs["method"] == HTTPMethod.POST
    assert kwargs["url"] == URL.joinpath(
        api._session_state_data.alexa_website_url, URI_BEHAVIORS_PREVIEW
    )
    assert kwargs["json_data"] is True
    assert kwargs["fail_fast"] is True
    assert kwargs["follow_redirects"] is False
    input_data = kwargs["input_data"]
    assert input_data["behaviorId"] == "PREVIEW"
    assert input_data["status"] == "ENABLED"
    assert orjson.loads(input_data["sequenceJson"]) == {
        "@type": "com.amazon.alexa.behaviors.model.Sequence",
        "startNode": {
            "@type": "com.amazon.alexa.behaviors.model.SerialNode",
            "nodesToExecute": [
                {
                    "@type": PARALLEL_NODE,
                    "nodesToExecute": [
                        nodes[0].operation_node,
                        nodes[1].operation_node,
                    ],
                },
                nodes[2].operation_node,
            ],
        },
    }


@pytest.mark.anyio
async def test_post_sequences_requires_login(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    make_device: Callable[..., AmazonDevice],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Nothing is posted before logging in."""
    session_request = mock_json_response({})

    await api._sequence_handler._post_sequences(
        [_node(make_device(TEST_SERIAL_1), AmazonSequenceType.Speak, "Hello")]
    )

    session_request.assert_not_awaited()
    assert "No login data available, cannot send sequences" in caplog.text


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
async def test_send_message_batches_messages(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    post_sequences: AsyncMock,
) -> None:
    """Messages sent together are posted as one batch, later ones as another."""
    handler = api._sequence_handler
    device = make_device(TEST_SERIAL_1)
    other_device = make_device(TEST_SERIAL_2)

    await handler.send_message(device, AmazonSequenceType.Speak, "Hello")
    await handler.send_message(other_device, AmazonSequenceType.Speak, "Hello")
    await _wait_for_batches(api)
    await handler.send_message(device, AmazonSequenceType.Volume, "20")
    await _wait_for_batches(api)

    batches = [batch.args[0] for batch in post_sequences.await_args_list]
    assert [[node.device for node in batch] for batch in batches] == [
        [device, other_device],
        [device],
    ]
    assert batches[1][0] == AmazonSequenceNode(
        message_type=AmazonSequenceType.Volume,
        message_body="20",
        music_provider_id=None,
        device=device,
        operation_node=handler._build_operation_node(
            device, AmazonSequenceType.Volume, "20"
        ),
    )
    assert handler._buffer == []
    assert not handler._batch_pending


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
async def test_process_batch_logs_failure(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    post_sequences: AsyncMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failed post is logged rather than raised, and later batches still run."""
    post_sequences.side_effect = [CannotConnect("boom"), None]
    handler = api._sequence_handler
    device = make_device(TEST_SERIAL_1)

    await handler.send_message(device, AmazonSequenceType.Speak, "Hello")
    await _wait_for_batches(api)
    await handler.send_message(device, AmazonSequenceType.Speak, "Again")
    await _wait_for_batches(api)

    assert "Failed to send batch of 1 operations" in caplog.text
    assert [
        [node.message_body for node in batch.args[0]]
        for batch in post_sequences.await_args_list
    ] == [["Hello"], ["Again"]]


@pytest.mark.anyio
async def test_process_batch_with_empty_buffer_posts_nothing(
    api: AmazonEchoApi, post_sequences: AsyncMock
) -> None:
    """A batch with nothing buffered does not post."""
    await api._sequence_handler._process_batch()

    post_sequences.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method", "message_type"),
    [
        pytest.param("call_alexa_sound", AmazonSequenceType.Sound, id="sound"),
        pytest.param(
            "call_alexa_text_command",
            AmazonSequenceType.TextCommand,
            id="text-command",
        ),
        pytest.param("call_alexa_skill", AmazonSequenceType.LaunchSkill, id="skill"),
    ],
)
async def test_api_calls_send_to_each_member(
    api: AmazonEchoApi,
    send_message: AsyncMock,
    speaker_group: AmazonDevice,
    method: str,
    message_type: AmazonSequenceType,
) -> None:
    """Commands to a speaker group are sent to every member."""
    devices = api._device_handler.devices
    argument = "test argument"

    await getattr(api, method)(speaker_group, argument)

    assert send_message.await_args_list == [
        call(devices[TEST_SERIAL_1], message_type, argument, None),
        call(devices[TEST_SERIAL_2], message_type, argument, None),
    ]


@pytest.mark.anyio
async def test_call_alexa_info_skill_sends_to_each_member(
    api: AmazonEchoApi, send_message: AsyncMock, speaker_group: AmazonDevice
) -> None:
    """An info skill is sent to every member with an empty body."""
    devices = api._device_handler.devices
    info_skill = ALEXA_INFO_SKILLS[0]

    await api.call_alexa_info_skill(speaker_group, info_skill)

    assert send_message.await_args_list == [
        call(devices[TEST_SERIAL_1], info_skill, "", None),
        call(devices[TEST_SERIAL_2], info_skill, "", None),
    ]


@pytest.mark.anyio
async def test_call_alexa_info_skill_unknown_raises(
    api: AmazonEchoApi, send_message: AsyncMock, speaker_group: AmazonDevice
) -> None:
    """An unsupported info skill is rejected before anything is sent."""
    with pytest.raises(InvalidInputError, match="Unsupported info skill"):
        await api.call_alexa_info_skill(speaker_group, "Alexa.Nope")

    send_message.assert_not_awaited()


@pytest.mark.anyio
async def test_call_alexa_speak_sends_to_device(
    api: AmazonEchoApi, send_message: AsyncMock, speaker_group: AmazonDevice
) -> None:
    """Speak is sent once to the device itself, not to each member."""
    await api.call_alexa_speak(speaker_group, "Hello")

    send_message.assert_awaited_once_with(
        speaker_group, AmazonSequenceType.Speak, "Hello"
    )


@pytest.mark.anyio
async def test_call_routine_uses_default_device(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    send_message: AsyncMock,
) -> None:
    """Routines are run on the default device."""
    default_device = make_device(TEST_SERIAL_1)
    default_device.device_cluster_members = {TEST_SERIAL_1: None}
    api._device_handler._final_devices = {TEST_SERIAL_1: default_device}
    api._default_device_serial = TEST_SERIAL_1

    await api.call_routine("Morning")

    send_message.assert_awaited_once_with(
        default_device, AmazonSequenceType.Routines, "Morning", None
    )


@pytest.mark.anyio
async def test_sequence_login_failure_is_private(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Neither device identifier nor message type appears in login errors."""
    with pytest.raises(CannotConnect, match="as not logged in") as caught:
        api._sequence_handler._build_operation_node(make_device(MARKER), MARKER, MARKER)
    assert MARKER not in str(caught.value)
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize("message_type", [MARKER, [], None])
async def test_sequence_unknown_type_is_private(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    message_type: object,
) -> None:
    """Unknown message types raise the existing error without echoing input."""
    with pytest.raises(ValueError, match=r"^Message type is not recognised$"):
        api._sequence_handler._build_operation_node(
            make_device(TEST_SERIAL_1), cast("str", message_type), MARKER
        )


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(("serial", "device_type"), [("", "valid"), ("valid", " ")])
async def test_sequence_invalid_device(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    serial: str,
    device_type: str,
) -> None:
    """Invalid device identifiers must not enter the batch."""
    handler = api._sequence_handler
    with pytest.raises(InvalidInputError, match="Invalid Amazon sequence device"):
        await handler.send_message(
            make_device(serial, device_type=device_type),
            AmazonSequenceType.Speak,
            MARKER,
        )
    assert not handler._buffer
    assert not handler._tasks


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(
    "message_type",
    [
        AmazonSequenceType.Speak,
        AmazonSequenceType.Announcement,
        AmazonSequenceType.Sound,
        AmazonSequenceType.Music,
        AmazonSequenceType.TextCommand,
        AmazonSequenceType.LaunchSkill,
        AmazonSequenceType.Routines,
    ],
)
async def test_sequence_text_operations_require_text(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    message_type: AmazonSequenceType,
) -> None:
    """Do not coerce non-text bodies into commands or routine names."""
    with pytest.raises(InvalidInputError, match="Invalid Amazon sequence message body"):
        await api._sequence_handler.send_message(
            make_device(TEST_SERIAL_1), message_type, 42.0
        )
    assert not api._sequence_handler._buffer


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize("provider", [None, "", " "])
async def test_sequence_music_requires_provider(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    provider: str | None,
) -> None:
    """Reject missing music provider identifiers without enqueuing."""
    with pytest.raises(InvalidInputError, match="Invalid Amazon music provider"):
        await api._sequence_handler.send_message(
            make_device(TEST_SERIAL_1), AmazonSequenceType.Music, MARKER, provider
        )
    assert not api._sequence_handler._buffer


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
async def test_sequence_announcement_invalid_display(
    api: AmazonEchoApi, make_device: Callable[..., AmazonDevice]
) -> None:
    """Reject invalid display text without changing spoken content."""
    with pytest.raises(InvalidInputError, match="Invalid Amazon announcement display"):
        await api._sequence_handler.send_message(
            make_device(TEST_SERIAL_1),
            AmazonSequenceType.Announcement,
            MARKER,
            display_text=cast("str", 42),
        )
    assert not api._sequence_handler._buffer


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize("members", [{"": None}, {TEST_SERIAL_1: " "}])
async def test_sequence_announcement_invalid_target(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    members: dict[str, str | None],
) -> None:
    """Reject the complete announcement rather than silently dropping a target."""
    device = make_device(TEST_SERIAL_1)
    device.device_cluster_members = members
    with pytest.raises(InvalidInputError, match="Invalid Amazon announcement target"):
        await api._sequence_handler.send_message(
            device, AmazonSequenceType.Announcement, MARKER
        )
    assert not api._sequence_handler._buffer


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
async def test_sequence_announcement_preserves_optional_member_type(
    api: AmazonEchoApi, make_device: Callable[..., AmazonDevice]
) -> None:
    """A member with unknown device type retains the original payload semantics."""
    device = make_device(TEST_SERIAL_1)
    device.device_cluster_members = {
        TEST_SERIAL_1: TEST_DEVICE_TYPE,
        TEST_SERIAL_2: None,
    }
    node = api._sequence_handler._build_operation_node(
        device, AmazonSequenceType.Announcement, MARKER
    )
    assert node["operationPayload"]["target"]["devices"] == [
        {"deviceSerialNumber": TEST_SERIAL_1, "deviceTypeId": TEST_DEVICE_TYPE},
        {"deviceSerialNumber": TEST_SERIAL_2, "deviceTypeId": None},
    ]


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize("routine", [None, MARKER, {}, {"startNode": MARKER}])
async def test_sequence_unavailable_routine_is_private(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    routine: object,
) -> None:
    """A missing or invalid routine raises a neutral error, not a raw KeyError."""
    handler = api._sequence_handler
    handler._routines = {} if routine is None else {MARKER: routine}
    with pytest.raises(
        InvalidInputError, match="Amazon routine is unavailable or invalid"
    ):
        await handler.send_message(
            make_device(TEST_SERIAL_1), AmazonSequenceType.Routines, MARKER
        )
    assert not handler._buffer


@pytest.mark.anyio
@pytest.mark.parametrize("entries", [None, MARKER, {}])
async def test_sequence_invalid_routine_envelope_keeps_cache(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    entries: object,
) -> None:
    """A malformed routine collection does not replace the previous cache."""
    handler = api._sequence_handler
    original: dict[str, Any] = {MARKER: {"startNode": {}}}
    handler._routines = original
    mock_json_response({ARRAY_WRAPPER: entries})
    with pytest.raises(CannotRetrieveData, match="Invalid Amazon routines response"):
        await handler.update_routines()
    assert handler._routines is original


@pytest.mark.anyio
async def test_sequence_routine_entries_are_filtered(
    api: AmazonEchoApi,
    mock_json_response: Callable[[dict[str, Any]], AsyncMock],
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Keep valid routine data without logging names or malformed entries."""
    valid = {"name": MARKER, "status": "ENABLED", "sequence": {"startNode": {}}}
    mock_json_response(
        {
            ARRAY_WRAPPER: [
                None,
                MARKER,
                {**valid, "status": "DISABLED"},
                {**valid, "name": []},
                {**valid, "name": " "},
                {**valid, "sequence": MARKER},
                valid,
            ]
        }
    )
    await api.update_routines()
    assert api.routines == [MARKER]
    assert MARKER not in debug_logs.text


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(
    "origin",
    [
        "https://www.amazon.com",
        "http://alexa.amazon.com",
        "https://alexa.amazon.com/path",
    ],
)
async def test_sequence_rejects_wrong_origin(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    monkeypatch: pytest.MonkeyPatch,
    origin: str,
) -> None:
    """Neither fetching nor posting routines may leave the Alexa role."""
    monkeypatch.setattr(
        type(api._session_state_data),
        "alexa_website_url",
        property(lambda _: URL(origin)),
    )
    request = AsyncMock()
    monkeypatch.setattr(api._http_wrapper, "session_request", request)
    handler = api._sequence_handler
    with pytest.raises(CannotConnect):
        await handler.update_routines()
    with pytest.raises(CannotConnect):
        await handler._post_sequences(
            [_node(make_device(TEST_SERIAL_1), AmazonSequenceType.Speak, MARKER)]
        )
    request.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
async def test_sequence_batch_error_has_no_traceback(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    post_sequences: AsyncMock,
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Failed batches disclose only counts, and subsequent batches still run."""
    post_sequences.side_effect = [RuntimeError(MARKER), None]
    handler = api._sequence_handler
    device = make_device(TEST_SERIAL_1)
    await handler.send_message(device, AmazonSequenceType.Speak, MARKER)
    await _wait_for_batches(api)
    await handler.send_message(device, AmazonSequenceType.Speak, "Later")
    await _wait_for_batches(api)
    expected_batch_count = 2
    assert post_sequences.await_count == expected_batch_count
    assert MARKER not in debug_logs.text
    records = [
        record
        for record in debug_logs.records
        if "Failed to send batch" in record.getMessage()
    ]
    assert len(records) == 1
    assert records[0].exc_info is None


@pytest.mark.anyio
@pytest.mark.usefixtures("logged_in")
async def test_sequence_batch_cancellation_propagates(
    api: AmazonEchoApi,
    make_device: Callable[..., AmazonDevice],
    post_sequences: AsyncMock,
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Cancellation during posting is not swallowed or logged as a batch failure."""
    handler = api._sequence_handler
    handler._buffer.append(
        _node(make_device(TEST_SERIAL_1), AmazonSequenceType.Speak, MARKER)
    )
    post_sequences.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await handler._process_batch()
    assert not handler._batch_pending
    assert not handler._buffer
    assert "Failed to send batch" not in debug_logs.text
