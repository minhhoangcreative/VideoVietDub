"""Shared building blocks of the design system: labels, buttons, icon squares, info banners, inputs, tables."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFontMetrics, QIcon, QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from videovietdub.ui import icons, theme

# --- Labels -----------------------------------------------------------------------------------------------


def field_label(text, parent=None):
    label = QLabel(text, parent)
    label.setObjectName("FieldLabel")
    return label


def caption(text, parent=None):
    label = QLabel(text, parent)
    label.setObjectName("Caption")
    return label


def muted_label(text, parent=None):
    label = QLabel(text, parent)
    label.setObjectName("Muted")
    return label


def page_title(text, parent=None):
    label = QLabel(text, parent)
    label.setObjectName("PageTitle")
    return label


def section_title(text, parent=None):
    label = QLabel(text, parent)
    label.setObjectName("Section")
    return label


def activity_label(text, parent=None):
    label = QLabel(text, parent)
    label.setObjectName("Activity")
    return label


# --- Buttons ----------------------------------------------------------------------------------------------


class TrailingIconButton(QPushButton):
    """A button whose icon follows the text, like "Chép lời →" in the status bar."""

    ICON_SIZE = 16
    ICON_INSET = 12
    TEXT_INSET = 8
    TEXT_GAP = 6

    def __init__(self, text="", icon_name="arrow-right", kind="primary", parent=None):
        super().__init__(text, parent)
        self.setProperty("kind", kind)
        self._icon = icons.button_icon(icon_name, kind, self.ICON_SIZE)
        self.setMinimumWidth(theme.px(self, 150))

    def text_rect(self, bounds):
        return bounds.adjusted(self.TEXT_INSET, 0, -(self.ICON_SIZE + self.ICON_INSET + self.TEXT_GAP), 0)

    def sizeHint(self):
        hint = super().sizeHint()
        insets = self.TEXT_INSET + self.ICON_SIZE + self.ICON_INSET + self.TEXT_GAP
        hint.setWidth(max(hint.width(), self.fontMetrics().horizontalAdvance(self.text()) + insets + 2))
        return hint

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        from PySide6.QtWidgets import QStyle, QStyleOptionButton

        option = QStyleOptionButton()
        self.initStyleOption(option)
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        option.text = ""
        option.icon = QIcon()
        self.style().drawControl(QStyle.ControlElement.CE_PushButtonBevel, option, painter, self)
        painter.setFont(self.font())
        painter.setPen(option.palette.color(QPalette.ColorRole.ButtonText))
        painter.drawText(self.text_rect(option.rect), Qt.AlignCenter, self.text())
        x = option.rect.right() - self.ICON_SIZE - self.ICON_INSET
        y = option.rect.center().y() - self.ICON_SIZE // 2
        self._icon.paint(painter, QRect(x, y, self.ICON_SIZE, self.ICON_SIZE))
        painter.end()


def button(text="", icon_name=None, kind="secondary", tooltip=None, parent=None, trailing=False):
    """A styled button. ``kind`` is primary (blue), secondary (white), ghost (icon only) or compact.

    ``trailing`` puts the icon after the text instead of before it.
    """
    if trailing and icon_name:
        result = TrailingIconButton(text, icon_name, kind, parent)
    else:
        result = QPushButton(text, parent)
        result.setProperty("kind", kind)
        if icon_name:
            result.setIcon(icons.button_icon(icon_name, kind))
            result.setIconSize(result.iconSize().expandedTo(result.iconSize()))
    if tooltip:
        result.setToolTip(tooltip)
    if kind == "primary":
        result.setDefault(True)
    return result


def icon_button(icon_name, tooltip, color=None, parent=None):
    result = QPushButton(parent)
    result.setProperty("kind", "ghost")
    result.setIcon(icons.icon(icon_name, color or theme.HEADING, 18))
    result.setToolTip(tooltip)
    result.setCursor(Qt.PointingHandCursor)
    return result


# --- Icon square, banners, dividers ----------------------------------------------------------------------------


def icon_square(icon_name, size=44, icon_size=22, parent=None):
    """A rounded light-blue square holding an icon; used in card headers."""
    frame = QFrame(parent)
    frame.setObjectName("IconSquare")
    frame.setFixedSize(size, size)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(0, 0, 0, 0)
    label = QLabel()
    label.setPixmap(icons.pixmap(icon_name, theme.PRIMARY, icon_size))
    label.setAlignment(Qt.AlignCenter)
    layout.addWidget(label)
    return frame


def info_banner(text="", kind="info", parent=None):
    """A light box with an outline icon and wrapping text; ``kind`` is "info" (blue) or "warning" (amber)."""
    frame = QFrame(parent)
    frame.setObjectName("InfoBanner" if kind == "info" else "WarningBanner")
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(12)
    icon = QLabel()
    icon.setPixmap(
        icons.pixmap(
            "info" if kind == "info" else "triangle-alert", theme.PRIMARY if kind == "info" else theme.WARNING, 20
        )
    )
    icon.setAlignment(Qt.AlignTop)
    icon.setFixedWidth(20)
    layout.addWidget(icon, 0, Qt.AlignTop)
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    layout.addWidget(label, 1)
    frame.label = label
    frame.icon_label = icon
    return frame


def set_banner(frame, text, kind="info"):
    frame.setObjectName("InfoBanner" if kind == "info" else "WarningBanner")
    frame.label.setText(text)
    color = theme.PRIMARY if kind == "info" else theme.WARNING
    frame.icon_label.setPixmap(icons.pixmap("info" if kind == "info" else "triangle-alert", color, 20))
    frame.style().unpolish(frame)
    frame.style().polish(frame)


def summary_box(parent=None):
    """A light grey rounded box for summaries; the caller adds widgets to ``box.box_layout``."""
    box = QFrame(parent)
    box.setObjectName("SummaryBox")
    box.box_layout = QVBoxLayout(box)
    box.box_layout.setContentsMargins(theme.SPACING["lg"], 14, theme.SPACING["lg"], 14)
    box.box_layout.setSpacing(4)
    return box


def icon_label(icon_name, color=None, size=18, parent=None):
    """A fixed-size label showing one icon (for rows that pair an icon with text)."""
    label = QLabel(parent)
    label.setPixmap(icons.pixmap(icon_name, color or theme.MUTED, size))
    label.setFixedSize(size, size)
    return label


def divider(horizontal=True, parent=None):
    frame = QFrame(parent)
    frame.setObjectName("Divider")
    frame.setProperty("row" if horizontal else "col", True)
    if horizontal:
        frame.setFixedHeight(1)
    else:
        frame.setFixedWidth(1)
    return frame


def card_header(icon_name, title, subtitle="", parent=None):
    """The heading row of a content card. Returns (row, title label, subtitle label)."""
    row = QWidget(parent)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(16)
    layout.addWidget(icon_square(icon_name), 0, Qt.AlignTop)
    texts = QVBoxLayout()
    texts.setSpacing(4)
    texts.setContentsMargins(0, 0, 0, 0)
    title_label = page_title(title)
    texts.addWidget(title_label)
    subtitle_label = muted_label(subtitle)
    subtitle_label.setWordWrap(True)
    texts.addWidget(subtitle_label)
    layout.addLayout(texts, 1)
    return row, title_label, subtitle_label


# --- Inputs --------------------------------------------------------------------------------------------------


def make_combo(label, items=(), parent=None, *, expand=False):
    """A caption above a read-only combo box; returns (container, combo). ``expand`` lets it fill a grid column."""
    container = QWidget(parent)
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    layout.addWidget(field_label(label))
    combo = QComboBox()
    combo.addItems(list(items))
    combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
    combo.setMinimumContentsLength(14 if expand else 7)
    if expand:
        combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    else:
        combo.setMaximumWidth(theme.px(combo, 275))
    layout.addWidget(combo)
    return container, combo


def make_line_edit(placeholder="", leading_icon=None, parent=None):
    """A 44px line edit; with ``leading_icon`` the icon sits inside the field on the left."""
    entry = QLineEdit(parent)
    entry.setPlaceholderText(placeholder)
    entry.setProperty("leadingIcon", leading_icon is not None)
    if leading_icon:
        entry.addAction(icons.icon(leading_icon, theme.MUTED, 18), QLineEdit.LeadingPosition)
    entry.setClearButtonEnabled(True)
    return entry


def make_textbox(read_only=False, lines=4, parent=None):
    box = QPlainTextEdit(parent)
    box.setReadOnly(read_only)
    box.setMinimumHeight(theme.px(box, 22 * lines))
    box.setUndoRedoEnabled(not read_only)
    return box


def make_table(parent=None):
    table = QTableView(parent)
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
    """Column width for ``text``: its advance plus the 10px cell padding on both sides and a little slack."""
    return max(theme.px(widget, minimum), QFontMetrics(widget.font()).horizontalAdvance(text) + theme.px(widget, 28))
