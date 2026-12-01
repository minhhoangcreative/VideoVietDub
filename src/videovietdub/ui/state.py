"""Step identifiers and the widget-free state every page uses to enable or disable its controls."""

from __future__ import annotations

from dataclasses import dataclass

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
    (StepId.REVIEW, "Duyệt bản dịch"),
    (StepId.VOICE, "Tạo giọng"),
    (StepId.EXPORT, "Xuất tệp"),
)
STAGE_ORDER = tuple(key for key, _ in STAGES)
STAGE_LABELS = dict(STAGES)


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
    def dub_ready(self):
        return (
            self.project is not None
            and not self.pending
            and self.voice_ready
            and any(part.vietnamese.strip() for part in self.parts)
            and not self.busy
        )

    @property
    def retry_ready(self):
        return self.project is not None and self.pending and not self.busy
