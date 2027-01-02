from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openscreentime.settings import Settings  # noqa: E402
from openscreentime.store import History  # noqa: E402
from openscreentime.tracker import Probe, Tracker  # noqa: E402


class FakeClock:
    def __init__(self, start: datetime, mono: float = 1000.0) -> None:
        self.now = start
        self.mono = mono

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)
        self.mono += seconds


class FakeProbe:
    def __init__(self, app: str | None = "Code.exe") -> None:
        self.app = app
        self.idle = 0.0
        self.is_self = False

    def __call__(self) -> Probe:
        return Probe(app=self.app, idle_secs=self.idle, is_self=self.is_self)


class TrackerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.clock = FakeClock(datetime(2026, 12, 30, 10, 0, 0))
        self.settings = Settings()
        self.history = History(self.base, retention_days=90)
        self.probe = FakeProbe()
        self.tracker = Tracker(
            self.history,
            self.settings,
            self.probe,
            now_fn=lambda: self.clock.now,
            mono_fn=lambda: self.clock.mono,
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def tick_after(self, seconds: float) -> str | None:
        self.clock.advance(seconds)
        return self.tracker.tick()

    def test_first_tick_credits_nothing(self) -> None:
        self.assertIsNone(self.tracker.tick())
        record = self.history.active_record()
        self.assertIsNone(record)

    def test_credits_elapsed_time_to_foreground_app(self) -> None:
        self.tracker.tick()
        self.assertEqual(self.tick_after(2.0), "Code.exe")
        self.assertEqual(self.tick_after(3.0), "Code.exe")
        record = self.history.active_record()
        assert record is not None
        self.assertAlmostEqual(record.total_secs, 5.0)
        self.assertAlmostEqual(record.apps["Code.exe"], 5.0)
        self.assertAlmostEqual(record.hours[10], 5.0)

    def test_switching_apps_attributes_each_tick(self) -> None:
        self.tracker.tick()
        self.tick_after(4.0)
        self.probe.app = "chrome.exe"
        self.tick_after(6.0)
        record = self.history.active_record()
        assert record is not None
        self.assertAlmostEqual(record.apps["Code.exe"], 4.0)
        self.assertAlmostEqual(record.apps["chrome.exe"], 6.0)

    def test_long_gap_is_clamped_to_sixty_seconds(self) -> None:
        self.tracker.tick()
        self.tick_after(3600.0)  # e.g. the machine slept
        record = self.history.active_record()
        assert record is not None
        self.assertAlmostEqual(record.total_secs, 60.0)

    def test_idle_threshold_skips_credit(self) -> None:
        self.tracker.tick()
        self.probe.idle = 179.0  # 3-minute limit -> 180 s
        self.assertEqual(self.tick_after(5.0), "Code.exe")
        self.probe.idle = 180.0
        self.assertIsNone(self.tick_after(5.0))
        record = self.history.active_record()
        assert record is not None
        self.assertAlmostEqual(record.total_secs, 5.0)

    def test_idle_threshold_follows_setting(self) -> None:
        self.settings.idle_min = 1
        self.tracker.tick()
        self.probe.idle = 60.0
        self.assertIsNone(self.tick_after(5.0))

    def test_ignored_apps_are_skipped_case_insensitively(self) -> None:
        ignored = "slack.exe" if os.name == "nt" else "slack"
        upper = "Slack.EXE" if os.name == "nt" else "Slack"
        self.settings.ignored_apps = [ignored]
        self.probe.app = upper
        self.tracker.tick()
        self.assertIsNone(self.tick_after(5.0))
        self.probe.app = ignored
        self.assertIsNone(self.tick_after(5.0))
        self.probe.app = "Code.exe"
        self.assertEqual(self.tick_after(5.0), "Code.exe")

    def test_default_shell_hosts_and_self_are_skipped(self) -> None:
        self.tracker.tick()
        for name in ("ApplicationFrameHost.exe", "SearchHost.exe", "OpenScreenTime.exe"):
            self.probe.app = name
            self.assertIsNone(self.tick_after(5.0), name)
        self.probe.app = "Code.exe"
        self.probe.is_self = True
        self.assertIsNone(self.tick_after(5.0))
        self.probe.is_self = False
        self.assertIsNone(self.tracker.tick())

    def test_missing_app_name_credits_nothing(self) -> None:
        self.tracker.tick()
        self.probe.app = None
        self.assertIsNone(self.tick_after(5.0))
        self.probe.app = "   "
        self.assertIsNone(self.tick_after(5.0))

    def test_paused_tracking_credits_nothing_and_resume_does_not_backfill(self) -> None:
        self.tracker.tick()
        self.tick_after(5.0)
        self.settings.paused = True
        self.assertIsNone(self.tick_after(10.0))
        self.assertIsNone(self.tick_after(10.0))
        self.settings.paused = False
        self.tracker.reset_clock()  # what toggle_pause does
        self.assertIsNone(self.tracker.tick())  # baseline only
        self.assertEqual(self.tick_after(2.0), "Code.exe")
        record = self.history.active_record()
        assert record is not None
        self.assertAlmostEqual(record.total_secs, 7.0)

    def test_day_rollover_writes_to_new_day(self) -> None:
        self.clock.now = datetime(2026, 12, 30, 23, 59, 50)
        self.tracker.tick()
        self.tick_after(5.0)  # 23:59:55 -> day 1
        self.tick_after(10.0)  # 00:00:05 -> day 2
        self.history.flush()
        d1 = self.history.load_day("2026-12-30")
        d2 = self.history.load_day("2026-12-31")
        assert d1 is not None and d2 is not None
        self.assertAlmostEqual(d1.total_secs, 5.0)
        self.assertAlmostEqual(d2.total_secs, 10.0)
        self.assertAlmostEqual(d2.hours[0], 10.0)

    def test_negative_monotonic_delta_credits_nothing(self) -> None:
        self.tracker.tick()
        self.clock.mono -= 3.0
        self.assertIsNone(self.tracker.tick())


if __name__ == "__main__":
    unittest.main()
