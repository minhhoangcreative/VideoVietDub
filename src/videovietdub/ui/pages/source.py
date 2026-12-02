"""Nguồn video: paste a video link or pick a local file, choose the processing mode and translator."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QFrame, QLabel, QVBoxLayout

from videovietdub.core import Project
from videovietdub.runtime import format_timestamp
from videovietdub.ui import theme, widgets
from videovietdub.ui.flowlayout import FlowLayout
from videovietdub.ui.pages.base import StepPage
from videovietdub.ui.pages.transcribe import language_display_name
from videovietdub.ui.state import StepId, UiState

PLACEHOLDER = "Link YouTube hoặc Bilibili"


def language_label(project):
    if not project.language:
        return "Chưa nhận diện"
    return f"{language_display_name(project.language)} ({project.language}, {project.confidence:.0%})"


class SourcePage(StepPage):
    start_requested = Signal(str)
    local_requested = Signal()
    mode_changed = Signal(str)
    translator_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(StepId.SOURCE, "link", "Dán liên kết video hoặc chọn video có sẵn trên máy.")
        self.project = None

        self.content_layout.addWidget(widgets.field_label("Liên kết video"))
        row = FlowLayout(h_spacing=theme.SPACING["sm"])
        self.link_entry = widgets.make_line_edit(PLACEHOLDER, leading_icon="play")
        self.link_entry.setMinimumWidth(240)
        self.link_entry.returnPressed.connect(lambda: self.start_requested.emit(self.link_entry.text().strip()))
        row.add_widget(self.link_entry, stretch=1)
        self.start_button = widgets.button("Tải và dịch", "download", kind="primary")
        self.start_button.clicked.connect(lambda: self.start_requested.emit(self.link_entry.text().strip()))
        self.local_button = widgets.button("Chọn video trên máy…", "folder-open")
        self.local_button.clicked.connect(self.local_requested)
        row.addWidget(self.start_button)
        row.addWidget(self.local_button)
        self.content_layout.addLayout(row)
        self.error_label = QLabel()
        self.error_label.setObjectName("Error")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.content_layout.addWidget(self.error_label)

        self.content_layout.addSpacing(8)
        options = FlowLayout(h_spacing=theme.SPACING["md"])
        mode, self.mode_box = widgets.make_combo("Chế độ xử lý", ("Cân bằng", "Nhanh"), expand=True)
        translator, self.translator_box = widgets.make_combo("Bộ dịch", expand=True)
        self.mode_box.currentTextChanged.connect(self.mode_changed)
        self.translator_box.currentTextChanged.connect(self.translator_changed)
        options.add_widget(mode, stretch=1)
        options.add_widget(translator, stretch=1)
        self.content_layout.addLayout(options)
        self.subtitle_only = QCheckBox("Video mới: chỉ xuất phụ đề Việt")
        self.subtitle_only.setToolTip("Giữ âm thanh gốc và bỏ qua tạo giọng.")
        self.content_layout.addWidget(self.subtitle_only)

        self.hint_banner = widgets.info_banner("")
        self.hint_label = self.hint_banner.label
        self.content_layout.addWidget(self.hint_banner)

        self.summary = QFrame()
        self.summary.setObjectName("SummaryBox")
        summary_layout = QVBoxLayout(self.summary)
        summary_layout.setContentsMargins(16, 14, 16, 14)
        summary_layout.setSpacing(4)
        self.summary_title = widgets.section_title("")
        self.summary_title.setWordWrap(True)
        self.summary_detail = widgets.muted_label("")
        self.summary_detail.setWordWrap(True)
        self.summary_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        summary_layout.addWidget(self.summary_title)
        summary_layout.addWidget(self.summary_detail)
        self.summary.hide()
        self.content_layout.addWidget(self.summary)
        self.content_layout.addStretch(1)

    def set_mode(self, mode):
        self._set(self.mode_box, mode)

    def set_translator(self, label):
        self._set(self.translator_box, label)

    def set_translators(self, labels):
        blocker = QSignalBlocker(self.translator_box)
        self.translator_box.clear()
        self.translator_box.addItems(list(labels))
        del blocker

    @staticmethod
    def _set(combo, text):
        """Programmatic changes must not fire the page's own signals back at the controller."""
        blocker = QSignalBlocker(combo)
        combo.setCurrentText(text)
        del blocker

    def set_hint(self, text):
        self.hint_label.setText(text)

    def set_url(self, url):
        self.link_entry.setText(url)

    def set_error(self, text):
        self.error_label.setText(text)
        self.error_label.setVisible(bool(text))

    def show_project(self, project: Project | None):
        self.project = project
        if project is None:
            self.summary.hide()
            return
        length = format_timestamp(project.duration)
        self.summary_title.setText(project.title)
        quality = f"\nChất lượng nguồn: {project.source_quality}" if project.source_quality else ""
        self.summary_detail.setText(
            f"Nguồn: {project.origin}\nThời lượng: {length}  ·  {len(project.segments)} đoạn"
            f"  ·  Ngôn ngữ: {language_label(project)}{quality}"
        )
        self.summary.show()

    def apply_state(self, state: UiState):
        super().apply_state(state)
        for widget in (self.link_entry, self.start_button, self.local_button, self.mode_box, self.translator_box):
            widget.setEnabled(not state.busy)
        self.subtitle_only.setEnabled(not state.busy)
        self.start_button.setDefault(True)
