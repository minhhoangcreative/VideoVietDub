"""Choose storage locations for projects, exports and AI models."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from videovietdub.runtime import data_dir
from videovietdub.settings import FolderSettings
from videovietdub.ui import prompts, theme, widgets
from videovietdub.ui.workspace import WorkspaceDialog

FIELDS = (
    ("workspace", "Thư mục làm việc", "folder-open", "Video nguồn, bản nháp và âm thanh của các dự án mới."),
    ("output", "Thư mục xuất MP3/MP4", "download", "Mỗi lần xuất tạo một thư mục con chứa hai tệp kết quả."),
    (
        "models",
        "Thư mục model AI",
        "folder-open",
        "Áp dụng sau khi mở lại ứng dụng. Các model đã tải vẫn nằm ở thư mục cũ.",
    ),
)


class SettingsDialog(WorkspaceDialog):
    def __init__(self, folders: FolderSettings, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)  # so the dialog picks up the style sheet background
        self.setWindowTitle("Cài đặt")
        self.setModal(True)
        self.folders = folders
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.SPACING["xxl"], theme.SPACING["lg"], theme.SPACING["xxl"], theme.SPACING["lg"])
        layout.setSpacing(theme.SPACING["lg"])
        layout.addWidget(widgets.card_header("settings", "Cài đặt", "Nơi lưu dự án, kết quả xuất và model AI.")[0])
        layout.addWidget(widgets.divider())
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        fields = QVBoxLayout(content)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setSpacing(theme.SPACING["lg"])
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        self.entries = []
        for key, label, icon_name, detail in FIELDS:
            value = getattr(folders, key)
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
            entry.setPlaceholderText("Mặc định")
            entry.setText(str(value) if value is not None else "")
            entry.setReadOnly(True)
            entry.setClearButtonEnabled(False)
            choose = widgets.button("Chọn…", "folder-open")
            choose.clicked.connect(lambda _checked=False, e=entry, t=label: self._choose(e, t))
            row.addWidget(entry, 1)
            row.addWidget(choose)
            if key == "models":
                reset = widgets.button("Dùng mặc định")
                reset.setEnabled(bool(entry.text()))
                reset.clicked.connect(entry.clear)
                entry.textChanged.connect(lambda text, button=reset: button.setEnabled(bool(text)))
                row.addWidget(reset)
            box.box_layout.addLayout(row)
            description = widgets.muted_label(detail)
            description.setWordWrap(True)
            box.box_layout.addWidget(description)
            fields.addWidget(box)
            self.entries.append(entry)
        fields.addStretch(1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = widgets.button("Hủy")
        cancel.clicked.connect(self.reject)
        save = widgets.button("Lưu cài đặt", "check", kind="primary")
        save.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)
        self.resize(720, min(self.sizeHint().height(), self.screen().availableGeometry().height() - 48))

    def _choose(self, entry, title):
        current = Path(entry.text()) if entry.text() else data_dir()
        selected = prompts.choose_folder(self, current, title)
        if selected:
            entry.setText(str(Path(selected)))

    def result_settings(self):
        workspace, output, models = (entry.text() for entry in self.entries)
        return self.folders.change(Path(workspace), Path(output), Path(models) if models else None)
