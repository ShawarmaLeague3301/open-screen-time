"""Named-mutex single-instance guard (Windows; no-op elsewhere)."""
from __future__ import annotations

import os

MUTEX_NAME = "Local\\OpenScreenTime.SingleInstance"
_ERROR_ALREADY_EXISTS = 183


class InstanceGuard:
    def __init__(self) -> None:
        self._handle = None
        self.already_running = False

    def acquire(self) -> bool:
        """Return True when this process may run. Fails open if the OS refuses a mutex."""
        if os.name != "nt":
            return True
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if not handle:
            return True
        if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            self.already_running = True
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is not None and os.name == "nt":
            import ctypes

            ctypes.WinDLL("kernel32").CloseHandle(self._handle)
            self._handle = None
