"""The main window: sidebar on the left, header + stacked pages + activity strip on the right."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from videovietdub.ui import theme
from videovietdub.ui.activity import ActivityStrip
from videovietdub.ui.sidebar import StepSidebar
from videovietdub.ui.state import StepId

APP_TITLE = "Lồng tiếng Việt"
PREFERRED_SIZE = (1180, 760)
MINIMUM_SIZE = (760, 520)


class MainWindow(QMainWindow):
    def __init__(self, offset=0, parent=None):
        super().__init__(parent)
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(theme.px(self, MINIMUM_SIZE[0]), theme.px(self, MINIMUM_SIZE[1]))
        self.offset = offset
        self.pages = {}

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.sidebar = StepSidebar()
        root.addWidget(self.sidebar)
        right = QWidget()
        column = QVBoxLayout(right)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(theme.px(self, 18), theme.px(self, 10), theme.px(self, 14), theme.px(self, 8))
        header_layout.setSpacing(theme.px(self, 8))
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.title_label = QLabel("Chưa có bản dịch")
        self.title_label.setObjectName("Section")
        self.title_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.metadata_label = QLabel()
        self.metadata_label.setObjectName("Muted")
        self.metadata_label.setWordWrap(True)
        self.metadata_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        titles.addWidget(self.title_label)
        titles.addWidget(self.metadata_label)
        header_layout.addLayout(titles, 1)
        self.new_window_button = QPushButton("Cửa sổ mới")
        self.recent_button = QPushButton("Mở dự án")
        self.settings_button = QPushButton("Cài đặt")
        for button in (self.new_window_button, self.recent_button, self.settings_button):
            header_layout.addWidget(button)
        column.addWidget(header)

        self.stack = QStackedWidget()
        column.addWidget(self.stack, 1)
        self.activity = ActivityStrip()
        column.addWidget(self.activity)
        root.addWidget(right, 1)
        self.setCentralWidget(central)
        self.sidebar.set_current(StepId.SOURCE)
        self.place(offset)

    def add_page(self, page):
        self.stack.addWidget(page)
        self.pages[page.step_id] = page
        if self.stack.count() == 1:
            self.stack.setCurrentWidget(page)

    def page(self, step_id):
        return self.pages[step_id]

    def show_page(self, step_id):
        page = self.pages[step_id]
        self.stack.setCurrentWidget(page)
        self.sidebar.set_current(step_id)
        page.show_event()
        return page

    def current_page(self):
        return self.stack.currentWidget()

    def set_project_title(self, title):
        name = title if len(title) <= 60 else title[:59] + "…"
        self.title_label.setText(title or "Chưa có bản dịch")
        self.setWindowTitle(f"{name} · {APP_TITLE}" if title else APP_TITLE)
        self.title_label.setToolTip(title)

    def set_metadata(self, text):
        self.metadata_label.setText(text)

    def set_enabled(self, enabled):
        """Disables the header buttons and sidebar while a task runs."""
        for button in (self.new_window_button, self.recent_button, self.settings_button):
            button.setEnabled(enabled)
        self.sidebar.set_enabled(enabled)

    def place(self, offset):
        """Centres the window on the primary screen, shifting each further window a little."""
        available = QGuiApplication.primaryScreen().availableGeometry()
        width = min(theme.px(self, PREFERRED_SIZE[0]), available.width() - theme.px(self, 40))
        height = min(theme.px(self, PREFERRED_SIZE[1]), available.height() - theme.px(self, 60))
        shift = theme.px(self, 26) * (offset % 6)
        x = available.x() + (available.width() - width) // 2 + shift
        y = available.y() + (available.height() - height) // 2 + shift
        x = max(available.x(), min(x, available.right() - width + 1))
        y = max(available.y(), min(y, available.bottom() - height + 1))
        self.resize(width, height)
        self.move(x, y)

    def closeEvent(self, event):
        studio = getattr(self, "studio", None)
        if studio is not None and not studio.close():
            event.ignore()
            return
        super().closeEvent(event)
