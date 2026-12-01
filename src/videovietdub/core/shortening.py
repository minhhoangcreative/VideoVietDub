"""Suggest shorter Vietnamese phrasing while retaining literals important to the source."""

from collections import Counter
import json
import math
import re

from videovietdub.core.config import MAX_TEMPO
from videovietdub.core.models import Progress
from videovietdub.core.translation.gemma import clean_text, translate_line
from videovietdub.core.translation.ollama import OLLAMA, ApiError, TranslatorUnavailable
from videovietdub.runtime.errors import PipelineError, check_cancel

_FILLER = re.compile(
    r"^(?:(?:như các bạn có thể thấy|như đã đề cập ở trên|nói một cách đơn giản|"
    r"có thể nói rằng|như mọi người có thể thấy|như chúng ta đã biết)(?:\s*,\s*|\s+))+",
    re.IGNORECASE,
)
_LITERAL = re.compile(
    r"(?<!\w)(?:[A-Z]{2,}[\w.-]*|[A-Za-z]+[-_]?\d[\w.-]*|\d+(?:[.,:/-]\d+)*"
    r"(?:[ \t]*(?:kWh|MWh|Wh|kW|MW|W|kVA|VA|kV|V|Ah|mAh|Hz|mm|cm|km|kg|m²|m³|m|g|h|s|%|°C|°F)(?!\w))?)(?!\w)"
)
_WORD = re.compile(r"[^\W\d_][\w-]*", re.UNICODE)
_NEGATION = re.compile(r"\b(không|chưa|chẳng|chớ)\b", re.IGNORECASE)


def _literal_key(text):
    return re.sub(r"\s+", "", text).rstrip(".")


def _literals(text):
    return Counter(_literal_key(word) for word in _LITERAL.findall(text))


def restore_literal_spacing(original, candidate):
    spelling = {_literal_key(word): word.rstrip(".") for word in _LITERAL.findall(original)}

    def restore(match):
        whole = match.group()
        body = whole.rstrip(".")
        return spelling.get(_literal_key(body), body) + whole[len(body) :]

    return _LITERAL.sub(restore, candidate)


def _names(text):
    words = list(_WORD.finditer(text))
    names = []
    run = []
    previous = 0
    for match in words:
        word = match.group()
        if not text[previous : match.start()].isspace() or not word[0].isupper():
            if len(run) > 1:
                names.append(" ".join(run))
            run.clear()
        if word[0].isupper():
            run.append(word)
        previous = match.end()
    if len(run) > 1:
        names.append(" ".join(run))
    return names


def valid_shorter_text(original, candidate):
    compact = " ".join(candidate.split())
    return (
        0 < len(compact) < len(" ".join(original.split()))
        and _literals(compact) == _literals(original)
        and Counter(_NEGATION.findall(original.casefold())) == Counter(_NEGATION.findall(compact.casefold()))
        and all(name in compact for name in _names(original))
    )


def trim_fillers(text):
    original = " ".join(text.split())
    shortened = _FILLER.sub("", original)
    if shortened != original and shortened:
        shortened = shortened[0].upper() + shortened[1:]
    return shortened if valid_shorter_text(original, shortened) else ""


def estimated_speed(original, candidate, timing):
    if not timing.duration or timing.available <= 0:
        return None
    original_length = len(" ".join(original.split()))
    if not original_length:
        return None
    estimated_duration = timing.duration * len(" ".join(candidate.split())) / original_length
    return max(1.0, estimated_duration / timing.available)


def shorten_text(text, timing, progress, cancel=None, *, use_model=True):
    fallback = trim_fillers(text)
    estimate = estimated_speed(text, fallback, timing) if fallback else None
    check_cancel(cancel)
    if fallback and (not use_model or (estimate is not None and estimate <= MAX_TEMPO)):
        return fallback
    if not use_model:
        raise PipelineError("Chưa có câu rút gọn phù hợp. Hãy rút gọn trực tiếp hoặc dùng TranslateGemma.")

    length = len(" ".join(text.split()))
    if timing.duration and timing.available > 0:
        target = max(1, min(length - 1, math.floor(length * timing.available * 1.45 / timing.duration)))
    else:
        target = max(1, math.floor(length * 0.75))
    protected = ", ".join(dict.fromkeys([*_literals(text), *_names(text)]))
    prompt = (
        "Viết lại câu thoại tiếng Việt ngắn hơn để lồng tiếng vào video. Bỏ từ đệm và ý lặp. "
        "Giữ nguyên nghĩa chính, phủ định, điều kiện, tên riêng, mã sản phẩm, số và đơn vị. "
        "Trả về duy nhất câu tiếng Việt đã rút gọn, không thêm giải thích hay nhãn.\n"
        f"Độ dài mục tiêu khoảng {target} ký tự. Các cụm cần giữ gồm {protected or 'tên, số và đơn vị nếu có'}.\n"
        f"Câu cần rút gọn: {json.dumps(text, ensure_ascii=False)}"
    )

    def report(update):
        progress(Progress("preview", update.label, update.ratio, update.detail))

    report(Progress("preview", "Đang gợi ý câu ngắn hơn"))
    try:
        OLLAMA.ensure(report, cancel)
        OLLAMA.ensure_model(report, cancel)
        try:
            answer, reason = translate_line(OLLAMA, prompt, min(256, max(64, length)), cancel)
        finally:
            OLLAMA.unload()
    except (ApiError, TranslatorUnavailable) as error:
        if fallback:
            return fallback
        raise PipelineError(f"TranslateGemma chưa sẵn sàng để rút gọn câu này.\n{error}") from error
    candidate = restore_literal_spacing(text, clean_text(answer))
    if reason != "length" and valid_shorter_text(text, candidate):
        return candidate
    if fallback:
        return fallback
    raise PipelineError("Chưa tạo được câu ngắn hơn mà vẫn giữ các cụm cần bảo toàn. Hãy chỉnh trực tiếp.")
