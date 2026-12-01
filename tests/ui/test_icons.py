"""The icon system: every referenced icon exists, renders in the requested colour and at the right size."""

import pytest

from videovietdub.ui import icons, theme
from videovietdub.ui.activity import STATE_ICONS
from videovietdub.ui.sidebar import STEP_ICONS

pytestmark = pytest.mark.gui


def referenced_icons():
    names = set(STEP_ICONS.values()) | {name for name, _ in STATE_ICONS.values()}
    names |= {
        "square-plus",
        "folder-open",
        "settings",
        "info",
        "triangle-alert",
        "play",
        "download",
        "pencil",
        "chevron-left",
        "arrow-right",
        "x",
        "languages",
        "clock",
        "list-video",
        "loader-circle",
        "check",
    }
    return names


def test_every_referenced_icon_is_vendored():
    missing = [name for name in sorted(referenced_icons()) if not icons.has(name)]
    assert missing == []
    assert set(STEP_ICONS.values()) <= set(icons.names())


def test_tint_variants_are_not_listed_as_icons():
    assert "chevron-down.tint" not in icons.names() and "check.tint" not in icons.names()
    assert (theme.ICONS_DIR / "chevron-down.tint.svg").is_file() and (theme.ICONS_DIR / "check.tint.svg").is_file()
    assert (theme.ICONS_DIR / "LICENSE").is_file()


def test_icon_renders_at_requested_size():
    ratio = icons.device_ratio()
    pixmap = icons.pixmap("link", theme.PRIMARY, 20)
    assert round(pixmap.width() * ratio) == round(20 * ratio) and pixmap.height() == pixmap.width()
    assert not pixmap.toImage().isNull()


def test_icon_uses_the_requested_colour():
    image = icons.render("circle", "#FF00FF", 24, ratio=1).toImage()
    colours = {image.pixelColor(x, y).name() for x in range(24) for y in range(24)}
    assert "#ff00ff" in colours


def test_icon_has_hidpi_variants():
    icon = icons.icon("download", theme.HEADING, 20)
    assert len(icon.availableSizes()) >= 3


def test_data_url_is_inline_png():
    url = icons.data_url("clock", theme.MUTED, 16)
    assert url.startswith("data:image/png;base64,")
    assert icons.data_url("clock", theme.MUTED, 16) is url  # cached


def test_set_and_button_icons():
    from PySide6.QtWidgets import QPushButton

    button = QPushButton()
    icons.set_icon(button, "settings")
    assert not button.icon().isNull()
    assert not icons.button_icon("download", "primary").isNull()
