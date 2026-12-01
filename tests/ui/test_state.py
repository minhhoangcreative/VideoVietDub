from videovietdub.core import Project
from videovietdub.ui import state as ui_state
from videovietdub.ui.state import STAGE_ORDER, StepId, StepState, UiState, stage_index, stage_states


def translated(tmp_path, **extra):
    return Project(tmp_path, "t", "x.mp4", segments=extra.pop("segments"), **extra)


def test_stage_order_matches_sidebar():
    assert STAGE_ORDER == (
        StepId.SOURCE,
        StepId.TRANSCRIBE,
        StepId.TRANSLATE,
        StepId.REVIEW,
        StepId.VOICE,
        StepId.EXPORT,
    )
    assert ui_state.STAGE_LABELS[StepId.REVIEW] == "Duyệt và tạo giọng"
    assert stage_index("preview") == -1 and stage_index(StepId.EXPORT) == 5


def test_stage_states_mirror_progress():
    assert stage_states("", "")[StepId.SOURCE] == StepState.IDLE
    done = stage_states(StepId.TRANSLATE, "done")
    assert done[StepId.SOURCE] == StepState.DONE and done[StepId.TRANSLATE] == StepState.DONE
    assert done[StepId.REVIEW] == StepState.IDLE
    running = stage_states(StepId.TRANSCRIBE, "running")
    assert running[StepId.SOURCE] == StepState.DONE and running[StepId.TRANSCRIBE] == StepState.RUNNING
    assert stage_states(StepId.REVIEW, "waiting")[StepId.REVIEW] == StepState.WAITING
    assert stage_states(StepId.VOICE, "error")[StepId.VOICE] == StepState.ERROR
    assert stage_states("preview", "running") == dict.fromkeys(STAGE_ORDER, StepState.IDLE)
    assert ui_state.STATE_TEXT[StepState.WAITING] == "Chờ bạn"


def test_idle_without_project(tmp_path):
    s = UiState()
    assert s.project is None and s.parts == [] and s.selected_part is None
    assert s.pending and not s.part_ready and not s.dub_ready and not s.retry_ready
    assert UiState().cancel_available is False


def test_pending_project(tmp_path):
    project = Project(tmp_path, "t", "x", segments=[])
    s = UiState(project=project, selected=0)
    assert s.pending and s.retry_ready and not s.dub_ready and not s.part_ready
    assert s.selected_part is None


def test_ready_to_export(tmp_path):
    from videovietdub.core import Segment

    project = Project(tmp_path, "t", "x", segments=[Segment(0, 1, "a", "A"), Segment(1, 2, "b", "")])
    s = UiState(project=project, selected=0, voice_ready=True)
    assert not s.pending and s.dub_ready and s.part_ready and not s.retry_ready
    assert UiState(project=project, selected=0, voice_ready=False).dub_ready is False
    assert UiState(project=project, selected=0, voice_ready=True, busy=True).dub_ready is False
    assert UiState(project=project, selected=1, voice_ready=True).part_ready is False
    assert UiState(project=project, selected=5).selected_part is None


def test_cancel_only_while_busy_with_unset_event():
    assert not UiState(busy=True, cancel_available=False).cancel_available
    assert UiState(busy=True, cancel_available=True).cancel_available
