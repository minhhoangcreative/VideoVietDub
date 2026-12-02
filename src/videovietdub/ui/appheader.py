"""AppHeader: the white bar under the title bar with the logo, the app name and the window-level actions."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel

from videovietdub.ui import branding, theme, widgets


class AppHeader(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Header")
        self.setFixedHeight(theme.HEADER_HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(theme.SPACING["md"], 0, theme.SPACING["md"], 0)
        layout.setSpacing(theme.SPACING["sm"])

        self.sidebar_button = widgets.icon_button("list-video", "Ẩn menu các bước")
        self.sidebar_button.setAccessibleName("Ẩn menu các bước")
        self.sidebar_button.setCheckable(True)
        self.sidebar_button.setChecked(True)
        layout.addWidget(self.sidebar_button)

        logo = QLabel()
        logo.setPixmap(branding.logo(32))
        logo.setFixedSize(32, 32)
        layout.addWidget(logo)
        name = QLabel(branding.APP_NAME)
        name.setObjectName("AppName")
        layout.addWidget(name)
        layout.addStretch(1)

        self.new_window_button = widgets.button("Cửa sổ mới", "square-plus")
        self.recent_button = widgets.button("Mở dự án", "folder-open")
        self.batch_button = widgets.button("Hàng đợi", "list-video")
        self.settings_button = widgets.button("Cài đặt", "settings")
        self.logs_button = widgets.button("Nhật ký", "file-text")
        for button in (
            self.new_window_button,
            self.recent_button,
            self.batch_button,
            self.settings_button,
            self.logs_button,
        ):
            layout.addWidget(button)

    def set_enabled(self, enabled):
        for button in (self.new_window_button, self.recent_button, self.batch_button, self.settings_button):
            button.setEnabled(enabled)
