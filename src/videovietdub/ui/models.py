"""Qt item models for the segment table, the timing report and the recent-project list."""

from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor

from videovietdub.core import Project, format_speed
from videovietdub.core.speech import resolve_voice
from videovietdub.runtime import format_timestamp

PENDING_TEXT = "Chưa có bản dịch"
SKIPPED_TEXT = "Đã bỏ qua"
PENDING_COLOR = QColor("#876015")
PROBLEM_BACKGROUND = QColor("#ffe7e7")
PROBLEM_COLOR = QColor("#9f2323")
EMPTY_INDEX = QModelIndex()


def row_text(part):
    if part.vietnamese is None:
        return PENDING_TEXT
    if not part.vietnamese.strip():
        return SKIPPED_TEXT
    return " ".join(part.vietnamese.split())


def is_pending(part):
    return part.vietnamese is None


class SegmentTableModel(QAbstractTableModel):
    HEADERS = ("Bắt đầu", "Tiếng Việt")
    column_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project = None

    def set_project(self, project):
        self.beginResetModel()
        self.project = project
        self.endResetModel()

    def rowCount(self, parent=EMPTY_INDEX):
        return len(self.project.segments) if self.project is not None and not parent.isValid() else 0

    def columnCount(self, parent=EMPTY_INDEX):
        return 2 if not parent.isValid() else 0

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or self.project is None:
            return None
        part = self.project.segments[index.row()]
        if index.column() == 0:
            return format_timestamp(part.start) if role == Qt.DisplayRole else None
        if role == Qt.DisplayRole:
            return row_text(part)
        if role == Qt.ToolTipRole:
            speaker = self.project.speakers.get(part.speaker_id)
            _, voice = resolve_voice(self.project, part)
            extra = f"\n{speaker.name if speaker else 'Chưa gán'} · {voice}" if speaker or part.voice else ""
            return (part.vietnamese or row_text(part)) + extra
        if role == Qt.ForegroundRole and is_pending(part):
            return PENDING_COLOR
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.HEADERS[section]
        return None

    def flags(self, index):
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable if index.isValid() else Qt.NoItemFlags

    def refresh_row(self, row):
        """After the project's segment changed in place: keeps the current selection, unlike a reset."""
        index = self.index(row, 1)
        self.dataChanged.emit(index, index, [Qt.DisplayRole, Qt.ForegroundRole])
        self.column_changed.emit(row)


class TimingReportModel(QAbstractTableModel):
    HEADERS = ("Mốc", "Đọc ở 1×", "Khung có thể dùng", "Kết quả")
    INSTRUCTION = "Bấm đúp vào dòng cần sửa để mở đúng đoạn, rồi kiểm tra lại sau khi sửa."

    def __init__(self, project, results, parent=None):
        super().__init__(parent)
        # Only spoken segments are checked, so rows map through result.index; problems come first.
        self.rows = sorted(
            ((result, project.segments[result.index]) for result in results), key=lambda row: not row[0].error
        )
        self.errors = sum(bool(result.error) for result, _ in self.rows)

    def rowCount(self, parent=EMPTY_INDEX):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=EMPTY_INDEX):
        return 0 if parent.isValid() else len(self.HEADERS)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        result, part = self.rows[index.row()]
        if role in (Qt.BackgroundRole, Qt.ForegroundRole):
            if not result.error:
                return None
            return PROBLEM_BACKGROUND if role == Qt.BackgroundRole else PROBLEM_COLOR
        if role != Qt.DisplayRole:
            return None
        if index.column() == 0:
            return format_timestamp(part.start)
        if index.column() == 1:
            return format_timestamp(result.duration) if result.duration is not None else "—"
        if index.column() == 2:
            return format_timestamp(result.available)
        if result.error:
            return "Cần rút gọn" if result.too_long else "Cần kiểm tra"
        return f"Khớp ở {format_speed(result.speed)}"

    def has_problem(self, row):
        return bool(self.rows[row][0].error)

    def detail(self, row):
        return self.rows[row][0].error or self.INSTRUCTION

    def segment_index(self, row):
        return self.rows[row][0].index

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.HEADERS[section]
        return None

    def flags(self, index):
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable if index.isValid() else Qt.NoItemFlags


class RecentProjectsModel(QAbstractTableModel):
    HEADERS = ("Video", "Ngôn ngữ")

    def __init__(self, projects, parent=None):
        super().__init__(parent)
        self.projects = list(projects)

    def rowCount(self, parent=EMPTY_INDEX):
        return 0 if parent.isValid() else len(self.projects)

    def columnCount(self, parent=EMPTY_INDEX):
        return 0 if parent.isValid() else len(self.HEADERS)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or role not in (Qt.DisplayRole, Qt.ToolTipRole):
            return None
        project: Project = self.projects[index.row()]
        return project.title if index.column() == 0 else project.language or "—"

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.HEADERS[section]
        return None
