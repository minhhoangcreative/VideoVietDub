import json
import math

import pytest

from videovietdub.core import (
    Project,
    bounded_speed,
    effective_speed,
    format_speed,
    segment_deadline,
    youtube_url,
)
from videovietdub.runtime import PipelineError
from videovietdub.tts.base import LOCAL_VOICE

VIDEO_ID = "dQw4w9WgXcQ"


def test_project_save_and_load_round_trip(sample_project):
    sample_project.segments[0].tts_revisions["abc"] = "def"
    sample_project.segments[0].speech_speed = 1.25
    sample_project.save()
    payload = json.loads((sample_project.folder / "project.json").read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert "folder" not in payload
    loaded = Project.load(sample_project.folder / "project.json")
    assert loaded.folder == sample_project.folder
    assert loaded.title == "Video thử"
    assert loaded.language == "en" and loaded.confidence == 0.97
    assert loaded.segments == sample_project.segments
    assert loaded.segments[0].tts_revisions == {"abc": "def"}
    assert loaded.segments[0].speech_speed == 1.25
    assert loaded.tts_provider == "fake" and loaded.voice == "Giọng thử"


def test_project_save_leaves_no_temporary_files(sample_project):
    sample_project.save()
    assert [path.name for path in sample_project.folder.iterdir()] == ["project.json", "source.mp4"]


def test_project_load_rejects_other_versions(sample_project):
    path = sample_project.folder / "project.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["version"] = 2
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(PipelineError, match="Phiên bản"):
        Project.load(path)


def test_project_load_needs_the_source_video(sample_project):
    (sample_project.folder / "source.mp4").unlink()
    with pytest.raises(PipelineError, match="source.mp4"):
        Project.load(sample_project.folder / "project.json")


def test_provider_key_defaults_from_voice(tmp_path):
    project = Project(tmp_path, "t", "x.mp4", voice="Hoài Mỹ")
    assert project.provider_key == "edge"
    assert Project(tmp_path, "t", "x.mp4", voice=LOCAL_VOICE).provider_key == "piper"
    assert Project(tmp_path, "t", "x.mp4", voice="Hoài Mỹ", tts_provider="v3turbo").provider_key == "v3turbo"


@pytest.mark.parametrize(
    "value",
    [
        f"https://www.youtube.com/watch?v={VIDEO_ID}",
        f"https://youtu.be/{VIDEO_ID}",
        f"https://www.youtube.com/shorts/{VIDEO_ID}",
        f"https://www.youtube.com/embed/{VIDEO_ID}",
        f"https://www.youtube.com/live/{VIDEO_ID}",
        f"https://music.youtube.com/watch?v={VIDEO_ID}&t=10",
        f"http://m.youtube.com/watch?v={VIDEO_ID}&list=PL1",
        f"  {VIDEO_ID and 'https://www.youtube.com/watch?v=' + VIDEO_ID}  ",
    ],
)
def test_youtube_url_accepts_single_videos(value):
    assert youtube_url(value) == f"https://www.youtube.com/watch?v={VIDEO_ID}"


@pytest.mark.parametrize(
    "value",
    [
        "https://www.youtube.com/playlist?list=PL123",
        f"https://user:pass@www.youtube.com/watch?v={VIDEO_ID}",
        f"https://www.youtube.com:8080/watch?v={VIDEO_ID}",
        f"https://www.youtube.com/watch?v={VIDEO_ID[:-1]}",
        f"ftp://youtu.be/{VIDEO_ID}",
        "hello",
        "",
        f"https://evil.example.com/watch?v={VIDEO_ID}",
    ],
)
def test_youtube_url_rejects_everything_else(value):
    with pytest.raises(PipelineError):
        youtube_url(value)


@pytest.mark.parametrize("speed, expected", [(1, "1×"), (1.5, "1,5×"), (2, "2×"), (0.75, "0,75×"), (1.25, "1,25×")])
def test_format_speed(speed, expected):
    assert format_speed(speed) == expected


@pytest.mark.parametrize(
    "speed, expected", [(0.5, 0.75), (3, 2.0), (1.2, 1.2), (math.nan, 1.0), ("x", 1.0), (None, 1.0)]
)
def test_bounded_speed(speed, expected):
    assert bounded_speed(speed) == expected


def test_effective_speed_inherits_from_project(sample_project):
    project, part = sample_project, sample_project.segments[0]
    assert effective_speed(project, part) == 1.0
    project.speech_speed = 1.2
    assert effective_speed(project, part) == 1.2
    part.speech_speed = 1.5
    assert effective_speed(project, part) == 1.5
    assert effective_speed(project) == 1.2


def test_segment_deadline_is_next_start_or_duration(sample_project):
    assert segment_deadline(sample_project, 0) == 1.0
    assert segment_deadline(sample_project, 2) == 3.0
    sample_project.segments[2].start = 9.0
    assert segment_deadline(sample_project, 1) == 3.0
