"""A layout that wraps its widgets at the available width, like a line of text. Ported from Qt's FlowLayout example."""

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QWidget, QWidgetItem


class FlowLayout(QLayout):
    def __init__(self, parent=None, margin=0, h_spacing=6, v_spacing=6):
        super().__init__(parent)
        self._items = []
        self._stretches = []
        self._h = h_spacing
        self._v = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def add_widget(self, widget: QWidget, stretch=0):
        self.addChildWidget(widget)
        self._items.append(QWidgetItem(widget))
        self._stretches.append(stretch)

    def addItem(self, item):
        self._items.append(item)
        self._stretches.append(0)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            self._stretches.pop(index)
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def rows(self, width):
        """Groups of item indexes that share a row for ``width`` (excluding margins); pure, for tests."""
        available = width - self.contentsMargins().left() - self.contentsMargins().right()
        rows, current, used = [], [], 0
        for index, item in enumerate(self._items):
            item_width = item.sizeHint().width()
            if current and used + self._h + item_width > available:
                rows.append(current)
                current, used = [], 0
            if current:
                used += self._h
            current.append(index)
            used += item_width
        if current:
            rows.append(current)
        return rows

    def _do_layout(self, rect, test_only):
        rows = self.rows(rect.width())
        y = rect.y() + self.contentsMargins().top()
        for row in rows:
            line = [self._items[index] for index in row]
            height = max(item.sizeHint().height() for item in line)
            stretch_total = sum(self._stretches[index] for index in row)
            used = sum(item.sizeHint().width() for item in line) + self._h * (len(line) - 1)
            available = rect.width() - self.contentsMargins().left() - self.contentsMargins().right()
            extra = max(0, available - used)
            x = rect.x() + self.contentsMargins().left()
            for index in row:
                item = self._items[index]
                hint = item.sizeHint()
                width = hint.width()
                if stretch_total:
                    width += extra * self._stretches[index] // stretch_total
                if not test_only:
                    item.setGeometry(QRect(QPoint(x, y), QSize(width, height)))
                x += width + self._h
            y += height + self._v
        return y - rect.y() - self._v + self.contentsMargins().bottom()
