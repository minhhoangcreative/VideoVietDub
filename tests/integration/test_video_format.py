import av
import pytest

from videovietdub.core.export import export_project
from videovietdub.core.ffmpeg import ffmpeg
from videovietdub.core.models import Project, Segment, VideoOutput
from videovietdub.core.source import prepare_source
from videovietdub.core.subtitles import read_srt
from videovietdub.core.video_frames import read_frame


@pytest.mark.parametrize(
    ("ratio", "fit", "position"), [("16:9", "pad", "bottom"), ("9:16", "pad", "top"), ("1:1", "crop", "bottom")]
)
def test_reframed_mp4_renders_subtitles_within_safe_area(tmp_path, fake_provider, ratio, fit, position):
    import numpy as np

    source = tmp_path / "source-input.mp4"
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "color=0x30385a:s=320x180:r=20",
        "-f",
        "lavfi",
        "-i",
        "anullsrc",
        "-t",
        "3",
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        source,
    )
    workspace = tmp_path / "Bản nháp 'an toàn'"
    workspace.mkdir()
    project = Project(
        workspace,
        "Thử khung",
        str(source),
        voice="Giọng thử",
        tts_provider="fake",
        segments=[Segment(0.7, 2.1, "Hello", "Chào Việt Nam")],
        video_output=VideoOutput(ratio, fit, True, 7, position),
    )
    prepare_source(project, source)
    project.save()
    project = Project.load(workspace / "project.json")
    target = tmp_path / "Kết quả 'an toàn'"
    target.mkdir()
    output, _ = export_project(project, target, lambda _: None)
    assert "có gắn chữ lên hình" in (output / "Bao cao kiem tra.txt").read_text(encoding="utf-8-sig")
    assert not (output / "render.ass").exists()
    with av.open(str(output / "Tieng Viet.mp4")) as container:
        video = container.streams.video[0]
        width, height = video.width, video.height
        left, right = map(int, ratio.split(":"))
        assert width * right == height * left
        (cue,) = read_srt(output / "Tieng Viet.srt", 3)
        assert cue.text == "Chào Việt Nam"
        assert cue.start_ms == 700
        quiet = read_frame(container, video, 0.2).to_ndarray(format="gray")
        voiced = read_frame(container, video, (cue.start_ms + cue.end_ms) / 2000).to_ndarray(format="gray")
        ys, xs = np.where((voiced > 175) & (quiet < 150))
        assert len(ys) > 30
        assert xs.min() > width * 0.07 and xs.max() < width * 0.93
        assert ys.min() > height * 0.06 and ys.max() < height * 0.94
        assert (ys.mean() < height / 2) == (position == "top")


def test_subtitle_burn_retains_phone_video_orientation(tmp_path, make_video, fake_provider):
    from videovietdub.core.video_format import video_size
    from videovietdub.core.video_frames import preview_frame

    source = make_video(3, size="320x180")
    draft = tmp_path / "phone"
    draft.mkdir()
    project = Project(
        draft,
        "Video điện thoại",
        str(source),
        duration=3,
        voice="Giọng thử",
        tts_provider="fake",
        segments=[Segment(0.70, 2.10, "Hello", "Chào Việt Nam")],
        video_output=VideoOutput(burn_subtitles=True),
    )
    ffmpeg("-display_rotation", "90", "-i", source, "-c", "copy", project.video)
    assert video_size(project.video) == (180, 320)
    assert preview_frame(project.video, 1).shape == (320, 180, 3)
    output, _ = export_project(project, tmp_path, lambda _: None)
    with av.open(str(output / "Tieng Viet.mp4")) as container:
        stream = container.streams.video[0]
        assert (stream.width, stream.height) == (180, 320)
        assert next(container.decode(stream)).rotation == 0
