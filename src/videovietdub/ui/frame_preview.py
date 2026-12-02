"""Adaptive preview canvas for the export frame and OCR selection."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from videovietdub.core.video_format import SAFE_MARGIN, SUBTITLE_FONT, geometry, subtitle_style


class FramePreview(QWidget):
    def __init__(self, image, source, *, text="", region=None, parent=None):
        super().__init__(parent)
        self.set_image(image)
        self.source = source
        self.text = text
        self.region = region
        self.options = None
        self.anchor = None
        self.drag = None
        self.setMinimumHeight(110)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        if region is not None:
            self.setCursor(Qt.CrossCursor)
            self.setAccessibleName("Kéo chuột bao quanh vùng phụ đề cần đọc")

    def sizeHint(self):
        return QSize(500, 160 if self.region is not None else 250)

    def set_image(self, image):
        height, width = image.shape[:2]
        self.image = QImage(image.data, width, height, image.strides[0], QImage.Format_RGB888).copy()
        self.update()

    def set_options(self, options):
        self.options = options
        self.update()

    def display_rect(self, width, height):
        ratio = min((self.width() - 8) / width, (self.height() - 8) / height)
        return QRectF(
            (self.width() - width * ratio) / 2, (self.height() - height * ratio) / 2, width * ratio, height * ratio
        )

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.fillRect(self.rect(), QColor("#152236"))
        options = self.options
        if options is None:
            target = self.display_rect(*self.source)
            painter.drawImage(target, self.image)
            if self.region is not None:
                left, top, right, bottom = self.region
                selection = self.drag or QRectF(
                    target.x() + target.width() * left,
                    target.y() + target.height() * top,
                    target.width() * (right - left),
                    target.height() * (bottom - top),
                )
                painter.setPen(QPen(QColor("#56d5ff"), 2))
                painter.fillRect(selection, QColor(86, 213, 255, 35))
                painter.drawRect(selection)
            return

        canvas = geometry(self.source, options)
        target = self.display_rect(canvas.width, canvas.height)
        scale = target.width() / canvas.width
        painter.fillRect(target, Qt.black)
        painter.setClipRect(target)
        output = QRectF(
            target.x() + canvas.left * scale,
            target.y() + canvas.top * scale,
            canvas.scaled_width * scale,
            canvas.scaled_height * scale,
        )
        painter.drawImage(output, self.image)
        safe = target.adjusted(
            target.width() * SAFE_MARGIN,
            target.height() * SAFE_MARGIN,
            -target.width() * SAFE_MARGIN,
            -target.height() * SAFE_MARGIN,
        )
        painter.setPen(QPen(QColor("#56d5ff"), 1, Qt.DashLine))
        painter.drawRect(safe)
        if options.burn_subtitles and self.text:
            self.draw_subtitle(painter, safe, canvas, scale, options)

    def draw_subtitle(self, painter, safe, canvas, scale, options):
        font = QFont(SUBTITLE_FONT)
        font.setPixelSize(max(3, round(subtitle_style(canvas, options)[0] * scale)))
        painter.setFont(font)
        align = Qt.AlignHCenter | (Qt.AlignTop if options.subtitle_position == "top" else Qt.AlignBottom)
        flags = int(align) | Qt.TextWordWrap.value
        if options.subtitle_box:
            bounds = painter.boundingRect(safe, flags, self.text)
            painter.fillRect(bounds.adjusted(-3, -1, 3, 1), QColor(0, 0, 0, 180))
        painter.setPen(Qt.white)
        painter.drawText(safe, flags, self.text)

    def mousePressEvent(self, event):
        target = self.display_rect(*self.source)
        if self.region is not None and event.button() == Qt.LeftButton and target.contains(event.position()):
            self.anchor = event.position()
            self.drag = QRectF(self.anchor, self.anchor)
            self.update()

    def mouseMoveEvent(self, event):
        if self.anchor is None:
            return
        target = self.display_rect(*self.source)
        point = QPointF(
            min(max(event.position().x(), target.left()), target.right()),
            min(max(event.position().y(), target.top()), target.bottom()),
        )
        self.drag = QRectF(self.anchor, point).normalized()
        self.update()

    def mouseReleaseEvent(self, event):
        if self.anchor is None or event.button() != Qt.LeftButton:
            return
        self.mouseMoveEvent(event)
        target = self.display_rect(*self.source)
        box = self.drag
        if box.width() >= target.width() * 0.05 and box.height() >= target.height() * 0.04:
            self.region = (
                (box.left() - target.left()) / target.width(),
                (box.top() - target.top()) / target.height(),
                (box.right() - target.left()) / target.width(),
                (box.bottom() - target.top()) / target.height(),
            )
            self.region = tuple(min(1, max(0, value)) for value in self.region)
        self.anchor = self.drag = None
        self.update()

    def set_region(self, value):
        self.region = value
        self.update()
