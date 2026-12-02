"""Select a video format and safely frame the Vietnamese subtitles."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QSlider, QVBoxLayout

from videovietdub.core.models import VideoOutput
from videovietdub.core.video_format import RATIOS, geometry
from videovietdub.ui import widgets
from videovietdub.ui.flowlayout import FlowLayout
from videovietdub.ui.frame_preview import FramePreview
from videovietdub.ui.workspace import WorkspaceDialog


class VideoOutputDialog(WorkspaceDialog):
    def __init__(self, options, image, source_size, sample, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Khung hình và phụ đề gắn lên video")
        layout = QVBoxLayout(self)
        self.preview = FramePreview(image, source_size, text=sample)
        layout.addWidget(self.preview, 1)
        self.message = widgets.muted_label("")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        form = QFormLayout()
        self.ratio = QComboBox()
        for key, label in RATIOS.items():
            self.ratio.addItem(label, key)
        self.ratio.setCurrentIndex(self.ratio.findData(options.ratio))
        self.fit = QComboBox()
        self.fit.addItem("Giữ đủ hình, thêm viền", "pad")
        self.fit.addItem("Phủ kín khung, cắt giữa", "crop")
        self.fit.setCurrentIndex(self.fit.findData(options.fit))
        self.burn = QCheckBox("Gắn phụ đề Việt lên hình")
        self.burn.setChecked(options.burn_subtitles)
        self.position = QComboBox()
        self.position.addItem("Dưới", "bottom")
        self.position.addItem("Trên", "top")
        self.position.setCurrentIndex(self.position.findData(options.subtitle_position))
        self.box = QCheckBox("Bật nền tối sau chữ")
        self.box.setChecked(options.subtitle_box)
        self.size = QSlider(Qt.Horizontal)
        self.size.setAccessibleName("Cỡ chữ phụ đề")
        self.size.setRange(3, 9)
        self.size.setValue(options.subtitle_size)
        self.size_label = widgets.muted_label("")
        size_row = QHBoxLayout()
        size_row.addWidget(self.size, 1)
        size_row.addWidget(self.size_label)
        form.addRow("Tỉ lệ khung", self.ratio)
        form.addRow("Căn khung", self.fit)
        form.addRow(self.burn)
        form.addRow("Vị trí phụ đề", self.position)
        form.addRow("Cỡ chữ", size_row)
        form.addRow(self.box)
        layout.addLayout(form)
        actions = FlowLayout()
        close = widgets.button("Hủy")
        save = widgets.button("Lưu định dạng", "check", kind="primary")
        close.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        actions.addWidget(close)
        actions.addWidget(save)
        layout.addLayout(actions)

        for combo in (self.ratio, self.fit, self.position):
            combo.currentIndexChanged.connect(self.refresh)
        for check in (self.burn, self.box):
            check.toggled.connect(self.refresh)
        self.size.valueChanged.connect(self.refresh)
        self.refresh()
        available = self.screen().availableGeometry()
        self.resize(min(710, available.width() - 40), min(660, available.height() - 68))

    @property
    def options(self):
        return VideoOutput(
            ratio=self.ratio.currentData(),
            fit=self.fit.currentData(),
            burn_subtitles=self.burn.isChecked(),
            subtitle_size=self.size.value(),
            subtitle_position=self.position.currentData(),
            subtitle_box=self.box.isChecked(),
        )

    def refresh(self):
        options = self.options
        self.preview.set_options(options)
        self.fit.setEnabled(options.ratio != "original")
        for widget in (self.position, self.size, self.box):
            widget.setEnabled(options.burn_subtitles)
        self.size_label.setText(f"{options.subtitle_size}%")
        if options.reencode:
            frame = geometry(self.preview.source, options)
            mode = f"{frame.width} × {frame.height} · Video sẽ được mã hóa lại."
        else:
            mode = "Giữ khung và sao chép luồng hình gốc."
        self.message.setText(mode + " Nét đứt là vùng an toàn của chữ.")
