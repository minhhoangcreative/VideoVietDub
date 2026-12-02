"""Verify render artifacts and report silent regions where a Vietnamese clip was scheduled."""

from dataclasses import dataclass
from pathlib import Path

from videovietdub.core.subtitles import DUBBED_SRT, read_srt
from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.runtime.formatting import format_timestamp


@dataclass(frozen=True)
class ExportQuality:
    silent_starts: tuple[float, ...] = ()
    subtitle_only: bool = False

    def summary(self):
        if self.subtitle_only:
            return "Đã kiểm tra MP4 và phụ đề SRT."
        if not self.silent_starts:
            return "Đã kiểm tra MP3, MP4 và phụ đề SRT."
        shown = ", ".join(format_timestamp(value) for value in self.silent_starts[:6])
        extra = "…" if len(self.silent_starts) > 6 else ""
        return f"Nghi ngờ thiếu lời Việt ở {len(self.silent_starts)} đoạn. Mốc {shown}{extra}. Xem Nhật ký."


def _check_media(path, expected, *, video, canvas=None, audio_count=None, embedded=False):
    import av

    try:
        with av.open(str(path)) as media:
            tracks = len(media.streams.audio)
            if (tracks == 0 if audio_count is None else tracks != audio_count) or (video and not media.streams.video):
                raise PipelineError(f"{path.name} thiếu luồng hình hoặc tiếng cần thiết.")
            if embedded and not media.streams.subtitles:
                raise PipelineError(f"{path.name} thiếu phụ đề Việt có thể bật/tắt.")
            duration = (media.duration or 0) / av.time_base
            video_stream = media.streams.video[0] if video else None
            if canvas is not None and (video_stream.width, video_stream.height) != (canvas.width, canvas.height):
                raise PipelineError(f"{path.name} không đúng kích thước khung đã chọn.")
            video_rate = video_stream.average_rate if video_stream is not None else None
            tolerance = max(0.20, 2 / float(video_rate)) if video_rate else 0.20
            if duration <= 0 or abs(duration - expected) > tolerance:
                raise PipelineError(
                    f"{path.name} lệch thời lượng. Tệp {format_timestamp(duration)}, "
                    f"dự kiến {format_timestamp(expected)}."
                )
            first = next(media.decode(video=0) if video else media.decode(audio=0), None)
            if first is None:
                raise PipelineError(f"{path.name} không có khung hình hoặc tiếng đọc được.")
            return duration
    except (OSError, av.FFmpegError) as error:
        raise PipelineError(f"Không đọc được {path.name}. Xem Nhật ký để biết chi tiết.") from error


def _silent_cues(path, cues, cancel):
    import av

    rate = 16_000
    resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
    starts = [round(cue.start_ms * rate / 1000) for cue in cues]
    ends = [round(cue.end_ms * rate / 1000) for cue in cues]
    has_signal = [False] * len(cues)
    first, cursor, decoded = 0, 0, 0

    def inspect(block):
        nonlocal first, cursor, decoded
        start = round(block.pts * block.time_base * rate) if block.pts is not None and block.time_base else cursor
        cursor = start + block.samples
        decoded += block.samples
        while first < len(cues) and ends[first] <= start:
            first += 1
        if first == len(cues):
            return
        samples = block.to_ndarray().reshape(-1)
        for index in range(first, len(cues)):
            if starts[index] >= cursor:
                break
            if not has_signal[index]:
                section = samples[max(0, starts[index] - start) : min(block.samples, ends[index] - start)]
                if section.size and (section.max() > 64 or section.min() < -64):
                    has_signal[index] = True

    try:
        with av.open(str(path)) as media:
            for frame in media.decode(audio=0):
                check_cancel(cancel)
                for block in resampler.resample(frame):
                    inspect(block)
            for block in resampler.resample(None):
                inspect(block)
    except (OSError, av.FFmpegError) as error:
        raise PipelineError(f"Không giải mã được âm thanh của {path.name}. Xem Nhật ký.") from error
    if not decoded:
        raise PipelineError(f"{path.name} không có âm thanh đọc được.")
    return tuple(cue.start_ms / 1000 for cue, audible in zip(cues, has_signal, strict=True) if not audible)


def _silent_dry_track(path, rate, cues, offset, cancel):
    # Music masks silent synthesized clips when inspecting the mixed AAC track.
    import numpy as np

    silence = []
    with path.open("rb") as raw:
        for cue in cues:
            check_cancel(cancel)
            low = max(0, round((cue.start_ms / 1000 - offset) * rate))
            high = max(low, round((cue.end_ms / 1000 - offset) * rate))
            raw.seek(low * 2)
            audible = False
            remaining = high - low
            while remaining:
                check_cancel(cancel)
                block = np.frombuffer(raw.read(min(remaining, 8192) * 2), dtype="<i2")
                if not len(block):
                    break
                remaining -= len(block)
                if block.max() > 64 or block.min() < -64:
                    audible = True
                    break
            if not audible:
                silence.append(cue.start_ms / 1000)
    return tuple(silence)


def check_export(folder: Path, duration, video_offset, cancel=None, *, dry_audio=None, canvas=None):
    check_cancel(cancel)
    _check_media(folder / "Tieng Viet.mp3", duration, video=False)
    video = folder / "Tieng Viet.mp4"
    video_duration = _check_media(video, duration + video_offset, video=True, canvas=canvas)
    cues = read_srt(folder / DUBBED_SRT, video_duration)
    mixed_silence = _silent_cues(video, cues, cancel)
    if dry_audio is not None:
        dry_silence = _silent_dry_track(*dry_audio, cues, video_offset, cancel)
        return ExportQuality(tuple(sorted(set(mixed_silence) | set(dry_silence))))
    return ExportQuality(mixed_silence)


def check_subtitle_export(folder, source, duration, cancel, *, canvas, embedded):
    import av

    check_cancel(cancel)
    try:
        with av.open(str(source)) as media:
            expected = media.duration / av.time_base if media.duration else duration
            audio_count = len(media.streams.audio)
    except (OSError, av.FFmpegError) as error:
        raise PipelineError("Không đọc được video gốc để kiểm tra bản xuất.") from error
    video_duration = _check_media(
        folder / "Tieng Viet.mp4", expected, video=True, canvas=canvas, audio_count=audio_count, embedded=embedded
    )
    read_srt(folder / DUBBED_SRT, video_duration)
    return ExportQuality(subtitle_only=True)
