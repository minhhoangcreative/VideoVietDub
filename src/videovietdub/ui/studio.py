"""The controller: owns the open project, runs pipeline tasks and keeps every page in sync with the state."""

from __future__ import annotations

from dataclasses import replace
import logging
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile
from uuid import uuid4

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QDialog

from videovietdub.core import (
    MAX_TEMPO,
    TRANSLATORS,
    Progress,
    Project,
    Segment,
    analyze,
    check_voice_timing,
    create_project,
    effective_speed,
    export_project,
)
from videovietdub.core.audio_models import SEPARATION_ASSET, SPEAKER_ASSET
from videovietdub.core.batch import BatchStore
from videovietdub.core.export import safe_title
from videovietdub.core.glossary import missing_terms
from videovietdub.core.models import Speaker
from videovietdub.core.shortening import estimated_speed, shorten_text, trim_fillers
from videovietdub.core.speech import resolve_voice, uses_online_voice
from videovietdub.core.subtitle_ocr import OCR_ASSETS, scan_subtitles, translate_ocr_edits
from videovietdub.core.subtitles import draft_cues, draft_matches, read_srt, write_srt
from videovietdub.core.video_format import video_size
from videovietdub.core.video_frames import preview_frame
from videovietdub.runtime import APP_ROOT, PipelineError, data_dir, format_timestamp
from videovietdub.settings import (
    FolderSettings,
    load_translator_setting,
    load_voice_setting,
    save_translator_setting,
    save_voice_setting,
)
from videovietdub.tts import PROVIDERS
from videovietdub.ui import audio_preview, prompts
from videovietdub.ui.dialogs.audio_mix import AudioMixDialog
from videovietdub.ui.dialogs.batch import BatchDialog
from videovietdub.ui.dialogs.glossary import GlossaryDialog
from videovietdub.ui.dialogs.logs import LogDialog
from videovietdub.ui.dialogs.open_project import OpenProjectDialog
from videovietdub.ui.dialogs.segment_edit import SegmentEditDialog
from videovietdub.ui.dialogs.settings import SettingsDialog
from videovietdub.ui.dialogs.shortening import ShorteningDialog
from videovietdub.ui.dialogs.speakers import SpeakerDialog, SpeakerGroupsDialog
from videovietdub.ui.dialogs.subtitle_import import SubtitleImportDialog
from videovietdub.ui.dialogs.subtitle_ocr import SubtitleOCRDialog
from videovietdub.ui.dialogs.timing_report import TimingReportDialog
from videovietdub.ui.dialogs.video_output import VideoOutputDialog
from videovietdub.ui.mainwindow import MainWindow
from videovietdub.ui.pages.export import ExportPage
from videovietdub.ui.pages.review import ReviewPage
from videovietdub.ui.pages.source import SourcePage
from videovietdub.ui.pages.transcribe import TranscribePage, TranslatePage, language_display_name
from videovietdub.ui.pages.voice import VOICE_HINT
from videovietdub.ui.project_session import ProjectSession
from videovietdub.ui.projectheader import metadata_html
from videovietdub.ui.state import StepId, UiState, merge_states, output_is_valid, project_step_states, stage_states
from videovietdub.ui.tasks import TaskRunner

LOG = logging.getLogger(__name__)
GENDERS = {"male": "Nam", "female": "Nữ"}
ALL = "Tất cả"
SAMPLE_TEXT = "Xin chào, đây là bản nghe thử giọng lồng tiếng Việt."
PROVIDER_KEYS = {provider.label: key for key, provider in PROVIDERS.items()}
TRANSLATOR_KEYS = {label: key for key, label in TRANSLATORS.items()}
TRANSLATOR_HINTS = {
    "gemma": "TranslateGemma 4B dịch theo ngữ cảnh ngay trên máy qua Ollama. Lần đầu tự cài Ollama và tải mô hình.",
    "m2m100": "M2M100 418M dịch nhanh trên CPU. Dùng khi Ollama không chạy được.",
}
TRANSLATE_HINT = "Bạn có thể bấm Phân tích / dịch tiếp để thử lại. Nếu Ollama không chạy được, chọn M2M100 ở Bộ dịch."


class Studio(QObject):
    def __init__(self, window: MainWindow, runner=None, session=None):
        super().__init__(window)
        self.window = window
        window.studio = self
        self.runner = runner or TaskRunner(self)
        self.session = session or ProjectSession(self)
        self.session.previews = data_dir() / "speech-previews" / str(os.getpid())
        self.folders = FolderSettings.load()
        self.timing_report = None
        self.task_dialog = None
        self.segment_timings = {}
        self.last_error = ""
        self.selected = None
        self.export_dir = None
        self.current_callback = None
        self.interrupted_project = None
        self.notes = []
        self.review_confirmed = False  # the user pressed "Chốt bản dịch" for the current translation
        self.clips_ready = False  # every clip for the current provider/voice/text has been generated
        self.stage = ""
        self.stage_state = ""
        self.operation = None
        self.mode = "Cân bằng"
        self.translator = load_translator_setting()
        self.provider_key, self.voice = load_voice_setting()
        self.gender = ALL
        self.region = ALL
        self.voice_catalog = {key: PROVIDERS[key].voices(None) for key in ("edge", "piper", "kokoro")}
        self.state = UiState()

        self.source = SourcePage()
        self.transcribe = TranscribePage()
        self.translate = TranslatePage()
        self.review = ReviewPage()
        self.voice_controls = self.review.voice
        self.export_page = ExportPage()
        self.pages = (self.source, self.transcribe, self.translate, self.review, self.export_page)
        for page in self.pages:
            window.add_page(page)
        self._wire()

        labels = tuple(TRANSLATORS.values())
        self.source.set_translators(labels)
        self.translate.set_translators(labels)
        self.set_translator(self.translator, save=False)
        self.source.set_mode(self.mode)
        self.voice_controls.set_providers(tuple(PROVIDER_KEYS), PROVIDERS[self.provider_key].label)
        self.refresh_voices()
        self.window.show_page(StepId.SOURCE)
        self.show_progress(
            Progress("", "Sẵn sàng", detail="Dán liên kết video hoặc chọn video có sẵn trên máy để bắt đầu."), "idle"
        )
        self.controls()
        self.elapsed_timer = QTimer(self)
        self.elapsed_timer.setInterval(250)
        self.elapsed_timer.timeout.connect(self.update_elapsed)
        self.elapsed_timer.start()

    def _wire(self):
        window = self.window
        window.sidebar.navigate.connect(self.show_page)
        for page in self.pages:
            page.navigate.connect(self.show_page)
        source = self.source
        source.start_requested.connect(self.start_online_video)
        source.local_requested.connect(self.start_local)
        source.mode_changed.connect(self.change_mode)
        source.translator_changed.connect(self.translator_label_changed)
        self.transcribe.retry_requested.connect(self.retry)
        self.translate.retry_requested.connect(self.retry)
        self.translate.translator_changed.connect(self.translator_label_changed)
        review = self.review
        review.selection_changed.connect(self.select_part)
        review.text_edited.connect(self.store_edit)
        review.play_requested.connect(self.play)
        review.skip_requested.connect(self.skip)
        review.project_speed_changed.connect(self.change_project_speed)
        review.part_speed_changed.connect(self.change_part_speed)
        review.timeline_requested.connect(self.edit_timeline)
        review.undo_timeline_requested.connect(self.undo_timeline)
        review.export_draft_srt_requested.connect(self.export_draft_srt)
        review.import_srt_requested.connect(self.import_draft_srt)
        review.ocr_requested.connect(self.open_ocr)
        review.review_mark_requested.connect(self.mark_reviewed)
        review.speakers_requested.connect(self.open_speaker_dialog)
        review.groups_requested.connect(self.find_speaker_groups)
        voice = self.voice_controls
        voice.provider_changed.connect(self.change_provider)
        voice.voice_changed.connect(self.change_voice)
        voice.gender_changed.connect(self.filter_voices)
        voice.region_changed.connect(self.filter_voices)
        voice.load_voices_requested.connect(self.load_provider_voices)
        voice.sample_requested.connect(lambda: self.play_voice(sample=True))
        voice.timing_requested.connect(self.check_timing)
        voice.glossary_requested.connect(self.edit_glossary)
        voice.part_voice_requested.connect(self.play_voice)
        voice.regenerate_requested.connect(lambda: self.play_voice(regenerate=True))
        self.export_page.export_requested.connect(self.export)
        self.export_page.subtitle_only_changed.connect(self.set_subtitle_only)
        self.export_page.open_results_requested.connect(self.open_results)
        self.export_page.mix_requested.connect(self.open_audio_mix)
        self.export_page.video_requested.connect(self.open_video_output)
        window.header.batch_button.clicked.connect(self.open_batch)
        window.new_window_button.clicked.connect(self.open_new_window)
        window.recent_button.clicked.connect(self.open_recent)
        window.settings_button.clicked.connect(self.open_settings)
        window.header.logs_button.clicked.connect(self.open_logs)
        window.activity.cancel_clicked.connect(self.cancel_task)
        window.activity.navigate.connect(self.show_page)
        window.project_header.rename_requested.connect(self.rename_project)
        runner = self.runner
        runner.progress.connect(self.on_progress)
        runner.done.connect(self.on_done)
        runner.failed.connect(self.on_failed)
        runner.cancelled.connect(self.on_cancelled)
        runner.busyChanged.connect(lambda _busy: self.controls())
        session = self.session
        session.project_changed.connect(self.on_project_changed)
        session.segment_changed.connect(self.on_segment_changed)
        session.segments_edited.connect(self.on_segments_edited)
        session.speed_changed.connect(self.on_speed_changed)
        session.save_status.connect(self.review.set_save_status)
        session.save_failed.connect(self.show_error)

    # --- state ---------------------------------------------------------------------------------------

    def controls(self):
        busy = self.runner.busy
        project = self.session.project
        part = self.session.segment(self.selected)
        selected_ready = (
            self.segment_voice_ready(project, part) if part is not None and project.dubbing_enabled else None
        )
        all_ready = (
            all(
                self.segment_voice_ready(project, segment)
                for segment in project.segments
                if (segment.vietnamese or "").strip()
            )
            if project is not None and project.dubbing_enabled
            else None
        )
        self.state = UiState(
            busy=busy,
            project=project,
            selected=self.selected,
            voice_ready=self.voice_ready(),
            provider_loaded=self.provider_key in self.voice_catalog,
            cancel_available=self.runner.can_cancel,
            segment_voice_ready=selected_ready,
            all_voices_ready=all_ready,
        )
        for page in self.pages:
            page.set_context(self.state)
        self.review.set_timeline_actions(self.session.can_undo_segments)
        self.show_part_context(project, part)
        self.window.set_enabled(not busy)
        self.window.activity.apply_state(self.state)

    def voice_ready(self):
        return bool(self.voice and self.voice in self.voice_controls.voice_ids)

    def segment_voice_ready(self, project, part):
        key, voice = resolve_voice(project, part)
        if (key, voice) == (self.provider_key, self.voice):
            return self.voice_ready()
        voices = self.voice_catalog.get(key)
        return key in PROVIDERS and bool(voice) and (voices is None or any(item.id == voice for item in voices))

    def show_part_context(self, project, part):
        details = []
        if part is not None:
            speaker = project.speakers.get(part.speaker_id)
            if project.dubbing_enabled and (project.speakers or part.voice):
                title = self.voice_title(*resolve_voice(project, part))
                details.append(f"{speaker.name if speaker else 'Chưa gán người nói'} · {title}")
            missing = missing_terms(project.glossary, part.original, part.vietnamese)
            if missing:
                details.append("Thuật ngữ cần rà: " + ", ".join(missing))
        self.review.set_part_context("  |  ".join(details))

    def voice_title(self, provider, voice):
        catalog = self.voice_catalog.get(provider, ())
        return next((item.name for item in catalog if item.id == voice), voice or "Chưa chọn giọng")

    def show_page(self, step_id):
        self.refresh_summaries()
        self.window.show_page(step_id)

    def refresh_summaries(self):
        project = self.session.project
        self.source.show_project(project)
        self.transcribe.show_project(project, rapid=self.mode == "Nhanh")
        self.translate.show_project(project, self.notes)
        self.export_page.show_project(project, PROVIDERS[project.provider_key].label if project is not None else "")

    def data_states(self):
        """Steps completed because the project's data says so (see ui.state.project_step_states)."""
        return project_step_states(
            self.session.project,
            clips_ready=self.clips_ready,
            export_dir=self.export_dir,
            review_confirmed=self.review_confirmed,
        )

    def refresh_steps(self):
        project = self.session.project
        self.window.sidebar.set_states(
            merge_states(stage_states(self.stage, self.stage_state), self.data_states()),
            dubbing_enabled=project is None or project.dubbing_enabled,
        )

    def show_progress(self, update, state="running"):
        if update.stage != "preview" and (update.stage, state) != (self.stage, self.stage_state):
            self.stage, self.stage_state = update.stage, state
            self.refresh_steps()
        self.window.activity.show_progress(update, state)

    def update_elapsed(self):
        self.window.activity.set_elapsed(self.runner.elapsed_text() if self.runner.busy else "")

    # --- project -------------------------------------------------------------------------------------

    def on_project_changed(self, project):
        self.segment_timings.clear()
        self.selected = None
        self.review.set_project(project)
        self.review_confirmed = False
        self.clips_ready = False
        self.export_dir = None
        key = project.provider_key if project.provider_key in PROVIDERS else "edge"
        self.select_provider(key, project.voice)
        self.window.set_project_title(project.title)
        self.update_metadata()
        self.refresh_summaries()
        if project.segments:
            self.review.select_row(0)
        else:
            self.show_part()
        self.review.set_save_status("Đã lưu trên máy")
        if project.dubbing_enabled and key in self.voice_catalog:
            self.change_voice(self.voice, save_preference=False)
        self.refresh_steps()
        self.controls()

    def show_project(self, project):
        # New projects always claim a fresh folder; open_recent() refuses the ones open in other windows.
        self.session.claim(project)
        self.close_timing_report()
        self.session.set_project(project)

    def update_metadata(self):
        project = self.session.project
        if project is None:
            self.window.set_metadata("")
            return
        name = "Chưa nhận diện"
        if project.language:
            name = f"{language_display_name(project.language)} ({project.language}, {project.confidence:.0%})"
        pending = sum(part.vietnamese is None for part in project.segments)
        self.window.set_metadata(
            metadata_html(name, format_timestamp(project.duration), len(project.segments), pending)
        )

    def rename_project(self):
        project = self.session.project
        if project is None or self.runner.busy:
            return
        title = prompts.ask_text(self.window, "Đổi tên dự án", "Tên hiển thị của dự án:", project.title)
        if not title or not title.strip() or title.strip() == project.title:
            return
        project.title = title.strip()
        self.session.request_save()
        self.window.set_project_title(project.title)
        self.refresh_summaries()

    def select_part(self, index):
        if self.runner.busy or index is None or index == self.selected:
            return
        self.store_edit()
        self.selected = index
        self.show_part()

    def show_part(self):
        project = self.session.project
        self.review.show_part(project, self.selected)
        self.refresh_part_speed()
        self.controls()

    def refresh_part_speed(self):
        project = self.session.project
        part = self.session.segment(self.selected) if self.selected is not None else None
        self.review.set_part_speed(project, part, self.segment_timings.get(self.selected))

    def set_segment_timings(self, results):
        self.segment_timings = {timing.index: timing for timing in results}
        self.refresh_part_speed()

    def store_edit(self):
        if self.runner.busy or self.selected is None:
            return
        text = self.review.editor_text()
        if self.session.set_segment_text(self.selected, text):
            self.update_part()

    def on_segment_changed(self, row):
        self.segment_timings = {index: timing for index, timing in self.segment_timings.items() if index < row}
        self.refresh_part_speed()
        self.review.model.refresh_row(row)
        self.update_metadata()
        # An edit after confirmation needs a fresh review, and its clip must be generated again.
        self.review_confirmed = False
        self.clips_ready = False
        self.refresh_steps()

    def on_segments_edited(self, first, selected):
        project = self.session.project
        self.segment_timings = {index: timing for index, timing in self.segment_timings.items() if index < first - 1}
        self.close_timing_report()
        self.review_confirmed = False
        self.clips_ready = False
        self.selected = None
        self.review.set_project(project)
        if project.segments:
            self.review.select_row(min(selected, len(project.segments) - 1))
        else:
            self.show_part()
        self.update_metadata()
        self.refresh_summaries()
        self.refresh_steps()
        self.update_part()

    def edit_timeline(self, operation):
        if self.runner.busy or self.selected is None:
            return
        self.store_edit()
        project, index = self.session.project, self.selected
        if operation == "merge" and index + 1 >= len(project.segments):
            return
        dialog = SegmentEditDialog(project, index, operation, self.window)
        if dialog.exec() == QDialog.Accepted:
            self.session.apply_segment_edits([(index, dialog.replaced_count, dialog.replacement)], selected=index)
        dialog.deleteLater()

    def mark_reviewed(self):
        part = self.session.segment(self.selected)
        if self.runner.busy or part is None or part.vietnamese is None:
            return
        part.reviewed = not part.reviewed
        self.session.request_save()
        self.controls()

    def edit_glossary(self):
        project = self.session.project
        if project is None or self.runner.busy:
            return
        self.store_edit()
        dialog = GlossaryDialog(project, self.selected, self.window)
        if dialog.exec() == QDialog.Accepted:
            changed_rules = (project.glossary, project.address_style) != (dialog.entries, dialog.address_style)
            project.glossary, project.address_style = dialog.entries, dialog.address_style
            edits = [
                (index, 1, (replace(project.segments[index], vietnamese=text, reviewed=True),))
                for index, text in sorted(dialog.changes.items())
            ]
            self.session.apply_segment_edits(edits, selected=self.selected or 0)
            if changed_rules:
                self.invalidate_voice_settings()
        dialog.deleteLater()

    def invalidate_voice_settings(self):
        self.segment_timings.clear()
        self.close_timing_report()
        self.clips_ready = False
        self.review_confirmed = False
        self.session.request_save()
        self.refresh_summaries()
        self.refresh_steps()
        self.refresh_part_speed()
        self.controls()

    def open_task_dialog(self, dialog):
        def closed(_result):
            if self.task_dialog is dialog:
                self.task_dialog = None

        self.task_dialog = dialog
        self.runner.busyChanged.connect(dialog.set_busy)
        dialog.cancel_requested.connect(self.cancel_task)
        dialog.finished.connect(closed)
        self.window.tools.push(dialog)

    def open_speaker_dialog(self):
        project = self.session.project
        row = self.selected
        part = self.session.segment(row)
        if part is None or not project.dubbing_enabled or self.runner.busy:
            return
        self.store_edit()
        dialog = SpeakerDialog(project, part, self.voice_catalog, self.window)

        def load(key):
            if self.runner.busy or key not in PROVIDERS:
                return
            engine = PROVIDERS[key]

            def task(progress, cancel):
                return engine.voices(lambda detail: progress(Progress("preview", detail)), cancel)

            def done(voices):
                self.voice_catalog[key] = voices
                if self.task_dialog is dialog:
                    dialog.set_catalog(key, voices)
                self.show_progress(Progress("preview", "Đã nạp danh sách giọng"), "idle")

            self.run_task(task, done, "preview", cancellable=True, hint=VOICE_HINT)

        def apply():
            changed_roster = project.speakers != dialog.speakers
            project.speakers = dialog.speakers
            replacement = replace(
                part, speaker_id=dialog.speaker_id, voice_provider=dialog.voice_provider, voice=dialog.voice
            )
            self.session.apply_segment_edits([(row, 1, (replacement,))], selected=row)
            if changed_roster:
                self.invalidate_voice_settings()

        dialog.load_requested.connect(load)
        dialog.accepted.connect(apply)
        self.open_task_dialog(dialog)

    def allow_audio_model(self, asset, title, parent):
        return asset.ready() or prompts.ask_ok_cancel(
            parent,
            f"Lần đầu cần tải model khoảng {asset.size_mb} vào kho model AI. Tiếp tục?",
            title=title,
        )

    def find_speaker_groups(self):
        from videovietdub.core.speaker_detection import suggest_speakers

        project = self.session.project
        if project is None or not project.dubbing_enabled or not project.segments or self.runner.busy:
            return
        if not self.allow_audio_model(SPEAKER_ASSET, "Gợi ý nhóm người nói", self.window):
            return

        def task(progress, cancel):
            return suggest_speakers(project, progress, cancel, download=True)

        def done(groups):
            self.show_progress(Progress("preview", "Đã thử phân nhóm người nói"), "idle")
            if not groups:
                prompts.info(self.window, "Chưa tìm được nhóm rõ ràng. Bạn có thể gán người nói bằng tay.")
                return
            dialog = SpeakerGroupsDialog(project, groups, self.window)
            if dialog.exec() == QDialog.Accepted:
                names = {speaker.name.casefold(): speaker.id for speaker in project.speakers.values()}
                edits = []
                for label, rows in dialog.assignments:
                    key = names.get(label.casefold())
                    if key is None:
                        key = uuid4().hex
                        names[label.casefold()] = key
                        project.speakers[key] = Speaker(key, label)
                    for row in rows:
                        part = project.segments[row]
                        if not part.speaker_id:
                            edits.append((row, 1, (replace(part, speaker_id=key),)))
                self.session.apply_segment_edits(sorted(edits), selected=self.selected or 0)
                self.session.request_save()
            dialog.deleteLater()

        self.run_task(task, done, "preview", cancellable=True)

    def undo_timeline(self):
        if self.runner.busy or not self.session.can_undo_segments:
            return
        self.store_edit()
        if self.session.undo_conflicts() and not prompts.ask_ok_cancel(
            self.window,
            "Các đoạn này đã thay đổi sau thao tác đó. Khôi phục nội dung trước thao tác?",
            title="Hoàn tác thao tác đoạn",
        ):
            return
        self.session.undo_segment_edit()

    def export_draft_srt(self):
        project = self.session.project
        if project is None or self.runner.busy:
            return
        self.store_edit()
        try:
            cues = draft_cues(project)
            initial = self.folders.output / f"{safe_title(project.title)} - Ban nhap.srt"
            path = prompts.choose_srt(self.window, initial, save=True)
            if path:
                write_srt(path, cues)
                self.show_progress(Progress("preview", "Đã lưu SRT để sửa", detail=path), "idle")
        except (OSError, PipelineError) as error:
            LOG.exception("Could not save draft SRT")
            self.show_error(f"Không xuất được SRT bản nháp.\n{error}")

    def import_draft_srt(self):
        project = self.session.project
        if project is None or self.runner.busy:
            return
        self.store_edit()
        path = prompts.choose_srt(self.window, self.folders.output)
        if not path:
            return

        def task(progress):
            progress(Progress("preview", "Đang đọc tệp SRT"))
            try:
                cues = read_srt(path, project.duration)
            except OSError as error:
                raise PipelineError(f"Không mở được tệp SRT.\n{error}") from error
            return cues, draft_matches(project, cues)

        def ready(result):
            cues, matches = result
            dialog = SubtitleImportDialog(project, cues, matches, self.window)
            if dialog.exec() == QDialog.Accepted:
                changes = dialog.changes()
                edits = [
                    (index, 1, (replace(project.segments[index], vietnamese=text, reviewed=True),))
                    for index, text in sorted(changes.items())
                ]
                self.session.apply_segment_edits(edits, selected=self.selected if self.selected is not None else 0)
                self.show_progress(
                    Progress("preview", "Đã nhập lời Việt từ SRT", detail=f"{len(changes)} đoạn cập nhật."), "idle"
                )
            else:
                self.show_progress(Progress("preview", "Đã đóng bản xem trước SRT"), "idle")
            dialog.deleteLater()

        self.run_task(task, ready, "preview")

    def update_part(self):
        if self.stage == "export" or (
            self.stage == "translate" and all(part.vietnamese is not None for part in self.session.project.segments)
        ):
            self.show_review()
        self.controls()

    def skip(self):
        if self.runner.busy or self.selected is None:
            return
        self.session.set_segment_text(self.selected, "", force=True)
        self.update_part()
        self.show_part()

    def on_speed_changed(self):
        self.segment_timings.clear()
        self.clips_ready = False
        self.review.set_project_speed(effective_speed(self.session.project))
        self.refresh_part_speed()
        self.refresh_steps()

    def change_project_speed(self, speed):
        if self.runner.busy or self.session.project is None:
            return
        self.session.set_project_speed(speed)
        self.after_speed_change()

    def change_part_speed(self, speed):
        if self.runner.busy or self.selected is None:
            return
        self.session.set_segment_speed(self.selected, speed)
        self.after_speed_change()
        self.refresh_part_speed()

    def after_speed_change(self):
        if self.close_timing_report() or self.stage == "export":
            self.show_review()

    def show_review(self):
        project = self.session.project
        hint = (
            "Sửa tiếng Việt theo từng đoạn rồi bấm Chốt bản dịch và xuất."
            if project is None or project.dubbing_enabled
            else "Duyệt lời Việt rồi mở Xuất tệp để giữ âm thanh gốc và xuất phụ đề."
        )
        self.show_progress(
            Progress(
                "review",
                "Bản nháp sẵn sàng để duyệt",
                detail=hint,
            ),
            "waiting",
        )

    # --- voices --------------------------------------------------------------------------------------

    def select_provider(self, key, voice=""):
        self.provider_key = key
        self.voice = voice
        self.gender = ALL
        self.region = ALL
        self.voice_controls.set_providers(tuple(PROVIDER_KEYS), PROVIDERS[key].label)
        self.refresh_voices()

    def refresh_voices(self):
        catalog = self.voice_catalog.get(self.provider_key, ())
        genders = tuple(dict.fromkeys(GENDERS[v.gender] for v in catalog if v.gender in GENDERS))
        regions = tuple(dict.fromkeys(v.region for v in catalog if v.region))
        matched = [
            voice
            for voice in catalog
            if (self.gender == ALL or GENDERS.get(voice.gender) == self.gender)
            and (self.region == ALL or voice.region == self.region)
        ]
        ids = tuple(voice.id for voice in matched)
        if catalog and self.voice not in ids:
            self.voice = next((voice.id for voice in matched if voice.default), ids[0] if ids else "")
        self.voice_controls.set_filters(
            (ALL, *genders) if genders else (), (ALL, *regions) if regions else (), self.gender, self.region
        )
        self.voice_controls.set_voices(ids, self.voice)
        self.controls()

    def change_provider(self, label):
        if not self.state.dubbing_enabled:
            return
        key = PROVIDER_KEYS[label]
        preferred, voice = load_voice_setting()
        self.select_provider(key, voice if preferred == key else "")
        if key in self.voice_catalog:
            self.change_voice(self.voice)
        else:
            self.load_provider_voices()

    def load_provider_voices(self, *, save_preference=True, after=None):
        key = self.provider_key
        if self.runner.busy or not self.state.dubbing_enabled or key in self.voice_catalog:
            return

        def task(progress, cancel):
            return PROVIDERS[key].voices(lambda detail: progress(Progress("preview", detail)), cancel)

        def ready(voices):
            self.voice_catalog[key] = voices
            self.refresh_voices()
            self.change_voice(self.voice, save_preference=save_preference)
            self.show_progress(Progress("preview", f"Đã nạp {len(voices)} giọng đọc"), "idle")
            if after is not None and self.state.dub_ready:
                after()

        self.run_task(task, ready, "preview", cancellable=True, hint=VOICE_HINT)

    def filter_voices(self, _text):
        self.gender = self.voice_controls.gender_box.currentText()
        self.region = self.voice_controls.region_box.currentText()
        self.refresh_voices()
        self.change_voice(self.voice)

    def change_voice(self, voice, *, save_preference=True):
        project = self.session.project
        if not voice or (project is not None and not project.dubbing_enabled):
            return
        key = self.provider_key
        self.voice = voice
        if save_preference:
            save_voice_setting(key, voice)
        if project is not None and (key, voice) != (project.provider_key, project.voice):
            project.tts_provider = key
            project.voice = voice
            self.session.request_save()
            self.clips_ready = False
            self.segment_timings.clear()
            self.refresh_part_speed()
            self.refresh_summaries()
            self.refresh_steps()
            if self.stage == "export":
                self.show_review()
        self.controls()

    # --- processing mode and translator -----------------------------------------------------------------

    def hint_text(self):
        mode = (
            "Chép lời nhanh hơn, có thể cần sửa nhiều hơn ở đoạn khó."
            if self.mode == "Nhanh"
            else "Ưu tiên chất lượng chép lời và dịch."
        )
        return f"{mode} {TRANSLATOR_HINTS[self.translator]}"

    def change_mode(self, mode):
        self.mode = mode
        self.source.set_hint(self.hint_text())
        self.transcribe.show_project(self.session.project, rapid=mode == "Nhanh")

    def set_translator(self, key, *, save=True):
        self.translator = key
        self.source.set_translator(TRANSLATORS[key])
        self.translate.set_translator(TRANSLATORS[key])
        self.source.set_hint(self.hint_text())
        if save:
            save_translator_setting(key)

    def translator_label_changed(self, label):
        self.set_translator(TRANSLATOR_KEYS[label])

    def confirm_downloads(self, translator):
        choice = self.choose_download_translator(translator)
        if choice is None:
            return False
        if choice != translator:
            self.set_translator(choice)
        return True

    def choose_download_translator(self, translator):
        """Return the approved translator for this operation, or None if declined."""
        from videovietdub.core.translation import pending_downloads

        if translator != "gemma":
            return translator
        items = pending_downloads()
        if not items:
            return translator
        choice = prompts.ask_yes_no_cancel(
            self.window,
            "Tải TranslateGemma",
            "Lần đầu dùng TranslateGemma 4B cần tải về máy, chỉ một lần:\n\n"
            + "\n".join(f"• {item}" for item in items)
            + "\n\nCó: tải ngay.  Không: dùng M2M100 cho video này.  Hủy bỏ: không làm gì.",
        )
        if choice is None:
            return None
        return translator if choice else "m2m100"

    # --- tasks ---------------------------------------------------------------------------------------

    def run_task(self, task, callback, stage, *, cancellable=False, hint=None):
        if self.runner.busy:
            return
        self.store_edit()
        if not self.session.save_now():
            return
        self.operation = stage
        self.current_callback = callback
        self.show_progress(Progress(stage, "Đang bắt đầu"))
        if self.runner.run(task, stage=stage, cancellable=cancellable, hint=hint):
            self.window.activity.set_elapsed("Đã chạy 00:00")
            self.controls()

    def on_progress(self, update):
        if not self.runner.cancel_requested:
            self.show_progress(update)

    def on_done(self, result):
        callback, self.current_callback = self.current_callback, None
        if callback is not None:
            callback(result)
        self.controls()

    def on_failed(self, label):
        self.current_callback = None
        stage = "preview" if self.operation == "preview" else self.stage
        LOG.error(
            "Stage %s | %s | %s",
            stage,
            self.window.activity.status_label.full_text(),
            self.window.activity.detail_label.full_text(),
        )
        self.show_progress(Progress(stage, "Thao tác bị gián đoạn", detail="Mở Nhật ký để xem chi tiết lỗi."), "error")
        self.show_error(label)

    def show_error(self, label):
        self.last_error = label
        project = self.session.project
        if project is not None:
            LOG.error("Project %s | %s | %s", project.title, project.origin, label)
        prompts.error(self.window, label)

    def open_logs(self):
        panels = self.window.tools.panels
        if panels and isinstance(panels[-1][0], LogDialog):
            return
        dialog = LogDialog(self.last_error, self.window)
        dialog.latest_error_cleared.connect(self.clear_last_error)
        dialog.exec()

    def clear_last_error(self, previous):
        if self.last_error == previous:
            self.last_error = ""

    def on_cancelled(self):
        self.current_callback = None
        # A cancelled analysis still shows the saved project so the user can continue from it.
        project = self.interrupted_project if self.operation == "source" else self.session.project
        self.interrupted_project = None
        if self.operation in ("source", "transcribe", "translate") and project is not None:
            self.analyzed((project, "", []))
        elif self.operation != "preview":
            self.show_review()
        self.show_progress(
            Progress("preview", "Đã hủy tác vụ", detail="Bản dịch và các đoạn đã tạo vẫn được lưu."), "idle"
        )

    def cancel_task(self):
        if self.runner.can_cancel:
            self.runner.cancel()
            self.window.activity.status_label.setText("Đang hủy tác vụ…")
            self.controls()

    # --- source and analysis ----------------------------------------------------------------------------

    def start_online_video(self, url):
        from videovietdub.core import video_url

        if self.runner.busy:
            return
        try:
            url = video_url(url)
        except PipelineError as error:
            self.source.set_error(str(error))
            prompts.warning(self.window, str(error))
            return
        self.source.set_error("")
        self.start_project(url, False)

    def start_local(self):
        if self.runner.busy:
            return
        path = prompts.choose_video(self.window)
        if path:
            self.start_project(path, True)

    def start_project(self, origin, is_local):
        rapid = self.mode == "Nhanh"
        translator = self.translator
        if not self.confirm_downloads(translator):
            return
        workspace = self.folders.workspace
        key, voice = self.provider_key, self.voice
        dubbing_enabled = not self.source.subtitle_only.isChecked()
        self.interrupted_project = None

        def task(progress, cancel):
            from videovietdub.runtime import check_cancel

            project = create_project(
                origin,
                is_local,
                progress,
                workspace=workspace,
                cancel=cancel,
                initial_voice=(key, voice),
                dubbing_enabled=dubbing_enabled,
            )
            # From here a cancel keeps the downloaded video: the saved project can resume later.
            self.interrupted_project = project
            check_cancel(cancel)
            return analyze(project, progress, rapid=rapid, translator=translator, cancel=cancel)

        self.run_task(task, self.analyzed, "source", cancellable=True, hint=TRANSLATE_HINT)

    def analyzed(self, result):
        project, error, notes = result
        self.notes = list(notes)
        self.export_dir = None
        self.export_page.clear_output()
        self.show_project(project)
        if error:
            self.show_progress(
                Progress(self.stage, "Cần xử lý thêm", detail="Dự án đã lưu. Bạn có thể tiếp tục phân tích hoặc dịch."),
                "error",
            )
            self.show_page(StepId.REVIEW if project.segments else StepId.TRANSCRIBE)
            self.last_error = "\n\n".join([error, *notes])
            prompts.warning(self.window, self.last_error)
            return
        if not project.segments:
            self.show_progress(
                Progress("transcribe", "Chờ chép lời", detail="Bấm Phân tích / dịch tiếp để tạo bản nháp."), "waiting"
            )
            self.show_page(StepId.TRANSCRIBE)
        elif any(part.vietnamese is None for part in project.segments):
            self.show_progress(
                Progress(
                    "translate", "Còn đoạn chưa dịch", detail="Bạn có thể dịch tiếp hoặc nhập tiếng Việt trực tiếp."
                ),
                "waiting",
            )
            self.show_page(StepId.TRANSLATE)
        else:
            self.show_review()
            self.show_page(StepId.REVIEW)
        self.restore_output(project)
        if notes:
            prompts.warning(self.window, "\n\n".join(notes))

    def retry(self):
        project = self.session.project
        if project is None or self.runner.busy:
            return
        rapid = self.mode == "Nhanh"
        translator = self.translator
        if not self.confirm_downloads(translator):
            return
        stage = "translate" if project.segments else "transcribe"

        def task(progress, cancel):
            return analyze(project, progress, rapid=rapid, translator=translator, cancel=cancel)

        self.run_task(task, self.analyzed, stage, cancellable=True, hint=TRANSLATE_HINT)

    # --- windows, projects and settings -------------------------------------------------------------

    def open_new_window(self):
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        try:
            subprocess.Popen(
                [
                    str(pythonw if pythonw.is_file() else sys.executable),
                    "-X",
                    "utf8",
                    "-B",
                    "-m",
                    "videovietdub",
                    str(self.window.offset + 1),
                ],
                cwd=str(APP_ROOT),
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError:
            LOG.exception("Could not open a new window")
            prompts.error(self.window, "Không mở được cửa sổ mới.")

    def open_recent(self):
        if self.runner.busy:
            return
        self.store_edit()
        if not self.session.save_now():
            return
        paths = self.folders.recent_projects()
        if not paths:
            prompts.info(self.window, "Chưa có dự án đã lưu.")
            return
        projects = []
        for path in paths:
            try:
                projects.append(Project.load(path))
            except Exception:
                LOG.exception("Could not read %s", path)
        if not projects:
            prompts.info(self.window, "Không đọc được dự án đã lưu nào. Xem app.log để biết chi tiết.")
            return
        dialog = OpenProjectDialog(projects, self.window)
        if dialog.exec() != QDialog.Accepted:
            return
        project = dialog.selected_project()
        if project is None:
            return
        self.open_saved_project(project)

    def open_saved_project(self, project):
        if not self.session.claim(project):
            prompts.info(self.window, "Dự án này đang mở ở cửa sổ khác. Hãy dùng cửa sổ đó.")
            return
        self.window.activity.set_elapsed("")
        self.analyzed((project, "", []))

    def open_batch(self):
        if self.runner.busy or self.window.tools.panels:
            return
        self.store_edit()
        if not self.session.save_now():
            return
        store = BatchStore()
        embedded = False
        try:
            if not store.lock.acquire(blocking=False):
                prompts.info(self.window, "Hàng đợi đang mở ở cửa sổ khác.")
                return
            jobs = store.load()
            defaults = dict(
                workspace=self.folders.workspace,
                rapid=self.mode == "Nhanh",
                translator=self.translator,
                provider=self.provider_key,
                voice=self.voice,
                dubbing_enabled=not self.source.subtitle_only.isChecked(),
            )
            dialog = BatchDialog(store, jobs, defaults, self.choose_download_translator, self.window)
            self.window.tools.push(dialog)
            dialog.finished.connect(lambda result: self.batch_closed(store, dialog, result))
            embedded = True
        except (OSError, PipelineError) as error:
            LOG.exception("Could not open batch")
            self.show_error(f"Không mở được hàng đợi.\n{error}")
        finally:
            if not embedded:
                store.lock.release()

    def batch_closed(self, store, dialog, result):
        store.lock.release()
        if result == QDialog.Accepted and dialog.project_file is not None:
            try:
                project = Project.load(dialog.project_file)
            except (OSError, ValueError, PipelineError) as error:
                LOG.exception("Could not open batch draft %s", dialog.project_file)
                self.show_error(f"Không mở được dự án từ hàng đợi.\n{error}")
            else:
                self.open_saved_project(project)

    def open_settings(self):
        if self.runner.busy:
            return
        previous = self.folders
        dialog = SettingsDialog(self.folders, self.window)
        if dialog.exec() != QDialog.Accepted:
            return
        settings = dialog.result_settings()
        try:
            for folder in (settings.workspace, settings.output):
                folder.mkdir(parents=True, exist_ok=True)
            if settings.models is not None and settings.models != previous.models:
                settings.models.mkdir(parents=True, exist_ok=True)
                with TemporaryFile(dir=settings.models):
                    pass
            settings.save()
        except OSError:
            LOG.exception("Could not save folder settings")
            prompts.error(self.window, "Không lưu được. Hãy kiểm tra quyền ghi thư mục.", "Cài đặt thư mục")
            return
        if settings.output != previous.output:
            self.export_dir = None
            self.export_page.clear_output()
        self.folders = settings
        if settings.models != previous.models:
            prompts.info(self.window, "Đã lưu. Hãy đóng tất cả cửa sổ VideoVietDub rồi mở lại để đổi nơi lưu model AI.")

    def open_export_preview(self, project, done):
        part = self.session.segment(self.selected)
        stamp = (part.start + part.end) / 2 if part else 0.0

        def task(progress, cancel):
            progress(Progress("preview", "Đang đọc khung hình", detail=format_timestamp(stamp)))
            return preview_frame(project.video, stamp, cancel), video_size(project.video), stamp

        self.run_task(task, done, "preview", cancellable=True)

    def open_video_output(self):
        project = self.session.project
        if project is None or self.runner.busy:
            return

        def ready(result):
            image, source_size, _stamp = result
            part = self.session.segment(self.selected)
            sample = (part.vietnamese or "").strip() if part else ""
            if not sample:
                sample = next((item.vietnamese for item in project.segments if (item.vietnamese or "").strip()), "")
            dialog = VideoOutputDialog(
                project.video_output, image, source_size, sample or "Phụ đề tiếng Việt", self.window
            )
            self.show_progress(Progress("preview", "Đã chuẩn bị khung xem trước"), "idle")
            if dialog.exec() == QDialog.Accepted and project.video_output != dialog.options:
                project.video_output = dialog.options
                self.session.request_save()
                self.export_dir = None
                self.export_page.clear_output()
                self.refresh_summaries()
                self.refresh_steps()

        self.open_export_preview(project, ready)

    def open_ocr(self):
        project = self.session.project
        if project is None or not project.segments or self.runner.busy:
            return

        def ready(result):
            image, source_size, stamp = result
            dialog = SubtitleOCRDialog(project, image, source_size, stamp, self.window)
            dialog.scan_requested.connect(lambda area, low, high: self.scan_ocr(dialog, project, area, low, high))
            dialog.apply_requested.connect(lambda edits: self.apply_ocr(dialog, project, edits))
            dialog.preview_requested.connect(lambda time: self.preview_ocr_frame(dialog, project, time))
            self.runner.progress.connect(dialog.show_progress)
            self.show_progress(Progress("preview", "Đã mở vùng đọc phụ đề"), "idle")
            self.open_task_dialog(dialog)

        self.open_export_preview(project, ready)

    def preview_ocr_frame(self, dialog, project, stamp):
        def task(progress, cancel):
            progress(Progress("preview", "Đang đọc khung hình", detail=format_timestamp(stamp)))
            return preview_frame(project.video, stamp, cancel)

        def done(result):
            dialog.display_frame(result, stamp)
            self.show_progress(Progress("preview", "Đã mở khung tại " + format_timestamp(stamp)), "idle")

        self.run_task(task, done, "preview", cancellable=True)

    def scan_ocr(self, dialog, project, area, start, end):
        missing = [asset for asset in OCR_ASSETS if not asset.ready(verify=True)]
        if missing:
            size = sum(asset.size for asset in missing) / 1_000_000
            if not prompts.ask_ok_cancel(
                dialog,
                f"Lần đầu cần tải khoảng {size:.0f} MB model OCR vào kho model AI. Đọc phụ đề trên CPU. Tải ngay?",
                title="Tải model OCR",
            ):
                return

        def task(progress, cancel):
            return scan_subtitles(project, area, start, end, progress, cancel, download=bool(missing))

        def done(results):
            dialog.display_results(results)
            self.show_progress(Progress("preview", "Đã đọc phụ đề cứng"), "idle")

        self.run_task(task, done, "preview", cancellable=True)

    def apply_ocr(self, dialog, project, edits):
        translator = self.choose_download_translator(self.translator)
        if translator is None:
            return
        selection = min(edits)

        def task(progress, cancel):
            def report(update):
                progress(replace(update, stage="preview"))

            return translate_ocr_edits(project, edits, report, cancel, translator=translator)

        def done(result):
            changes, notes = result
            self.session.apply_segment_edits(changes, selected=selection)
            self.session.save_now()
            dialog.accept()
            self.show_progress(
                Progress(
                    "preview", f"Đã cập nhật và dịch lại {len(changes)} đoạn từ OCR", detail="Mở bản nháp để duyệt."
                ),
                "idle",
            )
            if notes:
                prompts.warning(self.window, "\n\n".join(notes))

        self.run_task(task, done, "preview", cancellable=True)

    def open_audio_mix(self):
        from videovietdub.core.audio_mix import preview_mix
        from videovietdub.core.separation import separate_background, separated_background

        project = self.session.project
        if project is None or not project.dubbing_enabled or self.runner.busy:
            return
        self.store_edit()
        candidates = [self.selected] if self.selected is not None else []
        candidates.extend(index for index in range(len(project.segments)) if index != self.selected)
        index = next(
            (
                row
                for row in candidates
                if (project.segments[row].vietnamese or "").strip()
                and self.segment_voice_ready(project, project.segments[row])
            ),
            None,
        )
        dialog = AudioMixDialog(project, index is not None, self.window)

        def preview(settings):
            if self.runner.busy or index is None:
                return
            part = project.segments[index]
            if uses_online_voice(project, part) and not prompts.ask_ok_cancel(
                dialog,
                "Đoạn này dùng Microsoft Edge TTS. Gửi lời Việt của đoạn để tạo bản nghe thử?",
                title="Nghe thử bản trộn",
            ):
                return
            audio_preview.stop()
            sample = replace(project, audio_mix=settings)

            def task(progress, cancel):
                def report(update):
                    progress(replace(update, stage="preview"))

                return preview_mix(sample, index, report, cancel, timing=self.segment_timings.get(index))

            def done(result):
                if self.task_dialog is dialog:
                    path, timing = result
                    audio_preview.play(path)
                    dialog.note.setText(timing.error or "Đang phát đoạn thử với các mức âm lượng đã chọn.")
                self.show_progress(Progress("preview", "Đã tạo đoạn nghe thử bản trộn"), "idle")

            self.run_task(task, done, "preview", cancellable=True, hint=VOICE_HINT)

        def separate():
            if self.runner.busy:
                return
            try:
                cached = separated_background(project).is_file()
            except OSError as error:
                self.show_error(f"Không đọc được video nguồn.\n{error}")
                return
            if not cached and not self.allow_audio_model(SEPARATION_ASSET, "Tách nền", dialog):
                return

            def task(progress, cancel):
                return separate_background(project, progress, cancel, download=True)

            def done(_result):
                if self.task_dialog is dialog:
                    dialog.refresh()
                self.show_progress(Progress("preview", "Đã chuẩn bị nền tách từ video"), "idle")

            self.run_task(task, done, "preview", cancellable=True)

        def apply():
            if project.audio_mix != dialog.mix:
                project.audio_mix = dialog.mix
                self.session.request_save()
                self.export_dir = None
                self.export_page.clear_output()
                self.refresh_summaries()
                self.refresh_steps()

        self.runner.progress.connect(dialog.show_progress)
        dialog.preview_requested.connect(preview)
        dialog.separate_requested.connect(separate)
        dialog.accepted.connect(apply)
        self.open_task_dialog(dialog)

    def open_results(self):
        folder = self.export_dir if self.export_dir is not None and self.export_dir.is_dir() else self.folders.output
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(folder)
        except OSError:
            LOG.exception("Could not open result folder")
            prompts.error(self.window, f"Không mở được thư mục kết quả.\n{folder}")

    def close(self):
        """Returns False when the window must stay open."""
        if self.runner.busy:
            prompts.info(self.window, "Hãy đợi thao tác hiện tại hoàn tất trước khi đóng.")
            return False
        self.store_edit()
        if not self.session.save_now():
            return False
        audio_preview.stop()
        self.session.cleanup()
        return True

    # --- previews and reports ---------------------------------------------------------------------------

    def play(self):
        project = self.session.project
        part = project.segments[self.selected] if project is not None and self.selected is not None else None
        if part is None or self.runner.busy:
            return
        preview = project.folder / "preview.wav"
        audio_preview.stop()

        def task(progress):
            from videovietdub.core import preview_source

            progress(Progress("preview", "Đang chuẩn bị âm thanh gốc"))
            preview_source(project, part, preview)
            return preview

        def ready(path):
            audio_preview.play(path)
            self.show_progress(Progress("preview", f"Đã mở đoạn gốc từ {format_timestamp(part.start)}"), "idle")

        self.run_task(task, ready, "preview")

    def play_voice(self, *, sample=False, regenerate=False):
        from videovietdub.core import preview_voice, regenerate_segment
        from videovietdub.core.timeline import preview_segment

        if self.runner.busy or not self.state.dubbing_enabled:
            return
        self.store_edit()
        index = self.selected
        timing = self.segment_timings.get(index)
        project = self.session.project
        if sample:
            if not self.voice_ready():
                return
            speed = effective_speed(project) if project is not None else 1.0
            project = Project(
                self.session.previews,
                "Nghe giọng mẫu",
                "",
                voice=self.voice,
                tts_provider=self.provider_key,
                speech_speed=speed,
            )
            original = Segment(0, 0, "", SAMPLE_TEXT)
        else:
            original = self.session.segment(index)
            if original is None:
                return
        part = regenerate_segment(project, original) if regenerate else original
        title = self.voice_title(*resolve_voice(project, part))
        audio_preview.stop()

        def task(progress, cancel):
            project.folder.mkdir(parents=True, exist_ok=True)

            def report(update):
                progress(replace(update, stage="preview"))

            if sample:
                return preview_voice(project, part, report, cancel)
            return preview_segment(project, index, part, report, cancel, timing=timing)

        def ready(result):
            path, measured = (result, None) if sample else result
            if regenerate:
                original.tts_revisions = part.tts_revisions
                self.segment_timings.clear()
                self.clips_ready = False
                self.session.save_now()
                self.refresh_steps()
            if measured is not None:
                self.segment_timings[index] = measured
                self.refresh_part_speed()
            audio_preview.play(path)
            status = "Đã tạo lại giọng cho đoạn đã chọn" if regenerate else "Đã mở bản nghe thử"
            detail = f"Giọng đọc · {title}"
            if measured and measured.error:
                detail += f" · {measured.error}"
            self.show_progress(Progress("preview", status, detail=detail), "idle")

        self.run_task(task, ready, "preview", cancellable=True, hint=VOICE_HINT)

    def close_timing_report(self):
        dialog, self.timing_report = self.timing_report, None
        if dialog is None:
            return False
        dialog.reject()
        return True

    def check_timing(self):
        project = self.session.project
        if project is None or not project.dubbing_enabled or self.runner.busy:
            return
        if uses_online_voice(project) and not prompts.ask_ok_cancel(
            self.window,
            "Ứng dụng sẽ dùng Microsoft Edge TTS để tạo âm thanh cho các câu chưa có trong bộ nhớ đệm. "
            "Bạn có muốn kiểm tra toàn bộ bản dịch?",
            "Kiểm tra độ dài",
        ):
            return
        self.close_timing_report()

        def task(progress, cancel):
            return check_voice_timing(project, lambda update: progress(replace(update, stage="preview")), cancel)

        def done(results):
            self.set_segment_timings(results)
            errors = sum(bool(result.error) for result in results)
            # The check generated every clip; the voice step is complete only when all of them fit.
            self.clips_ready = self.session.project is project and not errors
            self.refresh_steps()
            self.show_progress(
                Progress("preview", "Đã kiểm tra độ dài", detail=f"{errors}/{len(results)} đoạn cần chỉnh."), "idle"
            )
            self.show_timing_report(project, results)

        self.run_task(task, done, "preview", cancellable=True, hint=VOICE_HINT)

    def show_timing_report(self, project, results):
        dialog = TimingReportDialog(project, results, self.window)
        dialog.jump_to.connect(self.jump_to_segment)
        dialog.shorten_requested.connect(self.suggest_shorter_line)

        def forget(_result):
            if self.timing_report is dialog:
                self.timing_report = None

        dialog.finished.connect(forget)
        self.timing_report = dialog
        self.window.tools.push(dialog)

    def suggest_shorter_line(self, timing):
        if self.runner.busy or not self.state.dubbing_enabled:
            return
        self.store_edit()
        project = self.session.project
        part = self.session.segment(timing.index)
        if part is None or self.segment_timings.get(timing.index) != timing:
            prompts.info(self.window, "Lời thoại hoặc mốc đã thay đổi. Hãy chạy Kiểm tra độ dài lại.")
            return
        text = part.vietnamese or ""
        fallback = trim_fillers(text)
        estimate = estimated_speed(text, fallback, timing) if fallback else None
        use_model = estimate is None or estimate > MAX_TEMPO
        if use_model:
            from videovietdub.core.translation import pending_downloads

            items = pending_downloads()
            if items:
                use_model = prompts.ask_ok_cancel(
                    self.window,
                    "Cần tải một lần để dùng TranslateGemma rút gọn câu:\n\n" + "\n".join(items),
                    title="Tải TranslateGemma",
                )
                if not use_model and not fallback:
                    return

        def task(progress, cancel):
            return shorten_text(text, timing, progress, cancel, use_model=use_model)

        def done(candidate):
            self.show_progress(Progress("preview", "Đã có câu gợi ý"), "idle")
            self.show_shortening(project, part, timing, text, candidate)

        self.run_task(task, done, "preview", cancellable=True)

    def show_shortening(self, project, part, timing, text, candidate):
        from videovietdub.core.timeline import preview_segment

        dialog = ShorteningDialog(text, candidate, timing, self.window)
        shortened = replace(part, vietnamese=candidate, reviewed=True)
        measured_timing = None
        active = True
        self.runner.busyChanged.connect(dialog.set_busy)

        def preview():
            if self.runner.busy:
                return
            if uses_online_voice(project, shortened) and not prompts.ask_ok_cancel(
                dialog, "Gửi câu gợi ý tới Microsoft Edge TTS để tạo bản nghe thử?", title="Nghe thử"
            ):
                return
            audio_preview.stop()

            def task(progress, cancel):
                def report(update):
                    progress(replace(update, stage="preview"))

                return preview_segment(project, timing.index, shortened, report, cancel, timing=timing)

            def ready(result):
                nonlocal measured_timing
                path, measured = result
                if active:
                    measured_timing = measured
                    audio_preview.play(path)
                    dialog.measured(measured)
                self.show_progress(Progress("preview", "Đã tạo bản nghe thử", detail=measured.error), "idle")

            self.run_task(task, ready, "preview", cancellable=True)

        def apply():
            current = self.session.segment(timing.index)
            if not self.runner.busy and current is not None and current.id == part.id and current.vietnamese == text:
                self.session.apply_segment_edits([(timing.index, 1, (shortened,))], selected=timing.index)
                if measured_timing is not None:
                    self.segment_timings[timing.index] = measured_timing
                    self.refresh_part_speed()
                error = measured_timing.error if measured_timing is not None else ""
                detail = error or "Dùng Kiểm tra độ dài để cập nhật các mốc còn lại."
                self.show_progress(
                    Progress("preview", "Đã áp dụng câu gợi ý", detail=detail), "waiting" if error else "idle"
                )

        def close(_result):
            nonlocal active
            active = False

        dialog.preview_requested.connect(preview)
        dialog.accepted.connect(apply)
        dialog.finished.connect(close)
        self.window.tools.push(dialog)

    def jump_to_segment(self, index):
        if self.session.project is None or self.runner.busy:
            return
        self.close_timing_report()
        self.review.select_row(index)
        self.show_page(StepId.REVIEW)
        self.selected = index
        self.show_part()
        self.review.editor.setFocus()

    # --- export ------------------------------------------------------------------------------------------

    def restore_output(self, project):
        if output_is_valid(project.last_export or None, dubbing_enabled=project.dubbing_enabled):
            self.export_dir = Path(project.last_export)
            self.export_page.show_output(self.export_dir)
            self.refresh_steps()

    def set_subtitle_only(self, enabled):
        project = self.session.project
        if project is None or self.runner.busy or project.dubbing_enabled == (not enabled):
            return
        self.store_edit()
        project.dubbing_enabled = not enabled
        self.close_timing_report()
        self.segment_timings.clear()
        self.clips_ready = False
        self.review_confirmed = False
        self.export_dir = None
        self.export_page.clear_output()
        if enabled:
            audio_preview.stop()
        elif self.provider_key in self.voice_catalog:
            self.change_voice(self.voice, save_preference=False)
        self.session.request_save()
        self.refresh_part_speed()
        self.refresh_summaries()
        self.show_review()
        self.restore_output(project)
        self.refresh_steps()
        self.controls()

    def export(self):
        self.store_edit()
        project = self.session.project
        if project is None or self.runner.busy:
            return
        if not self.state.export_ready:
            return
        dubbing = project.dubbing_enabled
        if dubbing and not self.state.dub_ready:
            self.load_provider_voices(save_preference=False, after=self.export)
            return
        folder = self.folders.output
        image = (
            "Video sẽ được mã hóa lại theo tùy chọn khung hình và phụ đề."
            if project.video_output.reencode
            else "Luồng hình gốc sẽ được sao chép."
        )
        if dubbing:
            details = (
                "Văn bản sẽ được gửi tới dịch vụ giọng đọc Microsoft Edge."
                if uses_online_voice(project)
                else "Giọng được tạo trên máy. Lần đầu có thể cần tải mô hình."
            )
            soundtrack = {
                "voice": "Bản xuất sẽ dùng lời Việt.",
                "original": "Bản xuất sẽ trộn lời Việt với âm thanh gốc, gồm cả lời thoại gốc.",
            }.get(project.audio_mix.mode, "Bản xuất sẽ trộn lời Việt với nền đã chọn.")
            message = (
                f"Dùng bản tiếng Việt đang hiển thị để tạo MP3, MP4, SRT và báo cáo kiểm tra?\n\n{details} {soundtrack}"
            )
        else:
            message = "Xuất MP4 và SRT tiếng Việt? Bản xuất sẽ giữ âm thanh gốc."
        if not prompts.ask_ok_cancel(self.window, f"{message}\n{image}\n\nLưu vào\n{folder}", title="Chốt bản dịch"):
            return
        # Confirming the translation for export is what marks the review step as complete.
        self.review_confirmed = True
        for part in project.segments:
            if part.vietnamese is not None:
                part.reviewed = True
        self.refresh_steps()
        timings, quality = [], []

        def task(progress, cancel):
            try:
                folder.mkdir(parents=True, exist_ok=True)
                return export_project(
                    project, folder, progress, cancel, on_timing=timings.append, on_quality=quality.append
                )
            except (PermissionError, FileNotFoundError) as error:
                raise PipelineError(
                    f"Không ghi được tệp. Hãy kiểm tra thư mục xuất trong Cài đặt.\n{folder}"
                ) from error

        def done(result):
            self.export_dir, fast = result
            project.last_export = str(self.export_dir)
            self.session.save_now()
            self.set_segment_timings(timings)
            self.clips_ready = dubbing
            self.refresh_steps()
            label = "Đã xuất MP3, MP4, SRT và báo cáo" if dubbing else "Đã xuất MP4 giữ tiếng gốc và phụ đề SRT"
            self.show_progress(
                Progress("export", label, 1, "Các tệp nằm trong thư mục kết quả."),
                "done",
            )
            self.export_page.show_output(self.export_dir, quality[0] if quality else None)
            if fast:
                times = ", ".join(format_timestamp(value) for value in fast[:8])
                extra = "…" if len(fast) > 8 else ""
                prompts.info(
                    self.window,
                    f"Có {len(fast)} đoạn được đọc ở tốc độ tối đa để khớp hình. Mốc thời gian: {times}{extra}.",
                    "Đã xuất",
                )

        self.run_task(
            task, done, "voice" if dubbing else "export", cancellable=True, hint=VOICE_HINT if dubbing else None
        )
