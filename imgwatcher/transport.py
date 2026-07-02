"""Remote-host I/O: SCP upload + SSH-based existence and listing.

All shell-bound paths are passed through shlex.quote because ssh evaluates
its remote-command argument in a shell on the remote side.

Every ssh/scp call goes through ``_run``, which closes stdin, injects the
hardening options from config (BatchMode/ConnectTimeout/ServerAlive), and on
timeout kills the *whole* process tree — otherwise a child ssh.exe holding the
output pipe makes subprocess hang forever on Windows, which would freeze the
watcher thread until the user kills the program.
"""

from __future__ import annotations

import logging
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .config import (
    SCP_TIMEOUT_SECONDS,
    SSH_HARDENING_OPTS,
    SSH_TIMEOUT_SECONDS,
)

log = logging.getLogger(__name__)


def _kill_tree(proc: "subprocess.Popen") -> None:
    """Kill proc and all its descendants. On Windows a killed scp.exe can leave
    an ssh.exe grandchild holding the stdout pipe open, so a plain kill() isn't
    enough — taskkill /T takes the whole tree down."""
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
        except Exception:
            proc.kill()
    else:
        proc.kill()
    try:
        proc.wait(timeout=5)
    except Exception:
        pass


def _run(cmd: list[str], timeout: int) -> Optional[subprocess.CompletedProcess]:
    """Run cmd with stdin closed and a hard timeout. Returns the completed
    process, or None on timeout/spawn-error. On timeout the whole process tree
    is killed so we never hang waiting on a grandchild's pipe."""
    creationflags = (
        getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        if sys.platform == "win32"
        else 0
    )
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=creationflags,
        )
    except OSError as exc:
        log.debug("spawn failed for %s: %s", cmd[0], exc)
        return None
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        log.debug("%s timed out after %ss; killing process tree", cmd[0], timeout)
        _kill_tree(proc)
        return None
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)


@dataclass
class SCPTransport:
    host: str
    dest_dir: str
    dry_run: bool = False

    def _remote_target(self) -> str:
        return f"{self.host}:{self.dest_dir}"

    def upload(self, local_path: Path) -> bool:
        local_path = Path(local_path)
        if not local_path.exists():
            log.debug("upload: source missing: %s", local_path)
            return False

        target = self._remote_target()
        if self.dry_run:
            log.debug("dry-run upload: %s -> %s", local_path, target)
            return True

        start = time.monotonic()
        result = _run(
            ["scp", *SSH_HARDENING_OPTS, str(local_path), target], SCP_TIMEOUT_SECONDS
        )
        elapsed = time.monotonic() - start
        ok = result is not None and result.returncode == 0
        log.debug(
            "upload %s: %s in %.1fs", local_path.name, "ok" if ok else "fail", elapsed
        )
        if result is None:
            return False
        if result.returncode == 0:
            return True
        log.debug("scp non-zero (%s): %s", local_path.name, result.stderr.strip())
        return False

    def list_remote(self) -> set[str]:
        """List filenames under dest_dir. Empty set on any failure."""
        if self.dry_run:
            return set()
        remote_cmd = f"ls -1 -- {shlex.quote(self.dest_dir)} 2>/dev/null"
        result = _run(
            ["ssh", *SSH_HARDENING_OPTS, self.host, remote_cmd], SSH_TIMEOUT_SECONDS
        )
        if result is None or result.returncode != 0:
            return set()
        return {line for line in result.stdout.splitlines() if line}
