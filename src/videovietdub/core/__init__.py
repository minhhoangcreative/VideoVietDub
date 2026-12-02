"""The pipeline without any UI: download, transcribe, translate, synthesize, fit and export."""

from videovietdub.core.analysis import analyze
from videovietdub.core.audio import (
    bounded_speed,
    clip_pcm,
    decode_clip,
    effective_speed,
    fit_clip,
    format_speed,
    normalize_pcm,
    write_silence,
)
from videovietdub.core.config import MAX_TEMPO, MIN_TEMPO, RATE
from videovietdub.core.downloads import download_video, video_url, youtube_url
from videovietdub.core.export import export_project, safe_title
from videovietdub.core.ffmpeg import check_ffmpeg, encode_media, ffmpeg, ffmpeg_command, ffmpeg_path
from videovietdub.core.models import Progress, Project, Segment, VoiceTiming, VoiceTooLong
from videovietdub.core.source import create_project, prepare_source, preview_source
from videovietdub.core.speech import (
    prepare_voice_clips,
    preview_voice,
    regenerate_segment,
    speech_clip,
    speech_key,
    voice_rate,
)
from videovietdub.core.timeline import check_voice_timing, render_voice, segment_deadline, validate_voice_project
from videovietdub.core.transcription import transcribe
from videovietdub.core.translation import TRANSLATORS, translate, translate_gemma

__all__ = [
    "MAX_TEMPO",
    "MIN_TEMPO",
    "RATE",
    "Progress",
    "Project",
    "Segment",
    "TRANSLATORS",
    "VoiceTiming",
    "VoiceTooLong",
    "analyze",
    "bounded_speed",
    "check_ffmpeg",
    "check_voice_timing",
    "clip_pcm",
    "create_project",
    "decode_clip",
    "download_video",
    "effective_speed",
    "encode_media",
    "export_project",
    "ffmpeg",
    "ffmpeg_command",
    "ffmpeg_path",
    "fit_clip",
    "format_speed",
    "normalize_pcm",
    "prepare_source",
    "preview_source",
    "preview_voice",
    "prepare_voice_clips",
    "regenerate_segment",
    "render_voice",
    "safe_title",
    "segment_deadline",
    "speech_clip",
    "speech_key",
    "transcribe",
    "translate",
    "translate_gemma",
    "validate_voice_project",
    "video_url",
    "voice_rate",
    "write_silence",
    "youtube_url",
]
