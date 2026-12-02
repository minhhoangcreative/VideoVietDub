import pytest

from helpers import tone
from videovietdub.core import prepare_voice_clips, regenerate_segment, speech_clip, speech_key
from videovietdub.core.models import Progress
from videovietdub.runtime import PipelineError
from videovietdub.tts.base import TTSProvider


def test_speech_clip_is_named_after_text_voice_and_provider(sample_project, fake_provider):
    part = sample_project.segments[0]
    part.vietnamese = "  Xin chào  "
    clip = speech_clip(sample_project, part)
    path = clip.path
    assert clip.text == "Xin chào" and clip.start == 0.0
    assert path.parent == sample_project.folder / "speech"
    assert path.name == f"{speech_key(sample_project, part)}.wav"
    part.vietnamese = "Tạm biệt"
    assert speech_clip(sample_project, part)[0].name != path.name


def test_regenerate_segment_adds_a_revision_for_the_current_key(sample_project, fake_provider):
    part = sample_project.segments[0]
    part.vietnamese = "Xin chào"
    key = speech_key(sample_project, part)
    regenerated = regenerate_segment(sample_project, part)
    assert regenerated.tts_revisions == {key: regenerated.tts_revisions[key]}
    assert speech_clip(sample_project, regenerated)[0].name.startswith(f"{key}-")
    assert speech_clip(sample_project, part)[0].name == f"{key}.wav"


def test_prepare_voice_clips_generates_only_missing_clips(sample_project, fake_provider):
    first, second = sample_project.segments[:2]
    first.vietnamese, second.vietnamese = "Xin chào", "Tạm biệt"
    items = [speech_clip(sample_project, first), speech_clip(sample_project, second)]
    tone(items[0][0], 0.3)
    updates = []
    prepare_voice_clips(sample_project, items, lambda update: updates.append(update), None)
    assert fake_provider.calls == ["Tạm biệt"]
    assert all(item[0].is_file() for item in items)
    assert [update.ratio for update in updates] == [0.5, 1]
    assert all(isinstance(update, Progress) and update.stage == "voice" for update in updates)


def test_prepare_voice_clips_reports_provider_messages(sample_project, fake_provider, monkeypatch):
    part = sample_project.segments[0]
    part.vietnamese = "Xin chào"
    items = [speech_clip(sample_project, part)]
    details = []
    original = fake_provider.generate_many

    def chatty(missing, voice, report, cancel=None):
        report("đang kết nối")
        original(missing, voice, report, cancel)

    monkeypatch.setattr(fake_provider, "generate_many", chatty)
    prepare_voice_clips(sample_project, items, lambda update: details.append(update.detail), None)
    assert details[1] == "đang kết nối"
    assert details[-1] == "1/1 câu giọng đọc đã sẵn sàng"


def test_save_clip_rejects_empty_audio(tmp_path, fake_provider):
    class Empty(TTSProvider):
        label = "Empty"

        def generate(self, text, voice, output, report, cancel=None):
            output.write_bytes(b"0" * 10)

    target = tmp_path / "speech" / "clip.wav"
    target.parent.mkdir()
    with pytest.raises(PipelineError, match="âm thanh rỗng"):
        Empty().save_clip((target, "text", 0.0), "voice", lambda detail=None: None)
    assert not target.exists()
    assert list(target.parent.iterdir()) == []


def test_generate_many_wraps_errors_with_the_timestamp(tmp_path, fake_provider):
    def failing(text, voice, output, report, cancel=None):
        raise PipelineError("hỏng")

    fake_provider.generate = failing
    with pytest.raises(PipelineError, match="Lỗi tạo giọng tại 00:12.3"):
        fake_provider.generate_many([(tmp_path / "a.wav", "x", 12.3)], "v", lambda detail=None: None)
