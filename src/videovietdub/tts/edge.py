from __future__ import annotations

import asyncio
import logging
from uuid import uuid4

from videovietdub.runtime.errors import PipelineError
from videovietdub.runtime.formatting import format_timestamp
from videovietdub.tts.base import TTSProvider, Voice, cancellable

LOG = logging.getLogger(__name__)


class EdgeTTSProvider(TTSProvider):
    label = "Microsoft Edge TTS"
    online = True
    suffix = ".mp3"
    voice_ids = {"Hoài Mỹ": "vi-VN-HoaiMyNeural", "Nam Minh": "vi-VN-NamMinhNeural"}

    def voices(self, report, cancel=None):
        return [Voice("Hoài Mỹ", "Hoài Mỹ", "female", default=True), Voice("Nam Minh", "Nam Minh", "male")]

    def cache_voice(self, voice):
        if voice not in self.voice_ids:
            raise PipelineError("Hãy chọn Hoài Mỹ hoặc Nam Minh trong Microsoft Edge TTS.")
        return self.voice_ids[voice]

    def check_available(self, report, cancel=None):
        super().check_available(report, cancel)
        try:
            import edge_tts  # noqa: F401
        except ImportError as error:
            raise PipelineError("Thiếu thư viện Microsoft Edge TTS. Hãy chạy lại bộ cài.") from error

    async def synthesize(self, text, voice, output):
        import edge_tts

        request = edge_tts.Communicate(text, self.cache_voice(voice), max_retries=0, receive_timeout=20)
        await asyncio.wait_for(request.save(str(output)), timeout=32)
        if output.stat().st_size <= 44:
            raise edge_tts.exceptions.NoAudioReceived("Dịch vụ trả về âm thanh rỗng.")

    def generate(self, text, voice, output, report, cancel=None):
        self.generate_many([(output, text, 0)], voice, report, cancel)

    def generate_many(self, items, voice, report, cancel=None):
        self.check_available(report, cancel)
        asyncio.run(cancellable(self._batch(items, voice, report), cancel))

    async def _batch(self, items, voice, report):
        """Three requests at a time, then every clip that failed one by one with pauses."""
        from aiohttp import ClientError
        from edge_tts.exceptions import EdgeTTSException

        retryable = (ClientError, EdgeTTSException, TimeoutError)
        pending = iter(items)
        failures = []

        async def create(item):
            clip, text, _ = item
            temporary = clip.with_name(f".{uuid4().hex}.mp3")
            try:
                await self.synthesize(text, voice, temporary)
                temporary.replace(clip)
            finally:
                temporary.unlink(missing_ok=True)
            report()

        async def worker():
            while not failures:
                item = next(pending, None)
                if item is None:
                    return
                try:
                    await create(item)
                except retryable:
                    failures.append(item)

        jobs = [asyncio.create_task(worker()) for _ in range(min(3, len(items)))]
        try:
            await asyncio.gather(*jobs)
        finally:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
        if not failures:
            return
        report("Edge ngắt kết nối. Đang thử lại từng câu…")
        await asyncio.sleep(3)
        for item in [*failures, *pending]:
            start = item[2]
            for delay in (0, 4, 10):
                if delay:
                    report(f"Edge chưa trả âm thanh tại {format_timestamp(start)}. Đang kết nối lại…")
                    await asyncio.sleep(delay)
                try:
                    await create(item)
                    break
                except retryable as error:
                    LOG.warning(
                        "Edge TTS %.2fs: %s; HTTP=%s; WebSocket=%s",
                        start,
                        type(error).__name__,
                        getattr(error, "status", None),
                        getattr(error, "close_code", None),
                    )
                    if delay == 10:
                        raise PipelineError(
                            f"Edge không trả âm thanh tại {format_timestamp(start)}. Những câu đã tạo được lưu lại.\n"
                            "Bạn có thể chọn Piper hoặc VieNeu để thử lại trên máy."
                        ) from error
