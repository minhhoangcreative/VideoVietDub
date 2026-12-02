"""Every message box and file dialog. Tests monkeypatch this module instead of clicking dialogs."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from videovietdub.ui import theme
from videovietdub.ui.workspace import main_workspace

APP_TITLE = "Lồng tiếng Việt"


def _offscreen():
    return QGuiApplication.platformName() == "offscreen"


def info(parent: QWidget, text, title=APP_TITLE):
    window = main_workspace(parent)
    if window is None:
        QMessageBox.information(parent, title, text)
    else:
        window.notice.notify(title, text)


def warning(parent: QWidget, text, title=APP_TITLE):
    window = main_workspace(parent)
    if window is None:
        QMessageBox.warning(parent, title, text)
    else:
        window.notice.notify("Cần kiểm tra" if title == APP_TITLE else title, text, color=theme.WARNING)


def error(parent: QWidget, text, title=APP_TITLE):
    window = main_workspace(parent)
    if window is None:
        QMessageBox.critical(parent, title, text)
    else:
        window.notice.notify("Lỗi" if title == APP_TITLE else title, text, color=theme.ERROR)


def ask_ok_cancel(parent: QWidget, text, title=APP_TITLE) -> bool:
    if (window := main_workspace(parent)) is not None:
        return bool(window.ask_in_window(title, text, (("Tiếp tục", True), ("Hủy", False))))
    return (
        QMessageBox.question(parent, title, text, QMessageBox.Ok | QMessageBox.Cancel, QMessageBox.Ok) == QMessageBox.Ok
    )


def ask_yes_no_cancel(parent: QWidget, text, title=APP_TITLE) -> bool | None:
    """True for Yes, False for No, None for Cancel."""
    if (window := main_workspace(parent)) is not None:
        return window.ask_in_window(title, text, (("Có", True), ("Không", False), ("Hủy", None)))
    choice = QMessageBox.question(
        parent, title, text, QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes
    )
    return {QMessageBox.Yes: True, QMessageBox.No: False}.get(choice)


def ask_text(parent: QWidget, title, text, default="") -> str:
    """A single-line input dialog; returns "" when cancelled."""
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QInputDialog, QLabel, QLineEdit, QVBoxLayout

    if main_workspace(parent) is None:
        value, accepted = QInputDialog.getText(parent, title, text, text=default)
        return value if accepted else ""
    from videovietdub.ui.workspace import WorkspaceDialog

    editor = WorkspaceDialog(parent)
    editor.setWindowTitle(title)
    layout = QVBoxLayout(editor)
    label = QLabel(text)
    field = QLineEdit(default)
    label.setBuddy(field)
    layout.addWidget(label)
    layout.addWidget(field)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText("Lưu")
    buttons.button(QDialogButtonBox.Cancel).setText("Hủy")
    buttons.accepted.connect(editor.accept)
    buttons.rejected.connect(editor.reject)
    layout.addWidget(buttons)
    layout.addStretch(1)
    field.returnPressed.connect(editor.accept)
    field.selectAll()
    field.setFocus()
    return field.text() if editor.exec() == QDialog.Accepted else ""


def choose_video(parent: QWidget) -> str:
    options = QFileDialog.Options() if not _offscreen() else QFileDialog.DontUseNativeDialog
    path, _ = QFileDialog.getOpenFileName(
        parent,
        "Chọn video gốc",
        "",
        "Video (*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.ts *.wmv);;Tất cả tệp (*.*)",
        options=options,
    )
    return path


def choose_folder(parent: QWidget, current: Path, title: str) -> str:
    options = QFileDialog.Options() if not _offscreen() else QFileDialog.DontUseNativeDialog
    start = current if current.is_dir() else current.parent
    return QFileDialog.getExistingDirectory(parent, title, str(start), options=options)


def choose_srt(parent: QWidget, initial: Path, *, save=False) -> str:
    options = QFileDialog.Options() if not _offscreen() else QFileDialog.DontUseNativeDialog
    filters = "Phụ đề SubRip (*.srt)"
    if not save:
        path, _ = QFileDialog.getOpenFileName(parent, "Chọn tệp SRT bản nháp", str(initial), filters, options=options)
        return path
    dialog = QFileDialog(parent, "Xuất SRT để sửa", str(initial.parent), filters)
    dialog.setOptions(options)
    dialog.setAcceptMode(QFileDialog.AcceptSave)
    dialog.setDefaultSuffix("srt")
    dialog.selectFile(initial.name)
    return dialog.selectedFiles()[0] if dialog.exec() else ""


def choose_audio(parent: QWidget, current: Path) -> str:
    options = QFileDialog.Options() if not _offscreen() else QFileDialog.DontUseNativeDialog
    path, _ = QFileDialog.getOpenFileName(
        parent,
        "Chọn tệp âm thanh nền",
        str(current),
        "Âm thanh (*.mp3 *.wav *.flac *.m4a *.aac *.ogg *.opus *.wma);;Tất cả tệp (*.*)",
        options=options,
    )
    return path
