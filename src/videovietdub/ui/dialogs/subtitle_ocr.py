"""Select a video region, compare OCR with Whisper, and verify replacements."""

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHeaderView,
    QLineEdit,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from videovietdub.core.subtitle_ocr import DEFAULT_AREA, normalize
from videovietdub.runtime import format_timestamp
from videovietdub.ui import widgets
from videovietdub.ui.flowlayout import FlowLayout
from videovietdub.ui.frame_preview import FramePreview
from videovietdub.ui.workspace import WorkspaceDialog

_STAMP = re.compile(r"(?:(\d+):)?(\d{1,2}):([0-5]\d)(?:[.,](\d{1,3}))?")


def parse_stamp(value):
    match = _STAMP.fullmatch(value.strip())
    if not match:
        raise ValueError("invalid timestamp")
    hours, minutes, seconds, fraction = match.groups()
    if hours and int(minutes) >= 60:
        raise ValueError("invalid timestamp")
    return 3600 * int(hours or 0) + 60 * int(minutes) + int(seconds) + float("0." + (fraction or "0"))


class SubtitleOCRDialog(WorkspaceDialog):
    scan_requested = Signal(object, float, float)
    apply_requested = Signal(object)
    preview_requested = Signal(float)
    cancel_requested = Signal()

    def __init__(self, project, image, source_size, stamp, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Đọc phụ đề cứng từ video")
        self.project = project
        self.busy = False
        self.results = []
        layout = QVBoxLayout(self)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)

        setup = QWidget()
        setup_layout = QVBoxLayout(setup)
        setup_layout.setContentsMargins(0, 0, 0, 0)
        hint = widgets.muted_label(
            "Kéo để khoanh vùng chữ tiếng Trung nằm ngang. OCR sẽ lấy mẫu trong các đoạn đã chép lời."
        )
        hint.setWordWrap(True)
        setup_layout.addWidget(hint)
        self.preview = FramePreview(image, source_size, region=DEFAULT_AREA)
        setup_layout.addWidget(self.preview, 1)
        frame_actions = FlowLayout()
        self.stamp_label = widgets.muted_label(f"Khung tại {format_timestamp(stamp)}")
        frame_actions.addWidget(self.stamp_label)
        self.add_button(frame_actions, "Vùng mặc định", lambda: self.preview.set_region(DEFAULT_AREA))
        self.add_button(frame_actions, "Xem khung mốc đầu", self.show_start)
        setup_layout.addLayout(frame_actions)
        times = FlowLayout()
        self.start = self.time_input(times, "Từ mốc", 0)
        self.end = self.time_input(times, "Đến mốc", project.duration)
        setup_layout.addLayout(times)
        scan_actions = FlowLayout()
        self.add_button(scan_actions, "Quét phụ đề", self.scan, kind="primary")
        setup_layout.addLayout(scan_actions)
        self.stack.addWidget(setup)

        compare = QWidget()
        review = QVBoxLayout(compare)
        review.setContentsMargins(0, 0, 0, 0)
        instruction = widgets.muted_label(
            "So sánh với Whisper. Bấm đúp để sửa cột OCR, rồi đánh dấu những đoạn muốn thay nguồn và dịch lại."
        )
        instruction.setWordWrap(True)
        review.addWidget(instruction)
        self.table = QTableWidget(0, 5)
        self.table.verticalHeader().hide()
        self.table.setHorizontalHeaderLabels(("Dùng", "Mốc", "Whisper", "Chữ OCR", "Đối chiếu"))
        for col in (0, 1, 4):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeToContents)
        for col in (2, 3):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.Stretch)
        self.table.itemChanged.connect(self.review_changed)
        review.addWidget(self.table, 1)
        actions = FlowLayout()
        self.add_button(actions, "Quay lại vùng đọc", self.back)
        self.apply_button = self.add_button(actions, "Dịch lại các đoạn đã chọn", self.apply, kind="primary")
        review.addLayout(actions)
        self.stack.addWidget(compare)

        self.note = widgets.muted_label("")
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.PlainText)
        layout.addWidget(self.note)
        footer = FlowLayout()
        self.cancel_task = self.add_button(footer, "Hủy tác vụ", self.cancel_requested)
        self.cancel_task.hide()
        self.close_button = self.add_button(footer, "Đóng", self.reject)
        layout.addLayout(footer)
        available = self.screen().availableGeometry()
        self.resize(min(940, available.width() - 38), min(560, available.height() - 64))

    @staticmethod
    def add_button(layout, label, action, **kwargs):
        button = widgets.button(label, **kwargs)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    @staticmethod
    def time_input(layout, label, stamp):
        text = widgets.muted_label(label)
        field = QLineEdit(format_timestamp(stamp))
        field.setAccessibleName(label)
        field.setMaximumWidth(116)
        text.setBuddy(field)
        layout.addWidget(text)
        layout.addWidget(field)
        return field

    def time(self, field):
        try:
            stamp = parse_stamp(field.text())
            if field.text().strip() == format_timestamp(self.project.duration):
                return self.project.duration
            if stamp <= self.project.duration:
                return stamp
        except ValueError:
            pass
        self.note.setText("Nhập mốc trong thời lượng video, ví dụ 04:48.7.")
        return None

    def show_start(self):
        if (stamp := self.time(self.start)) is not None:
            self.preview_requested.emit(min(stamp, max(0, self.project.duration - 0.1)))

    def display_frame(self, image, stamp):
        self.preview.set_image(image)
        self.stamp_label.setText(f"Khung tại {format_timestamp(stamp)}")
        self.note.clear()

    def scan(self):
        start, end = self.time(self.start), self.time(self.end)
        if start is not None and end is not None:
            if start < end:
                self.scan_requested.emit(self.preview.region, start, end)
            else:
                self.note.setText("Mốc kết thúc phải sau mốc bắt đầu.")

    def display_results(self, results):
        self.results = results
        self.table.blockSignals(True)
        self.table.setRowCount(len(results))
        for row, result in enumerate(results):
            flag = QTableWidgetItem()
            flag.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
            flag.setCheckState(Qt.Unchecked)
            self.table.setItem(row, 0, flag)
            source = self.project.segments[result.index]
            items = (format_timestamp(source.start), result.original, result.text, "")
            for col, text in enumerate(items, 1):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if col != 3:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(row, col, item)
            self.compare_row(row)
        self.table.blockSignals(False)
        self.apply_button.setEnabled(False)
        self.stack.setCurrentIndex(1)
        found = sum(bool(item.text) for item in results)
        self.note.setText(f"Đọc được chữ ở {found}/{len(results)} đoạn. Chọn dòng có chữ đúng để tiếp tục.")

    def compare_row(self, row):
        result = self.results[row]
        item = self.table.item(row, 3)
        text = item.text().strip()
        same = normalize(result.original) == normalize(text)
        usable = bool(text and not same)
        item.setToolTip(text)
        flag = self.table.item(row, 0)
        flag.setFlags(flag.flags() | Qt.ItemIsEnabled if usable else flag.flags() & ~Qt.ItemIsEnabled)
        if not usable:
            flag.setCheckState(Qt.Unchecked)
        status = self.table.item(row, 4)
        label = "Chưa đọc được" if not text else "Khớp" if same else "Khác Whisper"
        if text == result.text and result.confidence:
            label += f" · {result.confidence:.0%}"
            status.setToolTip(f"Đọc tại {format_timestamp(result.stamp)}")
        else:
            status.setToolTip("")
        status.setText(label)
        status.setBackground(QColor("#fff1da") if usable else QColor(Qt.transparent))

    def review_changed(self, item):
        if item.column() not in (0, 3):
            return
        self.table.blockSignals(True)
        self.compare_row(item.row())
        self.table.blockSignals(False)
        self.apply_button.setEnabled(bool(self.replacements()))

    def replacements(self):
        return {
            result.index: self.table.item(row, 3).text().strip()
            for row, result in enumerate(self.results)
            if self.table.item(row, 0).checkState() == Qt.Checked
        }

    def apply(self):
        if replacements := self.replacements():
            self.apply_requested.emit(replacements)

    def back(self):
        self.stack.setCurrentIndex(0)
        self.note.clear()

    def set_busy(self, value):
        self.busy = value
        self.stack.setEnabled(not value)
        self.close_button.setEnabled(not value)
        self.cancel_task.setVisible(value)

    def show_progress(self, update):
        if self.busy and update.stage == "preview":
            self.note.setText(" · ".join(filter(None, (update.label, update.detail))))

    def reject(self):
        if not self.busy:
            super().reject()
