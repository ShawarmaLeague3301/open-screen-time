from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openscreentime import autostart, win32  # noqa: E402
from openscreentime.tracker import Probe  # noqa: E402


class AutostartTests(unittest.TestCase):
    def test_launch_command_is_quoted_and_minimized(self) -> None:
        command = autostart.launch_command()
        self.assertIn("--minimized", command)
        self.assertTrue(command.startswith('"'))

    def test_value_name_is_not_generic(self) -> None:
        self.assertEqual(autostart.VALUE_NAME, "OpenScreenTime")


@unittest.skipUnless(os.name == "nt", "Windows-only read-only probes")
class Win32ProbeTests(unittest.TestCase):
    def test_probe_is_read_only_and_well_formed(self) -> None:
        sample = win32.probe()
        self.assertIsInstance(sample, Probe)
        self.assertGreaterEqual(sample.idle_secs, 0.0)
        self.assertTrue(sample.app is None or isinstance(sample.app, str))

    def test_idle_seconds_is_non_negative(self) -> None:
        self.assertGreaterEqual(win32.idle_seconds(), 0.0)

    def test_own_process_names_includes_frozen_name(self) -> None:
        self.assertIn("OpenScreenTime.exe", win32.own_process_names())


if __name__ == "__main__":
    unittest.main()
