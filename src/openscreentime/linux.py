"""Read-only Linux/X11 probes: foreground application via EWMH, idle time via XScreenSaver.

Reads _NET_ACTIVE_WINDOW on the root window, resolves the owning process through
_NET_WM_PID and /proc, and falls back to WM_CLASS. Never writes to X, never injects,
never reads window titles or contents. Wayland-native windows are invisible to X11;
XWayland clients are tracked normally. Imports cleanly on other platforms.
"""
from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

from .tracker import Probe

IS_LINUX = sys.platform.startswith("linux")

_ANY_PROPERTY_TYPE = 0
_ANY_FORMAT = 0
_MAX_TREE_DEPTH = 16


class _ClassHint(ctypes.Structure):
    _fields_ = [("res_name", ctypes.c_void_p), ("res_class", ctypes.c_void_p)]


class _ScreenSaverInfo(ctypes.Structure):
    _fields_ = [
        ("window", ctypes.c_ulong),
        ("state", ctypes.c_int),
        ("kind", ctypes.c_int),
        ("til_or_since", ctypes.c_ulong),
        ("idle", ctypes.c_ulong),
        ("eventMask", ctypes.c_ulong),
    ]


_ERROR_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


@_ERROR_HANDLER
def _ignore_x_error(_display, _event) -> int:
    # Stale windows vanish between the property read and the tree walk; Xlib's default
    # handler exits the process on BadWindow, so errors are absorbed here.
    return 0


class _X11:
    def __init__(self) -> None:
        lib = ctypes.CDLL("libX11.so.6")
        lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        lib.XOpenDisplay.restype = ctypes.c_void_p
        lib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        lib.XDefaultRootWindow.restype = ctypes.c_ulong
        lib.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        lib.XInternAtom.restype = ctypes.c_ulong
        lib.XGetWindowProperty.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_long,
            ctypes.c_long,
            ctypes.c_int,
            ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        lib.XGetWindowProperty.restype = ctypes.c_int
        lib.XGetInputFocus.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int)]
        lib.XGetInputFocus.restype = ctypes.c_int
        lib.XQueryTree.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
            ctypes.POINTER(ctypes.c_uint),
        ]
        lib.XQueryTree.restype = ctypes.c_int
        lib.XGetClassHint.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(_ClassHint)]
        lib.XGetClassHint.restype = ctypes.c_int
        lib.XFree.argtypes = [ctypes.c_void_p]
        lib.XFree.restype = ctypes.c_int
        lib.XSetErrorHandler.argtypes = [_ERROR_HANDLER]
        lib.XSetErrorHandler.restype = ctypes.c_void_p
        self.lib = lib


_x11: _X11 | None = None
_display: int | None = None
_x11_failed = False
_xss = None
_xss_failed = False
_gio = None
_gio_failed = False


def _session() -> tuple[_X11, int] | None:
    """Open (once) the X display used for read-only probes. None when no X server answers."""
    global _x11, _display, _x11_failed
    if _display is not None:
        return _x11, _display
    if _x11_failed:
        return None
    try:
        x11 = _X11()
        x11.lib.XSetErrorHandler(_ignore_x_error)
        display = x11.lib.XOpenDisplay(None)
    except (OSError, AttributeError):
        _x11_failed = True
        return None
    if not display:
        _x11_failed = True
        return None
    _x11 = x11
    _display = int(display)
    return _x11, _display


def _get_long_property(x11: _X11, display: int, window: int, name: bytes) -> int:
    """First 32-bit item of an X window property, or 0 when absent or malformed."""
    atom = x11.lib.XInternAtom(display, name, 1)
    if not atom:
        return 0
    actual_type = ctypes.c_ulong(0)
    actual_format = ctypes.c_int(0)
    nitems = ctypes.c_ulong(0)
    bytes_after = ctypes.c_ulong(0)
    prop = ctypes.c_void_p(None)
    status = x11.lib.XGetWindowProperty(
        display,
        window,
        atom,
        0,
        1,
        0,
        _ANY_PROPERTY_TYPE,
        ctypes.byref(actual_type),
        ctypes.byref(actual_format),
        ctypes.byref(nitems),
        ctypes.byref(bytes_after),
        ctypes.byref(prop),
    )
    if status != 0 or not prop.value:
        return 0
    try:
        if actual_format.value != 32 or nitems.value < 1:
            return 0
        return int(ctypes.cast(prop, ctypes.POINTER(ctypes.c_ulong))[0])
    finally:
        x11.lib.XFree(prop)


def _active_window(x11: _X11, display: int, root: int) -> int:
    window = _get_long_property(x11, display, root, b"_NET_ACTIVE_WINDOW")
    if window:
        return window
    focus = ctypes.c_ulong(0)
    revert = ctypes.c_int(0)
    if not x11.lib.XGetInputFocus(display, ctypes.byref(focus), ctypes.byref(revert)):
        return 0
    # XGetInputFocus can report None (0) or PointerRoot (1); neither names a client window.
    return int(focus.value) if focus.value > 1 else 0


def _pid_for_window(x11: _X11, display: int, window: int, root: int) -> int:
    current = window
    for _ in range(_MAX_TREE_DEPTH):
        if not current or current == root:
            break
        pid = _get_long_property(x11, display, current, b"_NET_WM_PID")
        if pid:
            return pid
        root_ret = ctypes.c_ulong(0)
        parent = ctypes.c_ulong(0)
        children = ctypes.POINTER(ctypes.c_ulong)()
        count = ctypes.c_uint(0)
        ok = x11.lib.XQueryTree(
            display, current, ctypes.byref(root_ret), ctypes.byref(parent), ctypes.byref(children), ctypes.byref(count)
        )
        if children:
            x11.lib.XFree(children)
        if not ok:
            break
        nxt = int(parent.value)
        if not nxt or nxt == current:
            break
        current = nxt
    return 0


def _proc_name(pid: int) -> str | None:
    if pid <= 0:
        return None
    target = ""
    try:
        target = os.readlink(f"/proc/{pid}/exe")
    except OSError:
        target = ""
    if target:
        base = os.path.basename(target)
        suffix = " (deleted)"
        if base.endswith(suffix):
            base = base[: -len(suffix)]
        if base:
            return base
    try:
        with open(f"/proc/{pid}/comm", "r", encoding="utf-8", errors="replace") as fh:
            comm = fh.read().strip()
    except OSError:
        return None
    return comm or None


def _wm_class(x11: _X11, display: int, window: int) -> str | None:
    hint = _ClassHint()
    if not x11.lib.XGetClassHint(display, window, ctypes.byref(hint)):
        return None
    try:
        res_class = ctypes.string_at(hint.res_class).decode("utf-8", "replace") if hint.res_class else ""
        res_name = ctypes.string_at(hint.res_name).decode("utf-8", "replace") if hint.res_name else ""
    finally:
        if hint.res_class:
            x11.lib.XFree(hint.res_class)
        if hint.res_name:
            x11.lib.XFree(hint.res_name)
    return res_class or res_name or None


def _foreground() -> tuple[str | None, int]:
    session = _session()
    if session is None:
        return None, 0
    x11, display = session
    root = int(x11.lib.XDefaultRootWindow(display))
    window = _active_window(x11, display, root)
    if not window:
        return None, 0
    pid = _pid_for_window(x11, display, window, root)
    if pid:
        name = _proc_name(pid)
        if name:
            return name, pid
    return _wm_class(x11, display, window), pid


def idle_seconds() -> float:
    """Seconds since the last input event as XScreenSaver reports it; 0 when unavailable."""
    global _xss, _xss_failed
    session = _session()
    if session is None:
        return 0.0
    x11, display = session
    if _xss is None and not _xss_failed:
        try:
            lib = ctypes.CDLL("libXss.so.1")
            lib.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(_ScreenSaverInfo)]
            lib.XScreenSaverQueryInfo.restype = ctypes.c_int
            _xss = lib
        except (OSError, AttributeError):
            _xss_failed = True
    if _xss is None:
        return 0.0
    info = _ScreenSaverInfo()
    root = int(x11.lib.XDefaultRootWindow(display))
    if not _xss.XScreenSaverQueryInfo(display, root, ctypes.byref(info)):
        return 0.0
    return float(info.idle) / 1000.0


_OWN_WINDOW_CLASSES = frozenset({"openscreentime"})


def _is_self_window(app: str | None, pid: int) -> bool:
    """True when the foreground window belongs to this tracker.

    pid catches applications that publish _NET_WM_PID. Tk 8.6 does not publish it, so the
    tracker's own Tk root sets its WM_CLASS to OpenScreenTime and is matched by class too.
    """
    if pid > 0 and pid == os.getpid():
        return True
    if not app:
        return False
    name = app.strip().replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name in _OWN_WINDOW_CLASSES


def probe() -> Probe:
    """Sample the foreground app and idle time for one tick. Never raises."""
    if not IS_LINUX:
        return Probe(app=None, idle_secs=0.0)
    try:
        app, pid = _foreground()
    except Exception:
        # A probe failure must fail closed: credit nothing this tick rather than crash the UI.
        return Probe(app=None, idle_secs=0.0)
    return Probe(app=app, idle_secs=idle_seconds(), is_self=_is_self_window(app, pid))


def own_process_names() -> tuple[str, ...]:
    """Names that are this tracker itself (never counted as user activity)."""
    names = {"OpenScreenTime"}
    if getattr(sys, "frozen", False) and sys.executable:
        names.add(os.path.basename(sys.executable))
    return tuple(sorted(names))


def _read_ini(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line[0] in "#;[":
            continue
        key, sep, value = line.partition("=")
        if sep:
            out[key.strip().lower()] = value.strip()
    return out


def _config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return Path(xdg).expanduser() if xdg else Path.home() / ".config"


def detect_dark() -> bool:
    """Best-effort dark detection from GTK settings and the KDE colour scheme."""
    if not IS_LINUX:
        return False
    config = _config_dir()
    for rel in ("gtk-4.0/settings.ini", "gtk-3.0/settings.ini"):
        values = _read_ini(config / rel)
        prefer = values.get("gtk-application-prefer-dark-theme", "").lower()
        if prefer in ("1", "true", "yes"):
            return True
        if "dark" in values.get("gtk-theme-name", "").lower():
            return True
    kde = _read_ini(config / "kdeglobals")
    if "dark" in kde.get("colorscheme", "").lower():
        return True
    parts = kde.get("backgroundnormal", "").split(",")
    if len(parts) == 3:
        try:
            r, g, b = (int(p) for p in parts)
        except ValueError:
            return False
        return (r * 299 + g * 587 + b * 114) / 1000.0 < 128.0
    return False


def _load_gio():
    """libglib + libgio handles for launching the default file manager, or None."""
    global _gio, _gio_failed
    if _gio is not None:
        return _gio
    if _gio_failed:
        return None
    try:
        glib = ctypes.CDLL("libglib-2.0.so.0")
        gio = ctypes.CDLL("libgio-2.0.so.0")
    except OSError:
        _gio_failed = True
        return None
    glib.g_filename_to_uri.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p)]
    glib.g_filename_to_uri.restype = ctypes.c_void_p
    glib.g_free.argtypes = [ctypes.c_void_p]
    glib.g_free.restype = None
    glib.g_error_free.argtypes = [ctypes.c_void_p]
    glib.g_error_free.restype = None
    gio.g_app_info_launch_default_for_uri.argtypes = [
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    gio.g_app_info_launch_default_for_uri.restype = ctypes.c_int
    _gio = (glib, gio)
    return _gio


def open_folder(path) -> None:
    """Open the folder in the desktop's default file manager; raises OSError on failure."""
    if not IS_LINUX:
        raise OSError("opening folders is only supported on Linux here")
    handles = _load_gio()
    if handles is None:
        raise OSError("glib/gio is not installed")
    glib, gio = handles
    error = ctypes.c_void_p(None)
    uri_ptr = glib.g_filename_to_uri(os.fsencode(str(path)), None, ctypes.byref(error))
    if not uri_ptr:
        if error.value:
            glib.g_error_free(error)
        raise OSError("could not turn the folder path into a file URI")
    try:
        uri = ctypes.string_at(uri_ptr)
        ok = gio.g_app_info_launch_default_for_uri(uri, None, ctypes.byref(error))
    finally:
        glib.g_free(uri_ptr)
    if not ok:
        if error.value:
            glib.g_error_free(error)
        raise OSError("no application is registered to open folders")
