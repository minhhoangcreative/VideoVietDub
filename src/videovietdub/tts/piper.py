from __future__ import annotations

from functools import lru_cache
import logging
import wave

from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.runtime.models import model_files
from videovietdub.tts.base import LOCAL_VOICE, TTSProvider, Voice

LOG = logging.getLogger(__name__)
PIPER_FILE = "vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx"
PIPER_MODEL = ("rhasspy/piper-voices", "320d5f7f7751a17ef6512d5c23863056c6a11c0f", (PIPER_FILE, PIPER_FILE + ".json"))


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
