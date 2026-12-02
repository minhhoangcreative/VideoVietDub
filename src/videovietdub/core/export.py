from __future__ import annotations

from contextlib import contextmanager
import logging
from pathlib import Path
import re
import shutil
import tempfile
from uuid import uuid4

from videovietdub.core.audio_mix import MIX_LABELS, mix_audio, validate_mix
from videovietdub.core.export_quality import check_export, check_subtitle_export
from videovietdub.core.ffmpeg import encode_media
from videovietdub.core.models import Progress
from videovietdub.core.speech import voice_rate
from videovietdub.core.subtitles import DUBBED_SRT, draft_cues, rendered_cues, write_srt
from videovietdub.core.timeline import render_voice, validate_voice_project
from videovietdub.core.video_format import geometry, render_video_args, validate_output, video_size, write_ass
from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.runtime.formatting import format_timestamp

LOG = logging.getLogger(__name__)


def safe_title(title):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip(" .")[:70].rstrip(" .") or "Video"


def write_report(folder, project, cues, quality, fast, canvas):
    options = project.video_output
    dimensions = f"{canvas.width} × {canvas.height}" if canvas else "giữ kích thước video gốc"
    soundtrack = MIX_LABELS[project.audio_mix.mode] if project.dubbing_enabled else "Âm thanh gốc"
    subtitle = (
        "có gắn chữ lên hình"
        if options.burn_subtitles
        else ("tệp SRT rời" if project.dubbing_enabled else "có thể bật/tắt trong MP4 và có SRT rời")
    )
    files = "Tieng Viet.mp4, "
    if project.dubbing_enabled:
        files += "Tieng Viet.mp3, "
    lines = [
        "BÁO CÁO KIỂM TRA BẢN XUẤT",
        "",
        f"Dự án: {project.title}",
        f"Thời lượng video: {format_timestamp(project.duration)}",
        f"Khung hình: {options.ratio} · {dimensions}",
        f"Video: {'đã mã hóa lại' if options.reencode else 'đã sao chép luồng hình'}",
        f"Phụ đề: {len(cues)} đoạn · {subtitle}",
        f"Âm thanh: {soundtrack}",
        f"Tệp: {files}{DUBBED_SRT}",
        "",
        quality.summary(),
    ]
    if quality.silent_starts:
        times = ", ".join(map(format_timestamp, quality.silent_starts))
        lines.append(f"Mọi mốc nghi thiếu lời: {times}")
    if fast:
        times = ", ".join(map(format_timestamp, fast))
        lines.append(f"Mốc đoạn đọc ở tốc độ tối đa: {times}")
    (folder / "Bao cao kiem tra.txt").write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


def export_project(project, destination, progress, cancel=None, *, on_timing=None, on_quality=None):
    """Publish the selected video and subtitles, plus MP3 for dubbed projects."""
    if project.dubbing_enabled:
        validate_voice_project(project)
        validate_mix(project, project.audio_mix)
    options = project.video_output
    validate_output(options)
    canvas = geometry(video_size(project.video), options) if options.reencode else None
    destination = Path(destination).resolve()
    label = f"{safe_title(project.title)} - Tieng Viet - {uuid4().hex[:6]}"
    final = destination / label
    if not project.dubbing_enabled:
        quality = export_subtitles(project, final, canvas, progress, cancel)
        if on_quality is not None:
            on_quality(quality)
        return final, []
    with tempfile.TemporaryDirectory(prefix="render-", dir=project.folder) as temp:
        timeline = Path(temp) / "voice.pcm"
        timings = []

        def collect(timing):
            timings.append(timing)
            if on_timing is not None:
                on_timing(timing)

        fast = render_voice(project, timeline, progress, cancel, on_timing=collect)
        check_cancel(cancel)
        # Stage under a hidden name and rename at the end, so a half-written folder never looks complete.
        with staged_export(final) as staging:
            rate = voice_rate(project)
            intervals = [(timing.placed_start, timing.placed_end) for timing in timings]
            final_audio, channels = mix_audio(
                project, timeline, Path(temp) / "mix.pcm", rate, intervals, progress, cancel
            )
            delay_samples = round(project.video_offset * rate)
            delay = delay_samples / rate
            audio_args = ["-f", "s16le", "-ar", rate, "-ac", channels, "-i", final_audio]
            # Pad the AAC track with samples so its origin and the SRT share the same clock.
            audio_filter = ("-af", f"adelay={delay_samples}S:all=1") if delay_samples else ()
            cues = rendered_cues(project, timings, delay)
            write_srt(staging / DUBBED_SRT, cues)
            if options.burn_subtitles:
                write_ass(staging / "render.ass", cues, canvas, options)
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
                    project.video.resolve(),
                    *audio_args[:-1],
                    final_audio.resolve(),
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    *render_video_args(options, canvas),
                    "-c:a",
                    "aac",
                    *audio_filter,
                    "-b:a",
                    "128k",
                    "-metadata:s:a:0",
                    "language=vie",
                    "-movflags",
                    "+faststart",
                    staging / "Tieng Viet.mp4",
                ),
                project.duration + delay,
                progress,
                "export",
                "Đang xuất MP4 · Tệp 2/2",
                cancel,
                cwd=staging,
            )
            (staging / "render.ass").unlink(missing_ok=True)
            progress(Progress("export", "Đang kiểm tra tệp xuất"))
            dry_audio = (timeline, rate) if channels > 1 else None
            quality = check_export(staging, project.duration, delay, cancel, dry_audio=dry_audio, canvas=canvas)
            write_report(staging, project, cues, quality, fast, canvas)
            check_cancel(cancel)
        for stamp in quality.silent_starts:
            LOG.warning("Export QC %s: no audible Vietnamese speech at %s", final, format_timestamp(stamp))
        if on_quality is not None:
            on_quality(quality)
    return final, fast


@contextmanager
def staged_export(final):
    staging = Path(tempfile.mkdtemp(prefix=".long-tieng-viet-", dir=final.parent))
    try:
        yield staging
        staging.rename(final)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def export_subtitles(project, final, canvas, progress, cancel):
    check_cancel(cancel)
    if any(part.vietnamese is None for part in project.segments):
        raise PipelineError("Vẫn còn đoạn chưa có bản dịch. Hãy nhập tiếng Việt hoặc bỏ qua đoạn đó.")
    cues = draft_cues(project, offset=project.video_offset, trim_overlaps=True)
    options = project.video_output
    duration = project.duration + project.video_offset
    with staged_export(final) as staging:
        write_srt(staging / DUBBED_SRT, cues)
        if options.burn_subtitles:
            write_ass(staging / "render.ass", cues, canvas, options)
            subtitle_input = subtitle_track = ()
        else:
            subtitle_input = ("-i", DUBBED_SRT)
            subtitle_track = (
                "-map",
                "1:s:0",
                "-c:s",
                "mov_text",
                "-metadata:s:s:0",
                "language=vie",
                "-disposition:s:0",
                "default",
            )
        encode_media(
            (
                "-i",
                project.video.resolve(),
                *subtitle_input,
                "-map",
                "0:v:0",
                "-map",
                "0:a?",
                *render_video_args(options, canvas),
                "-c:a",
                "copy",
                *subtitle_track,
                "-movflags",
                "+faststart",
                staging / "Tieng Viet.mp4",
            ),
            duration,
            progress,
            "export",
            "Đang xuất MP4 và phụ đề Việt",
            cancel,
            cwd=staging,
        )
        (staging / "render.ass").unlink(missing_ok=True)
        progress(Progress("export", "Đang kiểm tra tệp xuất"))
        quality = check_subtitle_export(
            staging, project.video, duration, cancel, canvas=canvas, embedded=not options.burn_subtitles
        )
        write_report(staging, project, cues, quality, (), canvas)
        check_cancel(cancel)
    return quality
