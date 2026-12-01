"""Kiểm tra độ dài: every segment with its reading time, available window and verdict. Double-click jumps."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QVBoxLayout

from videovietdub.ui import theme
from videovietdub.ui.models import TimingReportModel
from videovietdub.ui.pages.base import make_table, text_width


class TimingReportDialog(QDialog):
    jump_to = Signal(int)

    def __init__(self, project, results, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # so the dialog picks up the style sheet background
        self.setWindowTitle("Kiểm tra độ dài bản lồng tiếng")
        self.setModal(False)
        self.model = TimingReportModel(project, results, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.px(self, 14), theme.px(self, 12), theme.px(self, 14), theme.px(self, 12))
        heading = QLabel(f"{self.model.errors} đoạn cần chỉnh · {len(self.model.rows) - self.model.errors} đoạn khớp")
        heading.setObjectName("Section")
        heading.setWordWrap(True)
        layout.addWidget(heading)
        self.table = make_table()
        self.table.setModel(self.model)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        for column, text in enumerate(self.model.HEADERS):
            self.table.horizontalHeader().resizeSection(column, text_width(self, text, 90))
        self.table.selectionModel().currentRowChanged.connect(self._describe)
        self.table.doubleClicked.connect(lambda _index: self.jump())
        layout.addWidget(self.table)
        self.detail_label = QLabel(self.model.INSTRUCTION)
        self.detail_label.setObjectName("Muted")
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.detail_label)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        go = QPushButton("Đến đoạn")
        go.clicked.connect(self.jump)
        close = QPushButton("Đóng")
        close.clicked.connect(self.reject)
        buttons.addWidget(go)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.resize(theme.px(self, 760), theme.px(self, 480))
        if self.model.rows:
            self.table.selectRow(0)
        self.table.setFocus()

    def _describe(self, index):
        if index.isValid():
            self.detail_label.setText(self.model.detail(index.row()))

    def jump(self):
        rows = self.table.selectionModel().selectedRows()
        if rows:
            self.jump_to.emit(self.model.segment_index(rows[0].row()))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.table.currentIndex().isValid():
            self.jump()
            return
        super().keyPressEvent(event)
