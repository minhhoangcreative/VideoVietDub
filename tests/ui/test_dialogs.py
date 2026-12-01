"""Dialogs built on the design system: folder settings, the recent-project picker and the timing report."""

from PySide6.QtWidgets import QLabel, QPushButton
import pytest

from videovietdub.core import Project, Segment, VoiceTiming
from videovietdub.runtime import data_dir
from videovietdub.settings import FolderSettings
from videovietdub.ui import prompts
from videovietdub.ui.dialogs.logs import LogDialog
from videovietdub.ui.dialogs.open_project import OpenProjectDialog
from videovietdub.ui.dialogs.settings import SettingsDialog
from videovietdub.ui.dialogs.timing_report import TimingReportDialog

pytestmark = pytest.mark.gui


def buttons(dialog):
    return {button.text(): button for button in dialog.findChildren(QPushButton) if button.text()}


def heading_texts(dialog):
    return [label.text() for label in dialog.findChildren(QLabel) if label.text()]


# --- Settings --------------------------------------------------


def test_settings_dialog_shows_current_folders(qtbot, tmp_path):
    folders = FolderSettings(tmp_path / "ws", tmp_path / "out")
    dialog = SettingsDialog(folders)
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Cài đặt" and dialog.isModal()
    assert [entry.text() for entry in dialog.entries] == [str(tmp_path / "ws"), str(tmp_path / "out"), ""]
    assert dialog.entries[2].placeholderText() == "Mặc định"
    assert all(entry.isReadOnly() for entry in dialog.entries)
    assert set(buttons(dialog)) == {"Chọn…", "Dùng mặc định", "Hủy", "Lưu cài đặt"}
    assert not buttons(dialog)["Dùng mặc định"].isEnabled()
    assert buttons(dialog)["Lưu cài đặt"].property("kind") == "primary"
    assert "Cài đặt" in heading_texts(dialog)


def test_settings_dialog_choose_and_result(qtbot, tmp_path, monkeypatch):
    folders = FolderSettings(tmp_path / "ws", tmp_path / "out")
    dialog = SettingsDialog(folders)
    qtbot.addWidget(dialog)
    chosen = []
    monkeypatch.setattr(
        prompts, "choose_folder", lambda parent, current, title: chosen.append(title) or str(tmp_path / "new")
    )
    [button for button in dialog.findChildren(QPushButton) if button.text() == "Chọn…"][0].click()
    assert chosen == ["Thư mục làm việc"] and dialog.entries[0].text() == str(tmp_path / "new")
    model_button = [button for button in dialog.findChildren(QPushButton) if button.text() == "Chọn…"][2]
    model_button.click()
    assert chosen[-1] == "Thư mục model AI"
    assert dialog.result_settings() == folders.change(tmp_path / "new", tmp_path / "out", tmp_path / "new")
    buttons(dialog)["Dùng mặc định"].click()
    assert dialog.result_settings() == folders.change(tmp_path / "new", tmp_path / "out", None)


def test_settings_dialog_buttons_close(qtbot, tmp_path):
    dialog = SettingsDialog(FolderSettings(tmp_path, tmp_path))
    qtbot.addWidget(dialog)
    dialog.show()
    with qtbot.waitSignal(dialog.rejected):
        buttons(dialog)["Hủy"].click()
    with qtbot.waitSignal(dialog.accepted):
        buttons(dialog)["Lưu cài đặt"].click()


# --- Open project -----------------------------------------------------------------------------------------


def test_log_dialog_shows_latest_error_and_refreshes_provider_log(qtbot):
    data_dir().mkdir()
    path = data_dir() / "vieneu.log"
    path.write_text("SDK failed to start", encoding="utf-8")
    dialog = LogDialog("Không nạp được VieNeu")
    qtbot.addWidget(dialog)
    assert dialog.text.isReadOnly() and dialog.text.toPlainText() == "Không nạp được VieNeu"
    dialog.source.setCurrentText("VieNeu")
    assert dialog.text.toPlainText() == "SDK failed to start"
    path.write_text("DLL load failed", encoding="utf-8")
    buttons(dialog)["Làm mới"].click()
    assert dialog.text.toPlainText() == "DLL load failed"


def test_open_project_dialog_lists_and_selects(qtbot, tmp_path):
    first = Project(tmp_path / "a", "Video A", "x.mp4", language="en")
    second = Project(tmp_path / "b", "Video B", "y.mp4")
    dialog = OpenProjectDialog([first, second])
    qtbot.addWidget(dialog)
    assert dialog.table.model().rowCount() == 2 and dialog.selected_project() is first
    dialog.table.selectRow(1)
    assert dialog.selected_project() is second
    assert "Mở dự án đã chọn" in buttons(dialog) and "Hủy" in buttons(dialog)
    with qtbot.waitSignal(dialog.accepted):
        dialog.open_button.click()
    empty = OpenProjectDialog([])
    qtbot.addWidget(empty)
    assert empty.selected_project() is None


# --- Timing report ----------------------------------------------------------------------------------------


def test_timing_report_dialog_details_and_jumps(qtbot, tmp_path):
    project = Project(tmp_path, "t", "x.mp4", segments=[Segment(0, 1, "a", "A"), Segment(1, 2, "b", "B")])
    results = [VoiceTiming(0, 0.5, 1.0, 1.0), VoiceTiming(1, 2.5, 1.0, 2.0, error="quá dài", too_long=True)]
    dialog = TimingReportDialog(project, results)
    qtbot.addWidget(dialog)
    dialog.show()
    assert "1 đoạn cần chỉnh · 1 đoạn khớp" in heading_texts(dialog)
    dialog.table.selectRow(0)  # the problem row comes first
    assert dialog.detail_label.label.text() == "quá dài" and dialog.detail_label.objectName() == "WarningBanner"
    dialog.table.selectRow(1)
    assert dialog.detail_label.objectName() == "InfoBanner" and "Bấm đúp" in dialog.detail_label.label.text()
    with qtbot.waitSignal(dialog.jump_to) as blocker:
        buttons(dialog)["Đến đoạn"].click()
    assert blocker.args == [0]  # the selected row (index 1) is segment 0
    assert set(buttons(dialog)) == {"Đến đoạn", "Đóng"}
