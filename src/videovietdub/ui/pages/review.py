"""Duyệt bản dịch: the segment table next to the editor for the selected segment."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QPlainTextEdit,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from videovietdub.core import MAX_TEMPO, MIN_TEMPO, Project, effective_speed, format_speed, segment_deadline
from videovietdub.runtime import format_timestamp
from videovietdub.ui import theme, widgets
from videovietdub.ui.models import SegmentTableModel
from videovietdub.ui.pages.base import StepPage, make_combo, make_table, make_textbox
from videovietdub.ui.state import StepId, UiState

INHERIT_SPEED = "Theo dự án"
SPEED_OPTIONS = {format_speed(i / 20): i / 20 for i in range(round(MIN_TEMPO * 20), round(MAX_TEMPO * 20) + 1)}
NO_SELECTION = "Chưa chọn đoạn"
EMPTY_TABLE = "Lời thoại sẽ hiện ở đây sau khi phân tích."
SUBTITLE = "Chọn một hàng để xem lời gốc, nghe đoạn đó và sửa bản dịch. Bản chỉnh sửa tự lưu."


class ReviewPage(StepPage):
    selection_changed = Signal(int)
    text_edited = Signal(str)
    play_requested = Signal()
    skip_requested = Signal()
    project_speed_changed = Signal(float)
    part_speed_changed = Signal(object)

    def __init__(self, parent=None):
        super().__init__(StepId.REVIEW, "square-pen", SUBTITLE)
        self.model = SegmentTableModel(self)

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.content_layout.addWidget(self.splitter, 1)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        self.table = make_table()
        self.table.setModel(self.model)
        self.table.setMinimumWidth(240)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.selectionModel().currentRowChanged.connect(self._row_changed)
        left_layout.addWidget(self.table)
        self.empty_label = widgets.muted_label(EMPTY_TABLE)
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setWordWrap(True)
        left_layout.addWidget(self.empty_label)
        self.splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(theme.SPACING["md"], 0, 0, 0)
        right_layout.setSpacing(theme.SPACING["sm"])
        right.setMinimumWidth(360)
        right.setMinimumHeight(260)

        head = QHBoxLayout()
        head.setSpacing(theme.SPACING["sm"])
        head.addWidget(widgets.activity_label("Lời gốc"))
        self.part_label = widgets.muted_label(NO_SELECTION)
        head.addWidget(self.part_label)
        head.addStretch(1)
        self.play_button = widgets.button("Nghe gốc", "play", kind="compact")
        self.skip_button = widgets.button("Bỏ qua đoạn", "x", kind="compact")
        self.play_button.clicked.connect(self.play_requested)
        self.skip_button.clicked.connect(self.skip_requested)
        head.addWidget(self.play_button)
        head.addWidget(self.skip_button)
        right_layout.addLayout(head)

        self.original = make_textbox(read_only=True, lines=3)
        right_layout.addWidget(self.original, 1)

        speeds = QHBoxLayout()
        speeds.setSpacing(theme.SPACING["md"])
        speeds.addWidget(widgets.activity_label("Tiếng Việt"))
        speeds.addStretch(1)
        rate, self.project_speed_box = make_combo("Tốc độ dự án", SPEED_OPTIONS, expand=True)
        part, self.part_speed_box = make_combo("Đoạn", (INHERIT_SPEED, *SPEED_OPTIONS), expand=True)
        self.project_speed_box.currentIndexChanged.connect(self._project_speed_selected)
        self.part_speed_box.currentIndexChanged.connect(self._part_speed_selected)
        speeds.addWidget(rate, 1)
        speeds.addWidget(part, 1)
        right_layout.addLayout(speeds)

        self.editor = make_textbox(lines=5)
        self.editor.textChanged.connect(self._text_changed)
        right_layout.addWidget(self.editor, 2)

        footer = QHBoxLayout()
        self.pause_label = widgets.muted_label("")
        self.save_label = widgets.muted_label("")
        footer.addWidget(self.pause_label)
        footer.addStretch(1)
        footer.addWidget(self.save_label)
        right_layout.addLayout(footer)
        self.splitter.addWidget(right)
        # The table takes its share of extra space so long sentences stay readable next to the editor.
        self.splitter.setStretchFactor(0, 5)
        self.splitter.setStretchFactor(1, 6)
        self.splitter.setSizes([440, 540])

    # --- project and selection ----------------------------------------------------------------------

    def set_project(self, project: Project | None):
        self.model.set_project(project)
        self.empty_label.setVisible(project is None or not project.segments)
        blocker = QSignalBlocker(self.project_speed_box)
        self.project_speed_box.setCurrentText(format_speed(project.speech_speed) if project else "1×")
        del blocker
        self.show_part(project, None)

    def select_row(self, index):
        """Selects ``index`` and notifies the controller even when the row was already current."""
        self.table.selectRow(index)
        self.table.scrollTo(self.model.index(index, 0), QAbstractItemView.PositionAtCenter)
        self.selection_changed.emit(index)

    def _row_changed(self, index):
        if index.isValid():
            self.selection_changed.emit(index.row())

    def show_part(self, project, index):
        part = project.segments[index] if project is not None and index is not None else None
        self.part_label.setText(
            f"{format_timestamp(part.start)} → {format_timestamp(part.end)}" if part else NO_SELECTION
        )
        if part is not None:
            self.pause_label.setText(
                f"Khoảng lặng sau: {format_timestamp(max(0, segment_deadline(project, index) - part.end))}"
            )
        else:
            self.pause_label.setText("")
        texts = (
            (self.original, part.original if part else ""),
            (self.editor, (part.vietnamese or "") if part else ""),
            (
                self.part_speed_box,
                format_speed(effective_speed(project, part))
                if part and part.speech_speed is not None
                else INHERIT_SPEED,
            ),
        )
        for widget, text in texts:
            blocker = QSignalBlocker(widget)
            widget.setPlainText(text) if isinstance(widget, QPlainTextEdit) else widget.setCurrentText(text)
            del blocker

    # --- editor -----------------------------------------------------------------------------------------

    def editor_text(self):
        return self.editor.toPlainText()

    def _text_changed(self):
        self.text_edited.emit(self.editor_text())

    def _project_speed_selected(self, _index):
        self.project_speed_changed.emit(SPEED_OPTIONS[self.project_speed_box.currentText()])

    def _part_speed_selected(self, _index):
        text = self.part_speed_box.currentText()
        self.part_speed_changed.emit(None if text == INHERIT_SPEED else SPEED_OPTIONS[text])

    def set_project_speed(self, speed):
        blocker = QSignalBlocker(self.project_speed_box)
        self.project_speed_box.setCurrentText(format_speed(speed))
        del blocker

    def set_save_status(self, text):
        self.save_label.setText(text)

    # --- layout and state ---------------------------------------------------------------------------

    def resizeEvent(self, event):
        super().resizeEvent(event)
        orientation = Qt.Vertical if self.width() < 760 else Qt.Horizontal
        if self.splitter.orientation() != orientation:
            self.splitter.setOrientation(orientation)
            self.splitter.setSizes([230, 330] if orientation == Qt.Vertical else [440, 540])

    def apply_state(self, state: UiState):
        super().apply_state(state)
        selected = state.selected_part is not None
        self.table.setEnabled(not state.busy)
        self.editor.setReadOnly(not selected or state.busy)
        self.project_speed_box.setEnabled(state.project is not None and not state.busy)
        self.part_speed_box.setEnabled(selected and not state.busy)
        self.play_button.setEnabled(selected and not state.busy)
        self.skip_button.setEnabled(selected and not state.busy)
