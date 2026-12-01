"""Runs the real FFmpeg bundled with imageio-ffmpeg: progress reporting, previews, tempo fitting, normalising."""

import math
import struct
import wave

import pytest

from helpers import tone
from videovietdub.core import (
    Project,
    Segment,
    VoiceTooLong,
    decode_clip,
    encode_media,
    ffmpeg,
    fit_clip,
    normalize_pcm,
    preview_source,
)
from videovietdub.core.models import Progress
from videovietdub.runtime import PipelineError, format_timestamp

pytestmark = pytest.mark.integration


def test_ffmpeg_binary_runs():
    assert b"ffmpeg version" in ffmpeg("-version")


def test_encode_media_reports_progress_against_duration(make_video, tmp_path):
    updates = []
    encode_media(
        ("-i", make_video(2), "-vn", "-c:a", "libmp3lame", "-q:a", "2", tmp_path / "out.mp3"),
        2.0,
        lambda update: updates.append(update),
        "export",
        "Đang xuất",
    )
    assert updates[0] == Progress("export", "Đang xuất", 0) and updates[-1].ratio == 1
    ratios = [update.ratio for update in updates]
    assert ratios == sorted(ratios) and (tmp_path / "out.mp3").stat().st_size > 44


def test_encode_media_without_progress_or_duration(make_video, tmp_path):
    encode_media(("-i", make_video(1, name="a.mp4"), "-vn", "-ac", "1", tmp_path / "out.wav"), None, None, "x", "y")
    assert (tmp_path / "out.wav").stat().st_size > 44


def test_ffmpeg_failure_raises_pipeline_error_with_details():
    with pytest.raises(PipelineError, match="FFmpeg gặp lỗi"):
        ffmpeg("-i", "does-not-exist.mp4", "-f", "null", "-")


def test_preview_source_cuts_the_segment(make_video, tmp_path):
    folder = tmp_path / "proj"
    folder.mkdir()
    video = make_video(3)
    project = Project(folder, "t", str(video), duration=3.0)
    project.video.write_bytes(video.read_bytes())
    preview_source(project, Segment(0.5, 1.5, "x"), tmp_path / "preview.wav")
    with wave.open(str(tmp_path / "preview.wav"), "rb") as audio:
        assert (audio.getnchannels(), audio.getframerate()) == (1, 24000)
        assert abs(audio.getnframes() / 24000 - 1.0) < 0.05


def test_decode_clip_returns_mono_pcm(tmp_path):
    clip = tone(tmp_path / "clip.wav", 0.5, rate=24000)
    pcm = decode_clip(clip, 24000)
    assert abs(len(pcm) - 2 * 24000 * 0.5) <= 4
    pcm48 = decode_clip(clip, 48000)
    assert abs(len(pcm48) - 2 * 48000 * 0.5) <= 8


def test_decode_clip_rejects_empty_audio(tmp_path):
    clip = tmp_path / "empty.wav"
    clip.write_bytes(b"")
    with pytest.raises(PipelineError):
        decode_clip(clip, 24000)
    assert not clip.exists()


def test_fit_clip_speeds_up_to_fit(tmp_path):
    clip = tone(tmp_path / "two.wav", 2.0, rate=24000)
    pcm = decode_clip(clip, 24000)
    frames = len(pcm) // 2
    adjusted, speed = fit_clip(clip, pcm, int(frames * 0.6), 24000)
    assert speed > 1 and len(adjusted) // 2 <= frames * 0.6 + 2
    adjusted, speed = fit_clip(clip, pcm, int(frames * 0.6), 24000, preferred_speed=1.25)
    assert speed >= 1.25
    kept, speed = fit_clip(clip, pcm, frames + 100, 24000)
    assert speed == 1 and len(kept) == len(pcm)


def test_fit_clip_gives_up_at_maximum_tempo(tmp_path):
    clip = tone(tmp_path / "two.wav", 2.0, rate=24000)
    pcm = decode_clip(clip, 24000)
    with pytest.raises(VoiceTooLong, match="rút gọn"):
        fit_clip(clip, pcm, len(pcm) // 2 // 10, 24000)


def test_fit_clip_without_limit_applies_preferred_speed(tmp_path):
    clip = tone(tmp_path / "one.wav", 1.0, rate=24000)
    pcm = decode_clip(clip, 24000)
    faster, speed = fit_clip(clip, pcm, None, 24000, preferred_speed=2.0)
    assert speed == 2.0
    assert abs(len(faster) - len(pcm) / 2) <= 0.05 * len(pcm)  # atempo pads a little


def test_normalize_pcm_caps_peak_and_boosts_quiet_speech():
    quiet = b"".join(struct.pack("<h", int(500 * math.sin(2 * math.pi * 440 * i / 24000))) for i in range(24000))
    samples = [value for (value,) in struct.iter_unpack("<h", normalize_pcm(quiet))]
    assert 500 < max(abs(value) for value in samples) <= 31000
    assert normalize_pcm(b"\x00" * 48000) == b"\x00" * 48000


def test_format_timestamp_in_reports():
    assert format_timestamp(12.34) == "00:12.3"
