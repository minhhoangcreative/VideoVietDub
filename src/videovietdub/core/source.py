from __future__ import annotations

import logging
import math
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

from videovietdub.core.config import RATE
from videovietdub.core.downloads import download_video, video_url
from videovietdub.core.ffmpeg import encode_media, ffmpeg
from videovietdub.core.models import Project
from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.runtime.paths import data_dir

LOG = logging.getLogger(__name__)


def prepare_source(project, path, progress=None, *, cancel=None):
    """Normalize the container while keeping MP4-compatible video bitstreams intact."""
    import av

    with av.open(str(path)) as container:
        if not container.streams.video or not container.streams.audio:
            raise PipelineError("Tệp nguồn cần có hình ảnh và âm thanh.")
        video = container.streams.video[0]
        audio = container.streams.audio[0]
        copy_video = video.codec_context.codec.canonical_name in {"h264", "hevc", "av1", "vp9", "mpeg4"}
        audio_options = (
            ["-c:a", "copy"]
            if audio.codec_context.name == "aac"
            else [
                "-c:a",
                "aac",
                "-b:a",
                "160k",
            ]
        )
        duration = container.duration / av.time_base if container.duration else None

    video_options = (
        ["-c:v", "copy"]
        if copy_video
        else [
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "19",
            "-vf",
            "pad=ceil(iw/2)*2:ceil(ih/2)*2",
            "-pix_fmt",
            "yuv420p",
        ]
    )
    encode_media(
        (
            "-i",
            path,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-map_chapters",
            "-1",
            *video_options,
            *audio_options,
            "-movflags",
            "+faststart",
            project.video,
        ),
        duration,
        progress,
        "source",
        "Đang chuẩn bị video gốc",
        cancel,
    )
    with av.open(str(project.video)) as container:
        video = container.streams.video[0]
        audio = container.streams.audio[0]
        project.source_quality = f"{video.width} × {video.height}"
        if video.average_rate:
            project.source_quality += f" · {float(video.average_rate):g} fps"
        project.source_quality += f" · {video.codec_context.codec.canonical_name.upper()}"
        if video.duration is not None:
            project.duration = float(video.duration * video.time_base)
        elif container.duration:
            project.duration = container.duration / av.time_base
        project.audio_offset = float(
            (audio.start_time or 0) * audio.time_base - (video.start_time or 0) * video.time_base
        )
        project.video_offset = max(
            0, float((video.start_time or 0) * video.time_base - (container.start_time or 0) / av.time_base)
        )
    if not math.isfinite(project.duration) or project.duration <= 0:
        raise PipelineError("Không đọc được thời lượng video.")


def create_project(
    source,
    is_local,
    progress,
    *,
    workspace=None,
    project_id=None,
    initial_voice=None,
    dubbing_enabled=True,
    cancel=None,
):
    """Prepare and save a new source. A queue job can supply its persistent project ID."""
    origin = source if is_local else video_url(source)
    if is_local and not Path(origin).is_file():
        raise PipelineError(f"Không tìm thấy video gốc. Hãy kiểm tra đường dẫn.\n{origin}")
    folder = (workspace if workspace is not None else data_dir() / "projects") / (project_id or uuid4().hex)
    check_cancel(cancel)
    try:
        folder.mkdir(parents=True, exist_ok=project_id is not None)
    except OSError as error:
        raise PipelineError(
            f"Không tạo được dự án. Hãy kiểm tra thư mục làm việc trong Cài đặt.\n{folder.parent}"
        ) from error
    project = Project(
        folder, Path(origin).stem if is_local else "Video trực tuyến", origin, dubbing_enabled=dubbing_enabled
    )
    if initial_voice is not None:
        project.tts_provider, project.voice = initial_voice
    try:
        with tempfile.TemporaryDirectory(prefix="input-", dir=folder) as temporary:
            path = Path(origin)
            if not is_local:
                path, project.title = download_video(origin, Path(temporary), progress, cancel=cancel)
            check_cancel(cancel)
            prepare_source(project, path, progress, cancel=cancel)
        check_cancel(cancel)
        project.save()
    except Exception:
        if project_id is None:
            shutil.rmtree(folder, ignore_errors=True)
        else:
            project.video.unlink(missing_ok=True)
        raise
    return project


def preview_source(project, part, output):
    """Extracts the original speech of one segment as mono WAV for "Nghe gốc"."""
    start = max(part.start, project.audio_offset) + project.video_offset
    duration = part.end - max(part.start, project.audio_offset)
    ffmpeg(
        "-ss",
        f"{start:.5f}",
        "-i",
        project.video,
        "-t",
        f"{duration:.5f}",
        "-vn",
        "-ac",
        "1",
        "-ar",
        RATE,
        output,
        timeout=90,
    )
