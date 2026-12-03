# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Test script for aioamazondevices library."""

import asyncio
import contextlib
import getpass
import logging
import os
import signal
import stat
import sys
import uuid
import warnings
from argparse import ArgumentParser, Namespace
from collections.abc import Callable, Iterator
from os import PathLike
from pathlib import Path
from typing import Any, NoReturn, cast

import httpx
import orjson
from aiohttp import ClientSession
from anyio import TemporaryDirectory, to_thread

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.exceptions import AmazonError, NoOnlineDevicesError
from aioamazondevices.security import (
    ALEXA_API_HOSTS,
    ALEXA_HOSTS,
    AMAZON_API_HOSTS,
    COMMUNICATION_HOSTS,
    RETAIL_HOSTS,
    validate_https_url,
)
from aioamazondevices.structures import (
    AmazonDevice,
    AmazonMediaControls,
    AmazonMediaState,
    AmazonMusicProvider,
    AmazonSaveDataConfig,
    AmazonSchedule,
)

_MAX_FILE_BYTES = 1024 * 1024
_MIN_HTTP_STATUS = 100
_MAX_HTTP_STATUS = 599
_DIAGNOSTIC_HOSTS = (
    RETAIL_HOSTS
    | ALEXA_HOSTS
    | AMAZON_API_HOSTS
    | ALEXA_API_HOSTS
    | COMMUNICATION_HOSTS
)
_CONFIG_STRINGS = frozenset(
    {
        "email",
        "login_data_file",
        "save_login_data",
        "diagnostics_dir",
        "single_device_name",
        "cluster_device_name",
        "routine_name",
    }
)
_TEST_OPTIONS = frozenset(
    {
        "01_test_volume",
        "02_test_speak",
        "03_test_announcement",
        "04_test_sound",
        "05_test_info_skill",
        "06_test_music",
        "07_test_text_command",
        "08_test_skill",
        "09_test_media_controls",
        "10_test_routines",
    }
)


class CliError(Exception):
    """Report a fixed, non-sensitive CLI error."""


class SafeArgumentParser(ArgumentParser):
    """Do not echo unknown arguments that may contain credentials."""

    def error(self, message: str) -> NoReturn:
        """Report invalid options without their values."""
        del message
        super().error("Invalid command line options. See --help.")


def _parse_config(path: str) -> dict[str, Any]:
    """Load only explicitly supported, non-secret configuration options."""
    with Path(path).open("rb") as file:
        data = _decode_object(file.read(_MAX_FILE_BYTES + 1))
    for key, value in data.items():
        if key in _CONFIG_STRINGS and isinstance(value, str):
            continue
        if key == "test" and isinstance(value, bool):
            continue
        if (
            key == "tests"
            and isinstance(value, dict)
            and all(
                name in _TEST_OPTIONS and isinstance(enabled, bool)
                for name, enabled in value.items()
            )
        ):
            continue
        raise CliError("Unsupported configuration option or value")
    return data


async def get_arguments() -> tuple[ArgumentParser, Namespace]:
    """Get parsed arguments; command line overrides non-secret config values."""
    parser = SafeArgumentParser(
        description="aioamazondevices library test", allow_abbrev=False
    )
    parser.add_argument("--email", "-e", help="Amazon login e-mail")
    parser.add_argument(
        "--login_data_file", "-ld", help="Explicit private login data input file"
    )
    parser.add_argument(
        "--save-login-data", help="Explicit new private login data output file"
    )
    parser.add_argument(
        "--diagnostics-dir", help="Existing private directory for HTTP status metadata"
    )
    parser.add_argument("--single_device_name", "-sdn", help="Single test device name")
    parser.add_argument(
        "--cluster_device_name", "-cdn", help="Cluster test device name"
    )
    parser.add_argument(
        "--test", "-t", action="store_true", help="Execute test actions"
    )
    parser.add_argument("--routine_name", "-rn", help="Routine name to test")
    parser.add_argument("--configfile", "-cf", help="Non-secret JSON options")
    parser.set_defaults(tests={})
    args = parser.parse_args()
    if args.configfile:
        config = await to_thread.run_sync(_parse_config, args.configfile)
        args = parser.parse_args(namespace=Namespace(**config))
    return parser, args


def _prompt_secret(prompt: str) -> str:
    """Read a secret only when terminal echo can be disabled."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        value = getpass.getpass(prompt)
    if not value:
        raise CliError("Missing login credential")
    return value


async def wait_until_ctrl_c() -> None:
    """Wait for cancellation by the standalone runner or a stop signal."""
    await asyncio.Event().wait()


def _decode_object(data: bytes) -> dict[str, Any]:
    """Decode a bounded JSON object."""
    if len(data) > _MAX_FILE_BYTES:
        raise CliError("JSON file exceeds size limit")
    value = orjson.loads(data)
    if not isinstance(value, dict):
        raise CliError("Expected a JSON object")
    return cast("dict[str, Any]", value)


def _require_private(info: os.stat_result) -> None:
    """Reject non-owned or group/world-accessible objects."""
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise CliError("Private file or directory permissions required")


@contextlib.contextmanager
def _private_directory(path: Path) -> Iterator[int]:
    """Open an existing private POSIX directory without following its final link."""
    if os.name != "posix":
        raise CliError("Private persistent files require POSIX permissions")
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        _require_private(os.fstat(fd))
        yield fd
    finally:
        os.close(fd)


def _check_output_directory(path: Path) -> None:
    """Verify that an explicitly selected diagnostic directory is private."""
    with _private_directory(path):
        pass


def _check_new_file(path: Path) -> None:
    """Reject an existing output file before authenticating."""
    with _private_directory(path.parent) as directory:
        try:
            os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return
    raise CliError("Login output file already exists")


def _read_private(path: Path) -> dict[str, Any]:
    """Read only an owned, private regular file, never a link or FIFO."""
    with _private_directory(path.parent) as directory:
        fd = os.open(
            path.name,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=directory,
        )
        try:
            info = os.fstat(fd)
            _require_private(info)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise CliError("Expected a private regular file")
            with os.fdopen(fd, "rb", closefd=False) as file:
                data = _decode_object(file.read(_MAX_FILE_BYTES + 1))
        finally:
            os.close(fd)
    if not data:
        raise CliError("Empty login data file")
    return data


async def read_from_file(data_file: str | None) -> dict[str, Any]:
    """Load explicitly selected private login data; never auto-load a cache."""
    if data_file is None:
        return {}
    return await to_thread.run_sync(_read_private, Path(data_file))


def _write_private(path: Path, data: bytes) -> None:
    """Create a new private file exclusively; never overwrite existing files."""
    if len(data) > _MAX_FILE_BYTES:
        raise CliError("JSON file exceeds size limit")
    with _private_directory(path.parent) as directory:
        fd = os.open(
            path.name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=directory,
        )
        try:
            _require_private(os.fstat(fd))
            with os.fdopen(fd, "wb", closefd=False) as file:
                file.write(data)
        except BaseException:
            os.unlink(path.name, dir_fd=directory)
            raise
        finally:
            os.close(fd)


async def save_login_data(path: str, data: dict[str, Any]) -> None:
    """Persist login tokens only at an explicit, new private destination."""
    await to_thread.run_sync(_write_private, Path(path), orjson.dumps(data))


async def save_to_file(
    save_path: PathLike[str],
    raw_data: str,
    url: str,
    content_type: str = "application/json",
) -> None:
    """Save only the LIB-04 status metadata, never arbitrary response bodies."""
    if content_type != "application/json":
        raise CliError("Unsupported diagnostic content type")
    if len(raw_data) > _MAX_FILE_BYTES:
        raise CliError("Diagnostic data exceeds size limit")
    data = _decode_object(raw_data.encode("utf-8"))
    status = data.get("status")
    if (
        set(data) != {"status"}
        or not isinstance(status, int)
        or isinstance(status, bool)
        or not _MIN_HTTP_STATUS <= status <= _MAX_HTTP_STATUS
    ):
        raise CliError("Invalid HTTP diagnostic metadata")
    origin = validate_https_url(url, allowed_hosts=_DIAGNOSTIC_HOSTS, origin_only=True)
    payload = orjson.dumps({"status": status, "origin": str(origin.origin())})
    path = Path(save_path) / f"http-{uuid.uuid4().hex}.json"
    await to_thread.run_sync(_write_private, path, payload)


def find_device(
    devices: dict[str, AmazonDevice],
    name: str | None,
    condition: Callable[[AmazonDevice], bool],
) -> AmazonDevice:
    """Extract device from list."""
    try:
        return next(
            dev
            for dev in devices.values()
            if ((dev.account_name == name) if name else condition(dev))
        )
    except StopIteration:
        print("Unable to find requested device. Available device names:")
        for device in devices.values():
            if condition(device):
                print(f"\t{_display_name(device.account_name)}")
        sys.exit(0)


def _display_name(value: str) -> str:
    """Escape terminal control characters in explicitly displayed names."""
    return ascii(value)


async def wait_action_complete(sleep: int = 5) -> None:
    """Wait for an action to complete."""
    print(f"Waiting for {sleep}s before next test")
    await asyncio.sleep(sleep)


async def _run_session(
    args: Namespace,
    api: AmazonEchoApi,
    httpx_client: httpx.AsyncClient,
    login_data_stored: dict[str, Any],
) -> None:
    """Authenticate, report a minimal summary and optionally run device tests."""
    media_states: dict[str, AmazonMediaState] = {}
    notifications: dict[str, dict[str, AmazonSchedule]] = {}

    async def media_state_event_handler(
        media_state: dict[str, AmazonMediaState],
    ) -> None:
        media_states.clear()
        media_states.update(media_state)

    async def notification_event_handler(
        notification_map: dict[str, dict[str, AmazonSchedule]],
    ) -> None:
        notifications.clear()
        notifications.update(notification_map)

    api.on_media_state_event.append(media_state_event_handler)
    api.on_media_state_event.freeze()
    api.on_notification_event.append(notification_event_handler)
    api.on_notification_event.freeze()

    if login_data_stored:
        login_data = await api.login.login_mode_stored_data()
    else:
        login_data = await api.login.login_mode_interactive(
            _prompt_secret("OTP Code: ")
        )
    if args.save_login_data:
        await save_login_data(args.save_login_data, login_data)
        print("Saved private login data to requested new file.")
    del login_data
    print("Logged-in.")

    try:
        devices = await api.get_devices_data()
    except NoOnlineDevicesError:
        print("No online devices found.")
        return
    await api.sync_notifications()
    print("Devices count:", len(devices))
    print("Online devices:", sum(device.online for device in devices.values()))
    print("Sensor count:", sum(len(sensors) for sensors in api.sensors.values()))
    print("Notification count:", sum(len(items) for items in notifications.values()))
    default_device = await api.get_default_device()
    await api.set_default_device(default_device)

    print("Starting HTTP2 background thread")
    http2_task = await api.start_http2_processing(httpx_client)

    def _on_http2_task_done(task: asyncio.Task[None]) -> None:
        if not task.cancelled() and task.exception():
            print("HTTP2 processing task ended with an error.")

    http2_task.add_done_callback(_on_http2_task_done)
    await wait_action_complete()
    if args.test:
        await tests(args, api, devices, media_states)
    else:
        print("No testing requested.")
    print("Press CTRL-C to exit")
    await wait_until_ctrl_c()


async def _run(args: Namespace) -> None:
    """Own all client resources, including failures during construction/login."""
    login_data_stored = await read_from_file(args.login_data_file)
    if not login_data_stored and not args.email:
        raise CliError("Email required for interactive login")
    if args.diagnostics_dir:
        # Fail before requesting credentials if the output directory is unsafe.
        await to_thread.run_sync(_check_output_directory, Path(args.diagnostics_dir))
    if args.save_login_data:
        await to_thread.run_sync(_check_new_file, Path(args.save_login_data))

    async def diagnostics(
        _path: PathLike[str], data: str, target: str, content_type: str
    ) -> None:
        await save_to_file(Path(args.diagnostics_dir), data, target, content_type)

    password = "" if login_data_stored else _prompt_secret("Password: ")
    async with (
        TemporaryDirectory(prefix="aioamazondevices-") as work_dir,
        ClientSession(trust_env=False) as client_session,
        httpx.AsyncClient(http2=True, trust_env=False) as httpx_client,
    ):
        try:
            api = AmazonEchoApi(
                client_session=client_session,
                login_email=args.email or "",
                login_password=password,
                login_data=login_data_stored,
                save_data=AmazonSaveDataConfig(
                    path=Path(work_dir),
                    callback=diagnostics if args.diagnostics_dir else None,
                ),
            )
        finally:
            del password
        try:
            await _run_session(args, api, httpx_client, login_data_stored)
        finally:
            print("Closing session")
            try:
                await api.stop_http2_processing()
            except Exception:  # noqa: BLE001
                print("Unable to stop HTTP2 processing cleanly.")


async def main() -> None:
    """Run CLI without exposing exception contents or tracebacks."""
    try:
        _, args = await get_arguments()
        await _run(args)
    except (
        CliError,
        AmazonError,
        OSError,
        ValueError,
        getpass.GetPassWarning,
        EOFError,
    ):
        print(
            "Operation failed. Check options, credentials and private file permissions."
        )
        raise SystemExit(2) from None
    except Exception:  # noqa: BLE001
        print("Unexpected operation failure.")
        raise SystemExit(2) from None


async def tests(
    args: Namespace,
    api: AmazonEchoApi,
    devices: dict[str, AmazonDevice],
    media_states: dict[str, AmazonMediaState],
) -> None:
    """Run tests."""
    print("*" * 20)
    print("*  Running tests   *")
    print("*" * 20)

    device_single = find_device(
        devices, args.single_device_name, lambda d: len(d.device_cluster_members) == 1
    )
    if args.cluster_device_name:
        device_cluster = find_device(
            devices,
            args.cluster_device_name,
            lambda d: len(d.device_cluster_members) > 1,
        )
    else:
        device_cluster = device_single

    print("Selected devices:")
    print("- single : ", _display_name(device_single.account_name))
    print("- cluster: ", _display_name(device_cluster.account_name))
    print("-" * 20)

    if args.tests.get("01_test_volume", True):
        print("Volume to 100% on :", _display_name(device_single.account_name))
        await api.set_device_volume(device_single, 100)
        await wait_action_complete(1)

        print(
            "Sending message via 'Alexa.Speak' at 100% volume to:",
            _display_name(device_single.account_name),
        )
        await api.call_alexa_speak(
            device_single, "Test Speak message at 100% from new library"
        )
        await wait_action_complete()

        print("Volume to 30% on :", _display_name(device_single.account_name))
        await api.set_device_volume(device_single, 30)
        await wait_action_complete(1)

        print(
            "Sending message via 'Alexa.Speak' at 30% volume to:",
            _display_name(device_single.account_name),
        )
        await api.call_alexa_speak(
            device_single, "Test Speak message at 30% from new library"
        )
        await wait_action_complete()

    if args.tests.get("02_test_speak", True):
        print(
            "Sending multiple messages via 'Alexa.Speak' to:",
            _display_name(device_single.account_name),
        )
        # sequences should be batched into a single call
        await api.call_alexa_speak(device_single, "Test Speak message from new library")
        await api.call_alexa_speak(device_single, "Test Speak 2 from new library")
        await api.call_alexa_speak(device_single, "Test Speak 3 from new library")

        await wait_action_complete(10)

    if args.tests.get("03_test_announcement", True):
        print(
            "Sending message via 'AlexaAnnouncement' to:",
            _display_name(device_cluster.account_name),
        )
        await api.call_alexa_announcement(
            device_cluster, "Test Announcement message from new library"
        )
        await wait_action_complete()

    if args.tests.get("04_test_sound", True):
        print(
            "Sending sound via 'Alexa.Sound' to:",
            _display_name(device_single.account_name),
        )
        await api.call_alexa_sound(device_single, "amzn_sfx_doorbell_chime_01")
        await wait_action_complete()

    if args.tests.get("05_test_info_skill", True):
        print(
            "Sending message via 'Alexa.Date.Play' to:",
            _display_name(device_single.account_name),
        )
        await api.call_alexa_info_skill(device_single, "Alexa.Date.Play")
        await wait_action_complete()

    if args.tests.get("06_test_music", True):
        print("Available music providers:")
        _default_music_provider = AmazonMusicProvider("None", "None", "None", False)
        _providers = await api.music_providers or {}
        for provider in _providers.values():
            if provider.default_provider:
                _default_music_provider = provider
                default_label = " [default]"
            else:
                default_label = ""
            print(f" - {_display_name(provider.provider_name)}{default_label}")

        radio = "BBC one"
        source = "TUNEIN"
        print(f"Playing {radio} on {_display_name(device_single.account_name)}")
        await api.call_alexa_music(device_single, radio, source)
        await wait_action_complete(15)

        music = "taylor swift"
        source = _default_music_provider.provider_id
        print(f"Playing {music} on {_display_name(device_single.account_name)}")
        await api.call_alexa_music(device_single, music, source)
        await wait_action_complete(15)

    if args.tests.get("07_test_text_command", True):
        print(f"Text command on {_display_name(device_single.account_name)}")
        await api.call_alexa_text_command(device_single, "Set timer pasta 12 minute")
        await wait_action_complete(10)

    if args.tests.get("08_test_skill", True):
        print(
            "Launch 'MyTuner Radio' skill on ",
            _display_name(device_cluster.account_name),
        )
        await api.call_alexa_skill(
            device_cluster, "amzn1.ask.skill.94c477e7-61c0-43f5-b7d9-36d7498a4d04"
        )

    if not device_single.media_player_supported:
        print(
            f"Device {_display_name(device_single.account_name)} "
            "does not support media controls, skipping media control tests"
        )
        return

    if args.tests.get("09_test_media_controls", True):
        print(f"Pausing track on {_display_name(device_single.account_name)}")
        await api.send_media_command(device_single, AmazonMediaControls.Pause)
        await wait_action_complete()

        print(f"Play track on {_display_name(device_single.account_name)}")
        await api.send_media_command(device_single, AmazonMediaControls.Play)
        await wait_action_complete()

        print(f"Skipping to next track on {_display_name(device_single.account_name)}")
        await api.send_media_command(device_single, AmazonMediaControls.Next)
        await wait_action_complete(15)

        await api.sync_media_state()
        await wait_action_complete()

        for device in devices.values():
            media_state = media_states.get(device.serial_number)
            if media_state:
                print(f"Media state for {_display_name(device.account_name)}:")
                print("Media state available.")
            else:
                print(f"No media state found for {_display_name(device.account_name)}")

    if args.tests.get("10_test_routines", True):
        if not args.routine_name:
            print("No routine name provided, skipping routine test")
            return
        # Note: Routine name must be exact, otherwise it will not be found and executed
        print("Executing requested routine")
        await api.call_routine(args.routine_name)
        await wait_action_complete(10)


def set_logging() -> None:
    """Disable dependency and library log output in the standalone CLI.

    Other library modules are not yet fully sanitized. Do not enable their raw
    diagnostics in this tool; the optional HTTP metadata callback is separate.
    """
    logging.disable(logging.CRITICAL)


async def _standalone_main() -> None:
    """Handle SIGTERM throughout the session where loop signal handlers exist."""
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    previous = signal.getsignal(signal.SIGTERM)
    installed = False
    try:
        if task is not None:
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(signal.SIGTERM, task.cancel)
                installed = True
        await main()
    finally:
        if installed:
            loop.remove_signal_handler(signal.SIGTERM)
            if previous is not None:
                signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":
    set_logging()
    with contextlib.suppress(KeyboardInterrupt, asyncio.CancelledError):
        asyncio.run(_standalone_main())
