"""User settings: defaults are privacy-safe (nothing enabled without an explicit click)."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .jsonio import read_json, write_json_atomic

IDLE_MIN_RANGE = (1, 60)
RETENTION_DAYS_RANGE = (7, 3650)
DEFAULT_IDLE_MIN = 3
DEFAULT_RETENTION_DAYS = 90

# Desktop-shell infrastructure is never real user activity. These are excluded by the
# tracker itself and are not user-facing ignore entries. Names are stored in canonical
# form: Windows shell hosts keep their .exe, macOS and Linux shell processes do not.
WINDOWS_SHELL_APPS: frozenset[str] = frozenset(
    {
        "applicationframehost.exe",
        "shellexperiencehost.exe",
        "startmenuexperiencehost.exe",
        "searchhost.exe",
        "searchapp.exe",
        "textinputhost.exe",
        "lockapp.exe",
    }
)
MACOS_SHELL_APPS: frozenset[str] = frozenset(
    {
        "controlcenter",
        "coreservicesuiagent",
        "dock",
        "loginwindow",
        "notificationcenter",
        "screencaptureui",
        "spotlight",
        "systemuiserver",
        "windowserver",
    }
)
LINUX_SHELL_APPS: frozenset[str] = frozenset(
    {
        "cinnamon",
        "gnome-shell",
        "i3lock",
        "kscreenlocker_greet",
        "kwin_wayland",
        "kwin_x11",
        "lxqt-panel",
        "mate-panel",
        "mutter",
        "plasmashell",
        "swaylock",
        "xfce4-panel",
        "xfdesktop",
        "xflock4",
        "xsecurelock",
    }
)
SYSTEM_IGNORED_APPS: frozenset[str] = WINDOWS_SHELL_APPS | MACOS_SHELL_APPS | LINUX_SHELL_APPS

# The user's own ignore list starts empty; every app is counted until one is ignored.
DEFAULT_IGNORED_APPS: tuple[str, ...] = ()


def clamp(value: int, bounds: tuple[int, int]) -> int:
    low, high = bounds
    return max(low, min(high, value))


def canonical_app_name(name: object) -> str:
    """Normalise an ignore-list entry to the platform's app identity.

    Basename only, lowercase, both path separators stripped. On Windows the .exe
    suffix is implied when missing (the platform the format was defined on); on macOS
    a bundle's .app suffix is dropped; on Linux the executable basename stands alone.
    """
    if not isinstance(name, str):
        return ""
    base = name.strip().replace("\\", "/").rsplit("/", 1)[-1].strip().lower()
    if not base:
        return ""
    if os.name == "nt":
        return base if "." in base else base + ".exe"
    if sys.platform == "darwin" and base.endswith(".app"):
        base = base[:-4].strip()
    return base


def _as_int(value: object, default: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return value


def _as_bool(value: object, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _as_str_list(value: object) -> list[str] | None:
    if not isinstance(value, list):
        return None
    out: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            continue
        canon = canonical_app_name(item)
        if canon and canon not in seen:
            seen.add(canon)
            out.append(canon)
    return out


@dataclass
class Settings:
    idle_min: int = DEFAULT_IDLE_MIN
    retention_days: int = DEFAULT_RETENTION_DAYS
    ignored_apps: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORED_APPS))
    start_with_windows: bool = False  # opt-in only; the OS startup entry is the source of truth
    close_to_tray: bool = True
    paused: bool = False

    def normalized(self) -> "Settings":
        ignored: list[str] = []
        seen: set[str] = set()
        for name in self.ignored_apps:
            canon = canonical_app_name(name)
            if canon and canon not in seen:
                seen.add(canon)
                ignored.append(canon)
        return Settings(
            idle_min=clamp(self.idle_min, IDLE_MIN_RANGE),
            retention_days=clamp(self.retention_days, RETENTION_DAYS_RANGE),
            ignored_apps=ignored,
            start_with_windows=bool(self.start_with_windows),
            close_to_tray=bool(self.close_to_tray),
            paused=bool(self.paused),
        )

    def to_json(self) -> dict:
        s = self.normalized()
        return {
            "version": 1,
            "idleMin": s.idle_min,
            "retentionDays": s.retention_days,
            "ignoredApps": s.ignored_apps,
            "startWithWindows": s.start_with_windows,
            "closeToTray": s.close_to_tray,
            "paused": s.paused,
        }

    @classmethod
    def from_json(cls, data: object) -> "Settings":
        if not isinstance(data, dict):
            return cls()
        ignored = _as_str_list(data.get("ignoredApps"))
        if ignored is not None:
            # Older builds stored shell infrastructure in the ignore list; drop those.
            ignored = [name for name in ignored if name not in SYSTEM_IGNORED_APPS]
        return cls(
            idle_min=_as_int(data.get("idleMin"), DEFAULT_IDLE_MIN),
            retention_days=_as_int(data.get("retentionDays"), DEFAULT_RETENTION_DAYS),
            ignored_apps=ignored if ignored is not None else list(DEFAULT_IGNORED_APPS),
            start_with_windows=_as_bool(data.get("startWithWindows"), False),
            close_to_tray=_as_bool(data.get("closeToTray"), True),
            paused=_as_bool(data.get("paused"), False),
        ).normalized()


def load_settings(base: Path) -> Settings:
    """Load settings.json; a missing or corrupt file yields defaults, never a crash."""
    return Settings.from_json(read_json(base / "settings.json"))


def save_settings(base: Path, settings: Settings) -> None:
    write_json_atomic(base / "settings.json", settings.to_json())
