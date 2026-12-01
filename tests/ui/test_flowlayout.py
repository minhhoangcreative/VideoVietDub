from PySide6.QtCore import QSize
from PySide6.QtWidgets import QWidget
import pytest

from videovietdub.ui.flowlayout import FlowLayout

pytestmark = pytest.mark.gui


class Box(QWidget):
    """A widget that asks for a fixed size but may still be stretched by the layout."""

    def __init__(self, width=100, height=30):
        super().__init__()
        self._size = QSize(width, height)

    def sizeHint(self):
        return self._size

    def minimumSizeHint(self):
        return self._size


def boxes(count, width=100, height=30):
    return [Box(width, height) for _ in range(count)]


def test_rows_wrap_at_the_available_width(qtbot):
    host = QWidget()
    layout = FlowLayout(host, margin=0, h_spacing=6, v_spacing=6)
    for widget in boxes(3):
        layout.add_widget(widget)
    qtbot.addWidget(host)
    host.resize(220, 200)
    host.show()
    qtbot.wait(20)
    assert layout.rows(220) == [[0, 1], [2]]
    assert layout.rows(500) == [[0, 1, 2]]
    first, second, third = (layout.itemAt(index).widget() for index in range(3))
    assert first.y() == second.y() and third.y() == first.y() + 36
    assert second.x() == first.x() + first.width() + 6
    assert layout.heightForWidth(220) == 66 and layout.heightForWidth(500) == 30


def test_stretch_absorbs_extra_width(qtbot):
    host = QWidget()
    layout = FlowLayout(host, margin=0, h_spacing=6, v_spacing=6)
    for widget, stretch in zip(boxes(2), (1, 0), strict=True):
        layout.add_widget(widget, stretch)
    qtbot.addWidget(host)
    host.resize(400, 100)
    host.show()
    qtbot.wait(20)
    first, second = (layout.itemAt(index).widget() for index in range(2))
    assert first.width() == 100 + (400 - 206)
    assert second.width() == 100 and second.x() == 400 - 100


def test_take_and_minimum_size(qtbot):
    host = QWidget()
    layout = FlowLayout(host)
    for widget in boxes(2):
        layout.add_widget(widget)
    assert layout.count() == 2
    assert layout.takeAt(0).widget().sizeHint().width() == 100
    assert layout.count() == 1 and layout.itemAt(5) is None
    assert layout.minimumSize().width() >= 100
