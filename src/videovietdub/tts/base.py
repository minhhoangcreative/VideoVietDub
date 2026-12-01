from __future__ import annotations

import asyncio
from dataclasses import dataclass
from uuid import uuid4

from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.runtime.formatting import format_timestamp

LOCAL_VOICE = "Piper (trên máy)"


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    gender: str = ""
    region: str = ""
    default: bool = False


class TTSProvider:
    """One speech engine. ``online`` marks providers that send text to a cloud service."""

    online = False
    suffix = ".wav"

    def check_available(self, report, cancel=None):
        check_cancel(cancel)

    def voices(self, report, cancel=None):
        raise NotImplementedError

    def generate(self, text, voice, output, report, cancel=None):
        raise NotImplementedError

    def cache_voice(self, voice):
        return voice

    def save_clip(self, item, voice, report, cancel=None):
        """Writes ``item`` = (target path, text, start) through a temporary file so a clip is never half-written."""
        target, text, _ = item
        temporary = target.with_name(f".{uuid4().hex}{self.suffix}")
        try:
            self.generate(text, voice, temporary, report, cancel)
            check_cancel(cancel)
            if temporary.stat().st_size <= 44:
                raise PipelineError(f"{self.label} trả về âm thanh rỗng.")
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)

    def generate_many(self, items, voice, report, cancel=None):
        for item in items:
            check_cancel(cancel)
            try:
                self.save_clip(item, voice, report, cancel)
            except PipelineError as error:
                raise PipelineError(f"Lỗi tạo giọng tại {format_timestamp(item[2])}.\n{error}") from error
            report()


async def cancellable(coro, cancel):
    """Runs ``coro`` while polling ``cancel``; the coroutine is cancelled when the user asks."""
    job = asyncio.create_task(coro)
    try:
        while not job.done():
            check_cancel(cancel)
            await asyncio.wait((job,), timeout=0.1)
        return await job
    finally:
        if not job.done():
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
