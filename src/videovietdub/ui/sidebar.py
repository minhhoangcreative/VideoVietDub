"""The left sidebar: a progress rail with one entry per pipeline step (icon, title, subtitle, state)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from videovietdub.ui import icons, theme
from videovietdub.ui.state import NAV_ORDER, STAGE_LABELS, STATE_TEXT, StepId, StepState, review_badge

STEP_ICONS = {
    StepId.SOURCE: "link",
    StepId.TRANSCRIBE: "file-text",
    StepId.TRANSLATE: "languages",
    StepId.REVIEW: "square-pen",
    StepId.VOICE: "audio-lines",
    StepId.EXPORT: "download",
}
STEP_SUBTITLES = {
    StepId.SOURCE: "Chọn video và thiết lập dịch",
    StepId.TRANSCRIBE: "Trích xuất lời thoại từ video",
    StepId.TRANSLATE: "Dịch lời thoại sang tiếng Việt",
    StepId.REVIEW: "Sửa lời và nghe lồng tiếng",
    StepId.VOICE: "Tạo giọng đọc tiếng Việt",
    StepId.EXPORT: "Xuất video đã lồng tiếng",
}
NODE_SIZE = 28
RAIL_WIDTH = 28
ITEM_MARGIN = (12, 10, 12, 10)
ICON_SIZE = 24
NODE_TOP = ITEM_MARGIN[1] + (ICON_SIZE - NODE_SIZE) // 2  # the node centre lines up with the title row


def number_badge(number, color, size=NODE_SIZE, ratio=1.0):
    """A filled circle with the step number, for the active step."""
    side = round(size * ratio)
    pixmap = QPixmap(side, side)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHints(QPainter.Antialiasing)
    painter.setBrush(QColor(color))
    painter.setPen(Qt.NoPen)
    painter.drawEllipse(QRectF(1 * ratio, 1 * ratio, side - 2 * ratio, side - 2 * ratio))
    painter.setPen(QColor("#FFFFFF"))
    font = painter.font()
    font.setPixelSize(round(13 * ratio))
    font.setWeight(QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, side, side), Qt.AlignCenter, str(number))
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def ring(color, size=NODE_SIZE, ratio=1.0, filled=False):
    """An empty circle for pending steps (or a filled dot inside a ring when a step waits for the user)."""
    side = round(size * ratio)
    pixmap = QPixmap(side, side)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHints(QPainter.Antialiasing)
    painter.setPen(QPen(QColor(color), 2 * ratio))
    painter.setBrush(QColor(color) if filled else Qt.NoBrush)
    painter.drawEllipse(QRectF(4.5 * ratio, 4.5 * ratio, side - 9 * ratio, side - 9 * ratio))
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


class Spinner(QLabel):
    """A rotating loader icon for the running step."""

    def __init__(self, color, parent=None):
        super().__init__(parent)
        self._pixmaps = []
        for step in range(8):
            pixmap = icons.pixmap("loader-circle", color, NODE_SIZE - 8, ratio=icons.device_ratio())
            dpr = pixmap.devicePixelRatio()
            rotated = QPixmap(pixmap.size() * dpr)
            rotated.setDevicePixelRatio(dpr)
            rotated.fill(Qt.transparent)
            painter = QPainter(rotated)
            painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            painter.translate(rotated.width() / (2 * dpr), rotated.height() / (2 * dpr))
            painter.rotate(step * 45)
            painter.drawPixmap(QPointF(-pixmap.width() / 2, -pixmap.height() / 2), pixmap)
            painter.end()
            self._pixmaps.append(rotated)
        self._frame = 0
        self._timer = None
        self.setFixedSize(NODE_SIZE - 8, NODE_SIZE - 8)
        self.setPixmap(self._pixmaps[0])

    def start(self):
        if self._timer is None:
            from PySide6.QtCore import QTimer

            self._timer = QTimer(self)
            self._timer.setInterval(90)
            self._timer.timeout.connect(self._advance)
        self._timer.start()

    def stop(self):
        if self._timer is not None:
            self._timer.stop()

    def _advance(self):
        self._frame = (self._frame + 1) % len(self._pixmaps)
        self.setPixmap(self._pixmaps[self._frame])


def plain_node():
    label = QLabel()
    label.setFixedSize(NODE_SIZE, NODE_SIZE)
    label.setAlignment(Qt.AlignCenter)
    return label


class StepItem(QFrame):
    clicked = Signal(str)

    def __init__(self, step_id, name, index, parent=None):
        super().__init__(parent)
        self.step_id = step_id
        self.index = index
        self.setObjectName("NavItem")
        self.setCursor(Qt.PointingHandCursor)
        self._state = StepState.IDLE
        self.active = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(*ITEM_MARGIN)
        layout.setSpacing(10)

        # The rail column only holds the node; the sidebar paints the connecting line behind the items.
        rail = QVBoxLayout()
        rail.setContentsMargins(0, NODE_TOP, 0, 0)
        rail.setSpacing(0)
        self.rail_layout = rail
        self.node = plain_node()
        rail.addWidget(self.node, 0, Qt.AlignHCenter)
        rail.addStretch(1)
        rail_container = QFrame()
        rail_container.setFixedWidth(RAIL_WIDTH)
        rail_container.setLayout(rail)
        layout.addWidget(rail_container)

        content = QVBoxLayout()
        content.setContentsMargins(4, 0, 0, 0)
        content.setSpacing(2)
        icon_row = QHBoxLayout()
        icon_row.setSpacing(10)
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(ICON_SIZE, ICON_SIZE)
        icon_row.addWidget(self.icon_label)
        self.name_label = QLabel(name)
        self.name_label.setObjectName("StepName")
        icon_row.addWidget(self.name_label)
        icon_row.addStretch(1)
        content.addLayout(icon_row)
        self.state_label = QLabel(STEP_SUBTITLES[step_id])
        self.state_label.setObjectName("NavSubtitle")
        content.addWidget(self.state_label)
        layout.addLayout(content, 1)
        self.set_state(StepState.IDLE)

    @property
    def state(self):
        return self._state

    def _replace_node(self, node):
        """Swaps the rail node (label <-> spinner) in place so the rail line stays continuous."""
        index = self.rail_layout.indexOf(self.node)
        self.rail_layout.removeWidget(self.node)
        self.node.hide()
        self.node.deleteLater()
        self.node = node
        self.rail_layout.insertWidget(max(index, 0), node, 0, Qt.AlignHCenter)

    def node_center(self):
        """The node's centre in coordinates of the enclosing sidebar (for the painted rail)."""
        return self.node.mapTo(self.parentWidget(), QPoint(self.node.width() // 2, self.node.height() // 2))

    def set_state(self, state, connected_above=None):
        self._state = state
        ratio = icons.device_ratio()
        if state == StepState.RUNNING and not isinstance(self.node, Spinner):
            spinner = Spinner(theme.PRIMARY)
            spinner.start()
            self._replace_node(spinner)
        elif state != StepState.RUNNING and isinstance(self.node, Spinner):
            self.node.stop()
            self._replace_node(plain_node())
        if state == StepState.RUNNING:
            pass
        elif state == StepState.ERROR:
            self.node.setPixmap(icons.pixmap("circle-alert", theme.ERROR, NODE_SIZE - 4, ratio))
        elif self.active:
            self.node.setPixmap(number_badge(self.index + 1, theme.PRIMARY, ratio=ratio))
        elif state == StepState.DONE:
            self.node.setPixmap(icons.pixmap("circle-check", theme.SUCCESS, NODE_SIZE - 4, ratio))
        elif state == StepState.WAITING:
            self.node.setPixmap(ring(theme.PRIMARY, ratio=ratio, filled=True))
        else:
            self.node.setPixmap(ring(theme.RAIL, ratio=ratio))
        self.name_label.setProperty("active", self.active)
        self.name_label.style().unpolish(self.name_label)
        self.name_label.style().polish(self.name_label)
        color = theme.PRIMARY if self.active else theme.MUTED
        self.icon_label.setPixmap(icons.pixmap(STEP_ICONS[self.step_id], color, 22, ratio))
        description = STEP_SUBTITLES[self.step_id] if state in (StepState.IDLE, StepState.DONE) else STATE_TEXT[state]
        self.state_label.setText(description)
        self.setToolTip(f"{self.name_label.text()} · {STATE_TEXT[state]}")
        self.setProperty("active", self.active)
        self.style().unpolish(self)
        self.style().polish(self)

    def set_current(self, current):
        self.active = current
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
        self.setFixedWidth(theme.SIDEBAR_WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 20, 12, 12)
        layout.setSpacing(0)
        self.items = {}
        for index, step_id in enumerate(NAV_ORDER):
            item = StepItem(step_id, STAGE_LABELS[step_id], index)
            item.clicked.connect(self.navigate)
            layout.addWidget(item)
            self.items[step_id] = item
        layout.addStretch(1)
        self._current = None

    def set_states(self, states):
        for step_id, item in self.items.items():
            state = states.get(step_id, StepState.IDLE)
            if step_id == StepId.REVIEW:
                state = review_badge(state, states.get(StepId.VOICE, StepState.IDLE))
            item.set_state(state)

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

    def paintEvent(self, event):
        """The rail behind the nodes (green under completed steps) and a faint wave in the lower corner."""
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing)
        for upper, lower in zip(NAV_ORDER, NAV_ORDER[1:], strict=False):
            start = self.items[upper].node_center()
            end = self.items[lower].node_center()
            done = self.items[upper].state == StepState.DONE
            painter.setPen(QPen(QColor(theme.SUCCESS if done else theme.RAIL), 2))
            painter.drawLine(start, end)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(23, 86, 204, 14))
        width, height = self.width(), self.height()
        for offset in (0, 30):
            path = QPainterPath()
            path.moveTo(-20, height - 70 + offset)
            path.cubicTo(
                width * 0.3,
                height - 150 + offset,
                width * 0.6,
                height + 10 + offset,
                width + 20,
                height - 110 + offset,
            )
            path.lineTo(width + 20, height + 20)
            path.lineTo(-20, height + 20)
            painter.drawPath(path)
        painter.end()
