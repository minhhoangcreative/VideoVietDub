"""Dialogs for changing source time ranges without losing approved text."""

from dataclasses import replace

from PySide6.QtWidgets import QDialogButtonBox, QFormLayout, QFrame, QScrollArea, QVBoxLayout, QWidget

from videovietdub.core.segment_edit import (
    divided_text,
    format_edit_time,
    merge_segments,
    parse_edit_time,
    split_segment,
    validate_segment_edit,
)
from videovietdub.runtime.errors import PipelineError
from videovietdub.ui import widgets
from videovietdub.ui.pages.base import make_textbox
from videovietdub.ui.workspace import WorkspaceDialog

TITLES = {"time": "Chỉnh mốc đoạn", "split": "Tách đoạn", "merge": "Gộp với đoạn sau"}


class SegmentEditDialog(WorkspaceDialog):
    def __init__(self, project, index, operation, parent=None):
        super().__init__(parent)
        self.project, self.index, self.operation = project, index, operation
        self.first = project.segments[index]
        self.second = project.segments[index + 1] if operation == "merge" else None
        self.replacement = ()
        self.setWindowTitle(TITLES[operation])
        self.setModal(True)
        layout = QVBoxLayout(self)
        summary = widgets.muted_label(self._span())
        summary.setWordWrap(True)
        layout.addWidget(summary)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        body = QWidget()
        self.fields = QFormLayout(body)
        self.fields.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        self.originals = []
        self.translations = []
        if operation == "time":
            self.start = self._time_field("Bắt đầu", self.first.start)
            self.end = self._time_field("Kết thúc", self.first.end)
            current = make_textbox(read_only=True, lines=3)
            current.setPlainText(self.first.vietnamese or self.first.original)
            self.fields.addRow("Nội dung", current)
        elif operation == "split":
            self.split = self._time_field("Tách tại", (self.first.start + self.first.end) / 2)
            left, right = divided_text(self.first.original)
            translated_left, translated_right = divided_text(self.first.vietnamese)
            self._texts("Đoạn 1", left, translated_left)
            self._texts("Đoạn 2", right, translated_right)
        else:
            original = "\n".join(part.original for part in (self.first, self.second) if part.original)
            vietnamese = "\n".join(part.vietnamese for part in (self.first, self.second) if part.vietnamese)
            first_voice = (self.first.speaker_id, self.first.voice_provider, self.first.voice)
            next_voice = (self.second.speaker_id, self.second.voice_provider, self.second.voice)
            if first_voice != next_voice:
                note = widgets.muted_label("Đoạn gộp dùng người nói và giọng của đoạn đầu.")
                note.setWordWrap(True)
                self.fields.addRow(note)
            if (self.first.vietnamese is None) != (self.second.vietnamese is None):
                tip = widgets.muted_label("Một đoạn còn thiếu lời Việt. Hãy kiểm tra cả hai câu trước khi lưu.")
                tip.setWordWrap(True)
                self.fields.addRow(tip)
            self._texts("Đoạn gộp", original, vietnamese)

        self.error = widgets.muted_label("")
        self.error.setObjectName("Error")
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        buttons = QDialogButtonBox()
        buttons.addButton("Hủy", QDialogButtonBox.RejectRole)
        buttons.addButton("Lưu đoạn", QDialogButtonBox.AcceptRole)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
        available = self.screen().availableGeometry()
        self.resize(min(680, available.width() - 32), min(540, available.height() - 48))

    def _span(self):
        first = f"{format_edit_time(self.first.start)} → {format_edit_time(self.first.end)}"
        if self.second is None:
            return first
        second = f"{format_edit_time(self.second.start)} → {format_edit_time(self.second.end)}"
        combined_end = max(self.first.end, self.second.end)
        combined = f"{format_edit_time(self.first.start)} → {format_edit_time(combined_end)}"
        return f"{first} và {second}\nSau khi gộp {combined}"

    def _time_field(self, label, value):
        entry = widgets.make_line_edit()
        entry.setProperty("leadingIcon", False)
        entry.setText(format_edit_time(value))
        entry.setAccessibleName(label)
        self.fields.addRow(label, entry)
        return entry

    def _texts(self, title, original, vietnamese):
        self.fields.addRow(widgets.activity_label(title))
        for label, text, collection in (
            ("Lời gốc", original, self.originals),
            ("Lời Việt", vietnamese, self.translations),
        ):
            field = make_textbox(lines=2)
            field.setPlainText(text or "")
            field.setAccessibleName(f"{title} {label}")
            self.fields.addRow(label, field)
            collection.append(field)

    def _value(self, widget, previous):
        text = widget.text().strip()
        return previous if text == format_edit_time(previous) else parse_edit_time(text)

    def accept(self):
        try:
            self.replaced_count, self.replacement = self._draft()
            validate_segment_edit(self.project, self.index, self.replaced_count, self.replacement)
        except PipelineError as error:
            self.error.setText(str(error))
            self.error.show()
        else:
            super().accept()

    def _draft(self):
        first = self.first
        if self.operation == "time":
            start = self._value(self.start, first.start)
            end = self._value(self.end, first.end)
            return 1, (replace(first, start=start, end=end),)

        originals = [field.toPlainText().strip() for field in self.originals]
        translated = [field.toPlainText().strip() for field in self.translations]
        if self.operation == "split":
            if first.original.strip() and not all(originals):
                raise PipelineError("Hãy điền lời gốc cho cả hai đoạn sau khi tách.")
            if first.vietnamese is None:
                translated = [text or None for text in translated]
            if first.vietnamese and not all(translated):
                raise PipelineError("Hãy chia lời Việt hiện có cho cả hai đoạn.")
            return 1, split_segment(first, parse_edit_time(self.split.text()), originals, translated)

        if (first.original or self.second.original) and not originals[0]:
            raise PipelineError("Hãy giữ lời gốc của đoạn gộp.")
        if (first.vietnamese or self.second.vietnamese) and not translated[0]:
            raise PipelineError("Hãy giữ hoặc sửa lời Việt của đoạn gộp.")
        pending = first.vietnamese is None or self.second.vietnamese is None
        text = translated[0] if translated[0] or not pending else None
        return 2, (merge_segments(first, self.second, originals[0], text),)
