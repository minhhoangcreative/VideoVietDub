"""Vietnamese Kokoro inference on ONNX Runtime."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import re
from threading import Lock
import wave

from videovietdub.runtime.errors import PipelineError, TaskCancelled, check_cancel
from videovietdub.tts.base import TTSProvider, Voice

LOG = logging.getLogger(__name__)
REVISION = "9f210d622209fcc216fe2ac6159fed2ff381cb8a"
ASSETS = Path(__file__).with_name("kokoro_assets")
SAMPLE_RATE = 24_000
CROSSFADE = 1_200
SENTENCE_END = re.compile(r'[.!?…]+["”’)]*(?=\s)')
VOICES = (
    Voice("Hưng Thịnh", "Hưng Thịnh", default=True),
    Voice("Mạnh Dũng", "Mạnh Dũng"),
    Voice("Ngọc Huyền", "Ngọc Huyền"),
    Voice("Phát Tài", "Phát Tài"),
    Voice("Thành Đạt", "Thành Đạt"),
    Voice("Thục Trinh", "Thục Trinh"),
)


def load_engine(report, cancel):
    import numpy as np
    from vig2p import phonemize_text

    from videovietdub.core.audio_models import AudioAsset, audio_session, ensure_audio_asset

    model = AudioAsset(
        "kokoro_vi.onnx",
        325_731_953,
        "da191277f58633649a9c0d2ae8012e80ef57ea8e2a56e30323c0f7df1ca29087",
        f"https://huggingface.co/contextboxai/Kokoro-Vietnamese/resolve/{REVISION}/",
        group="kokoro",
    )

    def progress(update):
        report(f"Kokoro · {update.label} ({update.ratio:.0%})")

    path = ensure_audio_asset(model, progress, cancel, download=True)
    check_cancel(cancel)
    report("Đang nạp bộ giọng Kokoro trên CPU…")
    config = json.loads((ASSETS / "config.json").read_text(encoding="utf-8"))
    vocab = config["vocab"]
    limit = config["plbert"]["max_position_embeddings"] - 2
    with np.load(ASSETS / "voices.npz", allow_pickle=False) as archive:
        styles = {voice.id: archive[voice.id] for voice in VOICES}
    return audio_session(path), vocab, limit, styles, phonemize_text


def phoneme_chunks(text, vocab, limit, phonemize, cancel):
    text = " ".join(text.split())
    ends = [match.end() for match in SENTENCE_END.finditer(text)]
    start = 0
    for end in (*ends, len(text)):
        check_cancel(cancel)
        sentence = text[start:end].strip()
        start = end
        if not sentence:
            continue
        phonemes = "".join(char for char in phonemize(sentence) if char in vocab)
        while len(phonemes) > limit:
            cut = phonemes.rfind(" ", 0, limit + 1)
            cut = cut if cut > 0 else limit
            yield phonemes[:cut]
            phonemes = phonemes[cut:].lstrip()
        if phonemes:
            yield phonemes


class KokoroTTSProvider(TTSProvider):
    label = "Kokoro tiếng Việt (trên máy)"

    def __init__(self):
        self._engine = None
        self._load_lock = Lock()

    def voices(self, report, cancel=None):
        check_cancel(cancel)
        return list(VOICES)

    def check_available(self, report, cancel=None):
        check_cancel(cancel)
        with self._load_lock:
            if self._engine is None:
                try:
                    self._engine = load_engine(report, cancel)
                except (PipelineError, TaskCancelled):
                    raise
                except Exception as error:
                    LOG.exception("Could not load Kokoro")
                    raise PipelineError("Không nạp được Kokoro. Xem Nhật ký để kiểm tra thư viện và model.") from error
        check_cancel(cancel)
        return self._engine

    def cache_voice(self, voice):
        return f"kokoro-vi:{REVISION}:{voice}"

    def generate(self, text, voice, output, report, cancel=None):
        import numpy as np

        if voice not in {preset.id for preset in VOICES}:
            raise PipelineError("Hãy chọn một giọng Kokoro hợp lệ.")
        try:
            session, vocab, limit, styles, phonemize = self.check_available(report, cancel)
            chunks = []
            for phonemes in phoneme_chunks(text, vocab, limit, phonemize, cancel):
                tokens = [vocab[char] for char in phonemes]
                waveform, _ = session.run(
                    None,
                    {
                        "input_ids": np.array([[0, *tokens, 0]], dtype=np.int64),
                        "ref_s": styles[voice],
                        "speed": np.array(1.0, dtype=np.float32),
                    },
                )
                check_cancel(cancel)
                chunk = np.asarray(waveform, dtype=np.float32).reshape(-1)
                if chunks and (overlap := min(CROSSFADE, len(chunks[-1]), len(chunk))):
                    fade = np.linspace(0.0, 1.0, overlap, dtype=np.float32)
                    chunks[-1][-overlap:] = chunks[-1][-overlap:] * (1.0 - fade) + chunk[:overlap] * fade
                    chunk = chunk[overlap:]
                if len(chunk):
                    chunks.append(chunk)
            if not chunks:
                raise PipelineError("Kokoro trả về âm thanh rỗng.")
            samples = np.concatenate(chunks)
            if not np.isfinite(samples).all():
                raise PipelineError("Kokoro trả về âm thanh không hợp lệ.")
            pcm = np.round(np.clip(samples, -1, 1) * 32767).astype("<i2")
            with wave.open(str(output), "wb") as stream:
                stream.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                stream.writeframes(pcm.tobytes())
        except (PipelineError, TaskCancelled):
            raise
        except Exception as error:
            LOG.exception("Could not generate Kokoro speech")
            raise PipelineError("Kokoro không tạo được giọng. Mở Nhật ký để xem chi tiết.") from error
