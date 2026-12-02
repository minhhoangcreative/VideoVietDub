"""Compare a suggested line and listen before accepting it."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialogButtonBox, QVBoxLayout

from videovietdub.core import MAX_TEMPO, format_speed
from videovietdub.core.shortening import estimated_speed
from videovietdub.runtime import format_timestamp
from videovietdub.ui import widgets
from videovietdub.ui.pages.base import make_textbox
from videovietdub.ui.workspace import WorkspaceDialog


class ShorteningDialog(WorkspaceDialog):
    preview_requested = Signal()

    def __init__(self, current, suggested, timing, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Gợi ý rút gọn")
        self.setModal(True)
        self.suggested = suggested
        layout = QVBoxLayout(self)
        for label, text in (("Câu đang dùng", current), ("Câu gợi ý", suggested)):
            layout.addWidget(widgets.field_label(label))
            field = make_textbox(read_only=True, lines=3)
            field.setPlainText(text)
            layout.addWidget(field, 1)
        shortage = max(0, (timing.duration or 0) / MAX_TEMPO - timing.available)
        estimate = estimated_speed(current, suggested, timing)
        speed = format_speed(estimate) if estimate is not None else "chưa tính được"
        self.info = widgets.muted_label(
            f"Khung có thể dùng {format_timestamp(timing.available)} · "
            f"Câu hiện tại thiếu khoảng {format_timestamp(shortage)} ở 2×.\n"
            f"Tốc độ ước tính của câu gợi ý {speed}. Nghe thử để đo lại bằng WAV."
        )
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        buttons = QDialogButtonBox()
        buttons.addButton("Giữ câu hiện tại", QDialogButtonBox.RejectRole)
        self.preview = buttons.addButton("Nghe thử", QDialogButtonBox.ActionRole)
        self.apply = buttons.addButton("Áp dụng", QDialogButtonBox.AcceptRole)
        self.preview.clicked.connect(self.preview_requested)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
        available = self.screen().availableGeometry()
        self.resize(min(680, available.width() - 32), min(420, available.height() - 48))

    def set_busy(self, busy):
        self.preview.setEnabled(not busy)
        self.apply.setEnabled(not busy)

    def measured(self, timing):
        verdict = "Vẫn cần chỉnh" if timing.error else "Khớp khung có thể dùng"
        self.info.setText(
            f"WAV ở 1× dài {format_timestamp(timing.duration or 0)} · Đọc ở {format_speed(timing.speed)} · {verdict}."
        )
        self.info.setToolTip(timing.error)
