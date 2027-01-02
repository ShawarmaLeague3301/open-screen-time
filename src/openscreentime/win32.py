"""Read-only Win32 probes: foreground executable name and seconds since last input.

This module never writes, injects, captures input, or reads window contents. It asks
Windows two questions: "which executable owns the foreground window?" and "when was
the last keyboard/mouse input?" Everything else in the app is platform-independent.
"""
from __future__ import annotations

import os
import sys

from .tracker import Probe

IS_WINDOWS = os.name == "nt"

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

    _user32.GetForegroundWindow.argtypes = []
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    class _LastInputInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    _user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LastInputInfo)]
    _user32.GetLastInputInfo.restype = wintypes.BOOL
    _kernel32.GetTickCount.argtypes = []
    _kernel32.GetTickCount.restype = wintypes.DWORD


def _foreground_exe_and_pid() -> tuple[str | None, int]:
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return None, 0
    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None, 0
    handle = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return None, pid.value
    try:
        length = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(length.value)
        if not _kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
            return None, pid.value
        return (os.path.basename(buffer.value) or None), pid.value
    finally:
        _kernel32.CloseHandle(handle)


def idle_seconds() -> float:
    info = _LastInputInfo()
    info.cbSize = ctypes.sizeof(_LastInputInfo)
    if not _user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    # Both counters are 32-bit tick counts; unsigned subtraction survives the 49.7-day wrap.
    delta = (_kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
    return delta / 1000.0


def probe() -> Probe:
    """Sample the foreground app and idle time for one tick."""
    if not IS_WINDOWS:
        return Probe(app=None, idle_secs=0.0)
    app, pid = _foreground_exe_and_pid()
    return Probe(app=app, idle_secs=idle_seconds(), is_self=(pid == os.getpid()))


def own_process_names() -> tuple[str, ...]:
    """Executable names that are this tracker itself (never counted as user activity)."""
    names = {"OpenScreenTime.exe"}
    if getattr(sys, "frozen", False) and sys.executable:
        names.add(os.path.basename(sys.executable))
    return tuple(sorted(names))


def detect_dark() -> bool:
    """True when the Windows app theme is dark."""
    if not IS_WINDOWS:
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return not bool(value)
    except OSError:
        return False


def open_folder(path) -> None:
    """Open the folder in File Explorer; raises OSError when the shell refuses."""
    if not IS_WINDOWS:
        raise OSError("opening folders is only supported on Windows here")
    startfile = getattr(os, "startfile", None)
    if startfile is None:
        raise OSError("not supported on this system")
    startfile(str(path))
