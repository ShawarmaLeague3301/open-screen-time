"""Live Linux/X11 probe tests. Need an X server and an EWMH window manager (Xvfb + openbox in CI)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openscreentime import host, linux  # noqa: E402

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
    return sample if (sample.app or "").lower() == "xmessage" else None


def _self_sample():
    sample = host.probe()
    return sample if sample.is_self else None


@unittest.skipUnless(LIVE_X11, "needs Linux with an X display")
class LinuxX11ProbeTests(unittest.TestCase):
    def test_foreground_x11_client_is_reported(self) -> None:
        if shutil.which("xmessage") is None:
            self.skipTest("xmessage (x11-utils) is not installed")
        proc = subprocess.Popen(["xmessage", "-geometry", "300x120+40+40", "open screen time probe"])
        try:
            sample = _wait_for(_foreground_sample)
            self.assertIsNotNone(sample, f"probe never reported xmessage; last={host.probe()!r}")
            assert sample is not None
            self.assertEqual(sample.app.lower(), "xmessage")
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

            root = tk.Tk(className="OpenScreenTime")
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

    def test_property_reader_enabled_32bit_matches_xprop(self) -> None:
        try:
            import tkinter as tk

            root = tk.Tk(className="OpenScreenTime")
        except Exception as exc:
            self.skipTest(f"Tk unavailable: {exc}")
        try:
            root.geometry("240x100+300+200")
            root.update()
            window = root.winfo_id()
            subprocess.run(
                ["xprop", "-id", str(window), "-f", "OST_TEST", "32c", "-set", "OST_TEST", "305419896"],
                check=True,
                capture_output=True,
            )
            session = linux._session()
            self.assertIsNotNone(session, "X display did not open")
            assert session is not None
            x11, display = session
            self.assertEqual(linux._get_long_property(x11, display, window, b"OST_TEST"), 305419896)
        finally:
            root.destroy()

    def test_active_window_matches_ewmh_root_property(self) -> None:
        try:
            import tkinter as tk

            root = tk.Tk(className="OpenScreenTime")
        except Exception as exc:
            self.skipTest(f"Tk unavailable: {exc}")
        try:
            root.geometry("240x100+300+200")
            root.update()
            root.lift()
            root.focus_force()
            root.update()
            sample = _wait_for(_self_sample)
            self.assertIsNotNone(sample, f"own Tk window did not become active; last={host.probe()!r}")
            out = subprocess.run(
                ["xprop", "-root", "_NET_ACTIVE_WINDOW"], check=True, capture_output=True, text=True
            ).stdout
            match = re.search(r"window id # (0x[0-9a-fA-F]+)", out)
            self.assertIsNotNone(match, f"openbox did not set _NET_ACTIVE_WINDOW: {out!r}")
            assert match is not None
            expected = int(match.group(1), 16)
            self.assertNotEqual(expected, 0)
            session = linux._session()
            self.assertIsNotNone(session, "X display did not open")
            assert session is not None
            x11, display = session
            root_window = int(x11.lib.XDefaultRootWindow(display))
            self.assertEqual(linux._active_window(x11, display, root_window), expected)
        finally:
            root.destroy()

    def test_self_window_matching_rules(self) -> None:
        self.assertTrue(linux._is_self_window("OpenScreenTime", 0))
        self.assertTrue(linux._is_self_window("/usr/bin/openscreentime", 0))
        self.assertFalse(linux._is_self_window("xmessage", 0))
        self.assertFalse(linux._is_self_window(None, 0))
        self.assertTrue(linux._is_self_window("anything", os.getpid()))


if __name__ == "__main__":
    unittest.main()
