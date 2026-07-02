"""Tests for SCPTransport: command shape, shell quoting, error paths, and the
_run helper's stdin-close + timeout tree-kill behavior."""

from __future__ import annotations

import shlex
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from imgwatcher import transport
from imgwatcher.config import SCP_TIMEOUT_SECONDS
from imgwatcher.transport import SCPTransport


def _ok(stdout: str = "", stderr: str = "", returncode: int = 0) -> SimpleNamespace:
    return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)


# --- method-level tests: mock the _run helper -----------------------------


def test_upload_calls_scp_with_hardening_and_target(tmp_path: Path, mocker):
    src = tmp_path / "Image #1.png"
    src.write_bytes(b"x")
    run = mocker.patch("imgwatcher.transport._run", return_value=_ok())
    t = SCPTransport(host="myhost", dest_dir="/tmp/foo")
    assert t.upload(src) is True
    cmd, timeout = run.call_args[0]
    assert cmd[0] == "scp"
    assert "-o" in cmd and "BatchMode=yes" in cmd
    assert "ConnectTimeout=10" in cmd
    assert cmd[-2:] == [str(src), "myhost:/tmp/foo"]
    assert timeout == SCP_TIMEOUT_SECONDS


def test_upload_dry_run_does_not_run(tmp_path: Path, mocker):
    src = tmp_path / "a.png"
    src.write_bytes(b"x")
    run = mocker.patch("imgwatcher.transport._run")
    t = SCPTransport(host="h", dest_dir="/d", dry_run=True)
    assert t.upload(src) is True
    run.assert_not_called()


def test_upload_returns_false_on_nonzero(tmp_path, mocker):
    src = tmp_path / "a.png"
    src.write_bytes(b"x")
    mocker.patch("imgwatcher.transport._run", return_value=_ok(returncode=1, stderr="boom"))
    assert SCPTransport(host="h", dest_dir="/d").upload(src) is False


def test_upload_returns_false_on_timeout(tmp_path, mocker):
    """_run swallows TimeoutExpired and returns None — upload must report False."""
    src = tmp_path / "a.png"
    src.write_bytes(b"x")
    mocker.patch("imgwatcher.transport._run", return_value=None)
    assert SCPTransport(host="h", dest_dir="/d").upload(src) is False


def test_upload_missing_local_file_returns_false(tmp_path, mocker):
    run = mocker.patch("imgwatcher.transport._run")
    assert SCPTransport(host="h", dest_dir="/d").upload(tmp_path / "ghost.png") is False
    run.assert_not_called()


def test_list_remote_parses_ls_output(mocker):
    mocker.patch(
        "imgwatcher.transport._run", return_value=_ok(stdout="a.png\nb.png\n\nc.jpg\n")
    )
    t = SCPTransport(host="h", dest_dir="/d")
    assert t.list_remote() == {"a.png", "b.png", "c.jpg"}


def test_list_remote_quotes_dir(mocker):
    run = mocker.patch("imgwatcher.transport._run", return_value=_ok(stdout=""))
    t = SCPTransport(host="h", dest_dir="/tmp/d; ls /")
    t.list_remote()
    remote_cmd = run.call_args[0][0][-1]
    assert shlex.quote("/tmp/d; ls /") in remote_cmd


def test_list_remote_empty_on_failure(mocker):
    mocker.patch("imgwatcher.transport._run", return_value=_ok(returncode=2))
    assert SCPTransport(host="h", dest_dir="/d").list_remote() == set()


def test_list_remote_empty_on_timeout(mocker):
    mocker.patch("imgwatcher.transport._run", return_value=None)
    assert SCPTransport(host="h", dest_dir="/d").list_remote() == set()


def test_list_remote_empty_on_dry_run(mocker):
    run = mocker.patch("imgwatcher.transport._run")
    assert SCPTransport(host="h", dest_dir="/d", dry_run=True).list_remote() == set()
    run.assert_not_called()


# --- _run helper tests: mock Popen ----------------------------------------


def test_run_closes_stdin_and_returns_result(mocker):
    captured = {}

    class FakePopen:
        def __init__(self, cmd, **kwargs):
            captured["kwargs"] = kwargs
            self.pid = 1234
            self.returncode = 0

        def communicate(self, timeout=None):
            captured["timeout"] = timeout
            return ("out", "err")

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    mocker.patch("imgwatcher.transport.subprocess.Popen", FakePopen)
    res = transport._run(["ssh", "h", "echo"], timeout=7)
    assert captured["kwargs"]["stdin"] is subprocess.DEVNULL
    assert captured["timeout"] == 7
    assert res.returncode == 0
    assert res.stdout == "out"


def test_run_kills_tree_on_timeout(mocker):
    class TimeoutPopen:
        def __init__(self, cmd, **kwargs):
            self.pid = 999
            self.returncode = None

        def communicate(self, timeout=None):
            raise subprocess.TimeoutExpired(cmd="scp", timeout=timeout)

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    mocker.patch("imgwatcher.transport.subprocess.Popen", TimeoutPopen)
    mocker.patch("imgwatcher.transport.sys.platform", "win32")
    runner = mocker.patch("imgwatcher.transport.subprocess.run")
    assert transport._run(["scp", "a", "b"], timeout=1) is None
    assert runner.call_args[0][0][:4] == ["taskkill", "/F", "/T", "/PID"]


def test_run_returns_none_on_spawn_error(mocker):
    mocker.patch(
        "imgwatcher.transport.subprocess.Popen", side_effect=OSError("no scp")
    )
    assert transport._run(["scp", "a", "b"], timeout=1) is None
