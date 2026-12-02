"""Geometry and subtitle styling shared by the render and the visual preview."""

from dataclasses import dataclass
import math

from videovietdub.core.video_frames import display_dimensions
from videovietdub.runtime import PipelineError

RATIOS = {"original": "Gốc", "16:9": "16:9", "9:16": "9:16", "1:1": "1:1"}
SAFE_MARGIN = 0.08
SUBTITLE_FONT = "Arial"


@dataclass(frozen=True)
class VideoGeometry:
    width: int
    height: int
    scaled_width: int
    scaled_height: int

    @property
    def left(self):
        return (self.width - self.scaled_width) // 2

    @property
    def top(self):
        return (self.height - self.scaled_height) // 2


def validate_output(options):
    if (
        options.ratio not in RATIOS
        or options.fit not in {"crop", "pad"}
        or options.subtitle_position not in {"top", "bottom"}
        or not 3 <= options.subtitle_size <= 9
    ):
        raise PipelineError("Định dạng video hoặc thông số phụ đề không hợp lệ.")


def video_size(path):
    import av

    try:
        with av.open(str(path)) as media:
            video = media.streams.video[0]
            frame = next(media.decode(video))
            return display_dimensions(frame, video)
    except (OSError, IndexError, StopIteration, av.FFmpegError) as error:
        raise PipelineError("Không đọc được kích thước khung hình của video.") from error


def _even(value):
    return max(2, 2 * round(value / 2))


def geometry(source, options):
    validate_output(options)
    width, height = source
    if options.ratio == "original":
        canvas_w, canvas_h = _even(width), _even(height)
        return VideoGeometry(canvas_w, canvas_h, canvas_w, canvas_h)
    ratio_w, ratio_h = map(int, options.ratio.split(":"))
    units = max(1, math.floor(min(1920, max(width, height)) / (2 * max(ratio_w, ratio_h))))
    canvas_w, canvas_h = 2 * units * ratio_w, 2 * units * ratio_h
    scale = (max if options.fit == "crop" else min)(canvas_w / width, canvas_h / height)
    return VideoGeometry(canvas_w, canvas_h, _even(width * scale), _even(height * scale))


def subtitle_style(canvas, options):
    size = max(10, round(min(canvas.width, canvas.height) * options.subtitle_size / 100))
    margins = round(canvas.width * SAFE_MARGIN), round(canvas.height * SAFE_MARGIN)
    return size, margins


def _ass_time(centis):
    hours, centis = divmod(centis, 360_000)
    minutes, centis = divmod(centis, 6_000)
    seconds, centis = divmod(centis, 100)
    return f"{hours}:{minutes:02}:{seconds:02}.{centis:02}"


def _ass_text(text):
    text = text.replace("\\", "\\\u200b").replace("{", "\\{").replace("}", "\\}")
    return "\\N".join(line.strip() for line in text.splitlines() if line.strip())


def write_ass(path, cues, canvas, options):
    size, (horizontal, vertical) = subtitle_style(canvas, options)
    align = 8 if options.subtitle_position == "top" else 2
    border = 3 if options.subtitle_box else 1
    outline = max(1, round(size * (0.22 if options.subtitle_box else 0.06)))
    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {canvas.width}\nPlayResY: {canvas.height}\nScaledBorderAndShadow: yes\nWrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Viet,{SUBTITLE_FONT},{size},&H00FFFFFF,&H00FFFFFF,&H50000000,&H50000000,"
        f"0,0,0,0,100,100,0,0,{border},{outline},0,{align},{horizontal},{horizontal},{vertical},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = []
    for cue in cues:
        start = round(cue.start_ms / 10)
        end = max(start + 1, round(cue.end_ms / 10))
        lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Viet,,0,0,0,,{_ass_text(cue.text)}")
    path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")


def render_video_args(options, canvas):
    if canvas is None:
        return ("-c:v", "copy")
    filters = [f"scale={canvas.scaled_width}:{canvas.scaled_height}:flags=lanczos", "setsar=1"]
    if options.ratio != "original":
        if options.fit == "pad":
            filters.append(f"pad={canvas.width}:{canvas.height}:{canvas.left}:{canvas.top}:color=black")
        else:
            filters.append(f"crop={canvas.width}:{canvas.height}:{-canvas.left}:{-canvas.top}")
    if options.burn_subtitles:
        filters.append("ass=render.ass")
    return "-vf", ",".join(filters), "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p"
