"""AppHeader: the white bar under the title bar with the logo, the app name and the window-level actions."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel

from videovietdub.ui import branding, theme, widgets

SUBTITLE = "Lồng tiếng Việt cho video từ nhiều nền tảng"


class AppHeader(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Header")
        self.setFixedHeight(theme.HEADER_HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(theme.SPACING["xxl"], 0, theme.SPACING["xxl"], 0)
        layout.setSpacing(theme.SPACING["lg"])

        logo = QLabel()
        logo.setPixmap(branding.logo(44))
        logo.setFixedSize(44, 44)
        layout.addWidget(logo)
        name = QLabel(branding.APP_NAME)
        name.setObjectName("AppName")
        layout.addWidget(name)
        separator = widgets.divider(horizontal=False)
        separator.setFixedHeight(28)
        layout.addWidget(separator)
        layout.addWidget(widgets.muted_label(SUBTITLE))
        layout.addStretch(1)

        self.new_window_button = widgets.button("Cửa sổ mới", "square-plus")
        self.recent_button = widgets.button("Mở dự án", "folder-open")
        self.settings_button = widgets.button("Cài đặt", "settings")
        buttons = (self.new_window_button, self.recent_button, self.settings_button)
        for index, button in enumerate(buttons):
            if index:
                layout.addSpacing(theme.SPACING["sm"])
            layout.addWidget(button)

    def set_enabled(self, enabled):
        for button in (self.new_window_button, self.recent_button, self.settings_button):
            button.setEnabled(enabled)
