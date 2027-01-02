"""Cross-platform surface tests: dispatch, startup entries, data dir, single instance."""
from __future__ import annotations

import os
import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openscreentime import autostart, host  # noqa: E402
from openscreentime.paths import ENV_DATA_DIR, data_dir  # noqa: E402
from openscreentime.single_instance import InstanceGuard  # noqa: E402
from openscreentime.tracker import Probe  # noqa: E402


class HostDispatchTests(unittest.TestCase):
    def test_platform_flags_are_exclusive(self) -> None:
        flags = [host.IS_WINDOWS, host.IS_MACOS, host.IS_LINUX]
        self.assertLessEqual(sum(1 for flag in flags if flag), 1)
        self.assertTrue(host.SUPPORTED)
        self.assertIn(host.PLATFORM_NAME, ("Windows", "macOS", "Linux"))

    def test_probe_is_well_formed(self) -> None:
        sample = host.probe()
        self.assertIsInstance(sample, Probe)
        self.assertGreaterEqual(sample.idle_secs, 0.0)
        self.assertTrue(sample.app is None or isinstance(sample.app, str))
        self.assertIsInstance(sample.is_self, bool)

    def test_own_process_names_never_empty(self) -> None:
        names = host.own_process_names()
        self.assertTrue(names)
        self.assertTrue(all(isinstance(name, str) and name for name in names))

    def test_detect_dark_returns_bool(self) -> None:
        self.assertIsInstance(host.detect_dark(), bool)


class DataDirTests(unittest.TestCase):
    def test_override_is_created_and_used(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "data"
            with mock.patch.dict(os.environ, {ENV_DATA_DIR: str(target)}):
                self.assertEqual(data_dir(), target)
                self.assertTrue(target.is_dir())

    def test_home_location_matches_platform(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {"HOME": tmp, "USERPROFILE": tmp, "APPDATA": tmp, "LOCALAPPDATA": str(Path(tmp) / "Local"), ENV_DATA_DIR: "", "XDG_DATA_HOME": ""}
            with mock.patch.dict(os.environ, env, clear=False):
                os.environ.pop(ENV_DATA_DIR, None)
                result = data_dir()
            if host.IS_WINDOWS:
                self.assertEqual(result, Path(tmp) / "Local" / "OpenScreenTime")
            elif host.IS_MACOS:
                self.assertEqual(result, Path(tmp) / "Library" / "Application Support" / "OpenScreenTime")
            else:
                self.assertEqual(result, Path(tmp) / ".local" / "share" / "OpenScreenTime")


class AssetTests(unittest.TestCase):
    def test_platform_icons_are_present_and_well_formed(self) -> None:
        assets = Path(__file__).resolve().parents[1] / "assets"
        ico = (assets / "icon.ico").read_bytes()
        png = (assets / "icon.png").read_bytes()
        icns = (assets / "icon.icns").read_bytes()
        self.assertEqual(ico[:4], b"\x00\x00\x01\x00")
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(icns[:4], b"icns")
        self.assertEqual(int.from_bytes(icns[4:8], "big"), len(icns))


class StartupFileHelpersTests(unittest.TestCase):
    """Pure helpers shared by the macOS LaunchAgent and the Linux XDG entry."""

    def test_launch_argv_is_minimized(self) -> None:
        argv = autostart.launch_argv()
        self.assertGreaterEqual(len(argv), 2)
        self.assertEqual(argv[-1], "--minimized")
        self.assertTrue(Path(argv[0]).name.lower().startswith("python"))

    def test_launch_command_quotes_every_argument(self) -> None:
        command = autostart.launch_command()
        self.assertTrue(command.startswith('"'))
        self.assertIn("--minimized", command)
        self.assertIn('"--minimized"', command)

    def test_desktop_entry_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / autostart.DESKTOP_FILE_NAME
            argv = ["/opt/Open Screen Time/OpenScreenTime", "--minimized", "100%"]
            self.assertTrue(autostart.write_desktop_entry(path, argv))
            text = path.read_text(encoding="utf-8")
            self.assertIn("[Desktop Entry]", text)
            self.assertIn("Type=Application", text)
            self.assertIn("Name=Open Screen Time", text)
            self.assertIn('Exec="/opt/Open Screen Time/OpenScreenTime" "--minimized" "100%%"', text)
            self.assertIn("X-GNOME-Autostart-enabled=true", text)
            self.assertNotIn("Terminal=true", text)
            self.assertTrue(autostart.remove_file(path))
            self.assertFalse(path.exists())
            self.assertTrue(autostart.remove_file(path))

    def test_launch_agent_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = autostart.launch_agent_path(Path(tmp))
            self.assertEqual(path.parent.name, "LaunchAgents")
            self.assertEqual(path.name, autostart.AGENT_FILE_NAME)
            argv = ["/Applications/OpenScreenTime.app/Contents/MacOS/OpenScreenTime", "--minimized"]
            self.assertTrue(autostart.write_launch_agent(path, argv))
            payload = plistlib.loads(path.read_bytes())
            self.assertEqual(payload["Label"], "com.openscreentime.app")
            self.assertEqual(payload["ProgramArguments"], argv)
            self.assertTrue(payload["RunAtLoad"])
            self.assertEqual(payload["ProcessType"], "Interactive")
            self.assertEqual(payload["LimitLoadToSessionType"], "Aqua")
            self.assertTrue(autostart.remove_file(path))

    def test_desktop_entry_path_honours_xdg_config_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = autostart.desktop_entry_path(config_home=tmp, home=Path(tmp) / "home")
            self.assertEqual(path, Path(tmp) / "autostart" / autostart.DESKTOP_FILE_NAME)
            fallback = autostart.desktop_entry_path(config_home="", home=Path(tmp) / "home")
            self.assertEqual(fallback, Path(tmp) / "home" / ".config" / "autostart" / autostart.DESKTOP_FILE_NAME)

    def test_launch_agent_payload_defaults(self) -> None:
        payload = autostart.launch_agent_payload()
        self.assertEqual(payload["Label"], autostart.LAUNCH_AGENT_LABEL)
        self.assertEqual(payload["ProgramArguments"], autostart.launch_argv())

    def test_value_name_is_not_generic(self) -> None:
        self.assertEqual(autostart.VALUE_NAME, "OpenScreenTime")


@unittest.skipUnless(host.IS_LINUX, "XDG autostart lives on Linux")
class LinuxStartupTests(unittest.TestCase):
    def test_enable_disable_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}):
                self.assertFalse(autostart.is_enabled())
                self.assertTrue(autostart.enable())
                self.assertTrue(autostart.is_enabled())
                entry = Path(tmp) / "autostart" / autostart.DESKTOP_FILE_NAME
                self.assertTrue(entry.is_file())
                self.assertIn("Exec=", entry.read_text(encoding="utf-8"))
                self.assertTrue(autostart.disable())
                self.assertFalse(autostart.is_enabled())


@unittest.skipUnless(host.IS_MACOS, "LaunchAgents live on macOS")
class MacStartupTests(unittest.TestCase):
    def test_enable_disable_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"HOME": tmp}):
                self.assertFalse(autostart.is_enabled())
                self.assertTrue(autostart.enable())
                self.assertTrue(autostart.is_enabled())
                agent = Path(tmp) / "Library" / "LaunchAgents" / autostart.AGENT_FILE_NAME
                payload = plistlib.loads(agent.read_bytes())
                self.assertEqual(payload["Label"], autostart.LAUNCH_AGENT_LABEL)
                self.assertTrue(autostart.disable())
                self.assertFalse(autostart.is_enabled())


@unittest.skipIf(host.IS_WINDOWS, "file lock guard backs the non-Windows single-instance check")
class PosixSingleInstanceTests(unittest.TestCase):
    def test_second_guard_is_refused_until_release(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            first = InstanceGuard(base)
            self.assertTrue(first.acquire())
            self.assertFalse(first.already_running)
            second = InstanceGuard(base)
            self.assertFalse(second.acquire())
            self.assertTrue(second.already_running)
            first.release()
            third = InstanceGuard(base)
            self.assertTrue(third.acquire())
            third.release()
            self.assertTrue((base / "instance.lock").exists())


@unittest.skipUnless(host.IS_WINDOWS, "named mutex guard runs on Windows")
class WindowsSingleInstanceTests(unittest.TestCase):
    def test_second_guard_is_refused_until_release(self) -> None:
        # A per-test mutex name so a running copy of the app on the machine cannot collide.
        from openscreentime import single_instance

        test_name = f"Local\\OpenScreenTime.Test.{os.getpid()}"
        with mock.patch.object(single_instance, "MUTEX_NAME", test_name):
            first = InstanceGuard()
            self.assertTrue(first.acquire())
            second = InstanceGuard()
            self.assertFalse(second.acquire())
            self.assertTrue(second.already_running)
            first.release()
            third = InstanceGuard()
            self.assertTrue(third.acquire())
            third.release()


if __name__ == "__main__":
    unittest.main()
