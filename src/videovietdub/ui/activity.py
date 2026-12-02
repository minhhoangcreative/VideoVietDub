"""StatusBar: the bar at the bottom with the state icon, status title, message, progress and the step's next action."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QSizePolicy

from videovietdub.core import Progress
from videovietdub.ui import icons, theme, widgets
from videovietdub.ui.projectheader import ElideLabel
from videovietdub.ui.state import NAV_ORDER, STAGE_LABELS, StepId, UiState

STATE_ICONS = {
    "idle": ("circle-check", theme.SUCCESS),
    "done": ("circle-check", theme.SUCCESS),
    "waiting": ("circle-alert", theme.WARNING),
    "error": ("circle-x", theme.ERROR),
    "running": ("loader-circle", theme.PRIMARY),
}


class StatusBar(QFrame):
    cancel_clicked = Signal()
    navigate = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StatusBar")
        self.setFixedHeight(theme.STATUS_HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(theme.SPACING["xxl"], 0, theme.SPACING["xxl"], 0)
        layout.setSpacing(theme.SPACING["md"])

        self.state_icon = QLabel()
        self.state_icon.setFixedSize(20, 20)
        layout.addWidget(self.state_icon)
        self.status_label = ElideLabel("Sẵn sàng")
        self.status_label.setObjectName("Activity")
        self.status_label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        layout.addWidget(self.status_label)
        separator = widgets.divider(horizontal=False)
        separator.setFixedHeight(22)
        layout.addWidget(separator)
        self.detail_label = ElideLabel()
        self.detail_label.setObjectName("Muted")
        self.detail_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.detail_label, 1)

        self.progress = QProgressBar()
        self.progress.setMinimumWidth(96)
        self.progress.setMaximumWidth(320)
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.percent_label = QLabel()
        self.percent_label.setObjectName("Percent")
        layout.addWidget(self.percent_label)
        self.elapsed_label = widgets.muted_label("")
        layout.addWidget(self.elapsed_label)
        self.cancel_button = widgets.button("Hủy tác vụ", "x", kind="secondary")
        self.cancel_button.setProperty("kind", "compact")
        self.cancel_button.setMinimumHeight(36)
        self.cancel_button.clicked.connect(self.cancel_clicked)
        self.cancel_button.hide()
        layout.addWidget(self.cancel_button)

        self.prev_button = widgets.icon_button("chevron-left", "Về bước trước")
        self.next_button = widgets.button("", "arrow-right", kind="primary", trailing=True)
        self.prev_button.clicked.connect(self._go_back)
        self.next_button.clicked.connect(self._go_forward)
        layout.addWidget(self.prev_button)
        layout.addWidget(self.next_button)
        self._page = None
        self._tool_open = False
        self._state = UiState()
        self.show_progress(
            Progress("", "Sẵn sàng", detail="Dán liên kết video hoặc chọn video có sẵn trên máy để bắt đầu."), "idle"
        )

    # --- navigation ------------------------------------------------------------------------------

    def set_page(self, page):
        """Shows the ◀ / next-step buttons for ``page``; the first step has no ◀, the last no next."""
        self._page = page
        index = NAV_ORDER.index(page.step_id)
        self.prev_button.setVisible(not self._tool_open and index > 0)
        self.next_button.setVisible(not self._tool_open and index + 1 < len(NAV_ORDER))
        self.apply_state(self._state)

    def set_tool_open(self, opened):
        self._tool_open = opened
        if self._page is not None:
            self.set_page(self._page)

    def _go_back(self):
        if self._page is not None:
            index = NAV_ORDER.index(self._page.step_id)
            if index > 0:
                self.navigate.emit(NAV_ORDER[index - 1])

    def _go_forward(self):
        if self._page is not None:
            index = NAV_ORDER.index(self._page.step_id)
            if index + 1 < len(NAV_ORDER):
                self.navigate.emit(NAV_ORDER[index + 1])

    # --- status -----------------------------------------------------------------------------------

    def show_progress(self, update: Progress, state="running"):
        """Mirrors the former progress bar: indeterminate while connecting or loading, else a percentage."""
        self.status_label.set_text(update.label)
        self.detail_label.set_text(update.detail)
        name, color = STATE_ICONS.get(state, STATE_ICONS["running"])
        self.state_icon.setPixmap(icons.pixmap(name, color, 20))
        busy = state == "running"
        self.progress.setVisible(busy or update.ratio is not None)
        if busy and update.ratio is None:
            self.percent_label.setText("Đang chạy")
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 100)
            value = max(0, min(100, (update.ratio or 0) * 100))
            self.progress.setValue(round(value))
            self.percent_label.setText(f"{int(value)}%" if update.ratio is not None else "")
        self.cancel_button.setVisible(busy and self._state.cancel_available)

    def set_elapsed(self, text):
        self.elapsed_label.setText(text)

    def apply_state(self, state: UiState):
        self._state = state
        if self._page is not None:
            index = NAV_ORDER.index(self._page.step_id) + 1
            if index < len(NAV_ORDER):
                step = NAV_ORDER[index]
                label = "Duyệt bản dịch" if step == StepId.REVIEW and not state.dubbing_enabled else STAGE_LABELS[step]
                self.next_button.setText(label)
                self.next_button.setToolTip(f"Đến {label}")
        self.cancel_button.setVisible(state.cancel_available)
        # Same rule as the sidebar: pages can be browsed freely, only a running task blocks navigation.
        self.prev_button.setEnabled(not state.busy)
        self.next_button.setEnabled(not state.busy)


# Older name kept for call sites that still talk about the activity strip.
ActivityStrip = StatusBar
