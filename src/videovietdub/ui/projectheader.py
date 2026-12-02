"""ProjectHeader: "Dự án hiện tại", the project title with a rename button and the metadata line."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from videovietdub.ui import icons, theme, widgets

EMPTY_TITLE = "Chưa có dự án"
EMPTY_HINT = "Dán liên kết video hoặc chọn video có sẵn trên máy để bắt đầu."


def metadata_html(language, duration, segments, pending=0):
    """The metadata line as rich text with inline icons (data URLs, so nothing touches the disk)."""

    def piece(name, text):
        url = icons.data_url(name, theme.MUTED)
        return f'<img src="{url}" width="16" height="16" style="vertical-align:middle"> {text}'

    bar = f' <span style="color:{theme.BORDER}">|</span> '
    pending_part = f' <span style="color:{theme.WARNING}">· {pending} đoạn chưa có bản dịch</span>' if pending else ""
    return (
        f"{piece('languages', 'Ngôn ngữ chính: ' + escape(language))}{bar}"
        f"{piece('clock', escape(duration))}{bar}"
        f"{piece('list-video', f'{segments} đoạn' + pending_part)}"
    )


class ElideLabel(QLabel):
    """A single-line label that elides its text in the middle and shows the full text as a tooltip."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full_text = ""
        self.set_text(text)

    def set_text(self, text):
        self._full_text = text
        self.setToolTip(text)
        self._elide()
        self.updateGeometry()

    def sizeHint(self):
        margins = self.contentsMargins()
        return QSize(
            self.fontMetrics().horizontalAdvance(self._full_text) + margins.left() + margins.right() + 2,
            super().sizeHint().height(),
        )

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def full_text(self):
        return self._full_text

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        metrics = self.fontMetrics()
        available = max(0, self.contentsRect().width())
        self.setText(metrics.elidedText(self._full_text, Qt.ElideRight, available))


class ProjectHeader(QWidget):
    rename_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.SPACING["lg"], theme.SPACING["xs"], theme.SPACING["lg"], theme.SPACING["xs"])
        layout.setSpacing(0)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.title_label = ElideLabel(EMPTY_TITLE)
        self.title_label.setObjectName("Title")
        self.title_label.setMinimumWidth(120)
        title_row.addWidget(self.title_label, 1)
        self.rename_button = widgets.icon_button("pencil", "Đổi tên dự án")
        self.rename_button.clicked.connect(self.rename_requested)
        self.rename_button.hide()
        title_row.addWidget(self.rename_button, 0, Qt.AlignVCenter)
        layout.addLayout(title_row)

        self.metadata_label = QLabel(EMPTY_HINT)
        self.metadata_label.setObjectName("Muted")
        self.metadata_label.setTextFormat(Qt.RichText)
        self.metadata_label.setWordWrap(True)
        self.metadata_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.metadata_label)

    def set_project_title(self, title):
        self.title_label.set_text(title or EMPTY_TITLE)
        self.rename_button.setVisible(bool(title))

    def set_metadata(self, html):
        self.metadata_label.setText(html or EMPTY_HINT)
