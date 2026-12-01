from threading import Event
import time

import pytest

from videovietdub.core import Progress
from videovietdub.runtime import PipelineError, TaskCancelled, check_cancel
from videovietdub.ui.tasks import TaskRunner

pytestmark = pytest.mark.gui


def test_done_carries_result_and_runner_is_idle_first(qtbot):
    runner = TaskRunner()
    seen = []
    runner.done.connect(lambda result: seen.append((result, runner.busy)))
    with qtbot.waitSignal(runner.done, timeout=5000):
        assert runner.run(lambda report: 42, stage="source")
    assert seen == [(42, False)]
    assert runner.stage == "source" and runner.started_at is None
    assert runner.elapsed_text() == ""


def test_started_and_busy_changed_signals(qtbot):
    runner = TaskRunner()
    events = []
    runner.started.connect(events.append)
    runner.busyChanged.connect(lambda busy: events.append(busy))
    with qtbot.waitSignal(runner.done, timeout=5000):
        runner.run(lambda report: None, stage="voice")
    assert events == ["voice", True, False]


def test_progress_is_throttled_but_final_update_always_arrives(qtbot):
    runner = TaskRunner()
    seen = []

    def task(report):
        for index in range(60):
            report(Progress("transcribe", "Đang chép lời", index / 100))
        report(Progress("transcribe", "Đang chép lời", 1))

    runner.progress.connect(seen.append)
    with qtbot.waitSignal(runner.done, timeout=5000):
        runner.run(task, stage="transcribe")
    assert len(seen) < 60
    assert seen[-1].ratio == 1
    assert seen[0].ratio == 0


def test_label_change_is_never_throttled(qtbot):
    runner = TaskRunner()
    seen = []
    runner.progress.connect(seen.append)

    def task(report):
        for label in ("a", "b", "c"):
            report(Progress("voice", label, 0.5))

    with qtbot.waitSignal(runner.done, timeout=5000):
        runner.run(task, stage="voice")
    assert [update.label for update in seen] == ["a", "b", "c"]


def test_pipeline_error_text_and_hint(qtbot):
    runner = TaskRunner()
    seen = []
    runner.failed.connect(seen.append)

    def task(report):
        raise PipelineError("Không tải được video")

    with qtbot.waitSignal(runner.failed, timeout=5000):
        runner.run(task, stage="source", hint="Bạn có thể thử lại.")
    assert seen == ["Không tải được video\nBạn có thể thử lại."]


def test_unexpected_error_mentions_the_log(qtbot):
    runner = TaskRunner()
    seen = []
    runner.failed.connect(seen.append)

    def task(report):
        raise RuntimeError("boom")

    with qtbot.waitSignal(runner.failed, timeout=5000):
        runner.run(task, stage="source")
    assert "Xử lý thất bại" in seen[0] and "app.log" in seen[0]


def test_edge_hint_is_not_duplicated(qtbot):
    runner = TaskRunner()
    seen = []
    runner.failed.connect(seen.append)

    def task(report):
        raise PipelineError("Microsoft Edge TTS lỗi")

    with qtbot.waitSignal(runner.failed, timeout=5000):
        runner.run(task, stage="voice", hint="Bạn có thể đổi bộ tạo giọng và thử lại.")
    assert seen == ["Microsoft Edge TTS lỗi"]


def test_cancel_emits_cancelled(qtbot):
    runner = TaskRunner()

    def task(report, cancel):
        while True:
            check_cancel(cancel)
            time.sleep(0.01)

    with qtbot.waitSignal(runner.cancelled, timeout=5000):
        runner.run(task, stage="translate", cancellable=True)
        qtbot.waitUntil(lambda: runner.can_cancel, timeout=2000)
        runner.cancel()
        assert runner.cancel_requested
    assert not runner.can_cancel and not runner.busy


def test_cancellable_task_receives_the_event(qtbot):
    runner = TaskRunner()
    seen = []
    runner.done.connect(seen.append)
    with qtbot.waitSignal(runner.done, timeout=5000):
        runner.run(lambda report, cancel: isinstance(cancel, Event), stage="x", cancellable=True)
    assert seen == [True]


def test_run_refuses_while_busy(qtbot):
    runner = TaskRunner()

    def slow(report):
        time.sleep(0.3)

    with qtbot.waitSignal(runner.done, timeout=5000):
        assert runner.run(slow, stage="a")
        assert not runner.run(lambda report: 1, stage="b")
    assert runner.run(lambda report: 1, stage="b")
    qtbot.waitSignal(runner.done, timeout=5000)


def test_elapsed_text_while_running(qtbot):
    runner = TaskRunner()
    with qtbot.waitSignal(runner.done, timeout=5000):
        runner.run(lambda report: time.sleep(0.05), stage="a")
        assert runner.elapsed_text() == "Đã chạy 00:00"


def test_task_cancelled_exception_is_reported_as_cancel(qtbot):
    runner = TaskRunner()
    runner.failed.connect(lambda text: pytest.fail(f"failed instead of cancelled: {text}"))

    def task(report):
        raise TaskCancelled()

    with qtbot.waitSignal(runner.cancelled, timeout=5000):
        runner.run(task, stage="preview")
