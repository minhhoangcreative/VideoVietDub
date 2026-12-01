import logging
from threading import Event

import pytest

from videovietdub.runtime import FileLock, PipelineError, TaskCancelled, check_cancel, data_dir, format_timestamp
from videovietdub.runtime.logging_setup import WindowLogHandler


@pytest.mark.parametrize(
    "seconds, expected",
    [
        (0, "00:00.0"),
        (9.96, "00:10.0"),
        (61.25, "01:01.2"),
        (3661.5, "01:01:01.5"),
        (-3, "00:00.0"),
        (59.94, "00:59.9"),
    ],
)
def test_format_timestamp(seconds, expected):
    assert format_timestamp(seconds) == expected


def test_check_cancel_raises_only_when_set():
    check_cancel(None)
    event = Event()
    check_cancel(event)
    event.set()
    with pytest.raises(TaskCancelled):
        check_cancel(event)


def test_file_lock_is_exclusive_until_released(tmp_path):
    path = tmp_path / "locks" / "project.open.lock"
    first, second = FileLock(path), FileLock(path)
    assert first.acquire(blocking=False)
    assert not second.acquire(blocking=False)
    first.release()
    assert second.acquire(blocking=False)
    second.release()
    first.release()  # releasing twice is harmless


def test_file_lock_blocking_respects_cancel(tmp_path):
    held = FileLock(tmp_path / "x.lock")
    held.acquire(blocking=False)
    waiter = FileLock(tmp_path / "x.lock")
    cancel = Event()
    cancel.set()
    with pytest.raises(TaskCancelled):
        waiter.acquire(cancel=cancel, timeout=1)
    held.release()


def test_file_lock_times_out(tmp_path):
    held = FileLock(tmp_path / "y.lock")
    held.acquire(blocking=False)
    with pytest.raises(PipelineError):
        FileLock(tmp_path / "y.lock").acquire(timeout=0.3)
    held.release()


def test_window_log_handler_appends_under_lock(tmp_path):
    target = tmp_path / "app.log"
    handler = WindowLogHandler(target)
    logger = logging.getLogger("videovietdub.test.logging")
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    logger.info("Xin chào")
    logger.info("Tạm biệt")
    logger.removeHandler(handler)
    handler.close()
    assert [line.endswith("Xin chào") for line in target.read_text(encoding="utf-8").splitlines()] == [True, False]
    assert data_dir() == tmp_path / "data"
