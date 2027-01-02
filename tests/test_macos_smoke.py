"""Live macOS probe smoke tests (run on the macOS CI runners)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openscreentime import macos  # noqa: E402
from openscreentime.tracker import Probe  # noqa: E402


@unittest.skipUnless(sys.platform == "darwin", "macOS-only probes")
class MacProbeTests(unittest.TestCase):
    def test_probe_is_read_only_and_well_formed(self) -> None:
        sample = macos.probe()
        self.assertIsInstance(sample, Probe)
        self.assertGreaterEqual(sample.idle_secs, 0.0)
        self.assertTrue(sample.app is None or isinstance(sample.app, str))
        self.assertIsInstance(sample.is_self, bool)

    def test_objc_bridge_round_trip(self) -> None:
        self.assertIsNotNone(macos._cls("NSWorkspace"))
        text = macos._ns("Open Screen Time")
        self.assertIsNotNone(text)
        self.assertEqual(macos._nsstr(text), "Open Screen Time")

    def test_idle_seconds_is_non_negative(self) -> None:
        self.assertGreaterEqual(macos.idle_seconds(), 0.0)

    def test_detect_dark_returns_bool(self) -> None:
        self.assertIsInstance(macos.detect_dark(), bool)

    def test_own_process_names_includes_app_name(self) -> None:
        self.assertIn("OpenScreenTime", macos.own_process_names())

    def test_foreground_lookup_never_raises(self) -> None:
        name, pid = macos._frontmost()
        self.assertTrue(name is None or isinstance(name, str))
        self.assertIsInstance(pid, int)
        if name is not None:
            self.assertFalse(name.endswith(".app"))


if __name__ == "__main__":
    unittest.main()
