"""Read-only macOS probes: frontmost application, idle time and system appearance.

Talks to AppKit through the Objective-C runtime with ctypes (NSWorkspace,
NSRunningApplication, NSUserDefaults) and to CoreGraphics for idle time. Nothing here
writes, injects, captures input, or reads window titles or contents. Imports cleanly
on other platforms; every probe then returns neutral values.
"""
from __future__ import annotations

import ctypes
import os
import sys

from .tracker import Probe

IS_MACOS = sys.platform == "darwin"

_ID = ctypes.c_void_p

_lib = None
_lib_failed = False
_msg_cache: dict = {}
_cg = None
_cg_failed = False

_FRAMEWORKS = (
    "/System/Library/Frameworks/Foundation.framework/Foundation",
    "/System/Library/Frameworks/AppKit.framework/AppKit",
)


def _objc():
    """Load AppKit/Foundation and the Objective-C runtime once. None when unavailable."""
    global _lib, _lib_failed
    if _lib is not None:
        return _lib
    if _lib_failed:
        return None
    try:
        # objc_getClass only sees classes whose framework is already mapped into the process;
        # a plain Python process has not loaded AppKit until something asks for it.
        for framework in _FRAMEWORKS:
            ctypes.CDLL(framework)
        lib = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        lib.objc_getClass.argtypes = [ctypes.c_char_p]
        lib.objc_getClass.restype = _ID
        lib.sel_registerName.argtypes = [ctypes.c_char_p]
        lib.sel_registerName.restype = ctypes.c_void_p
        _ = lib.objc_msgSend  # resolve the symbol now, not on first message
    except (OSError, AttributeError):
        _lib_failed = True
        return None
    _lib = lib
    return lib


def _cls(name: str):
    lib = _objc()
    if lib is None:
        return None
    return lib.objc_getClass(name.encode("ascii"))


def _sel(name: str):
    lib = _objc()
    if lib is None:
        return None
    return lib.sel_registerName(name.encode("ascii"))


def _send(restype, *argtypes):
    """A typed view of objc_msgSend: every call shape needs its own ABI cast.

    The fixed leading arguments are the receiver (id) and the selector (SEL); argtypes
    are only the method's own arguments.
    """
    key = (restype, argtypes)
    fn = _msg_cache.get(key)
    if fn is None:
        lib = _objc()
        proto = ctypes.CFUNCTYPE(restype, _ID, ctypes.c_void_p, *argtypes)
        fn = ctypes.cast(lib.objc_msgSend, proto)
        _msg_cache[key] = fn
    return fn


class _AutoreleasePool:
    """One pool per public probe call so polled objects never pile up."""

    def __init__(self) -> None:
        self._pool = None

    def __enter__(self) -> "_AutoreleasePool":
        cls = _cls("NSAutoreleasePool")
        if cls is not None:
            allocated = _send(_ID)(cls, _sel("alloc"))
            self._pool = _send(_ID)(allocated, _sel("init"))
        return self

    def __exit__(self, *_exc) -> bool:
        if self._pool:
            _send(None)(self._pool, _sel("drain"))
            self._pool = None
        return False


def _ns(text: str):
    cls = _cls("NSString")
    if cls is None:
        return None
    return _send(_ID, ctypes.c_char_p)(cls, _sel("stringWithUTF8String:"), text.encode("utf-8"))


def _nsstr(ns) -> str | None:
    if not ns:
        return None
    raw = _send(ctypes.c_char_p)(ns, _sel("UTF8String"))
    if not raw:
        return None
    return raw.decode("utf-8", "replace")


def _frontmost() -> tuple[str | None, int]:
    """Bundle name (or executable name) and pid of the frontmost application."""
    with _AutoreleasePool():
        ws_cls = _cls("NSWorkspace")
        if ws_cls is None:
            return None, 0
        workspace = _send(_ID)(ws_cls, _sel("sharedWorkspace"))
        app = _send(_ID)(workspace, _sel("frontmostApplication"))
        if not app:
            return None, 0
        pid = int(_send(ctypes.c_int)(app, _sel("processIdentifier")))
        name: str | None = None
        bundle = _send(_ID)(app, _sel("bundleURL"))
        if bundle:
            last = _send(_ID)(bundle, _sel("lastPathComponent"))
            raw = _nsstr(last)
            if raw:
                name = raw[:-4] if raw.lower().endswith(".app") else raw
        if not name:
            exe = _send(_ID)(app, _sel("executableURL"))
            if exe:
                last = _send(_ID)(exe, _sel("lastPathComponent"))
                name = _nsstr(last) or None
        if not name:
            name = _nsstr(_send(_ID)(app, _sel("localizedName"))) or None
        return name, pid


def idle_seconds() -> float:
    """Seconds since the last user input event in the combined session."""
    if not IS_MACOS:
        return 0.0
    global _cg, _cg_failed
    if _cg is None and not _cg_failed:
        try:
            lib = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
            lib.CGEventSourceSecondsSinceLastEventType.argtypes = [ctypes.c_int32, ctypes.c_uint32]
            lib.CGEventSourceSecondsSinceLastEventType.restype = ctypes.c_double
            _cg = lib
        except (OSError, AttributeError):
            _cg_failed = True
    if _cg is None:
        return 0.0
    try:
        # kCGEventSourceStateCombinedSessionState = 0, kCGAnyInputEventType = 0xFFFFFFFF
        secs = float(_cg.CGEventSourceSecondsSinceLastEventType(0, 0xFFFFFFFF))
    except (ctypes.ArgumentError, OSError, ValueError):
        return 0.0
    return secs if secs > 0.0 else 0.0


def probe() -> Probe:
    """Sample the foreground app and idle time for one tick. Never raises."""
    if not IS_MACOS or _objc() is None:
        return Probe(app=None, idle_secs=0.0)
    try:
        app, pid = _frontmost()
    except Exception:
        # A probe failure must fail closed: credit nothing this tick rather than crash the UI.
        return Probe(app=None, idle_secs=0.0)
    return Probe(app=app, idle_secs=idle_seconds(), is_self=(pid > 0 and pid == os.getpid()))


def own_process_names() -> tuple[str, ...]:
    """Names that are this tracker itself (never counted as user activity)."""
    names = {"OpenScreenTime"}
    if getattr(sys, "frozen", False) and sys.executable:
        names.add(os.path.basename(sys.executable))
    return tuple(sorted(names))


def detect_dark() -> bool:
    """True when the system appearance is Dark (AppleInterfaceStyle in the global domain)."""
    if not IS_MACOS or _objc() is None:
        return False
    try:
        with _AutoreleasePool():
            defaults_cls = _cls("NSUserDefaults")
            if defaults_cls is None:
                return False
            defaults = _send(_ID)(defaults_cls, _sel("standardUserDefaults"))
            style = _send(_ID, ctypes.c_void_p)(defaults, _sel("stringForKey:"), _ns("AppleInterfaceStyle"))
            return _nsstr(style) == "Dark"
    except Exception:
        return False


def open_folder(path) -> None:
    """Show the folder in Finder; raises OSError when Finder refuses."""
    if not IS_MACOS or _objc() is None:
        raise OSError("opening folders is only supported on macOS here")
    with _AutoreleasePool():
        ws_cls = _cls("NSWorkspace")
        url_cls = _cls("NSURL")
        if ws_cls is None or url_cls is None:
            raise OSError("AppKit is unavailable")
        ns_path = _ns(str(path))
        url = _send(_ID, _ID)(url_cls, _sel("fileURLWithPath:"), ns_path)
        workspace = _send(_ID)(ws_cls, _sel("sharedWorkspace"))
        if not _send(ctypes.c_bool, _ID)(workspace, _sel("openURL:"), url):
            raise OSError("Finder refused to open the folder")
