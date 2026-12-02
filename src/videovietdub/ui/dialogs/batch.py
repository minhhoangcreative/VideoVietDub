"""Run and review a persistent queue without opening its drafts automatically."""

from dataclasses import replace
import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QHeaderView,
    QPlainTextEdit,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from videovietdub.core.batch import ACTIVE_STATES, STEP_LABELS, add_batch_jobs, run_batch_job
from videovietdub.runtime import PipelineError
from videovietdub.ui import prompts, widgets
from videovietdub.ui.dialogs.logs import LogDialog
from videovietdub.ui.flowlayout import FlowLayout
from videovietdub.ui.tasks import TaskRunner
from videovietdub.ui.workspace import WorkspaceDialog

LOG = logging.getLogger(__name__)
STATUS = {
    **ACTIVE_STATES,
    "waiting": "Chờ",
    "review": "Chờ duyệt",
    "error": "Lỗi",
    "cancelled": "Đã hủy",
}


class BatchDialog(WorkspaceDialog):
    def __init__(self, store, jobs, defaults, choose_translator, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Hàng đợi video")
        self.store, self.jobs = store, jobs
        self.defaults = defaults
        self.choose_translator = choose_translator
        self.current = None
        self.project_file = None
        self.running = self.paused = self.closing = False
        self.runner = TaskRunner(self)
        self.runner.progress.connect(self.progress)
        self.runner.done.connect(self.job_done)
        self.runner.failed.connect(self.failed)
        self.runner.cancelled.connect(self.cancelled)

        layout = QVBoxLayout(self)
        self.links = QPlainTextEdit(placeholderText="Dán link YouTube hoặc Bilibili, mỗi dòng một link")
        self.links.setAccessibleName("Liên kết video YouTube hoặc Bilibili")
        self.links.setMaximumHeight(65)
        layout.addWidget(self.links)
        self.subtitle_only = QCheckBox("Video thêm mới: chỉ xuất phụ đề Việt")
        self.subtitle_only.setChecked(not defaults.get("dubbing_enabled", True))
        layout.addWidget(self.subtitle_only)
        entry_actions = FlowLayout()
        self.add_links = self.add_button(entry_actions, "Thêm link", self.add_links_from_text, "link")
        self.add_files = self.add_button(entry_actions, "Thêm video trên máy…", self.choose_files, "upload")
        self.start_button = self.add_button(entry_actions, "Chạy hàng đợi", self.start, "play", kind="primary")
        self.pause_button = self.add_button(entry_actions, "Tạm dừng sau mục này", self.pause, "clock")
        self.cancel_button = self.add_button(entry_actions, "Hủy mục", self.cancel_selected, "x")
        layout.addLayout(entry_actions)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(("Video", "Trạng thái", "Bước / chi tiết"))
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.itemSelectionChanged.connect(self.controls)
        self.table.cellDoubleClicked.connect(lambda *_: self.open_selected())

        self.status = widgets.muted_label("Mỗi video dừng ở Chờ duyệt để bạn kiểm tra trước khi xuất.")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        layout.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setMaximum(100)
        self.bar.hide()
        layout.addWidget(self.bar)
        layout.addWidget(self.table, 1)

        job_actions = FlowLayout()
        self.open_button = self.add_button(job_actions, "Mở dự án", self.open_selected, "folder-open")
        self.retry_button = self.add_button(job_actions, "Thử lại mục", self.retry_selected, "refresh-cw")
        self.log_button = self.add_button(job_actions, "Chi tiết lỗi", self.open_log, "file-text")
        self.remove_button = self.add_button(job_actions, "Xóa khỏi hàng đợi", self.remove_selected, "trash-2")
        layout.addLayout(job_actions)

        available = self.screen().availableGeometry()
        self.resize(min(920, available.width() - 44), min(560, available.height() - 66))
        self.refresh()

    @staticmethod
    def add_button(layout, text, action, icon=None, **kwargs):
        button = widgets.button(text, icon, **kwargs)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    def refresh(self):
        selected = self.table.currentRow()
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.jobs))
        for index, job in enumerate(self.jobs):
            self.display_row(index, job)
        if 0 <= selected < len(self.jobs):
            self.table.selectRow(selected)
        self.table.blockSignals(False)
        self.controls()

    def display_row(self, row, job):
        exported = job.export_folder()
        status = "Đã xuất" if exported else STATUS[job.state]
        stage = STEP_LABELS.get(job.step, "")
        detail = str(exported or job.detail or stage)
        if job.state in ("error", "cancelled"):
            detail = f"{stage} · {detail}" if detail != stage else stage
        for column, text in enumerate((job.label, status, " ".join(detail.splitlines()))):
            item = QTableWidgetItem(text)
            item.setToolTip((job.source if column == 0 else detail) or text)
            self.table.setItem(row, column, item)

    def selected(self):
        row = self.table.currentRow()
        return self.jobs[row] if 0 <= row < len(self.jobs) else None

    def controls(self):
        job = self.selected()
        for widget in (self.add_links, self.add_files, self.links, self.subtitle_only):
            widget.setEnabled(not self.running)
        self.start_button.setEnabled(not self.running and any(item.state == "waiting" for item in self.jobs))
        self.pause_button.setEnabled(self.running and not self.paused)
        self.open_button.setEnabled(not self.running and bool(job and job.project_file.is_file()))
        self.retry_button.setEnabled(not self.running and bool(job and job.state in ("error", "cancelled")))
        can_cancel = self.runner.can_cancel if self.running else bool(job and job.state == "waiting")
        self.cancel_button.setText("Hủy mục đang chạy" if self.running else "Hủy mục")
        self.cancel_button.setEnabled(can_cancel)
        self.log_button.setEnabled(bool(job and job.state == "error"))
        self.remove_button.setEnabled(bool(job) and not self.closing and self.table.currentRow() != self.current)

    def save_jobs(self, jobs):
        try:
            self.store.save(jobs)
        except PipelineError as error:
            LOG.exception("Batch checkpoint failed")
            self.paused = True
            self.status.setText(str(error))
            return False
        self.jobs = jobs
        return True

    def update_job(self, index, job):
        jobs = self.jobs.copy()
        jobs[index] = job
        if not self.save_jobs(jobs):
            return False
        self.display_row(index, job)
        return True

    def add_sources(self, values, *, local):
        defaults = self.defaults | {"dubbing_enabled": not self.subtitle_only.isChecked()}
        jobs, rejected = add_batch_jobs(self.jobs, values, local=local, **defaults)
        if jobs and self.save_jobs(self.jobs + jobs):
            self.status.setText(f"Đã thêm {len(jobs)} video.")
            self.refresh()
        elif not jobs and not rejected:
            self.status.setText("Không có video mới. Các mục đang chờ trùng nguồn chỉ được thêm một lần.")
        if rejected:
            self.status.setText(f"Bỏ qua {len(rejected)} link không hợp lệ. Link đầu tiên: {rejected[0]}")

    def add_links_from_text(self):
        self.add_sources(self.links.toPlainText().splitlines(), local=False)
        self.links.clear()

    def choose_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Chọn nhiều video", "", "Video (*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.ts *.wmv);;Tất cả tệp (*.*)"
        )
        if paths:
            self.add_sources(paths, local=True)

    def start(self):
        if self.running:
            return
        if any(item.state == "waiting" and item.translator == "gemma" for item in self.jobs):
            chosen = self.choose_translator("gemma")
            if chosen is None:
                return
            if chosen != "gemma":
                if not self.save_jobs(
                    [
                        replace(item, translator=chosen)
                        if item.state == "waiting" and item.translator == "gemma"
                        else item
                        for item in self.jobs
                    ]
                ):
                    return
        self.running, self.paused = True, False
        self.advance()

    def advance(self):
        index = next((row for row, job in enumerate(self.jobs) if job.state == "waiting"), None)
        if index is None or self.paused:
            self.current, self.running = None, False
            self.bar.hide()
            if self.closing:
                super().reject()
                return
            if not self.paused:
                self.status.setText("Đã xử lý các mục chờ. Chọn video để mở bản nháp hoặc kiểm tra lỗi.")
            self.controls()
            return

        job = self.jobs[index]
        # The saved Project decides the actual resume step. This value records where the prior run stopped.
        if not self.update_job(index, replace(job, state=job.step, detail="")):
            self.advance()
            return
        self.current = index
        self.table.selectRow(index)
        self.bar.show()
        self.bar.setRange(0, 0)
        self.status.setText(job.label)
        self.runner.run(lambda report, cancel: run_batch_job(job, report, cancel), stage="batch", cancellable=True)
        self.controls()

    def progress(self, update):
        if self.current is None or update.stage not in ACTIVE_STATES or self.runner.cancel_requested:
            return
        job = self.jobs[self.current]
        if job.step != update.stage:
            if not self.update_job(self.current, replace(job, state=update.stage, step=update.stage)):
                self.runner.cancel()
        self.bar.setRange(0, 100 if update.ratio is not None else 0)
        if update.ratio is not None:
            self.bar.setValue(round(update.ratio * 100))
        self.status.setText(" · ".join(filter(None, (job.label, update.label, update.detail))))

    def finish_item(self, **fields):
        if self.current is None:
            return
        job = self.jobs[self.current]
        self.update_job(self.current, replace(job, **fields))
        self.current = None
        self.controls()
        QTimer.singleShot(0, self.advance)

    def job_done(self, result):
        project, error, notes = result
        if error:
            self.failed("\n".join([error, *notes]), title=project.title)
        elif any(part.vietnamese is None for part in project.segments):
            self.failed("Bản nháp còn đoạn chưa dịch. Hãy thử lại hoặc mở dự án để xử lý.", title=project.title)
        else:
            self.finish_item(state="review", title=project.title, detail="\n".join(notes))

    def failed(self, message, *, title=""):
        if self.current is None:
            return
        job = self.jobs[self.current]
        LOG.error("Batch: %s | %s | %s | %s", job.source, STEP_LABELS[job.step], self.status.text(), message)
        self.finish_item(state="error", detail=message, title=title or job.title)

    def cancelled(self):
        if self.closing:
            self.finish_item(state="waiting", detail="Có thể tiếp tục từ bước đã lưu.")
        else:
            self.finish_item(state="cancelled", detail="Đã hủy. Dùng Thử lại mục để tiếp tục.")

    def pause(self):
        self.paused = True
        self.status.setText("Hàng đợi sẽ tạm dừng sau mục đang chạy.")
        self.controls()

    def cancel_selected(self):
        if self.running:
            self.runner.cancel()
            self.status.setText("Đang dừng mục hiện tại…")
        elif (job := self.selected()) and job.state == "waiting":
            self.update_job(self.table.currentRow(), replace(job, state="cancelled", detail="Đã hủy trước khi chạy."))
        self.controls()

    def retry_selected(self):
        job = self.selected()
        if not self.running and job and job.state in ("cancelled", "error"):
            self.update_job(self.table.currentRow(), replace(job, state="waiting", detail="Có thể tiếp tục."))
            self.controls()

    def remove_selected(self):
        job = self.selected()
        if job is None or self.closing or self.table.currentRow() == self.current:
            return
        if not prompts.ask_ok_cancel(
            self,
            f"Xóa mục này khỏi hàng đợi?\n\n{job.label}\n\nBản nháp và tệp đã xuất vẫn được giữ.",
            title="Xóa khỏi hàng đợi",
        ):
            return

        # The running job may change while the confirmation dialog is open.
        row = next((index for index, item in enumerate(self.jobs) if item.id == job.id), None)
        if row is None or self.closing or row == self.current:
            return
        if not self.save_jobs(self.jobs[:row] + self.jobs[row + 1 :]):
            return
        if self.current is not None and row < self.current:
            self.current -= 1
        self.refresh()
        if not self.running:
            self.status.setText(f"Đã xóa khỏi hàng đợi · {job.label}")

    def open_log(self):
        if (job := self.selected()) and job.state == "error":
            detail = f"{job.label}\n{job.source}\n{STEP_LABELS[job.step]}\n\n{job.detail}"
            LogDialog(detail, self, can_clear_error=False).exec()

    def open_selected(self):
        if not self.running and (job := self.selected()) and job.project_file.is_file():
            self.project_file = job.project_file
            self.accept()

    def reject(self):
        if self.running:
            self.closing = self.paused = True
            self.runner.cancel()
            self.status.setText("Đang dừng và lưu tiến độ hàng đợi…")
            self.controls()
            return
        super().reject()
