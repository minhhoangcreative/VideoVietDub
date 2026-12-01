"""Kiểm tra độ dài: every segment with its reading time, available window and verdict. Double-click jumps."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QHeaderView, QVBoxLayout

from videovietdub.ui import theme, widgets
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
        layout.setContentsMargins(theme.SPACING["xxl"], theme.SPACING["lg"], theme.SPACING["xxl"], theme.SPACING["lg"])
        layout.setSpacing(theme.SPACING["lg"])
        heading = f"{self.model.errors} đoạn cần chỉnh · {len(self.model.rows) - self.model.errors} đoạn khớp"
        layout.addWidget(widgets.card_header("clock", "Kiểm tra độ dài", heading)[0])
        layout.addWidget(widgets.divider())
        self.table = make_table()
        self.table.setModel(self.model)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for column, text in enumerate(self.model.HEADERS[:3]):
            self.table.horizontalHeader().resizeSection(column, text_width(self, text, 110))
        self.table.selectionModel().currentRowChanged.connect(self._describe)
        self.table.doubleClicked.connect(lambda _index: self.jump())
        layout.addWidget(self.table)
        self.detail_label = widgets.info_banner(self.model.INSTRUCTION)
        layout.addWidget(self.detail_label)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        close = widgets.button("Đóng")
        close.clicked.connect(self.reject)
        go = widgets.button("Đến đoạn", "arrow-right", kind="primary")
        go.clicked.connect(self.jump)
        buttons.addWidget(close)
        buttons.addWidget(go)
        layout.addLayout(buttons)
        self.resize(820, 520)
        if self.model.rows:
            self.table.selectRow(0)
        self.table.setFocus()

    def _describe(self, index):
        if index.isValid():
            row = index.row()
            widgets.set_banner(
                self.detail_label, self.model.detail(row), "warning" if self.model.has_problem(row) else "info"
            )

    def jump(self):
        rows = self.table.selectionModel().selectedRows()
        if rows:
            self.jump_to.emit(self.model.segment_index(rows[0].row()))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.table.currentIndex().isValid():
            self.jump()
            return
        super().keyPressEvent(event)
