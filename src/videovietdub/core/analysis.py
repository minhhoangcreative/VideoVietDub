from __future__ import annotations

import logging

from videovietdub.core.transcription import transcribe
from videovietdub.core.translation import translate
from videovietdub.runtime.errors import PipelineError, TaskCancelled

LOG = logging.getLogger(__name__)
ANALYSIS_FAILED = "Phân tích bị gián đoạn. Bạn có thể thử lại từ dự án đã lưu."


def analyze(project, progress, *, rapid=False, translator="gemma", cancel=None):
    """Transcribes when needed, then translates what is pending.

    Returns (project, error text shown to the user, notes). A failed analysis keeps the saved project so the
    user can continue from it; only cancellation propagates.
    """
    notes = []
    try:
        if not project.segments:
            transcribe(project, progress, rapid=rapid, cancel=cancel)
        notes = translate(project, progress, rapid=rapid, translator=translator, cancel=cancel)
    except TaskCancelled:
        raise
    except Exception as error:
        LOG.exception("Analysis failed")
        text = str(error) if isinstance(error, PipelineError) else ANALYSIS_FAILED
        return project, text, notes
    return project, "", notes
