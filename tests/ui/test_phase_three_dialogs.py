import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
import pytest

from videovietdub.core.models import VideoOutput
from videovietdub.core.subtitle_ocr import OCRResult
from videovietdub.ui.dialogs.subtitle_ocr import SubtitleOCRDialog, parse_stamp
from videovietdub.ui.dialogs.video_output import VideoOutputDialog


def test_ocr_selection_requires_manual_confirmation(sample_project, qtbot):
    image = np.zeros((90, 160, 3), dtype=np.uint8)
    dialog = SubtitleOCRDialog(sample_project, image, (160, 90), 0.5)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitExposed(dialog)
    dialog.display_results(
        [OCRResult(0, "欢迎来到越南。", "欢迎来到越南", 0.98, 0.5), OCRResult(1, "请检查设备", "请检查电池", 0.96, 1.5)]
    )
    assert dialog.replacements() == {}
    assert not dialog.table.item(0, 0).flags() & Qt.ItemIsEnabled
    assert "Khác Whisper" in dialog.table.item(1, 4).text()
    dialog.table.item(1, 3).setText("请检查电池容量")
    dialog.table.item(1, 0).setCheckState(Qt.Checked)
    assert dialog.replacements() == {1: "请检查电池容量"}
    with qtbot.waitSignal(dialog.apply_requested) as signal:
        dialog.apply_button.click()
    assert signal.args == [{1: "请检查电池容量"}]
    assert parse_stamp("04:48.7") == 288.7
    assert parse_stamp("01:02:03.250") == 3723.25


def test_format_dialog_previews_and_reports_reencoding(qtbot):
    image = np.zeros((90, 160, 3), dtype=np.uint8)
    dialog = VideoOutputDialog(VideoOutput(), image, (160, 90), "Đây là phụ đề để xem thử")
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitExposed(dialog)
    assert not dialog.options.reencode and not dialog.fit.isEnabled()
    dialog.ratio.setCurrentIndex(dialog.ratio.findData("9:16"))
    dialog.burn.setChecked(True)
    dialog.position.setCurrentIndex(dialog.position.findData("top"))
    QTest.qWait(25)
    assert dialog.options.reencode and dialog.fit.isEnabled()
    assert dialog.options.subtitle_position == "top"
    assert "mã hóa lại" in dialog.message.text()
    assert not dialog.preview.grab().isNull()


def test_queue_can_close_mid_item_then_resume_past_failure(tmp_path, qtbot, monkeypatch):
    from videovietdub.core.batch import BatchStore
    from videovietdub.core.models import Progress, Project, Segment
    from videovietdub.runtime import PipelineError, TaskCancelled
    from videovietdub.ui.dialogs import batch

    store = BatchStore(tmp_path / "batch.json")
    defaults = dict(workspace=tmp_path, rapid=True, translator="m2m100", provider="edge", voice="Hoài Mỹ")
    dialog = batch.BatchDialog(store, [], defaults, lambda key: key)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.add_sources([str(tmp_path / f"{name}.mp4") for name in ("one", "broken", "two")], local=True)

    def interrupt_job(job, report, cancel):
        report(Progress("translate", "Đang dịch"))
        if cancel.wait(4):
            raise TaskCancelled()
        pytest.fail("The queue should cancel this item when the window closes")

    monkeypatch.setattr(batch, "run_batch_job", interrupt_job)
    dialog.start()
    qtbot.waitUntil(lambda: dialog.jobs[0].step == "translate")
    with qtbot.waitSignal(dialog.finished):
        dialog.close()
    assert [(job.state, job.step) for job in store.load()] == [
        ("waiting", "translate"),
        ("waiting", "source"),
        ("waiting", "source"),
    ]

    def finish_job(job, report, cancel):
        if job.label == "broken.mp4":
            raise PipelineError("Tệp lỗi")
        draft = Project(tmp_path, job.label, job.source, segments=[Segment(0, 1, "Hello", "Chào")])
        return draft, "", []

    monkeypatch.setattr(batch, "run_batch_job", finish_job)
    resumed = batch.BatchDialog(store, store.load(), defaults, lambda key: key)
    qtbot.addWidget(resumed)
    resumed.show()
    resumed.start()
    qtbot.waitUntil(lambda: not resumed.running)
    assert [job.state for job in store.load()] == ["review", "error", "review"]
    assert "Tệp lỗi" in store.load()[1].detail


def test_queue_remove_is_persistent_and_keeps_the_draft(tmp_path, qtbot, monkeypatch):
    from videovietdub.core.batch import BatchStore
    from videovietdub.ui.dialogs import batch

    store = BatchStore(tmp_path / "batch.json")
    defaults = dict(workspace=tmp_path, rapid=True, translator="m2m100", provider="edge", voice="Hoài Mỹ")
    dialog = batch.BatchDialog(store, [], defaults, lambda key: key)
    qtbot.addWidget(dialog)
    sources = ["https://www.bilibili.com/video/BV12W421A7tU", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"]
    dialog.add_sources(sources, local=False)
    removed, running = dialog.jobs
    removed.project_file.parent.mkdir()
    removed.project_file.write_text("draft", encoding="utf-8")
    dialog.running = True
    dialog.current = 1
    dialog.table.selectRow(1)
    assert not dialog.remove_button.isEnabled()
    dialog.table.selectRow(0)
    assert dialog.remove_button.isEnabled()
    monkeypatch.setattr(batch.prompts, "ask_ok_cancel", lambda *args, **kwargs: False)
    dialog.remove_button.click()
    assert store.load() == [removed, running]
    monkeypatch.setattr(batch.prompts, "ask_ok_cancel", lambda *args, **kwargs: True)
    dialog.remove_button.click()
    assert store.load() == [running]
    assert dialog.current == 0 and dialog.table.rowCount() == 1
    assert removed.project_file.read_text(encoding="utf-8") == "draft"
    dialog.running = False
