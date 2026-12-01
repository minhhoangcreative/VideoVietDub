"""StepPage: a scrollable page holding one white ContentCard with an icon header, a title and a subtitle."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from videovietdub.ui import theme, widgets
from videovietdub.ui.sidebar import STEP_ICONS
from videovietdub.ui.state import STAGE_LABELS, UiState
from videovietdub.ui.widgets import make_combo, make_table, make_textbox, text_width  # noqa: F401  (re-exported)

__all__ = ["StepPage", "make_combo", "make_table", "make_textbox", "text_width"]


class StepPage(QScrollArea):
    navigate = Signal(str)

    def __init__(self, step_id, icon_name=None, subtitle="", parent=None, *, show_header=True):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.step_id = step_id
        self.title = STAGE_LABELS[step_id]
        self.icon_name = icon_name or STEP_ICONS[step_id]
        self.state = UiState()

        body = QWidget()
        body.setAutoFillBackground(True)
        palette = body.palette()
        palette.setColor(body.backgroundRole(), QColor(theme.APP_BG))
        body.setPalette(palette)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(theme.SPACING["md"], theme.SPACING["sm"], theme.SPACING["md"], theme.SPACING["sm"])
        layout.setSpacing(0)
        self.card = QFrame()
        self.card.setObjectName("Card")
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(
            theme.SPACING["md"], theme.SPACING["sm"], theme.SPACING["md"], theme.SPACING["md"]
        )
        card_layout.setSpacing(0)
        self.header_row, self.heading, self.subtitle = widgets.card_header(self.icon_name, self.title, subtitle)
        if show_header:
            card_layout.addWidget(self.header_row)
            card_layout.addSpacing(theme.SPACING["sm"])
            card_layout.addWidget(widgets.divider())
            card_layout.addSpacing(theme.SPACING["sm"])
        else:
            self.header_row.hide()
        self.content_layout = QVBoxLayout()
        self.content_layout.setSpacing(theme.SPACING["lg"])
        card_layout.addLayout(self.content_layout, 1)
        layout.addWidget(self.card, 1)
        self.setWidget(body)

    def set_context(self, state: UiState):
        """Called whenever the shared state changes; subclasses override apply_state for their controls."""
        self.state = state
        self.apply_state(state)

    def apply_state(self, state: UiState):
        """Navigation lives in the status bar; pages only enable or disable their own controls here."""

    def show_event(self):
        """Called by the window each time the page becomes visible."""
