"""Chép lời and Dịch: status of the two automatic stages, with the button to run them again."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel

from videovietdub.core import Project
from videovietdub.runtime import format_timestamp
from videovietdub.ui import icons, theme, widgets
from videovietdub.ui.pages.base import StepPage, make_combo
from videovietdub.ui.state import StepId, UiState

EMPTY_TEXT = "Chưa có dự án. Dán liên kết video ở trang Nguồn video rồi bấm Tải và dịch."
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
    """A card that either explains the stage's result or tells the user to start at the source page."""

    retry_requested = Signal()

    def _build_status(self, facts):
        """``facts``: icon names for the fact rows (an empty name leaves the icon cell blank)."""
        self.facts_box = widgets.summary_box()
        grid = QGridLayout()
        grid.setHorizontalSpacing(theme.SPACING["md"])
        grid.setVerticalSpacing(theme.SPACING["sm"])
        grid.setColumnStretch(1, 1)
        self.fact_labels = []
        for row, icon_name in enumerate(facts):
            icon = QLabel()
            if icon_name:
                icon.setPixmap(icons.pixmap(icon_name, theme.MUTED, 18))
                icon.setFixedWidth(18)
            icon.setAlignment(Qt.AlignTop)
            grid.addWidget(icon, row, 0, Qt.AlignTop)
            label = widgets.muted_label("")
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grid.addWidget(label, row, 1)
            self.fact_labels.append(label)
        self.facts_box.box_layout.addLayout(grid)
        self.content_layout.addWidget(self.facts_box)

        actions = QHBoxLayout()
        self.retry_button = widgets.button("Phân tích / dịch tiếp", "refresh-cw")
        self.retry_button.clicked.connect(self.retry_requested)
        actions.addWidget(self.retry_button)
        actions.addStretch(1)
        self.content_layout.addLayout(actions)

        self.empty_box = widgets.summary_box()
        self.empty_label = widgets.muted_label(EMPTY_TEXT)
        self.empty_label.setWordWrap(True)
        self.empty_box.box_layout.addWidget(self.empty_label)
        self.go_button = widgets.button(GO_TO_SOURCE, "arrow-right", kind="primary")
        self.go_button.clicked.connect(lambda: self.navigate.emit(StepId.SOURCE))
        row = QHBoxLayout()
        row.addWidget(self.go_button)
        row.addStretch(1)
        self.empty_box.box_layout.addLayout(row)
        self.content_layout.addWidget(self.empty_box)
        self.content_layout.addStretch(1)

    def _show_presence(self, project: Project | None):
        has_project = project is not None
        self.facts_box.setVisible(has_project)
        self.retry_button.setVisible(has_project)
        self.empty_box.setVisible(not has_project)

    def apply_state(self, state: UiState):
        super().apply_state(state)
        self.retry_button.setEnabled(state.retry_ready)
        self.go_button.setEnabled(not state.busy)


class TranscribePage(_StatusPage):
    def __init__(self, parent=None):
        super().__init__(
            StepId.TRANSCRIBE,
            "file-text",
            "Whisper nhận diện lời nói và ngôn ngữ chính của video. Bước này chạy tự động sau khi tải.",
        )
        self._build_status(("file-text", "languages", "list-video", "clock"))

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
        super().__init__(
            StepId.TRANSLATE,
            "languages",
            "Bản dịch được tạo theo từng đoạn, giữ nguyên mốc thời gian. Sửa ở trang Duyệt bản dịch.",
        )
        translator, self.translator_box = make_combo("Bộ dịch cho lần dịch tiếp", expand=True)
        self.translator_box.currentTextChanged.connect(self.translator_changed)
        self.content_layout.addWidget(translator)
        self.note_banner = widgets.info_banner("", kind="warning")
        self.note_label = self.note_banner.label
        self.note_banner.hide()
        self.content_layout.addWidget(self.note_banner)
        self._build_status(("languages", "check", "circle", ""))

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
        self.note_banner.setVisible(bool(notes))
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
