"""The left sidebar: the app name and one entry per pipeline step with its state."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout

from videovietdub.ui import theme
from videovietdub.ui.state import STAGES, STATE_TEXT, StepState

STEP_COLORS = {
    StepState.IDLE: (theme.NAVY, "#a6b9d9"),
    StepState.RUNNING: theme.STEP_ACTIVE,
    StepState.WAITING: theme.STEP_ACTIVE,
    StepState.DONE: theme.STEP_DONE,
    StepState.ERROR: theme.STEP_ERROR,
}


class StepItem(QFrame):
    clicked = Signal(str)

    def __init__(self, step_id, name, parent=None):
        super().__init__(parent)
        self.step_id = step_id
        self.setObjectName("Step")
        self.setCursor(Qt.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.px(self, 12), theme.px(self, 8), theme.px(self, 12), theme.px(self, 8))
        layout.setSpacing(2)
        self.name_label = QLabel(name)
        self.name_label.setObjectName("StepName")
        self.state_label = QLabel(STATE_TEXT[StepState.IDLE])
        self.state_label.setObjectName("StepState")
        layout.addWidget(self.name_label)
        layout.addWidget(self.state_label)
        self.current = False
        self.set_state(StepState.IDLE)

    def set_state(self, state):
        self._state = state
        background, ink = STEP_COLORS[state]
        border = theme.ACCENT if self.current else background
        self.setStyleSheet(
            f"QFrame#Step {{ background: {background}; border: 1px solid {border}; border-radius: 6px; }}"
            f"QFrame#Step QLabel {{ color: {ink}; }}"
        )
        self.state_label.setText(STATE_TEXT[state])

    @property
    def state(self):
        return self._state

    def set_current(self, current):
        self.current = current
        self.set_state(self._state)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            self.clicked.emit(self.step_id)
        super().mousePressEvent(event)


class StepSidebar(QFrame):
    navigate = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(theme.px(self, 224))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.px(self, 14), theme.px(self, 18), theme.px(self, 14), theme.px(self, 14))
        layout.setSpacing(theme.px(self, 8))
        brand = QLabel("Lồng tiếng Việt")
        brand.setObjectName("Brand")
        tagline = QLabel("Lồng tiếng Việt cho video YouTube và video trên máy")
        tagline.setObjectName("SidebarState")
        tagline.setWordWrap(True)
        layout.addWidget(brand)
        layout.addWidget(tagline)
        layout.addSpacing(theme.px(self, 14))
        self.items = {}
        for step_id, name in STAGES:
            item = StepItem(step_id, name)
            item.clicked.connect(self.navigate)
            layout.addWidget(item)
            self.items[step_id] = item
        layout.addStretch(1)
        self._current = None

    def set_states(self, states):
        for step_id, item in self.items.items():
            item.set_state(states.get(step_id, StepState.IDLE))

    def set_current(self, step_id):
        self._current = step_id
        for key, item in self.items.items():
            item.set_current(key == step_id)

    def set_enabled(self, enabled):
        for item in self.items.values():
            item.setEnabled(enabled)

    @property
    def current(self):
        return self._current
