from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QTableView
import pytest

from videovietdub.core import Project, Segment, VoiceTiming
from videovietdub.ui.models import (
    PENDING_TEXT,
    SKIPPED_TEXT,
    RecentProjectsModel,
    SegmentTableModel,
    TimingReportModel,
    row_text,
)

pytestmark = pytest.mark.gui


def test_row_text(sample_project):
    assert row_text(sample_project.segments[0]) == PENDING_TEXT
    sample_project.segments[1].vietnamese = "  Xin   chào\nnam  "
    assert row_text(sample_project.segments[1]) == "Xin chào nam"
    sample_project.segments[2].vietnamese = "   "
    assert row_text(sample_project.segments[2]) == SKIPPED_TEXT


def test_segment_model_lists_project(qtbot, sample_project):
    model = SegmentTableModel()
    assert model.rowCount() == 0
    model.set_project(sample_project)
    assert (model.rowCount(), model.columnCount()) == (3, 2)
    assert model.data(model.index(1, 0)) == "00:01.0"
    assert model.data(model.index(1, 1)) == PENDING_TEXT
    assert model.data(model.index(1, 1), Qt.ForegroundRole) == QColor("#876015")
    assert model.headerData(1, Qt.Horizontal) == "Bản dịch tiếng Việt"
    assert model.headerData(1, Qt.Vertical) is None
    assert model.data(model.index(5, 0)) is None


def test_segment_model_refresh_keeps_selection(qtbot, sample_project):
    model = SegmentTableModel()
    model.set_project(sample_project)
    table = QTableView()
    qtbot.addWidget(table)
    table.setModel(model)
    table.selectRow(1)
    changed = []
    model.dataChanged.connect(lambda top, bottom: changed.append((top.row(), top.column())))
    sample_project.segments[1].vietnamese = "Xin chào"
    model.refresh_row(1)
    qtbot.wait(10)
    assert changed == [(1, 1)]
    assert model.data(model.index(1, 1)) == "Xin chào"
    assert [index.row() for index in table.selectionModel().selectedRows()] == [1]


def test_segment_model_reset_clears_rows(qtbot, sample_project):
    model = SegmentTableModel()
    model.set_project(sample_project)
    model.set_project(None)
    assert model.rowCount() == 0


def test_timing_report_model_puts_problems_first(qtbot, sample_project):
    results = [
        VoiceTiming(0, 0.8, 1.0, 1.0),
        VoiceTiming(1, 2.5, 1.0, 2.0, error="quá dài", too_long=True),
        VoiceTiming(2, None, 1.0, 1.0, error="trùng mốc"),
    ]
    model = TimingReportModel(sample_project, results)
    assert model.errors == 2
    assert [model.segment_index(row) for row in range(3)] == [1, 2, 0]
    assert model.data(model.index(0, 0)) == "00:01.0"
    assert model.data(model.index(0, 1)) == "00:02.5"
    assert model.data(model.index(1, 1)) == "—"
    assert model.data(model.index(0, 2)) == "00:01.0"
    assert model.data(model.index(0, 3)) == "Cần rút gọn"
    assert model.data(model.index(1, 3)) == "Cần kiểm tra"
    assert model.data(model.index(2, 3)) == "Khớp ở 1×"
    assert model.has_problem(0) and not model.has_problem(2)
    assert model.detail(0) == "quá dài" and model.detail(2) == TimingReportModel.INSTRUCTION
    assert model.headerData(3, Qt.Horizontal) == "Kết quả"


def test_recent_projects_model(qtbot, sample_project, tmp_path):
    other = Project(tmp_path, "Khác", "x.mp4", language="")
    model = RecentProjectsModel([sample_project, other])
    assert (model.rowCount(), model.columnCount()) == (2, 2)
    assert model.data(model.index(0, 0)) == "Video thử"
    assert model.data(model.index(0, 1)) == "en"
    assert model.data(model.index(1, 1)) == "—"
    assert model.data(model.index(1, 1), Qt.ForegroundRole) is None


def test_segment_model_handles_project_with_skipped_and_edited_rows(qtbot, sample_project):
    sample_project.segments[0].vietnamese = ""
    sample_project.segments[2].vietnamese = "Tạm biệt"
    model = SegmentTableModel()
    model.set_project(sample_project)
    assert [model.data(model.index(row, 1)) for row in range(3)] == [SKIPPED_TEXT, PENDING_TEXT, "Tạm biệt"]
    assert model.data(model.index(0, 1), Qt.ForegroundRole) is None
    assert Segment(0, 1, "a", None).vietnamese is None
