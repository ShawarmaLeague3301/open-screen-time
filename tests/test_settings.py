from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openscreentime.settings import (  # noqa: E402
    DEFAULT_IDLE_MIN,
    DEFAULT_IGNORED_APPS,
    DEFAULT_RETENTION_DAYS,
    SYSTEM_IGNORED_APPS,
    Settings,
    canonical_app_name,
    load_settings,
    save_settings,
)

WINDOWS = os.name == "nt"
MACOS = sys.platform == "darwin"


class SettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_privacy_safe_defaults(self) -> None:
        s = Settings()
        self.assertFalse(s.start_with_windows)
        self.assertFalse(s.paused)
        self.assertTrue(s.close_to_tray)
        self.assertEqual(s.idle_min, DEFAULT_IDLE_MIN)
        self.assertEqual(s.retention_days, DEFAULT_RETENTION_DAYS)
        self.assertEqual(s.ignored_apps, list(DEFAULT_IGNORED_APPS))
        self.assertEqual(s.ignored_apps, [])

    def test_legacy_system_entries_are_dropped_from_ignore_list(self) -> None:
        (self.base / "settings.json").write_text(
            json.dumps({"ignoredApps": ["SearchHost.exe", "slack.exe", "lockapp.exe"]}),
            encoding="utf-8",
        )
        loaded = load_settings(self.base)
        self.assertEqual(loaded.ignored_apps, ["slack.exe"])
        self.assertIn("searchhost.exe", SYSTEM_IGNORED_APPS)

    def test_missing_file_yields_defaults(self) -> None:
        self.assertEqual(load_settings(self.base), Settings())

    def test_corrupt_file_yields_defaults(self) -> None:
        (self.base / "settings.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(load_settings(self.base), Settings())
        (self.base / "settings.json").write_text("[1, 2, 3]", encoding="utf-8")
        self.assertEqual(load_settings(self.base), Settings())

    def test_save_and_load_roundtrip(self) -> None:
        s = Settings(idle_min=5, retention_days=30, ignored_apps=["slack.exe"], start_with_windows=True, close_to_tray=False, paused=True)
        save_settings(self.base, s)
        raw = json.loads((self.base / "settings.json").read_text(encoding="utf-8"))
        self.assertFalse(raw["startWithWindows"] is True and "start_with_windows" in raw)
        loaded = load_settings(self.base)
        self.assertEqual(loaded.idle_min, 5)
        self.assertEqual(loaded.retention_days, 30)
        self.assertEqual(loaded.ignored_apps, ["slack.exe"])
        self.assertTrue(loaded.start_with_windows)
        self.assertFalse(loaded.close_to_tray)
        self.assertTrue(loaded.paused)

    def test_values_are_clamped(self) -> None:
        s = Settings(idle_min=0, retention_days=1).normalized()
        self.assertEqual(s.idle_min, 1)
        self.assertEqual(s.retention_days, 7)
        s = Settings(idle_min=999, retention_days=99999).normalized()
        self.assertEqual(s.idle_min, 60)
        self.assertEqual(s.retention_days, 3650)

    def test_wrong_types_fall_back_per_field(self) -> None:
        (self.base / "settings.json").write_text(
            json.dumps({"idleMin": "ten", "retentionDays": True, "ignoredApps": "x", "paused": "yes", "closeToTray": 0}),
            encoding="utf-8",
        )
        loaded = load_settings(self.base)
        self.assertEqual(loaded.idle_min, DEFAULT_IDLE_MIN)
        self.assertEqual(loaded.retention_days, DEFAULT_RETENTION_DAYS)
        self.assertEqual(loaded.ignored_apps, list(DEFAULT_IGNORED_APPS))
        self.assertFalse(loaded.paused)
        self.assertTrue(loaded.close_to_tray)

    def test_canonical_app_name(self) -> None:
        self.assertEqual(canonical_app_name("Chrome"), "chrome.exe" if WINDOWS else "chrome")
        self.assertEqual(canonical_app_name(r"C:\Program Files\App\Tool.EXE"), "tool.exe")
        self.assertEqual(canonical_app_name("/usr/bin/Slack"), "slack.exe" if WINDOWS else "slack")
        self.assertEqual(canonical_app_name("/Applications/Notes.app"), "notes" if MACOS else "notes.app")
        self.assertEqual(canonical_app_name("  Slack.exe  "), "slack.exe")
        self.assertEqual(canonical_app_name(""), "")
        self.assertEqual(canonical_app_name("   "), "")

    def test_ignored_apps_are_deduplicated_and_canonicalised(self) -> None:
        s = Settings(ignored_apps=["Slack", "slack.exe", "  ", "Teams.EXE", 42]).normalized()  # type: ignore[list-item]
        if WINDOWS:
            self.assertEqual(s.ignored_apps, ["slack.exe", "teams.exe"])
        else:
            self.assertEqual(s.ignored_apps, ["slack", "slack.exe", "teams.exe"])

    def test_system_ignored_covers_every_desktop_shell(self) -> None:
        for name in ("applicationframehost.exe", "searchhost.exe", "windowserver", "dock", "gnome-shell", "plasmashell"):
            self.assertIn(name, SYSTEM_IGNORED_APPS)


if __name__ == "__main__":
    unittest.main()
