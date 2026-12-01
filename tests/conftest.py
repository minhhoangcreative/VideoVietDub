"""Shared fixtures: an isolated data folder, offscreen Qt, and fakes for every engine the pipeline talks to."""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTEST_QT_API", "pyside6")
# A test that forgets to fake a model must fail fast instead of downloading from Hugging Face.
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import pytest

from helpers import tone
from videovietdub.runtime import reset_data_dir, use_bundled_vc_runtime

# Must precede any native import (PySide6, onnxruntime, ctranslate2), exactly like the app does.
use_bundled_vc_runtime()


@pytest.fixture(autouse=True)
def data_dir_tmp(tmp_path, monkeypatch):
    """Every test gets its own data folder; nothing touches the user's projects, models or logs."""
    monkeypatch.setenv("LONGTIENGVIET_DATA", str(tmp_path / "data"))
    reset_data_dir()
    yield
    reset_data_dir()


@pytest.fixture
def fake_provider(monkeypatch):
    """A TTS provider that writes short sine WAVs and records every call; registered as PROVIDERS['fake']."""
    from videovietdub.tts import PROVIDERS
    from videovietdub.tts.base import TTSProvider, Voice

    class FakeTTS(TTSProvider):
        label = "Fake TTS"

        def __init__(self):
            self.calls = []

        def voices(self, report, cancel=None):
            return [Voice("Giọng thử", "Giọng thử", "female", default=True)]

        def generate(self, text, voice, output, report, cancel=None):
            self.calls.append(text)
            tone(output, max(0.2, 0.05 * len(text)))

    provider = FakeTTS()
    monkeypatch.setitem(PROVIDERS, "fake", provider)
    return provider


@pytest.fixture(scope="session")
def ffmpeg():
    from videovietdub.core.ffmpeg import ffmpeg_path

    path = Path(ffmpeg_path())
    if not path.is_file():
        pytest.skip("imageio-ffmpeg did not provide an FFmpeg binary")
    return path


@pytest.fixture
def make_video(tmp_path, ffmpeg):
    """Factory: a small H.264 + AAC MP4 of ``seconds`` with a test pattern and a 440 Hz tone."""
    from videovietdub.core.ffmpeg import ffmpeg as run_ffmpeg

    created = []

    def factory(seconds=3, name="clip.mp4", size="160x120"):
        target = tmp_path / name
        run_ffmpeg(
            "-f",
            "lavfi",
            "-i",
            f"testsrc=duration={seconds}:size={size}:rate=10",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={seconds}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(target),
        )
        created.append(target)
        return target

    yield factory
    for path in created:
        path.unlink(missing_ok=True)


@pytest.fixture
def sample_project(tmp_path):
    """A saved project with three untranslated English segments and the fake provider selected."""
    from videovietdub.core import Project, Segment

    (tmp_path / "proj").mkdir()
    (tmp_path / "proj" / "source.mp4").write_bytes(b"")
    project = Project(
        tmp_path / "proj",
        "Video thử",
        "clip.mp4",
        duration=3.0,
        language="en",
        confidence=0.97,
        segments=[Segment(0.0, 1.0, "Hello there."), Segment(1.0, 2.0, "How are you?"), Segment(2.0, 3.0, "Goodbye.")],
        voice="Giọng thử",
        tts_provider="fake",
    )
    project.save()
    return project
