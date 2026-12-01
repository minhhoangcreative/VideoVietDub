"""StepPage: a scrollable page with a title, a content area and ◀ / ▶ navigation between steps."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from videovietdub.ui import theme
from videovietdub.ui.state import STAGE_LABELS, STAGE_ORDER, UiState


def make_combo(label, items=(), parent=None):
    """A caption above a read-only combo box; returns (container, combo)."""
    container = QWidget(parent)
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(2)
    caption = QLabel(label)
    caption.setObjectName("Muted")
    combo = QComboBox()
    combo.addItems(list(items))
    combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
    combo.setMinimumContentsLength(7)
    combo.setMaximumWidth(theme.px(combo, 275))
    layout.addWidget(caption)
    layout.addWidget(combo)
    return container, combo


def make_textbox(read_only=False, lines=4):
    box = QPlainTextEdit()
    box.setReadOnly(read_only)
    box.setMinimumHeight(theme.px(box, 22 * lines))
    box.setUndoRedoEnabled(not read_only)
    return box


def make_table():
    table = QTableView()
    table.setAlternatingRowColors(True)
    table.setWordWrap(False)
    table.setTextElideMode(Qt.ElideRight)
    table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setStretchLastSection(False)
    table.setShowGrid(False)
    return table


def text_width(widget, text, minimum=0):
    return max(theme.px(widget, minimum), QFontMetrics(widget.font()).horizontalAdvance(text) + theme.px(widget, 16))


class StepPage(QScrollArea):
    navigate = Signal(str)

    def __init__(self, step_id, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.step_id = step_id
        self.title = STAGE_LABELS[step_id]
        self.state = UiState()

        self.body = QWidget()
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(theme.px(self, 18), theme.px(self, 14), theme.px(self, 18), theme.px(self, 12))
        layout.setSpacing(theme.px(self, 10))

        self.heading = QLabel(self.title)
        self.heading.setObjectName("Section")
        self.subtitle = QLabel()
        self.subtitle.setObjectName("Muted")
        self.subtitle.setWordWrap(True)
        layout.addWidget(self.heading)
        layout.addWidget(self.subtitle)

        self.content = QFrame()
        self.content.setObjectName("Card")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(
            theme.px(self, 16), theme.px(self, 12), theme.px(self, 16), theme.px(self, 12)
        )
        self.content_layout.setSpacing(theme.px(self, 10))
        layout.addWidget(self.content, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self.prev_button = QPushButton()
        self.next_button = QPushButton()
        index = STAGE_ORDER.index(step_id)
        if index > 0:
            self.prev_button.setText(f"◀  {STAGE_LABELS[STAGE_ORDER[index - 1]]}")
            self.prev_button.clicked.connect(lambda: self.navigate.emit(STAGE_ORDER[index - 1]))
        else:
            self.prev_button.hide()
        if index + 1 < len(STAGE_ORDER):
            self.next_button.setText(f"{STAGE_LABELS[STAGE_ORDER[index + 1]]}  ▶")
            self.next_button.clicked.connect(lambda: self.navigate.emit(STAGE_ORDER[index + 1]))
        else:
            self.next_button.hide()
        footer.addWidget(self.prev_button)
        footer.addWidget(self.next_button)
        layout.addLayout(footer)
        self.setWidget(self.body)

    def set_context(self, state: UiState):
        """Called whenever the shared state changes; subclasses override apply_state for their controls."""
        self.state = state
        self.apply_state(state)

    def apply_state(self, state: UiState):
        self.prev_button.setEnabled(not state.busy)
        self.next_button.setEnabled(not state.busy)

    def show_event(self):
        """Called by the window each time the page becomes visible."""
