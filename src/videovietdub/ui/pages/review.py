"""Duyệt bản dịch: the segment table next to the editor for the selected segment."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QMenu,
    QSlider,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from videovietdub.core import MAX_TEMPO, MIN_TEMPO, Project, effective_speed, format_speed, segment_deadline
from videovietdub.runtime import format_timestamp
from videovietdub.ui import theme, widgets
from videovietdub.ui.flowlayout import FlowLayout
from videovietdub.ui.models import SegmentTableModel
from videovietdub.ui.pages.base import StepPage, make_table, make_textbox
from videovietdub.ui.pages.voice import VoiceControls
from videovietdub.ui.state import StepId, UiState

NO_SELECTION = "Chưa chọn đoạn"
EMPTY_TABLE = "Lời thoại sẽ hiện ở đây sau khi phân tích."


class SpeedInput(QDoubleSpinBox):
    def textFromValue(self, value):
        return self.locale().toString(value, "f", 2).rstrip("0").rstrip(self.locale().decimalPoint())


class SpeedControl(QWidget):
    changed = Signal(float)

    def __init__(self, label):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.SPACING["sm"])
        self.label = widgets.field_label(label)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(round(MIN_TEMPO * 100), round(MAX_TEMPO * 100))
        self.slider.setSingleStep(1)
        self.slider.setPageStep(5)
        self.slider.setMinimumWidth(62)
        self.slider.setAccessibleName(label)
        self.input = SpeedInput()
        self.input.setObjectName("SpeedInput")
        self.input.setRange(MIN_TEMPO, MAX_TEMPO)
        self.input.setDecimals(2)
        self.input.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.input.setAlignment(Qt.AlignCenter)
        self.input.setSingleStep(0.05)
        self.input.setSuffix("×")
        self.input.setKeyboardTracking(False)
        self.input.setAccessibleName(label)
        layout.addWidget(self.label)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.input)
        self.slider.valueChanged.connect(lambda value: self._edited(value / 100))
        self.input.valueChanged.connect(self._edited)
        self.set_value(1)

    def set_value(self, speed):
        with QSignalBlocker(self.slider), QSignalBlocker(self.input):
            self.slider.setValue(round(speed * 100))
            self.input.setValue(speed)

    def _edited(self, speed):
        self.set_value(speed)
        self.changed.emit(speed)


class ReviewPage(StepPage):
    selection_changed = Signal(int)
    text_edited = Signal(str)
    play_requested = Signal()
    skip_requested = Signal()
    project_speed_changed = Signal(float)
    part_speed_changed = Signal(object)
    timeline_requested = Signal(str)
    undo_timeline_requested = Signal()
    export_draft_srt_requested = Signal()
    import_srt_requested = Signal()
    ocr_requested = Signal()
    speakers_requested = Signal()
    groups_requested = Signal()
    review_mark_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(StepId.REVIEW, show_header=False)
        self.model = SegmentTableModel(self)
        self.voice = VoiceControls(self.title, self)
        self.content_layout.setSpacing(theme.SPACING["sm"])
        self.content_layout.addWidget(self.voice)

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.content_layout.addWidget(self.splitter, 1)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        toolbar = FlowLayout()
        self.timeline_button = widgets.button("Chỉnh đoạn", "pencil", kind="compact")
        edit_menu = QMenu(self.timeline_button)
        self.timeline_actions = {}
        for key, label in (("time", "Chỉnh mốc…"), ("split", "Tách đoạn…"), ("merge", "Gộp với đoạn sau…")):
            action = edit_menu.addAction(label)
            action.triggered.connect(lambda _checked=False, operation=key: self.timeline_requested.emit(operation))
            self.timeline_actions[key] = action
        self.review_mark_action = edit_menu.addAction("Đánh dấu đã duyệt")
        self.review_mark_action.triggered.connect(self.review_mark_requested)
        edit_menu.addSeparator()
        self.undo_timeline_action = edit_menu.addAction("Hoàn tác thao tác đoạn")
        self.undo_timeline_action.triggered.connect(self.undo_timeline_requested)
        self.timeline_button.setMenu(edit_menu)
        toolbar.addWidget(self.timeline_button)

        self.subtitle_button = widgets.button("Phụ đề", "captions", kind="compact")
        subtitle_menu = QMenu(self.subtitle_button)
        self.export_srt_action = subtitle_menu.addAction("Xuất SRT để sửa…")
        self.import_srt_action = subtitle_menu.addAction("Nhập lời Việt từ SRT…")
        self.export_srt_action.triggered.connect(self.export_draft_srt_requested)
        self.import_srt_action.triggered.connect(self.import_srt_requested)
        self.ocr_action = subtitle_menu.addAction("Đọc phụ đề cứng tiếng Trung…")
        self.ocr_action.triggered.connect(self.ocr_requested)
        self.subtitle_button.setMenu(subtitle_menu)
        toolbar.addWidget(self.subtitle_button)
        self.speaker_button = widgets.button("Người nói", "mic", kind="compact")
        speaker_menu = QMenu(self.speaker_button)
        self.assign_speaker_action = speaker_menu.addAction("Gán người nói và giọng đoạn…")
        self.group_action = speaker_menu.addAction("Gợi ý nhóm người nói…")
        self.assign_speaker_action.triggered.connect(self.speakers_requested)
        self.group_action.triggered.connect(self.groups_requested)
        self.speaker_button.setMenu(speaker_menu)
        toolbar.addWidget(self.speaker_button)
        left_layout.addLayout(toolbar)
        self.table = make_table()
        self.table.setModel(self.model)
        self.table.setMinimumWidth(180)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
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
        right_layout.setSpacing(theme.SPACING["xs"])
        right.setMinimumWidth(310)

        actions = FlowLayout()
        self.play_button = widgets.button("Nghe gốc", "play", kind="compact")
        self.skip_button = widgets.button("Bỏ qua đoạn", "x", kind="compact")
        self.play_button.clicked.connect(self.play_requested)
        self.skip_button.clicked.connect(self.skip_requested)
        actions.addWidget(self.play_button)
        actions.addWidget(self.voice.part_voice_button)
        right_layout.addLayout(actions)

        head = QHBoxLayout()
        head.addWidget(widgets.activity_label("Lời gốc"))
        self.part_label = widgets.muted_label(NO_SELECTION)
        head.addWidget(self.part_label)
        head.addStretch(1)
        right_layout.addLayout(head)
        self.part_context = widgets.muted_label("")
        self.part_context.setWordWrap(True)
        self.part_context.hide()
        right_layout.addWidget(self.part_context)

        self.original = make_textbox(read_only=True, lines=2)
        self.original.setMaximumHeight(48)
        right_layout.addWidget(self.original)

        translation_header = QHBoxLayout()
        translation_header.addWidget(widgets.activity_label("Tiếng Việt"))
        translation_header.addStretch(1)
        translation_header.addWidget(self.voice.regenerate_button)
        right_layout.addLayout(translation_header)
        self.editor = make_textbox(lines=3)
        self.editor.textChanged.connect(self._text_changed)
        right_layout.addWidget(self.editor, 2)

        self.project_speed = SpeedControl("Tốc độ dự án")
        self.part_speed = SpeedControl("Tốc độ đoạn")
        self.project_speed.changed.connect(self.project_speed_changed)
        self.part_speed.changed.connect(lambda speed: self.part_speed_changed.emit(speed))
        right_layout.addWidget(self.project_speed)
        right_layout.addWidget(self.part_speed)
        mode = QHBoxLayout()
        self.speed_hint = widgets.muted_label("")
        self.speed_hint.setWordWrap(True)
        self.auto_speed_button = widgets.button("Về tự động", "rotate-ccw", kind="compact")
        self.auto_speed_button.clicked.connect(lambda: self.part_speed_changed.emit(None))
        right_layout.addWidget(self.speed_hint)
        mode.addStretch(1)
        mode.addWidget(self.auto_speed_button)
        mode.addWidget(self.skip_button)
        right_layout.addLayout(mode)

        footer = QHBoxLayout()
        self.pause_label = widgets.muted_label("")
        self.pause_label.setWordWrap(True)
        self.save_label = widgets.muted_label("")
        footer.addWidget(self.pause_label)
        footer.addStretch(1)
        footer.addWidget(self.save_label)
        right_layout.addLayout(footer)
        self.splitter.addWidget(right)
        # The table takes its share of extra space so long sentences stay readable next to the editor.
        self.splitter.setStretchFactor(0, 4)
        self.splitter.setStretchFactor(1, 6)
        self.splitter.setSizes([390, 590])

    # --- project and selection ----------------------------------------------------------------------

    def set_project(self, project: Project | None):
        self.model.set_project(project)
        self.empty_label.setVisible(project is None or not project.segments)
        self.project_speed.set_value(effective_speed(project) if project else 1)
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
            previous = project.segments[index - 1].end if index else 0
            leading = format_timestamp(max(0, part.start - previous))
            trailing = format_timestamp(max(0, segment_deadline(project, index) - part.end))
            before = f" · Trước: {leading}" if part.start > previous else ""
            self.pause_label.setText(f"Khoảng lặng sau: {trailing}{before}")
            self.pause_label.setToolTip(f"Khoảng lặng trước: {leading}\nKhoảng lặng sau: {trailing}")
        else:
            self.pause_label.clear()
            self.pause_label.setToolTip("")
        for widget, text in (
            (self.original, part.original if part else ""),
            (self.editor, (part.vietnamese or "") if part else ""),
        ):
            with QSignalBlocker(widget):
                widget.setPlainText(text)

    def set_part_speed(self, project, part, timing=None):
        preferred = effective_speed(project, part) if project and part else 1
        manual = part is not None and part.speech_speed is not None
        self.part_speed.set_value(timing.speed if timing else preferred)
        detail = "Tự động theo timeline"
        if manual:
            detail = f"Đặt tay {format_speed(preferred)}"
        if timing is not None:
            label = "Ước tính" if timing.estimated else "Khớp timeline"
            detail += " · Chưa khớp" if timing.error else f" · {label} {format_speed(timing.speed)}"
        self.speed_hint.setText(detail if part is not None else "")
        self.speed_hint.setToolTip(timing.error if timing else "")
        self.auto_speed_button.setEnabled(manual and not self.state.busy)

    # --- editor -----------------------------------------------------------------------------------------

    def editor_text(self):
        return self.editor.toPlainText()

    def _text_changed(self):
        self.text_edited.emit(self.editor_text())

    def set_project_speed(self, speed):
        self.project_speed.set_value(speed)

    def set_save_status(self, text):
        self.save_label.setText(text)

    # --- layout and state ---------------------------------------------------------------------------

    def resizeEvent(self, event):
        super().resizeEvent(event)
        orientation = Qt.Vertical if self.width() < 580 else Qt.Horizontal
        if self.splitter.orientation() != orientation:
            self.splitter.setOrientation(orientation)
            self.splitter.setSizes([200, 330] if orientation == Qt.Vertical else [390, 590])

    def apply_state(self, state: UiState):
        super().apply_state(state)
        selected = state.selected_part is not None
        self.table.setEnabled(not state.busy)
        self.editor.setReadOnly(not selected or state.busy)
        self.project_speed.setEnabled(state.project is not None and state.dubbing_enabled and not state.busy)
        self.part_speed.setEnabled(selected and state.dubbing_enabled and not state.busy)
        self.auto_speed_button.setEnabled(
            selected and state.dubbing_enabled and state.selected_part.speech_speed is not None and not state.busy
        )
        for widget in (
            self.project_speed,
            self.part_speed,
            self.auto_speed_button,
            self.speed_hint,
            self.speaker_button,
        ):
            widget.setVisible(state.dubbing_enabled)
        self.voice.apply_state(state)
        self.play_button.setEnabled(selected and not state.busy)
        self.skip_button.setEnabled(selected and not state.busy)

    def set_part_context(self, text):
        self.part_context.setText(text)
        self.part_context.setVisible(bool(text))

    def set_timeline_actions(self, can_undo):
        state = self.state
        selected = state.selected_part is not None and not state.busy
        self.timeline_button.setEnabled(selected or (can_undo and not state.busy))
        self.timeline_actions["time"].setEnabled(selected)
        self.timeline_actions["split"].setEnabled(selected)
        self.timeline_actions["merge"].setEnabled(selected and state.selected + 1 < len(state.parts))
        self.undo_timeline_action.setEnabled(can_undo and not state.busy)
        available = bool(state.parts) and not state.busy
        self.subtitle_button.setEnabled(available)
        self.import_srt_action.setEnabled(available)
        self.ocr_action.setEnabled(available)
        self.speaker_button.setEnabled(available and state.dubbing_enabled)
        self.assign_speaker_action.setEnabled(selected and state.dubbing_enabled)
        self.group_action.setEnabled(
            available and state.dubbing_enabled and any(not part.speaker_id for part in state.parts)
        )
        part = state.selected_part
        self.review_mark_action.setEnabled(selected and part.vietnamese is not None)
        self.review_mark_action.setText("Đánh dấu chưa duyệt" if part and part.reviewed else "Đánh dấu đã duyệt")
        self.export_srt_action.setEnabled(available and any((part.vietnamese or "").strip() for part in state.parts))
