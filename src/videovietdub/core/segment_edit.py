"""Validation and construction of timeline edits, shared by the review dialog and the draft."""

from dataclasses import replace
import math
import re
from uuid import uuid4

from videovietdub.runtime.errors import PipelineError

_TIME = re.compile(r"(?:(\d+):)?(\d+):([0-5]\d)([.,]\d{1,3})?")


def parse_edit_time(value):
    match = _TIME.fullmatch(value.strip())
    if match is None:
        raise PipelineError("Nhập mốc theo phút:giây, ví dụ 04:48.7.")
    hours, minutes, seconds, fraction = match.groups()
    if hours is not None and int(minutes) >= 60:
        raise PipelineError("Phút phải nhỏ hơn 60 khi đã nhập giờ.")
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + float((fraction or "0").replace(",", "."))


def format_edit_time(seconds):
    hours, remaining = divmod(round(max(0, seconds) * 1000), 3_600_000)
    minutes, remaining = divmod(remaining, 60_000)
    whole, millis = divmod(remaining, 1000)
    fraction = f"{millis:03}".rstrip("0") or "0"
    prefix = f"{hours:02}:" if hours else ""
    return f"{prefix}{minutes:02}:{whole:02}.{fraction}"


def validate_segment_edit(project, index, count, parts):
    """Only the changed span must fit between its neighbors; legacy overlaps elsewhere stay editable."""
    if not parts or not 0 <= index < index + count <= len(project.segments):
        raise PipelineError("Không tìm thấy đoạn cần chỉnh.")
    left = project.segments[index - 1].end if index else 0
    next_index = index + count
    right = project.segments[next_index].start if next_index < len(project.segments) else project.duration
    for part in parts:
        if not (math.isfinite(part.start) and math.isfinite(part.end)) or not 0 <= part.start < part.end:
            raise PipelineError("Mốc bắt đầu phải trước mốc kết thúc.")
        if part.end > project.duration:
            raise PipelineError("Mốc kết thúc vượt quá thời lượng video.")
        if part.start < left - 1e-6 or part.end > right + 1e-6:
            raise PipelineError(
                f"Mốc chồng lên đoạn liền kề. Khoảng có thể sửa là "
                f"{format_edit_time(left)} đến {format_edit_time(right)}."
            )
        left = part.end


def divided_text(text):
    if not text:
        return text, text
    words = text.split()
    middle = (len(words) + 1) // 2
    return " ".join(words[:middle]), " ".join(words[middle:])


def split_segment(part, split, originals, translations):
    return (
        replace(
            part, end=split, original=originals[0], vietnamese=translations[0], reviewed=translations[0] is not None
        ),
        replace(
            part,
            id=uuid4().hex,
            start=split,
            original=originals[1],
            vietnamese=translations[1],
            reviewed=translations[1] is not None,
        ),
    )


def merge_segments(first, second, original, vietnamese):
    return replace(
        first,
        end=max(first.end, second.end),
        original=original,
        vietnamese=vietnamese,
        reviewed=vietnamese is not None,
        tts_revisions={**first.tts_revisions, **second.tts_revisions},
    )
