"""Cài đặt: where new projects are written and where MP3/MP4 exports go."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from videovietdub.settings import FolderSettings
from videovietdub.ui import prompts, theme

FIELDS = (
    ("Thư mục làm việc", "Video nguồn, bản nháp và âm thanh của các dự án mới."),
    ("Thư mục xuất MP3/MP4", "Mỗi lần xuất tạo một thư mục con chứa hai tệp kết quả."),
)


class SettingsDialog(QDialog):
    def __init__(self, folders: FolderSettings, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # so the dialog picks up the style sheet background
        self.setWindowTitle("Cài đặt thư mục")
        self.setModal(True)
        self.folders = folders
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.px(self, 16), theme.px(self, 14), theme.px(self, 16), theme.px(self, 12))
        layout.setSpacing(theme.px(self, 8))
        self.entries = []
        for (label, detail), value in zip(FIELDS, (folders.workspace, folders.output), strict=True):
            caption = QLabel(label)
            caption.setObjectName("Activity")
            layout.addWidget(caption)
            row = QHBoxLayout()
            entry = QLineEdit(str(value))
            entry.setReadOnly(True)
            choose = QPushButton("Chọn…")
            choose.clicked.connect(lambda _checked=False, e=entry, t=label: self._choose(e, t))
            row.addWidget(entry, 1)
            row.addWidget(choose)
            layout.addLayout(row)
            note = QLabel(detail)
            note.setObjectName("Muted")
            note.setWordWrap(True)
            layout.addWidget(note)
            self.entries.append(entry)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Hủy")
        cancel.clicked.connect(self.reject)
        save = theme.primary(QPushButton("Lưu cài đặt"))
        save.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)
        self.resize(theme.px(self, 640), theme.px(self, 320))

    def _choose(self, entry, title):
        current = Path(entry.text())
        selected = prompts.choose_folder(self, current, title)
        if selected:
            entry.setText(str(Path(selected)))

    def result_settings(self):
        workspace, output = (Path(entry.text()) for entry in self.entries)
        return self.folders.change(workspace, output)
