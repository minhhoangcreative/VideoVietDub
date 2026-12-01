"""The SVG icon set (Lucide, ISC licence — see icons/LICENSE), rendered in theme colours at any size.

Icons are vendored under ``ui/icons`` so the application never needs the network to draw them. ``icon()``
returns a QIcon with 1x/1.5x/2x/3x renders so Windows shows crisp icons at 100 %, 125 % and 150 % scaling.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from videovietdub.ui import theme

ICONS_DIR = theme.ICONS_DIR
DEFAULT_COLOR = theme.BODY
RATIOS = (1, 1.5, 2, 3)


def names():
    """Vendored icon names (without the QSS tint variants)."""
    return sorted(path.stem for path in ICONS_DIR.glob("*.svg") if not path.name.endswith(".tint.svg"))


def has(name):
    return (ICONS_DIR / f"{name}.svg").is_file()


def svg_bytes(name, color=None):
    source = (ICONS_DIR / f"{name}.svg").read_text(encoding="utf-8")
    return source.replace("currentColor", color or DEFAULT_COLOR).encode("utf-8")


def render(name, color=None, size=20, ratio=1.0):
    """A pixmap of ``name`` at ``size`` logical pixels, drawn at ``ratio`` device pixels per logical pixel."""
    side = max(1, round(size * ratio))
    image = QImage(side, side, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    QSvgRenderer(QByteArray(svg_bytes(name, color))).render(painter, QRectF(0, 0, side, side))
    painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def device_ratio():
    from PySide6.QtGui import QGuiApplication

    screen = QGuiApplication.primaryScreen()
    return screen.devicePixelRatio() if screen is not None else 1.0


def pixmap(name, color=None, size=20, ratio=None):
    return render(name, color, size, device_ratio() if ratio is None else ratio)


@lru_cache(maxsize=1024)
def icon(name, color=None, size=20):
    result = QIcon()
    for ratio in RATIOS:
        result.addPixmap(render(name, color, size, ratio))
    return result


def set_icon(widget, name, color=None, size=18):
    widget.setIcon(icon(name, color, size))


@lru_cache(maxsize=64)
def data_url(name, color=None, size=16) -> str:
    """The icon as a data: URL, for inline images in rich-text labels (QLabel has no public document)."""
    import base64

    array = QByteArray()
    buffer = QBuffer(array)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    render(name, color, size, ratio=2).save(buffer, "PNG")
    buffer.close()
    return "data:image/png;base64," + base64.b64encode(bytes(array)).decode("ascii")


def button_icon(name, kind="secondary", size=18):
    return icon(name, "#FFFFFF" if kind == "primary" else theme.HEADING, size)
