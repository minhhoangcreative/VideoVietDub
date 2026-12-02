"""Read and write Vietnamese SRT for draft edits and the rendered voice timeline."""

from dataclasses import dataclass, replace
from pathlib import Path
import re
from uuid import uuid4

from videovietdub.runtime.errors import PipelineError
from videovietdub.runtime.formatting import format_timestamp

DUBBED_SRT = "Tieng Viet.srt"
_STAMP = r"(\d{2,}):([0-5]\d):([0-5]\d)[,.](\d{3})"
_TIMES = re.compile(rf"{_STAMP}\s+-->\s+{_STAMP}(?:[ \t]+(?:[XY][12]:\d+[ \t]*)+)?")
_SEPARATORS = re.compile(r"\n[ \t]*\n+")


@dataclass(frozen=True)
class Cue:
    number: int
    start_ms: int
    end_ms: int
    text: str


def _stamp_parts(parts):
    hours, minutes, seconds, millis = map(int, parts)
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + millis


def _stamp(millis):
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    seconds, millis = divmod(millis, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"


def read_srt(path, duration):
    try:
        content = Path(path).read_text(encoding="utf-8-sig").strip()
    except UnicodeError as error:
        raise PipelineError("Tệp SRT phải dùng mã hóa UTF-8.") from error
    if not content:
        raise PipelineError("Tệp SRT không có phụ đề.")
    cues = []
    numbers = set()
    for row, block in enumerate(_SEPARATORS.split(content), 1):
        lines = block.strip().splitlines()
        match = _TIMES.fullmatch(lines[1].strip()) if len(lines) >= 2 else None
        if match is None or not lines[0].strip().isascii() or not lines[0].strip().isdecimal():
            raise PipelineError(f"Mục SRT thứ {row} sai định dạng số thứ tự hoặc mốc thời gian.")
        number = int(lines[0].strip())
        if number in numbers:
            raise PipelineError(f"Số thứ tự SRT {number} bị trùng.")
        numbers.add(number)
        start, end = _stamp_parts(match.groups()[:4]), _stamp_parts(match.groups()[4:])
        cues.append(Cue(number, start, end, "\n".join(line.rstrip() for line in lines[2:]).strip()))
    validate_cues(cues, duration)
    return sorted(cues, key=lambda cue: cue.start_ms)


def validate_cues(cues, duration):
    previous_end = 0
    for cue in sorted(cues, key=lambda cue: cue.start_ms):
        if not 0 <= cue.start_ms < cue.end_ms <= round(duration * 1000):
            raise PipelineError(f"Mục SRT {cue.number} có thời lượng sai hoặc nằm ngoài video.")
        if cue.start_ms < previous_end:
            raise PipelineError(f"Mục SRT {cue.number} chồng mốc tại {format_timestamp(cue.start_ms / 1000)}.")
        previous_end = cue.end_ms


def cue_text(text):
    return "\n".join(line.strip() for line in (text or "").splitlines() if line.strip())


def write_srt(path, cues):
    path = Path(path)
    sections = []
    for number, cue in enumerate(cues, 1):
        lines = cue_text(cue.text)
        sections.append(f"{number}\n{_stamp(cue.start_ms)} --> {_stamp(cue.end_ms)}\n{lines}")
    temp = path.with_name(f".srt-{uuid4().hex}.tmp")
    try:
        temp.write_text("\n\n".join(sections) + "\n", encoding="utf-8", newline="\r\n")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def draft_cues(project, *, offset=0, trim_overlaps=False):
    cues = [
        Cue(index + 1, round((part.start + offset) * 1000), round((part.end + offset) * 1000), part.vietnamese)
        for index, part in enumerate(project.segments)
        if (part.vietnamese or "").strip()
    ]
    if not cues:
        raise PipelineError("Dự án chưa có lời Việt để xuất SRT.")
    if trim_overlaps:
        merged = []
        for cue in sorted(cues, key=lambda item: item.start_ms):
            if merged and (previous := merged[-1]).end_ms > cue.start_ms:
                if previous.start_ms == cue.start_ms:
                    merged[-1] = replace(
                        previous, end_ms=max(previous.end_ms, cue.end_ms), text=f"{previous.text}\n{cue.text}"
                    )
                    continue
                merged[-1] = replace(previous, end_ms=cue.start_ms)
            merged.append(cue)
        cues = merged
    validate_cues(cues, project.duration + offset)
    return cues


def draft_matches(project, cues):
    """Match exact draft time ranges; changed times can be mapped explicitly in the preview."""
    by_time = {}
    for index, part in enumerate(project.segments):
        stamp = round(part.start * 1000), round(part.end * 1000)
        by_time.setdefault(stamp, []).append(index)
    return [matches[0] if len(matches := by_time.get((cue.start_ms, cue.end_ms), ())) == 1 else None for cue in cues]


def rendered_cues(project, timings, offset):
    limit = round((project.duration + offset) * 1000)
    cues = []
    for timing in timings:
        number = len(cues) + 1
        low = round((timing.placed_start + offset) * 1000)
        high = min(limit, round((timing.placed_end + offset) * 1000))
        cues.append(Cue(number, low, high, project.segments[timing.index].vietnamese))
    validate_cues(cues, project.duration + offset)
    return cues
