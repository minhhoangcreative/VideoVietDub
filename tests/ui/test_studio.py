"""The controller with a real (offscreen) window: navigation, editing, voices, tasks, dialogs and close."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

from PySide6.QtWidgets import QDialog, QLabel
import pytest

from videovietdub.core import Progress, Project, Segment, VoiceTiming
from videovietdub.runtime import FileLock, data_dir, format_timestamp
from videovietdub.settings import save_voice_setting
from videovietdub.ui import audio_preview, prompts, theme
from videovietdub.ui import studio as studio_module
from videovietdub.ui.dialogs.shortening import ShorteningDialog
from videovietdub.ui.dialogs.subtitle_import import SubtitleImportDialog
from videovietdub.ui.mainwindow import MainWindow
from videovietdub.ui.state import StepId, StepState
from videovietdub.ui.studio import Studio

pytestmark = pytest.mark.gui


def settled(qtbot, studio, timeout=5000):
    """Waits for the background task and for the queued done/failed/cancelled slot to have run."""
    qtbot.waitUntil(lambda: not studio.runner.busy, timeout=timeout)
    qtbot.waitUntil(lambda: studio.current_callback is None or studio.operation is None, timeout=timeout)
    qtbot.wait(30)


@pytest.fixture
def studio(qtbot, monkeypatch):
    data_dir().mkdir(parents=True, exist_ok=True)
    save_voice_setting("edge", "Hoài Mỹ")  # avoids loading VieNeu, which would start a real subprocess
    monkeypatch.setattr(audio_preview, "play", lambda path: played.append(Path(path)))
    monkeypatch.setattr(audio_preview, "stop", lambda: None)
    played = []
    from PySide6.QtWidgets import QApplication

    window = MainWindow(0)
    theme.apply_theme(QApplication.instance())
    controller = Studio(window)
    qtbot.addWidget(window)
    window.show()
    controller.played = played
    yield controller
    controller.elapsed_timer.stop()
    controller.session.cleanup()
    window.close()


def project_with(tmp_path, segments, **extra):
    folder = tmp_path / "proj"
    folder.mkdir(exist_ok=True)
    (folder / "source.mp4").write_bytes(b"")
    return Project(folder, "Video thử", "clip.mp4", duration=3.0, language="en", segments=segments, **extra)


@pytest.fixture
def pending_project(tmp_path):
    return project_with(
        tmp_path,
        [Segment(0, 1, "Hello there."), Segment(1, 2, "How are you?"), Segment(2, 3, "Goodbye.")],
        tts_provider="edge",
        voice="Hoài Mỹ",
    )


@pytest.fixture
def ready_project(tmp_path):
    return project_with(
        tmp_path,
        [
            Segment(0, 1, "Hello there.", "Xin chào."),
            Segment(1, 2, "How are you?", "Bạn khỏe không?"),
            Segment(2, 3, "Goodbye.", "Tạm biệt."),
        ],
        tts_provider="edge",
        voice="Hoài Mỹ",
    )


# --- navigation --------------------------------------------------------------------------------------


def test_pages_follow_stage_order_with_prev_next(studio):
    pages = studio.window.pages
    assert tuple(pages) == (
        StepId.SOURCE,
        StepId.TRANSCRIBE,
        StepId.TRANSLATE,
        StepId.REVIEW,
        StepId.EXPORT,
    )
    assert studio.window.current_page().step_id == StepId.SOURCE
    nav = studio.window.activity
    assert not nav.prev_button.isVisible()  # the first step has no way back
    assert nav.next_button.text() == "Chép lời"  # the next action of the Nguồn video page
    nav.next_button.click()
    assert studio.window.current_page().step_id == StepId.TRANSCRIBE
    assert studio.window.sidebar.current == StepId.TRANSCRIBE
    nav.prev_button.click()
    assert studio.window.current_page().step_id == StepId.SOURCE
    studio.window.sidebar.items[StepId.REVIEW].clicked.emit(StepId.REVIEW)
    assert studio.window.current_page().step_id == StepId.REVIEW
    assert studio.window.page(StepId.VOICE) is studio.review
    assert nav.next_button.text() == "Xuất tệp"
    nav.next_button.click()
    assert studio.window.current_page().step_id == StepId.EXPORT
    assert not nav.next_button.isVisible()  # the last step has no next action


def test_sidebar_toggle_keeps_the_current_page(studio, qtbot):
    window = studio.window
    before = window.stack.width()
    current = window.current_page()
    window.header.sidebar_button.click()
    qtbot.waitUntil(lambda: window.stack.width() > before)
    assert window.sidebar.isHidden()
    assert window.header.sidebar_button.isVisible() and window.current_page() is current
    window.header.sidebar_button.click()
    assert window.sidebar.isVisible()


def test_source_controls_fit_with_sidebar_at_narrow_width(studio, qtbot):
    window = studio.window
    window.resize(890, 465)
    qtbot.waitUntil(lambda: studio.source.widget().width() <= studio.source.viewport().width())
    assert window.sidebar.isVisible()
    for control in (studio.source.start_button, studio.source.local_button):
        bottom_right = control.mapTo(studio.source.widget(), control.rect().bottomRight())
        assert studio.source.widget().rect().contains(bottom_right)


def test_sidebar_shows_step_states(studio):
    studio.show_progress(Progress("translate", "Đang dịch", 0.5), "running")
    items = studio.window.sidebar.items
    assert items[StepId.SOURCE].state == StepState.DONE
    assert items[StepId.TRANSCRIBE].state == StepState.DONE
    assert items[StepId.TRANSLATE].state == StepState.RUNNING
    assert items[StepId.REVIEW].state == StepState.IDLE
    studio.show_progress(Progress("export", "x", 1), "done")
    assert items[StepId.EXPORT].state == StepState.DONE
    studio.show_progress(Progress("voice", "x"), "error")
    assert items[StepId.REVIEW].state == StepState.ERROR
    assert studio.window.activity.status_label.full_text() == "x"


def test_sidebar_aligns_states_and_scrolls_to_export(studio, qtbot):
    sidebar = studio.window.sidebar
    sidebar.setFixedHeight(230)
    scrollbar = sidebar.scroll.verticalScrollBar()
    qtbot.waitUntil(lambda: scrollbar.maximum() > 0)
    export = sidebar.items[StepId.EXPORT]
    studio.window.show_page(StepId.EXPORT)
    qtbot.waitUntil(lambda: scrollbar.value() > 0)
    initial = export.node.geometry()
    studio.show_progress(Progress("export", "Đang xuất"), "running")
    assert export.node.geometry() == initial
    for item in sidebar.items.values():
        assert item.node.geometry().center().y() == item.icon_label.geometry().center().y()
        assert item.name_label.geometry().contains(item.name_label.x(), item.node.geometry().center().y())
        assert item.name_label.x() == item.state_label.x()


def test_narrow_window_preserves_header_and_progress_controls(studio, qtbot):
    window = studio.window
    window.resize(760, 440)
    title = window.header.findChild(QLabel, "AppName")
    qtbot.waitUntil(lambda: title.width() >= title.fontMetrics().horizontalAdvance(title.text()))
    assert window.header.new_window_button.accessibleName() == "Cửa sổ mới"
    text = "Đang chuẩn bị dữ liệu và nạp mô hình nhận diện phụ đề tiếng Việt để kiểm tra " * 4
    studio.show_progress(Progress("preview", text, 0.5), "running")
    status = window.activity.status_label
    qtbot.waitUntil(lambda: status.text().endswith("…"))
    assert status.toolTip() == text
    assert window.activity.rect().contains(window.activity.progress.geometry())
    assert window.activity.rect().contains(window.activity.next_button.geometry())


def test_preview_updates_do_not_touch_the_sidebar(studio):
    before = {key: item.state for key, item in studio.window.sidebar.items.items()}
    studio.show_progress(Progress("preview", "Đã mở bản nghe thử"), "idle")
    assert {key: item.state for key, item in studio.window.sidebar.items.items()} == before
    assert studio.window.activity.status_label.full_text() == "Đã mở bản nghe thử"


def test_analyzed_navigates_to_review_when_complete(studio, ready_project, monkeypatch):
    warnings = []
    monkeypatch.setattr(prompts, "warning", lambda *args: warnings.append(args))
    studio.analyzed((ready_project, "", []))
    assert studio.window.current_page().step_id == StepId.REVIEW
    assert studio.selected == 0 and studio.review.model.rowCount() == 3
    assert studio.review.editor_text() == "Xin chào."
    assert studio.review.original.toPlainText() == "Hello there."
    assert studio.review.part_label.text() == "00:00.0 → 00:01.0"
    assert studio.review.pause_label.text() == "Khoảng lặng sau: 00:00.0"
    assert studio.export_page.export_button.isEnabled() and not studio.translate.retry_button.isEnabled()
    assert studio.window.windowTitle().startswith("Video thử · ")
    assert "English (en, 0%)" in studio.window.metadata_label.text() or "en" in studio.window.metadata_label.text()
    assert warnings == []


def test_analyzed_navigates_to_translate_when_pending(studio, pending_project, monkeypatch):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    studio.analyzed((pending_project, "", []))
    assert studio.window.current_page().step_id == StepId.TRANSLATE
    assert studio.translate.retry_button.isEnabled()
    assert not studio.export_page.export_button.isEnabled()
    assert "0/3" in studio.translate.fact_labels[0].text()


def test_analyzed_navigates_to_transcribe_without_segments(studio, tmp_path, monkeypatch):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    project = project_with(tmp_path, [])
    studio.analyzed((project, "", []))
    assert studio.window.current_page().step_id == StepId.TRANSCRIBE
    assert studio.transcribe.empty_box.isHidden() and studio.transcribe.retry_button.isEnabled()
    assert studio.review.editor.isReadOnly() and studio.review.part_label.text() == "Chưa chọn đoạn"


def test_analyzed_with_error_warns_and_keeps_the_project(studio, pending_project, monkeypatch):
    warnings = []
    monkeypatch.setattr(prompts, "warning", lambda parent, text, *a: warnings.append(text))
    studio.show_progress(Progress("source", "Đang bắt đầu"))
    studio.analyzed((pending_project, "Không tải được video", ["ghi chú"]))
    assert warnings == ["Không tải được video\n\nghi chú"]
    assert studio.window.current_page().step_id == StepId.REVIEW
    assert studio.window.sidebar.items[StepId.SOURCE].state == StepState.ERROR
    assert studio.session.project is pending_project


def test_notes_are_listed_on_the_translate_page(studio, ready_project, monkeypatch):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    studio.analyzed((ready_project, "", ["TranslateGemma không sẵn sàng"]))
    assert studio.translate.note_label.text() == "TranslateGemma không sẵn sàng"
    assert studio.translate.note_label.isVisibleTo(studio.translate)


# --- editing -----------------------------------------------------------------------------------------


def test_selecting_a_row_shows_the_segment(studio, ready_project, monkeypatch):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    studio.analyzed((ready_project, "", []))
    studio.review.table.selectRow(2)
    qtbot_wait = studio.review
    assert qtbot_wait.editor_text() == "Tạm biệt."
    assert studio.review.pause_label.text() == "Khoảng lặng sau: 00:00.0"
    assert studio.review.part_label.text() == "00:02.0 → 00:03.0"


def test_typing_updates_the_model_and_autosaves(studio, ready_project, monkeypatch, qtbot):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    studio.analyzed((ready_project, "", []))
    studio.review.editor.setPlainText("  Xin   chào\nbạn  ")
    assert studio.review.model.data(studio.review.model.index(0, 1)) == "Xin chào bạn"
    assert ready_project.segments[0].vietnamese == "  Xin   chào\nbạn  "
    assert studio.review.save_label.text() == "Đang lưu…"
    qtbot.waitUntil(lambda: studio.review.save_label.text() == "Đã lưu trên máy", timeout=2000)
    saved = json.loads((ready_project.folder / "project.json").read_text(encoding="utf-8"))
    assert saved["segments"][0]["vietnamese"] == "  Xin   chào\nbạn  "


def test_skip_marks_the_row_and_clears_the_editor(studio, ready_project, monkeypatch, qtbot):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    studio.analyzed((ready_project, "", []))
    studio.review.skip_button.click()
    assert ready_project.segments[0].vietnamese == ""
    assert studio.review.model.data(studio.review.model.index(0, 1)) == "Đã bỏ qua"
    assert studio.review.editor_text() == ""
    assert studio.review.part_speed.input.value() == 1 and "Tự động" in studio.review.speed_hint.text()


def test_speed_changes_persist(studio, ready_project, monkeypatch, qtbot):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    studio.analyzed((ready_project, "", []))
    studio.review.part_speed.slider.setValue(150)
    assert ready_project.segments[0].speech_speed == 1.5
    studio.review.table.selectRow(1)
    assert studio.review.part_speed.input.value() == 1 and "Tự động" in studio.review.speed_hint.text()
    studio.review.table.selectRow(0)
    assert studio.review.part_speed.input.value() == 1.5
    studio.review.auto_speed_button.click()
    assert ready_project.segments[0].speech_speed is None
    studio.review.project_speed.input.setValue(1.25)
    assert ready_project.speech_speed == 1.25
    qtbot.waitUntil(lambda: studio.review.save_label.text() == "Đã lưu trên máy", timeout=2000)
    saved = json.loads((ready_project.folder / "project.json").read_text(encoding="utf-8"))
    assert saved["speech_speed"] == 1.25 and saved["segments"][0]["speech_speed"] is None


def test_edit_on_untranslated_line_shows_review_once_complete(studio, pending_project, monkeypatch):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    studio.analyzed((pending_project, "", []))
    assert studio.stage == "translate" and studio.stage_state == "waiting"
    for index in range(3):
        studio.review.table.selectRow(index)
        studio.review.editor.setPlainText(f"Dòng {index}")
    assert studio.stage == "review" and studio.stage_state == "waiting"
    assert studio.export_page.export_button.isEnabled()


# --- voices ------------------------------------------------------------------------------------------


def test_voice_catalog_and_filters(studio):
    assert studio.provider_key == "edge" and studio.voice == "Hoài Mỹ"
    assert [studio.voice_controls.voice_box.itemText(i) for i in range(studio.voice_controls.voice_box.count())] == [
        "Hoài Mỹ",
        "Nam Minh",
    ]
    assert studio.voice_controls.gender_box.currentText() == "Tất cả"
    studio.voice_controls.gender_box.setCurrentText("Nữ")
    assert studio.voice == "Hoài Mỹ"
    studio.voice_controls.gender_box.setCurrentText("Nam")
    assert studio.voice == "Nam Minh"
    studio.voice_controls.provider_box.setCurrentText("Piper TTS")
    assert studio.provider_key == "piper" and studio.voice == "Piper (trên máy)"
    assert studio.voice_controls.gender_box.count() == 0 and not studio.voice_controls.gender_box.isEnabled()


def test_kokoro_presets_are_available_without_loading_the_model(studio, ready_project, monkeypatch):
    from videovietdub.tts import kokoro

    def unexpected_load(*_args):
        pytest.fail("Switching provider must work before the model is downloaded")

    monkeypatch.setattr(kokoro, "load_engine", unexpected_load)
    studio.analyzed((ready_project, "", []))
    studio.voice_controls.provider_box.setCurrentText("Kokoro tiếng Việt (trên máy)")
    assert studio.voice_controls.voice_ids == (
        "Hưng Thịnh",
        "Mạnh Dũng",
        "Ngọc Huyền",
        "Phát Tài",
        "Thành Đạt",
        "Thục Trinh",
    )
    studio.voice_controls.voice_box.setCurrentText("Thục Trinh")
    assert ready_project.provider_key == "kokoro"
    assert ready_project.voice == "Thục Trinh"
    assert json.loads((data_dir() / "voice-settings.json").read_text(encoding="utf-8")) == {
        "provider": "kokoro",
        "voice": "Thục Trinh",
    }


def test_change_voice_saves_preference_and_project(studio, ready_project, monkeypatch):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    studio.analyzed((ready_project, "", []))
    studio.voice_controls.voice_box.setCurrentText("Nam Minh")
    assert studio.voice == ready_project.voice == "Nam Minh"
    assert ready_project.tts_provider == "edge"
    assert json.loads((data_dir() / "voice-settings.json").read_text(encoding="utf-8")) == {
        "provider": "edge",
        "voice": "Nam Minh",
    }


def test_load_provider_voices_registers_the_catalog(studio, monkeypatch, qtbot):
    from videovietdub.tts import PROVIDERS
    from videovietdub.tts.base import Voice

    monkeypatch.setitem(
        PROVIDERS,
        "fake2",
        SimpleNamespace(
            label="Fake Two",
            voices=lambda report, cancel: [Voice("F", "F", "male", default=True), Voice("M", "M", "male")],
            online=False,
            suffix=".wav",
        ),
    )
    studio.voice_catalog.pop("fake2", None)
    studio.select_provider("fake2", "")
    studio.load_provider_voices(save_preference=False)
    settled(qtbot, studio)
    assert studio.voice_catalog["fake2"][0].id == "F"
    assert studio.voice == "F"
    studio.voice_controls.voice_box.setCurrentText("M")
    assert studio.voice == "M"


def test_sample_and_part_previews_play_audio(studio, ready_project, monkeypatch, qtbot):
    from videovietdub.core.speech import resolve_voice

    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    calls = []

    def preview_voice(project, part, progress, cancel):
        calls.append((resolve_voice(project, part), part.vietnamese))
        output = project.folder / "preview-vi.wav"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"RIFF")
        return output

    import videovietdub.core as core
    from videovietdub.core import timeline

    monkeypatch.setattr(core, "preview_voice", preview_voice)
    monkeypatch.setattr(
        timeline,
        "preview_segment",
        lambda project, index, part, progress, cancel, *, timing: (
            preview_voice(project, part, progress, cancel),
            VoiceTiming(index, 1.4, 1.0, 1.5),
        ),
    )
    studio.analyzed((ready_project, "", []))
    studio.voice_controls.sample_button.click()
    settled(qtbot, studio)
    assert calls == [(("edge", "Hoài Mỹ"), studio_module.SAMPLE_TEXT)]
    assert studio.played[-1].name == "preview-vi.wav"
    studio.voice_controls.voice_box.setCurrentText("Nam Minh")
    studio.voice_controls.sample_button.click()
    settled(qtbot, studio)
    assert calls[-1] == (("edge", "Nam Minh"), studio_module.SAMPLE_TEXT)
    studio.voice_controls.part_voice_button.click()
    settled(qtbot, studio)
    assert calls[-1] == (("edge", "Nam Minh"), "Xin chào.")
    assert studio.review.part_speed.slider.value() == 150
    assert ready_project.segments[0].speech_speed is None
    part = ready_project.segments[0]
    part.voice_provider, part.voice = "edge", "Hoài Mỹ"
    studio.controls()
    studio.voice_controls.regenerate_button.click()
    settled(qtbot, studio)
    assert len(calls) == 4 and part.tts_revisions
    assert calls[-1] == (("edge", "Hoài Mỹ"), "Xin chào.")
    assert studio.window.activity.status_label.full_text() == "Đã tạo lại giọng cho đoạn đã chọn"


def test_play_source_uses_audio_preview(studio, ready_project, monkeypatch, qtbot):
    import videovietdub.core as core

    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    seen = []

    def preview_source(project, part, output):
        seen.append((part.start, part.end))
        Path(output).write_bytes(b"RIFF")

    monkeypatch.setattr(core, "preview_source", preview_source)
    studio.analyzed((ready_project, "", []))
    studio.review.play_button.click()
    settled(qtbot, studio)
    assert seen == [(0, 1)] and studio.played[-1].name == "preview.wav"
    assert studio.window.activity.status_label.full_text() == "Đã mở đoạn gốc từ 00:00.0"


# --- processing options and prompts ---------------------------------------------------------------------


def test_mode_and_translator_are_shared_and_saved(studio):
    studio.source.mode_box.setCurrentText("Nhanh")
    assert studio.mode == "Nhanh" and "Chép lời nhanh hơn" in studio.source.hint_label.text()
    studio.source.translator_box.setCurrentText("M2M100")
    assert studio.translator == "m2m100"
    assert studio.translate.translator_box.currentText() == "M2M100"
    assert json.loads((data_dir() / "translator-settings.json").read_text(encoding="utf-8")) == {"translator": "m2m100"}
    studio.translate.translator_box.setCurrentText("TranslateGemma 4B")
    assert studio.source.translator_box.currentText() == "TranslateGemma 4B"
    assert studio.translator == "gemma"


def test_confirm_downloads_answers(studio, monkeypatch):
    import videovietdub.core.translation as translation

    monkeypatch.setattr(translation, "pending_downloads", lambda: ["Ollama (~1.7 GB)", "mô hình (~3.3 GB)"])
    asked = []
    monkeypatch.setattr(prompts, "ask_yes_no_cancel", lambda parent, title, text: asked.append(text) or None)
    assert studio.confirm_downloads("gemma") is False
    assert asked and "TranslateGemma 4B" in asked[0]
    monkeypatch.setattr(prompts, "ask_yes_no_cancel", lambda parent, title, text: False)
    assert studio.confirm_downloads("gemma") is True and studio.translator == "m2m100"
    monkeypatch.setattr(prompts, "ask_yes_no_cancel", lambda parent, title, text: True)
    assert studio.confirm_downloads("gemma") is True
    monkeypatch.setattr(prompts, "ask_yes_no_cancel", lambda *a: pytest.fail("must not ask for M2M100"))
    assert studio.confirm_downloads("m2m100") is True
    monkeypatch.setattr(translation, "pending_downloads", lambda: [])
    monkeypatch.setattr(prompts, "ask_yes_no_cancel", lambda *a: pytest.fail("must not ask when ready"))
    assert studio.confirm_downloads("gemma") is True


def test_start_online_video_validates_the_link(studio, monkeypatch):
    warnings = []
    monkeypatch.setattr(prompts, "warning", lambda parent, text, *a: warnings.append(text))
    studio.start_online_video("not a link")
    assert warnings == ["Hãy nhập link của một video YouTube hoặc Bilibili."]
    started = []
    monkeypatch.setattr(studio, "start_project", lambda origin, is_local: started.append(origin))
    studio.start_online_video("https://youtu.be/dQw4w9WgXcQ")
    assert started == ["https://www.youtube.com/watch?v=dQw4w9WgXcQ"]


@pytest.mark.parametrize("subtitle_only", [False, True])
def test_start_project_runs_the_pipeline(studio, pending_project, monkeypatch, qtbot, subtitle_only):
    from threading import Event

    proceed = Event()
    studio.source.subtitle_only.setChecked(subtitle_only)
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    monkeypatch.setattr(studio, "confirm_downloads", lambda translator: True)

    def create_project(origin, is_local, progress, *, workspace, initial_voice, dubbing_enabled, cancel):
        assert dubbing_enabled is (not subtitle_only)
        pending_project.dubbing_enabled = dubbing_enabled
        pending_project.tts_provider, pending_project.voice = initial_voice
        pending_project.folder.mkdir(parents=True, exist_ok=True)
        (pending_project.folder / "source.mp4").write_bytes(b"")
        progress(Progress("source", "Đang tải", 0.5))
        return pending_project

    def analyze(project, progress, *, rapid, translator, cancel):
        assert proceed.wait(5)
        progress(Progress("translate", "Đang dịch", 1))
        for part in project.segments:
            part.vietnamese = "Dịch " + part.original
        return project, "", ["xong"]

    monkeypatch.setattr(studio_module, "create_project", create_project)
    monkeypatch.setattr(studio_module, "analyze", analyze)
    studio.start_project("https://x", False)
    assert studio.runner.busy and not studio.window.new_window_button.isEnabled()
    assert not studio.window.sidebar.items[StepId.SOURCE].isEnabled()
    proceed.set()
    settled(qtbot, studio)
    assert studio.window.current_page().step_id == StepId.REVIEW
    assert pending_project.tts_provider == "edge" and pending_project.voice == "Hoài Mỹ"
    assert studio.window.new_window_button.isEnabled()
    assert studio.window.activity.status_label.full_text() == "Bản nháp sẵn sàng để duyệt"


def test_retry_uses_the_translator_and_mode(studio, pending_project, monkeypatch, qtbot):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    monkeypatch.setattr(studio, "confirm_downloads", lambda translator: True)
    studio.analyzed((pending_project, "", []))
    seen = []

    def analyze(project, progress, *, rapid, translator, cancel):
        seen.append((rapid, translator))
        raise RuntimeError("boom")

    monkeypatch.setattr(studio_module, "analyze", analyze)
    errors = []
    monkeypatch.setattr(prompts, "error", lambda parent, text, *a: errors.append(text))
    studio.mode = "Nhanh"
    studio.set_translator("m2m100")
    studio.translate.retry_button.click()
    settled(qtbot, studio)
    assert seen == [(True, "m2m100")]
    assert errors and "Xử lý thất bại" in errors[0]
    assert studio.window.activity.status_label.full_text() == "Thao tác bị gián đoạn"


def test_cancel_keeps_the_interrupted_project(studio, pending_project, monkeypatch, qtbot):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    monkeypatch.setattr(studio, "confirm_downloads", lambda translator: True)
    from videovietdub.runtime import check_cancel

    def create_project(origin, is_local, progress, *, workspace, initial_voice, dubbing_enabled, cancel):
        pending_project.dubbing_enabled = dubbing_enabled
        pending_project.tts_provider, pending_project.voice = initial_voice
        pending_project.folder.mkdir(parents=True, exist_ok=True)
        (pending_project.folder / "source.mp4").write_bytes(b"")
        return pending_project

    def analyze(project, progress, *, rapid, translator, cancel):
        cancel.wait(5)
        check_cancel(cancel)
        raise AssertionError("must be cancelled before analysing")

    monkeypatch.setattr(studio_module, "create_project", create_project)
    monkeypatch.setattr(studio_module, "analyze", analyze)
    studio.start_project("https://x", False)
    qtbot.waitUntil(lambda: studio.runner.can_cancel, timeout=2000)
    studio.window.activity.cancel_button.click()
    settled(qtbot, studio)
    assert studio.session.project is pending_project
    assert studio.window.activity.status_label.full_text() == "Đã hủy tác vụ"
    assert not studio.window.activity.cancel_button.isVisible()  # no longer cancellable: the button hides


# --- dialogs, windows, export --------------------------------------------------------------------------


def test_timing_report_and_jump_to_segment(studio, ready_project, monkeypatch, qtbot):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    monkeypatch.setattr(prompts, "ask_ok_cancel", lambda *a, **kw: True)
    monkeypatch.setattr(
        studio_module,
        "check_voice_timing",
        lambda project, progress, cancel: [
            VoiceTiming(0, 0.5, 1.0, 1.0),
            VoiceTiming(1, 2.5, 1.0, 2.0, error="quá dài", too_long=True),
        ],
    )
    studio.analyzed((ready_project, "", []))
    studio.check_timing()
    settled(qtbot, studio)
    dialog = studio.timing_report
    assert dialog is not None and dialog.isVisible()
    headings = [label.text() for label in dialog.findChildren(QLabel)]
    assert "1 đoạn cần chỉnh · 1 đoạn khớp" in headings  # shown as the dialog's card subtitle
    assert dialog.model.segment_index(0) == 1 and dialog.model.detail(0) == "quá dài"
    dialog.jump()
    assert studio.window.current_page().step_id == StepId.REVIEW
    assert studio.selected == 1 and studio.review.editor_text() == "Bạn khỏe không?"
    assert studio.review.part_speed.input.value() == 2.0
    assert ready_project.segments[1].speech_speed is None and "Chưa khớp" in studio.review.speed_hint.text()
    assert studio.timing_report is None and not dialog.isVisible()
    assert not studio.close_timing_report()


def test_speaker_dialog_assigns_actor_and_segment_voice(studio, ready_project):
    studio.analyzed((ready_project, "", []))
    studio.review.assign_speaker_action.trigger()
    dialog = studio.task_dialog
    dialog.add_speaker()
    dialog.name.setText("Người dẫn")
    dialog.person_voice.provider.setCurrentIndex(dialog.person_voice.provider.findData("edge"))
    dialog.person_voice.voice.setCurrentIndex(dialog.person_voice.voice.findData("Nam Minh"))
    dialog.part_voice.provider.setCurrentIndex(dialog.part_voice.provider.findData("piper"))
    dialog.save_button.click()
    first = ready_project.segments[0]
    assert ready_project.speakers[first.speaker_id].voice == "Nam Minh"
    assert first.voice_provider == "piper"
    assert studio.review.part_context.text() == "Người dẫn · VAIS 1000"
    assert studio.review.voice.part_voice_button.isEnabled()


def test_audio_mix_dialog_saves_only_on_acceptance(studio, ready_project, tmp_path):
    studio.analyzed((ready_project, "", []))
    studio.export_page.audio_button.click()
    dialog = studio.task_dialog
    assert not dialog.isWindow()
    assert dialog.voice_db.lineEdit().width() >= dialog.voice_db.fontMetrics().horizontalAdvance("0 dB")
    dialog.mode.setCurrentIndex(dialog.mode.findData("track"))
    track = tmp_path / "my-track.wav"
    track.touch()
    dialog.track.setText(str(track))
    dialog.background_db.setValue(-11)
    assert ready_project.audio_mix.mode == "voice"
    dialog.save_button.click()
    assert ready_project.audio_mix.mode == "track" and ready_project.audio_mix.background_db == -11
    assert "Tệp nền riêng" in studio.export_page.summary_detail.text()


def test_draft_srt_roundtrip_is_reviewed_on_import(studio, ready_project, qtbot, monkeypatch, tmp_path):
    studio.analyzed((ready_project, "", []))
    path = tmp_path / "draft.srt"
    monkeypatch.setattr(prompts, "choose_srt", lambda *args, **kwargs: str(path))
    studio.review.export_srt_action.trigger()
    contents = path.read_text(encoding="utf-8")
    assert "00:00:00,000 --> 00:00:01,000" in contents and "Xin chào." in contents
    path.write_text(contents.replace("Xin chào.", "Lời đã sửa trong SRT."), encoding="utf-8")

    class AcceptChanges(SubtitleImportDialog):
        def exec(self):
            assert self.changes() == {0: "Lời đã sửa trong SRT."}
            return QDialog.Accepted

    monkeypatch.setattr(studio_module, "SubtitleImportDialog", AcceptChanges)
    studio.review.import_srt_action.trigger()
    settled(qtbot, studio)
    assert studio.review.editor_text() == "Lời đã sửa trong SRT."
    assert ready_project.segments[0].end == 1 and ready_project.segments[1].vietnamese == "Bạn khỏe không?"
    studio.review.undo_timeline_action.trigger()
    assert studio.review.editor_text() == "Xin chào."


def test_shortening_requires_acceptance_and_can_preview(studio, ready_project, qtbot, monkeypatch):
    from videovietdub.core import timeline

    line = "Như các bạn có thể thấy, đây là pin mới."
    ready_project.segments[0].vietnamese = line
    studio.analyzed((ready_project, "", []))
    timing = VoiceTiming(0, 2.5, 1.0, 2.0, error="quá dài", too_long=True)
    studio.set_segment_timings([timing])
    studio.show_timing_report(ready_project, [timing])

    def preview(project, index, part, progress, cancel, *, timing):
        assert part.vietnamese == "Đây là pin mới." and index == 0
        return project.folder / "preview-vi.wav", VoiceTiming(0, 1.2, 1.0, 1.25)

    monkeypatch.setattr(timeline, "preview_segment", preview)
    monkeypatch.setattr(prompts, "ask_ok_cancel", lambda *a, **kw: True)
    studio.timing_report.shorten_button.click()
    settled(qtbot, studio)
    dialog = studio.window.findChild(ShorteningDialog)
    assert dialog.isVisible() and not dialog.isWindow()
    assert ready_project.segments[0].vietnamese == line
    dialog.preview.click()
    settled(qtbot, studio)
    assert studio.played[-1].name == "preview-vi.wav" and "1,25×" in dialog.info.text()
    assert ready_project.segments[0].vietnamese == line
    dialog.apply.click()
    assert studio.review.editor_text() == "Đây là pin mới."
    studio.review.undo_timeline_action.trigger()
    assert studio.review.editor_text() == line


def test_check_timing_asks_before_using_edge(studio, ready_project, monkeypatch):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    monkeypatch.setattr(prompts, "ask_ok_cancel", lambda *a: False)
    studio.analyzed((ready_project, "", []))
    monkeypatch.setattr(studio_module, "check_voice_timing", lambda *a: pytest.fail("must not run"))
    studio.check_timing()
    assert not studio.runner.busy


def test_subtitle_only_mode_never_loads_voices_and_is_saved(studio, ready_project, tmp_path, qtbot, monkeypatch):
    from dataclasses import replace

    ready_project.tts_provider, ready_project.voice = "v3turbo", ""
    studio.folders = replace(studio.folders, output=tmp_path / "result")

    def forbidden(*_args, **_kwargs):
        pytest.fail("Subtitle-only mode must not load or use local TTS")

    monkeypatch.setattr(studio_module.PROVIDERS["v3turbo"], "voices", forbidden)
    monkeypatch.setattr(studio_module, "uses_online_voice", forbidden)
    studio.analyzed((ready_project, "", []))
    qtbot.wait(30)
    assert not studio.runner.busy
    studio.export_page.subtitle_only.click()
    assert not ready_project.dubbing_enabled
    assert studio.export_page.export_button.isEnabled()
    assert studio.export_page.audio_button.isHidden()
    assert studio.review.voice.settings.isHidden()
    assert studio.window.sidebar.items[StepId.REVIEW].name_label.text() == "Duyệt bản dịch"
    studio.load_provider_voices()
    studio.check_timing()
    studio.play_voice(sample=True)
    studio.open_audio_mix()
    assert not studio.runner.busy and not studio.window.tools.panels

    asked = []
    monkeypatch.setattr(prompts, "ask_ok_cancel", lambda _, text, title: asked.append(text) or True)

    def export(project, folder, progress, cancel, **_kwargs):
        assert not project.dubbing_enabled
        result = folder / "video có phụ đề"
        result.mkdir()
        for name in ("Tieng Viet.mp4", "Tieng Viet.srt"):
            (result / name).write_bytes(b"test")
        return result, []

    monkeypatch.setattr(studio_module, "export_project", export)
    studio.export_page.export_button.click()
    settled(qtbot, studio)
    assert len(asked) == 1 and "giữ âm thanh gốc" in asked[0] and "MP3" not in asked[0]
    assert studio.window.sidebar.items[StepId.REVIEW].state == StepState.DONE
    assert studio.window.sidebar.items[StepId.EXPORT].state == StepState.DONE
    saved = Project.load(ready_project.folder / "project.json")
    assert not saved.dubbing_enabled and Path(saved.last_export).is_dir()
    studio.analyzed((saved, "", []))
    assert studio.export_page.subtitle_only.isChecked() and not studio.runner.busy


def test_dub_export_loads_uncached_voice_catalog_on_demand(studio, ready_project, qtbot, monkeypatch):
    from videovietdub.tts.base import Voice

    ready_project.tts_provider, ready_project.voice = "v3turbo", ""
    loads, asked = [], []

    def voices(report, cancel):
        loads.append(True)
        return [Voice("Giọng thử", "Giọng thử", default=True)]

    monkeypatch.setattr(studio_module.PROVIDERS["v3turbo"], "voices", voices)
    monkeypatch.setattr(prompts, "ask_ok_cancel", lambda _, text, title: asked.append(text) and True)
    studio.analyzed((ready_project, "", []))
    assert not loads and studio.export_page.export_button.isEnabled()
    studio.export_page.export_button.click()
    settled(qtbot, studio)
    assert len(loads) == len(asked) == 1 and "MP3" in asked[0]
    assert ready_project.voice == "Giọng thử"


def test_export_runs_and_reports_output(studio, ready_project, tmp_path, monkeypatch, qtbot):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    asked = []
    monkeypatch.setattr(prompts, "ask_ok_cancel", lambda parent, text, title: asked.append(text) or True)
    studio.analyzed((ready_project, "", []))
    target = tmp_path / "out" / "Video - Tieng Viet - abc123"

    def fake_export(project, folder, progress, cancel, *, on_timing=None, on_quality=None):
        target.mkdir(parents=True)
        (target / "Tieng Viet.mp3").write_bytes(b"0")
        (target / "Tieng Viet.mp4").write_bytes(b"0")
        (target / "Tieng Viet.srt").write_bytes(b"0")
        return target, []

    monkeypatch.setattr(studio_module, "export_project", fake_export)
    studio.export_page.export_button.click()
    assert asked and "Microsoft Edge" in asked[0]
    settled(qtbot, studio)
    assert studio.export_dir == target and studio.export_page.output_label.isVisibleTo(studio.export_page)
    assert studio.window.sidebar.items[StepId.EXPORT].state == StepState.DONE
    assert studio.window.activity.status_label.full_text() == "Đã xuất MP3, MP4, SRT và báo cáo"
    # Editing after export returns the step rail to the review state.
    studio.review.editor.setPlainText("Sửa sau xuất")
    assert studio.stage == "review"


def test_open_recent_refuses_a_locked_project(studio, ready_project, monkeypatch):
    monkeypatch.setattr(
        studio, "folders", SimpleNamespace(recent_projects=lambda: [ready_project.folder / "project.json"])
    )
    ready_project.save()
    holder = FileLock(ready_project.folder / ".open.lock")
    assert holder.acquire(blocking=False)
    infos = []
    monkeypatch.setattr(prompts, "info", lambda parent, text, *a: infos.append(text))
    monkeypatch.setattr(
        studio_module,
        "OpenProjectDialog",
        lambda projects, parent: SimpleNamespace(exec=lambda: 1, selected_project=lambda: ready_project),
    )
    studio.open_recent()
    assert infos == ["Dự án này đang mở ở cửa sổ khác. Hãy dùng cửa sổ đó."]
    holder.release()
    monkeypatch.setattr(prompts, "info", lambda *a: pytest.fail("should open"))
    studio.open_recent()
    assert studio.session.project is ready_project and studio.window.current_page().step_id == StepId.REVIEW


def test_open_recent_without_projects(studio, monkeypatch):
    monkeypatch.setattr(studio, "folders", SimpleNamespace(recent_projects=lambda: []))
    infos = []
    monkeypatch.setattr(prompts, "info", lambda parent, text, *a: infos.append(text))
    studio.open_recent()
    assert infos == ["Chưa có dự án đã lưu."]


def test_open_settings_applies_folders(studio, tmp_path, monkeypatch):
    workspace, output, models = tmp_path / "ws", tmp_path / "out", tmp_path / "AI"
    chosen = studio.folders.change(workspace, output, models)
    messages = []
    monkeypatch.setattr(prompts, "info", lambda parent, message: messages.append(message))
    monkeypatch.setattr(
        studio_module,
        "SettingsDialog",
        lambda folders, parent: SimpleNamespace(exec=lambda: 1, result_settings=lambda: chosen),
    )
    studio.open_settings()
    assert studio.folders == chosen
    assert workspace.is_dir() and output.is_dir() and models.is_dir()
    settings = json.loads((data_dir() / "folders.json").read_text(encoding="utf-8"))
    assert settings["output"] == str(output) and settings["models"] == str(models)
    assert len(messages) == 1 and "mở lại" in messages[0]


def test_open_new_window_spawns_the_module(studio, monkeypatch):
    calls = []
    monkeypatch.setattr(studio_module.subprocess, "Popen", lambda args, **kwargs: calls.append((args, kwargs)))
    monkeypatch.setattr(studio_module.sys, "executable", sys.executable)
    studio.open_new_window()
    args, kwargs = calls[0]
    assert args[args.index("-m") + 1] == "videovietdub" and args[-1] == "1" and "-B" in args
    assert kwargs["cwd"] == str(studio_module.APP_ROOT)


def test_close_refuses_while_busy_then_saves(studio, ready_project, monkeypatch, qtbot):
    import time

    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    studio.analyzed((ready_project, "", []))
    infos = []
    monkeypatch.setattr(prompts, "info", lambda parent, text, *a: infos.append(text))
    studio.run_task(lambda progress: time.sleep(0.3), lambda result: None, "preview")
    assert not studio.close() and infos == ["Hãy đợi thao tác hiện tại hoàn tất trước khi đóng."]
    settled(qtbot, studio)
    studio.review.editor.setPlainText("Trước khi đóng")
    assert studio.close()
    assert (
        json.loads((ready_project.folder / "project.json").read_text(encoding="utf-8"))["segments"][0]["vietnamese"]
        == "Trước khi đóng"
    )
    assert studio.session.lock is None
    assert FileLock(ready_project.folder / ".open.lock").acquire(blocking=False)


def test_window_title_and_metadata(studio, ready_project, monkeypatch):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    ready_project.title = "X" * 80
    studio.analyzed((ready_project, "", []))
    assert studio.window.windowTitle().startswith("X" * 59 + "… · ")
    assert studio.window.title_label.full_text() == "X" * 80  # elided on screen, complete in the tooltip
    assert studio.window.title_label.toolTip() == "X" * 80
    assert "3 đoạn" in studio.window.metadata_label.text() and "00:03.0" in studio.window.metadata_label.text()
    ready_project.segments[2].vietnamese = None
    studio.update_metadata()
    assert "1 đoạn chưa có bản dịch" in studio.window.metadata_label.text()


def test_elapsed_label_follows_the_runner(studio, monkeypatch, qtbot):
    import time

    studio.run_task(lambda progress: time.sleep(0.3), lambda result: None, "preview")
    studio.update_elapsed()
    assert studio.window.activity.elapsed_label.text() == "Đã chạy 00:00"
    settled(qtbot, studio)
    studio.update_elapsed()
    assert studio.window.activity.elapsed_label.text() == ""
    assert format_timestamp(1.5) == "00:01.5"


# --- data-derived step states and project rename (M1) --------------------------------------------------------


def test_sidebar_completion_follows_project_data(studio, ready_project, tmp_path, monkeypatch, qtbot):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    monkeypatch.setattr(prompts, "ask_ok_cancel", lambda *a, **kw: True)
    items = studio.window.sidebar.items
    studio.analyzed((ready_project, "", []))
    assert items[StepId.TRANSCRIBE].state == StepState.DONE
    assert items[StepId.TRANSLATE].state == StepState.DONE
    # Translations exist but were never confirmed: the review step is not complete.
    assert items[StepId.REVIEW].state == StepState.WAITING
    assert StepId.VOICE not in items and items[StepId.EXPORT].state == StepState.IDLE
    assert items[StepId.SOURCE].state == StepState.DONE and items[StepId.REVIEW].active

    # Confirming the export marks the review as complete; a valid output marks the export as complete.
    target = tmp_path / "out" / "Video - Tieng Viet - abc"

    def fake_export(project, folder, progress, cancel, *, on_timing=None, on_quality=None):
        target.mkdir(parents=True)
        (target / "Tieng Viet.mp3").write_bytes(b"0")
        (target / "Tieng Viet.mp4").write_bytes(b"0")
        (target / "Tieng Viet.srt").write_bytes(b"0")
        return target, []

    monkeypatch.setattr(studio_module, "export_project", fake_export)
    studio.export_page.export_button.click()
    settled(qtbot, studio)
    assert items[StepId.REVIEW].state == StepState.DONE
    assert items[StepId.EXPORT].state == StepState.DONE

    # Editing after the confirmation reopens the review and the voice step.
    studio.review.editor.setPlainText("Sửa sau khi xuất")
    assert items[StepId.REVIEW].state != StepState.DONE


def test_timing_check_alone_does_not_complete_review(studio, ready_project, monkeypatch, qtbot):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    monkeypatch.setattr(prompts, "ask_ok_cancel", lambda *a, **kw: True)
    studio.analyzed((ready_project, "", []))
    monkeypatch.setattr(studio_module, "check_voice_timing", lambda *a: [VoiceTiming(0, 0.5, 1.0, 1.0)])
    studio.check_timing()
    settled(qtbot, studio)
    items = studio.window.sidebar.items
    assert items[StepId.REVIEW].state != StepState.DONE
    assert studio.clips_ready  # every clip was generated


def test_rename_project(studio, ready_project, monkeypatch, qtbot):
    monkeypatch.setattr(prompts, "warning", lambda *args: None)
    studio.analyzed((ready_project, "", []))
    asked = []
    monkeypatch.setattr(prompts, "ask_text", lambda parent, title, text, default="": asked.append(default) or "Tên mới")
    studio.window.project_header.rename_button.click()
    qtbot.waitUntil(lambda: studio.review.save_label.text() == "Đã lưu trên máy", timeout=2000)
    assert asked == ["Video thử"] and ready_project.title == "Tên mới"
    assert studio.window.title_label.full_text() == "Tên mới" and studio.window.windowTitle().startswith("Tên mới")
    monkeypatch.setattr(prompts, "ask_text", lambda *a, **k: "")
    studio.window.project_header.rename_button.click()
    assert ready_project.title == "Tên mới"


def test_workspace_preserves_review_selection_after_back(studio, ready_project):
    studio.analyzed((ready_project, "", []))
    studio.review.select_row(1)
    studio.review.assign_speaker_action.trigger()
    dialog = studio.task_dialog
    assert studio.window.tools.panels[-1][0] is dialog
    assert not dialog.isWindow()
    assert not studio.window.sidebar.isVisible()
    studio.window.tools.back.click()
    assert not studio.window.tools.panels
    assert studio.window.sidebar.isVisible()
    assert studio.selected == 1 and studio.review.editor_text() == "Bạn khỏe không?"


def test_ocr_progress_and_errors_stay_in_the_workspace(studio, ready_project, qtbot, monkeypatch):
    from threading import Event

    import numpy as np
    from PySide6.QtWidgets import QApplication

    from videovietdub.core.subtitle_ocr import DEFAULT_AREA
    from videovietdub.runtime import PipelineError

    size = (640, 360)
    image = np.zeros((360, 640, 3), dtype=np.uint8)
    monkeypatch.setattr(studio, "open_export_preview", lambda _project, ready: ready((image, size, 0.0)))
    monkeypatch.setattr(studio_module, "OCR_ASSETS", ())
    finished = Event()

    def scan(project, area, start, end, progress, cancel, download):
        progress(Progress("preview", "Đang chạy OCR", 0.5))
        finished.wait(5)
        raise PipelineError("Không đọc được model OCR.")

    monkeypatch.setattr(studio_module, "scan_subtitles", scan)
    studio.analyzed((ready_project, "", []))
    studio.open_ocr()
    dialog = studio.task_dialog
    assert not dialog.isWindow() and studio.window.tools.panels[-1][0] is dialog
    dialog.scan_requested.emit(DEFAULT_AREA, 0.0, 2.0)
    qtbot.waitUntil(lambda: "Đang chạy OCR" in dialog.note.text())
    assert dialog.cancel_task.isVisible() and QApplication.activeModalWidget() is None
    finished.set()
    settled(qtbot, studio)
    assert studio.window.notice.text.text() == "Không đọc được model OCR."
    assert QApplication.activeModalWidget() is None


def test_batch_worker_and_cancel_run_inside_the_workspace(studio, qtbot, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from videovietdub.core import translation
    from videovietdub.core.batch import BatchStore
    from videovietdub.runtime import TaskCancelled
    from videovietdub.ui.dialogs import batch

    def transcribe(job, progress, cancel):
        progress(Progress("transcribe", "Đang chạy model", 0.4))
        if cancel.wait(5):
            raise TaskCancelled()
        raise AssertionError("The in-app Queue cancel button did not stop the worker")

    monkeypatch.setattr(batch, "run_batch_job", transcribe)
    monkeypatch.setattr(translation, "pending_downloads", lambda: ["TranslateGemma"])
    studio.translator = "gemma"
    studio.open_batch()
    dialog = studio.window.tools.panels[-1][0]
    competing = BatchStore()
    assert not competing.lock.acquire(blocking=False)
    assert not dialog.isWindow() and QApplication.activeModalWidget() is None
    dialog.links.setPlainText("https://www.bilibili.com/video/BV12W421A7tU")
    dialog.add_links.click()
    notice = studio.window.notice
    consent = []

    def accept_download():
        consent.append((notice.isVisible(), QApplication.activeModalWidget()))
        notice.finish(True)

    QTimer.singleShot(0, accept_download)
    dialog.start_button.click()
    assert consent == [(True, None)]
    qtbot.waitUntil(lambda: dialog.bar.value() == 40)
    assert "Đang chạy model" in dialog.status.text()
    assert QApplication.activeModalWidget() is None
    dialog.cancel_button.click()
    qtbot.waitUntil(lambda: not dialog.running)
    assert dialog.jobs[0].state == "cancelled"
    studio.window.tools.back.click()
    assert not studio.window.tools.panels
    assert competing.lock.acquire(blocking=False)
    competing.lock.release()


def test_confirmation_and_error_use_the_main_window(studio):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QPushButton

    window = studio.window
    states = []

    def decline():
        states.append((window.notice.isVisible(), QApplication.activeModalWidget(), window.body.isEnabled()))
        button = next(button for button in window.notice.findChildren(QPushButton) if button.text() == "Hủy")
        button.click()

    QTimer.singleShot(0, decline)
    assert prompts.ask_ok_cancel(window, "Xác nhận nội dung", "Xuất tệp") is False
    assert states == [(True, None, False)]
    assert window.body.isEnabled() and not window.notice.isVisible()
    studio.show_error("Không đọc được video.")
    assert window.notice.isVisible() and window.notice.text.text() == "Không đọc được video."
    assert QApplication.activeModalWidget() is None
