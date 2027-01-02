"""Opt-in launch at sign-in. Off unless the user ticks the box.

Windows: HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run value.
macOS: ~/Library/LaunchAgents/com.openscreentime.app.plist (LaunchAgent).
Linux: $XDG_CONFIG_HOME/autostart/open-screen-time.desktop (XDG autostart entry).
"""
from __future__ import annotations

import os
import plistlib
import sys
from pathlib import Path

from .jsonio import write_bytes_atomic

IS_WINDOWS = os.name == "nt"
IS_MACOS = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")
AVAILABLE = IS_WINDOWS or IS_MACOS or IS_LINUX

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "OpenScreenTime"

LAUNCH_AGENT_LABEL = "com.openscreentime.app"
AGENT_FILE_NAME = f"{LAUNCH_AGENT_LABEL}.plist"
DESKTOP_FILE_NAME = "open-screen-time.desktop"
DESKTOP_ENTRY_NAME = "Open Screen Time"


def launch_argv() -> list[str]:
    """Arguments that start the tracker minimized: the frozen app, or interpreter + launcher."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--minimized"]
    interpreter = Path(sys.executable)
    if IS_WINDOWS:
        pythonw = interpreter.with_name("pythonw.exe")
        if pythonw.exists():
            interpreter = pythonw
    launcher = Path(__file__).resolve().parents[2] / "run.pyw"
    if launcher.exists():
        return [str(interpreter), str(launcher), "--minimized"]
    return [str(interpreter), "-m", "openscreentime", "--minimized"]


def _quote(arg: str) -> str:
    """Double-quote one argument, escaping the characters both Windows and .desktop understand."""
    escaped = arg.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{escaped}"'


def launch_command() -> str:
    """Command line for the Windows Run value; other platforms use argv lists directly."""
    return " ".join(_quote(arg) for arg in launch_argv())


def _desktop_exec(argv: list[str]) -> str:
    # The desktop entry spec reserves % as a field code, so a literal percent is doubled.
    return " ".join(_quote(arg).replace("%", "%%") for arg in argv)


def launch_agent_path(home: Path | None = None) -> Path:
    base = Path(home) if home is not None else Path.home()
    return base / "Library" / "LaunchAgents" / AGENT_FILE_NAME


def autostart_dir(config_home: str | None = None, home: Path | None = None) -> Path:
    """$XDG_CONFIG_HOME/autostart, falling back to ~/.config/autostart."""
    xdg = (os.environ.get("XDG_CONFIG_HOME", "") if config_home is None else config_home).strip()
    if xdg:
        return Path(xdg).expanduser() / "autostart"
    base = Path(home) if home is not None else Path.home()
    return base / ".config" / "autostart"


def desktop_entry_path(config_home: str | None = None, home: Path | None = None) -> Path:
    return autostart_dir(config_home, home) / DESKTOP_FILE_NAME


def launch_agent_payload(argv: list[str] | None = None) -> dict:
    return {
        "Label": LAUNCH_AGENT_LABEL,
        "ProgramArguments": list(argv) if argv is not None else launch_argv(),
        "RunAtLoad": True,
        "ProcessType": "Interactive",
        "LimitLoadToSessionType": "Aqua",
    }


def desktop_entry_text(argv: list[str] | None = None) -> str:
    exec_line = _desktop_exec(launch_argv() if argv is None else argv)
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={DESKTOP_ENTRY_NAME}\n"
        "Comment=Privacy-first, offline screen time tracker\n"
        f"Exec={exec_line}\n"
        "Terminal=false\n"
        "StartupNotify=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def write_launch_agent(path: Path, argv: list[str] | None = None) -> bool:
    try:
        write_bytes_atomic(path, plistlib.dumps(launch_agent_payload(argv), fmt=plistlib.FMT_XML))
        return True
    except OSError:
        return False


def write_desktop_entry(path: Path, argv: list[str] | None = None) -> bool:
    try:
        write_bytes_atomic(path, desktop_entry_text(argv).encode("utf-8"))
        return True
    except OSError:
        return False


def remove_file(path: Path) -> bool:
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False


def is_enabled() -> bool:
    if IS_WINDOWS:
        return _windows_is_enabled()
    if IS_MACOS:
        return launch_agent_path().is_file()
    if IS_LINUX:
        return desktop_entry_path().is_file()
    return False


def enable() -> bool:
    if IS_WINDOWS:
        return _windows_enable()
    if IS_MACOS:
        return write_launch_agent(launch_agent_path())
    if IS_LINUX:
        return write_desktop_entry(desktop_entry_path())
    return False


def disable() -> bool:
    if IS_WINDOWS:
        return _windows_disable()
    if IS_MACOS:
        return remove_file(launch_agent_path())
    if IS_LINUX:
        return remove_file(desktop_entry_path())
    return False


def _windows_is_enabled() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
            return True
    except OSError:
        return False


def _windows_enable() -> bool:
    import winreg

    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, launch_command())
        return True
    except OSError:
        return False


def _windows_disable() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False
