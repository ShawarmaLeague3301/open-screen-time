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
    Default: %LOCALAPPDATA%\\OpenScreenTime on Windows,
    ~/Library/Application Support/OpenScreenTime on macOS,
    $XDG_DATA_HOME/OpenScreenTime (or ~/.local/share/OpenScreenTime) on Linux.
    """
    override = os.environ.get(ENV_DATA_DIR, "").strip()
    if override:
        path = Path(override).expanduser()
    elif os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", "").strip()
        base = Path(local) if local else Path.home() / "AppData" / "Local"
        path = base / APP_DIR_NAME
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    else:
        xdg = os.environ.get("XDG_DATA_HOME", "").strip()
        base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
        path = base / APP_DIR_NAME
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
