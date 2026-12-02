from __future__ import annotations

from functools import lru_cache
import logging

from videovietdub.core.config import THREADS, WHISPER_BASE_MODEL, WHISPER_MODEL
from videovietdub.core.models import Progress, Segment
from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.runtime.formatting import format_timestamp
from videovietdub.runtime.models import model_files

LOG = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def whisper_model(model):
    from faster_whisper import WhisperModel

    return WhisperModel(str(model_files(model)), device="cpu", compute_type="int8", cpu_threads=THREADS)


def transcribe(project, progress, *, rapid=False, cancel=None):
    """Fills project.segments and the detected language; segments closer than 0.15 s are merged."""
    model_spec = WHISPER_BASE_MODEL if rapid else WHISPER_MODEL
    progress(Progress("transcribe", "Đang nạp Whisper", detail="Lần đầu dùng chế độ này có thể cần tải mô hình."))
    try:
        model = whisper_model(model_spec)
    except Exception as error:
        raise PipelineError("Không nạp được Whisper. Kiểm tra kết nối Hugging Face và dung lượng ổ đĩa.") from error
    progress(Progress("transcribe", "Đang nhận diện lời nói và ngôn ngữ"))
    segments, info = model.transcribe(str(project.video), vad_filter=True, beam_size=2 if rapid else 5)
    transcript = []
    position = 0
    for part in segments:
        check_cancel(cancel)
        original = part.text.strip()
        start = max(0, part.start + project.audio_offset)
        end = min(project.duration, part.end + project.audio_offset)
        if start < end and original:
            if transcript and start - transcript[-1].start < 0.15:
                transcript[-1].end = max(transcript[-1].end, end)
                transcript[-1].original += " " + original
            else:
                transcript.append(Segment(start, end, original))
        position = max(position, end)
        progress(
            Progress(
                "transcribe",
                "Đang chép lời video",
                position / project.duration,
                f"{len(transcript)} đoạn đã nhận diện · {format_timestamp(position)}",
            )
        )
    if not transcript:
        raise PipelineError("Không tìm thấy lời nói rõ trong video.")
    project.segments = transcript
    project.language = info.language
    project.confidence = info.language_probability
    project.save()
    progress(Progress("transcribe", "Đã chép lời video", 1, f"{len(transcript)} đoạn"))
