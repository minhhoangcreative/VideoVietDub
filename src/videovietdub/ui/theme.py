"""Colours, fonts and the style sheet. Everything visual lives here so a dark theme can be added later."""

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

BG = "#eaf0f8"
PAPER = "#ffffff"
INK = "#15253f"
MUTED = "#4d607a"
ACCENT = "#2855cd"
LINE = "#d5dfef"
NAVY = "#132443"
SOFT = "#f3f6fc"
HOVER = "#e5edff"
DISABLED_INK = "#657997"
PENDING_INK = "#876015"
ROW_ALT = "#f5f8fd"
STEP_DONE = ("#e8f5ee", "#196047")
STEP_ERROR = ("#fff0e9", "#923914")
STEP_ACTIVE = ("#e5edff", "#2149b4")

FONT_FAMILY = "Segoe UI"
FONT_POINTS = {"body": 10, "brand": 16, "section": 13, "activity": 11, "step": 10, "state": 9, "editor": 11}

STYLESHEET = f"""
QMainWindow, QDialog {{ background: {BG}; }}
QWidget {{ color: {INK}; font-family: "{FONT_FAMILY}"; font-size: {FONT_POINTS["body"]}pt; }}
QFrame#Sidebar {{ background: {NAVY}; }}
QLabel#Brand {{ color: {PAPER}; font-size: {FONT_POINTS["brand"]}pt; font-weight: bold; }}
QLabel#SidebarState {{ color: {PAPER}; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Section {{ font-size: {FONT_POINTS["section"]}pt; font-weight: bold; }}
QLabel#Activity {{ font-size: {FONT_POINTS["activity"]}pt; font-weight: bold; }}
QLabel#Percent {{ color: {ACCENT}; font-size: {FONT_POINTS["activity"]}pt; font-weight: bold; }}
QFrame#Card {{ background: {PAPER}; border: 1px solid {LINE}; border-radius: 6px; }}
QFrame#Step {{ border-radius: 6px; }}
QFrame#Step QLabel {{ background: transparent; }}
QFrame#Step QLabel#StepName {{ font-size: {FONT_POINTS["step"]}pt; font-weight: bold; }}
QFrame#Step QLabel#StepState {{ font-size: {FONT_POINTS["state"]}pt; }}
QPushButton {{ background: {SOFT}; border: 1px solid {LINE}; border-radius: 4px; padding: 5px 10px; }}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:pressed {{ background: #dce8ff; }}
QPushButton:disabled {{ color: {DISABLED_INK}; background: #eef2f9; border-color: #e3e9f4; }}
QPushButton[primary="true"] {{ background: {ACCENT}; color: {PAPER}; border-color: {ACCENT}; }}
QPushButton[primary="true"]:hover {{ background: #2046ab; }}
QPushButton[primary="true"]:disabled {{ background: #e7edf7; color: #617493; border-color: #e7edf7; }}
QPushButton[compact="true"] {{ padding: 3px 8px; }}
QLineEdit, QComboBox, QPlainTextEdit {{ background: {PAPER}; border: 1px solid {LINE}; border-radius: 4px; }}
QLineEdit, QComboBox, QPlainTextEdit {{ padding: 4px; }}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {PAPER}; selection-background-color: #dce8ff; selection-color: {INK}; }}
QPlainTextEdit[readOnly="true"] {{ background: {SOFT}; }}
QTableView {{ background: {PAPER}; alternate-background-color: {ROW_ALT}; border: 1px solid {LINE}; }}
QTableView::item {{ padding: 3px 6px; }}
QHeaderView::section {{ background: #eaf0fb; border: none; border-bottom: 1px solid {LINE}; padding: 5px; }}
QProgressBar {{ background: #e6edfa; border: 1px solid {PAPER}; border-radius: 3px; max-height: 8px; min-height: 8px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QSplitter::handle {{ background: {LINE}; }}
QScrollArea {{ background: {BG}; border: none; }}
"""


def font(kind="body", bold=False):
    weight = QFont.Bold if bold else QFont.Normal
    return QFont(FONT_FAMILY, FONT_POINTS[kind], weight)


def px(widget, size):
    """Scaled pixels: Qt already scales fonts and layouts, this is for the few explicit sizes."""
    return round(size * widget.logicalDpiX() / 96)


def primary(button: QPushButton):
    button.setProperty("primary", True)
    return button


def compact(button: QPushButton):
    button.setProperty("compact", True)
    return button


def card(widget: QWidget):
    """Gives a QFrame the white card look from the style sheet."""
    widget.setObjectName("Card")
    return widget


def apply_theme(app: QApplication):
    app.setStyle("Fusion")
    app.setFont(font("body"))
    app.setStyleSheet(STYLESHEET)
