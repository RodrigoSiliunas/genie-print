"""Logging that does not raise UnicodeEncodeError on cp1252 Windows terminals."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys

log = logging.getLogger(__name__)


def configure(verbose: bool = False) -> None:
    """Set up root logger and make stderr tolerant of non-encodable chars.

    On cp1252 Windows consoles, printing Portuguese accents would otherwise
    raise UnicodeEncodeError. We switch the stream's error handler to
    'replace' instead of swapping the stream itself, so pytest's capture and
    other wrappers continue to work.

    The root logger runs at DEBUG so a later file handler (see add_file_log)
    can capture full diagnostics; the console handler stays at INFO (DEBUG with
    --verbose) so the pretty display isn't cluttered.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                try:
                    reconfigure(errors="replace")
                except (ValueError, OSError):
                    pass

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler.setLevel(logging.DEBUG if verbose else logging.INFO)

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)


def add_file_log(log_dir) -> None:
    """Add an always-on rotating DEBUG log file under log_dir. Captures upload
    timing and ssh/scp failures (which are DEBUG, invisible on the console) so a
    future stall is diagnosable even when the console output is blocked."""
    try:
        log_path = Path(log_dir) / ".genie-print.log"
        fh = RotatingFileHandler(
            log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        fh.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        fh.setLevel(logging.DEBUG)
        logging.getLogger().addHandler(fh)
    except OSError as exc:  # read-only dir, bad path — diagnostics are best-effort
        log.debug("could not open log file in %s: %s", log_dir, exc)
