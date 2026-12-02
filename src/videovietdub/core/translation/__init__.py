"""Translation to Vietnamese: TranslateGemma through Ollama, with M2M100 as the fallback."""

from __future__ import annotations

import logging

from videovietdub.core.glossary import apply_terms
from videovietdub.core.models import Progress
from videovietdub.core.translation.gemma import LABEL as GEMMA_LABEL
from videovietdub.core.translation.gemma import translate_gemma
from videovietdub.core.translation.m2m100 import translate_pending, translation_model
from videovietdub.core.translation.ollama import OLLAMA, TranslatorUnavailable, pending_downloads

LOG = logging.getLogger(__name__)
TRANSLATORS = {"gemma": GEMMA_LABEL, "m2m100": "M2M100"}


def translate(project, progress, *, rapid=False, translator="gemma", cancel=None):
    """Translates pending segments. Returns notes about anything the user should know, such as a fallback."""
    pending = [part for part in project.segments if part.vietnamese is None]
    if not pending:
        return []
    if project.language == "vi":
        for part in pending:
            part.vietnamese = apply_terms(project.glossary, part.original, part.original)
        project.save()
        progress(Progress("translate", "Đã chuẩn bị bản tiếng Việt", 1, "Video gốc đã dùng tiếng Việt."))
        return []

    notes = []
    if translator == "gemma":
        try:
            notes = translate_gemma(project, progress, cancel)
        except TranslatorUnavailable as error:
            LOG.warning("TranslateGemma unavailable, using M2M100: %s", error)
            notes.append(f"{GEMMA_LABEL} không sẵn sàng nên các đoạn còn lại đã được dịch bằng M2M100.\n{error}")
            progress(Progress("translate", "Đang dùng M2M100 dự phòng", detail=str(error).splitlines()[0]))
        pending = [part for part in project.segments if part.vietnamese is None]
        if not pending:
            return notes

    translate_pending(project, pending, progress, rapid=rapid, cancel=cancel)
    return notes


__all__ = [
    "GEMMA_LABEL",
    "OLLAMA",
    "TRANSLATORS",
    "TranslatorUnavailable",
    "pending_downloads",
    "translate",
    "translate_gemma",
    "translation_model",
    "translate_pending",
]
