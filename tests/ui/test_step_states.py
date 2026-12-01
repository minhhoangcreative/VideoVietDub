"""Step states derived from project data, and how they merge with the pipeline's own states."""

from videovietdub.core import Project, Segment
from videovietdub.ui import theme
from videovietdub.ui.state import StepId, StepState, merge_states, output_is_valid, project_step_states, stage_states


def project(tmp_path, segments):
    return Project(tmp_path, "t", "x.mp4", segments=segments)


def test_px_is_logical_pixels_no_dpi_multiplication(qtbot):
    from PySide6.QtWidgets import QWidget

    widget = QWidget()
    assert theme.px(widget, 44) == 44
    assert theme.pt(16) == 12


def test_no_project_means_no_completed_steps(tmp_path):
    assert project_step_states(None) == {}
    assert project_step_states(project(tmp_path, [])) == {}


def test_transcription_and_translation_follow_the_data(tmp_path):
    partial = project(tmp_path, [Segment(0, 1, "a", "A"), Segment(1, 2, "b", None)])
    assert project_step_states(partial) == {StepId.TRANSCRIBE: StepState.DONE}
    complete = project(tmp_path, [Segment(0, 1, "a", "A"), Segment(1, 2, "b", "")])
    assert project_step_states(complete) == {StepId.TRANSCRIBE: StepState.DONE, StepId.TRANSLATE: StepState.DONE}


def test_review_needs_confirmation_not_timing(tmp_path):
    complete = project(tmp_path, [Segment(0, 1, "a", "A")])
    assert StepId.REVIEW not in project_step_states(complete)
    assert StepId.REVIEW not in project_step_states(complete, clips_ready=True)
    assert project_step_states(complete, review_confirmed=True)[StepId.REVIEW] == StepState.DONE


def test_voice_needs_clips_and_export_needs_valid_output(tmp_path):
    complete = project(tmp_path, [Segment(0, 1, "a", "A")])
    assert StepId.VOICE not in project_step_states(complete)
    assert project_step_states(complete, clips_ready=True)[StepId.VOICE] == StepState.DONE
    assert StepId.EXPORT not in project_step_states(complete, export_dir=tmp_path)
    for name in ("Tieng Viet.mp3", "Tieng Viet.mp4", "Tieng Viet.srt"):
        (tmp_path / name).write_bytes(b"0")
    assert project_step_states(complete, export_dir=tmp_path)[StepId.EXPORT] == StepState.DONE


def test_output_is_valid(tmp_path):
    assert not output_is_valid(None) and not output_is_valid(tmp_path)
    (tmp_path / "Tieng Viet.mp3").write_bytes(b"0")
    assert not output_is_valid(tmp_path)  # MP4 still missing
    (tmp_path / "Tieng Viet.mp4").write_bytes(b"")  # empty file does not count
    assert not output_is_valid(tmp_path)
    (tmp_path / "Tieng Viet.mp4").write_bytes(b"0")
    assert not output_is_valid(tmp_path)  # SRT still missing
    (tmp_path / "Tieng Viet.srt").write_bytes(b"0")
    assert output_is_valid(tmp_path)


def test_merge_states_keeps_running_waiting_and_error(tmp_path):
    complete = project(tmp_path, [Segment(0, 1, "a", "A")])
    data = project_step_states(complete, review_confirmed=True, clips_ready=True)
    pipeline = stage_states(StepId.TRANSLATE, "running")
    merged = merge_states(pipeline, data)
    assert merged[StepId.TRANSLATE] == StepState.RUNNING  # never masked by data
    assert merged[StepId.REVIEW] == StepState.DONE and merged[StepId.VOICE] == StepState.DONE
    assert merged[StepId.SOURCE] == StepState.DONE
    failed = merge_states(stage_states(StepId.TRANSCRIBE, "error"), data)
    assert failed[StepId.TRANSCRIBE] == StepState.ERROR
    waiting = merge_states(stage_states(StepId.REVIEW, "waiting"), data)
    assert waiting[StepId.REVIEW] == StepState.WAITING
    loaded = merge_states({}, data)  # a loaded project rules its own steps
    assert loaded[StepId.REVIEW] == StepState.DONE and loaded[StepId.SOURCE] == StepState.IDLE
    assert merge_states(pipeline, {}) == pipeline  # no project: the pipeline stands alone
    reopened = merge_states(stage_states(StepId.EXPORT, "done"), {StepId.TRANSCRIBE: StepState.DONE})
    assert reopened[StepId.REVIEW] == StepState.IDLE  # export finished, but the review was never confirmed
    assert reopened[StepId.EXPORT] == StepState.IDLE and reopened[StepId.TRANSCRIBE] == StepState.DONE
