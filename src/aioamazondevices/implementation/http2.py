# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""HTTP2 Support for Amazon devices."""

import asyncio
import contextlib
import uuid
from collections.abc import Callable, Coroutine
from enum import Enum, auto
from http import HTTPStatus
from typing import Any

import anyio
import httpx
import orjson
from aiosignal import Signal
from h2.errors import ErrorCodes
from h2.events import ConnectionTerminated

from aioamazondevices.const.http import (
    HTTP2_DIRECTIVES_VERSION,
    HTTP2_RECONNECT_DELAY,
    HTTP2_SITE,
    REFRESH_ACCESS_TOKEN,
)
from aioamazondevices.exceptions import (
    AVSStreamEndedUnexpectedly,
    CannotAuthenticate,
    CannotConnect,
    CannotRetrieveData,
    UpdatedAVSSite,
)
from aioamazondevices.http_wrapper import AmazonHttpWrapper, AmazonSessionStateData
from aioamazondevices.security import AVS_HOSTS, validate_https_url
from aioamazondevices.structures import AmazonPushMessage
from aioamazondevices.utils import (
    _LOGGER,
    get_deepest_cause,
    http2_extract_json_from_part,
    http2_parse_boundary_delimiter,
)

_HTTP2_TASK_AVS_MAIN = "aioamazondevices-avs-main"
_HTTP2_TASK_AVS_STREAM = "aioamazondevices-avs-stream"
_HTTP2_TASK_AVS_PING = "aioamazondevices-avs-ping"
_MAX_BUFFER_SIZE = 512 * 1024  # 512 KB
_PING_INTERVAL = 280
# How long to wait for the stream to open before the ping loop retries.
_OPEN_TIMEOUT = 30
_MAX_RECONNECT_ATTEMPT = 10
_AUTH_FAILURE_STATUSES = frozenset(
    {
        HTTPStatus.FORBIDDEN,
        HTTPStatus.PROXY_AUTHENTICATION_REQUIRED,
        HTTPStatus.UNAUTHORIZED,
    }
)


def _extract_rendering_updates(
    chunk_json: dict[str, Any],
) -> list[object] | None:
    """Extract renderingUpdates list from directive payload."""
    try:
        updates_nodes = chunk_json["directive"]["payload"]["renderingUpdates"]
    except (KeyError, TypeError):
        _LOGGER.warning("Malformed directive payload")
        return None

    if not isinstance(updates_nodes, list):
        _LOGGER.warning("Malformed renderingUpdates payload")
        return None

    return updates_nodes


def _is_known_event_type(push_event_type: str) -> bool:
    """Check if the push event type is known."""
    return push_event_type in AmazonPushMessage._value2member_map_


def _process_rendering_update(
    rendering_update: object,
) -> tuple[str, dict[str, Any]] | None:
    """Process a single rendering update node."""
    if not isinstance(rendering_update, dict):
        _LOGGER.warning("Malformed rendering update node")
        return None

    push_event_type = rendering_update.get("resourceId")
    if rendering_update.get("route") == "EventBus:AlexaMobile::FDAL":
        push_event_type = AmazonPushMessage.SmartHome.value
    if not isinstance(push_event_type, str) or not push_event_type:
        _LOGGER.warning("Missing resourceId or invalid resourceId in update node")
        return None

    resource_metadata = rendering_update.get("resourceMetadata")
    if not isinstance(resource_metadata, dict):
        _LOGGER.warning("Malformed resourceMetadata")
        return None

    payload = resource_metadata.get("payload")
    if not isinstance(payload, dict):
        _LOGGER.warning("Malformed push payload")
        return None

    if not _is_known_event_type(push_event_type):
        _LOGGER.warning("Unknown HTTP2 push message")
        return None

    _LOGGER.debug("Detected push event type <%s>", push_event_type)
    return push_event_type, payload


class AvsDirectiveStreamParser:
    """Parse the raw bytes in AVS Directives into chunks."""

    def __init__(self, boundary: bytes) -> None:
        """Create AVS Directive stream parser."""
        if not boundary:
            raise ValueError("Missing AVS delimiter")
        self._boundary = boundary
        self._buffer = bytearray()

    def feed(self, chunk: bytes) -> list[bytes]:
        """Feed received input into buffer and parse."""
        if len(self._buffer) + len(chunk) > _MAX_BUFFER_SIZE:
            raise BufferError("buffer exceeded")
        self._buffer.extend(chunk)

        parts: list[bytes] = []
        while True:
            idx = self._buffer.find(self._boundary)
            if idx == -1:
                break
            part = bytes(self._buffer[:idx]).strip()
            del self._buffer[: idx + len(self._boundary)]
            parts.append(part)
        return parts


class _TaskAction(Enum):
    RECONNECT = auto()
    RECONNECT_IMMEDIATE = auto()
    REAUTH = auto()
    STOP = auto()


class AmazonHTTP2Client:
    """Amazon push HTTP2 messages."""

    def __init__(
        self,
        http_wrapper: AmazonHttpWrapper,
        session_state_data: AmazonSessionStateData,
        httpx_client: httpx.AsyncClient,
        on_reauth_required: Callable[[], Coroutine[Any, Any, None]] | None = None,
    ) -> None:
        """Initialize Amazon HTTP2 client class."""
        self._http_wrapper = http_wrapper
        self._session_state_data = session_state_data

        self._http2_client = httpx_client

        customer = self._session_state_data.login_stored_data.get("customer_info")
        region = customer.get("home_region") if isinstance(customer, dict) else None
        if not isinstance(region, str):
            raise CannotConnect("Invalid Amazon AVS region")
        self._avs_directive_site = validate_https_url(
            HTTP2_SITE.format(region=region), allowed_hosts=AVS_HOSTS, origin_only=True
        )

        self.on_push_event: Signal[str, dict[str, Any]] = Signal(self)
        # sent when the stream first opens, so state fetched before it can be refreshed
        self.on_connected: Signal[()] = Signal(self)
        # sent when the stream reopens after a drop, as pushes may have been missed
        self.on_reconnected: Signal[()] = Signal(self)

        self._on_reauth_required = on_reauth_required

        self._run_task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._connected_event = asyncio.Event()
        self._process_lock = asyncio.Lock()

        self._reconnect_attempt: int = 0
        # whether the stream has been opened since processing started
        self._has_connected: bool = False
        self._outage_logged = False

    async def start_processing(self) -> asyncio.Task[None]:
        """Start background processing. Returns the task to the caller."""
        async with self._process_lock:
            if self._run_task and not self._run_task.done():
                _LOGGER.debug(
                    "Trying to start http2 processing but task already running"
                )
                return self._run_task

            self._stop_event.clear()
            self._connected_event.clear()
            self._run_task = asyncio.create_task(
                self._orchestrate_tasks(), name=_HTTP2_TASK_AVS_MAIN
            )
            return self._run_task

    async def stop_processing(self) -> None:
        """Stop all background tasks gracefully."""
        async with self._process_lock:
            self._stop_event.set()
            self._connected_event.clear()
            if self._run_task and not self._run_task.done():
                self._run_task.cancel()
                try:
                    await self._run_task
                except asyncio.CancelledError:
                    if (t := asyncio.current_task()) and t.cancelling():
                        raise
                except Exception:  # noqa: BLE001
                    _LOGGER.warning("Error while stopping http2 processing")
                finally:
                    self._run_task = None

    async def _orchestrate_tasks(self) -> None:
        """Run tasks and carry out appropriate next actions.

        When tasks complete, perform the next action and apply exponential backoff.
        For a reconnect this will apply the backoff and retry the tasks.
        For a reauth, the on_reauth_required callback will be called and will exit.
        """
        self._reconnect_attempt = 0
        self._has_connected = False
        self._outage_logged = False
        immediate_restart = False
        while not self._stop_event.is_set():
            # exponential backoff with a max of 10 minutes between reconnect attempts
            # the backoff resets after a successful ping
            attempt = min(self._reconnect_attempt, _MAX_RECONNECT_ATTEMPT)
            delay = min(HTTP2_RECONNECT_DELAY * (2**attempt), 600)
            action = await self._run_tasks(delay)

            if action == _TaskAction.STOP:
                break
            if action == _TaskAction.REAUTH:
                if self._on_reauth_required:
                    await self._on_reauth_required()
                break
            if action == _TaskAction.RECONNECT_IMMEDIATE and not immediate_restart:
                immediate_restart = True
                continue
            # Repeated immediate restarts are throttled by the normal backoff.
            immediate_restart = False
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
            if self._stop_event.is_set():
                break
            self._reconnect_attempt = min(attempt + 1, _MAX_RECONNECT_ATTEMPT)

    async def _run_tasks(self, delay: float) -> _TaskAction:
        """Run stream and ping tasks until stopped or an unhandled exception occurs."""
        reauth = False
        shutting_down = False
        reconnect = False

        try:
            async with asyncio.TaskGroup() as tg:
                tg.create_task(self._get_avs_directives(), name=_HTTP2_TASK_AVS_STREAM)
                tg.create_task(self._ping_loop(), name=_HTTP2_TASK_AVS_PING)

        except* UpdatedAVSSite:
            _LOGGER.debug("AVS site updated, restarting stream immediately")

        except* CannotAuthenticate:
            _LOGGER.warning("HTTP2 auth failure")
            reauth = True

        except* AVSStreamEndedUnexpectedly:
            if self._stop_event.is_set() or bool(
                (task := asyncio.current_task()) and task.cancelling()
            ):
                shutting_down = True
            else:
                _LOGGER.debug("AVS directives stream ended cleanly, reconnecting")
                reconnect = True

        except* (httpx.TransportError, CannotConnect, CannotRetrieveData) as conn_eg:
            task = asyncio.current_task()
            shutting_down = self._stop_event.is_set() or bool(
                task and task.cancelling()
            )
            for conn_exc in conn_eg.exceptions:
                if shutting_down:
                    _LOGGER.debug("Connection interrupted during shutdown (expected)")
                    continue

                if isinstance(conn_exc, CannotConnect):
                    _LOGGER.debug("AVS request rejected, retrying in %s seconds", delay)
                    continue
                root = get_deepest_cause(conn_exc)
                if not self.is_informative(conn_exc, root):
                    _LOGGER.debug(
                        "HTTP2 Connection lost, reconnecting in %s seconds", delay
                    )
                    continue
                _LOGGER.debug(
                    "HTTP2 connection error, reconnecting in %s seconds", delay
                )
                self._log_reconnect_failure()

            reconnect = not shutting_down

        except* httpx.HTTPError:
            _LOGGER.debug("HTTP2 error detected, reconnecting in %s seconds", delay)
            self._log_reconnect_failure()
            reconnect = True

        except* Exception:  # noqa: BLE001
            _LOGGER.debug("HTTP2 failure, reconnecting in %s seconds", delay)
            self._log_reconnect_failure()
            reconnect = True

        if reauth:
            return _TaskAction.REAUTH
        if shutting_down:
            return _TaskAction.STOP
        if reconnect:
            return _TaskAction.RECONNECT
        return _TaskAction.RECONNECT_IMMEDIATE

    def _log_reconnect_failure(self) -> None:
        """Report an unexpected push outage once until the stream reopens."""
        if not self._outage_logged:
            self._outage_logged = True
            _LOGGER.warning("Amazon HTTP2 push unavailable; reconnecting")

    def _log_reconnect_recovery(self) -> None:
        """Report recovery only after a previously logged outage."""
        if self._outage_logged:
            self._outage_logged = False
            _LOGGER.info("Amazon HTTP2 push connection restored")

    def is_informative(self, conn_exc: BaseException, root: BaseException) -> bool:
        """Whether exception is worth surfacing at warning level.

        Due to the way httpx wraps exceptions we need to look within them
        to determine whether they warrant warning-level logging.
        """
        # only delve into httpx.ReadError and httpx.RemoteProtocolError
        # as these are the ones that may or may not be useful
        if not isinstance(conn_exc, (httpx.ReadError, httpx.RemoteProtocolError)):
            return True

        if isinstance(conn_exc, httpx.ReadError):
            # anyio.ClosedResourceError is triggered by httpx client aclose.
            # This is likely to be HA shutdown.    This covers race condition
            # where this is raised prior to stop_event being set.
            return not isinstance(root, anyio.ClosedResourceError)

        # conn_exc is httpx.RemoteProtocolError
        if str(root) == "Server disconnected":
            return False  # clean remote EOF

        terminated = root.args[0] if root.args else None
        # when server sends a GOAWAY frame with NO_ERROR, it is asking us to reconnect
        server_goaway = (
            isinstance(terminated, ConnectionTerminated)
            and terminated.error_code == ErrorCodes.NO_ERROR
        )
        return not server_goaway

    def _avs_url(self, *parts: str) -> str:
        """Validate the AVS origin immediately before building a request."""
        site = validate_https_url(
            self._avs_directive_site, allowed_hosts=AVS_HOSTS, origin_only=True
        )
        return str(site.joinpath(*parts))

    @staticmethod
    def _check_avs_status(response: httpx.Response, operation: str) -> None:
        """Reject authentication failures and HTTP redirects without raw details."""
        if response.status_code in _AUTH_FAILURE_STATUSES:
            raise CannotAuthenticate(f"{operation} returned {response.status_code}")
        if response.is_redirect:
            raise CannotConnect("Unexpected AVS redirect")

    @staticmethod
    def _check_encoding(response: httpx.Response) -> None:
        """Reject compressed bodies before decoding to bound memory use."""
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            raise CannotRetrieveData("Unsupported AVS content encoding")

    async def _read_site_response(self, response: httpx.Response) -> bytes:
        """Read the finite site response with a total size limit."""
        self._check_encoding(response)
        body = bytearray()
        async for chunk in response.aiter_bytes():
            if len(body) + len(chunk) > _MAX_BUFFER_SIZE:
                raise CannotRetrieveData("AVS site response exceeded maximum size")
            body.extend(chunk)
        return bytes(body)

    async def _check_avs_site(self) -> None:
        """Check the AVS site by sending a test event.

        "home_region" from the customer info is not always correct
        so if we get a response from the wrong site attempt to extract
        the correct site from the response and update it for future requests.
        """
        url = self._avs_url(f"v{HTTP2_DIRECTIVES_VERSION}", "events")

        metadata = {
            "context": [],
            "event": {
                "header": {
                    "namespace": "System",
                    "name": "SynchronizeState",
                    "messageId": str(uuid.uuid4()),
                },
                "payload": {},
            },
        }

        files = {
            "metadata": (None, orjson.dumps(metadata), "application/json"),
        }

        async with self._http2_client.stream(
            "POST",
            url,
            headers={
                "Authorization": f"Bearer {self._get_bearer_token()}",
                "Accept-Encoding": "identity",
            },
            files=files,
            timeout=httpx.Timeout(30),
            follow_redirects=False,
            auth=None,
        ) as response:
            _LOGGER.debug("AVS response status: %s", response.status_code)
            self._check_avs_status(response, "Site check")
            if response.status_code == HTTPStatus.NO_CONTENT:
                return
            boundary = http2_parse_boundary_delimiter(
                response.headers.get("content-type", "")
            )
            body = await self._read_site_response(response)

        parser = AvsDirectiveStreamParser(boundary)
        parts = parser.feed(body)
        chunk_json = next(
            (http2_extract_json_from_part(p) for p in parts if p),
            None,
        )
        if chunk_json is None:
            _LOGGER.warning("Could not extract JSON from SynchronizeState response")
            return

        directive = chunk_json.get("directive")
        payload = directive.get("payload") if isinstance(directive, dict) else None
        site = payload.get("endpoint") if isinstance(payload, dict) else None
        if site is None:
            _LOGGER.warning("Could not extract AVS site from SynchronizeState response")
            return

        target = validate_https_url(site, allowed_hosts=AVS_HOSTS, origin_only=True)
        if target == self._avs_directive_site:
            return
        self._avs_directive_site = target
        _LOGGER.debug("Updated AVS directive site")
        raise UpdatedAVSSite

    async def _get_avs_directives(self) -> None:
        """Maintain AVS directive stream loop."""
        await self._refresh_token()
        await self._stream_and_process()
        if not self._stop_event.is_set():
            raise AVSStreamEndedUnexpectedly("AVS directives stream ended unexpectedly")

    async def _refresh_token(self) -> None:
        """Refresh the access token."""
        refresh_successful, _ = await self._http_wrapper.refresh_data(
            REFRESH_ACCESS_TOKEN
        )
        if not refresh_successful:
            _LOGGER.warning("Failed to refresh access token")

    async def _stream_and_process(self) -> None:
        """Open stream and process incoming directives."""
        _LOGGER.debug("Starting AVS Directives stream")

        url = self._avs_url(f"v{HTTP2_DIRECTIVES_VERSION}", "directives")
        async with self._http2_client.stream(
            "GET",
            url,
            headers={
                "Authorization": f"Bearer {self._get_bearer_token()}",
                "Accept": "multipart/related",
                "Accept-Encoding": "identity",
            },
            timeout=httpx.Timeout(None),
            follow_redirects=False,
            auth=None,
        ) as response:
            _LOGGER.debug("AVS Directives response status: %s", response.status_code)
            self._check_avs_status(response, "Directives stream")
            if response.status_code != HTTPStatus.OK:
                raise CannotRetrieveData("Unexpected AVS stream status")
            self._check_encoding(response)

            boundary = http2_parse_boundary_delimiter(
                response.headers.get("content-type", "")
            )

            # Stream confirmed open — allow the ping loop to start firing.
            self._connected_event.set()
            self._log_reconnect_recovery()

            try:
                signal = (
                    self.on_reconnected if self._has_connected else self.on_connected
                )
                if signal.frozen:
                    await signal.send()
                self._has_connected = True
                avs_stream_parser = AvsDirectiveStreamParser(boundary)
                async for chunk in response.aiter_bytes():
                    if self._stop_event.is_set():
                        break

                    for part in avs_stream_parser.feed(chunk):
                        if self._stop_event.is_set():
                            break
                        await self._handle_part(part)
            except BufferError:
                _LOGGER.debug("Buffer exceeded maximum size, forcing reconnect")
                raise CannotRetrieveData("Buffer exceeded maximum size") from None
            finally:
                _LOGGER.debug("AVS Directives stream closed")
                self._connected_event.clear()

    async def _handle_part(self, part: bytes) -> None:
        """Process a single multipart section."""
        if not part:
            _LOGGER.debug("Empty part, check AVS site.")
            await self._check_avs_site()
            return

        chunk_json = http2_extract_json_from_part(part)
        if chunk_json is None:
            return

        rendering_updates = _extract_rendering_updates(chunk_json)
        if rendering_updates is None:
            return

        # All observed messages only contain one update but it is presented
        # as an array so iterate over all results in case that ever changes.
        for rendering_update in rendering_updates:
            result = _process_rendering_update(rendering_update)
            if result is None:
                _LOGGER.debug("Failed to process rendering update")
                continue
            push_event_type, payload = result
            try:
                await self.on_push_event.send(push_event_type, payload)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                _LOGGER.warning(
                    "Error processing push event type <%s>", push_event_type
                )

    async def _ping_loop(self) -> None:
        """Send periodic keepalive pings independent of server-side frames.

        The loop waits for _connected_event before its first ping so it
        never fires while the stream is still being established or while
        a reconnect is in progress.
        """
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(
                    self._connected_event.wait(), timeout=_OPEN_TIMEOUT
                )
            except TimeoutError:
                continue  # not connected yet — loop back and wait again

            await asyncio.sleep(_PING_INTERVAL)

            if self._stop_event.is_set():
                break
            if not self._connected_event.is_set():
                # Disconnected during the sleep — skip ping, let the stream
                # task reconnect.
                continue

            await self._ping()

    async def _ping(self) -> None:
        """POST a keepalive to the AVS /ping endpoint."""
        if self._http2_client.is_closed:
            self._stop_event.set()
            return

        async with self._http2_client.stream(
            "POST",
            self._avs_url("ping"),
            headers={"Authorization": f"Bearer {self._get_bearer_token()}"},
            timeout=httpx.Timeout(30),
            follow_redirects=False,
            auth=None,
        ) as response:
            _LOGGER.debug("HTTP2: Ping -> %s", response.status_code)
            self._check_avs_status(response, "Ping")
            if not response.is_success:
                raise CannotRetrieveData("Unexpected AVS ping status")

        # Reset backoff after healthy ping
        self._reconnect_attempt = 0

    def _get_bearer_token(self) -> str:
        """Return the current access token."""
        token = self._session_state_data.login_stored_data.get(REFRESH_ACCESS_TOKEN)
        if not isinstance(token, str) or not token or not token.isascii():
            raise CannotAuthenticate("No access token available")
        if not token.isprintable() or " " in token:
            raise CannotAuthenticate("Invalid Amazon access token")
        return token
