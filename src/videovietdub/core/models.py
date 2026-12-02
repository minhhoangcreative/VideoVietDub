from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

from videovietdub.runtime.errors import PipelineError
from videovietdub.tts.base import LOCAL_VOICE


@dataclass(frozen=True)
class Progress:
    stage: str
    label: str
    ratio: float | None = None
    detail: str = ""


@dataclass(frozen=True)
class VoiceTiming:
    index: int
    duration: float | None = None
    available: float = 0
    speed: float = 1
    error: str = ""
    too_long: bool = False
    estimated: bool = False
    placed_start: float | None = None
    placed_end: float | None = None


class VoiceTooLong(PipelineError):
    pass


@dataclass(frozen=True)
class GlossaryEntry:
    source: str
    vietnamese: str
    pronunciation: str = ""


@dataclass(frozen=True)
class Speaker:
    id: str
    name: str
    provider: str = ""
    voice: str = ""


@dataclass(frozen=True)
class AudioMix:
    mode: str = "voice"
    track: str = ""
    voice_db: int = 0
    background_db: int = -15
    duck_db: int = 12


@dataclass(frozen=True)
class VideoOutput:
    ratio: str = "original"
    fit: str = "pad"
    burn_subtitles: bool = False
    subtitle_size: int = 5
    subtitle_position: str = "bottom"
    subtitle_box: bool = True

    @property
    def reencode(self):
        return self.ratio != "original" or self.burn_subtitles


@dataclass
class Segment:
    start: float
    end: float
    original: str
    vietnamese: str | None = None
    tts_revisions: dict[str, str] = field(default_factory=dict)
    speech_speed: float | None = None
    id: str = field(default_factory=lambda: uuid4().hex)
    reviewed: bool = False
    speaker_id: str = ""
    voice_provider: str = ""
    voice: str = ""


@dataclass
class Project:
    folder: Path
    title: str
    origin: str
    duration: float = 0
    audio_offset: float = 0
    video_offset: float = 0
    language: str = ""
    confidence: float = 0
    segments: list[Segment] = field(default_factory=list)
    voice: str = "Hoài Mỹ"
    tts_provider: str = ""
    speech_speed: float = 1.0
    glossary: list[GlossaryEntry] = field(default_factory=list)
    address_style: str = ""
    speakers: dict[str, Speaker] = field(default_factory=dict)
    audio_mix: AudioMix = field(default_factory=AudioMix)
    video_output: VideoOutput = field(default_factory=VideoOutput)
    last_export: str = ""
    source_quality: str = ""
    dubbing_enabled: bool = True

    @property
    def provider_key(self):
        return self.tts_provider or ("piper" if self.voice == LOCAL_VOICE else "edge")

    @property
    def video(self):
        return self.folder / "source.mp4"

    def save(self):
        # Keep the old project readable if writing fails partway.
        payload = {**asdict(self), "version": 1}
        del payload["folder"]
        temporary = self.folder / f".project-{uuid4().hex}.tmp"
        try:
            temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(self.folder / "project.json")
        finally:
            temporary.unlink(missing_ok=True)

    @classmethod
    def load(cls, path):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.pop("version", None) != 1:
            raise PipelineError("Phiên bản tệp dự án không được hỗ trợ.")
        draft_uri = path.resolve().as_uri()
        for index, part in enumerate(data["segments"]):
            if not part.get("id"):
                part["id"] = uuid5(NAMESPACE_URL, f"{draft_uri}#segment-{index}").hex
            part.setdefault("reviewed", part.get("vietnamese") is not None)
        data["segments"] = [Segment(**part) for part in data["segments"]]
        data["glossary"] = [GlossaryEntry(**entry) for entry in data.get("glossary", ())]
        data["speakers"] = {key: Speaker(**value) for key, value in data.get("speakers", {}).items()}
        data["audio_mix"] = AudioMix(**data.get("audio_mix", {}))
        data["video_output"] = VideoOutput(**data.get("video_output", {}))
        project = cls(folder=path.parent, **data)
        if not project.video.is_file():
            raise PipelineError("Thiếu source.mp4 trong thư mục dự án.")
        return project
