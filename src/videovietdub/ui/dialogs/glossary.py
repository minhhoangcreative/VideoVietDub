"""Edit the dictionary and review its proposed changes before applying them."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from videovietdub.core.glossary import apply_terms, missing_terms, validate_glossary
from videovietdub.core.models import GlossaryEntry
from videovietdub.runtime import PipelineError, format_timestamp
from videovietdub.ui import widgets
from videovietdub.ui.workspace import WorkspaceDialog


class GlossaryPreview(WorkspaceDialog):
    def __init__(self, rows, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Xem trước thay đổi thuật ngữ")
        layout = QVBoxLayout(self)
        self.rows = rows
        self.table = QTableWidget(len(rows), 4)
        self.table.setHorizontalHeaderLabels(("Dùng", "Mốc", "Đang dùng", "Đề xuất hoặc cần rà"))
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for col in (0, 1):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeToContents)
        for col in (2, 3):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.Stretch)
        for row, (_, part, candidate, missing) in enumerate(rows):
            changed = candidate != part.vietnamese
            use = QTableWidgetItem()
            flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
            use.setFlags(flags | Qt.ItemIsUserCheckable if changed else flags)
            use.setCheckState(Qt.Checked if changed else Qt.Unchecked)
            self.table.setItem(row, 0, use)
            detail = candidate
            if missing:
                detail += (" · " if detail else "") + "Cần rà: " + ", ".join(missing)
            for col, value in enumerate((format_timestamp(part.start), part.vietnamese, detail), 1):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(row, col, item)
        layout.addWidget(self.table)
        buttons = QDialogButtonBox()
        buttons.addButton("Quay lại", QDialogButtonBox.RejectRole)
        apply = buttons.addButton("Áp dụng dòng đã chọn", QDialogButtonBox.AcceptRole)
        apply.setEnabled(bool(self.changes()))
        self.table.itemChanged.connect(lambda _: apply.setEnabled(bool(self.changes())))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        available = self.screen().availableGeometry()
        self.resize(min(900, available.width() - 32), min(440, available.height() - 48))

    def changes(self):
        return {
            index: candidate
            for row, (index, part, candidate, _) in enumerate(self.rows)
            if candidate != part.vietnamese and self.table.item(row, 0).checkState() == Qt.Checked
        }


class GlossaryDialog(WorkspaceDialog):
    def __init__(self, project, selected, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Thuật ngữ dự án")
        self.project = project
        self.selected = selected
        self.changes = {}
        layout = QVBoxLayout(self)
        hint = widgets.muted_label("Cách viết dùng trong bản dịch và SRT. Cách đọc chỉ dùng khi tạo tiếng Việt.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.rules = QTableWidget(0, 3)
        self.rules.setHorizontalHeaderLabels(("Từ gốc", "Cách viết tiếng Việt", "Cách đọc (tùy chọn)"))
        self.rules.verticalHeader().hide()
        self.rules.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for entry in project.glossary:
            self._add((entry.source, entry.vietnamese, entry.pronunciation))
        if not project.glossary:
            self._add()
        layout.addWidget(self.rules, 1)

        actions = QHBoxLayout()
        add = widgets.button("Thêm dòng", "plus", kind="compact")
        remove = widgets.button("Bỏ dòng", "trash-2", kind="compact")
        add.clicked.connect(lambda: self._add())
        remove.clicked.connect(self._remove)
        actions.addWidget(add)
        actions.addWidget(remove)
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addWidget(widgets.field_label("Cách xưng hô cho lần dịch bằng TranslateGemma"))
        self.address = widgets.make_line_edit("Ví dụ: người dẫn xưng tôi và gọi người xem là bạn")
        self.address.setProperty("leadingIcon", False)
        self.address.setText(project.address_style)
        layout.addWidget(self.address)

        self.scope = QComboBox()
        self.scope.addItems(("Đoạn đang chọn", "Khoảng đoạn", "Các đoạn chưa duyệt"))
        self.scope.setCurrentIndex(0 if selected is not None else 2)
        layout.addWidget(self.scope)
        self.range = QWidget()
        range_layout = QHBoxLayout(self.range)
        range_layout.setContentsMargins(0, 0, 0, 0)
        self.start, self.end = QSpinBox(), QSpinBox()
        for label, spin in (("Từ đoạn", self.start), ("Đến đoạn", self.end)):
            spin.setRange(1, max(1, len(project.segments)))
            spin.setValue((selected or 0) + 1)
            range_layout.addWidget(widgets.field_label(label))
            range_layout.addWidget(spin, 1)
        self.range.hide()
        self.scope.currentIndexChanged.connect(lambda index: self.range.setVisible(index == 1))
        layout.addWidget(self.range)
        self.error = widgets.muted_label("")
        self.error.setObjectName("Error")
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        buttons = QDialogButtonBox()
        buttons.addButton("Hủy", QDialogButtonBox.RejectRole)
        preview = buttons.addButton("Xem thay đổi…", QDialogButtonBox.ActionRole)
        preview.clicked.connect(self.preview)
        preview.setEnabled(bool(project.segments))
        buttons.addButton("Lưu từ điển", QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        available = self.screen().availableGeometry()
        self.resize(min(820, available.width() - 32), min(570, available.height() - 48))

    def _add(self, values=("", "", "")):
        row = self.rules.rowCount()
        self.rules.insertRow(row)
        for column, value in enumerate(values):
            self.rules.setItem(row, column, QTableWidgetItem(value))

    def _remove(self):
        row = self.rules.currentRow()
        if row >= 0:
            self.rules.removeRow(row)

    def _read(self):
        entries = []
        for row in range(self.rules.rowCount()):
            values = [self.rules.item(row, column).text().strip() for column in range(3)]
            if any(values):
                entries.append(GlossaryEntry(*values))
        try:
            validate_glossary(entries)
        except PipelineError as error:
            self.error.setText(str(error))
            self.error.show()
            return False
        self.entries, self.address_style = entries, self.address.text().strip()
        self.error.hide()
        return True

    def accept(self):
        if self._read():
            super().accept()

    def preview(self):
        if not self._read():
            return
        mode = self.scope.currentIndex()
        if mode == 0:
            indexes = () if self.selected is None else (self.selected,)
        elif mode == 1:
            if self.start.value() > self.end.value():
                self.error.setText("Đoạn bắt đầu phải đứng trước hoặc bằng đoạn kết thúc.")
                self.error.show()
                return
            indexes = range(self.start.value() - 1, self.end.value())
        else:
            indexes = (index for index, part in enumerate(self.project.segments) if not part.reviewed)
        rows = []
        for index in indexes:
            part = self.project.segments[index]
            if not (part.vietnamese or "").strip():
                continue
            candidate = apply_terms(self.entries, part.original, part.vietnamese)
            missing = missing_terms(self.entries, part.original, candidate)
            if missing or candidate != part.vietnamese:
                rows.append((index, part, candidate, missing))
        if not rows:
            self.error.setText("Không tìm thấy chữ cần thay hoặc thuật ngữ cần rà trong phạm vi đã chọn.")
            self.error.show()
            return
        dialog = GlossaryPreview(rows, self)
        if dialog.exec() == QDialog.Accepted:
            self.changes = dialog.changes()
            super().accept()
        dialog.deleteLater()
