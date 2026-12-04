# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Security regression tests for the standalone CLI, without real device actions."""

import asyncio
import errno
import getpass
import logging
import os
import signal
import stat
import sys
import warnings
from argparse import Namespace
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import orjson
import pytest

import library_test as cli
from aioamazondevices.exceptions import CannotAuthenticate, CannotConnect

MARKER = "synthetic-marker"
ORIGIN = "https://www.amazon.com"
PRIVATE_MODE = 0o600
DIRECTORY_MODE = 0o700
POSIX_ONLY = pytest.mark.skipif(os.name != "posix", reason="POSIX private files")


@pytest.fixture
def private_dir(tmp_path: Path) -> Path:
    """Use a fresh private directory for synthetic credential data."""
    path = tmp_path / "private"
    path.mkdir(mode=DIRECTORY_MODE)
    return path


@pytest.mark.anyio
async def test_cli_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """No automatic cache loading, persistence, diagnostics or test actions."""
    monkeypatch.setattr(
        sys, "argv", ["library_test.py", "--email", "test@example.invalid"]
    )
    _, args = await cli.get_arguments()
    assert args.login_data_file is None
    assert args.save_login_data is None
    assert args.diagnostics_dir is None
    assert not args.test
    assert args.tests == {}
    assert not hasattr(args, "password")
    assert not hasattr(args, "otp_code")


@pytest.mark.parametrize("option", ["--password", "-p", "--otp_code", "-o"])
@pytest.mark.anyio
async def test_cli_rejects_secret_arguments(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], option: str
) -> None:
    """Never print unsupported option values, even in argparse errors."""
    monkeypatch.setattr(sys, "argv", ["library_test.py", option, MARKER])
    with pytest.raises(SystemExit) as caught:
        await cli.get_arguments()
    assert caught.value.code != 0
    assert MARKER not in capsys.readouterr().err


@pytest.mark.parametrize(
    "config",
    [
        {"password": MARKER},
        {"otp_code": MARKER},
        {"test": "true"},
        {"tests": {"01_test_volume": "false"}},
        {"tests": {MARKER: True}},
        {"unknown": MARKER},
        {"email": 123},
    ],
)
@pytest.mark.anyio
async def test_reject_config_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: dict[str, Any]
) -> None:
    """Disallow credential options and malformed configuration values."""
    path = tmp_path / "config.json"
    path.write_bytes(orjson.dumps(config))
    monkeypatch.setattr(sys, "argv", ["library_test.py", "-cf", str(path)])
    with pytest.raises(cli.CliError, match="Unsupported configuration option or value"):
        await cli.get_arguments()


@pytest.mark.anyio
async def test_config_preserves_cli_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Preserve valid config-file behavior and per-action settings."""
    path = tmp_path / "config.json"
    path.write_bytes(
        orjson.dumps({"email": "old", "test": True, "tests": {"01_test_volume": False}})
    )
    monkeypatch.setattr(sys, "argv", ["library_test.py", "-cf", str(path), "-e", "new"])
    _, args = await cli.get_arguments()
    assert args.email == "new"
    assert args.test
    assert args.tests == {"01_test_volume": False}


def test_hidden_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    """Read both password and OTP via the protected prompt."""
    prompt = MagicMock(return_value=MARKER)
    monkeypatch.setattr(getpass, "getpass", prompt)
    assert cli._prompt_secret("Password: ") == MARKER
    assert cli._prompt_secret("OTP Code: ") == MARKER


def test_hidden_prompt_rejects_echo_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unavailable hidden terminal prompt must not fall back to echoed input."""

    def fallback(_prompt: str) -> str:
        warnings.warn("Cannot disable echo", getpass.GetPassWarning, stacklevel=2)
        raise AssertionError("Echo fallback must be interrupted")

    monkeypatch.setattr(getpass, "getpass", fallback)
    with pytest.raises(getpass.GetPassWarning):
        cli._prompt_secret("OTP Code: ")


def test_empty_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reject an empty credential without printing it."""
    monkeypatch.setattr(getpass, "getpass", MagicMock(return_value=""))
    with pytest.raises(cli.CliError, match="Missing login credential"):
        cli._prompt_secret("Password: ")


@pytest.mark.anyio
async def test_no_implicit_token_read() -> None:
    """Without an explicit input path there is no login cache."""
    assert await cli.read_from_file(None) == {}


@POSIX_ONLY
@pytest.mark.anyio
async def test_private_token_round_trip(private_dir: Path) -> None:
    """A new token file is private from creation and can be reloaded."""
    path = private_dir / "login.json"
    data = {"access_token": MARKER, "site": ORIGIN}
    await cli.save_login_data(str(path), data)
    assert stat.S_IMODE(path.stat().st_mode) == PRIVATE_MODE
    assert await cli.read_from_file(str(path)) == data
    with pytest.raises(FileExistsError):
        await cli.save_login_data(str(path), {"access_token": "replacement"})
    assert await cli.read_from_file(str(path)) == data


@POSIX_ONLY
@pytest.mark.anyio
async def test_reject_public_directory(private_dir: Path) -> None:
    """Do not write a token into a group/world-accessible directory."""
    await asyncio.to_thread(private_dir.chmod, 0o755)
    path = private_dir / "login.json"
    with pytest.raises(
        cli.CliError, match="Private file or directory permissions required"
    ):
        await cli.save_login_data(str(path), {"access_token": MARKER})
    assert not path.exists()


@POSIX_ONLY
@pytest.mark.anyio
async def test_reject_public_token(private_dir: Path) -> None:
    """Reject legacy credentials with excessive read permissions."""
    path = private_dir / "login.json"
    path.write_bytes(orjson.dumps({"access_token": MARKER}))
    path.chmod(0o644)
    with pytest.raises(
        cli.CliError, match="Private file or directory permissions required"
    ):
        await cli.read_from_file(str(path))


@POSIX_ONLY
@pytest.mark.anyio
async def test_reject_token_symlink(private_dir: Path) -> None:
    """Refuse to read or overwrite a symlink target."""
    target = private_dir / "target.json"
    await cli.save_login_data(str(target), {"access_token": MARKER})
    path = private_dir / "login.json"
    path.symlink_to(target)
    with pytest.raises(OSError, match=rf"\[Errno {errno.ELOOP}\]"):
        await cli.read_from_file(str(path))
    with pytest.raises(FileExistsError):
        await cli.save_login_data(str(path), {"access_token": "replacement"})
    assert await cli.read_from_file(str(target)) == {"access_token": MARKER}


@POSIX_ONLY
@pytest.mark.anyio
async def test_reject_linked_directory(private_dir: Path, tmp_path: Path) -> None:
    """Do not use a symbolic link as the direct output directory."""
    linked = tmp_path / "link"
    linked.symlink_to(private_dir, target_is_directory=True)
    with pytest.raises(OSError, match=rf"\[Errno ({errno.ELOOP}|{errno.ENOTDIR})\]"):
        await cli.save_login_data(str(linked / "login.json"), {"access_token": MARKER})
    assert not await asyncio.to_thread(lambda: list(private_dir.iterdir()))


@POSIX_ONLY
@pytest.mark.anyio
async def test_reject_hardlinked_token(private_dir: Path) -> None:
    """Reject a token with another filesystem name."""
    path = private_dir / "login.json"
    await cli.save_login_data(str(path), {"access_token": MARKER})
    (private_dir / "alias.json").hardlink_to(path)
    with pytest.raises(cli.CliError, match="Expected a private regular file"):
        await cli.read_from_file(str(path))


@POSIX_ONLY
@pytest.mark.anyio
async def test_reject_fifo(private_dir: Path) -> None:
    """Opening a FIFO must not block awaiting an external writer."""
    path = private_dir / "fifo"
    os.mkfifo(path, PRIVATE_MODE)
    with pytest.raises(cli.CliError, match="Expected a private regular file"):
        await cli.read_from_file(str(path))


@POSIX_ONLY
@pytest.mark.parametrize("body", [b"{}", b"[]", b"invalid", b"x" * (1024 * 1024 + 1)])
@pytest.mark.anyio
async def test_reject_invalid_token_file(private_dir: Path, body: bytes) -> None:
    """Reject empty, non-object, malformed and oversized JSON files."""
    path = private_dir / "login.json"
    path.write_bytes(body)
    path.chmod(PRIVATE_MODE)
    with pytest.raises((cli.CliError, orjson.JSONDecodeError)):
        await cli.read_from_file(str(path))


@POSIX_ONLY
@pytest.mark.anyio
async def test_diagnostics_are_only_metadata(private_dir: Path) -> None:
    """Persist only fixed status and validated origin in private unique files."""
    await cli.save_to_file(private_dir, '{"status":200}', ORIGIN)
    await cli.save_to_file(private_dir, '{"status":204}', ORIGIN)
    files = await asyncio.to_thread(lambda: sorted(private_dir.iterdir()))
    expected_count = 2
    assert len(files) == expected_count
    assert {orjson.loads(path.read_bytes())["status"] for path in files} == {200, 204}
    for path in files:
        assert path.name.startswith("http-")
        assert path.suffix == ".json"
        assert stat.S_IMODE(path.stat().st_mode) == PRIVATE_MODE
        assert orjson.loads(path.read_bytes())["origin"] == ORIGIN
        assert MARKER not in path.read_text(encoding="utf-8")


@POSIX_ONLY
@pytest.mark.parametrize(
    ("data", "target", "content_type"),
    [
        ('{"status":200,"secret":"synthetic-marker"}', ORIGIN, "application/json"),
        ('{"status":true}', ORIGIN, "application/json"),
        ('{"status":0}', ORIGIN, "application/json"),
        ('{"status":600}', ORIGIN, "application/json"),
        ('{"status":200}', ORIGIN, "text/html"),
        ('{"status":200}', "../outside", "application/json"),
        ('{"status":200}', ORIGIN + "/private", "application/json"),
        ('{"status":200}', ORIGIN + "?secret=marker", "application/json"),
        ('{"status":200}', "https://example.invalid", "application/json"),
    ],
)
@pytest.mark.anyio
async def test_reject_unsafe_diagnostics(
    private_dir: Path, data: str, target: str, content_type: str
) -> None:
    """Never persist extra payload, unsafe status values or URL paths."""
    with pytest.raises((cli.CliError, CannotConnect)):
        await cli.save_to_file(private_dir, data, target, content_type)
    assert not await asyncio.to_thread(lambda: list(private_dir.iterdir()))


def _args(**overrides: object) -> Namespace:
    """Create a non-secret synthetic CLI configuration."""
    return Namespace(
        **{
            "email": "test@example.invalid",
            "login_data_file": None,
            "save_login_data": None,
            "diagnostics_dir": None,
            "test": False,
            "tests": {},
            **overrides,
        }
    )


@pytest.fixture
def fake_api(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Mock all account and device operations; no requests are made."""
    api = MagicMock()
    api.login.login_mode_interactive = AsyncMock(return_value={"access_token": MARKER})
    api.login.login_mode_stored_data = AsyncMock(return_value={"access_token": MARKER})
    api.get_devices_data = AsyncMock(return_value={"serial": MagicMock(online=True)})
    api.sensors = {"serial": {"sensor": MARKER}}
    api.sync_notifications = AsyncMock()
    api.get_default_device = AsyncMock()
    api.set_default_device = AsyncMock()
    api.start_http2_processing = AsyncMock(return_value=MagicMock())
    api.stop_http2_processing = AsyncMock()
    api.constructor = MagicMock(return_value=api)
    api.test_actions = AsyncMock()
    clients: list[httpx.AsyncClient] = []
    api.httpx_clients = clients
    create_client = httpx.AsyncClient

    def make_httpx_client(*, http2: bool, trust_env: bool) -> httpx.AsyncClient:
        client = create_client(http2=http2, trust_env=trust_env)
        clients.append(client)
        return client

    monkeypatch.setattr(cli, "AmazonEchoApi", api.constructor)
    monkeypatch.setattr(cli.httpx, "AsyncClient", make_httpx_client)
    monkeypatch.setattr(cli, "wait_action_complete", AsyncMock())
    monkeypatch.setattr(cli, "wait_until_ctrl_c", AsyncMock())
    monkeypatch.setattr(cli, "tests", api.test_actions)
    monkeypatch.setattr(cli, "_prompt_secret", MagicMock(return_value=MARKER))
    return api


@pytest.mark.anyio
async def test_default_session_no_dumps_or_actions(
    fake_api: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The default session has no persistent token or diagnostic callback."""
    save = AsyncMock()
    monkeypatch.setattr(cli, "save_login_data", save)
    await cli._run(_args())
    constructor = fake_api.constructor
    kwargs = constructor.call_args.kwargs
    assert kwargs["save_data"].callback is None
    assert not kwargs["save_data"].path.exists()
    assert kwargs["client_session"].closed
    assert fake_api.start_http2_processing.await_args.args[0].is_closed
    fake_api.login.login_mode_interactive.assert_awaited_once_with(MARKER)
    fake_api.stop_http2_processing.assert_awaited_once()
    save.assert_not_awaited()
    fake_api.test_actions.assert_not_awaited()
    output = capsys.readouterr().out
    assert "Logged-in." in output
    assert MARKER not in output


@POSIX_ONLY
@pytest.mark.anyio
async def test_explicit_session_outputs(
    fake_api: MagicMock, private_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Opt-in stored login, private token output and metadata work together."""
    source = private_dir / "input.json"
    target = private_dir / "new.json"
    await cli.save_login_data(str(source), {"access_token": MARKER})
    prompt = MagicMock(side_effect=AssertionError("Unexpected credential prompt"))
    monkeypatch.setattr(cli, "_prompt_secret", prompt)
    await cli._run(
        _args(
            login_data_file=str(source),
            save_login_data=str(target),
            diagnostics_dir=str(private_dir),
            test=True,
        )
    )
    prompt.assert_not_called()
    fake_api.login.login_mode_stored_data.assert_awaited_once()
    fake_api.login.login_mode_interactive.assert_not_awaited()
    assert await cli.read_from_file(str(target)) == {"access_token": MARKER}
    fake_api.test_actions.assert_awaited_once()
    constructor = fake_api.constructor
    config = constructor.call_args.kwargs["save_data"]
    await config.callback(config.path, '{"status":200}', ORIGIN, "application/json")
    files = await asyncio.to_thread(lambda: list(private_dir.glob("http-*.json")))
    assert len(files) == 1


@pytest.mark.parametrize(
    "error", [CannotAuthenticate(MARKER), asyncio.CancelledError()]
)
@pytest.mark.anyio
async def test_session_cleanup_on_login_failure(
    fake_api: MagicMock, error: BaseException
) -> None:
    """Close both clients and remove temporary settings even before login succeeds."""
    fake_api.login.login_mode_interactive.side_effect = error
    with pytest.raises(type(error)):
        await cli._run(_args())
    constructor = fake_api.constructor
    kwargs = constructor.call_args.kwargs
    assert kwargs["client_session"].closed
    assert fake_api.httpx_clients[0].is_closed
    assert not kwargs["save_data"].path.exists()
    fake_api.stop_http2_processing.assert_awaited_once()
    fake_api.get_devices_data.assert_not_awaited()


@pytest.mark.anyio
async def test_cleanup_when_api_constructor_fails(
    fake_api: MagicMock,
) -> None:
    """A constructor error must still close the already-entered client contexts."""
    constructor = fake_api.constructor
    constructor.side_effect = CannotConnect(MARKER)
    with pytest.raises(CannotConnect):
        await cli._run(_args())
    kwargs = constructor.call_args.kwargs
    assert kwargs["client_session"].closed
    assert fake_api.httpx_clients[0].is_closed
    assert not kwargs["save_data"].path.exists()
    fake_api.stop_http2_processing.assert_not_awaited()


@pytest.mark.anyio
async def test_main_sanitizes_errors(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Never print exception contents or tracebacks to the terminal."""
    monkeypatch.setattr(cli, "get_arguments", AsyncMock(return_value=(None, _args())))
    monkeypatch.setattr(cli, "_run", AsyncMock(side_effect=CannotConnect(MARKER)))
    with pytest.raises(SystemExit) as caught:
        await cli.main()
    assert caught.value.code != 0
    output = capsys.readouterr()
    assert MARKER not in output.out + output.err


def test_terminal_control_characters_escaped() -> None:
    """Local device names cannot insert ANSI control sequences or new lines."""
    result = cli._display_name("name\x1b[31m\n")
    assert "\x1b" not in result
    assert "\n" not in result


def test_standalone_logging_disabled(caplog: pytest.LogCaptureFixture) -> None:
    """The standalone CLI does not emit unsanitized dependency or library logs."""
    previous = logging.root.manager.disable
    try:
        cli.set_logging()
        logging.getLogger("aioamazondevices").warning(MARKER)
        logging.getLogger("httpx").error(MARKER)
        assert MARKER not in caplog.text
    finally:
        logging.disable(previous)


@POSIX_ONLY
@pytest.mark.anyio
async def test_partial_write_is_removed(
    private_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed write must not leave a partial credential file."""
    path = private_dir / "login.json"
    file = MagicMock()
    file.__enter__.return_value.write.side_effect = OSError("write failed")
    monkeypatch.setattr(cli.os, "fdopen", MagicMock(return_value=file))
    with pytest.raises(OSError, match="write failed"):
        await cli.save_login_data(str(path), {"access_token": MARKER})
    assert not path.exists()


@POSIX_ONLY
@pytest.mark.anyio
async def test_existing_destination_rejected_before_login(
    private_dir: Path, fake_api: MagicMock
) -> None:
    """Fail before prompting or creating an API if the token target exists."""
    path = private_dir / "login.json"
    await cli.save_login_data(str(path), {"access_token": MARKER})
    with pytest.raises(cli.CliError, match="Login output file already exists"):
        await cli._run(_args(save_login_data=str(path)))
    fake_api.constructor.assert_not_called()
    assert await cli.read_from_file(str(path)) == {"access_token": MARKER}


@pytest.mark.anyio
async def test_background_failure_and_cleanup_are_sanitized(
    fake_api: MagicMock, capsys: pytest.CaptureFixture[str]
) -> None:
    """Background and cleanup failures do not print their exception messages."""
    fake_api.stop_http2_processing.side_effect = RuntimeError(MARKER)
    task = fake_api.start_http2_processing.return_value
    task.cancelled.return_value = False
    task.exception.return_value = RuntimeError(MARKER)
    await cli._run(_args())
    (callback,) = task.add_done_callback.call_args.args
    callback(task)
    assert MARKER not in capsys.readouterr().out
    assert fake_api.constructor.call_args.kwargs["client_session"].closed
    assert fake_api.httpx_clients[0].is_closed


@pytest.mark.anyio
async def test_signal_handler_restored_on_cancellation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancellation unwinds the standalone runner and restores SIGTERM handling."""
    loop = asyncio.get_running_loop()
    previous = signal.getsignal(signal.SIGTERM)
    install = MagicMock()
    remove = MagicMock()
    restore = MagicMock()
    monkeypatch.setattr(loop, "add_signal_handler", install)
    monkeypatch.setattr(loop, "remove_signal_handler", remove)
    monkeypatch.setattr(signal, "signal", restore)
    monkeypatch.setattr(cli, "main", AsyncMock(side_effect=asyncio.CancelledError()))
    with pytest.raises(asyncio.CancelledError):
        await cli._standalone_main()
    install.assert_called_once()
    assert install.call_args.args[0] == signal.SIGTERM
    remove.assert_called_once_with(signal.SIGTERM)
    if previous is not None:
        restore.assert_called_once_with(signal.SIGTERM, previous)
