from __future__ import annotations

from dataclasses import replace
import hashlib
import logging
from uuid import uuid4
import wave

from videovietdub.core.audio import clip_pcm, effective_speed
from videovietdub.core.models import Progress
from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.tts import PROVIDERS

LOG = logging.getLogger(__name__)


def speech_key(project, part):
    """Clips are cached per provider, voice and exact text; a different voice or edit means a new file."""
    provider = PROVIDERS[project.provider_key]
    text = part.vietnamese.strip()
    key = f"{provider.cache_voice(project.voice)}\n{text}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def regenerate_segment(project, part):
    """Returns a copy of ``part`` that forces a fresh synthesis instead of the cached clip."""
    key = speech_key(project, part)
    return replace(part, tts_revisions={**part.tts_revisions, key: uuid4().hex})


def speech_clip(project, part):
    """(clip path, stripped text, start time) for one segment."""
    provider = PROVIDERS[project.provider_key]
    cache = project.folder / "speech"
    cache.mkdir(exist_ok=True)
    key = speech_key(project, part)
    revision = part.tts_revisions.get(key)
    filename = f"{key}-{revision}" if revision else key
    return cache / f"{filename}{provider.suffix}", part.vietnamese.strip(), part.start


def prepare_voice_clips(project, clips, progress, cancel):
    """Generates the clips that are missing or empty; ``clips`` are (path, text, start) tuples."""
    provider = PROVIDERS[project.provider_key]
    unique = {item[0]: item for item in clips}
    missing = [item for path, item in unique.items() if not path.is_file() or path.stat().st_size <= 44]
    total = len(unique)
    ready = total - len(missing)

    def show(detail=None):
        progress(
            Progress(
                "voice",
                f"Đang tạo giọng · {provider.label}",
                ready / total,
                detail or f"{ready}/{total} câu giọng đọc đã sẵn sàng",
            )
        )

    def report(detail=None):
        nonlocal ready
        if detail is None:
            ready += 1
        show(detail)

    check_cancel(cancel)
    show()
    if missing:
        provider.generate_many(missing, project.voice, report, cancel)


def voice_rate(project):
    return 48000 if project.provider_key == "v3turbo" else 24000


def preview_voice(project, part, progress, cancel):
    """Writes preview-vi.wav for one segment at the project's (or the segment's) speed."""
    if not part.vietnamese or not part.vietnamese.strip():
        raise PipelineError("Cần có lời tiếng Việt để nghe thử.")
    item = speech_clip(project, part)
    prepare_voice_clips(project, [item], progress, cancel)
    rate = voice_rate(project)
    pcm, _ = clip_pcm(item[0], None, rate, preferred_speed=effective_speed(project, part))
    check_cancel(cancel)
    return write_preview(project, pcm, rate)


def write_preview(project, pcm, rate):
    output = project.folder / "preview-vi.wav"
    with wave.open(str(output), "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(pcm)
    return output
