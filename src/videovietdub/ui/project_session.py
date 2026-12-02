"""The project a window has open: its lock, the edits the user makes, and the debounced autosave. No widgets."""

from __future__ import annotations

from dataclasses import replace
import logging
import shutil

from PySide6.QtCore import QObject, QTimer, Signal

from videovietdub.runtime import FileLock

LOG = logging.getLogger(__name__)
SAVE_DELAY_MS = 350


def _snapshot(parts):
    return tuple(replace(part, tts_revisions=part.tts_revisions.copy()) for part in parts)


class ProjectSession(QObject):
    project_changed = Signal(object)
    segment_changed = Signal(int)
    segments_edited = Signal(int, int)
    speed_changed = Signal()
    save_status = Signal(str)
    save_failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project = None
        self.lock = None
        self._undo = []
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
        self._undo.clear()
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
            part.reviewed = True
            self.segment_changed.emit(index)
            self.request_save()
            return True
        return False

    def apply_segment_edits(self, changes, *, selected):
        """Apply sorted, disjoint edits as one undoable transaction."""
        records = []
        segments = self.project.segments
        for index, count, parts in changes:
            before = _snapshot(segments[index : index + count])
            after = _snapshot(parts)
            if before != after:
                records.append((index, before, after))
        if not records:
            return False
        for index, before, after in reversed(records):
            segments[index : index + len(before)] = _snapshot(after)
        self._undo.append((selected, records))
        self.segments_edited.emit(records[0][0], selected)
        self.request_save()
        return True

    @property
    def can_undo_segments(self):
        return bool(self._undo)

    def undo_conflicts(self):
        if not self._undo:
            return False
        offset = 0
        for index, before, after in self._undo[-1][1]:
            start = index + offset
            if tuple(self.project.segments[start : start + len(after)]) != after:
                return True
            offset += len(after) - len(before)
        return False

    def undo_segment_edit(self):
        if not self._undo:
            return
        selected, records = self._undo.pop()
        for index, before, after in records:
            self.project.segments[index : index + len(after)] = before
        self.segments_edited.emit(records[0][0], min(selected, len(self.project.segments) - 1))
        self.request_save()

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
