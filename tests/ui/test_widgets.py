"""Shared design-system widgets: buttons, banners, inputs, dividers and card headers."""

import pytest

from videovietdub.ui import widgets

pytestmark = pytest.mark.gui


def test_button_kinds(qtbot):
    primary = widgets.button("Tải và dịch", "download", kind="primary")
    secondary = widgets.button("Chọn video…", "folder-open")
    ghost = widgets.icon_button("pencil", "Đổi tên")
    for widget in (primary, secondary, ghost):
        qtbot.addWidget(widget)
    assert primary.property("kind") == "primary" and primary.isDefault()
    assert not primary.icon().isNull() and not secondary.icon().isNull()
    assert ghost.property("kind") == "ghost" and ghost.toolTip() == "Đổi tên" and ghost.text() == ""
    assert secondary.property("kind") == "secondary"


def test_trailing_button_paints_text_and_icon(qtbot):
    button = widgets.button("Chép lời", "arrow-right", kind="primary", trailing=True)
    qtbot.addWidget(button)
    button.resize(160, 40)
    button.show()
    assert isinstance(button, widgets.TrailingIconButton) and button.text() == "Chép lời"
    assert button.property("kind") == "primary"
    image = button.grab().toImage()
    blues = sum(1 for x in range(0, 160, 4) for y in range(0, 40, 4) if image.pixelColor(x, y).blue() > 150)
    assert blues > 100  # the primary background is painted


def test_info_banner_and_warning(qtbot):
    banner = widgets.info_banner("Ưu tiên chất lượng.")
    qtbot.addWidget(banner)
    assert banner.objectName() == "InfoBanner" and banner.label.text() == "Ưu tiên chất lượng."
    widgets.set_banner(banner, "Còn đoạn chưa dịch.", kind="warning")
    assert banner.objectName() == "WarningBanner" and banner.label.text() == "Còn đoạn chưa dịch."
    warning = widgets.info_banner("x", kind="warning")
    qtbot.addWidget(warning)
    assert warning.objectName() == "WarningBanner"


def test_divider_and_icon_square(qtbot):
    row = widgets.divider()
    column = widgets.divider(horizontal=False)
    square = widgets.icon_square("link")
    for widget in (row, column, square):
        qtbot.addWidget(widget)
    assert row.height() == 1 and column.width() == 1
    assert square.width() == 44 and square.objectName() == "IconSquare"


def test_line_edit_with_leading_icon(qtbot):
    entry = widgets.make_line_edit("https://…", leading_icon="play")
    plain = widgets.make_line_edit("plain")
    qtbot.addWidget(entry)
    qtbot.addWidget(plain)
    assert entry.placeholderText() == "https://…" and entry.property("leadingIcon") is True
    assert plain.property("leadingIcon") is False and plain.isClearButtonEnabled()


def test_combo_expand_and_compact(qtbot):
    container, expanding = widgets.make_combo("Bộ dịch", ("a", "b"), expand=True)
    _, compact = widgets.make_combo("Chế độ", ("a", "b"))
    qtbot.addWidget(container)
    assert (
        expanding.count() == 2
        and expanding.sizePolicy().horizontalPolicy()
        == expanding.sizePolicy().horizontalPolicy()
        == expanding.sizePolicy().Policy.Expanding
    )
    assert compact.maximumWidth() == 275


def test_card_header(qtbot):
    row, title, subtitle = widgets.card_header("link", "Nguồn video", "Dán liên kết video.")
    qtbot.addWidget(row)
    assert title.text() == "Nguồn video" and title.objectName() == "PageTitle"
    assert subtitle.text() == "Dán liên kết video." and subtitle.wordWrap()


def test_labels():
    assert widgets.field_label("x").objectName() == "FieldLabel"
    assert widgets.caption("x").objectName() == "Caption"
    assert widgets.muted_label("x").objectName() == "Muted"
    assert widgets.section_title("x").objectName() == "Section"
    assert widgets.activity_label("x").objectName() == "Activity"
