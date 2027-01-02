"""Enforce the privacy claims mechanically: no networking, no subprocesses, no stray collection."""
from __future__ import annotations

import ast
import json
import re
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "openscreentime"
sys.path.insert(0, str(ROOT / "src"))

from openscreentime.settings import Settings, save_settings  # noqa: E402
from openscreentime.store import DAY_KEYS, DayRecord, History  # noqa: E402

FORBIDDEN_MODULES = {
    "socket",
    "ssl",
    "http",
    "urllib",
    "urllib3",
    "requests",
    "httpx",
    "ftplib",
    "smtplib",
    "telnetlib",
    "imaplib",
    "poplib",
    "xmlrpc",
    "webbrowser",
    "subprocess",
    "multiprocessing",
    "pickle",
    "shelve",
}
FORBIDDEN_CALLS = {"eval", "exec", "__import__"}
FORBIDDEN_TEXT = re.compile(
    r"https?://|WinHttp|WinInet|URLDownloadToFile|InternetOpen|ws2_32|wsock32",
    re.IGNORECASE,
)
SOURCE_FILES = sorted(SRC.glob("*.py"))


class SourceScanTests(unittest.TestCase):
    def test_source_tree_exists(self) -> None:
        self.assertGreaterEqual(len(SOURCE_FILES), 10)

    def test_no_network_or_subprocess_imports(self) -> None:
        for path in SOURCE_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, FORBIDDEN_MODULES, f"{path.name}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module:
                        top = node.module.split(".")[0]
                        self.assertNotIn(top, FORBIDDEN_MODULES, f"{path.name}: from {node.module}")

    def test_no_dynamic_execution_calls(self) -> None:
        for path in SOURCE_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
                    self.assertNotIn(name, FORBIDDEN_CALLS, f"{path.name}: {name}()")
                    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "os":
                        self.assertNotIn(name, {"system", "popen", "execv", "execve", "execl", "spawnv", "spawnve", "startfile_"}, f"{path.name}")

    def test_no_urls_or_network_apis_in_source_text(self) -> None:
        for path in SOURCE_FILES:
            text = path.read_text(encoding="utf-8")
            match = FORBIDDEN_TEXT.search(text)
            self.assertIsNone(match, f"{path.name}: forbidden token {match.group(0) if match else ''!r}")

    def test_package_has_no_third_party_dependencies(self) -> None:
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("dependencies = []", pyproject)
        self.assertNotIn("dependencies = [\"", pyproject)

    def test_core_modules_import_without_side_effects(self) -> None:
        import openscreentime  # noqa: F401
        import openscreentime.autostart  # noqa: F401
        import openscreentime.host  # noqa: F401
        import openscreentime.jsonio  # noqa: F401
        import openscreentime.linux  # noqa: F401
        import openscreentime.macos  # noqa: F401
        import openscreentime.paths  # noqa: F401
        import openscreentime.settings  # noqa: F401
        import openscreentime.single_instance  # noqa: F401
        import openscreentime.store  # noqa: F401
        import openscreentime.tracker  # noqa: F401
        import openscreentime.tray  # noqa: F401
        import openscreentime.ui  # noqa: F401
        import openscreentime.win32  # noqa: F401


class StoredDataTests(unittest.TestCase):
    def test_day_files_hold_only_timing_for_executable_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            history = History(base, retention_days=90)
            record = history.day(date(2026, 12, 30))
            record.add("Code.exe", 60.0, 9)
            record.add("chrome.exe", 30.0, 9)
            history.touch()
            history.flush()
            raw = json.loads((base / "days" / "2026-12-30.json").read_text(encoding="utf-8"))
            self.assertEqual(set(raw.keys()), set(DAY_KEYS))
            for name in raw["apps"]:
                self.assertNotIn("/", name)
                self.assertNotIn("\\", name)
                self.assertTrue(name.endswith(".exe"))

    def test_settings_file_has_only_documented_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            save_settings(base, Settings())
            raw = json.loads((base / "settings.json").read_text(encoding="utf-8"))
            self.assertEqual(
                set(raw.keys()),
                {"version", "idleMin", "retentionDays", "ignoredApps", "startWithWindows", "closeToTray", "paused"},
            )


if __name__ == "__main__":
    unittest.main()
