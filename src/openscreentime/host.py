"""Platform dispatch: one read-only surface over the Windows, macOS and Linux probes."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from .tracker import Probe

IS_WINDOWS = os.name == "nt"
IS_MACOS = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

PLATFORM_NAME = (
    "Windows" if IS_WINDOWS else "macOS" if IS_MACOS else "Linux" if IS_LINUX else "this system"
)
SUPPORTED = IS_WINDOWS or IS_MACOS or IS_LINUX

if IS_WINDOWS:
    from . import win32 as _backend
elif IS_MACOS:
    from . import macos as _backend
elif IS_LINUX:
    from . import linux as _backend
else:
    _backend = None


def probe() -> Probe:
    """Sample the foreground app and idle time for one tick."""
    if _backend is None:
        return Probe(app=None, idle_secs=0.0)
    return _backend.probe()


def own_process_names() -> tuple[str, ...]:
    """Names that are this tracker itself (never counted as user activity)."""
    if _backend is None:
        return ("OpenScreenTime",)
    return _backend.own_process_names()


def detect_dark() -> bool:
    """True when the system app theme is dark."""
    if _backend is None:
        return False
    return _backend.detect_dark()


def open_folder(path: Path) -> None:
    """Show the data folder in the desktop's file manager; raises OSError on failure."""
    if _backend is None:
        raise OSError(f"opening folders is not supported on {PLATFORM_NAME.lower()}")
    _backend.open_folder(path)
