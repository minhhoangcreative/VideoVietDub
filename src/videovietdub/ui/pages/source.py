"""Nguồn video: paste a YouTube link or pick a local file, choose the processing mode and translator."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from videovietdub.core import Project
from videovietdub.runtime import format_timestamp
from videovietdub.ui import theme
from videovietdub.ui.flowlayout import FlowLayout
from videovietdub.ui.pages.base import StepPage, make_combo
from videovietdub.ui.state import StepId, UiState


class SourcePage(StepPage):
    start_requested = Signal(str)
    local_requested = Signal()
    mode_changed = Signal(str)
    translator_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(StepId.SOURCE, parent)
        self.subtitle.setText("Dán link YouTube và bấm Tải và dịch, hoặc chọn video có sẵn trên máy.")
        self.project = None

        row = QWidget()
        flow = FlowLayout(row, margin=0, h_spacing=8, v_spacing=8)
        link = QWidget()
        link_layout = QVBoxLayout(link)
        link_layout.setContentsMargins(0, 0, 0, 0)
        link_layout.setSpacing(2)
        caption = QLabel("Link video YouTube")
        caption.setObjectName("Activity")
        self.link_entry = QLineEdit()
        self.link_entry.setPlaceholderText("https://www.youtube.com/watch?v=…")
        self.link_entry.setMinimumWidth(theme.px(self, 320))
        self.link_entry.returnPressed.connect(lambda: self.start_requested.emit(self.link_entry.text().strip()))
        link_layout.addWidget(caption)
        link_layout.addWidget(self.link_entry)
        flow.add_widget(link, stretch=1)
        self.start_button = theme.primary(QPushButton("Tải và dịch"))
        self.start_button.clicked.connect(lambda: self.start_requested.emit(self.link_entry.text().strip()))
        self.local_button = QPushButton("Chọn video trên máy…")
        self.local_button.clicked.connect(self.local_requested)
        flow.add_widget(self.start_button)
        flow.add_widget(self.local_button)
        mode, self.mode_box = make_combo("Chế độ xử lý", ("Cân bằng", "Nhanh"))
        translator, self.translator_box = make_combo("Bộ dịch")
        self.mode_box.currentTextChanged.connect(self.mode_changed)
        self.translator_box.currentTextChanged.connect(self.translator_changed)
        flow.add_widget(mode)
        flow.add_widget(translator)
        self.content_layout.addWidget(row)

        self.hint_label = QLabel()
        self.hint_label.setObjectName("Muted")
        self.hint_label.setWordWrap(True)
        self.content_layout.addWidget(self.hint_label)

        self.summary = QFrame()
        self.summary.setObjectName("Card")
        summary_layout = QVBoxLayout(self.summary)
        summary_layout.setContentsMargins(0, 0, 0, 0)
        self.summary_title = QLabel()
        self.summary_title.setObjectName("Activity")
        self.summary_title.setWordWrap(True)
        self.summary_detail = QLabel()
        self.summary_detail.setObjectName("Muted")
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

    def show_project(self, project: Project | None):
        self.project = project
        if project is None:
            self.summary.hide()
            return
        language = "Chưa nhận diện"
        if project.language:
            from langcodes import Language

            language = Language.get(project.language).display_name("vi").capitalize()
            language = f"{language} ({project.language}, {project.confidence:.0%})"
        self.summary_title.setText(project.title)
        length = format_timestamp(project.duration)
        self.summary_detail.setText(
            f"Nguồn: {project.origin}\nThời lượng: {length}  ·  {len(project.segments)} đoạn  ·  Ngôn ngữ: {language}"
        )
        self.summary.show()

    def apply_state(self, state: UiState):
        super().apply_state(state)
        for widget in (self.link_entry, self.start_button, self.local_button, self.mode_box, self.translator_box):
            widget.setEnabled(not state.busy)
        self.start_button.setDefault(True)
