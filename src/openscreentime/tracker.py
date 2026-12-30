"""Foreground-time accumulator. Pure logic: the OS is reached only through the injected probe."""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .settings import IDLE_MIN_RANGE, SYSTEM_IGNORED_APPS, Settings, canonical_app_name, clamp
from .store import History

# A single tick can never credit more than this, so sleep/hibernate gaps are not counted.
MAX_TICK_SECS = 60.0


@dataclass(frozen=True)
class Probe:
    app: str | None  # executable basename of the foreground window, e.g. "Code.exe"
    idle_secs: float  # seconds since the last keyboard or mouse input
    is_self: bool = False  # the foreground window belongs to this process


class Tracker:
    def __init__(
        self,
        history: History,
        settings: Settings,
        probe: Callable[[], Probe],
        *,
        now_fn: Callable[[], datetime] = datetime.now,
        mono_fn: Callable[[], float] = time.monotonic,
        own_apps: tuple[str, ...] = ("OpenScreenTime.exe",),
    ):
        self.history = history
        self.settings = settings
        self._probe = probe
        self._now = now_fn
        self._mono = mono_fn
        self._own = {canonical_app_name(name) for name in own_apps if canonical_app_name(name)}
        self._last_tick: float | None = None

    def tick(self) -> str | None:
        """Credit the elapsed time to the foreground app. Returns the credited app, if any."""
        mono = self._mono()
        if self._last_tick is None:
            elapsed = 0.0
        else:
            elapsed = min(max(mono - self._last_tick, 0.0), MAX_TICK_SECS)
        self._last_tick = mono
        if self.settings.paused or elapsed <= 0:
            return None

        sample = self._probe()
        if sample.is_self:
            return None
        app = (sample.app or "").strip()
        if not app:
            return None
        idle_limit = clamp(self.settings.idle_min, IDLE_MIN_RANGE) * 60.0
        if sample.idle_secs >= idle_limit:
            return None
        if self._is_ignored(canonical_app_name(app)):
            return None

        now = self._now()
        record = self.history.day(now.date())
        record.add(app, elapsed, now.hour)
        self.history.touch()
        return app

    def _is_ignored(self, canonical: str) -> bool:
        if canonical in self._own or canonical in SYSTEM_IGNORED_APPS:
            return True
        return any(canonical_app_name(entry) == canonical for entry in self.settings.ignored_apps)

    def reset_clock(self) -> None:
        """Forget the last tick so the next tick credits nothing (after pause/resume or sleep)."""
        self._last_tick = None
