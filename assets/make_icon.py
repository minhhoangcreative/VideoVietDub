"""Regenerate the application icon set from assets/app_icon.svg.

Writes app_icon.ico (multi-resolution, PNG frames), app_icon.png (512 px) next to the SVG, and copies both
into the package (src/videovietdub/ui/branding) so the running app always finds them. Uses PySide6's SVG
renderer; run from the project root with the dev venv:  .venv\\Scripts\\python assets\\make_icon.py
"""

from __future__ import annotations

from pathlib import Path
import shutil
import struct

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ASSETS = Path(__file__).resolve().parent
BRANDING = ASSETS.parent / "src" / "videovietdub" / "ui" / "branding"
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)  # the ICO format addresses sizes up to 256
PNG_SIZE = 512


def render(svg: bytes, size: int) -> QImage:
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    QSvgRenderer(QByteArray(svg)).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(data)


def write_ico(frames: list[tuple[int, bytes]], target: Path):
    """ICONDIR with PNG-compressed entries (supported since Windows Vista)."""
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = len(header) + 16 * len(frames)
    entries, blobs = b"", b""
    for size, blob in frames:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset)
        blobs += blob
        offset += len(blob)
    target.write_bytes(header + entries + blobs)


def main():
    svg = (ASSETS / "app_icon.svg").read_bytes()
    frames = [(size, png_bytes(render(svg, size))) for size in ICO_SIZES]
    write_ico(frames, ASSETS / "app_icon.ico")
    render(svg, PNG_SIZE).save(str(ASSETS / "app_icon.png"))
    BRANDING.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ASSETS / "app_icon.ico", BRANDING / "app_icon.ico")
    shutil.copy2(ASSETS / "app_icon.png", BRANDING / "app_icon.png")
    shutil.copy2(ASSETS / "app_icon.svg", BRANDING / "app_icon.svg")
    print("wrote", ASSETS / "app_icon.ico", ASSETS / "app_icon.png", "and", BRANDING)


if __name__ == "__main__":
    main()
