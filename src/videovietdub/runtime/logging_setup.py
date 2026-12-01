import logging
from pathlib import Path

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


def setup_logging(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        handlers=[WindowLogHandler(path)],
        level=logging.INFO,
        format="%(asctime)s %(process)d %(levelname)s %(name)s %(message)s",
    )
