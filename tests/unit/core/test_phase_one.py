from dataclasses import replace
import json

import pytest

from videovietdub.core.models import Project, VoiceTiming
from videovietdub.core.segment_edit import format_edit_time, parse_edit_time, split_segment, validate_segment_edit
from videovietdub.core.shortening import restore_literal_spacing, shorten_text, valid_shorter_text
from videovietdub.core.subtitles import draft_cues, draft_matches, read_srt, write_srt
from videovietdub.runtime.errors import PipelineError


def test_pre_phase_project_ids_survive_reopening(sample_project):
    draft = sample_project.folder / "project.json"
    payload = json.loads(draft.read_text(encoding="utf-8"))
    for part in payload["segments"]:
        part.pop("id")
    payload["segments"][0]["vietnamese"] = "Bản đã duyệt"
    draft.write_text(json.dumps(payload), encoding="utf-8")
    loaded = Project.load(draft)
    ids = [part.id for part in loaded.segments]
    assert len(set(ids)) == len(ids)
    assert [part.id for part in Project.load(draft).segments] == ids
    loaded.save()
    assert [part.id for part in Project.load(draft).segments] == ids
    assert loaded.voice == sample_project.voice and loaded.segments[0].vietnamese == "Bản đã duyệt"


def test_edit_time_precision_and_nonoverlap(sample_project):
    assert parse_edit_time("04:48.7") == 288.7
    assert parse_edit_time(format_edit_time(3723.125)) == 3723.125
    with pytest.raises(PipelineError, match="Nhập mốc"):
        parse_edit_time("288.7")
    first = sample_project.segments[0]
    split = split_segment(first, 0.4, ("Hello", "there"), ("Xin", "chào"))
    validate_segment_edit(sample_project, 0, 1, split)
    assert split[0].id == first.id != split[1].id
    with pytest.raises(PipelineError, match="chồng"):
        validate_segment_edit(sample_project, 0, 1, (replace(first, end=1.2),))


def test_srt_bom_crlf_multiline_and_manual_matching(sample_project, tmp_path):
    sample_project.segments[0].vietnamese = "Xin chào\nDòng thứ hai"
    path = tmp_path / "draft.srt"
    write_srt(path, draft_cues(sample_project))
    original = path.read_bytes()
    assert b"\r\n" in original
    path.write_bytes(b"\xef\xbb\xbf" + original.replace(b"00:00:00,000", b"00:00:00,010"))
    cues = read_srt(path, sample_project.duration)
    assert cues[0].text == sample_project.segments[0].vietnamese
    assert draft_matches(sample_project, cues) == [None]


def test_srt_rejects_overlapping_and_out_of_bounds(tmp_path):
    path = tmp_path / "invalid.srt"
    path.write_text("1\n00:00:00,000 --> 00:00:02,000\nA\n\n2\n00:00:01,000 --> 00:00:03,000\nB\n", encoding="utf-8")
    with pytest.raises(PipelineError, match="chồng"):
        read_srt(path, 4)
    with pytest.raises(PipelineError, match="ngoài video"):
        read_srt(path, 2.5)


def test_shortener_retains_literals_and_removes_a_filler():
    original = "Như các bạn có thể thấy, pin Pytes V16 chứa 16 kWh và dùng BMS."
    chosen = shorten_text(original, VoiceTiming(0, 5, 2), lambda _: None, use_model=False)
    assert chosen == "Pin Pytes V16 chứa 16 kWh và dùng BMS."
    assert not valid_shorter_text(original, "Pin Pytes V16 chứa 15 kWh và dùng BMS.")
    assert not valid_shorter_text(original, "Pin Pytes V16 chứa 16 kW và dùng BMS.")
    assert not valid_shorter_text("Pin không ngắt khi đang thử nghiệm.", "Pin ngắt khi thử nghiệm.")


def test_shortener_preserves_units_spacing_and_punctuation():
    original = "Pin Pytes V16 có dung lượng 16 kWh và dùng BMS."
    shorter = "Pin Pytes V16 có 16kWh, dùng BMS."
    assert restore_literal_spacing(original, shorter) == "Pin Pytes V16 có 16 kWh, dùng BMS."
