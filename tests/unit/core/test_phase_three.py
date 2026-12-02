from dataclasses import replace
from threading import Event

import pytest

from videovietdub.core.batch import BatchStore, add_batch_jobs, run_batch_job
from videovietdub.core.models import Project
from videovietdub.core.subtitle_ocr import _best, _points, translate_ocr_edits
from videovietdub.runtime import PipelineError, TaskCancelled


def test_batch_uses_existing_draft_after_restart(make_video, tmp_path, monkeypatch):
    from videovietdub.core import batch

    source = make_video()
    opts = dict(local=True, workspace=tmp_path / "drafts", rapid=True, translator="m2m100", provider="edge", voice="VM")
    (job,), invalid = add_batch_jobs([], [str(source), str(source)], **opts)
    assert not invalid
    first = []

    def analyze(project, progress, *, rapid, translator, cancel):
        first.append(project)
        return project, "", []

    monkeypatch.setattr(batch, "analyze", analyze)
    run_batch_job(job, lambda _: None, None)
    assert first[0].voice == "VM" and first[0].video.is_file()
    store = BatchStore(tmp_path / "batch.json")
    store.save([replace(job, state="transcribe", step="transcribe")])
    (loaded,) = BatchStore(store.path).load()
    assert loaded.state == "waiting" and loaded.step == "transcribe"
    stamp = first[0].video.stat().st_mtime_ns

    def duplicate(*args, **kw):
        pytest.fail("The queue should reopen the saved source")

    monkeypatch.setattr(batch, "create_project", duplicate)
    project, _, _ = run_batch_job(loaded, lambda _: None, None)
    assert project.video.stat().st_mtime_ns == stamp
    event = Event()
    event.set()
    with pytest.raises(TaskCancelled):
        run_batch_job(job, lambda _: None, event)
    assert Project.load(job.project_file).video.is_file()


def test_ocr_translation_only_commits_selected_text_after_success(sample_project, monkeypatch):
    from videovietdub.core import subtitle_ocr

    project = sample_project
    first, second, third = project.segments
    first.vietnamese, second.vietnamese, third.vietnamese = "Đã duyệt", "Bản cũ", "Giữ nguyên"
    second.speaker_id = "guest"
    project.save()
    original = (project.folder / "project.json").read_bytes()
    assert {index for _, index in _points(project, 0.35, 1.9)} == {0, 1}
    assert _best([("电池", 0.8, 0.2), ("电池。", 0.9, 0.3), ("电压", 0.99, 0.4)]) == ("电池。", 0.9, 0.3)

    def translate(scratch, progress, *, translator, cancel):
        assert scratch.language == "zh"
        assert [part.original for part in scratch.segments] == ["请检查电池"]
        scratch.segments[0].vietnamese = "Hãy kiểm tra pin"
        scratch.save()
        return []

    monkeypatch.setattr(subtitle_ocr, "translate", translate)
    changes, _ = translate_ocr_edits(project, {1: "请检查电池"}, lambda _: None, translator="m2m100")
    ((index, length, (translated,)),) = changes
    assert (index, length) == (1, 1)
    assert translated.vietnamese == "Hãy kiểm tra pin" and translated.speaker_id == "guest" and not translated.reviewed
    assert second.vietnamese == "Bản cũ"
    assert (project.folder / "project.json").read_bytes() == original
    monkeypatch.setattr(subtitle_ocr, "translate", lambda *a, **kw: [])
    with pytest.raises(PipelineError, match="Chưa dịch được"):
        translate_ocr_edits(project, {1: "欢迎来到越南"}, lambda _: None, translator="m2m100")
    assert (project.folder / "project.json").read_bytes() == original
