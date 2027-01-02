"""Live Linux/X11 probe tests. Need an X server and an EWMH window manager (Xvfb + openbox in CI)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openscreentime import host  # noqa: E402

LIVE_X11 = sys.platform.startswith("linux") and bool(os.environ.get("DISPLAY"))


def _wait_for(probe, timeout: float = 15.0, step: float = 0.1):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        sample = probe()
        if sample:
            return sample
        time.sleep(step)
    return None


def _foreground_sample():
    sample = host.probe()
    return sample if sample.app == "xmessage" else None


def _self_sample():
    sample = host.probe()
    return sample if sample.is_self else None


@unittest.skipUnless(LIVE_X11, "needs Linux with an X display")
class LinuxX11ProbeTests(unittest.TestCase):
    def test_foreground_x11_client_is_reported_by_executable_name(self) -> None:
        if shutil.which("xmessage") is None:
            self.skipTest("xmessage (x11-utils) is not installed")
        proc = subprocess.Popen(["xmessage", "-geometry", "300x120+40+40", "open screen time probe"])
        try:
            sample = _wait_for(_foreground_sample)
            self.assertIsNotNone(sample, f"probe never reported xmessage; last={host.probe()!r}")
            assert sample is not None
            self.assertEqual(sample.app, "xmessage")
            self.assertGreaterEqual(sample.idle_secs, 0.0)
            self.assertFalse(sample.is_self)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def test_own_tk_window_is_flagged_as_self(self) -> None:
        try:
            import tkinter as tk

            root = tk.Tk()
        except Exception as exc:  # no Tk or no display
            self.skipTest(f"Tk unavailable: {exc}")
        try:
            root.title("open-screen-time-probe")
            root.geometry("240x100+300+200")
            root.update()
            root.lift()
            root.focus_force()
            root.update()
            sample = _wait_for(_self_sample)
            self.assertIsNotNone(sample, f"own Tk window was not detected as self; last={host.probe()!r}")
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
