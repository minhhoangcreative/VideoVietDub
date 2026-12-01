"""The strip under the pages: current status, progress, elapsed time and the cancel button."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy, QVBoxLayout

from videovietdub.core import Progress
from videovietdub.ui import theme
from videovietdub.ui.state import UiState


class ActivityStrip(QFrame):
    cancel_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.px(self, 16), theme.px(self, 8), theme.px(self, 16), theme.px(self, 8))
        layout.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(theme.px(self, 10))
        self.status_label = QLabel("Sẵn sàng")
        self.status_label.setObjectName("Activity")
        self.status_label.setWordWrap(True)
        self.status_label.setMinimumWidth(theme.px(self, 180))
        row.addWidget(self.status_label, 1)
        self.progress = QProgressBar()
        self.progress.setMinimumWidth(theme.px(self, 120))
        self.progress.setMaximumWidth(theme.px(self, 220))
        self.progress.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.progress.setTextVisible(False)
        self.progress.hide()
        row.addWidget(self.progress)
        self.percent_label = QLabel()
        self.percent_label.setObjectName("Percent")
        row.addWidget(self.percent_label)
        self.elapsed_label = QLabel()
        self.elapsed_label.setObjectName("Muted")
        row.addWidget(self.elapsed_label)
        self.cancel_button = theme.compact(QPushButton("Hủy tác vụ"))
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel_clicked)
        row.addWidget(self.cancel_button)
        layout.addLayout(row)
        self.detail_label = QLabel()
        self.detail_label.setObjectName("Muted")
        self.detail_label.setWordWrap(True)
        layout.addWidget(self.detail_label)

    def show(self, update: Progress, state="running"):
        """Mirrors the former progress bar: indeterminate while connecting or loading, else a percentage."""
        self.status_label.setText(update.label)
        self.detail_label.setText(update.detail)
        if state == "running" or update.ratio is not None:
            self.progress.show()
        else:
            self.progress.hide()
        if update.ratio is None and state == "running":
            self.percent_label.setText("Đang chạy")
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 100)
            value = max(0, min(100, (update.ratio or 0) * 100))
            self.progress.setValue(round(value))
            self.percent_label.setText(f"{int(value)}%" if update.ratio is not None else "")

    def set_elapsed(self, text):
        self.elapsed_label.setText(text)

    def apply_state(self, state: UiState):
        self.cancel_button.setEnabled(state.cancel_available)
