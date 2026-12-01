from dataclasses import replace
import json

import pytest

from videovietdub.core.models import Project
from videovietdub.core.segment_edit import split_segment
from videovietdub.runtime import FileLock
from videovietdub.ui.project_session import SAVE_DELAY_MS, ProjectSession

pytestmark = pytest.mark.gui


def test_set_text_saves_after_the_delay(qtbot, sample_project):
    session = ProjectSession()
    statuses = []
    session.save_status.connect(statuses.append)
    session.set_project(sample_project)
    assert session.set_segment_text(0, "Xin chào")
    assert statuses == ["Đang lưu…"]
    assert (
        json.loads((sample_project.folder / "project.json").read_text(encoding="utf-8"))["segments"][0]["vietnamese"]
        is None
    )
    qtbot.waitUntil(lambda: statuses[-1] == "Đã lưu trên máy", timeout=SAVE_DELAY_MS + 2000)
    saved = json.loads((sample_project.folder / "project.json").read_text(encoding="utf-8"))
    assert saved["segments"][0]["vietnamese"] == "Xin chào"


def test_set_text_debounces(qtbot, sample_project, monkeypatch):
    saves = []
    monkeypatch.setattr(sample_project, "save", lambda: saves.append(1))
    session = ProjectSession()
    session.set_project(sample_project)
    for text in ("a", "ab", "abc"):
        session.set_segment_text(0, text)
    assert saves == []
    qtbot.waitUntil(lambda: bool(saves), timeout=SAVE_DELAY_MS + 2000)
    qtbot.wait(100)
    assert saves == [1]
    assert sample_project.segments[0].vietnamese == "abc"


def test_set_text_ignores_blank_on_untranslated_but_force_allows(qtbot, sample_project):
    session = ProjectSession()
    session.set_project(sample_project)
    assert not session.set_segment_text(0, "   ")
    assert session.set_segment_text(0, "", force=True)
    assert sample_project.segments[0].vietnamese == ""
    assert not session.set_segment_text(9, "x")
    assert not session.set_segment_text(None, "x")
    session._timer.stop()


def test_claim_refuses_a_project_locked_elsewhere(qtbot, sample_project, tmp_path):
    holder = FileLock(sample_project.folder / ".open.lock")
    assert holder.acquire(blocking=False)
    session = ProjectSession()
    assert not session.claim(sample_project)
    holder.release()
    assert session.claim(sample_project)
    assert session.claim(sample_project)  # same window re-claiming is fine
    assert not FileLock(sample_project.folder / ".open.lock").acquire(blocking=False)
    session.release()
    assert FileLock(sample_project.folder / ".open.lock").acquire(blocking=False)


def test_save_failure_reports_status_and_signal(qtbot, sample_project, monkeypatch):
    def boom():
        raise OSError("disk full")

    monkeypatch.setattr(sample_project, "save", boom)
    session = ProjectSession()
    statuses, failures = [], []
    session.save_status.connect(statuses.append)
    session.save_failed.connect(failures.append)
    session.set_project(sample_project)
    assert not session.save_now()
    assert statuses[-1] == "Chưa lưu được" and failures == [
        "Không lưu được bản chỉnh sửa. Hãy kiểm tra dung lượng ổ đĩa."
    ]


def test_speed_changes_request_save(qtbot, sample_project, monkeypatch):
    saves = []
    monkeypatch.setattr(sample_project, "save", lambda: saves.append(1))
    session = ProjectSession()
    changes = []
    session.speed_changed.connect(lambda: changes.append(1))
    session.set_project(sample_project)
    assert not session.set_project_speed(1.0)
    session.set_project_speed(1.25)
    session.set_segment_speed(1, 1.5)
    assert sample_project.speech_speed == 1.25 and sample_project.segments[1].speech_speed == 1.5
    assert changes == [1, 1]
    qtbot.waitUntil(lambda: bool(saves), timeout=SAVE_DELAY_MS + 2000)


def test_undo_segment_edit_can_reopen_and_preserves_unrelated_text(qtbot, sample_project):
    session = ProjectSession()
    session.set_project(sample_project)
    first = sample_project.segments[0]
    parts = split_segment(first, 0.4, ("Hello", "there"), ("Xin", "chào"))
    assert session.apply_segment_edits([(0, 1, parts)], selected=0)
    assert len(sample_project.segments) == 4 and session.can_undo_segments
    session.set_segment_text(3, "Đã chỉnh riêng")
    assert not session.undo_conflicts()
    session.undo_segment_edit()
    assert session.save_now()
    loaded = Project.load(sample_project.folder / "project.json")
    assert len(loaded.segments) == 3
    assert loaded.segments[0].id == first.id and loaded.segments[0].end == 1
    assert loaded.segments[2].vietnamese == "Đã chỉnh riêng"
    assert not session.can_undo_segments

    session.apply_segment_edits([(0, 1, (replace(first, end=0.8),))], selected=0)
    session.set_segment_text(0, "Chỉnh sau khi sửa mốc")
    assert session.undo_conflicts()
    session._timer.stop()


def test_cleanup_releases_lock_and_previews(qtbot, sample_project, tmp_path):
    session = ProjectSession()
    previews = tmp_path / "previews"
    previews.mkdir()
    (previews / "a.wav").write_bytes(b"")
    session.previews = previews
    session.claim(sample_project)
    session.cleanup()
    assert session.lock is None and not previews.exists()
    assert FileLock(sample_project.folder / ".open.lock").acquire(blocking=False)
