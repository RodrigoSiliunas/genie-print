"""Tests for CLI: arg parsing + dispatch."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from imgwatcher import cli

STATE_FILE = Path(".imgwatcher-wizard.json")


def test_missing_required_args(capsys):
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args([])


def test_sync_dispatches_to_sync_run(tmp_path: Path, mocker):
    sync_run = mocker.patch("imgwatcher.cli.sync.run")
    run_watchdog = mocker.patch("imgwatcher.cli.watcher.run_watchdog")
    run_polling = mocker.patch("imgwatcher.cli.watcher.run_polling")
    cli.main(
        [
            "--host",
            "h",
            "--dest",
            "/d",
            "--watch-dir",
            str(tmp_path),
            "--sync",
            "--dry-run",
        ]
    )
    sync_run.assert_called_once()
    run_watchdog.assert_not_called()
    run_polling.assert_not_called()


def test_watcher_mode_picks_watchdog_when_available(tmp_path: Path, mocker):
    sync_run = mocker.patch("imgwatcher.cli.sync.run")
    run_watchdog = mocker.patch("imgwatcher.cli.watcher.run_watchdog")
    run_polling = mocker.patch("imgwatcher.cli.watcher.run_polling")
    mocker.patch("imgwatcher.cli.watcher.WATCHDOG_AVAILABLE", True)
    cli.main(["--host", "h", "--dest", "/d", "--watch-dir", str(tmp_path), "--dry-run"])
    sync_run.assert_not_called()
    run_watchdog.assert_called_once()
    run_polling.assert_not_called()


def test_watcher_mode_falls_back_to_polling(tmp_path: Path, mocker):
    sync_run = mocker.patch("imgwatcher.cli.sync.run")
    run_watchdog = mocker.patch("imgwatcher.cli.watcher.run_watchdog")
    run_polling = mocker.patch("imgwatcher.cli.watcher.run_polling")
    mocker.patch("imgwatcher.cli.watcher.WATCHDOG_AVAILABLE", False)
    cli.main(["--host", "h", "--dest", "/d", "--watch-dir", str(tmp_path), "--dry-run"])
    run_polling.assert_called_once()
    run_watchdog.assert_not_called()


def test_creates_watch_dir_if_missing(tmp_path: Path, mocker):
    mocker.patch("imgwatcher.cli.sync.run")
    target = tmp_path / "new-images"
    assert not target.exists()
    cli.main(
        ["--host", "h", "--dest", "/d", "--watch-dir", str(target), "--sync", "--dry-run"]
    )
    assert target.exists()


def test_again_replays_saved_argv(tmp_path: Path, mocker):
    sync_run = mocker.patch("imgwatcher.cli.sync.run")
    transport_cls = mocker.patch("imgwatcher.cli.SCPTransport")
    mocker.patch("imgwatcher.cli.agents_md.ensure_uploaded")
    # First run seeds the snapshot; --again replays it verbatim (dry-run included).
    cli.main(
        ["--host", "h", "--dest", "/d", "--watch-dir", str(tmp_path), "--sync", "--dry-run"]
    )
    rc = cli.main(["--again"])
    assert rc == 0
    assert sync_run.call_count == 2
    assert transport_cls.call_args.kwargs == {"host": "h", "dest_dir": "/d", "dry_run": True}


def test_again_explicit_flags_override_saved(tmp_path: Path, mocker):
    mocker.patch("imgwatcher.cli.sync.run")
    transport_cls = mocker.patch("imgwatcher.cli.SCPTransport")
    mocker.patch("imgwatcher.cli.agents_md.ensure_uploaded")
    STATE_FILE.write_text(
        json.dumps(
            {
                "last_run": [
                    "--host", "a",
                    "--dest", "/d",
                    "--watch-dir", str(tmp_path),
                    "--sync",
                    "--dry-run",
                ]
            }
        ),
        encoding="utf-8",
    )
    rc = cli.main(["--again", "--host", "b"])
    assert rc == 0
    assert transport_cls.call_args.kwargs == {"host": "b", "dest_dir": "/d", "dry_run": True}


def test_again_without_saved_state_errors(tmp_path: Path, mocker):
    sync_run = mocker.patch("imgwatcher.cli.sync.run")
    run_watchdog = mocker.patch("imgwatcher.cli.watcher.run_watchdog")
    run_polling = mocker.patch("imgwatcher.cli.watcher.run_polling")
    rc = cli.main(["--again"])
    assert rc == 2
    sync_run.assert_not_called()
    run_watchdog.assert_not_called()
    run_polling.assert_not_called()


def test_again_with_corrupt_state_errors(tmp_path: Path, mocker):
    mocker.patch("imgwatcher.cli.sync.run")
    STATE_FILE.write_text("not json{", encoding="utf-8")
    assert cli.main(["--again"]) == 2
    # Wrong shape (old/future schema) is treated the same as absent.
    STATE_FILE.write_text(json.dumps({"last_run": {"foo": 1}}), encoding="utf-8")
    assert cli.main(["--again"]) == 2


def test_run_saves_last_run_snapshot(tmp_path: Path, mocker):
    mocker.patch("imgwatcher.cli.sync.run")
    STATE_FILE.write_text(
        json.dumps({"host": "wizard-host", "mode": 2}), encoding="utf-8"
    )
    cli.main(
        ["--host", "h", "--dest", "/d", "--watch-dir", str(tmp_path), "--sync", "--dry-run"]
    )
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    assert state["last_run"] == [
        "--host", "h",
        "--dest", "/d",
        "--watch-dir", str(tmp_path),
        "--sync",
        "--dry-run",
    ]
    # Wizard's own keys survive the snapshot write.
    assert state["host"] == "wizard-host"
    assert state["mode"] == 2


def test_saved_last_run_never_contains_again_nor_banner(tmp_path: Path, mocker):
    mocker.patch("imgwatcher.cli.sync.run")
    STATE_FILE.write_text(
        json.dumps(
            {
                "last_run": [
                    "--host", "h",
                    "--dest", "/d",
                    "--watch-dir", str(tmp_path),
                    "--sync",
                    "--dry-run",
                ]
            }
        ),
        encoding="utf-8",
    )
    cli.main(["--again", "--verbose", "--no-banner"])
    saved = json.loads(STATE_FILE.read_text(encoding="utf-8"))["last_run"]
    assert "--again" not in saved
    assert "--no-banner" not in saved
    assert "--verbose" in saved
    assert saved.count("--host") == 1  # canonical snapshot: no growth on repeated --again
