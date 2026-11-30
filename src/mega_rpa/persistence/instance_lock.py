"""Cross-process single-instance lock for the interactive desktop."""

from __future__ import annotations

import os
from pathlib import Path
from typing import IO

from ..errors import LockBusyError


class InstanceLock:
    _WINDOWS_MUTEX_NAME = "Local\\MarkinvestMegaRpa"

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file: IO[bytes] | None = None
        self._locked = False
        self._mutex = None
        self._kernel32 = None

    def __enter__(self) -> "InstanceLock":
        if os.name == "nt":
            self._acquire_windows_mutex()
        else:
            self._acquire_file_lock()
        return self

    def _acquire_windows_mutex(self) -> None:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.ReleaseMutex.argtypes = (wintypes.HANDLE,)
        kernel32.ReleaseMutex.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel32.CloseHandle.restype = wintypes.BOOL

        mutex = kernel32.CreateMutexW(None, False, self._WINDOWS_MUTEX_NAME)
        if not mutex:
            raise OSError(ctypes.get_last_error(), "Não foi possível criar a trava global do desktop.")
        result = kernel32.WaitForSingleObject(mutex, 0)
        if result not in (0x00000000, 0x00000080):  # WAIT_OBJECT_0 or WAIT_ABANDONED
            kernel32.CloseHandle(mutex)
            if result == 0x00000102:  # WAIT_TIMEOUT
                raise LockBusyError("Outra instância já está usando este desktop.")
            raise OSError(ctypes.get_last_error(), "Não foi possível adquirir a trava global do desktop.")
        self._kernel32 = kernel32
        self._mutex = mutex
        self._locked = True

    def _acquire_file_lock(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self.path.open("a+b")
        self._file.seek(0, os.SEEK_END)
        if self._file.tell() == 0:
            self._file.write(b"0")
            self._file.flush()
        self._file.seek(0)
        try:
            import fcntl

            fcntl.flock(self._file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self._file.close()
            self._file = None
            raise LockBusyError("Outra instância já está usando este desktop.") from exc
        self._locked = True

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if self._mutex is not None and self._kernel32 is not None:
            try:
                self._kernel32.ReleaseMutex(self._mutex)
            finally:
                self._kernel32.CloseHandle(self._mutex)
                self._mutex = None
                self._kernel32 = None
                self._locked = False
            return
        if self._file is None:
            return
        try:
            if self._locked:
                import fcntl

                fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
        finally:
            self._file.close()
            self._file = None
            self._locked = False
