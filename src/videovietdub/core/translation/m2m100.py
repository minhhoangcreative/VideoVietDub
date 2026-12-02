"""M2M100 418M through CTranslate2: the light CPU translator and the fallback for TranslateGemma."""

from __future__ import annotations

from functools import lru_cache
import json
import logging

from videovietdub.core.config import LANGUAGE_ALIASES, THREADS, TRANSLATION_MODEL
from videovietdub.core.glossary import apply_terms
from videovietdub.core.models import Progress
from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.runtime.formatting import format_timestamp
from videovietdub.runtime.models import model_files

LOG = logging.getLogger(__name__)
BATCH_SIZE = 8
LOAD_FAILED = "Không nạp được mô hình dịch. Bản chép lời đã được lưu để bạn sửa hoặc thử lại."


@lru_cache(maxsize=1)
def translation_model():
    import ctranslate2
    import sentencepiece

    path = model_files(TRANSLATION_MODEL)
    vocabulary = set(json.loads((path / "shared_vocabulary.json").read_text(encoding="utf-8")))
    # From bytes: sentencepiece opens narrow paths, failing when the data folder has letters outside the ANSI code page.
    tokenizer = sentencepiece.SentencePieceProcessor(model_proto=(path / "sentencepiece.bpe.model").read_bytes())
    translator = ctranslate2.Translator(str(path), device="cpu", compute_type="int8", intra_threads=THREADS)
    return tokenizer, translator, vocabulary


def translate_pending(project, pending, progress, *, rapid=False, cancel=None):
    """Translates ``pending`` segments in batches of BATCH_SIZE, saving after each batch."""
    progress(Progress("translate", "Đang nạp mô hình dịch", detail="Lần đầu có thể cần tải mô hình."))
    try:
        tokenizer, translator_engine, vocabulary = translation_model()
    except Exception as error:
        raise PipelineError(LOAD_FAILED) from error
    language = LANGUAGE_ALIASES.get(project.language, project.language)
    source_token = f"__{language}__"
    if source_token not in vocabulary:
        raise PipelineError(
            f"Mô hình dịch chưa hỗ trợ mã ngôn ngữ {project.language}. Bạn có thể nhập tiếng Việt thủ công."
        )

    progress(Progress("translate", "Đang dịch sang tiếng Việt", 0, f"0/{len(pending)} đoạn đã xử lý"))
    for offset in range(0, len(pending), BATCH_SIZE):
        check_cancel(cancel)
        batch = pending[offset : offset + BATCH_SIZE]
        sources = [[source_token, *tokenizer.encode(part.original, out_type=str), "</s>"] for part in batch]
        results = translator_engine.translate_batch(
            sources, target_prefix=[["__vi__"]] * len(batch), beam_size=2 if rapid else 4, max_decoding_length=350
        )
        for part, result in zip(batch, results, strict=True):
            translated = tokenizer.decode(result.hypotheses[0][1:]).strip()
            if translated:
                part.vietnamese = apply_terms(project.glossary, part.original, translated)
        project.save()
        done = offset + len(batch)
        progress(
            Progress(
                "translate", "Đang dịch sang tiếng Việt", done / len(pending), f"{done}/{len(pending)} đoạn đã xử lý"
            )
        )
    incomplete = next((part for part in pending if part.vietnamese is None), None)
    if incomplete is not None:
        stamp = format_timestamp(incomplete.start)
        raise PipelineError(f"Một số đoạn chưa dịch được, bắt đầu tại {stamp}. Bạn có thể nhập bản dịch hoặc thử lại.")
