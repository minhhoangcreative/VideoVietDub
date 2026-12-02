"""Voice controls embedded in the translation review page."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from videovietdub.ui import theme, widgets
from videovietdub.ui.flowlayout import FlowLayout
from videovietdub.ui.pages.base import make_combo
from videovietdub.ui.state import UiState

VOICE_HINT = "Bạn có thể đổi bộ tạo giọng và thử lại."


class VoiceControls(QWidget):
    provider_changed = Signal(str)
    voice_changed = Signal(str)
    gender_changed = Signal(str)
    region_changed = Signal(str)
    load_voices_requested = Signal()
    sample_requested = Signal()
    timing_requested = Signal()
    part_voice_requested = Signal()
    regenerate_requested = Signal()
    glossary_requested = Signal()

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.voice_ids = ()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.SPACING["sm"])

        actions = FlowLayout()
        self.heading = widgets.section_title(title)
        actions.addWidget(self.heading)
        self.settings = widgets.button("Chọn giọng", "audio-lines", kind="compact")
        self.settings.setCheckable(True)
        self.timing_button = widgets.button("Kiểm tra độ dài", "clock", kind="compact")
        self.timing_button.clicked.connect(self.timing_requested)
        actions.addWidget(self.settings)
        actions.addWidget(self.timing_button)
        self.glossary_button = widgets.button("Thuật ngữ", "file-text", kind="compact")
        self.glossary_button.clicked.connect(self.glossary_requested)
        actions.addWidget(self.glossary_button)
        layout.addLayout(actions)

        options = QWidget()
        fields = FlowLayout(options)
        self.settings.toggled.connect(options.setVisible)
        self.settings.toggled.connect(lambda opened: self.load_voices_requested.emit() if opened else None)
        options.hide()
        layout.addWidget(options)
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
        for widget in (provider, voice, gender, region):
            fields.add_widget(widget, stretch=1)
        self.load_button = widgets.button("Nạp giọng", "refresh-cw", kind="compact")
        self.sample_button = widgets.button("Nghe mẫu giọng", "play", kind="compact")
        self.load_button.clicked.connect(self.load_voices_requested)
        self.sample_button.clicked.connect(self.sample_requested)
        fields.addWidget(self.load_button)
        fields.addWidget(self.sample_button)

        self.part_voice_button = widgets.button("Nghe đoạn Việt", "volume-2", kind="compact")
        self.regenerate_button = widgets.button("Tạo lại giọng", "rotate-ccw", kind="compact")
        self.part_voice_button.clicked.connect(self.part_voice_requested)
        self.regenerate_button.clicked.connect(self.regenerate_requested)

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

    def apply_state(self, state: UiState):
        dubbing = state.dubbing_enabled
        self.heading.setText("Duyệt và tạo giọng" if dubbing else "Duyệt bản dịch")
        self.settings.setVisible(dubbing)
        self.settings.setEnabled(not state.busy)
        self.timing_button.setVisible(dubbing)
        self.part_voice_button.setVisible(dubbing)
        self.regenerate_button.setVisible(dubbing)
        if not dubbing and self.settings.isChecked():
            self.settings.setChecked(False)
        for combo in (self.provider_box, self.voice_box, self.gender_box, self.region_box):
            combo.setEnabled(dubbing and combo.count() > 0 and not state.busy)
        self.load_button.setEnabled(dubbing and not state.provider_loaded and not state.busy)
        self.sample_button.setEnabled(dubbing and state.voice_ready and not state.busy)
        can_preview = dubbing and state.part_voice_ready and state.part_ready and not state.busy
        self.part_voice_button.setEnabled(can_preview)
        self.regenerate_button.setEnabled(can_preview)
        self.timing_button.setEnabled(state.dub_ready)
        self.glossary_button.setEnabled(state.project is not None and not state.busy)
