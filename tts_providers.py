from __future__ import annotations

import asyncio
import atexit
from dataclasses import dataclass
from functools import lru_cache
import json
import logging
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
from time import monotonic
from uuid import uuid4
import wave

from runtime import DATA, FileLock, PipelineError, check_cancel, format_timestamp, model_files


LOG = logging.getLogger(__name__)
SDK_VERSION = "3.8.5"
LOCAL_VOICE = "Piper (trên máy)"
PIPER_FILE = "vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx"
PIPER_MODEL = ("rhasspy/piper-voices", "320d5f7f7751a17ef6512d5c23863056c6a11c0f",
               (PIPER_FILE, PIPER_FILE + ".json"))
VIENEU_ERRORS = {
    "memory": "VieNeu thiếu bộ nhớ khi tạo giọng. Hãy thử v3 Nano.",
    "dependency": "VieNeu thiếu thư viện hoặc Windows không tải được DLL.",
    "model": "VieNeu không tìm thấy tệp mô hình. Hãy kiểm tra kết nối và nạp lại giọng.",
}


class VieNeuError(PipelineError):
    def __init__(self, kind):
        self.kind = kind
        summary = VIENEU_ERRORS.get(kind, f"VieNeu gặp lỗi ({kind}).")
        super().__init__(f"{summary} Xem vieneu.log hoặc chọn Microsoft Edge TTS để tiếp tục.")


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    gender: str = ""
    region: str = ""
    default: bool = False


class TTSProvider:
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
    job = asyncio.create_task(coro)
    try:
        while not job.done():
            check_cancel(cancel)
            await asyncio.wait((job,), timeout=.1)
        return await job
    finally:
        if not job.done():
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)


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
                    LOG.warning("Edge TTS %.2fs: %s; HTTP=%s; WebSocket=%s", start, type(error).__name__,
                                getattr(error, "status", None), getattr(error, "close_code", None))
                    if delay == 10:
                        raise PipelineError(
                            f"Edge không trả âm thanh tại {format_timestamp(start)}. Những câu đã tạo được lưu lại.\n"
                            "Bạn có thể chọn Piper hoặc VieNeu để thử lại trên máy."
                        ) from error


@lru_cache(maxsize=1)
def piper_voice():
    from piper import PiperVoice

    return PiperVoice.load(model_files(PIPER_MODEL) / PIPER_FILE)


class PiperTTSProvider(TTSProvider):
    label = "Piper TTS"

    def voices(self, report, cancel=None):
        return [Voice(LOCAL_VOICE, "VAIS 1000", default=True)]

    def cache_voice(self, voice):
        return "piper-vi-vais1000"

    def check_available(self, report, cancel=None):
        super().check_available(report, cancel)
        if piper_voice.cache_info().currsize == 0:
            report("Đang nạp Piper. Lần đầu có thể cần tải mô hình.")
        try:
            return piper_voice()
        except Exception as error:
            raise PipelineError("Không nạp được Piper. Hãy kiểm tra kết nối và mô hình giọng đọc.") from error

    def generate(self, text, voice, output, report, cancel=None):
        engine = self.check_available(report, cancel)
        check_cancel(cancel)
        try:
            with wave.open(str(output), "wb") as audio:
                engine.synthesize_wav(text, audio)
        except (ImportError, OSError, ValueError, wave.Error) as error:
            raise PipelineError("Không tạo được giọng Piper. Kiểm tra mô hình và thử lại.") from error


def run_setup(command, cancel):
    with (DATA / "vieneu.log").open("ab") as log:
        with subprocess.Popen(command, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW) as process:
            try:
                deadline = monotonic() + 900
                while process.poll() is None:
                    check_cancel(cancel)
                    if monotonic() >= deadline:
                        raise PipelineError("Cài VieNeu quá thời gian. Kiểm tra kết nối hoặc chọn Microsoft Edge TTS.")
                    try:
                        process.wait(timeout=.2)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
            if process.returncode:
                raise PipelineError("Không cài được VieNeu. Kiểm tra mạng, dung lượng và vieneu.log, hoặc chọn Edge TTS.")


def vieneu_python(report, cancel):
    DATA.mkdir(parents=True, exist_ok=True)
    root = DATA / f"vieneu-{SDK_VERSION}"
    python, marker = root / "Scripts" / "python.exe", root / ".ready"
    if python.is_file() and marker.is_file():
        return python
    # Two windows may ask for the same environment at once; only one gets to build it.
    lock = FileLock(DATA / "vieneu-setup.lock")
    lock.acquire(cancel=cancel, on_wait=lambda: report("Cửa sổ khác đang cài VieNeu. Đang chờ…"))
    try:
        if not (python.is_file() and marker.is_file()):
            report("Đang chuẩn bị môi trường VieNeu CPU…")
            if not python.is_file():
                base = Path(sys._base_executable).with_name("python.exe")
                run_setup([str(base), "-I", "-m", "venv", str(root)], cancel)
            report("Đang cài SDK VieNeu và ONNX Runtime…")
            run_setup([str(python), "-I", "-m", "pip", "--isolated", "install", "--disable-pip-version-check",
                       "--no-compile", "--only-binary=:all:", f"vieneu=={SDK_VERSION}", "onnxruntime==1.32.0"], cancel)
            check = (f"import sys; sys.path.insert(0, {str(Path(__file__).resolve().parent)!r}); "
                     "import runtime; runtime.use_bundled_vc_runtime(); from vieneu import Vieneu; import onnxruntime")
            run_setup([str(python), "-I", "-c", check], cancel)
            marker.touch()
    finally:
        lock.release()
    return python


class VieNeuProcess:
    def __init__(self):
        self.process = None
        self.mode = None
        self.catalog = []
        atexit.register(self.close)

    def close(self):
        process, self.process = self.process, None
        self.mode = None
        self.catalog = []
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            try:
                process.stdin.close()
            except OSError:
                pass

    @staticmethod
    def read_replies(stream, replies):
        try:
            with stream:
                for line in stream:
                    replies.put(line)
        finally:
            replies.put(None)

    def start(self, mode, report, cancel):
        check_cancel(cancel)
        if self.process is not None and self.process.poll() is None and self.mode == mode:
            return
        self.close()
        python = vieneu_python(report, cancel)
        cache = DATA / "vieneu-hf"
        cache.mkdir(exist_ok=True)
        ready = cache / f".{mode}-{SDK_VERSION}.ready"
        env = {
            **os.environ, "HF_HOME": str(cache), "HF_HUB_CACHE": str(cache / "hub"),
            "HF_HUB_DISABLE_PROGRESS_BARS": "1", "HF_HUB_DISABLE_SYMLINKS_WARNING": "1",
            "HF_HUB_DISABLE_XET": "1", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
        }
        env.pop("PYTHONPATH", None)
        if ready.is_file():
            env["HF_HUB_OFFLINE"] = "1"
        report("Đang nạp mô hình VieNeu. Lần đầu sẽ tự tải từ Hugging Face…")
        self.replies = Queue()
        with (DATA / "vieneu.log").open("ab") as log:
            self.process = subprocess.Popen(
                [str(python), "-u", str(Path(__file__).with_name("vieneu_worker.py")), mode], env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, encoding="utf-8",
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        Thread(target=self.read_replies, args=(self.process.stdout, self.replies), daemon=True).start()
        self.mode = mode
        try:
            self.catalog = [Voice(**voice) for voice in self.call({"action": "voices"}, cancel, timeout=900)]
            if not self.catalog:
                raise PipelineError("SDK VieNeu chưa trả về giọng dựng sẵn.")
        except PipelineError as error:
            if isinstance(error, VieNeuError) and error.kind == "dependency":
                (python.parents[1] / ".ready").unlink(missing_ok=True)
            else:
                ready.unlink(missing_ok=True)
            self.close()
            raise
        ready.touch()
        LOG.info("VieNeu %s CPU loaded, %d voices", mode, len(self.catalog))

    def call(self, request, cancel, timeout=180):
        try:
            check_cancel(cancel)
            self.process.stdin.write(json.dumps(request, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
            deadline = monotonic() + timeout
            while monotonic() < deadline:
                check_cancel(cancel)
                try:
                    line = self.replies.get(timeout=.12)
                except Empty:
                    continue
                if line is None:
                    raise PipelineError(
                        "VieNeu dừng khi xử lý. Kiểm tra RAM và vieneu.log, thử Nano hoặc chọn Microsoft Edge TTS.")
                reply = json.loads(line)
                if reply["ok"]:
                    return reply["result"]
                raise VieNeuError(reply["kind"])
            raise PipelineError("VieNeu xử lý quá thời gian. Hãy thử Nano hoặc chọn Microsoft Edge TTS.")
        except (OSError, ValueError) as error:
            self.close()
            raise PipelineError("Không kết nối được với VieNeu. Hãy thử lại hoặc chọn Microsoft Edge TTS.") from error
        except BaseException:
            self.close()
            raise


VIENEU = VieNeuProcess()


class VieNeuTTSProvider(TTSProvider):
    def __init__(self, mode, label):
        self.mode = mode
        self.label = label

    def check_available(self, report, cancel=None):
        VIENEU.start(self.mode, report, cancel)

    def voices(self, report, cancel=None):
        self.check_available(report, cancel)
        return VIENEU.catalog

    def cache_voice(self, voice):
        return f"vieneu:{SDK_VERSION}:{self.mode}:cpu:{voice}"

    def generate(self, text, voice, output, report, cancel=None):
        self.check_available(report, cancel)
        VIENEU.call({"action": "generate", "voice": voice, "text": text, "output": str(output)}, cancel)


PROVIDERS = {
    "edge": EdgeTTSProvider(),
    "piper": PiperTTSProvider(),
    "v3turbo": VieNeuTTSProvider("v3turbo", "VieNeu-TTS v3 Turbo"),
    "v3nano": VieNeuTTSProvider("v3nano", "VieNeu-TTS v3 Nano"),
}
