"""Single-instance guard: named mutex on Windows, advisory flock on a lock file elsewhere."""
from __future__ import annotations

import os
from pathlib import Path

MUTEX_NAME = "Local\\OpenScreenTime.SingleInstance"
LOCK_FILE_NAME = "instance.lock"
_ERROR_ALREADY_EXISTS = 183


class InstanceGuard:
    def __init__(self, base: Path | None = None) -> None:
        self._handle = None
        self._lock_fd: int | None = None
        self._base = Path(base) if base is not None else None
        self.already_running = False

    def acquire(self) -> bool:
        """Return True when this process may run. Fails open if the OS refuses the lock."""
        if os.name == "nt":
            return self._acquire_windows()
        return self._acquire_posix()

    def _acquire_windows(self) -> bool:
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

    def _acquire_posix(self) -> bool:
        if self._base is None:
            return True
        import fcntl

        try:
            self._base.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(self._base / LOCK_FILE_NAME), os.O_RDWR | os.O_CREAT, 0o600)
        except OSError:
            return True
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            self.already_running = True
            return False
        self._lock_fd = fd
        return True

    def release(self) -> None:
        if self._lock_fd is not None:
            try:
                os.close(self._lock_fd)  # closing the description releases the flock
            finally:
                self._lock_fd = None
        if self._handle is not None and os.name == "nt":
            import ctypes

            ctypes.WinDLL("kernel32").CloseHandle(self._handle)
            self._handle = None
