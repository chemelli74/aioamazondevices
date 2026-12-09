# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the AVS HTTP2 push client."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any
from unittest.mock import AsyncMock, call

import anyio
import httpx
import orjson
import pytest
from h2.errors import ErrorCodes
from h2.events import ConnectionTerminated
from yarl import URL

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.const.http import HTTP2_DIRECTIVES_VERSION, REFRESH_ACCESS_TOKEN
from aioamazondevices.exceptions import (
    AVSStreamEndedUnexpectedly,
    CannotAuthenticate,
    CannotConnect,
    CannotRetrieveData,
    UpdatedAVSSite,
)
from aioamazondevices.implementation import http2
from aioamazondevices.implementation.http2 import (
    AmazonHTTP2Client,
    AvsDirectiveStreamParser,
    _extract_rendering_updates,
    _process_rendering_update,
    _TaskAction,
)
from aioamazondevices.structures import AmazonPushMessage

from .const import TEST_ACCESS_TOKEN, TEST_SERIAL_1

AVS_SITE = URL("https://bob-dispatch-prod-eu.amazon.com")
NEW_AVS_SITE = URL("https://bob-dispatch-prod-na.amazon.com")
BOUNDARY = "avs-boundary"
DELIMITER = f"--{BOUNDARY}".encode()
MULTIPART = f'multipart/related; boundary="{BOUNDARY}"'
VOLUME_PAYLOAD = {"dopplerId": {"deviceSerialNumber": TEST_SERIAL_1}}
CONNECT_ERROR = httpx.ConnectError("refused")


def _part(body: dict[str, Any]) -> bytes:
    """Build one JSON part of a multipart AVS response."""
    return b"Content-Type: application/json\r\n\r\n" + orjson.dumps(body)


def _multipart(*parts: bytes) -> bytes:
    """Build a multipart body, which starts with a delimiter like the AVS stream."""
    return b"".join(DELIMITER + b"\r\n" + part + b"\r\n" for part in parts) + DELIMITER


def _update(
    resource_id: str = AmazonPushMessage.VolumeChange.value,
    payload: object = VOLUME_PAYLOAD,
    **fields: object,
) -> dict[str, Any]:
    """Build a rendering update for a push event."""
    return {
        "resourceId": resource_id,
        "resourceMetadata": {"payload": payload},
        **fields,
    }


def _directive(*updates: object) -> dict[str, Any]:
    """Build a directive carrying the given rendering updates."""
    return {"directive": {"payload": {"renderingUpdates": list(updates)}}}


def _caused(exc: BaseException, cause: BaseException) -> BaseException:
    """Return exc with cause set as its __cause__."""
    exc.__cause__ = cause
    return exc


def _goaway(error_code: ErrorCodes) -> Exception:
    """Return an h2 error wrapping a GOAWAY frame with the given error code."""
    terminated = ConnectionTerminated()
    terminated.error_code = error_code
    return Exception(terminated)


async def _stream(*chunks: bytes) -> AsyncIterator[bytes]:
    """Yield the chunks of a directives stream, then end it."""
    for chunk in chunks:
        yield chunk


async def _open_stream(*chunks: bytes) -> AsyncIterator[bytes]:
    """Yield the chunks of a directives stream, then keep it open."""
    for chunk in chunks:
        yield chunk
    await asyncio.Event().wait()


@dataclass
class AvsServer:
    """A fake AVS server, serving one canned response per endpoint."""

    directives: httpx.Response = field(
        default_factory=lambda: httpx.Response(
            HTTPStatus.OK, headers={"content-type": MULTIPART}
        )
    )
    events: httpx.Response = field(
        default_factory=lambda: httpx.Response(HTTPStatus.NO_CONTENT)
    )
    ping: httpx.Response = field(
        default_factory=lambda: httpx.Response(HTTPStatus.NO_CONTENT)
    )
    requests: list[httpx.Request] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        """Return the response for the requested endpoint."""
        self.requests.append(request)
        endpoint = request.url.path.rsplit("/", 1)[-1]
        response: httpx.Response = getattr(self, endpoint)
        return response

    def set_stream(self, content: AsyncIterator[bytes]) -> None:
        """Serve the given content on the directives stream."""
        self.directives = httpx.Response(
            HTTPStatus.OK, headers={"content-type": MULTIPART}, content=content
        )


@pytest.fixture
def avs_server() -> AvsServer:
    """Return the fake AVS server."""
    return AvsServer()


@pytest.fixture
async def client(
    logged_in: AmazonEchoApi, avs_server: AvsServer
) -> AsyncIterator[AmazonHTTP2Client]:
    """Return a logged in HTTP2 client talking to the fake AVS server."""
    api = logged_in
    api._session_state_data.login_stored_data["customer_info"] = {"home_region": "eu"}
    transport = httpx.MockTransport(avs_server.handle)
    async with httpx.AsyncClient(transport=transport) as httpx_client:
        yield AmazonHTTP2Client(
            api._http_wrapper, api._session_state_data, httpx_client
        )


@pytest.fixture
def push_events(client: AmazonHTTP2Client) -> list[tuple[str, dict[str, Any]]]:
    """Subscribe to push events and return the list they are recorded in."""
    received: list[tuple[str, dict[str, Any]]] = []

    async def on_push_event(event_type: str, payload: dict[str, Any]) -> None:
        received.append((event_type, payload))

    client.on_push_event.append(on_push_event)
    client.on_push_event.freeze()
    return received


@pytest.fixture
def avs_directives(
    client: AmazonHTTP2Client, monkeypatch: pytest.MonkeyPatch
) -> AsyncMock:
    """Replace the stream and ping tasks, returning the stream mock."""
    get_avs_directives = AsyncMock()
    monkeypatch.setattr(client, "_get_avs_directives", get_avs_directives)
    monkeypatch.setattr(client, "_ping_loop", AsyncMock())
    return get_avs_directives


@pytest.mark.parametrize(
    ("chunk_json", "expected", "message"),
    [
        pytest.param(_directive(_update()), [_update()], "", id="rendering-updates"),
        pytest.param({"directive": {}}, None, "Malformed directive", id="missing"),
        pytest.param({"directive": None}, None, "Malformed directive", id="null"),
        pytest.param(
            {"directive": {"payload": {"renderingUpdates": {}}}},
            None,
            "Malformed renderingUpdates",
            id="not-a-list",
        ),
    ],
)
def test_extract_rendering_updates(
    caplog: pytest.LogCaptureFixture,
    chunk_json: dict[str, Any],
    expected: list[object] | None,
    message: str,
) -> None:
    """Rendering updates are read from the directive, and malformed ones warn."""
    assert _extract_rendering_updates(chunk_json) == expected
    assert message in caplog.text


@pytest.mark.parametrize(
    ("rendering_update", "message"),
    [
        pytest.param("update", "Malformed rendering update node", id="not-a-dict"),
        pytest.param(_update(resource_id=""), "Missing resourceId", id="no-resource"),
        pytest.param(
            {"resourceId": AmazonPushMessage.VolumeChange.value},
            "Malformed resourceMetadata",
            id="no-metadata",
        ),
        pytest.param(_update(payload=[]), "Malformed push payload", id="bad-payload"),
        pytest.param(
            _update(resource_id="PUSH_SOMETHING_NEW"),
            "Unknown HTTP2 push message",
            id="unknown-type",
        ),
    ],
)
def test_process_rendering_update_rejects(
    caplog: pytest.LogCaptureFixture, rendering_update: object, message: str
) -> None:
    """Malformed and unknown updates are dropped."""
    assert _process_rendering_update(rendering_update) is None
    assert message in caplog.text


def test_process_rendering_update_omits_logged_payload(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Push payloads and unknown event types are omitted from logs."""
    update = _update(
        resource_id="PUSH_SOMETHING_NEW",
        payload={**VOLUME_PAYLOAD, "user_id": "secret_user_id"},
    )

    assert _process_rendering_update(update) is None
    assert "Unknown HTTP2 push message" in caplog.text
    assert TEST_SERIAL_1 not in caplog.text
    assert "PUSH_SOMETHING_NEW" not in caplog.text
    assert "secret_user_id" not in caplog.text


@pytest.mark.parametrize(
    ("rendering_update", "expected"),
    [
        pytest.param(
            _update(),
            (AmazonPushMessage.VolumeChange.value, VOLUME_PAYLOAD),
            id="known-type",
        ),
        pytest.param(
            _update(
                AmazonPushMessage.NotificationChange.value,
                {"notificationVersion": 1, "dopplerId": None},
            ),
            (
                AmazonPushMessage.NotificationChange.value,
                {"notificationVersion": 1, "dopplerId": None},
            ),
            id="new-notification",
        ),
        pytest.param(
            _update(resource_id="", payload={}, route="EventBus:AlexaMobile::FDAL"),
            (AmazonPushMessage.SmartHome.value, {}),
            id="smart-home-route",
        ),
    ],
)
def test_process_rendering_update_accepts(
    rendering_update: dict[str, Any], expected: tuple[str, dict[str, Any]]
) -> None:
    """Known updates return their event type and payload."""
    assert _process_rendering_update(rendering_update) == expected


def test_stream_parser_splits_parts_across_chunks() -> None:
    """Parts are returned once complete, even when a delimiter is split."""
    parser = AvsDirectiveStreamParser(DELIMITER)

    assert parser.feed(DELIMITER + b"\r\nfirst\r\n" + DELIMITER[:4]) == [b""]
    assert parser.feed(DELIMITER[4:] + b"\r\nsecond\r\n" + DELIMITER) == [
        b"first",
        b"second",
    ]
    assert parser.feed(b"partial") == []


def test_stream_parser_limits_buffer_size(monkeypatch: pytest.MonkeyPatch) -> None:
    """A part that never ends cannot grow the buffer without limit."""
    monkeypatch.setattr(http2, "_MAX_BUFFER_SIZE", 8)
    parser = AvsDirectiveStreamParser(DELIMITER)

    with pytest.raises(BufferError):
        parser.feed(b"123456789")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("conn_exc", "root", "expected"),
    [
        pytest.param(CONNECT_ERROR, CONNECT_ERROR, True, id="other-transport-error"),
        pytest.param(
            httpx.ReadError(""),
            anyio.ClosedResourceError(),
            False,
            id="read-error-client-closed",
        ),
        pytest.param(
            httpx.ReadError(""), OSError("reset"), True, id="read-error-other"
        ),
        pytest.param(
            httpx.RemoteProtocolError(""),
            Exception("Server disconnected"),
            False,
            id="server-disconnected",
        ),
        pytest.param(
            httpx.RemoteProtocolError(""),
            _goaway(ErrorCodes.NO_ERROR),
            False,
            id="goaway-no-error",
        ),
        pytest.param(
            httpx.RemoteProtocolError(""),
            _goaway(ErrorCodes.PROTOCOL_ERROR),
            True,
            id="goaway-protocol-error",
        ),
        pytest.param(httpx.RemoteProtocolError(""), Exception(), True, id="no-details"),
    ],
)
async def test_is_informative(
    client: AmazonHTTP2Client,
    conn_exc: httpx.TransportError,
    root: BaseException,
    expected: bool,
) -> None:
    """Expected connection drops are not worth a warning, other errors are."""
    assert client.is_informative(conn_exc, root) is expected


@pytest.mark.anyio
async def test_bearer_token_required(client: AmazonHTTP2Client) -> None:
    """Requests cannot be made without an access token."""
    del client._session_state_data.login_stored_data[REFRESH_ACCESS_TOKEN]

    with pytest.raises(CannotAuthenticate, match="No access token available"):
        client._get_bearer_token()


@pytest.mark.anyio
async def test_check_avs_site_correct_site(
    client: AmazonHTTP2Client, avs_server: AvsServer
) -> None:
    """An empty response from the events endpoint keeps the site."""
    await client._check_avs_site()

    (request,) = avs_server.requests
    assert request.method == "POST"
    assert str(request.url) == f"{AVS_SITE}/v{HTTP2_DIRECTIVES_VERSION}/events"
    assert request.headers["Authorization"] == f"Bearer {TEST_ACCESS_TOKEN}"
    assert client._avs_directive_site == AVS_SITE


@pytest.mark.anyio
async def test_check_avs_site_updates_site(
    client: AmazonHTTP2Client, avs_server: AvsServer
) -> None:
    """A response naming another endpoint switches to that site for later requests."""
    avs_server.events = httpx.Response(
        HTTPStatus.OK,
        headers={"content-type": MULTIPART},
        content=_multipart(
            _part({"directive": {"payload": {"endpoint": str(NEW_AVS_SITE)}}})
        ),
    )

    with pytest.raises(UpdatedAVSSite):
        await client._check_avs_site()
    avs_server.events = httpx.Response(HTTPStatus.NO_CONTENT)
    await client._check_avs_site()

    assert client._avs_directive_site == NEW_AVS_SITE
    assert [str(request.url) for request in avs_server.requests] == [
        f"{AVS_SITE}/v{HTTP2_DIRECTIVES_VERSION}/events",
        f"{NEW_AVS_SITE}/v{HTTP2_DIRECTIVES_VERSION}/events",
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("content", "message"),
    [
        pytest.param(
            _multipart(b"Content-Type: text/plain\r\n\r\nnope"),
            "Could not extract JSON",
            id="no-json",
        ),
        pytest.param(
            _multipart(_part({"directive": {"payload": {}}})),
            "Could not extract AVS site",
            id="no-endpoint",
        ),
    ],
)
async def test_check_avs_site_unreadable_response_keeps_site(
    client: AmazonHTTP2Client,
    avs_server: AvsServer,
    caplog: pytest.LogCaptureFixture,
    content: bytes,
    message: str,
) -> None:
    """A response without a usable endpoint keeps the site."""
    avs_server.events = httpx.Response(
        HTTPStatus.OK, headers={"content-type": MULTIPART}, content=content
    )

    await client._check_avs_site()

    assert message in caplog.text
    assert client._avs_directive_site == AVS_SITE


@pytest.mark.anyio
async def test_stream_delivers_push_events(
    client: AmazonHTTP2Client,
    avs_server: AvsServer,
    push_events: list[tuple[str, dict[str, Any]]],
) -> None:
    """Push events in the stream are sent to subscribers, malformed parts skipped."""
    volume = _update()
    media = _update(AmazonPushMessage.MediaChange.value, {"dopplerId": None})
    body = _multipart(
        _part(_directive(volume, "malformed")),
        b"Content-Type: text/plain\r\n\r\nnot json",
        _part({"directive": None}),
        _part(_directive(media)),
    )
    # Split the body so that a part spans two chunks.
    avs_server.set_stream(_stream(body[:50], body[50:]))

    await client._stream_and_process()

    assert push_events == [
        (AmazonPushMessage.VolumeChange.value, VOLUME_PAYLOAD),
        (AmazonPushMessage.MediaChange.value, {"dopplerId": None}),
    ]
    stream_request, check_site_request = avs_server.requests
    assert str(stream_request.url) == (
        f"{AVS_SITE}/v{HTTP2_DIRECTIVES_VERSION}/directives"
    )
    assert stream_request.headers["Authorization"] == f"Bearer {TEST_ACCESS_TOKEN}"
    assert stream_request.headers["Accept"] == "multipart/related"
    # The empty part before the first delimiter triggers the site check.
    assert check_site_request.url.path.endswith("/events")
    assert not client._connected_event.is_set()


@pytest.mark.anyio
async def test_stream_subscriber_error_is_logged(
    client: AmazonHTTP2Client,
    avs_server: AvsServer,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failing subscriber is logged and later events are still delivered."""
    on_push_event = AsyncMock(side_effect=[ValueError("boom"), None])
    client.on_push_event.append(on_push_event)
    client.on_push_event.freeze()
    avs_server.set_stream(_stream(_multipart(_part(_directive(_update(), _update())))))

    await client._stream_and_process()

    assert "Error processing push event type <PUSH_VOLUME_CHANGE>" in caplog.text
    assert "boom" not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)
    assert on_push_event.await_args_list == [
        call(AmazonPushMessage.VolumeChange.value, VOLUME_PAYLOAD),
        call(AmazonPushMessage.VolumeChange.value, VOLUME_PAYLOAD),
    ]


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(CannotConnect("Connection error during POST"), id="connect"),
        pytest.param(
            CannotRetrieveData("Request failed: Service Unavailable"), id="retrieve"
        ),
    ],
)
@pytest.mark.anyio
async def test_stream_subscriber_amazon_error_is_logged_without_traceback(
    client: AmazonHTTP2Client,
    avs_server: AvsServer,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
) -> None:
    """An expected library error is a one-line warning, not a traceback."""
    on_push_event = AsyncMock(side_effect=[error, None])
    client.on_push_event.append(on_push_event)
    client.on_push_event.freeze()
    avs_server.set_stream(_stream(_multipart(_part(_directive(_update(), _update())))))

    await client._stream_and_process()

    [record] = [r for r in caplog.records if "push event" in r.getMessage()]
    assert record.levelname == "WARNING"
    assert record.exc_info is None
    assert record.getMessage() == (
        "Error processing push event type <PUSH_VOLUME_CHANGE>"
    )
    assert on_push_event.await_args_list == [
        call(AmazonPushMessage.VolumeChange.value, VOLUME_PAYLOAD),
        call(AmazonPushMessage.VolumeChange.value, VOLUME_PAYLOAD),
    ]


@pytest.mark.anyio
async def test_stream_subscriber_cancellation_is_raised(
    client: AmazonHTTP2Client, avs_server: AvsServer
) -> None:
    """A cancelled subscriber stops the stream instead of being logged."""
    on_push_event = AsyncMock(side_effect=asyncio.CancelledError)
    client.on_push_event.append(on_push_event)
    client.on_push_event.freeze()
    avs_server.set_stream(_stream(_multipart(_part(_directive(_update(), _update())))))

    with pytest.raises(asyncio.CancelledError):
        await client._stream_and_process()

    on_push_event.assert_awaited_once_with(
        AmazonPushMessage.VolumeChange.value, VOLUME_PAYLOAD
    )


@pytest.mark.anyio
async def test_stream_stops_reading_once_stopped(
    client: AmazonHTTP2Client, avs_server: AvsServer
) -> None:
    """Chunks arriving after a stop are not processed."""
    on_push_event = AsyncMock(side_effect=lambda *_: client._stop_event.set())
    client.on_push_event.append(on_push_event)
    client.on_push_event.freeze()
    first = _multipart(_part(_directive(_update())))
    second = _part(_directive(_update())) + b"\r\n" + DELIMITER
    avs_server.set_stream(_stream(first, second))

    await client._stream_and_process()

    on_push_event.assert_awaited_once()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "status",
    [
        pytest.param(HTTPStatus.UNAUTHORIZED, id="unauthorized"),
        pytest.param(HTTPStatus.FORBIDDEN, id="forbidden"),
        pytest.param(HTTPStatus.PROXY_AUTHENTICATION_REQUIRED, id="proxy-auth"),
    ],
)
async def test_stream_auth_failure(
    client: AmazonHTTP2Client, avs_server: AvsServer, status: HTTPStatus
) -> None:
    """An authentication failure on the stream requires a reauth."""
    avs_server.directives = httpx.Response(status)

    with pytest.raises(CannotAuthenticate, match=f"returned {status.value}"):
        await client._stream_and_process()

    assert not client._connected_event.is_set()


@pytest.mark.anyio
async def test_stream_without_boundary_fails(
    client: AmazonHTTP2Client, avs_server: AvsServer
) -> None:
    """A stream that is not multipart cannot be read."""
    avs_server.directives = httpx.Response(
        HTTPStatus.OK, headers={"content-type": "application/json"}
    )

    with pytest.raises(CannotRetrieveData, match="Missing multipart boundary"):
        await client._stream_and_process()


@pytest.mark.anyio
async def test_stream_buffer_overflow_forces_reconnect(
    client: AmazonHTTP2Client,
    avs_server: AvsServer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A part too large for the buffer fails the stream so it reconnects."""
    monkeypatch.setattr(http2, "_MAX_BUFFER_SIZE", 8)
    avs_server.set_stream(_stream(b"0123456789"))

    with pytest.raises(CannotRetrieveData, match="Buffer exceeded maximum size"):
        await client._stream_and_process()

    assert not client._connected_event.is_set()


@pytest.mark.anyio
async def test_reconnected_is_only_sent_after_first_connect(
    client: AmazonHTTP2Client,
) -> None:
    """Opening the stream for the first time is a connect, not a reconnect."""
    on_connected = AsyncMock()
    client.on_connected.append(on_connected)
    client.on_connected.freeze()
    on_reconnected = AsyncMock()
    client.on_reconnected.append(on_reconnected)
    client.on_reconnected.freeze()

    await client._stream_and_process()
    on_connected.assert_awaited_once_with()
    on_reconnected.assert_not_awaited()

    await client._stream_and_process()
    await client._stream_and_process()
    on_connected.assert_awaited_once_with()
    assert on_reconnected.await_args_list == [call(), call()]


@pytest.mark.anyio
async def test_get_avs_directives_ended_stream_raises(
    client: AmazonHTTP2Client,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The token is refreshed first, and a stream ending by itself is reported."""
    refresh_data = AsyncMock(return_value=(False, {}))
    monkeypatch.setattr(client._http_wrapper, "refresh_data", refresh_data)
    stream_and_process = AsyncMock()
    monkeypatch.setattr(client, "_stream_and_process", stream_and_process)

    with pytest.raises(AVSStreamEndedUnexpectedly):
        await client._get_avs_directives()

    refresh_data.assert_awaited_once_with(REFRESH_ACCESS_TOKEN)
    stream_and_process.assert_awaited_once()
    assert "Failed to refresh access token" in caplog.text


@pytest.mark.anyio
async def test_get_avs_directives_after_stop(
    client: AmazonHTTP2Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stream ending because of a stop is not an error."""
    monkeypatch.setattr(client, "_stream_and_process", AsyncMock())
    client._stop_event.set()

    await client._get_avs_directives()


@pytest.mark.anyio
async def test_ping_resets_backoff(
    client: AmazonHTTP2Client, avs_server: AvsServer
) -> None:
    """A healthy ping resets the reconnect backoff."""
    client._reconnect_attempt = 3

    await client._ping()

    (request,) = avs_server.requests
    assert str(request.url) == f"{AVS_SITE}/ping"
    assert request.headers["Authorization"] == f"Bearer {TEST_ACCESS_TOKEN}"
    assert client._reconnect_attempt == 0


@pytest.mark.anyio
async def test_ping_auth_failure(
    client: AmazonHTTP2Client, avs_server: AvsServer
) -> None:
    """An authentication failure on ping requires a reauth."""
    avs_server.ping = httpx.Response(HTTPStatus.FORBIDDEN)

    with pytest.raises(CannotAuthenticate, match="Ping returned 403"):
        await client._ping()


@pytest.mark.anyio
async def test_ping_closed_client_stops(
    client: AmazonHTTP2Client, avs_server: AvsServer
) -> None:
    """Once the httpx client is closed, pinging stops processing."""
    await client._http2_client.aclose()

    await client._ping()

    assert avs_server.requests == []
    assert client._stop_event.is_set()


@pytest.mark.anyio
async def test_ping_loop_waits_for_connection(
    client: AmazonHTTP2Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pings start only once the stream is open."""
    monkeypatch.setattr(http2, "_OPEN_TIMEOUT", 0.001)
    monkeypatch.setattr(http2, "_PING_INTERVAL", 0)
    ping = AsyncMock(side_effect=client._stop_event.set)
    monkeypatch.setattr(client, "_ping", ping)

    task = asyncio.create_task(client._ping_loop())
    # Let the wait for the stream to open time out at least once.
    await asyncio.sleep(0.01)
    ping.assert_not_awaited()

    client._connected_event.set()
    await task

    ping.assert_awaited_once()


@pytest.mark.anyio
async def test_ping_loop_skips_ping_after_disconnect(
    client: AmazonHTTP2Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No ping is sent if the stream drops or processing stops while waiting."""
    monkeypatch.setattr(http2, "_PING_INTERVAL", 0.01)
    ping = AsyncMock()
    monkeypatch.setattr(client, "_ping", ping)
    client._connected_event.set()

    task = asyncio.create_task(client._ping_loop())
    await asyncio.sleep(0)
    # The stream drops while the loop waits to ping.
    client._connected_event.clear()
    await asyncio.sleep(0.02)

    # It reconnects, then processing stops while the loop waits to ping.
    client._connected_event.set()
    await asyncio.sleep(0)
    client._stop_event.set()
    await task

    ping.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("exception", "expected"),
    [
        pytest.param(None, (_TaskAction.RECONNECT_IMMEDIATE, ""), id="clean-exit"),
        pytest.param(
            UpdatedAVSSite(),
            (_TaskAction.RECONNECT_IMMEDIATE, "AVS site updated"),
            id="site-updated",
        ),
        pytest.param(
            CannotAuthenticate("denied"),
            (_TaskAction.REAUTH, "HTTP2 auth failure"),
            id="auth-failure",
        ),
        pytest.param(
            AVSStreamEndedUnexpectedly("ended"),
            (_TaskAction.RECONNECT, "stream ended cleanly, reconnecting"),
            id="stream-ended",
        ),
        pytest.param(
            CannotConnect("refresh failed"),
            (_TaskAction.RECONNECT, "AVS request rejected, retrying in 5 seconds"),
            id="token-refresh-failure",
        ),
        pytest.param(
            httpx.ConnectError("refused"),
            (_TaskAction.RECONNECT, "HTTP2 connection error, reconnecting in 5"),
            id="connection-error",
        ),
        pytest.param(
            _caused(httpx.ReadError(""), anyio.ClosedResourceError()),
            (_TaskAction.RECONNECT, "HTTP2 Connection lost"),
            id="connection-lost",
        ),
        pytest.param(
            httpx.DecodingError("bad gzip"),
            (_TaskAction.RECONNECT, "HTTP2 error detected"),
            id="http-error",
        ),
        pytest.param(
            ValueError("boom"),
            (_TaskAction.RECONNECT, "HTTP2 failure, reconnecting in 5"),
            id="unexpected-error",
        ),
    ],
)
async def test_run_tasks_action(
    client: AmazonHTTP2Client,
    avs_directives: AsyncMock,
    debug_logs: pytest.LogCaptureFixture,
    exception: BaseException | None,
    expected: tuple[_TaskAction, str],
) -> None:
    """How the tasks end decides whether to reconnect, reauth or stop."""
    action, message = expected
    avs_directives.side_effect = exception

    assert await client._run_tasks(5) == action
    assert message in debug_logs.text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "exception",
    [
        pytest.param(AVSStreamEndedUnexpectedly("ended"), id="stream-ended"),
        pytest.param(httpx.ReadError("closed"), id="connection-error"),
    ],
)
async def test_run_tasks_stops_during_shutdown(
    client: AmazonHTTP2Client,
    avs_directives: AsyncMock,
    exception: BaseException,
) -> None:
    """Errors caused by shutting down stop processing instead of reconnecting."""
    avs_directives.side_effect = exception
    client._stop_event.set()

    assert await client._run_tasks(5) == _TaskAction.STOP


@pytest.mark.anyio
async def test_orchestrate_backs_off_between_reconnects(
    client: AmazonHTTP2Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each reconnect doubles the delay, an immediate reconnect does not."""
    monkeypatch.setattr(http2, "HTTP2_RECONNECT_DELAY", 0.001)
    run_tasks = AsyncMock(
        side_effect=[
            _TaskAction.RECONNECT,
            _TaskAction.RECONNECT_IMMEDIATE,
            _TaskAction.RECONNECT,
            _TaskAction.STOP,
        ]
    )
    monkeypatch.setattr(client, "_run_tasks", run_tasks)

    await client._orchestrate_tasks()

    assert [args.args[0] for args in run_tasks.await_args_list] == [
        0.001,
        0.002,
        0.002,
        0.004,
    ]


@pytest.mark.anyio
async def test_restarted_processing_is_not_a_reconnect(
    client: AmazonHTTP2Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stop and start of processing resets the first connect."""
    client._has_connected = True

    async def run_tasks(_delay: float) -> _TaskAction:
        client._stop_event.set()
        return _TaskAction.RECONNECT_IMMEDIATE

    monkeypatch.setattr(client, "_run_tasks", run_tasks)
    await client._orchestrate_tasks()

    assert not client._has_connected


@pytest.mark.anyio
async def test_orchestrate_stops_during_backoff(
    client: AmazonHTTP2Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stop while waiting to reconnect ends processing without waiting."""
    run_tasks = AsyncMock(return_value=_TaskAction.RECONNECT)
    monkeypatch.setattr(client, "_run_tasks", run_tasks)

    task = asyncio.create_task(client._orchestrate_tasks())
    await asyncio.sleep(0)
    client._stop_event.set()
    await task

    run_tasks.assert_awaited_once()


@pytest.mark.anyio
async def test_orchestrate_reauth_calls_callback(
    client: AmazonHTTP2Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reauth calls the callback and ends processing."""
    on_reauth_required = AsyncMock()
    client._on_reauth_required = on_reauth_required
    run_tasks = AsyncMock(return_value=_TaskAction.REAUTH)
    monkeypatch.setattr(client, "_run_tasks", run_tasks)

    await client._orchestrate_tasks()

    run_tasks.assert_awaited_once()
    on_reauth_required.assert_awaited_once_with()


@pytest.mark.anyio
async def test_orchestrate_reauth_without_callback(
    client: AmazonHTTP2Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reauth with no callback set still ends processing."""
    run_tasks = AsyncMock(return_value=_TaskAction.REAUTH)
    monkeypatch.setattr(client, "_run_tasks", run_tasks)

    await client._orchestrate_tasks()

    run_tasks.assert_awaited_once()


@pytest.mark.anyio
async def test_start_and_stop_processing(
    client: AmazonHTTP2Client, avs_server: AvsServer
) -> None:
    """Processing streams push events until stopped."""
    received = asyncio.Event()
    on_push_event = AsyncMock(side_effect=lambda *_: received.set())
    client.on_push_event.append(on_push_event)
    client.on_push_event.freeze()
    avs_server.set_stream(_open_stream(_multipart(_part(_directive(_update())))))

    task = await client.start_processing()
    assert await client.start_processing() is task
    await received.wait()
    assert client._connected_event.is_set()

    await client.stop_processing()

    assert task.cancelled()
    assert client._run_task is None
    assert client._stop_event.is_set()
    on_push_event.assert_awaited_once_with(
        AmazonPushMessage.VolumeChange.value, VOLUME_PAYLOAD
    )


@pytest.mark.anyio
async def test_stop_without_processing(client: AmazonHTTP2Client) -> None:
    """Stopping before processing was started only sets the stop event."""
    await client.stop_processing()

    assert client._run_task is None
    assert client._stop_event.is_set()


@pytest.mark.anyio
async def test_start_after_finished_starts_new_task(
    client: AmazonHTTP2Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Starting again after processing has ended runs a new task."""
    orchestrate_tasks = AsyncMock()
    monkeypatch.setattr(client, "_orchestrate_tasks", orchestrate_tasks)

    first = await client.start_processing()
    await first
    second = await client.start_processing()
    await second

    assert second is not first
    assert orchestrate_tasks.await_args_list == [(), ()]


@pytest.mark.anyio
async def test_stop_logs_error_from_task(
    client: AmazonHTTP2Client,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An error raised while the task is cancelled is logged, not raised."""
    started = asyncio.Event()

    async def orchestrate_tasks() -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            raise ValueError("boom") from None

    monkeypatch.setattr(client, "_orchestrate_tasks", orchestrate_tasks)
    await client.start_processing()
    await started.wait()

    await client.stop_processing()

    assert "Error while stopping http2 processing" in caplog.text
    assert client._run_task is None


@pytest.mark.anyio
async def test_cancelled_stop_is_propagated(
    client: AmazonHTTP2Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cancelling the stop itself is not swallowed while waiting for the task."""
    holding = asyncio.Event()

    async def orchestrate_tasks() -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            # Swallow the stop's cancel, so the stop is left waiting.
            holding.set()
            await asyncio.Event().wait()

    monkeypatch.setattr(client, "_orchestrate_tasks", orchestrate_tasks)
    task = await client.start_processing()
    await asyncio.sleep(0)
    stop = asyncio.create_task(client.stop_processing())
    await holding.wait()

    stop.cancel()
    with pytest.raises(asyncio.CancelledError):
        await stop
    task.cancel()


@pytest.mark.parametrize("region", [None, 42, "unknown", "eu.example.invalid"])
@pytest.mark.anyio
async def test_invalid_avs_region(client: AmazonHTTP2Client, region: object) -> None:
    """Reject invalid saved regions before creating a connection."""
    state = client._session_state_data
    state.login_stored_data["customer_info"] = {"home_region": region}
    with pytest.raises(CannotConnect):
        AmazonHTTP2Client(client._http_wrapper, state, client._http2_client)


@pytest.mark.anyio
async def test_missing_avs_customer_info(client: AmazonHTTP2Client) -> None:
    """Reject malformed saved account data without a raw KeyError."""
    state = client._session_state_data
    del state.login_stored_data["customer_info"]
    with pytest.raises(CannotConnect):
        AmazonHTTP2Client(client._http_wrapper, state, client._http2_client)


@pytest.mark.parametrize(
    "operation", ["_ping", "_check_avs_site", "_stream_and_process"]
)
@pytest.mark.anyio
async def test_validate_avs_origin_at_request(
    client: AmazonHTTP2Client, avs_server: AvsServer, operation: str
) -> None:
    """A corrupted internal origin cannot receive an authenticated request."""
    client._avs_directive_site = URL("https://example.invalid")
    with pytest.raises(CannotConnect):
        await getattr(client, operation)()
    assert not avs_server.requests


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://example.invalid",
        "http://bob-dispatch-prod-eu.amazon.com",
        "https://bob-dispatch-prod-eu.amazon.com:444",
        "https://bob-dispatch-prod-eu.amazon.com/path",
        "https://bob-dispatch-prod-eu.amazon.com?secret=marker",
        "https://user@bob-dispatch-prod-eu.amazon.com",
        "https://www.amazon.com",
        ["invalid"],
        "",
    ],
)
@pytest.mark.anyio
async def test_reject_untrusted_avs_endpoint(
    client: AmazonHTTP2Client, avs_server: AvsServer, endpoint: object
) -> None:
    """Reject an invalid advertised endpoint without changing the saved origin."""
    avs_server.events = httpx.Response(
        HTTPStatus.OK,
        headers={"content-type": MULTIPART},
        content=_multipart(_part({"directive": {"payload": {"endpoint": endpoint}}})),
    )
    with pytest.raises(CannotConnect):
        await client._check_avs_site()
    assert client._avs_directive_site == AVS_SITE
    assert len(avs_server.requests) == 1
    assert avs_server.events.is_closed


@pytest.mark.parametrize(
    "body",
    [
        {"directive": None},
        {"directive": {"payload": []}},
        {"directive": {"payload": {"endpoint": str(AVS_SITE)}}},
    ],
)
@pytest.mark.anyio
async def test_avs_no_site_change(
    client: AmazonHTTP2Client, avs_server: AvsServer, body: dict[str, Any]
) -> None:
    """Malformed envelopes and an unchanged origin do not cause a restart."""
    avs_server.events = httpx.Response(
        HTTPStatus.OK,
        headers={"content-type": MULTIPART},
        content=_multipart(_part(body)),
    )
    await client._check_avs_site()
    assert client._avs_directive_site == AVS_SITE


@pytest.mark.parametrize(
    ("operation", "endpoint"),
    [
        ("_ping", "ping"),
        ("_check_avs_site", "events"),
        ("_stream_and_process", "directives"),
    ],
)
@pytest.mark.anyio
async def test_avs_redirects_disabled(
    client: AmazonHTTP2Client, avs_server: AvsServer, operation: str, endpoint: str
) -> None:
    """Override the injected client's redirect setting for every AVS request."""
    client._http2_client.follow_redirects = True
    response = httpx.Response(
        HTTPStatus.TEMPORARY_REDIRECT, headers={"Location": "https://example.invalid"}
    )
    setattr(avs_server, endpoint, response)
    with pytest.raises(CannotConnect, match="Unexpected AVS redirect"):
        await getattr(client, operation)()
    assert len(avs_server.requests) == 1
    assert response.is_closed


@pytest.mark.parametrize("token", [None, 1, "", "x y", "x\r\ny", "x\x7f", "ä"])
@pytest.mark.anyio
async def test_malformed_bearer_token(
    client: AmazonHTTP2Client, avs_server: AvsServer, token: object
) -> None:
    """Reject non-string and unsafe header values without a network request."""
    client._session_state_data.login_stored_data[REFRESH_ACCESS_TOKEN] = token
    with pytest.raises(CannotAuthenticate):
        await client._ping()
    assert not avs_server.requests


@pytest.mark.anyio
async def test_site_response_size_limit(
    client: AmazonHTTP2Client, avs_server: AvsServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Limit total finite response bytes before storing them in the buffer."""
    monkeypatch.setattr(http2, "_MAX_BUFFER_SIZE", 8)
    avs_server.events = httpx.Response(
        HTTPStatus.OK,
        headers={"content-type": MULTIPART},
        content=_stream(b"12345", b"6789"),
    )
    with pytest.raises(
        CannotRetrieveData, match="AVS site response exceeded maximum size"
    ):
        await client._check_avs_site()
    assert avs_server.events.is_closed


@pytest.mark.parametrize(
    ("operation", "endpoint"),
    [("_check_avs_site", "events"), ("_stream_and_process", "directives")],
)
@pytest.mark.anyio
async def test_reject_compressed_avs_response(
    client: AmazonHTTP2Client, avs_server: AvsServer, operation: str, endpoint: str
) -> None:
    """Request identity encoding and reject compressed bodies before reading them."""
    response = httpx.Response(
        HTTPStatus.OK,
        headers={"content-type": MULTIPART, "content-encoding": "gzip"},
        content=_stream(b"not decoded"),
    )
    setattr(avs_server, endpoint, response)
    with pytest.raises(CannotRetrieveData, match="Unsupported AVS content encoding"):
        await getattr(client, operation)()
    assert avs_server.requests[0].headers["Accept-Encoding"] == "identity"
    assert response.is_closed


@pytest.mark.parametrize(
    ("operation", "endpoint"),
    [("_ping", "ping"), ("_stream_and_process", "directives")],
)
@pytest.mark.anyio
async def test_avs_unsuccessful_status(
    client: AmazonHTTP2Client, avs_server: AvsServer, operation: str, endpoint: str
) -> None:
    """A server error is not a successful stream or healthy ping."""
    client._reconnect_attempt = 3
    response = httpx.Response(HTTPStatus.SERVICE_UNAVAILABLE, content=_stream(b"error"))
    setattr(avs_server, endpoint, response)
    with pytest.raises(CannotRetrieveData, match=r"Unexpected AVS .* status"):
        await getattr(client, operation)()
    expected_reconnect_attempt = 3
    assert client._reconnect_attempt == expected_reconnect_attempt
    assert not client._connected_event.is_set()
    assert response.is_closed


def test_empty_stream_delimiter_rejected() -> None:
    """An empty boundary must not cause an endless parsing loop."""
    with pytest.raises(ValueError, match="Missing AVS delimiter"):
        AvsDirectiveStreamParser(b"")


@pytest.mark.parametrize("resource_id", [[], {}, 42])
def test_non_string_event_type(resource_id: object) -> None:
    """Unhashable and non-string event types are rejected safely."""
    assert _process_rendering_update(_update(resourceId=resource_id)) is None


def test_malformed_doppler_id_does_not_break_dispatch() -> None:
    """The transport does not inspect device identifiers for its log output."""
    payload = {"dopplerId": "synthetic-marker"}
    assert _process_rendering_update(_update(payload=payload)) == (
        AmazonPushMessage.VolumeChange.value,
        payload,
    )


@pytest.mark.parametrize(
    "error", [ValueError("synthetic-marker"), asyncio.CancelledError()]
)
@pytest.mark.anyio
async def test_failed_connection_signal_clears_flag(
    client: AmazonHTTP2Client, avs_server: AvsServer, error: BaseException
) -> None:
    """A failure or cancellation in the connection signal still closes the stream."""
    client.on_connected.append(AsyncMock(side_effect=error))
    client.on_connected.freeze()
    avs_server.set_stream(_open_stream())
    with pytest.raises(type(error)):
        await client._stream_and_process()
    assert not client._connected_event.is_set()
    assert avs_server.directives.is_closed


@pytest.mark.anyio
async def test_stop_within_single_chunk(
    client: AmazonHTTP2Client, avs_server: AvsServer
) -> None:
    """Do not dispatch additional parts after a stop within a buffered chunk."""
    handler = AsyncMock(side_effect=lambda *_: client._stop_event.set())
    client.on_push_event.append(handler)
    client.on_push_event.freeze()
    part = _part(_directive(_update()))
    avs_server.set_stream(_stream(_multipart(part, part)))
    await client._stream_and_process()
    handler.assert_awaited_once()


@pytest.mark.anyio
async def test_repeated_immediate_reconnects_are_throttled(
    client: AmazonHTTP2Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Allow one immediate restart, then enforce the regular backoff."""
    monkeypatch.setattr(http2, "HTTP2_RECONNECT_DELAY", 0.001)
    run_tasks = AsyncMock(
        side_effect=[
            _TaskAction.RECONNECT_IMMEDIATE,
            _TaskAction.RECONNECT_IMMEDIATE,
            _TaskAction.STOP,
        ]
    )
    monkeypatch.setattr(client, "_run_tasks", run_tasks)
    await client._orchestrate_tasks()
    assert run_tasks.await_args_list == [call(0.001), call(0.001), call(0.002)]


@pytest.mark.anyio
async def test_avs_exception_logs_exclude_details(
    client: AmazonHTTP2Client,
    avs_directives: AsyncMock,
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Never include exception strings or traceback data in transport logs."""
    for error in (
        CannotAuthenticate("synthetic-marker"),
        httpx.ConnectError("synthetic-marker"),
        httpx.DecodingError("synthetic-marker"),
        ValueError("synthetic-marker"),
    ):
        avs_directives.side_effect = error
        await client._run_tasks(5)
    assert "synthetic-marker" not in debug_logs.text
    assert all(record.exc_info is None for record in debug_logs.records)


@pytest.mark.anyio
async def test_avs_request_ignores_client_default_auth(
    client: AmazonHTTP2Client, avs_server: AvsServer
) -> None:
    """The injected client's default authentication must not replace the bearer."""
    client._http2_client.auth = httpx.BasicAuth("test-user", TEST_ACCESS_TOKEN)
    await client._ping()
    (request,) = avs_server.requests
    assert request.headers["Authorization"] == f"Bearer {TEST_ACCESS_TOKEN}"


@pytest.mark.anyio
async def test_qs05c_http2_outage_transitions(
    client: AmazonHTTP2Client,
    avs_directives: AsyncMock,
    avs_server: AvsServer,
    debug_logs: pytest.LogCaptureFixture,
) -> None:
    """Report one outage, a confirmed recovery and a subsequent new outage."""
    marker = "synthetic-private-push-error"
    unavailable = "Amazon HTTP2 push unavailable; reconnecting"
    restored = "Amazon HTTP2 push connection restored"

    def transitions() -> list[tuple[str, str]]:
        return [
            (record.levelname, record.getMessage())
            for record in debug_logs.records
            if record.getMessage() in (unavailable, restored)
        ]

    # The first valid stream is not a recovery from a known outage.
    await client._stream_and_process()
    assert transitions() == []
    for error in (
        httpx.ConnectError(marker),
        httpx.ConnectError(marker),
        httpx.DecodingError(marker),
        ValueError(marker),
    ):
        avs_directives.side_effect = error
        assert await client._run_tasks(5) == _TaskAction.RECONNECT
    assert transitions() == [("WARNING", unavailable)]

    # A rejected stream must not be mistaken for recovery.
    avs_server.directives = httpx.Response(HTTPStatus.SERVICE_UNAVAILABLE)
    with pytest.raises(CannotRetrieveData):
        await client._stream_and_process()
    assert transitions() == [("WARNING", unavailable)]

    avs_server.directives = httpx.Response(
        HTTPStatus.OK, headers={"content-type": MULTIPART}
    )
    await client._stream_and_process()
    await client._stream_and_process()
    assert transitions() == [("WARNING", unavailable), ("INFO", restored)]

    avs_directives.side_effect = httpx.ConnectError(marker)
    assert await client._run_tasks(5) == _TaskAction.RECONNECT
    assert transitions() == [
        ("WARNING", unavailable),
        ("INFO", restored),
        ("WARNING", unavailable),
    ]
    assert marker not in debug_logs.text
    assert all(record.exc_info is None for record in debug_logs.records)
