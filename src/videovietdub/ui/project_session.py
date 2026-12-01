"""The project a window has open: its lock, the edits the user makes, and the debounced autosave. No widgets."""

from __future__ import annotations

import logging
import shutil

from PySide6.QtCore import QObject, QTimer, Signal

from videovietdub.runtime import FileLock

LOG = logging.getLogger(__name__)
SAVE_DELAY_MS = 350


class ProjectSession(QObject):
    project_changed = Signal(object)
    segment_changed = Signal(int)
    speed_changed = Signal()
    save_status = Signal(str)
    save_failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project = None
        self.lock = None
        self.previews = None  # scratch folder for voice samples, removed when the window closes
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(SAVE_DELAY_MS)
        self._timer.timeout.connect(self.save_now)

    def claim(self, project):
        """Takes the per-project lock so only one window edits it. False when another window holds it."""
        lock_path = project.folder / ".open.lock"
        if self.lock is not None and self.lock.path == lock_path:
            return True
        lock = FileLock(lock_path)
        if not lock.acquire(blocking=False):
            return False
        self.release()
        self.lock = lock
        return True

    def release(self):
        lock, self.lock = self.lock, None
        if lock is not None:
            lock.release()

    def set_project(self, project):
        self.project = project
        self.project_changed.emit(project)

    def cleanup(self):
        self._timer.stop()
        self.release()
        if self.previews is not None:
            shutil.rmtree(self.previews, ignore_errors=True)

    def segment(self, index):
        if self.project is None or index is None or not 0 <= index < len(self.project.segments):
            return None
        return self.project.segments[index]

    def set_segment_text(self, index, text, *, force=False):
        """Stores an edit; returns True when something changed. Blank text on an untranslated line is ignored."""
        part = self.segment(index)
        if part is None:
            return False
        if text != part.vietnamese and (part.vietnamese is not None or text.strip() or force):
            part.vietnamese = text
            self.segment_changed.emit(index)
            self.request_save()
            return True
        return False

    def set_project_speed(self, speed):
        if self.project is not None and speed != self.project.speech_speed:
            self.project.speech_speed = speed
            self.speed_changed.emit()
            self.request_save()

    def set_segment_speed(self, index, speed):
        part = self.segment(index)
        if part is not None and speed != part.speech_speed:
            part.speech_speed = speed
            self.speed_changed.emit()
            self.request_save()

    def request_save(self):
        self.save_status.emit("Đang lưu…")
        self._timer.start()

    def save_now(self):
        """Writes the draft immediately (also used before tasks and on close). False when the disk refused."""
        self._timer.stop()
        if self.project is None:
            return True
        try:
            self.project.save()
        except Exception:
            LOG.exception("Could not save draft")
            self.save_status.emit("Chưa lưu được")
            self.save_failed.emit("Không lưu được bản chỉnh sửa. Hãy kiểm tra dung lượng ổ đĩa.")
            return False
        self.save_status.emit("Đã lưu trên máy")
        return True
