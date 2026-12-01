from __future__ import annotations

import logging
from pathlib import Path
import re
import shutil
import tempfile
from uuid import uuid4

from videovietdub.core.ffmpeg import encode_media
from videovietdub.core.speech import voice_rate
from videovietdub.core.timeline import render_voice, validate_voice_project
from videovietdub.runtime.errors import check_cancel

LOG = logging.getLogger(__name__)


def safe_title(title):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip(" .")[:70].rstrip(" .") or "Video"


def export_project(project, destination, progress, cancel=None, *, on_timing=None):
    """Writes Tieng Viet.mp3 and Tieng Viet.mp4 into a new subfolder; returns (folder, fast start times)."""
    validate_voice_project(project)
    label = f"{safe_title(project.title)} - Tieng Viet - {uuid4().hex[:6]}"
    with tempfile.TemporaryDirectory(prefix="render-", dir=project.folder) as temp:
        timeline = Path(temp) / "voice.pcm"
        fast = render_voice(project, timeline, progress, cancel, on_timing=on_timing)
        check_cancel(cancel)
        # Stage under a hidden name and rename at the end, so a half-written folder never looks complete.
        staging = Path(tempfile.mkdtemp(prefix=".long-tieng-viet-", dir=destination))
        try:
            audio_args = ["-f", "s16le", "-ar", voice_rate(project), "-ac", "1", "-i", timeline]
            encode_media(
                (*audio_args, "-c:a", "libmp3lame", "-q:a", "2", staging / "Tieng Viet.mp3"),
                project.duration,
                progress,
                "export",
                "Đang xuất MP3 · Tệp 1/2",
                cancel,
            )
            encode_media(
                (
                    "-i",
                    project.video,
                    "-itsoffset",
                    f"{project.video_offset:.8f}",
                    *audio_args,
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "128k",
                    "-metadata:s:a:0",
                    "language=vie",
                    "-movflags",
                    "+faststart",
                    staging / "Tieng Viet.mp4",
                ),
                project.duration + project.video_offset,
                progress,
                "export",
                "Đang xuất MP4 · Tệp 2/2",
                cancel,
            )
            check_cancel(cancel)
            final = destination / label
            staging.rename(final)
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
    return final, fast
