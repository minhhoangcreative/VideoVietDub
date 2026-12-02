"""Review SRT changes and allow explicit matching of cues with changed timestamps."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialogButtonBox,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from videovietdub.core.segment_edit import format_edit_time
from videovietdub.core.subtitles import cue_text
from videovietdub.ui import widgets
from videovietdub.ui.workspace import WorkspaceDialog


def _span(start, end):
    return f"{format_edit_time(start)} → {format_edit_time(end)}"


class SubtitleImportDialog(WorkspaceDialog):
    def __init__(self, project, cues, matches, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Duyệt nội dung SRT")
        self.setModal(True)
        self.project = project
        self.cues = cues
        self.matches = list(matches)
        layout = QVBoxLayout(self)
        hint = widgets.muted_label(
            "Các mục trùng mốc được ghép tự động. Chọn một dòng để gán lại, sau đó đánh dấu những dòng cần áp dụng. "
            "Các mốc của dự án giữ nguyên."
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.table = QTableWidget(len(cues), 5)
        self.table.setHorizontalHeaderLabels(
            ("Dùng", "Mốc SRT", "Đoạn trong dự án", "Lời Việt hiện tại", "Lời Việt từ SRT")
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        for column in range(3):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        for column in (3, 4):
            header.setSectionResizeMode(column, QHeaderView.Stretch)
        layout.addWidget(self.table, 1)

        self.assignment = QComboBox()
        self.assignment.setAccessibleName("Gán đoạn cho dòng SRT")
        self.assignment.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.assignment.setMinimumContentsLength(18)
        self.assignment.addItem("Chưa ghép", None)
        for index, part in enumerate(project.segments):
            sample = " ".join((part.vietnamese or part.original).split())[:55]
            self.assignment.addItem(f"{_span(part.start, part.end)} · {sample}", index)
        layout.addWidget(self.assignment)
        self.status = widgets.muted_label("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.buttons = QDialogButtonBox()
        self.buttons.addButton("Hủy", QDialogButtonBox.RejectRole)
        self.apply_button = self.buttons.addButton("Áp dụng các dòng đã chọn", QDialogButtonBox.AcceptRole)
        self.buttons.rejected.connect(self.reject)
        self.buttons.accepted.connect(self.accept)
        layout.addWidget(self.buttons)
        for row, cue in enumerate(cues):
            self.table.setItem(row, 0, QTableWidgetItem())
            self.table.setItem(row, 1, QTableWidgetItem(_span(cue.start_ms / 1000, cue.end_ms / 1000)))
            self.table.setItem(row, 4, QTableWidgetItem(cue.text or "Bỏ qua đoạn"))
            self.table.item(row, 4).setToolTip(cue.text)
            self._set_match(row, self.matches[row])
        self.table.currentCellChanged.connect(self._selected_row)
        self.assignment.currentIndexChanged.connect(self._assign)
        self.table.itemChanged.connect(lambda _item: self._update_status())
        self.table.selectRow(0)
        self._update_status()
        available = self.screen().availableGeometry()
        self.resize(min(980, available.width() - 32), min(530, available.height() - 48))

    def _set_match(self, row, target):
        cue = self.cues[row]
        self.matches[row] = target
        part = self.project.segments[target] if target is not None else None
        label = _span(part.start, part.end) if part is not None else "Cần ghép"
        current = part.vietnamese if part is not None else None
        self.table.setItem(row, 2, QTableWidgetItem(label))
        old = QTableWidgetItem(current if current is not None else "")
        old.setToolTip(current or "")
        self.table.setItem(row, 3, old)
        use = self.table.item(row, 0)
        change = part is not None and (current is None or cue_text(current) != cue_text(cue.text))
        use.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | (Qt.ItemIsUserCheckable if change else Qt.NoItemFlags))
        use.setCheckState(Qt.Checked if change else Qt.Unchecked)

    def _selected_row(self, row, *_):
        if row < 0:
            return
        target = self.matches[row]
        with QSignalBlocker(self.assignment):
            self.assignment.setCurrentIndex(self.assignment.findData(target) if target is not None else 0)

    def _assign(self, _index):
        row = self.table.currentRow()
        if row < 0:
            return
        target = self.assignment.currentData()
        if target is not None and any(hit == target for other, hit in enumerate(self.matches) if other != row):
            self._selected_row(row)
            self.status.setText("Đoạn này đã ghép với dòng SRT khác. Hãy bỏ gán ở dòng kia trước.")
            return
        with QSignalBlocker(self.table):
            self._set_match(row, target)
        self._update_status()

    def changes(self):
        return {
            target: self.cues[row].text
            for row, target in enumerate(self.matches)
            if target is not None and self.table.item(row, 0).checkState() == Qt.Checked
        }

    def _update_status(self):
        changed = len(self.changes())
        unmapped = self.matches.count(None)
        self.status.setText(f"{changed} đoạn sẽ cập nhật · {unmapped} mục chưa ghép sẽ được bỏ qua")
        self.apply_button.setEnabled(bool(changed))
