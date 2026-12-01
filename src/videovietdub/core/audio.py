from __future__ import annotations

import logging
import math

from videovietdub.core.config import MAX_TEMPO, MIN_TEMPO, RATE
from videovietdub.core.ffmpeg import ffmpeg
from videovietdub.core.models import VoiceTooLong
from videovietdub.runtime.errors import PipelineError

LOG = logging.getLogger(__name__)


def write_silence(file, frames, rate):
    silence = bytes(2 * rate)
    while frames >= rate:
        file.write(silence)
        frames -= rate
    file.write(silence[: 2 * frames])


def normalize_pcm(pcm):
    """Brings every clip to a common loudness: speech RMS to 4125, peak capped at 31000, gain at most 2x."""
    import numpy as np

    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
    peak = float(np.abs(samples).max())
    if peak <= 0:
        return pcm
    speech = samples[np.abs(samples) >= peak * 0.04]
    rms = float(np.sqrt(np.mean(speech * speech)))
    gain = min(2.0, 4125 / rms, 31000 / peak)
    return np.rint(samples * gain).astype("<i2").tobytes()


def decode_clip(clip, rate):
    """Reads a generated clip as 16-bit mono PCM at ``rate``. FFmpeg only runs when a tempo change is needed."""
    import av

    try:
        resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
        blocks = []
        with av.open(str(clip)) as container:
            for frame in container.decode(audio=0):
                blocks.extend(bytes(block.planes[0])[: 2 * block.samples] for block in resampler.resample(frame))
            blocks.extend(bytes(block.planes[0])[: 2 * block.samples] for block in resampler.resample(None))
        pcm = b"".join(blocks)
    except (av.FFmpegError, IndexError) as error:
        clip.unlink(missing_ok=True)
        raise PipelineError("Không đọc được âm thanh đã tạo. Hãy thử xuất lại.") from error

    if not pcm:
        clip.unlink(missing_ok=True)
        raise PipelineError("Một đoạn giọng đọc không có âm thanh. Hãy kiểm tra câu chữ.")
    return pcm


def format_speed(speed):
    return f"{speed:.2f}".rstrip("0").rstrip(".").replace(".", ",") + "×"


def bounded_speed(speed):
    return min(MAX_TEMPO, max(MIN_TEMPO, speed)) if isinstance(speed, (int, float)) and math.isfinite(speed) else 1.0


def effective_speed(project, part=None):
    speed = part.speech_speed if part is not None and part.speech_speed is not None else project.speech_speed
    return bounded_speed(speed)


def fit_clip(clip, pcm, available, rate, *, preferred_speed=1.0):
    """Returns (normalized PCM, speed used). Speeds the clip up (at most MAX_TEMPO) so it fits ``available`` frames."""
    preferred_speed = bounded_speed(preferred_speed)
    frames = len(pcm) // 2
    arguments = ["-f", "s16le", "-acodec", "pcm_s16le", "-ac", "1", "-ar", rate, "pipe:1"]

    def at_speed(speed):
        return ffmpeg("-i", clip, "-af", f"atempo={speed:.8f}", *arguments, timeout=180)

    adjusted = pcm if preferred_speed == 1 else at_speed(preferred_speed)
    if not adjusted:
        raise PipelineError("Không tạo được âm thanh ở tốc độ đã chọn. Hãy thử một tốc độ khác.")
    if available is None or len(adjusted) // 2 <= available:
        return normalize_pcm(adjusted), preferred_speed
    speed = min(MAX_TEMPO, max(preferred_speed * 1.02, (frames / max(1, available)) * 1.04))
    for attempt in range(4):
        if attempt == 3:
            speed = MAX_TEMPO
        if speed <= preferred_speed:
            break
        sped_up = at_speed(speed)
        if 0 < len(sped_up) // 2 <= available:
            return normalize_pcm(sped_up), speed
        if speed >= MAX_TEMPO:
            break
        speed = min(MAX_TEMPO, speed * 1.09)
    raise VoiceTooLong(f"Đoạn này vẫn quá dài khi đọc ở tốc độ tối đa {format_speed(MAX_TEMPO)}. Hãy rút gọn bản dịch.")


def clip_pcm(clip, available, rate=RATE, *, preferred_speed=1.0):
    return fit_clip(clip, decode_clip(clip, rate), available, rate, preferred_speed=preferred_speed)
