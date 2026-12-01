"""Tạo giọng: choose the engine and voice, listen to samples, check that every line fits its time window."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout

from videovietdub.ui import theme, widgets
from videovietdub.ui.pages.base import StepPage, make_combo
from videovietdub.ui.state import StepId, UiState

VOICE_HINT = "Bạn có thể đổi bộ tạo giọng và thử lại."
NO_SELECTION = "Chưa chọn đoạn"


class VoicePage(StepPage):
    provider_changed = Signal(str)
    voice_changed = Signal(str)
    gender_changed = Signal(str)
    region_changed = Signal(str)
    load_voices_requested = Signal()
    sample_requested = Signal()
    timing_requested = Signal()
    part_voice_requested = Signal()
    regenerate_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(
            StepId.VOICE,
            "audio-lines",
            "Chọn bộ tạo giọng và giọng đọc. VieNeu lọc theo giới tính và vùng miền khi có metadata.",
        )
        self.voice_ids = ()

        grid = QGridLayout()
        grid.setHorizontalSpacing(theme.SPACING["lg"])
        grid.setVerticalSpacing(theme.SPACING["md"])
        provider, self.provider_box = make_combo("Bộ tạo giọng", expand=True)
        voice, self.voice_box = make_combo("Giọng đọc", expand=True)
        gender, self.gender_box = make_combo("Giới tính", expand=True)
        region, self.region_box = make_combo("Vùng miền", expand=True)
        for combo, signal in (
            (self.provider_box, self.provider_changed),
            (self.voice_box, self.voice_changed),
            (self.gender_box, self.gender_changed),
            (self.region_box, self.region_changed),
        ):
            combo.currentTextChanged.connect(signal)
        for column, widget in enumerate((provider, voice)):
            grid.addWidget(widget, 0, column)
            grid.setColumnStretch(column, 1 if column == 0 else 2)
        for column, widget in enumerate((gender, region)):
            grid.addWidget(widget, 1, column)
        self.content_layout.addLayout(grid)

        actions = QHBoxLayout()
        actions.setSpacing(theme.SPACING["sm"])
        self.load_button = widgets.button("Nạp giọng", "refresh-cw")
        self.sample_button = widgets.button("Nghe mẫu", "play")
        self.timing_button = widgets.button("Kiểm tra độ dài", "clock")
        self.load_button.clicked.connect(self.load_voices_requested)
        self.sample_button.clicked.connect(self.sample_requested)
        self.timing_button.clicked.connect(self.timing_requested)
        for button in (self.load_button, self.sample_button, self.timing_button):
            actions.addWidget(button)
        actions.addStretch(1)
        self.content_layout.addLayout(actions)

        part_row = QHBoxLayout()
        part_row.setSpacing(theme.SPACING["sm"])
        self.selected_label = widgets.muted_label(NO_SELECTION)
        self.selected_label.setWordWrap(True)
        part_row.addWidget(self.selected_label, 1)
        self.part_voice_button = widgets.button("Nghe đoạn Việt", "volume-2")
        self.regenerate_button = widgets.button("Tạo lại giọng", "rotate-ccw")
        self.part_voice_button.clicked.connect(self.part_voice_requested)
        self.regenerate_button.clicked.connect(self.regenerate_requested)
        part_row.addWidget(self.part_voice_button)
        part_row.addWidget(self.regenerate_button)
        self.content_layout.addLayout(part_row)

        self.hint_banner = widgets.info_banner(VOICE_HINT)
        self.hint_label = self.hint_banner.label
        self.content_layout.addWidget(self.hint_banner)
        self.content_layout.addStretch(1)

    def set_providers(self, labels, current):
        self._fill(self.provider_box, labels, current)

    def set_voices(self, ids, current):
        self.voice_ids = tuple(ids)
        self._fill(self.voice_box, self.voice_ids, current)

    def set_filters(self, genders, regions, gender, region):
        self._fill(self.gender_box, genders, gender)
        self._fill(self.region_box, regions, region)

    @staticmethod
    def _fill(combo, items, current):
        """Refills a combo without emitting currentTextChanged; only the user's choice reaches the controller."""
        blocker = QSignalBlocker(combo)
        combo.clear()
        combo.addItems(list(items))
        combo.setCurrentText(current)
        del blocker

    def set_selected(self, text):
        self.selected_label.setText(text)

    def apply_state(self, state: UiState):
        super().apply_state(state)
        for combo in (self.provider_box, self.voice_box, self.gender_box, self.region_box):
            combo.setEnabled(combo.count() > 0 and not state.busy)
        self.load_button.setEnabled(not state.provider_loaded and not state.busy)
        self.sample_button.setEnabled(state.voice_ready and not state.busy)
        self.part_voice_button.setEnabled(state.voice_ready and state.part_ready and not state.busy)
        self.regenerate_button.setEnabled(state.voice_ready and state.part_ready and not state.busy)
        self.timing_button.setEnabled(state.dub_ready)
