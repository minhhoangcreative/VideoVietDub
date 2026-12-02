"""Xuất tệp: confirm the translation and write MP3 + MP4, then open the result folder."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QCheckBox

from videovietdub.core import Project, effective_speed, format_speed
from videovietdub.core.audio_mix import MIX_LABELS
from videovietdub.ui import widgets
from videovietdub.ui.flowlayout import FlowLayout
from videovietdub.ui.pages.base import StepPage
from videovietdub.ui.state import StepId, UiState

NO_PROJECT = "Chưa có bản dịch để xuất."


class ExportPage(StepPage):
    export_requested = Signal()
    open_results_requested = Signal()
    mix_requested = Signal()
    video_requested = Signal()
    subtitle_only_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(
            StepId.EXPORT,
            "download",
            "Xuất video và phụ đề Việt theo cài đặt của dự án.",
        )
        self.summary = widgets.summary_box()
        self.summary_title = widgets.section_title(NO_PROJECT)
        self.summary_title.setWordWrap(True)
        self.summary_detail = widgets.muted_label("")
        self.summary_detail.setWordWrap(True)
        self.summary_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.summary.box_layout.addWidget(self.summary_title)
        self.summary.box_layout.addWidget(self.summary_detail)

        self.output_label = widgets.muted_label("")
        self.output_label.setWordWrap(True)
        self.output_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.output_label.hide()
        self.quality = widgets.info_banner("")
        self.quality.hide()

        self.subtitle_only = QCheckBox("Chỉ xuất phụ đề Việt, giữ tiếng gốc")
        self.subtitle_only.toggled.connect(self.subtitle_only_changed)
        self.content_layout.addWidget(self.subtitle_only)
        row = FlowLayout()
        self.open_button = widgets.button("Mở kết quả", "folder-open")
        self.open_button.clicked.connect(self.open_results_requested)
        self.export_button = widgets.button("Chốt bản dịch và xuất…", "download", kind="primary")
        self.export_button.clicked.connect(self.export_requested)
        self.audio_button = widgets.button("Âm thanh nền", "music")
        self.audio_button.clicked.connect(self.mix_requested)
        self.video_button = widgets.button("Khung hình và phụ đề", "film")
        self.video_button.clicked.connect(self.video_requested)
        row.addWidget(self.audio_button)
        row.addWidget(self.video_button)
        row.addWidget(self.open_button)
        row.addWidget(self.export_button)
        self.content_layout.addLayout(row)
        self.content_layout.addWidget(self.summary)
        self.content_layout.addWidget(self.output_label)
        self.content_layout.addWidget(self.quality)
        self.content_layout.addStretch(1)

    def show_project(self, project: Project | None, provider_label=""):
        if project is None:
            self.summary_title.setText(NO_PROJECT)
            self.summary_detail.setText("")
            return
        segments = project.segments
        done = sum(1 for part in segments if part.vietnamese is not None and part.vietnamese.strip())
        skipped = sum(1 for part in segments if part.vietnamese is not None and not part.vietnamese.strip())
        background = MIX_LABELS.get(project.audio_mix.mode, project.audio_mix.mode)
        options = project.video_output
        frame = "gốc" if options.ratio == "original" else options.ratio
        subtitle = "gắn lên hình và SRT" if options.burn_subtitles else "SRT rời"
        self.summary_title.setText(project.title)
        if not project.dubbing_enabled:
            subtitle = "gắn lên hình và SRT" if options.burn_subtitles else "bật/tắt trong MP4 và SRT rời"
            self.summary_detail.setText(
                f"{done} đoạn phụ đề Việt · {skipped} đoạn bỏ qua\nÂm thanh gốc · Khung: {frame} · Phụ đề: {subtitle}"
            )
            return
        self.summary_detail.setText(
            f"{done} đoạn sẽ được đọc · {skipped} đoạn bỏ qua\n"
            f"Bộ tạo giọng: {provider_label} · Giọng: {project.voice} · "
            f"Tốc độ dự án: {format_speed(effective_speed(project))}\n"
            f"Âm thanh: {background} · Khung: {frame} · Phụ đề: {subtitle}"
        )

    def show_output(self, path, quality=None):
        self.output_label.setText(f"Kết quả: {path}")
        self.output_label.show()
        if quality is not None:
            widgets.set_banner(self.quality, quality.summary(), "warning" if quality.silent_starts else "info")
            self.quality.show()
        else:
            self.quality.hide()

    def clear_output(self):
        self.output_label.hide()
        self.quality.hide()

    def apply_state(self, state: UiState):
        super().apply_state(state)
        with QSignalBlocker(self.subtitle_only):
            self.subtitle_only.setChecked(not state.dubbing_enabled)
        self.subtitle_only.setEnabled(state.project is not None and not state.busy)
        self.export_button.setText("Chốt bản dịch và xuất…" if state.dubbing_enabled else "Xuất video và phụ đề Việt…")
        self.export_button.setEnabled(state.export_ready)
        self.audio_button.setVisible(state.dubbing_enabled)
        self.audio_button.setEnabled(state.project is not None and not state.busy and state.dubbing_enabled)
        self.video_button.setEnabled(state.project is not None and not state.busy)
