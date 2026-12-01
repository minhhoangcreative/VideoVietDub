"""Read the latest failure and local diagnostic logs."""

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QHBoxLayout, QPlainTextEdit, QVBoxLayout

from videovietdub.runtime import data_dir
from videovietdub.ui import widgets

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
            return stream.read(TAIL_BYTES).decode("utf-8", errors="replace")
    except FileNotFoundError:
        return "Chưa có nhật ký cho mục này."
    except OSError as error:
        return f"Không đọc được nhật ký.\n{error}"


class LogDialog(QDialog):
    def __init__(self, last_error="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Nhật ký và chi tiết lỗi")
        self.last_error = last_error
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
            self.path_label.clear()
            self.text.setPlainText(self.last_error or "Chưa ghi nhận lỗi trong phiên này.")
            return
        path = data_dir() / source
        self.path_label.setText(str(path))
        self.text.setPlainText(log_tail(path) or "Nhật ký chưa có nội dung.")
        self.text.moveCursor(QTextCursor.End)
