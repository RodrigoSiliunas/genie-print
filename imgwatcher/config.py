"""Static configuration: extensions, naming pattern, default folder."""

import re

IMAGE_EXTENSIONS = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tiff", ".svg"}
)

NAME_PATTERN = re.compile(r"Image #(\d+)")
NAME_TEMPLATE = "Image #{n}{ext}"

DEFAULT_WATCH_DIR = "Images"

SCP_TIMEOUT_SECONDS = 30
SSH_TIMEOUT_SECONDS = 10
SSH_CONNECT_TIMEOUT_S = 10

# Options injected into every ssh/scp argv so a flaky/unreachable host fails
# FAST instead of hanging the watcher thread:
#   BatchMode=yes        never prompt — fail instead of waiting on stdin for a password
#   ConnectTimeout       bound the TCP connect to an unreachable host
#   ServerAlive*         drop a connection that dies mid-transfer (~10s) instead of
#                        hanging on TCP retransmits
SSH_HARDENING_OPTS = [
    "-o", "BatchMode=yes",
    "-o", f"ConnectTimeout={SSH_CONNECT_TIMEOUT_S}",
    "-o", "ServerAliveInterval=5",
    "-o", "ServerAliveCountMax=2",
]

STABILITY_POLL_INTERVAL_S = 0.25
STABILITY_MAX_WAIT_S = 5.0

POLLING_INTERVAL_S = 2.0
