"""Dialogs built on the design system: folder settings, the recent-project picker and the timing report."""

from PySide6.QtWidgets import QDialog, QLabel, QPushButton
import pytest

from videovietdub.core import Project, Segment, VoiceTiming
from videovietdub.core.models import GlossaryEntry, Speaker
from videovietdub.core.subtitles import Cue
from videovietdub.runtime import data_dir
from videovietdub.settings import FolderSettings
from videovietdub.ui import prompts
from videovietdub.ui.dialogs.audio_mix import AudioMixDialog
from videovietdub.ui.dialogs.glossary import GlossaryDialog, GlossaryPreview
from videovietdub.ui.dialogs.logs import LogDialog
from videovietdub.ui.dialogs.open_project import OpenProjectDialog
from videovietdub.ui.dialogs.segment_edit import SegmentEditDialog
from videovietdub.ui.dialogs.settings import SettingsDialog
from videovietdub.ui.dialogs.speakers import SpeakerGroupsDialog
from videovietdub.ui.dialogs.subtitle_import import SubtitleImportDialog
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


def test_clear_log_button_clears_only_the_selected_source(qtbot, monkeypatch):
    from videovietdub.ui import prompts

    folder = data_dir()
    folder.mkdir()
    app = folder / "app.log"
    app.write_text("ứng dụng", encoding="utf-8")
    ollama = folder / "ollama.log"
    ollama.write_text("Ollama", encoding="utf-8")
    monkeypatch.setattr(prompts, "ask_ok_cancel", lambda *args, **kwargs: True)
    dialog = LogDialog("Thông báo cũ")
    qtbot.addWidget(dialog)
    with qtbot.waitSignal(dialog.latest_error_cleared) as cleared:
        dialog.clear_button.click()
    assert cleared.args == ["Thông báo cũ"]
    assert not dialog.clear_button.isEnabled()
    dialog.source.setCurrentText("Ứng dụng")
    dialog.clear_button.click()
    assert app.read_bytes() == b""
    assert ollama.read_text(encoding="utf-8") == "Ollama"
    assert dialog.text.toPlainText() == "Nhật ký chưa có nội dung."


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


def test_timeline_dialog_validates_and_previews_edits(qtbot, sample_project):
    project = sample_project
    project.segments[0].vietnamese = "Xin chào."
    project.segments[1].vietnamese = "Bạn khỏe không?"
    dialog = SegmentEditDialog(project, 0, "time")
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.end.setText("00:01.2")
    dialog.accept()
    assert dialog.result() != QDialog.Accepted and "chồng" in dialog.error.text()
    dialog.end.setText("00:00.8")
    dialog.accept()
    assert dialog.result() == QDialog.Accepted
    assert dialog.replacement[0].end == 0.8 and dialog.replacement[0].id == project.segments[0].id

    split = SegmentEditDialog(project, 0, "split")
    qtbot.addWidget(split)
    split.accept()
    assert split.result() == QDialog.Accepted and len(split.replacement) == 2
    assert split.replacement[0].end == split.replacement[1].start == 0.5

    merge = SegmentEditDialog(project, 0, "merge")
    qtbot.addWidget(merge)
    assert "Xin chào.\nBạn khỏe không?" in merge.translations[0].toPlainText()
    merge.accept()
    assert merge.result() == QDialog.Accepted and merge.replacement[0].end == 2
    assert len(project.segments) == 3


def test_subtitle_preview_supports_manual_assignment_and_keeps_unchanged_lines(qtbot, sample_project):
    sample_project.segments[0].vietnamese = "A\n\nB"
    cues = [Cue(1, 0, 1000, "A\nB"), Cue(2, 1050, 1950, "Lời mới")]
    dialog = SubtitleImportDialog(sample_project, cues, [0, None])
    qtbot.addWidget(dialog)
    assert dialog.changes() == {} and not dialog.apply_button.isEnabled()
    dialog.table.selectRow(1)
    dialog.assignment.setCurrentIndex(dialog.assignment.findData(0))
    assert "đã ghép" in dialog.status.text() and dialog.changes() == {}
    dialog.assignment.setCurrentIndex(dialog.assignment.findData(1))
    assert dialog.changes() == {1: "Lời mới"} and dialog.apply_button.isEnabled()
    dialog.reject()
    assert sample_project.segments[1].vietnamese is None


def test_glossary_preview_limits_changes_to_unreviewed_parts(qtbot, sample_project, monkeypatch):
    sample_project.glossary = [GlossaryEntry("BMS", "Mạch BMS", "mạch bê em ét")]
    for part in sample_project.segments[:2]:
        part.original = part.vietnamese = "BMS"
    sample_project.segments[0].reviewed = True
    dialog = GlossaryDialog(sample_project, 0)
    qtbot.addWidget(dialog)
    dialog.scope.setCurrentIndex(2)

    def inspect(preview):
        assert len(preview.rows) == 1
        assert preview.changes() == {1: "Mạch BMS"}
        return QDialog.Accepted

    monkeypatch.setattr(GlossaryPreview, "exec", inspect)
    dialog.preview()
    assert dialog.result() == QDialog.Accepted and dialog.changes == {1: "Mạch BMS"}
    assert sample_project.segments[0].vietnamese == sample_project.segments[1].vietnamese == "BMS"


def test_audio_settings_validate_before_saving(qtbot, sample_project, tmp_path):
    dialog = AudioMixDialog(sample_project, True)
    qtbot.addWidget(dialog)
    dialog.mode.setCurrentIndex(dialog.mode.findData("track"))
    dialog.accept()
    assert "Không tìm thấy" in dialog.error.text()
    soundtrack = tmp_path / "bg.wav"
    soundtrack.touch()
    dialog.track.setText(str(soundtrack))
    dialog.duck_db.setValue(18)
    dialog.accept()
    assert dialog.result() == QDialog.Accepted
    assert dialog.mix.track == str(soundtrack) and dialog.mix.duck_db == 18
    assert sample_project.audio_mix.mode == "voice"


def test_audio_settings_offer_original_sound_without_separation(qtbot, sample_project):
    dialog = AudioMixDialog(sample_project, True)
    qtbot.addWidget(dialog)
    dialog.mode.setCurrentIndex(dialog.mode.findData("original"))
    assert dialog.mode.currentText() == "Giữ âm thanh gốc"
    assert dialog.background_db.isEnabled() and dialog.duck_db.isEnabled()
    assert dialog.separate.isHidden() and not dialog.form.layout().isRowVisible(dialog.track_row)
    with qtbot.waitSignal(dialog.preview_requested) as preview:
        dialog.preview_button.click()
    dialog.save_button.click()
    assert dialog.result() == QDialog.Accepted
    assert preview.args == [dialog.mix] and dialog.mix.mode == "original"


def test_speaker_group_confirmation_can_merge_by_label(qtbot, sample_project):
    sample_project.speakers["host"] = Speaker("host", "Chủ nhà")
    dialog = SpeakerGroupsDialog(sample_project, [[0, 2], [1]])
    qtbot.addWidget(dialog)
    dialog.table.item(0, 1).setText("Chủ nhà")
    dialog.table.item(1, 1).setText("Chủ nhà")
    dialog.accept()
    assert dialog.result() == QDialog.Accepted
    assert dialog.assignments == [("Chủ nhà", [0, 2]), ("Chủ nhà", [1])]
    assert all(not part.speaker_id for part in sample_project.segments)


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
    assert set(buttons(dialog)) == {"Đến đoạn", "Đóng", "Gợi ý rút gọn"}
    assert not dialog.shorten_button.isEnabled()
    dialog.table.selectRow(0)
    with qtbot.waitSignal(dialog.shorten_requested) as signal:
        dialog.shorten_button.click()
    assert signal.args == [results[1]]
