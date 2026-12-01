"""The main window: app header on top, then the workflow sidebar beside the project header, pages and status bar."""

from __future__ import annotations

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QMainWindow, QStackedWidget, QVBoxLayout, QWidget

from videovietdub.ui import theme
from videovietdub.ui.activity import ActivityStrip
from videovietdub.ui.appheader import AppHeader
from videovietdub.ui.projectheader import ProjectHeader
from videovietdub.ui.sidebar import StepSidebar
from videovietdub.ui.state import StepId, navigation_step

APP_TITLE = "Lồng tiếng Việt"


class MainWindow(QMainWindow):
    def __init__(self, offset=0, parent=None):
        super().__init__(parent)
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(theme.MINIMUM_SIZE[0], theme.MINIMUM_SIZE[1])
        self.offset = offset
        self.pages = {}

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.header = AppHeader()
        root.addWidget(self.header)

        body = QWidget()
        row = QHBoxLayout(body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.sidebar = StepSidebar()
        row.addWidget(self.sidebar)
        self.header.sidebar_button.toggled.connect(self.set_sidebar_visible)
        right = QWidget()
        column = QVBoxLayout(right)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.project_header = ProjectHeader()
        column.addWidget(self.project_header)
        self.stack = QStackedWidget()
        column.addWidget(self.stack, 1)
        self.activity = ActivityStrip()
        row.addWidget(right, 1)
        root.addWidget(body, 1)
        root.addWidget(self.activity)
        self.setCentralWidget(central)
        self.sidebar.set_current(StepId.SOURCE)
        self.place(offset)

    # --- header / project header accessors (names kept for the controller and tests) ----------------------

    @property
    def new_window_button(self):
        return self.header.new_window_button

    @property
    def recent_button(self):
        return self.header.recent_button

    @property
    def settings_button(self):
        return self.header.settings_button

    @property
    def title_label(self):
        return self.project_header.title_label

    @property
    def metadata_label(self):
        return self.project_header.metadata_label

    # --- pages ------------------------------------------------------------------------------------------

    def add_page(self, page):
        self.stack.addWidget(page)
        self.pages[page.step_id] = page
        if self.stack.count() == 1:
            self.stack.setCurrentWidget(page)
            self.activity.set_page(page)

    def page(self, step_id):
        return self.pages[navigation_step(step_id)]

    def show_page(self, step_id):
        step_id = navigation_step(step_id)
        page = self.pages[step_id]
        self.stack.setCurrentWidget(page)
        self.sidebar.set_current(step_id)
        self.activity.set_page(page)
        page.show_event()
        return page

    def set_sidebar_visible(self, visible):
        self.sidebar.setVisible(visible)
        hint = "Ẩn menu các bước" if visible else "Hiện menu các bước"
        self.header.sidebar_button.setToolTip(hint)
        self.header.sidebar_button.setAccessibleName(hint)

    def current_page(self):
        return self.stack.currentWidget()

    # --- project header ------------------------------------------------------------------------------

    def set_project_title(self, title):
        self.project_header.set_project_title(title)
        name = title if len(title) <= 60 else title[:59] + "…"
        self.setWindowTitle(f"{name} · {APP_TITLE}" if title else APP_TITLE)

    def set_metadata(self, html):
        self.project_header.set_metadata(html)

    def set_enabled(self, enabled):
        """Disables the header buttons and sidebar while a task runs."""
        self.header.set_enabled(enabled)
        self.sidebar.set_enabled(enabled)

    # --- geometry --------------------------------------------------------------------------------------

    def place(self, offset):
        """Centres the window on the primary screen, shifting each further window a little."""
        available = QGuiApplication.primaryScreen().availableGeometry()
        width = min(theme.WINDOW_SIZE[0], available.width() - 40)
        height = min(theme.WINDOW_SIZE[1], available.height() - 60)
        shift = 26 * (offset % 6)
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
