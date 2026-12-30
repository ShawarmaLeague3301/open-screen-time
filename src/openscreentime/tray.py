"""System tray icon via Shell_NotifyIconW on a background thread (Windows only).

Callbacks run on the tray thread; pass thread-safe callables (a queue.put is the
intended consumer) so Tk is only ever touched from the main thread.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Callable

IS_WINDOWS = os.name == "nt"

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _WM_APP = 0x8000
    _WM_TRAY = _WM_APP + 1
    _WM_TRAY_UPDATE = _WM_APP + 2
    _WM_TRAY_STOP = _WM_APP + 3
    _WM_NULL = 0x0000
    _WM_CLOSE = 0x0010
    _WM_DESTROY = 0x0002
    _WM_LBUTTONUP = 0x0202
    _WM_LBUTTONDBLCLK = 0x0203
    _WM_RBUTTONUP = 0x0205
    _WM_CONTEXTMENU = 0x007B

    _NIM_ADD, _NIM_MODIFY, _NIM_DELETE = 0, 1, 2
    _NIF_MESSAGE, _NIF_ICON, _NIF_TIP = 0x1, 0x2, 0x4
    _IMAGE_ICON = 1
    _LR_LOADFROMFILE = 0x0010
    _LR_DEFAULTSIZE = 0x0040
    _IDI_APPLICATION = 32512
    _MF_STRING = 0x0
    _MF_SEPARATOR = 0x800
    _TPM_RIGHTBUTTON = 0x0002
    _TPM_RETURNCMD = 0x0100
    _TPM_NONOTIFY = 0x0080
    _ID_OPEN, _ID_TOGGLE, _ID_QUIT = 1, 2, 3
    _CLASS_NAME = "OpenScreenTimeTrayWindow"

    _WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class _NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", _GUID),
            ("hBalloonIcon", wintypes.HICON),
        ]

    class _WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("lpfnWndProc", ctypes.c_void_p),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
        ]

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    _kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
    _user32.RegisterClassW.argtypes = [ctypes.POINTER(_WNDCLASSW)]
    _user32.RegisterClassW.restype = wintypes.ATOM
    _user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    _user32.UnregisterClassW.restype = wintypes.BOOL
    _user32.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        wintypes.LPVOID,
    ]
    _user32.CreateWindowExW.restype = wintypes.HWND
    _user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.DefWindowProcW.restype = ctypes.c_ssize_t
    _user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    _user32.LoadImageW.restype = wintypes.HANDLE
    _user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    _user32.LoadIconW.restype = wintypes.HICON
    _user32.DestroyIcon.argtypes = [wintypes.HICON]
    _user32.DestroyIcon.restype = wintypes.BOOL
    _user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    _user32.GetMessageW.restype = wintypes.BOOL
    _user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _user32.TranslateMessage.restype = wintypes.BOOL
    _user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _user32.DispatchMessageW.restype = ctypes.c_ssize_t
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.PostMessageW.restype = wintypes.BOOL
    _user32.PostQuitMessage.argtypes = [ctypes.c_int]
    _user32.PostQuitMessage.restype = None
    _user32.CreatePopupMenu.argtypes = []
    _user32.CreatePopupMenu.restype = wintypes.HMENU
    _user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR]
    _user32.AppendMenuW.restype = wintypes.BOOL
    _user32.TrackPopupMenu.argtypes = [
        wintypes.HMENU,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        ctypes.c_void_p,
    ]
    _user32.TrackPopupMenu.restype = wintypes.BOOL
    _user32.DestroyMenu.argtypes = [wintypes.HMENU]
    _user32.DestroyMenu.restype = wintypes.BOOL
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    _user32.GetCursorPos.restype = wintypes.BOOL
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.SetForegroundWindow.restype = wintypes.BOOL
    _shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
    _shell32.Shell_NotifyIconW.restype = wintypes.BOOL


class Tray:
    """Tray icon with Open / Pause-Resume / Quit menu. Safe to construct anywhere."""

    def __init__(
        self,
        icon_path: Path,
        on_open: Callable[[], None],
        on_toggle: Callable[[], None],
        on_quit: Callable[[], None],
        tooltip: str,
        paused: bool = False,
    ) -> None:
        self._icon_path = str(icon_path)
        self._on_open = on_open
        self._on_toggle = on_toggle
        self._on_quit = on_quit
        self._tooltip = tooltip[:127]
        self._paused = paused
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self.failed = False
        self._hwnd = None
        self._hicon = None
        self._wndproc_cb = None

    # --- public API ------------------------------------------------------

    def start(self) -> bool:
        if not IS_WINDOWS:
            return False
        self._thread = threading.Thread(target=self._run, name="openscreentime-tray", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5.0)
        return self._ready.is_set() and not self.failed

    def update(self, tooltip: str, paused: bool) -> None:
        self._tooltip = tooltip[:127]
        self._paused = paused
        if self._hwnd:
            _user32.PostMessageW(self._hwnd, _WM_TRAY_UPDATE, 0, 0)

    def stop(self) -> None:
        if self._hwnd:
            _user32.PostMessageW(self._hwnd, _WM_TRAY_STOP, 0, 0)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    # --- tray thread -----------------------------------------------------

    def _run(self) -> None:
        try:
            self._wndproc_cb = _WNDPROC(self._wndproc)
            hinstance = _kernel32.GetModuleHandleW(None)
            wc = _WNDCLASSW()
            wc.style = 0
            wc.lpfnWndProc = ctypes.cast(self._wndproc_cb, ctypes.c_void_p)
            wc.cbClsExtra = 0
            wc.cbWndExtra = 0
            wc.hInstance = hinstance
            wc.hIcon = None
            wc.hCursor = None
            wc.hbrBackground = None
            wc.lpszMenuName = None
            wc.lpszClassName = _CLASS_NAME
            atom = _user32.RegisterClassW(ctypes.byref(wc))
            if not atom:
                self.failed = True
                self._ready.set()
                return
            hwnd = _user32.CreateWindowExW(0, _CLASS_NAME, "OpenScreenTimeTray", 0, 0, 0, 0, 0, None, None, hinstance, None)
            if not hwnd:
                self.failed = True
                self._ready.set()
                return
            self._hwnd = hwnd
            icon = _user32.LoadImageW(None, self._icon_path, _IMAGE_ICON, 0, 0, _LR_LOADFROMFILE | _LR_DEFAULTSIZE)
            if not icon:
                icon = _user32.LoadIconW(None, ctypes.c_void_p(_IDI_APPLICATION))
            self._hicon = icon
            if not self._add_icon():
                self.failed = True
                self._ready.set()
                return
            self._ready.set()
            msg = wintypes.MSG()
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            self.failed = True
            self._ready.set()
        finally:
            self._cleanup()

    def _nid(self) -> "_NOTIFYICONDATAW":
        nid = _NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = 1
        nid.uFlags = _NIF_MESSAGE | _NIF_ICON | _NIF_TIP
        nid.uCallbackMessage = _WM_TRAY
        nid.hIcon = self._hicon
        nid.szTip = self._tooltip
        return nid

    def _add_icon(self) -> bool:
        nid = self._nid()
        return bool(_shell32.Shell_NotifyIconW(_NIM_ADD, ctypes.byref(nid)))

    def _refresh_icon(self) -> None:
        nid = self._nid()
        _shell32.Shell_NotifyIconW(_NIM_MODIFY, ctypes.byref(nid))

    def _cleanup(self) -> None:
        if self._hwnd:
            nid = self._nid()
            _shell32.Shell_NotifyIconW(_NIM_DELETE, ctypes.byref(nid))
            self._hwnd = None
        if self._hicon:
            _user32.DestroyIcon(self._hicon)
            self._hicon = None
        if IS_WINDOWS:
            _user32.UnregisterClassW(_CLASS_NAME, _kernel32.GetModuleHandleW(None))

    def _show_menu(self, hwnd) -> None:
        menu = _user32.CreatePopupMenu()
        if not menu:
            return
        command = 0
        try:
            _user32.AppendMenuW(menu, _MF_STRING, _ID_OPEN, "Show Open Screen Time")
            label = "Resume tracking" if self._paused else "Pause tracking"
            _user32.AppendMenuW(menu, _MF_STRING, _ID_TOGGLE, label)
            _user32.AppendMenuW(menu, _MF_SEPARATOR, 0, None)
            _user32.AppendMenuW(menu, _MF_STRING, _ID_QUIT, "Quit")
            point = wintypes.POINT()
            _user32.GetCursorPos(ctypes.byref(point))
            _user32.SetForegroundWindow(hwnd)
            command = _user32.TrackPopupMenu(
                menu,
                _TPM_RIGHTBUTTON | _TPM_RETURNCMD | _TPM_NONOTIFY,
                point.x,
                point.y,
                0,
                hwnd,
                None,
            )
            _user32.PostMessageW(hwnd, _WM_NULL, 0, 0)
        finally:
            _user32.DestroyMenu(menu)
        if command == _ID_OPEN:
            self._on_open()
        elif command == _ID_TOGGLE:
            self._on_toggle()
        elif command == _ID_QUIT:
            self._on_quit()

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == _WM_TRAY:
            event = lparam & 0xFFFF
            if event in (_WM_RBUTTONUP, _WM_CONTEXTMENU):
                self._show_menu(hwnd)
            elif event in (_WM_LBUTTONUP, _WM_LBUTTONDBLCLK):
                self._on_open()
            return 0
        if msg == _WM_TRAY_UPDATE:
            self._refresh_icon()
            return 0
        if msg == _WM_TRAY_STOP:
            nid = self._nid()
            _shell32.Shell_NotifyIconW(_NIM_DELETE, ctypes.byref(nid))
            _user32.PostQuitMessage(0)
            return 0
        if msg == _WM_CLOSE:
            return 0
        if msg == _WM_DESTROY:
            _user32.PostQuitMessage(0)
            return 0
        return _user32.DefWindowProcW(hwnd, msg, wparam, lparam)
