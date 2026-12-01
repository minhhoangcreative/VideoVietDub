"""Cài đặt: where new projects are written and where MP3/MP4 exports go (the Storage tab comes in M3)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout

from videovietdub.settings import FolderSettings
from videovietdub.ui import prompts, theme, widgets

FIELDS = (
    ("Thư mục làm việc", "folder-open", "Video nguồn, bản nháp và âm thanh của các dự án mới."),
    ("Thư mục xuất MP3/MP4", "download", "Mỗi lần xuất tạo một thư mục con chứa hai tệp kết quả."),
)


class SettingsDialog(QDialog):
    def __init__(self, folders: FolderSettings, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # so the dialog picks up the style sheet background
        self.setWindowTitle("Cài đặt")
        self.setModal(True)
        self.folders = folders
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.SPACING["xxl"], theme.SPACING["lg"], theme.SPACING["xxl"], theme.SPACING["lg"])
        layout.setSpacing(theme.SPACING["lg"])
        layout.addWidget(widgets.card_header("settings", "Cài đặt", "Nơi lưu dự án mới và kết quả xuất.")[0])
        layout.addWidget(widgets.divider())
        self.entries = []
        for (label, icon_name, detail), value in zip(FIELDS, (folders.workspace, folders.output), strict=True):
            box = widgets.summary_box()
            box.box_layout.setSpacing(theme.SPACING["sm"])
            caption_row = QHBoxLayout()
            caption_row.addWidget(widgets.icon_label(icon_name, theme.MUTED, 18))
            caption_row.addWidget(widgets.field_label(label))
            caption_row.addStretch(1)
            box.box_layout.addLayout(caption_row)
            row = QHBoxLayout()
            entry = widgets.make_line_edit()
            entry.setProperty("leadingIcon", False)
            entry.setText(str(value))
            entry.setReadOnly(True)
            entry.setClearButtonEnabled(False)
            choose = widgets.button("Chọn…", "folder-open")
            choose.clicked.connect(lambda _checked=False, e=entry, t=label: self._choose(e, t))
            row.addWidget(entry, 1)
            row.addWidget(choose)
            box.box_layout.addLayout(row)
            box.box_layout.addWidget(widgets.muted_label(detail))
            layout.addWidget(box)
            self.entries.append(entry)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = widgets.button("Hủy")
        cancel.clicked.connect(self.reject)
        save = widgets.button("Lưu cài đặt", "check", kind="primary")
        save.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)
        self.resize(720, 420)

    def _choose(self, entry, title):
        current = Path(entry.text())
        selected = prompts.choose_folder(self, current, title)
        if selected:
            entry.setText(str(Path(selected)))

    def result_settings(self):
        workspace, output = (Path(entry.text()) for entry in self.entries)
        return self.folders.change(workspace, output)
