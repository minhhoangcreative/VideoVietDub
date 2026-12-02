"""Read and clear the latest failure and local diagnostic logs."""

from PySide6.QtCore import Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QComboBox, QHBoxLayout, QPlainTextEdit, QVBoxLayout

from videovietdub.runtime import PipelineError, data_dir
from videovietdub.runtime.logging_setup import clear_log_file
from videovietdub.ui import prompts, widgets
from videovietdub.ui.workspace import WorkspaceDialog

SOURCES = {
    "Lỗi gần nhất": None,
    "Ứng dụng": "app.log",
    "VieNeu": "vieneu.log",
    "Ollama": "ollama.log",
    "Lỗi Python": "stderr.log",
}
TAIL_BYTES = 256 * 1024


def log_tail(path):
    try:
        with path.open("rb") as stream:
            length = stream.seek(0, 2)
            stream.seek(max(0, length - TAIL_BYTES))
            if length > TAIL_BYTES:
                stream.readline()
            return stream.read(TAIL_BYTES).replace(b"\0", b"").decode("utf-8", errors="replace")
    except FileNotFoundError:
        return "Chưa có nhật ký cho mục này."
    except OSError as error:
        return f"Không đọc được nhật ký.\n{error}"


class LogDialog(WorkspaceDialog):
    latest_error_cleared = Signal(str)

    def __init__(self, last_error="", parent=None, *, can_clear_error=True):
        super().__init__(parent)
        self.setWindowTitle("Nhật ký và chi tiết lỗi")
        self.last_error = last_error
        self.can_clear_error = can_clear_error
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.source = QComboBox()
        self.source.addItems(SOURCES)
        self.source.setCurrentText("Lỗi gần nhất" if last_error else "Ứng dụng")
        top.addWidget(self.source, 1)
        refresh = widgets.button("Làm mới", "refresh-cw")
        top.addWidget(refresh)
        layout.addLayout(top)
        self.path_label = widgets.muted_label("")
        self.path_label.setWordWrap(True)
        layout.addWidget(self.path_label)
        self.text = QPlainTextEdit(readOnly=True)
        layout.addWidget(self.text, 1)
        buttons = QHBoxLayout()
        self.clear_button = widgets.button("Xóa log đang xem", "trash-2")
        self.clear_button.clicked.connect(self.clear_current)
        buttons.addWidget(self.clear_button)
        buttons.addStretch(1)
        copy = widgets.button("Sao chép")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.text.toPlainText()))
        close = widgets.button("Đóng")
        close.clicked.connect(self.accept)
        buttons.addWidget(copy)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.source.currentTextChanged.connect(self.refresh)
        refresh.clicked.connect(self.refresh)
        self.refresh()
        available = self.screen().availableGeometry()
        self.resize(min(820, available.width() - 32), min(480, available.height() - 48))

    def refresh(self):
        source = SOURCES[self.source.currentText()]
        if source is None:
            self.clear_button.setEnabled(bool(self.last_error) and self.can_clear_error)
            self.path_label.clear()
            self.text.setPlainText(self.last_error or "Chưa ghi nhận lỗi trong phiên này.")
            return
        path = data_dir() / source
        self.clear_button.setEnabled(path.is_file())
        self.path_label.setText(str(path))
        self.text.setPlainText(log_tail(path) or "Nhật ký chưa có nội dung.")
        self.text.moveCursor(QTextCursor.End)

    def clear_current(self):
        label = self.source.currentText()
        source = SOURCES[label]
        if source is None and (not self.can_clear_error or not self.last_error):
            return
        if not prompts.ask_ok_cancel(
            self, f"Xóa nội dung trong mục «{label}»? Thao tác này không thể hoàn tác.", title="Xóa nhật ký"
        ):
            return
        if source is None:
            previous, self.last_error = self.last_error, ""
            self.latest_error_cleared.emit(previous)
        else:
            try:
                clear_log_file(data_dir() / source)
            except (OSError, PipelineError) as error:
                prompts.error(self, f"Không xóa được nhật ký.\n{error}")
                return
        self.refresh()
