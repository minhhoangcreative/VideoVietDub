"""Project speaker roster, voice overrides and review of automatic group suggestions."""

from dataclasses import replace
from uuid import uuid4

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from videovietdub.core.models import Speaker
from videovietdub.runtime import format_timestamp
from videovietdub.tts import PROVIDERS
from videovietdub.ui import widgets
from videovietdub.ui.workspace import WorkspaceDialog


class VoicePicker(QWidget):
    load_requested = Signal(str)

    def __init__(self, catalog, inherits, parent=None):
        super().__init__(parent)
        self.catalog = catalog
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.provider = QComboBox()
        self.voice = QComboBox()
        self.provider.setAccessibleName("Bộ tạo giọng")
        self.voice.setAccessibleName("Giọng đọc")
        for combo in (self.provider, self.voice):
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(12)
        self.provider.addItem(inherits, "")
        for key, engine in PROVIDERS.items():
            self.provider.addItem(engine.label, key)
        self.load = widgets.button("Nạp giọng", "refresh-cw", kind="compact")
        self.provider.currentIndexChanged.connect(lambda _: self.set_voice_list())
        self.load.clicked.connect(lambda: self.load_requested.emit(self.provider.currentData()))
        layout.addWidget(self.provider, 1)
        layout.addWidget(self.voice, 1)
        layout.addWidget(self.load)
        self.set_voice_list()

    def set_voice_list(self, current=""):
        key = self.provider.currentData()
        self.voice.clear()
        for voice in self.catalog.get(key, ()):
            self.voice.addItem(voice.name, voice.id)
        if current and self.voice.findData(current) < 0:
            self.voice.addItem(current, current)
        if current:
            self.voice.setCurrentIndex(self.voice.findData(current))
        self.voice.setEnabled(bool(key) and self.voice.count() > 0)
        self.load.setVisible(bool(key) and key not in self.catalog)

    def set_choice(self, provider, voice):
        with QSignalBlocker(self.provider):
            self.provider.setCurrentIndex(max(0, self.provider.findData(provider)))
        self.set_voice_list(voice)

    def refresh(self):
        self.set_voice_list(self.voice.currentData() or "")

    def choice(self):
        key = self.provider.currentData() or ""
        return key, (self.voice.currentData() or "") if key else ""


class SpeakerDialog(WorkspaceDialog):
    load_requested = Signal(str)
    cancel_requested = Signal()

    def __init__(self, project, part, catalog, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Người nói và giọng đoạn")
        self.setModal(True)
        self.speakers = dict(project.speakers)
        self.catalog = dict(catalog)
        self._active = ""
        self._busy = False
        layout = QVBoxLayout(self)
        self.form = QWidget()
        form = QVBoxLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        hint = widgets.muted_label(f"Đoạn đang chỉnh tại {format_timestamp(part.start)}")
        form.addWidget(hint)

        row = QHBoxLayout()
        self.people = QComboBox()
        self.people.setAccessibleName("Người nói của đoạn")
        self.people.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.people.setMinimumContentsLength(16)
        add = widgets.button("Thêm người", "plus", kind="compact")
        add.clicked.connect(self.add_speaker)
        row.addWidget(self.people, 1)
        row.addWidget(add)
        form.addLayout(row)

        self.person = QGroupBox("Giọng mặc định của người nói")
        fields = QFormLayout(self.person)
        self.name = widgets.make_line_edit()
        self.name.setProperty("leadingIcon", False)
        self.name.setAccessibleName("Tên người nói")
        self.person_voice = VoicePicker(self.catalog, "Theo dự án")
        fields.addRow("Tên", self.name)
        fields.addRow(self.person_voice)
        form.addWidget(self.person)
        group = QGroupBox("Giọng riêng của đoạn")
        options = QVBoxLayout(group)
        self.part_voice = VoicePicker(self.catalog, "Theo người nói / dự án")
        self.part_voice.set_choice(part.voice_provider or project.provider_key if part.voice else "", part.voice)
        options.addWidget(self.part_voice)
        form.addWidget(group)
        layout.addWidget(self.form)
        self.person_voice.load_requested.connect(self.load_requested)
        self.part_voice.load_requested.connect(self.load_requested)
        self.people.currentIndexChanged.connect(self.select_speaker)
        self.refresh_people(part.speaker_id)
        self.error = widgets.muted_label("")
        self.error.setObjectName("Error")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QDialogButtonBox()
        self.close_button = buttons.addButton("Hủy", QDialogButtonBox.RejectRole)
        self.save_button = buttons.addButton("Lưu và gán", QDialogButtonBox.AcceptRole)
        self.cancel_task = buttons.addButton("Hủy tác vụ", QDialogButtonBox.ActionRole)
        self.cancel_task.hide()
        self.cancel_task.clicked.connect(self.cancel_requested)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(min(690, self.screen().availableGeometry().width() - 32), 340)

    def refresh_people(self, selected):
        with QSignalBlocker(self.people):
            self.people.clear()
            self.people.addItem("Chưa gán người nói", "")
            for key, speaker in self.speakers.items():
                self.people.addItem(speaker.name, key)
            self.people.setCurrentIndex(max(0, self.people.findData(selected)))
        self.select_speaker(self.people.currentIndex())

    def _save_fields(self):
        if self._active:
            key, voice = self.person_voice.choice()
            current = self.speakers[self._active]
            current = replace(current, name=self.name.text().strip(), provider=key, voice=voice)
            self.speakers[self._active] = current
            row = self.people.findData(self._active)
            if row >= 0:
                self.people.setItemText(row, current.name or "(Chưa có tên)")

    def select_speaker(self, _index):
        self._save_fields()
        self._active = self.people.currentData() or ""
        selected = self.speakers.get(self._active)
        self.person.setEnabled(selected is not None)
        self.name.setText(selected.name if selected else "")
        self.person_voice.set_choice(selected.provider if selected else "", selected.voice if selected else "")

    def add_speaker(self):
        self._save_fields()
        taken = {speaker.name.casefold() for speaker in self.speakers.values()}
        counter = 1
        while f"người nói {counter}" in taken:
            counter += 1
        speaker = Speaker(uuid4().hex, f"Người nói {counter}")
        self.speakers[speaker.id] = speaker
        self.refresh_people(speaker.id)
        self.name.setFocus()
        self.name.selectAll()

    def set_catalog(self, key, voices):
        self.catalog[key] = voices
        self.person_voice.refresh()
        self.part_voice.refresh()

    def set_busy(self, busy):
        self._busy = busy
        self.form.setEnabled(not busy)
        self.close_button.setEnabled(not busy)
        self.save_button.setEnabled(not busy)
        self.cancel_task.setVisible(busy)

    def reject(self):
        if not self._busy:
            super().reject()

    def accept(self):
        if self._busy:
            return
        self._save_fields()
        names = [speaker.name.casefold() for speaker in self.speakers.values()]
        provider, voice = self.part_voice.choice()
        if not all(names) or len(set(names)) != len(names):
            self.error.setText("Mỗi người nói cần một tên riêng.")
            return
        if (provider and not voice) or any(
            speaker.provider and not speaker.voice for speaker in self.speakers.values()
        ):
            self.error.setText("Chọn giọng đọc cho bộ tạo giọng đã chọn.")
            return
        self.speaker_id = self.people.currentData() or ""
        self.voice_provider, self.voice = provider, voice
        super().accept()


class SpeakerGroupsDialog(WorkspaceDialog):
    def __init__(self, project, groups, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Duyệt nhóm người nói · Thử nghiệm")
        self.groups = groups
        layout = QVBoxLayout(self)
        left = sum(not part.speaker_id for part in project.segments) - sum(map(len, groups))
        text = (
            "Bỏ dấu chọn ở nhóm không muốn gán. Sửa tên nhóm hoặc dùng cùng tên để gộp nhóm. "
            f"{left} đoạn chưa đủ rõ sẽ giữ nguyên."
        )
        hint = widgets.muted_label(text)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.table = QTableWidget(len(groups), 4)
        self.table.setHorizontalHeaderLabels(("Dùng", "Tên người nói", "Số đoạn", "Đoạn đầu"))
        self.table.verticalHeader().hide()
        for col in range(4):
            mode = QHeaderView.Stretch if col == 1 else QHeaderView.ResizeToContents
            self.table.horizontalHeader().setSectionResizeMode(col, mode)
        names = {item.name.casefold() for item in project.speakers.values()}
        number = 1
        for row, indices in enumerate(groups):
            first = project.segments[indices[0]]
            use = QTableWidgetItem()
            flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
            use.setFlags(flags | Qt.ItemIsUserCheckable)
            use.setCheckState(Qt.Checked)
            self.table.setItem(row, 0, use)
            while f"người nói {number}" in names:
                number += 1
            self.table.setItem(row, 1, QTableWidgetItem(f"Người nói {number}"))
            number += 1
            for col, value in ((2, str(len(indices))), (3, format_timestamp(first.start))):
                display = QTableWidgetItem(value)
                display.setFlags(flags)
                if col == 3:
                    display.setToolTip(first.original)
                self.table.setItem(row, col, display)
        layout.addWidget(self.table, 1)
        self.error = widgets.muted_label("")
        self.error.setObjectName("Error")
        layout.addWidget(self.error)
        buttons = QDialogButtonBox()
        buttons.addButton("Hủy", QDialogButtonBox.RejectRole)
        buttons.addButton("Áp dụng nhóm đã chọn", QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        available = self.screen().availableGeometry()
        self.resize(min(700, available.width() - 32), min(460, available.height() - 48))

    def accept(self):
        self.assignments = []
        for row, indices in enumerate(self.groups):
            if self.table.item(row, 0).checkState() == Qt.Checked:
                label = self.table.item(row, 1).text().strip()
                if not label:
                    self.error.setText("Hãy đặt tên cho các nhóm đã chọn.")
                    return
                self.assignments.append((label, indices))
        if not self.assignments:
            self.error.setText("Chọn ít nhất một nhóm để áp dụng.")
            return
        super().accept()
