"""Runs pipeline work on a thread and reports back through Qt signals delivered on the GUI thread."""

from __future__ import annotations

import logging
from threading import Event, Thread
from time import monotonic

from PySide6.QtCore import QObject, Signal

from videovietdub.core.models import Progress
from videovietdub.runtime import TaskCancelled, data_dir
from videovietdub.runtime.errors import PipelineError

LOG = logging.getLogger(__name__)
THROTTLE_SECONDS = 0.09


class TaskRunner(QObject):
    progress = Signal(Progress)
    done = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    started = Signal(str)
    busyChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._busy = False
        self._cancel = None
        self._hint = None
        self.stage = ""
        self.started_at = None

    @property
    def busy(self):
        return self._busy

    @property
    def cancel_requested(self):
        return self._cancel is not None and self._cancel.is_set()

    @property
    def can_cancel(self):
        return self._busy and self._cancel is not None and not self._cancel.is_set()

    def run(self, task, *, stage, cancellable=False, hint=None):
        """Starts ``task(progress, cancel)`` (or ``task(progress)``) on a thread. False when already busy.

        ``busy`` is cleared before done/failed/cancelled are delivered, so callbacks see an idle runner.
        """
        if self._busy:
            return False
        self._busy = True
        self._hint = hint
        self.stage = stage
        self.started_at = monotonic()
        self._cancel = Event() if cancellable else None
        self.started.emit(stage)
        self.busyChanged.emit(True)
        Thread(target=self._work, args=(task,), daemon=True).start()
        return True

    def cancel(self):
        if self.can_cancel:
            self._cancel.set()

    def elapsed_text(self):
        if self.started_at is None:
            return ""
        minutes, seconds = divmod(int(monotonic() - self.started_at), 60)
        return f"Đã chạy {minutes:02}:{seconds:02}"

    def _work(self, task):
        last_job = None
        last_update = 0

        def report(update):
            nonlocal last_job, last_update
            now = monotonic()
            key = (update.stage, update.label)
            if key != last_job or now - last_update >= THROTTLE_SECONDS or update.ratio == 1:
                self.progress.emit(update)
                last_job, last_update = key, now

        cancel = self._cancel
        try:
            result = task(report, cancel) if cancel is not None else task(report)
        except TaskCancelled:
            self._settle()
            self.cancelled.emit()
        except Exception as error:
            LOG.exception("Background task failed")
            label = (
                str(error)
                if isinstance(error, PipelineError)
                else f"Xử lý thất bại. Xem nhật ký tại {data_dir() / 'app.log'}."
            )
            if self._hint and "Microsoft Edge TTS" not in label:
                label += "\n" + self._hint
            self._settle()
            self.failed.emit(label)
        else:
            self._settle()
            self.done.emit(result)

    def _settle(self):
        self._busy = False
        self._cancel = None
        self.started_at = None
        self.busyChanged.emit(False)
