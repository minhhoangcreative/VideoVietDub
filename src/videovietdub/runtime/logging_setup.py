import ctypes
from ctypes import wintypes
import logging
import msvcrt
import os
from pathlib import Path

from videovietdub.runtime.errors import PipelineError
from videovietdub.runtime.locking import FileLock


class WindowLogHandler(logging.FileHandler):
    """Appends under a lock shared by all windows; plain append mode can overwrite lines between them."""

    def __init__(self, filename):
        super().__init__(filename, encoding="utf-8")
        # Not self.lock: Handler.acquire() wraps emit() with that threading lock.
        self.file_lock = FileLock(Path(filename).with_suffix(".lock"))

    def emit(self, record):
        self.file_lock.acquire()
        try:
            super().emit(record)
        finally:
            self.file_lock.release()


def open_process_log(path):
    # A child inherits the OS handle, so CRT append mode alone cannot survive an in-place truncate.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel.CreateFileW
    create_file.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    create_file.restype = wintypes.HANDLE
    close_handle = kernel.CloseHandle
    close_handle.argtypes = [wintypes.HANDLE]
    append_data, share_read_write_delete, open_always = 0x04, 0x07, 4
    handle = create_file(str(path), append_data, share_read_write_delete, None, open_always, 0x80, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_BINARY)
    except BaseException:
        close_handle(handle)
        raise
    return os.fdopen(descriptor, "wb", buffering=0)


def clear_log_file(path):
    # Truncate in place so open append handles keep writing to this same file.
    lock = FileLock(path.with_suffix(".lock")) if path.name == "app.log" else None
    if lock is not None and not lock.acquire(blocking=False):
        raise PipelineError("Một cửa sổ đang ghi nhật ký. Hãy thử lại sau giây lát.")
    try:
        with path.open("r+b") as log:
            log.truncate(0)
    except FileNotFoundError:
        pass
    finally:
        if lock is not None:
            lock.release()


def setup_logging(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        handlers=[WindowLogHandler(path)],
        level=logging.INFO,
        format="%(asctime)s %(process)d %(levelname)s %(name)s %(message)s",
    )
