from __future__ import annotations

from dataclasses import replace
import hashlib
import logging
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4
import wave

from videovietdub.core.audio import clip_pcm, effective_speed
from videovietdub.core.glossary import speech_text
from videovietdub.core.models import Progress
from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.tts import PROVIDERS

LOG = logging.getLogger(__name__)


class SpeechClip(NamedTuple):
    path: Path
    text: str
    start: float
    provider_key: str
    voice: str


def resolve_voice(project, part=None):
    if part is not None:
        if part.voice:
            return part.voice_provider or project.provider_key, part.voice
        speaker = project.speakers.get(part.speaker_id)
        if speaker is not None and speaker.voice:
            return speaker.provider or project.provider_key, speaker.voice
    return project.provider_key, project.voice


def uses_online_voice(project, part=None):
    if not project.dubbing_enabled:
        return False
    parts = (
        [part] if part is not None else (segment for segment in project.segments if (segment.vietnamese or "").strip())
    )
    return any(
        (provider := PROVIDERS.get(resolve_voice(project, segment)[0])) is not None and provider.online
        for segment in parts
    )


def _cache_key(provider, voice, text):
    key = f"{provider.cache_voice(voice)}\n{text}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def speech_key(project, part):
    """Only clips with a new effective voice or spoken text need to be generated."""
    key, voice = resolve_voice(project, part)
    if key not in PROVIDERS or not voice:
        raise PipelineError("Hãy chọn bộ tạo giọng và giọng Việt hợp lệ cho đoạn.")
    return _cache_key(PROVIDERS[key], voice, speech_text(project, part))


def regenerate_segment(project, part):
    """Returns a copy of ``part`` that forces a fresh synthesis instead of the cached clip."""
    key = speech_key(project, part)
    return replace(part, tts_revisions={**part.tts_revisions, key: uuid4().hex})


def speech_clip(project, part):
    """The audio cache request for one segment."""
    if not project.dubbing_enabled:
        raise PipelineError("Dự án đang ở chế độ chỉ xuất phụ đề.")
    provider_key, voice = resolve_voice(project, part)
    provider = PROVIDERS.get(provider_key)
    if provider is None or not voice:
        raise PipelineError("Hãy chọn bộ tạo giọng và giọng Việt hợp lệ cho đoạn.")
    text = speech_text(project, part)
    cache = project.folder / "speech"
    cache.mkdir(exist_ok=True)
    key = _cache_key(provider, voice, text)
    revision = part.tts_revisions.get(key)
    filename = f"{key}-{revision}" if revision else key
    return SpeechClip(cache / f"{filename}{provider.suffix}", text, part.start, provider_key, voice)


def prepare_voice_clips(project, clips, progress, cancel):
    """Reuse cached clips and synthesize the remaining requests grouped by engine and voice."""
    check_cancel(cancel)
    unique = {item.path: item for item in clips}
    groups = {}
    for item in unique.values():
        try:
            complete = item.path.stat().st_size > 44
        except FileNotFoundError:
            complete = False
        if not complete:
            groups.setdefault((item.provider_key, item.voice), []).append((item.path, item.text, item.start))
    total = len(unique)
    if not total:
        return
    ready = total - sum(len(group) for group in groups.values())
    title = "Đang tạo giọng"

    def report(detail=None):
        nonlocal ready
        if detail is None:
            ready += 1
        progress(Progress("voice", title, ready / total, detail or f"{ready}/{total} câu giọng đọc đã sẵn sàng"))

    report(f"{ready}/{total} câu giọng đọc đã sẵn sàng")
    for (key, voice), requests in sorted(groups.items()):
        provider = PROVIDERS[key]
        title = f"Đang tạo giọng · {provider.label}"
        provider.generate_many(requests, voice, report, cancel)


def voice_rate(project, part=None):
    if part is not None:
        return 48000 if resolve_voice(project, part)[0] == "v3turbo" else 24000
    turbo = project.provider_key == "v3turbo" or any(
        resolve_voice(project, segment)[0] == "v3turbo"
        for segment in project.segments
        if (segment.vietnamese or "").strip()
    )
    return 48000 if turbo else 24000


def preview_voice(project, part, progress, cancel):
    """Writes preview-vi.wav for one segment at the project's (or the segment's) speed."""
    if not part.vietnamese or not part.vietnamese.strip():
        raise PipelineError("Cần có lời tiếng Việt để nghe thử.")
    item = speech_clip(project, part)
    prepare_voice_clips(project, [item], progress, cancel)
    rate = voice_rate(project, part)
    pcm, _ = clip_pcm(item.path, None, rate, preferred_speed=effective_speed(project, part))
    check_cancel(cancel)
    return write_preview(project, pcm, rate)


def write_preview(project, pcm, rate):
    output = project.folder / "preview-vi.wav"
    with wave.open(str(output), "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(pcm)
    return output
