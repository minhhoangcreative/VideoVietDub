"""Tools and messages hosted inside the main window."""

from PySide6.QtCore import QEventLoop, QRect, Qt, Signal
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QStackedWidget, QVBoxLayout

from videovietdub.ui import theme, widgets


def main_workspace(widget):
    while widget is not None:
        if hasattr(widget, "tools") and hasattr(widget, "notice"):
            return widget
        widget = widget.parentWidget()
    return None


class WorkspaceDialog(QDialog):
    """Use the in-app workspace when attached to the studio, and a normal dialog otherwise."""

    def open(self):
        window = main_workspace(self.parentWidget())
        if window is None:
            super().open()
        else:
            window.tools.push(self)

    def exec(self):
        window = main_workspace(self.parentWidget())
        if window is None:
            return super().exec()
        loop = QEventLoop()
        self.finished.connect(loop.quit)
        window.tools.push(self)
        if any(item is self for item, _ in window.tools.panels):
            loop.exec()
        return self.result()


class ToolWorkspace(QFrame):
    changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.panels = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(theme.SPACING["sm"])
        header = QHBoxLayout()
        self.back = widgets.button("Quay lại", "chevron-left", kind="compact")
        self.back.clicked.connect(self.go_back)
        self.title = widgets.section_title("")
        header.addWidget(self.back)
        header.addWidget(self.title, 1)
        layout.addLayout(header)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)

    def push(self, dialog):
        if any(item is dialog for item, _ in self.panels):
            return
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        dialog.setModal(False)
        dialog.setParent(scroll, Qt.Widget)
        scroll.setWidget(dialog)
        self.stack.addWidget(scroll)
        self.panels.append((dialog, scroll))
        self.stack.setCurrentWidget(scroll)
        self.title.setText(dialog.windowTitle())
        dialog.finished.connect(lambda _result: self.remove(dialog, scroll))
        self.changed.emit(True)
        dialog.show()

    def remove(self, dialog, scroll):
        self.panels.remove((dialog, scroll))
        self.stack.removeWidget(scroll)
        if self.panels:
            current, previous = self.panels[-1]
            self.stack.setCurrentWidget(previous)
            self.title.setText(current.windowTitle())
        self.changed.emit(bool(self.panels))
        scroll.takeWidget()
        dialog.deleteLater()
        scroll.deleteLater()

    def go_back(self):
        if self.panels:
            self.panels[-1][0].reject()

    def close_all(self):
        while self.panels:
            current = self.panels[-1][0]
            current.reject()
            if self.panels and self.panels[-1][0] is current:
                return False
        return True


class NoticeBar(QFrame):
    answered = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SummaryBox")
        self.question = False
        self.answer = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 7, 12, 7)
        outer.setSpacing(5)
        header = QHBoxLayout()
        self.title = widgets.section_title("")
        self.title.setWordWrap(True)
        header.addWidget(self.title, 1)
        self.actions = QHBoxLayout()
        header.addLayout(self.actions)
        outer.addLayout(header)
        self.text = QLabel()
        self.text.setTextFormat(Qt.PlainText)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.text.setWordWrap(True)
        self.text.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        scroll.setWidget(self.text)
        self.scroll = scroll
        outer.addWidget(scroll)
        self.hide()

    def present(self, title, text, choices):
        self.title.setText(title)
        self.text.setText(text)
        width = max(240, self.parentWidget().width() - 42)
        bounds = self.text.fontMetrics().boundingRect(QRect(0, 0, width, 0), Qt.TextWordWrap, text)
        self.scroll.setFixedHeight(min(94, max(20, bounds.height() + 4)))
        self.scroll.verticalScrollBar().setValue(0)
        while self.actions.count():
            action = self.actions.takeAt(0).widget()
            action.hide()
            action.deleteLater()
        for label, result in choices:
            button = widgets.button(label, kind="compact")
            button.clicked.connect(lambda _checked=False, answer=result: self.finish(answer))
            self.actions.addWidget(button)
        self.show()
        if self.question:
            button.setFocus()

    def finish(self, answer):
        self.answer = answer
        self.hide()
        self.answered.emit(answer)

    def notify(self, title, text, *, color=None):
        if not self.question:
            self.title.setStyleSheet(f"color: {color};" if color else "")
            self.present(title, text, (("Đóng", None),))

    def ask(self, title, text, choices):
        if self.question:
            return None
        self.question = True
        self.answer = None
        loop = QEventLoop()
        self.answered.connect(loop.quit)
        self.title.setStyleSheet("")
        self.present(title, text, choices)
        loop.exec()
        self.answered.disconnect(loop.quit)
        self.question = False
        return self.answer
