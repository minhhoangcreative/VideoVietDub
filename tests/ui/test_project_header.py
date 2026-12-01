"""ProjectHeader: title eliding, rename button and the rich-text metadata line."""

import pytest

from videovietdub.ui import theme
from videovietdub.ui.projectheader import EMPTY_HINT, EMPTY_TITLE, ElideLabel, ProjectHeader, metadata_html

pytestmark = pytest.mark.gui


def test_metadata_contains_every_part(tmp_path):
    html = metadata_html("Tiếng Anh (en, 100%)", "04:19.9", 11, 0)
    assert "Ngôn ngữ chính: Tiếng Anh (en, 100%)" in html and "04:19.9" in html and "11 đoạn" in html
    assert "chưa có bản dịch" not in html and html.count("data:image/png;base64,") == 3
    pending = metadata_html("Tiếng Anh (en, 100%)", "04:19.9", 11, 2)
    assert "2 đoạn chưa có bản dịch" in pending and theme.WARNING in pending


def test_metadata_escapes_markup():
    assert "&lt;b&gt;" in metadata_html("<b>", "0", 1)


def test_elide_label_keeps_the_full_text(qtbot):
    label = ElideLabel("X" * 80)
    qtbot.addWidget(label)
    label.resize(200, 30)
    label.show()
    assert label.full_text() == "X" * 80 and label.toolTip() == "X" * 80
    assert label.text().endswith("…") and len(label.text()) < 80


def test_header_empty_and_project_states(qtbot):
    header = ProjectHeader()
    qtbot.addWidget(header)
    assert header.title_label.full_text() == EMPTY_TITLE and header.metadata_label.text() == EMPTY_HINT
    assert header.rename_button.isHidden()
    header.set_project_title("Video thử")
    header.set_metadata(metadata_html("Tiếng Anh", "00:03.0", 3))
    assert header.title_label.full_text() == "Video thử" and not header.rename_button.isHidden()
    assert "00:03.0" in header.metadata_label.text()
    header.set_project_title("")
    assert header.title_label.full_text() == EMPTY_TITLE and header.rename_button.isHidden()
    header.set_metadata("")
    assert header.metadata_label.text() == EMPTY_HINT


def test_rename_button_emits(qtbot):
    header = ProjectHeader()
    qtbot.addWidget(header)
    with qtbot.waitSignal(header.rename_requested):
        header.rename_button.click()
