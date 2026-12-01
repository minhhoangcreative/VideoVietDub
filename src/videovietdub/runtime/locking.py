import msvcrt
from pathlib import Path
from time import monotonic, sleep

from videovietdub.runtime.errors import PipelineError, check_cancel


class FileLock:
    """Exclusive lock shared by all app windows. Windows releases it when the holder exits."""

    def __init__(self, path):
        self.path = Path(path)
        self.handle = None

    def acquire(self, *, blocking=True, cancel=None, on_wait=None, timeout=1800):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+b")
        deadline = monotonic() + timeout
        try:
            while True:
                check_cancel(cancel)
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    pass
                if not blocking:
                    handle.close()
                    return False
                if on_wait:
                    on_wait()
                    on_wait = None
                if monotonic() >= deadline:
                    raise PipelineError("Hết thời gian chờ cửa sổ khác hoàn tất. Hãy thử lại.")
                sleep(0.2)
        except BaseException:
            handle.close()
            raise
        self.handle = handle
        return True

    def release(self):
        handle, self.handle = self.handle, None
        if handle is not None:
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            handle.close()
