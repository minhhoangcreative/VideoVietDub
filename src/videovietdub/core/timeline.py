from __future__ import annotations

import logging

from videovietdub.core.audio import decode_clip, effective_speed, fit_clip, write_silence
from videovietdub.core.config import MAX_LEADING_PAUSE, MAX_TEMPO
from videovietdub.core.models import Progress, VoiceTiming, VoiceTooLong
from videovietdub.core.speech import prepare_voice_clips, speech_clip, voice_rate
from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.runtime.formatting import format_timestamp
from videovietdub.tts import PROVIDERS

LOG = logging.getLogger(__name__)


def segment_deadline(project, index):
    """Where a segment's speech must end: the next segment's start, or the end of the video."""
    if index + 1 < len(project.segments):
        return min(project.duration, project.segments[index + 1].start)
    return project.duration


def fit_voice(project, progress, cancel=None, *, check_all=False):
    """Yields (VoiceTiming, placement in frames, PCM) for every spoken segment, in order.

    Each clip may borrow up to MAX_LEADING_PAUSE before its own start and the trailing pause up to its
    deadline, then is sped up to at most MAX_TEMPO. With ``check_all`` a clip that still does not fit is
    reported instead of raised, so the timing report can list every problem at once.
    """
    segments = project.segments
    spoken = [(index, part) for index, part in enumerate(segments) if (part.vietnamese or "").strip()]
    clips = [speech_clip(project, part) for _, part in spoken]
    prepare_voice_clips(project, clips, progress, cancel)
    rate = voice_rate(project)
    leading_pause = round(MAX_LEADING_PAUSE * rate)
    cursor = 0
    label = "Đang kiểm tra độ dài" if check_all else "Đang căn giọng theo video"
    progress(Progress("voice", label, 0, f"0/{len(spoken)} đoạn đã xử lý"))
    for done, ((index, part), (clip, _, _)) in enumerate(zip(spoken, clips, strict=True), 1):
        check_cancel(cancel)
        start = round(part.start * rate)
        latest = round(segment_deadline(project, index) * rate)
        previous_end = round(segments[index - 1].end * rate) if index else 0
        end = min(latest, round(part.end * rate))
        # Reserve the original speech intervals, including segments marked to skip.
        earliest = max(cursor, min(previous_end, start), start - leading_pause)
        available = max(0, latest - earliest)
        duration = None
        try:
            if start < cursor or end <= start:
                raise PipelineError("Mốc lời thoại bị trùng.")
            pcm = decode_clip(clip, rate)
            duration = len(pcm) / (2 * rate)
            pcm, speed = fit_clip(clip, pcm, available, rate, preferred_speed=effective_speed(project, part))
        except PipelineError as error:
            if not check_all:
                raise PipelineError(f"Lỗi giọng đọc tại {format_timestamp(part.start)}.\n{error}") from error
            # Use the original end for a failing row so the remaining rows can still be checked.
            cursor = max(cursor, end)
            yield (
                VoiceTiming(
                    index, duration, available / rate, error=str(error), too_long=isinstance(error, VoiceTooLong)
                ),
                0,
                b"",
            )
        else:
            frames = len(pcm) // 2
            # Keep the original onset whenever the speech fits using only the trailing pause.
            placed_start = min(start, latest - frames)
            cursor = placed_start + frames
            yield VoiceTiming(index, duration, available / rate, speed), placed_start, pcm
        progress(Progress("voice", label, done / len(spoken), f"{done}/{len(spoken)} đoạn đã xử lý"))


def render_voice(project, timeline, progress, cancel=None):
    """Writes the full PCM timeline and returns the start times read at maximum speed."""
    rate = voice_rate(project)
    total = round(project.duration * rate)
    cursor = 0
    fast = []
    with timeline.open("wb") as output:
        for timing, placed_start, pcm in fit_voice(project, progress, cancel):
            part = project.segments[timing.index]
            if timing.speed >= MAX_TEMPO and timing.speed > effective_speed(project, part):
                fast.append(part.start)
            write_silence(output, placed_start - cursor, rate)
            output.write(pcm)
            cursor = placed_start + len(pcm) // 2
        write_silence(output, total - cursor, rate)
    return fast


def validate_voice_project(project):
    if any(part.vietnamese is None for part in project.segments):
        raise PipelineError("Vẫn còn đoạn chưa có bản dịch. Hãy nhập tiếng Việt hoặc bỏ qua đoạn đó.")
    if not any(part.vietnamese.strip() for part in project.segments):
        raise PipelineError("Cần ít nhất một đoạn tiếng Việt để xuất.")
    if project.provider_key not in PROVIDERS or not project.voice:
        raise PipelineError("Hãy chọn giọng tiếng Việt.")


def check_voice_timing(project, progress, cancel=None):
    validate_voice_project(project)
    return [timing for timing, _, _ in fit_voice(project, progress, cancel, check_all=True)]
