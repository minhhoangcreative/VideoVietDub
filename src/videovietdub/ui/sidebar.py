"""The left sidebar: a progress rail with one entry per pipeline step (icon, title, subtitle, state)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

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
ICON_SIZE = 22


class StepIcon(QWidget):
    def __init__(self, step_id, parent):
        super().__init__(parent)
        self.name = STEP_ICONS[step_id]
        self.active = False
        self.setFixedSize(ICON_SIZE, ICON_SIZE)

    def paintEvent(self, event):
        color = theme.PRIMARY if self.active else theme.MUTED
        with QPainter(self) as painter:
            icons.icon(self.name, color, ICON_SIZE).paint(painter, self.rect())


class RailNode(QWidget):
    def __init__(self, index, parent):
        super().__init__(parent)
        self.number = str(index + 1)
        self.state = StepState.IDLE
        self.active = False
        self.angle = 0
        self.setFixedSize(NODE_SIZE, NODE_SIZE)
        self.timer = QTimer(self)
        self.timer.setInterval(90)
        self.timer.timeout.connect(self.advance)

    def set_state(self, state, active):
        self.state = state
        self.active = active
        if state == StepState.RUNNING:
            if not self.timer.isActive():
                self.angle = 0
                self.timer.start()
        else:
            self.timer.stop()
        self.update()

    def advance(self):
        self.angle = (self.angle - 45) % 360
        self.update()

    def paintEvent(self, event):
        bounds = QRectF(self.rect())
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(theme.SIDEBAR_BG))
            painter.drawEllipse(bounds.adjusted(2, 2, -2, -2))
            if self.state == StepState.RUNNING:
                painter.setPen(QPen(QColor(theme.PRIMARY), 2, Qt.SolidLine, Qt.RoundCap))
                painter.drawArc(bounds.adjusted(5, 5, -5, -5), self.angle * 16, 270 * 16)
            elif self.state == StepState.ERROR:
                icons.icon("circle-alert", theme.ERROR, 24).paint(painter, self.rect().adjusted(2, 2, -2, -2))
            elif self.active:
                painter.setBrush(QColor(theme.PRIMARY))
                painter.drawEllipse(bounds.adjusted(2, 2, -2, -2))
                painter.setPen(QColor("#FFFFFF"))
                font = painter.font()
                font.setPixelSize(13)
                font.setWeight(QFont.Weight.Bold)
                painter.setFont(font)
                painter.drawText(bounds, Qt.AlignCenter, self.number)
            elif self.state == StepState.DONE:
                icons.icon("circle-check", theme.SUCCESS, 24).paint(painter, self.rect().adjusted(2, 2, -2, -2))
            else:
                waiting = self.state == StepState.WAITING
                color = QColor(theme.PRIMARY if waiting else theme.RAIL)
                painter.setPen(QPen(color, 2))
                painter.setBrush(color if waiting else Qt.NoBrush)
                painter.drawEllipse(bounds.adjusted(4.5, 4.5, -4.5, -4.5))


class StepItem(QFrame):
    clicked = Signal(str)

    def __init__(self, step_id, name, index, parent=None):
        super().__init__(parent)
        self.step_id = step_id
        self.setObjectName("NavItem")
        self.setCursor(Qt.PointingHandCursor)
        self._state = StepState.IDLE
        self.active = False

        layout = QGridLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setHorizontalSpacing(8)
        layout.setVerticalSpacing(0)
        layout.setColumnStretch(2, 1)

        self.node = RailNode(index, self)
        self.icon_label = StepIcon(step_id, self)
        self.name_label = QLabel(name)
        self.name_label.setObjectName("StepName")
        self.subtitle = STEP_SUBTITLES[step_id]
        self.state_label = QLabel(self.subtitle)
        self.state_label.setObjectName("NavSubtitle")
        self.state_label.setWordWrap(True)
        layout.addWidget(self.node, 0, 0, Qt.AlignCenter)
        layout.addWidget(self.icon_label, 0, 1, Qt.AlignCenter)
        layout.addWidget(self.name_label, 0, 2)
        layout.addWidget(self.state_label, 1, 2)
        self.set_state(StepState.IDLE)

    @property
    def state(self):
        return self._state

    def node_center(self):
        return self.node.mapTo(self.parentWidget(), QPoint(self.node.width() // 2, self.node.height() // 2))

    def set_state(self, state):
        self._state = state
        self.node.set_state(state, self.active)
        self.name_label.setProperty("active", self.active)
        self.name_label.style().unpolish(self.name_label)
        self.name_label.style().polish(self.name_label)
        self.icon_label.active = self.active
        self.icon_label.update()
        description = self.subtitle if state in (StepState.IDLE, StepState.DONE) else STATE_TEXT[state]
        self.state_label.setText(description)
        self.setToolTip(f"{self.name_label.text()} · {description}")
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.active:
            start = self.icon_label.x() - 5
            with QPainter(self) as painter:
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(theme.PRIMARY_LIGHT))
                radius = theme.RADIUS_NAV
                painter.drawRoundedRect(QRectF(start, 0, self.width() - start, self.height()), radius, radius)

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
        layout.setContentsMargins(0, 0, 1, 0)
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rail = SidebarRail()
        self.scroll.setWidget(self.rail)
        layout.addWidget(self.scroll)

        items_layout = QVBoxLayout(self.rail)
        items_layout.setContentsMargins(12, 14, 12, 12)
        items_layout.setSpacing(3)
        self.items = self.rail.items
        for index, step_id in enumerate(NAV_ORDER):
            item = StepItem(step_id, STAGE_LABELS[step_id], index)
            item.clicked.connect(self.navigate)
            items_layout.addWidget(item)
            self.items[step_id] = item
        items_layout.addStretch(1)
        self._current = None

    def set_states(self, states, *, dubbing_enabled=True):
        for step_id, item in self.items.items():
            state = states.get(step_id, StepState.IDLE)
            if step_id == StepId.REVIEW:
                item.name_label.setText(STAGE_LABELS[step_id] if dubbing_enabled else "Duyệt bản dịch")
                item.subtitle = STEP_SUBTITLES[step_id] if dubbing_enabled else "Sửa và duyệt phụ đề Việt"
                state = review_badge(state, states.get(StepId.VOICE, StepState.IDLE), dubbing_enabled=dubbing_enabled)
            elif step_id == StepId.EXPORT:
                item.subtitle = STEP_SUBTITLES[step_id] if dubbing_enabled else "Xuất video và phụ đề Việt"
            item.set_state(state)
        self.rail.update()

    def set_current(self, step_id):
        if self._current == step_id:
            return
        self._current = step_id
        for key, item in self.items.items():
            item.set_current(key == step_id)
        if step_id in self.items:
            self.scroll.ensureWidgetVisible(self.items[step_id], 0, 6)

    def set_enabled(self, enabled):
        for item in self.items.values():
            item.setEnabled(enabled)

    @property
    def current(self):
        return self._current


class SidebarRail(QWidget):
    def __init__(self):
        super().__init__()
        self.items = {}

    def paintEvent(self, event):
        """The rail behind the nodes (green under completed steps) and a faint wave in the lower corner."""
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(event.rect(), QColor(theme.SIDEBAR_BG))
        for upper, lower in zip(NAV_ORDER, NAV_ORDER[1:], strict=False):
            start = self.items[upper].node_center()
            end = self.items[lower].node_center()
            done = self.items[upper].state == StepState.DONE
            painter.setPen(QPen(QColor(theme.SUCCESS if done else theme.RAIL), 2))
            painter.drawLine(start, end)
        painter.setClipRect(self.rect().adjusted(0, self.items[NAV_ORDER[-1]].geometry().bottom() + 5, 0, 0))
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
