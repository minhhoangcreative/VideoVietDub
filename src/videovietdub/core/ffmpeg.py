from __future__ import annotations

from functools import lru_cache
import logging
import math
import subprocess
import tempfile

from videovietdub.core.models import Progress
from videovietdub.runtime.errors import PipelineError, TaskCancelled, check_cancel

LOG = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def ffmpeg_path():
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def ffmpeg_command(arguments):
    return [ffmpeg_path(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *map(str, arguments)]


def check_ffmpeg(code, stderr):
    if code:
        detail = stderr.decode("utf-8", errors="replace").strip()
        LOG.error("FFmpeg: %s", detail)
        raise PipelineError(f"FFmpeg gặp lỗi.\n{detail[-700:]}")


def ffmpeg(*arguments, timeout=None):
    result = subprocess.run(
        ffmpeg_command(arguments),
        capture_output=True,
        timeout=timeout,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    check_ffmpeg(result.returncode, result.stderr)
    return result.stdout


def encode_media(arguments, duration, progress, stage, label, cancel=None):
    """Runs FFmpeg, reporting completion against ``duration`` when it is known, else an indeterminate bar."""
    check_cancel(cancel)
    if progress is None:
        ffmpeg(*arguments)
        return
    has_duration = bool(duration and duration > 0 and math.isfinite(duration))
    progress(Progress(stage, label, 0 if has_duration else None))
    command = ffmpeg_command(("-progress", "pipe:1", "-nostats", *arguments))
    with tempfile.TemporaryFile() as errors:
        with subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=errors,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as process:
            try:
                for line in process.stdout:
                    check_cancel(cancel)
                    key, _, value = line.strip().partition("=")
                    if has_duration and key == "out_time_us" and value.lstrip("-").isdigit():
                        ratio = min(1, max(0, int(value) / 1_000_000 / duration))
                        progress(Progress(stage, label, ratio))
                code = process.wait()
                check_cancel(cancel)
            except TaskCancelled:
                if process.poll() is None:
                    process.kill()
                raise
        errors.seek(0)
        check_ffmpeg(code, errors.read())
    progress(Progress(stage, label, 1))
