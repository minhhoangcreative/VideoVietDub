"""The application icon and name: resolved once, used for the window, taskbar and shortcuts."""

from __future__ import annotations

import ctypes
from functools import lru_cache
from pathlib import Path
import sys

from PySide6.QtGui import QIcon, QPixmap

from videovietdub.runtime.paths import APP_ROOT
from videovietdub.ui import icons

APP_NAME = "Lồng tiếng Việt"
APP_USER_MODEL_ID = "VideoVietDub.LongTiengViet.1"
ICON_CANDIDATES = (
    APP_ROOT / "app_icon.ico",  # installed layout: the installer drops it next to the app
    APP_ROOT / "assets" / "app_icon.ico",  # source checkout
    Path(__file__).with_name("branding") / "app_icon.ico",  # always shipped inside the package
)
SVG_CANDIDATES = (APP_ROOT / "assets" / "app_icon.svg", Path(__file__).with_name("branding") / "app_icon.svg")


def icon_path() -> Path:
    return next((path for path in ICON_CANDIDATES if path.is_file()), ICON_CANDIDATES[-1])


def svg_path() -> Path:
    return next((path for path in SVG_CANDIDATES if path.is_file()), SVG_CANDIDATES[-1])


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    return QIcon(str(icon_path()))


def logo(size=44, ratio=None) -> QPixmap:
    """The logo for the header, rendered from the SVG so it stays crisp at any DPI."""
    from PySide6.QtCore import QByteArray, QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    scale = ratio if ratio is not None else icons.device_ratio()
    side = max(1, round(size * scale))
    image = QImage(side, side, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    QSvgRenderer(QByteArray(svg_path().read_bytes())).render(painter, QRectF(0, 0, side, side))
    painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(scale)
    return pixmap


def _shell32():
    import ctypes

    shell32 = ctypes.WinDLL("shell32")
    shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
    # GetCurrentProcessExplicitAppUserModelID(PWSTR *AppID, UINT *Length): two parameters, no handle.
    shell32.GetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
    shell32.GetCurrentProcessExplicitAppUserModelID.argtypes = [
        ctypes.POINTER(ctypes.c_wchar_p),
        ctypes.POINTER(ctypes.c_uint),
    ]
    return shell32


def set_app_user_model_id():
    """Lets Windows group the windows under our own taskbar identity instead of pythonw.exe's."""
    if sys.platform == "win32":
        _shell32().SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)


def current_app_user_model_id():
    """The identity Windows currently associates with this process ("" when none is set)."""
    buffer, length = ctypes.c_wchar_p(), ctypes.c_uint(0)
    result = _shell32().GetCurrentProcessExplicitAppUserModelID(ctypes.byref(buffer), ctypes.byref(length))
    return buffer.value if result == 0 else ""
