"""Design tokens for the Modern Light Theme: colours, typography, spacing, shape and the style sheet.

Every size in this module is a *logical* pixel. Qt applies the Windows DPI scaling itself, so nothing here
multiplies by logicalDpiX() (doing both double-scales at 125%/150%).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

ICONS_DIR = Path(__file__).with_name("icons")

# --- Colour palette (Light) ---------------------------------------------------------------------------
APP_BG = "#F7F9FD"
SURFACE = "#FFFFFF"
SIDEBAR_BG = "#F3F7FF"
PRIMARY = "#1756CC"
PRIMARY_HOVER = "#1046B0"
PRIMARY_LIGHT = "#E4EDFF"
PRIMARY_PRESSED = "#D5E3FF"
HEADING = "#101D37"
BODY = "#344563"
MUTED = "#697994"
BORDER = "#D9E2F2"
SUCCESS = "#36AC56"
SUCCESS_LIGHT = "#E8F6EC"
WARNING = "#B45309"
WARNING_LIGHT = "#FFF4E0"
ERROR = "#C0392B"
ERROR_LIGHT = "#FDECEA"
DISABLED = "#E9EDF5"
ROW_ALT = "#F7F9FD"
READ_ONLY_BG = "#F5F8FD"
PENDING_INK = "#876015"
RAIL = "#C9D6EA"

# Legacy names kept so existing call sites keep working; they now point at the new palette.
BG, PAPER, INK = APP_BG, SURFACE, HEADING
ACCENT, LINE, NAVY, SOFT, HOVER, DISABLED_INK = PRIMARY, BORDER, HEADING, DISABLED, PRIMARY_LIGHT, MUTED
STEP_DONE = (SUCCESS_LIGHT, SUCCESS)
STEP_ERROR = (ERROR_LIGHT, ERROR)
STEP_ACTIVE = (PRIMARY_LIGHT, PRIMARY)

# --- Typography (Segoe UI) ----------------------------------------------------------------------------
FONT_FAMILY = "Segoe UI"
FONT_PX = {
    "app_name": 22,
    "page_title": 24,
    "section": 20,
    "label": 14,
    "body": 13.5,
    "secondary": 12.5,
    "button": 13.5,
    "title": 22,
    "activity": 13.5,
    "step": 14.5,
    "state": 12.5,
    "editor": 14,
}
FONT_WEIGHT = {
    "app_name": 700,
    "page_title": 700,
    "section": 600,
    "label": 600,
    "body": 400,
    "secondary": 400,
    "button": 500,
    "title": 700,
    "activity": 700,
    "step": 600,
    "state": 400,
    "editor": 400,
}

# --- Spacing & shape ----------------------------------------------------------------------------------
SPACING = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "xxl": 32}
CONTROL_HEIGHT = 44
BUTTON_HEIGHT = 40
COMPACT_HEIGHT = 32
RADIUS_CONTROL = 10
RADIUS_CARD = 14
RADIUS_NAV = 12
RADIUS_LOGO = 12
HEADER_HEIGHT = 54
SIDEBAR_WIDTH = 278
STATUS_HEIGHT = 58
WINDOW_SIZE = (1280, 820)
MINIMUM_SIZE = (760, 440)


def px(widget, size):
    """Logical pixels. Kept as a function so older call sites compile; never scales by DPI (Qt does that)."""
    return int(size)


def pt(pixels):
    """Converts a design size in px (at 96 dpi) to points for QFont/QSS."""
    return pixels * 72 / 96


def font(kind="body", bold=False):
    weight = 700 if bold else FONT_WEIGHT.get(kind, 400)
    return QFont(FONT_FAMILY, round(pt(FONT_PX.get(kind, FONT_PX["body"])) * 10) / 10, weight)


def _icon(name):
    return (ICONS_DIR / name).as_posix()


STYLESHEET = f"""
QMainWindow, QDialog {{ background: {APP_BG}; }}
QWidget {{ color: {BODY}; font-family: "{FONT_FAMILY}"; font-size: {pt(FONT_PX["body"])}pt; }}
QFrame#Header {{ background: {SURFACE}; border-bottom: 1px solid {BORDER}; }}
QFrame#Sidebar {{ background: {SIDEBAR_BG}; border-right: 1px solid {BORDER}; }}
QFrame#StatusBar {{ background: {SURFACE}; border-top: 1px solid {BORDER}; }}
QLabel#AppName {{ color: {HEADING}; font-size: {pt(FONT_PX["app_name"])}pt; font-weight: 700; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Caption {{ color: {MUTED}; font-size: {pt(FONT_PX["secondary"])}pt; }}
QLabel#PageTitle {{ color: {HEADING}; font-size: {pt(FONT_PX["page_title"])}pt; font-weight: 700; }}
QLabel#Title {{ color: {HEADING}; font-size: {pt(FONT_PX["title"])}pt; font-weight: 700; }}
QLabel#Section {{ color: {HEADING}; font-size: {pt(FONT_PX["section"])}pt; font-weight: 600; }}
QLabel#FieldLabel {{ color: {HEADING}; font-size: {pt(FONT_PX["label"])}pt; font-weight: 600; }}
QLabel#Activity {{ color: {HEADING}; font-size: {pt(FONT_PX["activity"])}pt; font-weight: 700; }}
QLabel#Percent {{ color: {PRIMARY}; font-size: {pt(FONT_PX["activity"])}pt; font-weight: 700; }}
QLabel#StepName {{ color: {HEADING}; font-size: {pt(FONT_PX["step"])}pt; font-weight: 600; }}
QLabel#StepState {{ color: {MUTED}; font-size: {pt(FONT_PX["state"])}pt; }}
QLabel#Error {{ color: {ERROR}; font-size: {pt(FONT_PX["secondary"])}pt; }}
QLabel#NavSubtitle {{ color: {MUTED}; font-size: {pt(FONT_PX["state"])}pt; }}
QFrame#Card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: {RADIUS_CARD}px; }}
QFrame#Card QPushButton, QFrame#Card QComboBox, QFrame#Card QLineEdit {{ background: {SURFACE}; }}
QFrame#Card QPushButton[kind="primary"] {{ background: {PRIMARY}; }}
QFrame#IconSquare {{ background: {PRIMARY_LIGHT}; border-radius: {RADIUS_CONTROL}px; }}
QFrame#InfoBanner {{ background: {PRIMARY_LIGHT}; border-radius: {RADIUS_CONTROL}px; }}
QFrame#InfoBanner QLabel {{ color: {HEADING}; background: transparent; }}
QFrame#WarningBanner {{ background: {WARNING_LIGHT}; border-radius: {RADIUS_CONTROL}px; }}
QFrame#WarningBanner QLabel {{ color: {WARNING}; background: transparent; }}
QFrame#SummaryBox {{ background: {ROW_ALT}; border: 1px solid {BORDER}; border-radius: {RADIUS_CONTROL}px; }}
QFrame#NavItem {{ background: transparent; border-radius: {RADIUS_NAV}px; }}
QFrame#NavItem QLabel {{ background: transparent; }}
QFrame#NavItem QLabel#StepName[active="true"] {{ color: {PRIMARY}; }}
QFrame#Divider[row="true"] {{ color: {BORDER}; background: {BORDER}; max-height: 1px; min-height: 1px; border: none; }}
QFrame#Divider[col="true"] {{ color: {BORDER}; background: {BORDER}; max-width: 1px; min-width: 1px; border: none; }}
QPushButton {{ min-height: {BUTTON_HEIGHT}px; padding: 0 16px; background: {SURFACE};
              border: 1px solid {BORDER}; border-radius: {RADIUS_CONTROL}px; color: {HEADING};
              font-size: {pt(FONT_PX["button"])}pt; font-weight: 500; }}
QPushButton:hover {{ background: {PRIMARY_LIGHT}; border-color: #C5D6F5; }}
QPushButton:pressed {{ background: {PRIMARY_PRESSED}; }}
QPushButton:focus {{ border-color: {PRIMARY}; }}
QPushButton:disabled {{ color: {MUTED}; background: {DISABLED}; border-color: {DISABLED}; }}
QPushButton[kind="primary"] {{ background: {PRIMARY}; border-color: {PRIMARY}; color: #FFFFFF; font-weight: 700; }}
QPushButton[kind="primary"]:hover {{ background: {PRIMARY_HOVER}; border-color: {PRIMARY_HOVER}; }}
QPushButton[kind="primary"]:pressed {{ background: {PRIMARY_HOVER}; }}
QPushButton[kind="primary"]:disabled {{ background: {DISABLED}; border-color: {DISABLED}; color: {MUTED}; }}
QPushButton[kind="ghost"] {{ background: transparent; border-color: transparent; min-width: {BUTTON_HEIGHT}px;
              max-width: {BUTTON_HEIGHT}px; padding: 0; }}
QPushButton[kind="ghost"]:hover {{ background: {PRIMARY_LIGHT}; border-color: transparent; }}
QPushButton[kind="compact"] {{ min-height: {COMPACT_HEIGHT}px; padding: 0 12px; }}
QLineEdit, QComboBox, QPlainTextEdit, QSpinBox, QDoubleSpinBox {{ min-height: {CONTROL_HEIGHT}px;
              background: {SURFACE}; border: 1px solid {BORDER}; border-radius: {RADIUS_CONTROL}px; padding: 0 14px;
              color: {HEADING}; selection-background-color: {PRIMARY_LIGHT}; selection-color: {HEADING}; }}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QSpinBox:focus,
QDoubleSpinBox:focus {{ border-color: {PRIMARY}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled,
QDoubleSpinBox:disabled {{ background: {DISABLED}; color: {MUTED}; }}
QDoubleSpinBox#SpeedInput, QSpinBox#LevelInput, QLineEdit#TimestampInput {{ min-height: 30px; padding: 0 8px; }}
QDoubleSpinBox#SpeedInput::up-button, QDoubleSpinBox#SpeedInput::down-button,
QSpinBox#LevelInput::up-button, QSpinBox#LevelInput::down-button {{ subcontrol-origin: padding; width: 0; }}
QSlider:horizontal {{ min-height: 20px; }}
QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {RAIL}; }}
QSlider::sub-page:horizontal {{ border-radius: 2px; background: {PRIMARY}; }}
QSlider::handle:horizontal {{ background: {PRIMARY}; border: 1px solid {SURFACE}; border-radius: 7px;
                                width: 14px; margin: -5px 0; }}
QSlider::handle:horizontal:disabled {{ background: {MUTED}; }}
QLineEdit {{ padding-left: 40px; }}
QLineEdit[leadingIcon="false"] {{ padding-left: 14px; }}
QAbstractSpinBox QLineEdit {{ min-height: 0; padding: 0; border: none; background: transparent; }}
QComboBox::drop-down {{ border: none; width: {CONTROL_HEIGHT}px; }}
QComboBox::down-arrow {{ image: url({_icon("chevron-down.tint.svg")}); width: 16px; height: 16px; }}
QComboBox QAbstractItemView {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: {RADIUS_CONTROL}px;
              padding: 4px; selection-background-color: {PRIMARY_LIGHT}; selection-color: {HEADING}; outline: 0; }}
QPlainTextEdit {{ padding: 10px 12px; }}
QPlainTextEdit[readOnly="true"] {{ background: {READ_ONLY_BG}; }}
QTableView {{ background: {SURFACE}; alternate-background-color: {ROW_ALT}; border: 1px solid {BORDER};
              border-radius: {RADIUS_CONTROL}px; gridline-color: transparent;
              selection-background-color: {PRIMARY_LIGHT}; selection-color: {HEADING}; }}
QTableView::item {{ padding: 6px 10px; border: none; }}
QTableView::item:selected {{ background: {PRIMARY_LIGHT}; color: {HEADING}; }}
QHeaderView::section {{ background: {SIDEBAR_BG}; color: {HEADING}; border: none;
              border-bottom: 1px solid {BORDER}; padding: 10px; font-weight: 600; }}
QProgressBar {{ background: #E4EBF7; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; }}
QProgressBar::chunk {{ background: {PRIMARY}; border-radius: 4px; }}
QSplitter::handle {{ background: {BORDER}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar::handle {{ background: #CBD6E8; border-radius: 5px; min-height: 32px; min-width: 32px; }}
QScrollBar::handle:hover {{ background: #B4C3DB; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border: 1px solid {BORDER}; border-radius: 5px;
              background: {SURFACE}; }}
QCheckBox::indicator:checked {{ background: {PRIMARY}; border-color: {PRIMARY};
              image: url({_icon("check.tint.svg")}); }}
QCheckBox::indicator:disabled {{ background: {DISABLED}; }}
QDoubleSpinBox#SpeedInput::up-button, QDoubleSpinBox#SpeedInput::down-button,
QSpinBox#LevelInput::up-button, QSpinBox#LevelInput::down-button {{ subcontrol-origin: padding; width: 0; }}
QSlider:horizontal {{ min-height: 20px; }}
QSlider::groove:horizontal {{ height: 6px; background: #E4EBF7; border-radius: 3px; }}
QSlider::handle:horizontal {{ width: 18px; margin: -6px 0; border-radius: 9px; background: {SURFACE};
              border: 2px solid {PRIMARY}; }}
QSlider::sub-page:horizontal {{ background: {PRIMARY}; border-radius: 3px; }}
QToolTip {{ background: {HEADING}; color: #FFFFFF; border: none; padding: 6px 8px; border-radius: 6px; }}
QMessageBox, QInputDialog {{ background: {SURFACE}; }}
"""


def primary(button: QPushButton):
    button.setProperty("kind", "primary")
    return button


def compact(button: QPushButton):
    button.setProperty("kind", "compact")
    return button


def ghost(button: QPushButton):
    button.setProperty("kind", "ghost")
    return button


def card(widget: QWidget):
    """Gives a QFrame the white card look from the style sheet."""
    widget.setObjectName("Card")
    return widget


def apply_theme(app: QApplication):
    app.setStyle("Fusion")
    app.setFont(font("body"))
    app.setStyleSheet(STYLESHEET)
