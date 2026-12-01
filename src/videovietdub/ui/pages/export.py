"""Xuất tệp: confirm the translation and write MP3 + MP4, then open the result folder."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from videovietdub.core import Project, effective_speed, format_speed
from videovietdub.ui import theme
from videovietdub.ui.pages.base import StepPage
from videovietdub.ui.state import StepId, UiState


class ExportPage(StepPage):
    export_requested = Signal()
    open_results_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(StepId.EXPORT, parent)
        self.subtitle.setText(
            "MP3 chứa lời đọc theo mốc thời gian của video. MP4 giữ hình và thay toàn bộ âm thanh gốc."
        )
        self.summary_title = QLabel("Chưa có bản dịch để xuất.")
        self.summary_title.setObjectName("Activity")
        self.summary_title.setWordWrap(True)
        self.summary_detail = QLabel()
        self.summary_detail.setObjectName("Muted")
        self.summary_detail.setWordWrap(True)
        self.content_layout.addWidget(self.summary_title)
        self.content_layout.addWidget(self.summary_detail)

        self.output_label = QLabel()
        self.output_label.setObjectName("Muted")
        self.output_label.setWordWrap(True)
        self.output_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.output_label.hide()
        self.content_layout.addWidget(self.output_label)
        self.content_layout.addStretch(1)

        row = QHBoxLayout()
        row.addStretch(1)
        self.open_button = QPushButton("Mở kết quả")
        self.open_button.clicked.connect(self.open_results_requested)
        self.export_button = theme.primary(QPushButton("Chốt bản dịch và xuất…"))
        self.export_button.clicked.connect(self.export_requested)
        row.addWidget(self.open_button)
        row.addWidget(self.export_button)
        self.content_layout.addLayout(row)

    def show_project(self, project: Project | None, provider_label=""):
        if project is None:
            self.summary_title.setText("Chưa có bản dịch để xuất.")
            self.summary_detail.setText("")
            return
        segments = project.segments
        done = sum(1 for part in segments if part.vietnamese is not None and part.vietnamese.strip())
        skipped = sum(1 for part in segments if part.vietnamese is not None and not part.vietnamese.strip())
        self.summary_title.setText(f"{project.title}")
        self.summary_detail.setText(
            f"{done} đoạn sẽ được đọc · {skipped} đoạn bỏ qua\n"
            f"Bộ tạo giọng: {provider_label} · Giọng: {project.voice} · "
            f"Tốc độ dự án: {format_speed(effective_speed(project))}"
        )

    def show_output(self, path):
        self.output_label.setText(f"Kết quả: {path}")
        self.output_label.show()

    def clear_output(self):
        self.output_label.hide()

    def apply_state(self, state: UiState):
        super().apply_state(state)
        self.export_button.setEnabled(state.dub_ready)
