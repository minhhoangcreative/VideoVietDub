"""The whole pipeline with the real FFmpeg and fake Whisper / M2M100 / TTS engines."""

import json
from threading import Event

import pytest

from helpers import FakeEngine, FakePart, FakeTokenizer, FakeWhisper
from videovietdub.core import (
    Project,
    VoiceTiming,
    check_voice_timing,
    export_project,
    prepare_source,
    preview_voice,
    transcribe,
    transcription,
    translate,
    validate_voice_project,
)
from videovietdub.core import translation as translation_package
from videovietdub.core.subtitles import read_srt
from videovietdub.core.timeline import preview_segment
from videovietdub.core.translation import m2m100
from videovietdub.core.translation.ollama import TranslatorUnavailable
from videovietdub.runtime import PipelineError, TaskCancelled

pytestmark = pytest.mark.integration


def collect(updates):
    updates.append(updates)


@pytest.fixture
def video_project(make_video, tmp_path):
    """A project whose source.mp4 is a real 3-second clip, ready for transcription."""
    folder = tmp_path / "proj"
    folder.mkdir()
    project = Project(folder, "Video thử", "clip.mp4")
    prepare_source(project, make_video(3, name="input.mp4"), None)
    project.save()
    return project


@pytest.fixture
def fake_whisper(monkeypatch):
    whisper = FakeWhisper([FakePart(0.2, 1.1, " Hello there. "), FakePart(1.4, 2.6, "How are you?")])
    monkeypatch.setattr(transcription, "whisper_model", lambda spec: whisper)
    return whisper


@pytest.fixture
def fake_m2m100(monkeypatch):
    engine = FakeEngine()
    monkeypatch.setattr(m2m100, "translation_model", lambda: (FakeTokenizer(), engine, {"__en__", "__vi__", "__de__"}))
    return engine


def test_transcribe_fills_segments_and_language(video_project, fake_whisper):
    updates = []
    transcribe(video_project, lambda update: updates.append(update))
    assert [(part.start, part.end, part.original) for part in video_project.segments] == [
        (0.2, 1.1, "Hello there."),
        (1.4, 2.6, "How are you?"),
    ]
    assert video_project.language == "en" and video_project.confidence == 0.95
    assert updates[-1].ratio == 1 and updates[-1].detail == "2 đoạn"
    assert json.loads((video_project.folder / "project.json").read_text(encoding="utf-8"))["language"] == "en"
    assert abs(video_project.duration - 3.0) < 0.1


def test_transcribe_merges_segments_closer_than_150ms(video_project, monkeypatch):
    monkeypatch.setattr(
        transcription,
        "whisper_model",
        lambda spec: FakeWhisper([FakePart(0.2, 0.6, "A"), FakePart(0.3, 1.0, "B"), FakePart(2.0, 2.5, "C")]),
    )
    transcribe(video_project, lambda update: None)
    assert [(part.start, part.end, part.original) for part in video_project.segments] == [
        (0.2, 1.0, "A B"),
        (2.0, 2.5, "C"),
    ]


def test_transcribe_without_speech_is_an_error(video_project, monkeypatch):
    monkeypatch.setattr(transcription, "whisper_model", lambda spec: FakeWhisper([]))
    with pytest.raises(PipelineError, match="Không tìm thấy lời nói"):
        transcribe(video_project, lambda update: None)


def test_translate_with_m2m100_fills_every_segment(video_project, fake_whisper, fake_m2m100):
    transcribe(video_project, lambda update: None)
    updates = []
    assert translate(video_project, lambda update: updates.append(update), translator="m2m100") == []
    assert [part.vietnamese for part in video_project.segments] == [
        "Xin chào: Hello there.",
        "Xin chào: How are you?",
    ]
    assert updates[-1].detail == "2/2 đoạn đã xử lý"
    assert len(fake_m2m100.calls) == 1
    assert json.loads((video_project.folder / "project.json").read_text(encoding="utf-8"))["segments"][0]["vietnamese"]


def test_translate_keeps_vietnamese_source(video_project, fake_whisper):
    transcribe(video_project, lambda update: None)
    video_project.language = "vi"
    assert translate(video_project, lambda update: None) == []
    assert [part.vietnamese for part in video_project.segments] == ["Hello there.", "How are you?"]


def test_translate_rejects_unsupported_language(video_project, fake_whisper, fake_m2m100, monkeypatch):
    transcribe(video_project, lambda update: None)
    video_project.language = "xx"
    with pytest.raises(PipelineError, match="chưa hỗ trợ mã ngôn ngữ"):
        translate(video_project, lambda update: None, translator="m2m100")


def test_translate_falls_back_to_m2m100_when_gemma_is_unavailable(
    video_project, fake_whisper, fake_m2m100, monkeypatch
):
    transcribe(video_project, lambda update: None)
    updates = []

    def unavailable(project, progress, cancel):
        raise TranslatorUnavailable("Ollama không khởi động được")

    monkeypatch.setattr(translation_package, "translate_gemma", unavailable)
    notes = translate(video_project, lambda update: updates.append(update), translator="gemma")
    assert len(notes) == 1 and "M2M100" in notes[0] and "không khởi động" in notes[0]
    assert any(update.label == "Đang dùng M2M100 dự phòng" for update in updates)
    assert all(part.vietnamese for part in video_project.segments)


def test_translate_gemma_success_skips_m2m100(video_project, fake_whisper, fake_m2m100, monkeypatch):
    transcribe(video_project, lambda update: None)

    def gemma(project, progress, cancel):
        for part in project.segments:
            part.vietnamese = "Gemma: " + part.original
        return ["ghi chú"]

    monkeypatch.setattr(translation_package, "translate_gemma", gemma)
    assert translate(video_project, lambda update: None, translator="gemma") == ["ghi chú"]
    assert fake_m2m100.calls == []


def test_translate_propagates_cancellation(video_project, fake_whisper, fake_m2m100):
    transcribe(video_project, lambda update: None)
    cancel = Event()
    cancel.set()
    with pytest.raises(TaskCancelled):
        translate(video_project, lambda update: None, translator="m2m100", cancel=cancel)


def test_check_voice_timing_and_preview(video_project, fake_whisper, fake_m2m100, fake_provider):
    transcribe(video_project, lambda update: None)
    translate(video_project, lambda update: None, translator="m2m100")
    video_project.tts_provider, video_project.voice = "fake", "Giọng thử"
    results = check_voice_timing(video_project, lambda update: None)
    assert [type(result) for result in results] == [VoiceTiming, VoiceTiming]
    assert all(not result.error for result in results)
    assert fake_provider.calls == ["Xin chào: Hello there.", "Xin chào: How are you?"]
    preview = preview_voice(video_project, video_project.segments[0], lambda update: None, None)
    assert preview.is_file() and preview.name == "preview-vi.wav"


@pytest.mark.parametrize("burn", [False, True])
def test_subtitle_only_export_copies_audio_without_tts(video_project, tmp_path, monkeypatch, burn):
    import av

    from videovietdub.core import Segment
    from videovietdub.core import export as export_module
    from videovietdub.core.models import AudioMix, VideoOutput
    from videovietdub.core.subtitles import read_srt

    project = video_project
    project.dubbing_enabled = False
    project.tts_provider, project.voice = "missing-tts", ""
    project.audio_mix = AudioMix(mode="separate")
    project.video_output = VideoOutput(burn_subtitles=burn)
    project.segments = [
        Segment(0.125, 1.4, "a", "Đoạn đã sửa."),
        Segment(1.2, 2.75, "b", "Đây là phụ đề Việt."),
    ]

    def forbidden(*_args, **_kwargs):
        pytest.fail("Subtitle-only export called a dubbing or audio-mixing function")

    monkeypatch.setattr(export_module, "render_voice", forbidden)
    monkeypatch.setattr(export_module, "mix_audio", forbidden)
    monkeypatch.setattr(export_module, "validate_voice_project", forbidden)
    progress, quality = [], []
    folder, fast = export_project(project, tmp_path, progress.append, on_quality=quality.append)
    video = folder / "Tieng Viet.mp4"

    def packets(path, **stream):
        with av.open(str(path)) as media:
            return [bytes(packet) for packet in media.demux(**stream) if packet.size]

    assert not fast and not (folder / "Tieng Viet.mp3").exists()
    assert quality[0].subtitle_only and not quality[0].silent_starts
    assert {item.stage for item in progress} == {"export"}
    assert packets(video, audio=0) == packets(project.video, audio=0)
    with av.open(str(video)) as media:
        assert len(media.streams.subtitles) == (0 if burn else 1)
        if not burn:
            assert media.streams.subtitles[0].metadata["language"] == "vie"
            times = [float(packet.pts * packet.time_base) for packet in media.demux(subtitles=0) if packet.size > 2]
            assert times == pytest.approx([0.125, 1.2])
    if not burn:
        assert packets(video, video=0) == packets(project.video, video=0)
    cues = read_srt(folder / "Tieng Viet.srt", project.duration)
    assert [(cue.start_ms, cue.end_ms, cue.text) for cue in cues] == [
        (125, 1200, "Đoạn đã sửa."),
        (1200, 2750, "Đây là phụ đề Việt."),
    ]


def test_preview_and_export_share_automatic_segment_speed(video_project, fake_provider, tmp_path):
    from videovietdub.core import Segment

    project = video_project
    project.segments = [Segment(0, 1, "a", "a" * 31), Segment(1, 3, "b", "b" * 10)]
    project.tts_provider, project.voice = "fake", "Giọng thử"
    preview, timing = preview_segment(project, 0, project.segments[0], lambda _: None)
    assert preview.is_file() and 1 < timing.speed <= 2 and not timing.error
    assert project.segments[0].speech_speed is None
    assert fake_provider.calls == ["a" * 31]

    checked = check_voice_timing(project, lambda _: None)
    assert checked[0].speed == timing.speed and checked[1].speed == 1
    exported = []
    output, _ = export_project(project, tmp_path, lambda _: None, on_timing=exported.append)
    assert (output / "Tieng Viet.mp4").is_file() and (output / "Tieng Viet.mp3").is_file()
    assert exported == checked
    assert fake_provider.calls == ["a" * 31, "b" * 10]


def test_srt_uses_rendered_moments_and_ignores_skipped_segments(video_project, fake_provider, tmp_path):
    from videovietdub.core import Segment

    project = video_project
    project.tts_provider, project.voice = "fake", "Giọng thử"
    project.segments = [
        Segment(0, 0.4, "skip", ""),
        Segment(0.9, 1.4, "long", "a" * 24),
        Segment(1.5, 2.5, "short", "b" * 10),
    ]
    timings, quality = [], []
    folder, _ = export_project(project, tmp_path, lambda _: None, on_timing=timings.append, on_quality=quality.append)
    cues = read_srt(folder / "Tieng Viet.srt", project.duration)
    assert len(cues) == 2 and not quality[0].silent_starts
    assert timings[0].speed > 1 and cues[0].start_ms < 900
    assert cues[0].start_ms == round(timings[0].placed_start * 1000)
    assert cues[0].end_ms == round(timings[0].placed_end * 1000)
    assert [cue.text for cue in cues] == ["a" * 24, "b" * 10]


def test_export_synchronizes_delayed_video_with_audio_and_srt(video_project, fake_provider, tmp_path):
    from videovietdub.core import Segment
    from videovietdub.core.ffmpeg import ffmpeg

    delayed = tmp_path / "delayed.mp4"
    source = video_project.video
    ffmpeg("-itsoffset", "0.4", "-i", source, "-i", source, "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", delayed)

    project = video_project
    prepare_source(project, delayed)
    assert project.video_offset == pytest.approx(0.4)
    project.tts_provider, project.voice = "fake", "Giọng thử"
    project.segments = [Segment(0, 1, "short", "a" * 4)]
    quality = []
    output, _ = export_project(project, tmp_path, lambda _: None, on_quality=quality.append)

    cues = read_srt(output / "Tieng Viet.srt", 3.4)
    assert cues[0].start_ms == 400 and cues[0].end_ms == 600
    assert not quality[0].silent_starts


def test_quality_reports_silent_clip_without_flagging_a_pause(video_project, fake_provider, tmp_path):
    import wave

    from videovietdub.core import Segment

    project = video_project
    project.tts_provider, project.voice = "fake", "Giọng thử"
    project.segments = [Segment(0.5, 1.4, "missing", "Mất tiếng"), Segment(2, 2.8, "skip", "")]

    def generate(text, voice, output, report, cancel=None):
        with wave.open(str(output), "wb") as audio:
            audio.setparams((1, 2, 24_000, 0, "NONE", "not compressed"))
            audio.writeframes(bytes(24_000))

    fake_provider.generate = generate
    quality = []
    folder, _ = export_project(project, tmp_path, lambda _: None, on_quality=quality.append)
    assert (folder / "Tieng Viet.srt").is_file()
    assert quality[0].silent_starts == (0.5,)
    assert "00:00.5" in quality[0].summary()


def test_mixed_export_stereo_ducking_and_written_glossary(video_project, fake_provider, tmp_path):
    import av
    import numpy as np

    from videovietdub.core import Segment
    from videovietdub.core.ffmpeg import ffmpeg
    from videovietdub.core.models import AudioMix, GlossaryEntry, Speaker

    project = video_project
    project.tts_provider, project.voice = "fake", "Default"
    project.glossary = [GlossaryEntry("BMS", "BMS", "bê em ét")]
    project.speakers = {"host": Speaker("host", "Người dẫn", "fake", "Khác")}
    project.segments = [
        Segment(0.8, 1.8, "BMS", "BMS", speaker_id="host"),
        Segment(2.1, 2.6, "yes", "Có."),
    ]
    track = tmp_path / "track.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=900:duration=3", "-ac", 2, track)
    project.audio_mix = AudioMix("track", str(track), 6, 0, 20)
    quality, timings = [], []
    folder, _ = export_project(project, tmp_path, lambda _: None, on_quality=quality.append, on_timing=timings.append)
    assert not quality[0].silent_starts
    assert read_srt(folder / "Tieng Viet.srt", project.duration)[0].text == "BMS"
    assert set(fake_provider.calls) == {"bê em ét", "Có."}
    for name in ("Tieng Viet.mp3", "Tieng Viet.mp4"):
        with av.open(str(folder / name)) as media:
            assert media.streams.audio[0].codec_context.channels == 2
    pcm = ffmpeg("-i", folder / "Tieng Viet.mp4", "-map", "0:a:0", "-ac", 1, "-ar", 24000, "-f", "f32le", "pipe:1")
    samples = np.frombuffer(pcm, dtype="<f4")
    assert np.max(np.abs(samples)) < 1.0

    def music_level(start, length):
        block = samples[round(start * 24_000) : round((start + length) * 24_000)]
        reference = np.exp(2j * np.pi * 900 * np.arange(len(block)) / 24_000)
        return abs(np.mean(block * reference))

    t = timings[0].placed_start
    assert music_level(t + 0.12, 0.15) < music_level(0.2, 0.15) / 4
    assert music_level(1.8, 0.12) == pytest.approx(music_level(0.2, 0.12), rel=0.18)


@pytest.mark.parametrize("video_offset", [0, 0.4])
def test_original_soundtrack_stays_in_sync_in_preview_and_export(video_project, fake_provider, tmp_path, video_offset):
    import numpy as np

    from videovietdub.core import Segment
    from videovietdub.core.audio_mix import preview_mix
    from videovietdub.core.ffmpeg import ffmpeg
    from videovietdub.core.models import AudioMix, Project

    project = video_project
    delayed = tmp_path / "delayed-original.mp4"
    # Exercise an audio stream that starts late, and a delayed video with sound already on its timeline.
    audio_delay = 0 if video_offset else 0.55
    audio_filter = ("-af", "adelay=950:all=1") if video_offset else ()
    ffmpeg(
        "-itsoffset",
        video_offset,
        "-i",
        project.video,
        "-itsoffset",
        audio_delay,
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=900:duration=3",
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        *audio_filter,
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        delayed,
    )
    prepare_source(project, delayed)
    assert project.video_offset == pytest.approx(video_offset)
    assert project.audio_offset == pytest.approx(-0.4 if video_offset else 0.53, abs=0.04)
    project.tts_provider, project.voice = "fake", "Giọng thử"
    project.segments = [Segment(1.25, 1.95, "Dialogue", "Chào bạn nhé")]
    project.audio_mix = AudioMix("original", voice_db=0, background_db=0, duck_db=20)
    project.save()
    project = Project.load(project.folder / "project.json")
    timings, quality = [], []
    folder, _ = export_project(project, tmp_path, lambda _: None, on_timing=timings.append, on_quality=quality.append)
    assert not quality[0].silent_starts
    cue = read_srt(folder / "Tieng Viet.srt", project.duration + project.video_offset)[0]
    assert cue.start_ms == round((timings[0].placed_start + project.video_offset) * 1000)
    assert "Giữ âm thanh gốc" in (folder / "Bao cao kiem tra.txt").read_text(encoding="utf-8-sig")

    rate = 24_000

    def samples_from(path):
        raw = ffmpeg("-i", path, "-ac", 1, "-ar", rate, "-f", "f32le", "pipe:1")
        return np.frombuffer(raw, dtype="<f4")

    def original_level(samples, start):
        block = samples[round(start * rate) : round((start + 0.12) * rate)]
        assert len(block) > 0
        reference = np.exp(2j * np.pi * 900 * np.arange(len(block)) / rate)
        return abs(np.mean(block * reference))

    for suffix, offset in (("mp3", 0), ("mp4", project.video_offset)):
        audio = samples_from(folder / f"Tieng Viet.{suffix}")
        original = original_level(audio, 0.9 + offset)
        assert original > 0.03
        assert original_level(audio, 0.2 + offset) < original / 20
        assert original_level(audio, 1.40 + offset) < original / 4
        assert original_level(audio, 2.3 + offset) == pytest.approx(original, rel=0.15)

    preview, _ = preview_mix(project, 0, lambda _: None, timing=timings[0])
    sample = samples_from(preview)
    assert original_level(sample, 0.06) > 0.03
    assert original_level(sample, 0.48) < original_level(sample, 0.06) / 4


def test_validate_voice_project(video_project, fake_whisper):
    transcribe(video_project, lambda update: None)
    with pytest.raises(PipelineError, match="chưa có bản dịch"):
        validate_voice_project(video_project)
    for part in video_project.segments:
        part.vietnamese = ""
    with pytest.raises(PipelineError, match="ít nhất một đoạn"):
        validate_voice_project(video_project)
    video_project.segments[0].vietnamese = "Xin chào"
    video_project.voice = ""
    with pytest.raises(PipelineError, match="chọn giọng"):
        validate_voice_project(video_project)
    video_project.voice = "Hoài Mỹ"
    validate_voice_project(video_project)
    video_project.tts_provider = "nope"
    with pytest.raises(PipelineError, match="chọn giọng"):
        validate_voice_project(video_project)


def test_export_project_writes_mp3_and_mp4(video_project, fake_whisper, fake_m2m100, fake_provider, tmp_path):
    import av

    transcribe(video_project, lambda update: None)
    translate(video_project, lambda update: None, translator="m2m100")
    video_project.tts_provider, video_project.voice = "fake", "Giọng thử"
    video_project.title = 'Video "thử": phần 1/2'
    output = tmp_path / "out"
    output.mkdir()
    updates = []
    folder, fast = export_project(video_project, output, lambda update: updates.append(update))
    assert folder.parent == output and folder.name.startswith("Video _thử__ phần 1_2 - Tieng Viet - ")
    assert sorted(path.name for path in folder.iterdir()) == [
        "Bao cao kiem tra.txt",
        "Tieng Viet.mp3",
        "Tieng Viet.mp4",
        "Tieng Viet.srt",
    ]
    assert fast == []
    with av.open(str(folder / "Tieng Viet.mp4")) as container:
        assert abs(container.duration / av.time_base - 3.0) < 0.2
    assert [update.label for update in updates if update.stage == "export"][-1] == "Đang kiểm tra tệp xuất"
    assert [path.name for path in output.iterdir()] == [folder.name]
    assert (video_project.folder / "speech").is_dir()


def test_export_reports_segments_read_at_maximum_speed(
    video_project, fake_whisper, fake_m2m100, fake_provider, tmp_path
):
    transcribe(video_project, lambda update: None)
    translate(video_project, lambda update: None, translator="m2m100")
    video_project.tts_provider, video_project.voice = "fake", "Giọng thử"
    # The fake engine writes 0.05 s per character; this segment cannot fit even at 2x.
    video_project.segments[1].vietnamese = "x" * 400
    output = tmp_path / "out"
    output.mkdir()
    with pytest.raises(PipelineError, match="Lỗi giọng đọc tại 00:01.4"):
        export_project(video_project, output, lambda update: None)
    assert list(output.iterdir()) == []
    # 66 characters make a 3.3 s clip for a 1.7 s window: the estimate lands above 2x, so the cap is used.
    video_project.segments[1].vietnamese = "y" * 66
    folder, fast = export_project(video_project, output, lambda update: None)
    assert fast == [1.4]
