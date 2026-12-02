"""Step identifiers and the widget-free state every page uses to enable or disable its controls."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from videovietdub.core import Project


class StepId:
    SOURCE = "source"
    TRANSCRIBE = "transcribe"
    TRANSLATE = "translate"
    REVIEW = "review"
    VOICE = "voice"
    EXPORT = "export"


STAGES = (
    (StepId.SOURCE, "Nguồn video"),
    (StepId.TRANSCRIBE, "Chép lời"),
    (StepId.TRANSLATE, "Dịch"),
    (StepId.REVIEW, "Duyệt và tạo giọng"),
    (StepId.VOICE, "Tạo giọng"),
    (StepId.EXPORT, "Xuất tệp"),
)
STAGE_ORDER = tuple(key for key, _ in STAGES)
STAGE_LABELS = dict(STAGES)
NAV_ORDER = tuple(key for key in STAGE_ORDER if key != StepId.VOICE)


def navigation_step(step):
    return StepId.REVIEW if step == StepId.VOICE else step


def review_badge(review, voice, *, dubbing_enabled=True):
    if not dubbing_enabled:
        return review
    for state in (StepState.ERROR, StepState.RUNNING, StepState.WAITING):
        if state in (review, voice):
            return state
    return StepState.DONE if review == voice == StepState.DONE else StepState.IDLE


class StepState:
    IDLE = "idle"
    RUNNING = "running"
    WAITING = "waiting"
    DONE = "done"
    ERROR = "error"


STATE_TEXT = {
    StepState.IDLE: "Chưa bắt đầu",
    StepState.RUNNING: "Đang chạy",
    StepState.WAITING: "Chờ bạn",
    StepState.DONE: "Hoàn tất",
    StepState.ERROR: "Cần xử lý",
}


def stage_index(stage):
    return STAGE_ORDER.index(stage) if stage in STAGE_ORDER else -1


def stage_states(active, active_state):
    """Step state for every stage given the active stage and its state; mirrors the former Tk step rail."""
    index = stage_index(active)
    states = {}
    for position, stage in enumerate(STAGE_ORDER):
        if position < index or (position == index and active_state == "done"):
            states[stage] = StepState.DONE
        elif position == index and active_state == "error":
            states[stage] = StepState.ERROR
        elif position == index:
            states[stage] = StepState.WAITING if active_state == "waiting" else StepState.RUNNING
        else:
            states[stage] = StepState.IDLE
    return states


@dataclass(frozen=True)
class UiState:
    busy: bool = False
    project: Project | None = None
    selected: int | None = None
    voice_ready: bool = False
    provider_loaded: bool = True
    cancel_available: bool = False
    segment_voice_ready: bool | None = None
    all_voices_ready: bool | None = None

    @property
    def dubbing_enabled(self):
        return self.project is None or self.project.dubbing_enabled

    @property
    def parts(self):
        return self.project.segments if self.project else []

    @property
    def selected_part(self):
        if self.project is None or self.selected is None or not 0 <= self.selected < len(self.parts):
            return None
        return self.parts[self.selected]

    @property
    def pending(self):
        return not self.parts or any(part.vietnamese is None for part in self.parts)

    @property
    def part_ready(self):
        return self.selected_part is not None and bool((self.selected_part.vietnamese or "").strip())

    @property
    def part_voice_ready(self):
        return self.voice_ready if self.segment_voice_ready is None else self.segment_voice_ready

    @property
    def dub_ready(self):
        return (
            self.subtitles_ready
            and self.dubbing_enabled
            and (self.voice_ready if self.all_voices_ready is None else self.all_voices_ready)
        )

    @property
    def subtitles_ready(self):
        return not self.pending and not self.busy and any(part.vietnamese.strip() for part in self.parts)

    @property
    def export_ready(self):
        return self.subtitles_ready and (not self.dubbing_enabled or self.dub_ready or not self.provider_loaded)

    @property
    def retry_ready(self):
        return self.project is not None and self.pending and not self.busy


def output_is_valid(folder, *, dubbing_enabled=True):
    """An export only counts as done if it matches the current project mode."""
    if folder is None:
        return False
    folder = Path(folder)
    mp3 = folder / "Tieng Viet.mp3"
    try:
        if (mp3.is_file() and mp3.stat().st_size > 0) != dubbing_enabled:
            return False
        return all(
            (folder / name).is_file() and (folder / name).stat().st_size > 0
            for name in ("Tieng Viet.mp4", "Tieng Viet.srt")
        )
    except OSError:
        return False


def project_step_states(project, *, clips_ready=False, export_dir=None, review_confirmed=False):
    """Steps completed according to the project's *data*, independent of which task ran last.

    - Chép lời: segments exist.
    - Dịch: every segment has a translation (possibly a blank "skipped" one).
    - Duyệt bản dịch: the user confirmed the translation for export ("chốt bản dịch"); translations merely
      existing, or passing the timing check, do not count.
    - Tạo giọng: every clip for the current provider/voice/text has been generated.
    - Xuất tệp: the folder holds the files required for the project's export mode.
    """
    states = {}
    if project is None or not project.segments:
        return states
    states[StepId.TRANSCRIBE] = StepState.DONE
    if all(part.vietnamese is not None for part in project.segments):
        states[StepId.TRANSLATE] = StepState.DONE
    if review_confirmed:
        states[StepId.REVIEW] = StepState.DONE
    if clips_ready:
        states[StepId.VOICE] = StepState.DONE
    if output_is_valid(export_dir, dubbing_enabled=project.dubbing_enabled):
        states[StepId.EXPORT] = StepState.DONE
    return states


DATA_STEPS = (StepId.TRANSCRIBE, StepId.TRANSLATE, StepId.REVIEW, StepId.VOICE, StepId.EXPORT)


def merge_states(pipeline, data):
    """Combine pipeline states (what is running / waiting / failed) with data-derived completion.

    A step that is running, waiting for the user or failed always shows that. Otherwise, once a project is
    loaded, the five data-governed steps are complete only when the project data says so: the pipeline
    having moved on (e.g. an export finished) must not keep "Duyệt bản dịch" green after a later edit.
    Without a project (fresh window, download in progress) the pipeline states stand on their own.
    """
    if not data:
        return dict(pipeline)
    merged = {}
    for step in STAGE_ORDER:
        state = pipeline.get(step, StepState.IDLE)
        if state in (StepState.RUNNING, StepState.WAITING, StepState.ERROR):
            merged[step] = state
        elif step in DATA_STEPS:
            merged[step] = StepState.DONE if data.get(step) == StepState.DONE else StepState.IDLE
        else:
            merged[step] = state
    return merged
