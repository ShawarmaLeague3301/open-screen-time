"""Filesystem locations. Everything the app stores lives under one directory the user owns."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "OpenScreenTime"
ENV_DATA_DIR = "OPEN_SCREEN_TIME_DATA_DIR"


def data_dir() -> Path:
    """Return the data directory, creating it if needed.

    Override with OPEN_SCREEN_TIME_DATA_DIR (portable mode / tests).
    Default: %LOCALAPPDATA%\\OpenScreenTime on Windows, ~/.openscreentime elsewhere.
    """
    override = os.environ.get(ENV_DATA_DIR, "").strip()
    if override:
        path = Path(override)
    elif os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        path = Path(os.environ["LOCALAPPDATA"]) / APP_DIR_NAME
    else:
        path = Path.home() / ".openscreentime"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_path(name: str) -> Path:
    """Locate a bundled asset (e.g. icon.ico) in source runs and in PyInstaller builds."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "assets" / name
        if candidate.exists():
            return candidate
    for base in (Path(__file__).resolve().parent, Path(__file__).resolve().parents[2]):
        candidate = base / "assets" / name
        if candidate.exists():
            return candidate
    return Path(__file__).resolve().parents[2] / "assets" / name
