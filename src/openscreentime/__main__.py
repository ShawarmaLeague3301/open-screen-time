"""Entry point: python -m openscreentime [--minimized] [--data-dir PATH]."""
from __future__ import annotations

import argparse
import io
import os
import sys
from pathlib import Path

from . import APP_NAME, __version__
from .paths import ENV_DATA_DIR, data_dir
from .single_instance import InstanceGuard


def _ensure_stdio() -> None:
    """Windowed builds have no console; give argparse a stream so --help/--version never crash."""
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()


def main(argv: list[str] | None = None) -> int:
    _ensure_stdio()
    parser = argparse.ArgumentParser(
        prog="open-screen-time",
        description=f"{APP_NAME} — privacy-first, offline screen time tracker",
    )
    parser.add_argument("--minimized", action="store_true", help="start hidden in the tray when one is available")
    parser.add_argument("--data-dir", metavar="PATH", help="store data in PATH instead of the default location")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    args = parser.parse_args(argv)

    if args.data_dir:
        os.environ[ENV_DATA_DIR] = str(Path(args.data_dir).expanduser())

    guard = InstanceGuard(data_dir())
    if not guard.acquire():
        return 0
    try:
        from .ui import run_ui

        return run_ui(data_dir(), start_minimized=bool(args.minimized))
    finally:
        guard.release()


if __name__ == "__main__":
    raise SystemExit(main())
