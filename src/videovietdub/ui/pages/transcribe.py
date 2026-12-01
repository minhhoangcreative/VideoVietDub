"""Chép lời and Dịch: status of the two automatic stages, with the button to run them again."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout

from videovietdub.core import Project
from videovietdub.runtime import format_timestamp
from videovietdub.ui.pages.base import StepPage, make_combo
from videovietdub.ui.state import StepId, UiState

EMPTY_TEXT = "Chưa có dự án. Dán link ở trang Nguồn video rồi bấm Tải và dịch."
GO_TO_SOURCE = "Đến Nguồn video"


def language_display_name(code):
    """ "Tiếng Anh" rather than langcodes' all-lowercase "Tiếng anh"."""
    from langcodes import Language

    name = Language.get(code).display_name("vi")
    return name[:1].upper() + name[1:] if name else code


def language_name(code):
    if not code:
        return "Chưa nhận diện"
    return language_display_name(code)


class _StatusPage(StepPage):
    retry_requested = Signal()

    def _build_status(self):
        self.facts = QVBoxLayout()
        self.facts.setSpacing(4)
        self.fact_labels = []
        for _ in range(4):
            label = QLabel()
            label.setObjectName("Muted")
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.facts.addWidget(label)
            self.fact_labels.append(label)
        self.content_layout.addLayout(self.facts)
        self.retry_button = QPushButton("Phân tích / dịch tiếp")
        self.retry_button.clicked.connect(self.retry_requested)
        row = QVBoxLayout()
        row.addWidget(self.retry_button, 0, Qt.AlignLeft)
        self.content_layout.addLayout(row)
        self.empty_label = QLabel(EMPTY_TEXT)
        self.empty_label.setObjectName("Muted")
        self.empty_label.setWordWrap(True)
        self.content_layout.addWidget(self.empty_label)
        self.go_button = QPushButton(GO_TO_SOURCE)
        self.go_button.clicked.connect(lambda: self.navigate.emit(StepId.SOURCE))
        go_row = QVBoxLayout()
        go_row.addWidget(self.go_button, 0, Qt.AlignLeft)
        self.content_layout.addLayout(go_row)
        self.content_layout.addStretch(1)

    def _show_presence(self, project: Project | None):
        has_project = project is not None
        for label in self.fact_labels:
            label.setVisible(has_project)
        self.retry_button.setVisible(has_project)
        self.empty_label.setVisible(not has_project)
        self.go_button.setVisible(not has_project)

    def apply_state(self, state: UiState):
        super().apply_state(state)
        self.retry_button.setEnabled(state.retry_ready)
        self.go_button.setEnabled(not state.busy)


class TranscribePage(_StatusPage):
    def __init__(self, parent=None):
        super().__init__(StepId.TRANSCRIBE, parent)
        self.subtitle.setText(
            "Whisper nhận diện lời nói và ngôn ngữ chính của video. Bước này chạy tự động sau khi tải."
        )
        self._build_status()

    def show_project(self, project: Project | None, rapid=False):
        self._show_presence(project)
        if project is None:
            return
        model = "Whisper Base (chế độ Nhanh)" if rapid else "Whisper Small"
        language = f"{language_name(project.language)} · {project.language} · độ tin cậy {project.confidence:.0%}"
        self.fact_labels[0].setText(f"Đã chép lời bằng {model}.")
        self.fact_labels[1].setText(f"Ngôn ngữ chính: {language}")
        self.fact_labels[2].setText(f"Số đoạn: {len(project.segments)}")
        self.fact_labels[3].setText(f"Thời lượng video: {format_timestamp(project.duration)}")


class TranslatePage(_StatusPage):
    translator_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(StepId.TRANSLATE, parent)
        self.subtitle.setText("Bản dịch được tạo theo từng đoạn, giữ nguyên mốc thời gian. Sửa ở trang Duyệt bản dịch.")
        translator, self.translator_box = make_combo("Bộ dịch cho lần dịch tiếp")
        self.translator_box.currentTextChanged.connect(self.translator_changed)
        self.content_layout.insertWidget(0, translator)
        self.note_label = QLabel()
        self.note_label.setObjectName("Muted")
        self.note_label.setWordWrap(True)
        self.content_layout.insertWidget(1, self.note_label)
        self._build_status()

    def set_translator(self, label):
        blocker = QSignalBlocker(self.translator_box)
        self.translator_box.setCurrentText(label)
        del blocker

    def set_translators(self, labels):
        blocker = QSignalBlocker(self.translator_box)
        self.translator_box.clear()
        self.translator_box.addItems(list(labels))
        del blocker

    def show_project(self, project: Project | None, notes=()):
        self._show_presence(project)
        self.note_label.setText("\n".join(notes))
        self.note_label.setVisible(bool(notes))
        if project is None:
            return
        done = sum(part.vietnamese is not None for part in project.segments)
        skipped = sum(part.vietnamese is not None and not part.vietnamese.strip() for part in project.segments)
        self.fact_labels[0].setText(f"Đã dịch {done}/{len(project.segments)} đoạn.")
        self.fact_labels[1].setText(f"Đã bỏ qua: {skipped} đoạn")
        self.fact_labels[2].setText(f"Còn thiếu: {len(project.segments) - done} đoạn")
        self.fact_labels[3].hide()

    def apply_state(self, state: UiState):
        super().apply_state(state)
        self.translator_box.setEnabled(not state.busy)
