# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Test script for aioamazondevices library."""

import asyncio
import contextlib
import getpass
import json
import logging
import mimetypes
import signal
import sys
from argparse import ArgumentParser, Namespace
from collections.abc import Callable
from datetime import UTC, datetime
from os import PathLike
from typing import Any, cast
from urllib.parse import urlparse

import httpx
import meteorjson
from aiohttp import ClientSession
from anyio import Path
from colorlog import ColoredFormatter

from aioamazondevices.api import AmazonEchoApi
from aioamazondevices.exceptions import (
    AmazonError,
    CannotAuthenticate,
    CannotConnect,
    CannotRegisterDevice,
    NoOnlineDevicesError,
)
from aioamazondevices.structures import (
    AmazonDevice,
    AmazonDeviceFeature,
    AmazonMediaControls,
    AmazonMediaState,
    AmazonMusicProvider,
    AmazonSaveDataConfig,
    AmazonSchedule,
    AmazonTimer,
)

SAVE_PATH = "out"
SAVE_PATH_DATE = datetime.now(UTC).strftime("%Y-%m-%d-%H-%M-%S")
HTML_EXTENSION = ".html"
BIN_EXTENSION = ".bin"
RAW_EXTENSION = ".raw"


async def get_arguments() -> tuple[ArgumentParser, Namespace]:
    """Get parsed passed in arguments."""
    parser = ArgumentParser(description="aioamazondevices library test")
    parser.add_argument(
        "--email",
        "-e",
        type=str,
        help="Set Amazon login e-mail",
    )
    parser.add_argument("--password", "-p", type=str, help="Set Amazon login password")
    parser.add_argument("--otp_code", "-o", type=str, help="Set Amazon OTP code")
    parser.add_argument(
        "--login_data_file",
        "-ld",
        type=str,
        default=f"{SAVE_PATH}/login-data.json",
        help="Login data file",
    )
    parser.add_argument(
        "--single_device_name",
        "-sdn",
        type=str,
        help="Single device name to send message via 'Alexa.Speak'",
    )
    parser.add_argument(
        "--cluster_device_name",
        "-cdn",
        type=str,
        help="Cluster device name to send message via 'AlexaAnnouncement'",
    )
    parser.add_argument(
        "--test",
        "-t",
        action="store_true",
        help="Execute test actions",
    )
    parser.add_argument(
        "--routine_name",
        "-rn",
        type=str,
        help="Routine name to execute for testing",
    )
    parser.add_argument(
        "--configfile",
        "-cf",
        type=str,
        help="Load options from JSON config file. \
        Command line options override those in the file.",
    )

    arguments_cli = parser.parse_args()
    args = vars(arguments_cli)
    # Re-parse the command line
    # taking the options in the optional JSON file as additional arguments to cli
    cfg_file = arguments_cli.configfile
    if cfg_file and await Path(cfg_file).exists():
        async with await Path(cfg_file).open("r", encoding="utf-8") as f:
            arguments_cfg = parser.parse_args(
                namespace=Namespace(**json.loads(await f.read()))
            )
        args.update(vars(arguments_cfg))

    return parser, Namespace(**args)


async def wait_until_ctrl_c() -> None:
    """Wait indefinitely until Ctrl-C (SIGINT)."""
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()

    def _on_signal() -> None:
        stop_event.set()

    # Register signal handlers (Unix/macOS)
    loop.add_signal_handler(signal.SIGINT, _on_signal)
    loop.add_signal_handler(signal.SIGTERM, _on_signal)

    await stop_event.wait()


async def read_from_file(data_file: str) -> dict[str, Any]:
    """Load stored login data from file."""
    if not data_file or not await (file := Path(data_file)).exists():
        print(
            "Cannot find previous login data file: ",
            data_file,
        )
        return {}

    async with await Path(file).open("rb") as f:
        return cast("dict[str, Any]", json.loads(await f.read()))


async def save_to_file(
    save_path: PathLike[str],
    raw_data: str | dict[str, Any],
    url: str,
    content_type: str = "application/json",
) -> None:
    """Save response data to disk."""
    if not raw_data:
        return

    # Create main output directory and timestamp subdirectory
    output_dir = Path(save_path)
    await output_dir.mkdir(parents=True, exist_ok=True)

    extension = (
        mimetypes.guess_extension(content_type.split(";", maxsplit=1)[0])
        or RAW_EXTENSION
    )

    if url.startswith("http"):
        # For URLs like http://www.amazon.it or http://www.amazon.it/
        parsed = urlparse(url)
        # Remove empty segments and query/fragment
        path_parts = [part for part in parsed.path.split("/") if part]
        if path_parts:
            base_filename = "-".join([parsed.netloc, *path_parts])
        else:
            base_filename = parsed.netloc or "main_page"
    else:
        base_filename = url
    fullpath = Path(output_dir, base_filename + extension)

    data: str
    if isinstance(raw_data, dict):
        data = meteorjson.dumps(raw_data, option=meteorjson.OPT_INDENT_2).decode(
            "utf-8"
        )
    elif extension in [HTML_EXTENSION, BIN_EXTENSION]:
        data = raw_data
    else:
        data = meteorjson.dumps(
            meteorjson.loads(raw_data),
            option=meteorjson.OPT_INDENT_2,
        ).decode("utf-8")

    i = 2
    while await fullpath.exists():
        filename = f"{base_filename}_{i!s}{extension}"
        fullpath = Path(output_dir, filename)
        i += 1

    print(f"Saving data to {fullpath}")

    async with await fullpath.open("w", encoding="utf-8") as file:
        await file.write(data)
        await file.write("\n")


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
        print(f"Unable to find requested device {name}, use one of this devices :")
        for device in devices.values():
            if condition(device):
                print(f"\t{device.account_name}")
        sys.exit(0)


def format_features(features: dict[str, dict[str, AmazonDeviceFeature]]) -> str:
    """Format features as 'name[instance](prop, ...)' entries."""
    return ", ".join(
        f"{name}{f'[{instance}]' if instance else ''}({','.join(feature.properties)})"
        for name, instances in sorted(features.items())
        for instance, feature in sorted(instances.items())
    )


def print_timers(timers: dict[str, list[AmazonTimer]]) -> None:
    """Print the current timer list, grouped by device serial."""
    print("-" * 20)
    print("Timers updated:")
    for serial, device_timers in timers.items():
        print(f"   {serial}:")
        for timer in device_timers:
            print(f"      {timer}")
    print("-" * 20)


async def wait_action_complete(sleep: int = 5) -> None:
    """Wait for an action to complete."""
    print(f"Waiting for {sleep}s before next test")
    await asyncio.sleep(sleep)


async def main() -> None:
    """Run main."""
    media_states: dict[str, AmazonMediaState] = {}
    notifications: dict[str, dict[str, AmazonSchedule]] = {}
    timers: dict[str, list[AmazonTimer]] = {}
    timers_received = False

    async def media_state_event_handler(
        media_state: dict[str, AmazonMediaState],
    ) -> None:
        """Handle pushed media state changed events."""
        media_states.clear()
        media_states.update(media_state)

    async def notification_event_handler(
        notification_map: dict[str, dict[str, AmazonSchedule]],
    ) -> None:
        """Handle pushed notification changed events."""
        notifications.clear()
        notifications.update(notification_map)

    async def timers_event_handler(
        timers_map: dict[str, list[AmazonTimer]],
    ) -> None:
        """Handle pushed timer list changed events."""
        nonlocal timers_received
        timers_received = True
        timers.clear()
        timers.update(timers_map)
        print_timers(timers)

    _, args = await get_arguments()

    login_data_stored = await read_from_file(args.login_data_file)

    if not login_data_stored and not args.password:
        print(f"You have to specify credentials for {args.email}")
        args.password = getpass.getpass("Password: ")

    client_session = ClientSession()
    httpx_client = httpx.AsyncClient(http2=True)

    save_path = Path(SAVE_PATH, SAVE_PATH_DATE)

    api = AmazonEchoApi(
        client_session=client_session,
        login_email=args.email,
        login_password=args.password,
        login_data=login_data_stored,
        save_data=AmazonSaveDataConfig(
            path=save_path,
            callback=save_to_file,
        ),
    )

    api.on_media_state_event.append(media_state_event_handler)
    api.on_media_state_event.freeze()
    api.on_notification_event.append(notification_event_handler)
    api.on_notification_event.freeze()
    api.on_timers_event.append(timers_event_handler)
    api.on_timers_event.freeze()

    try:
        try:
            if login_data_stored:
                login_data = await api.login.login_mode_stored_data()
            else:
                login_data = await api.login.login_mode_interactive(
                    args.otp_code or input("OTP Code: ")
                )
                await save_to_file(save_path, login_data, "login_data")
        except CannotAuthenticate:
            print(f"Cannot authenticate with {args.email} credentials")
            raise
        except CannotConnect:
            print(f"Cannot connect to {api.domain} Amazon host")
            raise
        except CannotRegisterDevice:
            print(f"Cannot register device for {args.email}")
            raise
    except AmazonError:
        await client_session.close()
        await httpx_client.aclose()
        sys.exit(2)

    print("Logged-in.")

    try:
        print("-" * 20)
        print("Login data:", login_data)
        print("-" * 20)

        await save_to_file(save_path, login_data, "output-login-data")

        print("-" * 20)
        try:
            devices = await api.get_devices_data()
        except (CannotAuthenticate, CannotConnect, CannotRegisterDevice) as exc:
            print(exc)
            sys.exit(3)  # cleanup in finally
        except NoOnlineDevicesError as exc:
            print(f"!!! Warning: No online devices found {exc} !!!")
            sys.exit(0)  # cleanup in finally

        await api.sync_notifications()
        await api.sync_timers()

        print("Devices count  :", len(devices))
        print("-" * 20)
        print("Devices full details:", devices)
        print("-" * 20)
        print("Devices summary:")
        dev_index = 1
        for device in devices.values():
            device_comm_settings = dict(sorted(device.communication_settings.items()))
            print(f"{dev_index}. Device {device.account_name}:")
            print(f"   Online: {device.online}")
            print(f"   Device manufacturer: {device.manufacturer}")
            print(f"   Device model: {device.model}")
            print(f"   Device hardware version: {device.hardware_version}")
            print(f"   Device software version: {device.software_version}")
            device_notifications = notifications.get(device.serial_number, {})
            print(f"   Device notifications: {len(device_notifications)}")
            device_timers = timers.get(device.serial_number, [])
            timer_count = len(device_timers) if timers_received else "unavailable"
            print(f"   Device timers: {timer_count}")
            print(f"   Device communications: {device_comm_settings}")
            print(f"   Device supported features: {format_features(device.features)}")
            print(
                "   Device unsupported features: "
                f"{format_features(device.unsupported_features)}"
            )
            dev_index += 1
        print("-" * 20)

        print("Sensors summary:")
        for serial_number, device_sensors in api.sensors.items():
            print(f"Device {devices[serial_number].account_name}:")
            for key, sensor in device_sensors.items():
                instance = f"/{sensor.instance}" if sensor.instance else ""
                value = (
                    f"ERROR {sensor.error_type}: {sensor.error_msg}"
                    if sensor.error
                    else f"{sensor.value} {sensor.scale or ''}".rstrip()
                )
                print(
                    f"   {key} ({sensor.feature_name}{instance}.{sensor.property_name})"
                    f": {value} @ {sensor.time_of_sample}"
                )
        print("-" * 20)

        await save_to_file(save_path, api.sensors, "output-sensors")
        print("Check above file for full sensors details")
        print("-" * 20)

        default_device = await api.get_default_device()
        print("Default device:", default_device.account_name)
        await api.set_default_device(default_device)
        print("-" * 20)

        await save_to_file(save_path, devices, "output-devices")
        print("Check above file for full devices details")
        print("-" * 20)

        print()
        print("Starting HTTP2 background thread")
        print("-" * 20)

        http2_task = await api.start_http2_processing(httpx_client)

        def _on_http2_task_done(task: asyncio.Task[None]) -> None:
            if not task.cancelled() and task.exception():
                print("HTTP2 processing task ended with exception:")
                print(task.exception())

        http2_task.add_done_callback(_on_http2_task_done)

        await wait_action_complete()

        if not args.test:
            print("!!! No testing requested !!!")
        else:
            await tests(args, api, devices, media_states)

        print("Press CTRL-C to exit")
        await wait_until_ctrl_c()

    finally:
        print("Closing session")
        with contextlib.suppress(BaseException):
            await api.stop_http2_processing()
        await client_session.close()
        await httpx_client.aclose()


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
    print("- single : ", device_single.account_name)
    print("- cluster: ", device_cluster.account_name)
    print("-" * 20)

    if args.tests.get("01_test_volume", True):
        print("Volume to 100% on :", device_single.account_name)
        await api.set_device_volume(device_single, 100)
        await wait_action_complete(1)

        print(
            "Sending message via 'Alexa.Speak' at 100% volume to:",
            device_single.account_name,
        )
        await api.call_alexa_speak(
            device_single, "Test Speak message at 100% from new library"
        )
        await wait_action_complete()

        print("Volume to 30% on :", device_single.account_name)
        await api.set_device_volume(device_single, 30)
        await wait_action_complete(1)

        print(
            "Sending message via 'Alexa.Speak' at 30% volume to:",
            device_single.account_name,
        )
        await api.call_alexa_speak(
            device_single, "Test Speak message at 30% from new library"
        )
        await wait_action_complete()

    if args.tests.get("02_test_speak", True):
        print(
            "Sending multiple messages via 'Alexa.Speak' to:",
            device_single.account_name,
        )
        # sequences should be batched into a single call
        await api.call_alexa_speak(device_single, "Test Speak message from new library")
        await api.call_alexa_speak(device_single, "Test Speak 2 from new library")
        await api.call_alexa_speak(device_single, "Test Speak 3 from new library")

        await wait_action_complete(10)

    if args.tests.get("03_test_announcement", True):
        print(
            "Sending message via 'AlexaAnnouncement' to:", device_cluster.account_name
        )
        await api.call_alexa_announcement(
            device_cluster, "Test Announcement message from new library"
        )
        await wait_action_complete()

    if args.tests.get("04_test_sound", True):
        print("Sending sound via 'Alexa.Sound' to:", device_single.account_name)
        await api.call_alexa_sound(device_single, "amzn_sfx_doorbell_chime_01")
        await wait_action_complete()

    if args.tests.get("05_test_info_skill", True):
        print("Sending message via 'Alexa.Date.Play' to:", device_single.account_name)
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
            print(f" - {provider.provider_name}{default_label}")

        radio = "BBC one"
        source = "TUNEIN"
        print(f"Playing {radio} from {source} on {device_single.account_name}")
        await api.call_alexa_music(device_single, radio, source)
        await wait_action_complete(15)

        music = "taylor swift"
        source = _default_music_provider.provider_id
        print(f"Playing {music} from {source} on {device_single.account_name}")
        await api.call_alexa_music(device_single, music, source)
        await wait_action_complete(15)

    if args.tests.get("07_test_text_command", True):
        print(f"Text command on {device_single.account_name}")
        await api.call_alexa_text_command(device_single, "Set timer pasta 12 minute")
        await wait_action_complete(10)

    if args.tests.get("08_test_skill", True):
        print("Launch 'MyTuner Radio' skill on ", device_cluster.account_name)
        await api.call_alexa_skill(
            device_cluster, "amzn1.ask.skill.94c477e7-61c0-43f5-b7d9-36d7498a4d04"
        )

    if not device_single.media_player_supported:
        print(
            f"Device {device_single.account_name} does not support media controls, "
            "skipping media control tests"
        )
        return

    if args.tests.get("09_test_media_controls", True):
        print(f"Pausing track on {device_single.account_name}")
        await api.send_media_command(device_single, AmazonMediaControls.Pause)
        await wait_action_complete()

        print(f"Play track on {device_single.account_name}")
        await api.send_media_command(device_single, AmazonMediaControls.Play)
        await wait_action_complete()

        print(f"Skipping to next track on {device_single.account_name}")
        await api.send_media_command(device_single, AmazonMediaControls.Next)
        await wait_action_complete(15)

        await api.sync_media_state()
        await wait_action_complete()

        for device in devices.values():
            media_state = media_states.get(device.serial_number)
            if media_state:
                print(f"Media state for {device.account_name}:")
                print(media_state)
            else:
                print(f"No media state found for {device.account_name}")

    if args.tests.get("10_test_routines", True):
        if not args.routine_name:
            print("No routine name provided, skipping routine test")
            return
        # Note: Routine name must be exact, otherwise it will not be found and executed
        print(f"Executing routine '{args.routine_name}'")
        await api.call_routine(args.routine_name)
        await wait_action_complete(10)


def set_logging() -> None:
    """Set logging levels."""
    logging.basicConfig(level=logging.DEBUG)
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("aiohttp").setLevel(logging.WARNING)
    logging.getLogger("charset_normalizer").setLevel(logging.WARNING)
    logging.getLogger("hpack").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    fmt = (
        "%(asctime)s.%(msecs)03d %(levelname)s (%(threadName)s) [%(name)s] %(message)s"
    )
    colorfmt = f"%(log_color)s{fmt}%(reset)s"
    logging.getLogger().handlers[0].setFormatter(
        ColoredFormatter(
            colorfmt,
            datefmt="%Y-%m-%d %H:%M:%S",
            reset=True,
            log_colors={
                "DEBUG": "cyan",
                "INFO": "green",
                "WARNING": "yellow",
                "ERROR": "red",
                "CRITICAL": "red",
            },
        ),
    )


if __name__ == "__main__":
    set_logging()
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
