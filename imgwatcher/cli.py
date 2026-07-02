"""CLI entry point: parse args, configure logging, dispatch to watcher or sync."""

from __future__ import annotations

import argparse
import logging
import sys
import threading
from pathlib import Path
from typing import Optional, Sequence

from . import agents_md, clipboard_watcher, display, logging_setup, sync, watcher, wizard
from .config import DEFAULT_WATCH_DIR
from .processor import ImageProcessor
from .transport import SCPTransport

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Worker para monitorar e sincronizar imagens via SCP",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemplos:
  python image_watcher.py --host myserver --dest /remote/path/screenshots
  python image_watcher.py --host myserver --dest /remote/path --sync
  python image_watcher.py --host myserver --dest /remote/path --dry-run
  python image_watcher.py --again
        """,
    )
    parser.add_argument("--host", required=True, help="Host SSH (alias em ~/.ssh/config)")
    parser.add_argument("--dest", required=True, help="Caminho de destino no remoto")
    parser.add_argument(
        "--watch-dir",
        default=DEFAULT_WATCH_DIR,
        help=f"Pasta local (padrao: {DEFAULT_WATCH_DIR})",
    )
    parser.add_argument("--sync", action="store_true", help="Envia tudo e sai")
    parser.add_argument("--dry-run", action="store_true", help="Nao executa SCP/SSH")
    parser.add_argument("--verbose", action="store_true", help="Log em nivel DEBUG")
    parser.add_argument("--no-color", action="store_true", help="Desliga cores ANSI")
    parser.add_argument("--no-banner", action="store_true", help="Nao imprime o banner")
    parser.add_argument(
        "--no-clipboard",
        action="store_true",
        help="Nao copia o caminho remoto pro clipboard ao terminar o upload",
    )
    parser.add_argument(
        "--clipboard",
        action="store_true",
        help="Tambem monitora o clipboard do SO (Win+Shift+S, snipping tool, etc.)",
    )
    parser.add_argument(
        "--no-agents-md",
        action="store_true",
        help="Nao envia o AGENTS.md de contexto pra pasta remota",
    )
    parser.add_argument(
        "--again",
        action="store_true",
        help="Repete a ultima execucao (flags explicitas sobrescrevem as salvas)",
    )
    return parser


# store_true flags worth replaying via --again. --no-banner stays out (wizard
# artifact, not a user choice) and --again itself never recurses into the state.
_SNAPSHOT_FLAGS = [
    ("sync", "--sync"),
    ("dry_run", "--dry-run"),
    ("clipboard", "--clipboard"),
    ("verbose", "--verbose"),
    ("no_color", "--no-color"),
    ("no_clipboard", "--no-clipboard"),
    ("no_agents_md", "--no-agents-md"),
]


def _snapshot_argv(args: argparse.Namespace) -> list[str]:
    """Canonical argv for the state file (rebuilding beats saving the raw argv,
    which would grow on every `--again --host x` merge)."""
    argv = ["--host", args.host, "--dest", args.dest, "--watch-dir", args.watch_dir]
    for attr, flag in _SNAPSHOT_FLAGS:
        if getattr(args, attr):
            argv.append(flag)
    return argv


def main(argv: Optional[Sequence[str]] = None) -> int:
    # Early call so emoji/accents printed before parse (wizard, --again errors)
    # survive cp1252 consoles; re-run below once --verbose is known.
    logging_setup.configure()

    actual_argv = list(sys.argv[1:] if argv is None else argv)
    if not actual_argv:
        wizard_argv = wizard.run_wizard()
        if wizard_argv is None:
            return 0
        actual_argv = wizard_argv

    if "--again" in actual_argv:
        saved = wizard.load_last_run()
        if saved is None:
            display.set_color(display.detect_color())
            display.error("Nenhuma execução anterior encontrada.")
            display.info("Rode sem argumentos para abrir o assistente, ou passe --host e --dest.")
            return 2
        # Saved argv first, explicit flags last: argparse is last-wins, so
        # anything the user typed overrides the snapshot.
        actual_argv = saved + actual_argv

    args = build_parser().parse_args(actual_argv)
    wizard.save_last_run(_snapshot_argv(args))
    logging_setup.configure(verbose=args.verbose)
    display.disable_quickedit()  # otherwise a click in the window freezes everything

    display.set_color(False if args.no_color else display.detect_color())
    display.set_clipboard(not args.no_clipboard)

    watch_dir = Path(args.watch_dir)
    if not watch_dir.exists():
        watch_dir.mkdir(parents=True, exist_ok=True)
    logging_setup.add_file_log(watch_dir)

    if not args.no_banner:
        display.banner()
    mode_label = "Sync (one-shot)" if args.sync else (
        "Watcher (watchdog)" if watcher.WATCHDOG_AVAILABLE else "Watcher (polling)"
    )
    clipboard_active = args.clipboard and not args.sync
    if clipboard_active:
        mode_label += " + Clipboard"
    if args.again:
        display.info("🔁  Repetindo última execução")
    display.startup(
        local_dir=str(watch_dir.resolve()),
        host=args.host,
        dest_dir=args.dest,
        mode=mode_label,
        dry_run=args.dry_run,
    )

    transport = SCPTransport(host=args.host, dest_dir=args.dest, dry_run=args.dry_run)

    if not args.no_agents_md:
        agents_md.ensure_uploaded(transport)

    if args.sync:
        sync.run(watch_dir, transport)
        return 0

    processor = ImageProcessor(watch_dir, transport)

    clipboard_stop: Optional[threading.Event] = None
    clipboard_thread: Optional[threading.Thread] = None
    if clipboard_active:
        display.clipboard_mode_active()
        clipboard_stop = threading.Event()
        clipboard_thread = threading.Thread(
            target=clipboard_watcher.run,
            args=(watch_dir, clipboard_stop),
            daemon=True,
        )
        clipboard_thread.start()

    try:
        if watcher.WATCHDOG_AVAILABLE:
            watcher.run_watchdog(processor)
        else:
            display.warning(
                "Biblioteca watchdog ausente; usando polling. Instale com: pip install watchdog"
            )
            watcher.run_polling(processor)
    finally:
        if clipboard_stop is not None:
            clipboard_stop.set()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
