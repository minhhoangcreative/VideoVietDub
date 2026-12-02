"""Choose a soundtrack, balance it against the dub and audition a short mixed excerpt."""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from videovietdub.core.audio_mix import MIX_LABELS, validate_mix
from videovietdub.core.audio_models import SEPARATION_ASSET
from videovietdub.core.models import AudioMix
from videovietdub.core.separation import separated_background
from videovietdub.runtime import PipelineError
from videovietdub.ui import prompts, widgets
from videovietdub.ui.workspace import WorkspaceDialog


class AudioMixDialog(WorkspaceDialog):
    preview_requested = Signal(object)
    separate_requested = Signal()
    cancel_requested = Signal()

    def __init__(self, project, can_preview, parent=None):
        super().__init__(parent)
        self.project = project
        self.can_preview = can_preview
        self._busy = False
        self.setWindowTitle("Âm thanh nền")
        layout = QVBoxLayout(self)
        self.form = QWidget()
        form = QFormLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        mix = project.audio_mix
        self.mode = QComboBox()
        choices = {**MIX_LABELS, "track": "Dùng tệp nền riêng", "separate": "Tách nền từ video · Thử nghiệm"}
        for key, label in choices.items():
            self.mode.addItem(label, key)
        self.mode.setCurrentIndex(max(0, self.mode.findData(mix.mode)))
        form.addRow("Nguồn âm thanh", self.mode)

        track_row = QWidget()
        track_layout = QHBoxLayout(track_row)
        track_layout.setContentsMargins(0, 0, 0, 0)
        self.track = widgets.make_line_edit("Chọn tệp âm thanh")
        self.track.setProperty("leadingIcon", False)
        self.track.setReadOnly(True)
        self.track.setClearButtonEnabled(False)
        self.track.setText(mix.track)
        self.track.setToolTip(mix.track)
        self.browse = widgets.button("Chọn tệp…", "folder-open")
        self.browse.clicked.connect(self.choose_track)
        track_layout.addWidget(self.track, 1)
        track_layout.addWidget(self.browse)
        form.addRow("Tệp nền riêng", track_row)
        self.track_row = track_row

        self.voice_db, self.background_db, self.duck_db = QSpinBox(), QSpinBox(), QSpinBox()
        self.sliders = {}
        for label, field, low, high, value in (
            ("Âm lượng lời Việt", self.voice_db, -24, 6, mix.voice_db),
            ("Âm lượng nền", self.background_db, -36, 0, mix.background_db),
            ("Giảm nền khi có lời", self.duck_db, 0, 36, mix.duck_db),
        ):
            field.setObjectName("LevelInput")
            field.setRange(low, high)
            field.setValue(value)
            field.setSuffix(" dB")
            field.setButtonSymbols(QSpinBox.NoButtons)
            field.setAlignment(Qt.AlignCenter)
            field.setAccessibleName(label)
            slider = QSlider(Qt.Horizontal)
            slider.setAccessibleName(label)
            slider.setRange(low, high)
            slider.setValue(value)
            slider.valueChanged.connect(field.setValue)
            field.valueChanged.connect(slider.setValue)
            self.sliders[field] = slider
            level = QWidget()
            level_layout = QHBoxLayout(level)
            level_layout.setContentsMargins(0, 0, 0, 0)
            level_layout.addWidget(slider, 1)
            level_layout.addWidget(field)
            form.addRow(label, level)

        level_width = max(field.sizeHint().width() for field in self.sliders)
        for field in self.sliders:
            field.setMinimumWidth(level_width)

        self.note = widgets.muted_label("")
        self.note.setWordWrap(True)
        form.addRow(self.note)
        self.separate = widgets.button("Tách nền trên CPU", "music")
        self.separate.clicked.connect(self.separate_requested)
        form.addRow(self.separate)
        self.error = widgets.muted_label("")
        self.error.setObjectName("Error")
        self.error.setWordWrap(True)
        self.error.hide()
        form.addRow(self.error)
        layout.addWidget(self.form)
        buttons = QDialogButtonBox()
        self.close_button = buttons.addButton("Hủy", QDialogButtonBox.RejectRole)
        self.save_button = buttons.addButton("Lưu âm thanh", QDialogButtonBox.AcceptRole)
        self.preview_button = buttons.addButton("Nghe thử bản trộn", QDialogButtonBox.ActionRole)
        self.preview_button.clicked.connect(self.preview)
        self.cancel_task = buttons.addButton("Hủy tác vụ", QDialogButtonBox.ActionRole)
        self.cancel_task.hide()
        self.cancel_task.clicked.connect(self.cancel_requested)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.refresh()
        available = self.screen().availableGeometry()
        self.resize(min(695, available.width() - 32), min(460, available.height() - 48))

    def settings(self):
        return AudioMix(
            self.mode.currentData(),
            self.track.text(),
            self.voice_db.value(),
            self.background_db.value(),
            self.duck_db.value(),
        )

    def refresh(self):
        mode = self.mode.currentData()
        track = mode == "track"
        self.form.layout().setRowVisible(self.track_row, track)
        for field in (self.background_db, self.duck_db):
            field.setEnabled(mode != "voice")
            self.sliders[field].setEnabled(mode != "voice")
        self.separate.setVisible(mode == "separate")
        if mode == "separate":
            try:
                ready = separated_background(self.project).is_file()
            except OSError:
                ready = False
            self.note.setText(
                "Đã có bản nền tách. Hãy nghe thử để kiểm tra còn sót lời gốc."
                if ready
                else f"Model tách nền {SEPARATION_ASSET.size_mb}. Lần đầu dùng có thể cần tải."
            )
        elif mode == "original":
            self.note.setText("Bản trộn giữ nhạc, hiệu ứng và lời thoại gốc. Chỉnh mức giảm nền để lời Việt dễ nghe.")
        elif track:
            self.note.setText("Tệp nền bắt đầu từ đầu video. Khi tệp kết thúc, bản trộn tiếp tục với lời Việt.")
        else:
            self.note.setText("Bản xuất dùng lời Việt với âm lượng đã đặt.")
        self.preview_button.setEnabled(self.can_preview and not self._busy)

    def show_progress(self, update):
        if self._busy and update.stage == "preview":
            ratio = f" {round(update.ratio * 100)}%" if update.ratio is not None else ""
            self.note.setText(update.label + ratio)

    def choose_track(self):
        current = Path(self.track.text()).parent if self.track.text() else self.project.folder
        chosen = prompts.choose_audio(self, current)
        if chosen:
            self.track.setText(chosen)
            self.track.setToolTip(chosen)

    def _validated(self):
        mix = self.settings()
        try:
            validate_mix(self.project, mix)
        except (PipelineError, OSError) as error:
            self.error.setText(str(error))
            self.error.show()
            return None
        self.error.hide()
        return mix

    def preview(self):
        if not self._busy and (mix := self._validated()) is not None:
            self.preview_requested.emit(mix)

    def set_busy(self, busy):
        self._busy = busy
        self.form.setEnabled(not busy)
        self.close_button.setEnabled(not busy)
        self.save_button.setEnabled(not busy)
        self.cancel_task.setVisible(busy)
        self.refresh()

    def reject(self):
        if not self._busy:
            super().reject()

    def accept(self):
        if not self._busy and (mix := self._validated()) is not None:
            self.mix = mix
            super().accept()
