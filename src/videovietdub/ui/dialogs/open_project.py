"""Mở dự án: pick one of the saved drafts. Opening it claims the project's lock."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QVBoxLayout

from videovietdub.core import Project
from videovietdub.ui import theme, widgets
from videovietdub.ui.models import RecentProjectsModel
from videovietdub.ui.pages.base import make_table
from videovietdub.ui.workspace import WorkspaceDialog


class OpenProjectDialog(WorkspaceDialog):
    def __init__(self, projects, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # so the dialog picks up the style sheet background
        self.setWindowTitle("Mở dự án đã lưu")
        self.setModal(True)
        self.projects = list(projects)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.SPACING["xxl"], theme.SPACING["lg"], theme.SPACING["xxl"], theme.SPACING["lg"])
        layout.setSpacing(theme.SPACING["lg"])
        layout.addWidget(
            widgets.card_header(
                "folder-open", "Mở dự án", "Chọn một bản nháp đã lưu. Dự án đang mở ở cửa sổ khác sẽ bị từ chối."
            )[0]
        )
        layout.addWidget(widgets.divider())
        self.table = make_table()
        self.table.setModel(RecentProjectsModel(self.projects, self))
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.doubleClicked.connect(lambda _index: self.accept())
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = widgets.button("Hủy")
        cancel.clicked.connect(self.reject)
        self.open_button = widgets.button("Mở dự án đã chọn", "folder-open", kind="primary")
        self.open_button.setDefault(True)
        self.open_button.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(self.open_button)
        layout.addLayout(buttons)
        available = self.screen().availableGeometry()
        self.resize(min(840, available.width() - 32), min(460, available.height() - 48))
        if self.projects:
            self.table.selectRow(0)
            self.table.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Return and self.table.currentIndex().isValid():
            self.accept()
            return
        super().keyPressEvent(event)

    def selected_project(self) -> Project | None:
        rows = self.table.selectionModel().selectedRows()
        return self.projects[rows[0].row()] if rows else None
