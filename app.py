from __future__ import annotations

from runtime import use_bundled_vc_runtime

# Must precede tkinter and every other native import; see use_bundled_vc_runtime.
use_bundled_vc_runtime()

from dataclasses import replace
import json
import logging
import os
from pathlib import Path
from queue import Empty, Queue
import shutil
import subprocess
import sys
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import winsound
from uuid import uuid4

from folder_settings import FolderSettings
from pipeline import (
    DATA, MAX_TEMPO, MIN_TEMPO, TRANSLATORS, PipelineError, Progress, Project, Segment, check_voice_timing,
    create_project, effective_speed, export_project, format_speed, preview_source, preview_voice,
    regenerate_segment, segment_deadline, transcribe, translate, youtube_url,
)
from runtime import FileLock, TaskCancelled, check_cancel, format_timestamp
from translategemma import pending_downloads
from tts_providers import PROVIDERS
from ui_layout import Display, Flow, ScrollPage, enable_high_dpi, scrollbars, wrap_label


BG = "#eaf0f8"
PAPER = "#ffffff"
INK = "#15253f"
MUTED = "#4d607a"
ACCENT = "#2855cd"
LINE = "#d5dfef"
NAVY = "#132443"
SOFT = "#f3f6fc"
STAGES = (
    ("source", "Nguồn video"),
    ("transcribe", "Chép lời"),
    ("translate", "Dịch"),
    ("review", "Duyệt bản dịch"),
    ("voice", "Tạo giọng"),
    ("export", "Xuất tệp"),
)
LOG = logging.getLogger(__name__)
PROVIDER_KEYS = {provider.label: key for key, provider in PROVIDERS.items()}
GENDERS = {"male": "Nam", "female": "Nữ"}
SAMPLE_TEXT = "Xin chào, đây là bản nghe thử giọng lồng tiếng Việt."
TRANSLATOR_KEYS = {label: key for key, label in TRANSLATORS.items()}
TRANSLATOR_HINTS = {
    "gemma": "TranslateGemma 4B dịch theo ngữ cảnh ngay trên máy qua Ollama. Lần đầu tự cài Ollama và tải mô hình.",
    "m2m100": "M2M100 418M dịch nhanh trên CPU. Dùng khi Ollama không chạy được.",
}
VOICE_HINT = "Bạn có thể đổi bộ tạo giọng và thử lại."
INHERIT_SPEED = "Theo dự án"
SPEED_OPTIONS = {format_speed(i / 20): i / 20 for i in range(round(MIN_TEMPO * 20), round(MAX_TEMPO * 20) + 1)}
TRANSLATE_HINT = "Bạn có thể bấm Phân tích / dịch tiếp để thử lại. Nếu Ollama không chạy được, chọn M2M100 ở Bộ dịch."


def load_voice_setting():
    try:
        data = json.loads((DATA / "voice-settings.json").read_text(encoding="utf-8"))
        key, voice = data["provider"], data["voice"]
        if key in PROVIDERS and isinstance(voice, str):
            return key, voice
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return "v3turbo", ""


def load_translator_setting():
    try:
        key = json.loads((DATA / "translator-settings.json").read_text(encoding="utf-8"))["translator"]
        if key in TRANSLATORS:
            return key
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return "gemma"


class Studio:
    MINIMUM = (360, 270)

    def __init__(self, root, offset=0):
        self.root = root
        self.offset = offset
        self.folders = FolderSettings.load()
        self.project = None
        self.timing_report = None
        self.project_lock = None
        self.previews = DATA / "speech-previews" / str(os.getpid())
        self.selected = None
        self.events = Queue()
        self.busy = False
        self.save_timer = None
        self.export_dir = None
        self.current_callback = None
        self.cancel_signal = None
        self.interrupted_project = None
        self.stage = ""
        self.stage_state = ""
        self.operation = None
        self.started_at = None
        self.url = tk.StringVar()
        self.mode = tk.StringVar(value="Cân bằng")
        self.translator = tk.StringVar(value=TRANSLATORS[load_translator_setting()])
        self.mode_hint = tk.StringVar(value=self.hint_text())
        initial_provider, initial_voice = load_voice_setting()
        self.provider = tk.StringVar(value=PROVIDERS[initial_provider].label)
        self.voice = tk.StringVar(value=initial_voice)
        self.gender = tk.StringVar(value="Tất cả")
        self.region = tk.StringVar(value="Tất cả")
        self.voice_catalog = {key: PROVIDERS[key].voices(None) for key in ("edge", "piper")}
        self.status = tk.StringVar()
        self.detail = tk.StringVar()
        self.percent = tk.StringVar()
        self.elapsed = tk.StringVar()
        self.save_status = tk.StringVar()
        self.result = tk.StringVar()
        self.title = tk.StringVar(value="Chưa có bản dịch")
        self.metadata = tk.StringVar()
        self.part_label = tk.StringVar(value="Chưa chọn đoạn")
        self.pause_label = tk.StringVar()
        self.project_speed = tk.StringVar(value=format_speed(1))
        self.part_speed = tk.StringVar(value=INHERIT_SPEED)
        root.title("Lồng tiếng Việt")
        self.display = Display(root)
        self.px = self.display.px
        self.space = self.display.spacing
        self.display.size_window(root, (1150, 750), self.MINIMUM, offset=offset)
        root.configure(background=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.build()
        root.bind("<Configure>", self.fit_display, add="+")
        self.refresh_voices()
        self.show_progress(Progress("", "Sẵn sàng", detail="Dán link YouTube hoặc chọn video trên máy."), "idle")
        self.controls()
        self.link_entry.focus_set()
        self.poll_timer = root.after(100, self.poll)
        root.bind("<Destroy>", self.stop_polling, add="+")

    def stop_polling(self, event):
        if event.widget is self.root and self.poll_timer is not None:
            self.root.after_cancel(self.poll_timer)
            self.poll_timer = None

    def fit_display(self, event):
        if event.widget is self.root and self.display.refresh():
            self.display.set_minimum(self.root, self.MINIMUM)
            self.style_dimensions()
            for frame, spacing in self.padded_frames.items():
                frame.configure(padding=self.space(*spacing))
            self.resize_table_columns()
            self.fit_panes()
            for box in self.choice_fields:
                self.fit_choices(box)
            for flow in self.flows:
                if flow.winfo_exists():
                    flow.after_idle(flow.reflow)

    def style_dimensions(self):
        px = self.px
        style = self.style
        style.configure("TButton", padding=self.space(10, 5))
        style.configure("Compact.TButton", padding=self.space(8, 3))
        style.configure("TEntry", padding=px(5))
        style.configure("TCombobox", padding=px(4), arrowsize=px(14))
        style.configure("Treeview", rowheight=self.display.fonts["body"].metrics("linespace") + px(9))
        style.configure("Treeview.Heading", padding=self.space(5, 5))
        style.configure("Horizontal.TProgressbar", thickness=px(8))
        for name in ("Vertical", "Horizontal"):
            style.configure(f"{name}.TScrollbar", arrowsize=px(12))

    def build(self):
        self.flows = []
        self.choice_fields = {}
        self.padded_frames = {}
        self.style = style = ttk.Style(self.root)
        fonts = self.display.fonts
        style.theme_use("clam")
        style.configure(".", font=fonts["body"], foreground=INK)
        style.configure("Treeview", font=fonts["body"])
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=PAPER)
        style.configure("Header.TFrame", background=NAVY)
        style.configure("TLabel", background=BG, foreground=INK)
        style.configure("Muted.TLabel", background=BG, foreground=MUTED)
        style.configure("Card.TLabel", background=PAPER, foreground=INK)
        style.configure("MutedCard.TLabel", background=PAPER, foreground=MUTED)
        style.configure("Title.TLabel", background=NAVY, foreground=PAPER, font=fonts["title"])
        style.configure("Section.TLabel", background=PAPER, foreground=INK, font=fonts["section"])
        style.configure("Activity.TLabel", background=PAPER, foreground=INK, font=fonts["activity"])
        style.configure("Percent.TLabel", background=PAPER, foreground=ACCENT, font=fonts["activity"])
        style.configure("TButton", background=SOFT, bordercolor=LINE, focuscolor=ACCENT)
        style.map("TButton", background=[("active", "#e5edff")], foreground=[("disabled", "#657997")])
        style.configure("Header.TButton", foreground=PAPER, background="#263c62", bordercolor="#455d84")
        style.map("Header.TButton", background=[("active", "#3c5683")], foreground=[("disabled", "#a6b9d9")])
        style.configure("Primary.TButton", foreground=PAPER, background=ACCENT, bordercolor=ACCENT)
        style.map("Primary.TButton", foreground=[("disabled", "#617493"), ("!disabled", PAPER)],
                  background=[("disabled", "#e7edf7"), ("active", "#2046ab"), ("!disabled", ACCENT)])
        style.configure("TEntry", fieldbackground=PAPER, bordercolor=LINE)
        style.configure("TCombobox", bordercolor=LINE)
        style.configure("Treeview", background=PAPER, fieldbackground=PAPER, bordercolor=LINE)
        style.configure("Treeview.Heading", background="#eaf0fb", font=fonts["body"])
        style.map("Treeview", background=[("selected", "#dce8ff")], foreground=[("selected", INK)])
        style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor="#e6edfa",
                        bordercolor=PAPER, lightcolor=ACCENT, darkcolor=ACCENT)
        self.style_dimensions()

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)
        header = self.flow(self.root, style="Toolbar.Header.TFrame", gap=8, inset=28)
        self.pad_frame(header, 14, 8)
        header.grid(row=0, column=0, sticky="ew")
        header.add(ttk.Label(header, text="Lồng tiếng Việt", style="Title.TLabel"), grow=1)
        self.new_window_button = ttk.Button(header, text="Cửa sổ mới", command=self.open_new_window,
                                            style="Header.TButton")
        self.settings_button = ttk.Button(header, text="Cài đặt", command=self.open_settings, style="Header.TButton")
        self.recent_button = ttk.Button(header, text="Mở dự án", command=self.open_recent, style="Header.TButton")
        for button in (self.new_window_button, self.settings_button, self.recent_button):
            header.add(button)

        self.page = ScrollPage(self.root, BG, style="Page.TFrame")
        self.pad_frame(self.page.body, 12, 9)
        self.page.grid(row=1, column=0, sticky="nsew")
        outer = self.page.body
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)
        self.build_source(outer)
        self.build_activity(outer)
        self.build_review(outer)
        self.build_export(outer)

    def flow(self, parent, *, style="Card.TFrame", gap=6, inset=0):
        flow = Flow(parent, self.display, style=style, gap=gap, inset=inset)
        self.flows.append(flow)
        return flow

    def pad_frame(self, frame, x, y):
        frame.configure(padding=self.space(x, y))
        self.padded_frames[frame] = (x, y)

    def section(self, parent):
        panel = ttk.Frame(parent, style="Section.Card.TFrame")
        self.pad_frame(panel, 12, 8)
        return panel

    def choice(self, parent, label, variable, values, callback):
        field = ttk.Frame(parent, style="Card.TFrame")
        field.columnconfigure(0, weight=1)
        ttk.Label(field, text=label, style="Card.TLabel").grid(row=0, column=0, sticky="w")
        control = ttk.Combobox(field, textvariable=variable, values=values, state="readonly",
                              font=self.display.fonts["body"])
        control.grid(row=1, column=0, sticky="ew", pady=(self.px(2), 0))
        control.bind("<<ComboboxSelected>>", callback)
        self.choice_fields[control] = variable
        self.fit_choices(control)
        return field, control

    def fit_choices(self, control):
        body = self.display.fonts["body"]
        values = (*control["values"], self.choice_fields[control].get())
        width = max(body.measure(value) for value in values)
        # The Tk entry reports width in zero characters and reserves its own arrow.
        width = min(width, self.px(275))
        unit = max(1, body.measure("0"))
        control.configure(width=max(7, (width + unit - 1) // unit + 1))

    def build_source(self, parent):
        source = self.section(parent)
        source.grid(row=0, column=0, sticky="ew", pady=(0, self.px(7)))
        source.columnconfigure(0, weight=1)
        row = self.flow(source)
        row.grid(row=0, column=0, sticky="ew")
        link = ttk.Frame(row, style="Card.TFrame")
        link.columnconfigure(0, weight=1)
        ttk.Label(link, text="Link video YouTube", style="Activity.TLabel").grid(row=0, column=0, sticky="w")
        self.link_entry = ttk.Entry(link, textvariable=self.url, width=25, font=self.display.fonts["body"])
        self.link_entry.grid(row=1, column=0, sticky="ew", pady=(self.px(2), 0))
        self.link_entry.bind("<Return>", lambda _event: self.start_youtube())
        row.add(link, grow=3)
        self.youtube_button = ttk.Button(row, text="Tải và dịch", command=self.start_youtube, style="Primary.TButton")
        self.local_button = ttk.Button(row, text="Chọn video trên máy…", command=self.start_local)
        row.add(self.youtube_button)
        row.add(self.local_button)
        mode, self.mode_box = self.choice(row, "Chế độ xử lý", self.mode, ("Cân bằng", "Nhanh"), self.change_mode)
        translator, self.translator_box = self.choice(row, "Bộ dịch", self.translator, tuple(TRANSLATORS.values()),
                                                      self.change_translator)
        row.add(mode)
        row.add(translator)
        self.mode_hint_label = ttk.Label(source, textvariable=self.mode_hint, style="MutedCard.TLabel", justify="left")
        self.mode_hint_label.grid(row=1, column=0, sticky="ew", pady=(self.px(4), 0))
        wrap_label(self.mode_hint_label, source, lambda: self.px(24))

    def build_export(self, parent):
        export = self.section(parent)
        export.grid(row=3, column=0, sticky="ew", pady=(self.px(7), 0))
        export.columnconfigure(0, weight=1)
        self.build_voice_controls(export)
        actions = self.flow(export)
        actions.grid(row=1, column=0, sticky="ew", pady=(self.px(6), 0))
        self.retry_button = ttk.Button(actions, text="Phân tích / dịch tiếp", command=self.retry)
        self.part_voice_button = ttk.Button(actions, text="Nghe đoạn Việt", command=self.play_voice)
        self.regenerate_button = ttk.Button(actions, text="Tạo lại giọng", command=lambda: self.play_voice(regenerate=True))
        self.cancel_button = ttk.Button(actions, text="Hủy tác vụ", command=self.cancel_task)
        self.folder_button = ttk.Button(actions, text="Mở kết quả", command=self.open_results)
        self.export_button = ttk.Button(actions, text="Chốt bản dịch và xuất…", style="Primary.TButton", command=self.export)
        for button in (self.retry_button, self.part_voice_button, self.regenerate_button, self.cancel_button,
                       self.folder_button, self.export_button):
            actions.add(button, grow=1)
        self.output_path = ttk.Label(export, textvariable=self.result, style="MutedCard.TLabel", justify="left")
        self.output_path.grid(row=2, column=0, sticky="ew", pady=(self.px(4), 0))
        self.output_path.grid_remove()
        wrap_label(self.output_path, export, lambda: self.px(24))

    def build_review(self, parent):
        self.review = review = self.section(parent)
        review.grid(row=2, column=0, sticky="nsew")
        review.columnconfigure(0, weight=1)
        review.rowconfigure(2, weight=1)
        self.project_title = ttk.Label(review, textvariable=self.title, style="Section.TLabel", justify="left")
        self.project_title.grid(row=0, column=0, sticky="ew")
        metadata = ttk.Label(review, textvariable=self.metadata, style="MutedCard.TLabel", justify="left")
        metadata.grid(row=1, column=0, sticky="ew", pady=(self.px(2), self.px(5)))
        for label in (self.project_title, metadata):
            wrap_label(label, review, lambda: self.px(24))

        self.panes = panes = tk.PanedWindow(review, orient="horizontal", bg=LINE, borderwidth=0,
                                           sashwidth=self.px(5), sashrelief="flat", showhandle=False)
        panes.grid(row=2, column=0, sticky="nsew")
        self.left_pane = left = ttk.Frame(panes, style="Card.TFrame")
        self.right_pane = right = ttk.Frame(panes, style="Card.TFrame")
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)
        left.grid_propagate(False)
        self.table = ttk.Treeview(left, columns=("time", "vi"), show="headings", selectmode="browse", height=4)
        self.table.heading("time", text="Bắt đầu", anchor="w")
        self.table.heading("vi", text="Bản dịch tiếng Việt", anchor="w")
        self.resize_table_columns()
        self.table.tag_configure("alternate", background="#f5f8fd")
        self.table.tag_configure("pending", foreground="#876015")
        self.table.grid(row=0, column=0, sticky="nsew")
        self.table_scroll = scrollbars(left, self.table, horizontal=True)
        self.table.bind("<<TreeviewSelect>>", self.select_part)
        self.table_empty = ttk.Label(left, text="Lời thoại sẽ hiện ở đây sau khi phân tích.",
                                     style="MutedCard.TLabel", justify="center", anchor="center")
        self.table_empty.place(relx=.48, rely=.52, relwidth=.9, anchor="center")
        wrap_label(self.table_empty, left, lambda: self.px(44))

        right.columnconfigure(0, weight=1)
        right.rowconfigure(3, weight=1)
        actions = self.flow(right, gap=4)
        actions.grid(row=0, column=0, sticky="ew", pady=(0, self.px(3)))
        actions.add(ttk.Label(actions, text="Lời gốc", style="Activity.TLabel"))
        actions.add(ttk.Label(actions, textvariable=self.part_label, style="MutedCard.TLabel"), grow=1)
        self.play_button = ttk.Button(actions, text="Nghe gốc", command=self.play, style="Compact.TButton")
        self.skip_button = ttk.Button(actions, text="Bỏ qua đoạn", command=self.skip, style="Compact.TButton")
        actions.add(self.play_button)
        actions.add(self.skip_button)
        self.original = self.textbox(right, 1, 2, SOFT)
        self.original.configure(state="disabled")

        speeds = self.flow(right, gap=5)
        speeds.grid(row=2, column=0, sticky="ew")
        speeds.add(ttk.Label(speeds, text="Tiếng Việt", style="Activity.TLabel"), grow=1)
        rate, self.project_speed_box = self.choice(speeds, "Tốc độ dự án", self.project_speed,
                                                   tuple(SPEED_OPTIONS), self.change_speed)
        part, self.part_speed_box = self.choice(speeds, "Đoạn", self.part_speed,
                                               (INHERIT_SPEED, *SPEED_OPTIONS), self.change_speed)
        speeds.add(rate)
        speeds.add(part)

        self.editor = self.textbox(right, 3, 3, PAPER)
        self.editor.bind("<<Modified>>", self.edit)
        footer = self.flow(right, gap=6)
        footer.grid(row=4, column=0, sticky="ew")
        footer.add(ttk.Label(footer, textvariable=self.pause_label, style="MutedCard.TLabel"), grow=1)
        footer.add(ttk.Label(footer, textvariable=self.save_status, style="MutedCard.TLabel"))

        panes.add(left, stretch="always")
        panes.add(right, stretch="always")
        review.bind("<Configure>", self.fit_panes, add="+")
        for row in (actions, speeds, footer):
            row.bind("<Configure>", self.fit_panes, add="+")
        for variable, flow in ((self.part_label, actions), (self.pause_label, footer), (self.save_status, footer)):
            variable.trace_add("write", lambda *_args, row=flow: row.after_idle(row.reflow))

    def fit_panes(self, _event=None):
        width = self.review.winfo_width()
        if width <= 1:
            return
        stacked = width < self.px(640)
        orientation = "vertical" if stacked else "horizontal"
        panes, left, right = self.panes, self.left_pane, self.right_pane
        sash = self.px(5)
        table_height = self.table.winfo_reqheight() + self.table_scroll.winfo_reqheight()
        table_width = self.px(330)
        if (table_width, table_height) != (int(left["width"] or 0), int(left["height"] or 0)):
            left.configure(width=table_width, height=table_height)
        height = table_height + right.winfo_reqheight() + sash if stacked else max(
            table_height, right.winfo_reqheight())
        if str(panes["orient"]) != orientation:
            panes.forget(left)
            panes.forget(right)
            panes.configure(orient=orientation)
            panes.add(left, stretch="always")
            panes.add(right, stretch="always")
        if height != int(panes["height"] or 0) or sash != int(panes["sashwidth"]):
            panes.configure(height=height, sashwidth=sash)
        for pane, minimum in ((left, self.px(175)), (right, self.px(365))):
            size = (table_height if pane is left else right.winfo_reqheight()) if stacked else minimum
            if int(panes.panecget(pane, "minsize")) != size:
                panes.paneconfigure(pane, minsize=size)

    def resize_table_columns(self):
        body = self.display.fonts["body"]
        time = body.measure("000:00.0") + self.px(16)
        self.table.column("time", width=time, minwidth=time, stretch=False)
        size = self.table_text_width(self.row_values(part)[1] for part in self.project.segments) if self.project else 0
        width = max(self.px(240), size)
        self.table.column("vi", width=width, minwidth=width)

    def table_text_width(self, texts):
        measure = self.display.fonts["body"].measure
        return min(self.px(4096), max(map(measure, texts), default=0) + self.px(16))

    def build_voice_controls(self, parent):
        panel = self.flow(parent)
        panel.grid(row=0, column=0, sticky="ew")
        boxes = (
            ("Bộ tạo giọng", self.provider, tuple(PROVIDER_KEYS), 1, self.change_provider),
            ("Giọng đọc", self.voice, (), 2, self.change_voice),
            ("Giới tính", self.gender, (), 0, self.filter_voices),
            ("Vùng miền", self.region, (), 0, self.filter_voices),
        )
        widgets = []
        for label, value, values, grow, callback in boxes:
            field, control = self.choice(panel, label, value, values, callback)
            panel.add(field, grow=grow)
            widgets.append(control)
        self.provider_box, self.voice_box, self.gender_box, self.region_box = widgets
        self.voice_load_button = ttk.Button(panel, text="Nạp giọng", command=self.load_provider_voices)
        self.sample_button = ttk.Button(panel, text="Nghe mẫu", command=lambda: self.play_voice(sample=True))
        self.timing_button = ttk.Button(panel, text="Kiểm tra độ dài", command=self.check_timing)
        for button in (self.voice_load_button, self.sample_button, self.timing_button):
            panel.add(button)
        self.voice_flow = panel

    def build_activity(self, parent):
        panel = self.section(parent)
        panel.grid(row=1, column=0, sticky="ew", pady=(0, self.px(7)))
        panel.columnconfigure(0, weight=1)
        rail = self.flow(panel, gap=4)
        rail.grid(row=0, column=0, sticky="ew", pady=(0, self.px(5)))
        self.steps = {}
        for stage, name in STAGES:
            step = tk.Frame(rail, background=SOFT, padx=self.px(6), pady=self.px(3))
            step.columnconfigure(0, weight=1)
            heading = tk.Label(step, text=name, font=self.display.fonts["step"], anchor="w", padx=0, pady=0)
            heading.grid(row=0, column=0, sticky="ew")
            state = tk.Label(step, text="Chưa bắt đầu", font=self.display.fonts["state"], anchor="w", padx=0, pady=0)
            state.grid(row=1, column=0, sticky="ew")
            rail.add(step, grow=1)
            self.steps[stage] = (step, heading, state)

        activity = ttk.Frame(panel, style="Card.TFrame")
        activity.grid(row=1, column=0, sticky="ew")
        activity.columnconfigure(0, weight=1)
        self.paired_labels(activity, self.status, self.percent, "Activity.TLabel", "Percent.TLabel")
        self.progress = ttk.Progressbar(panel)
        self.progress.grid(row=2, column=0, sticky="ew", pady=self.space(3, 3))
        self.progress_caption = ttk.Frame(panel, style="Card.TFrame")
        self.progress_caption.grid(row=3, column=0, sticky="ew")
        self.progress_caption.columnconfigure(0, weight=1)
        self.paired_labels(self.progress_caption, self.detail, self.elapsed, "MutedCard.TLabel", "MutedCard.TLabel")

    def paired_labels(self, parent, value, badge, style, badge_style):
        content = ttk.Frame(parent, style="Card.TFrame")
        content.grid(row=0, column=0, sticky="ew")
        content.columnconfigure(0, weight=1)
        label = ttk.Label(content, textvariable=value, style=style, justify="left")
        label.grid(row=0, column=0, sticky="ew")
        wrap_label(label, content)
        ttk.Label(parent, textvariable=badge, style=badge_style, anchor="e").grid(
            row=0, column=1, sticky="ne", padx=(self.px(6), 0))

    def textbox(self, parent, row, height, color):
        frame = ttk.Frame(parent, style="Card.TFrame")
        frame.grid(row=row, column=0, sticky="nsew", pady=(self.px(3), self.px(4)))
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        text = tk.Text(frame, height=height, width=15, wrap="word", undo=True, font=self.display.fonts["editor"],
                       padx=self.px(7), pady=self.px(3), fg=INK, bg=color, selectbackground="#dce8ff", relief="flat",
                       highlightthickness=1, highlightbackground=LINE, highlightcolor=ACCENT)
        text.grid(row=0, column=0, sticky="nsew")
        scrollbars(frame, text)
        return text

    def controls(self):
        selected = self.project is not None and self.selected is not None
        parts = self.project.segments if self.project else []
        pending = not parts or any(part.vietnamese is None for part in parts)
        voices_ready = bool(self.voice.get() and self.voice.get() in self.voice_box.cget("values"))
        part_ready = selected and bool((parts[self.selected].vietnamese or "").strip())
        dub_ready = not pending and voices_ready and any(part.vietnamese.strip() for part in parts) and not self.busy
        for widget in (self.link_entry, self.youtube_button, self.local_button, self.recent_button,
                       self.settings_button, self.table):
            widget.state(["disabled" if self.busy else "!disabled"])
        for box in (self.provider_box, self.voice_box, self.gender_box, self.region_box,
                    self.mode_box, self.translator_box):
            enabled = bool(box.cget("values")) and not self.busy
            box.configure(state="readonly" if enabled else "disabled")
        self.editor.configure(state="normal" if selected and not self.busy else "disabled")
        self.project_speed_box.configure(state="readonly" if self.project is not None and not self.busy else "disabled")
        self.part_speed_box.configure(state="readonly" if selected and not self.busy else "disabled")
        states = (
            (self.play_button, selected and not self.busy),
            (self.skip_button, selected and not self.busy),
            (self.voice_load_button, self.provider_key() not in self.voice_catalog and not self.busy),
            (self.sample_button, voices_ready and not self.busy),
            (self.part_voice_button, voices_ready and part_ready and not self.busy),
            (self.regenerate_button, voices_ready and part_ready and not self.busy),
            (self.cancel_button, self.busy and self.cancel_signal is not None and not self.cancel_signal.is_set()),
            (self.retry_button, self.project is not None and pending and not self.busy),
            (self.export_button, dub_ready),
            (self.timing_button, dub_ready),
        )
        for widget, enabled in states:
            widget.state(["!disabled" if enabled else "disabled"])

    def show_part(self):
        part = self.project.segments[self.selected] if self.selected is not None else None
        self.part_speed.set(format_speed(effective_speed(self.project, part))
                            if part is not None and part.speech_speed is not None else INHERIT_SPEED)
        self.part_label.set(f"{format_timestamp(part.start)} → {format_timestamp(part.end)}" if part else "Chưa chọn đoạn")
        if part:
            gap = max(0, segment_deadline(self.project, self.selected) - part.end)
            self.pause_label.set(f"Khoảng lặng sau: {format_timestamp(gap)}")
        else:
            self.pause_label.set("")
        for widget, text in ((self.original, part.original if part else ""),
                             (self.editor, (part.vietnamese or "") if part else "")):
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            widget.insert("1.0", text)
            widget.edit_reset()
            widget.edit_modified(False)
        self.original.configure(state="disabled")
        self.controls()

    def claim(self, project):
        lock_path = project.folder / ".open.lock"
        if self.project_lock is not None and self.project_lock.path == lock_path:
            return True
        lock = FileLock(lock_path)
        if not lock.acquire(blocking=False):
            return False
        self.release_project()
        self.project_lock = lock
        return True

    def release_project(self):
        lock, self.project_lock = self.project_lock, None
        if lock is not None:
            lock.release()

    def show_project(self, project):
        # New projects get a fresh folder; open_recent() refuses the ones open in other windows.
        self.claim(project)
        self.close_timing_report()
        self.project = project
        self.project_speed.set(format_speed(effective_speed(project)))
        self.selected = None
        self.table.delete(*self.table.get_children())
        key = project.provider_key if project.provider_key in PROVIDERS else "edge"
        self.select_provider(key, project.voice)
        self.title.set(project.title)
        name = project.title if len(project.title) <= 60 else project.title[:59] + "…"
        self.root.title(f"{name} · Lồng tiếng Việt")
        for index, part in enumerate(project.segments):
            self.table.insert("", "end", iid=str(index), values=self.row_values(part), tags=self.row_tags(part, index))
        self.resize_table_columns()
        if project.segments:
            self.table_empty.place_forget()
            self.selected = 0
            self.table.selection_set("0")
            self.table.focus("0")
        else:
            self.table_empty.place(relx=.48, rely=.52, relwidth=.9, anchor="center")
        self.save_status.set("Đã lưu trên máy")
        self.update_metadata()
        self.show_part()
        if key in self.voice_catalog:
            self.change_voice(None, save_preference=False)
        else:
            self.root.after_idle(lambda: self.load_provider_voices(save_preference=False)
                                 if self.project is project and self.provider_key() == key else None)

    def update_metadata(self):
        project = self.project
        name = "Chưa nhận diện"
        if project.language:
            from langcodes import Language

            name = Language.get(project.language).display_name("vi").capitalize()
            name = f"{name} ({project.language}, {project.confidence:.0%})"
        pending = sum(part.vietnamese is None for part in project.segments)
        suffix = f"  ·  {pending} đoạn chưa có bản dịch" if pending else ""
        self.metadata.set(f"Ngôn ngữ chính: {name}  ·  {format_timestamp(project.duration)}  ·  {len(project.segments)} đoạn{suffix}")

    @staticmethod
    def row_values(part):
        if part.vietnamese is None:
            text = "Chưa có bản dịch"
        elif not part.vietnamese.strip():
            text = "Đã bỏ qua"
        else:
            text = " ".join(part.vietnamese.split())
        return format_timestamp(part.start), text

    @staticmethod
    def row_tags(part, index):
        tags = ["alternate"] if index % 2 else []
        if part.vietnamese is None:
            tags.append("pending")
        return tuple(tags)

    def select_part(self, _event):
        selection = self.table.selection()
        if self.busy or not selection:
            return
        index = int(selection[0])
        if index != self.selected:
            self.store_edit()
            self.selected = index
            self.show_part()

    def edit(self, _event):
        if self.editor.edit_modified():
            self.editor.edit_modified(False)
            self.store_edit()

    def store_edit(self):
        if self.busy or self.selected is None:
            return
        part = self.project.segments[self.selected]
        new_text = self.editor.get("1.0", "end-1c")
        if new_text != part.vietnamese and (part.vietnamese is not None or new_text.strip()):
            self.update_part(new_text)

    def update_part(self, text):
        part = self.project.segments[self.selected]
        part.vietnamese = text
        values = self.row_values(part)
        self.table.item(str(self.selected), values=values, tags=self.row_tags(part, self.selected))
        if (width := self.table_text_width((values[1],))) > self.table.column("vi", "minwidth"):
            self.table.column("vi", width=width, minwidth=width)
        self.update_metadata()
        self.schedule_save()
        if self.stage == "export" or (
            self.stage == "translate" and all(part.vietnamese is not None for part in self.project.segments)
        ):
            self.show_review()
        self.controls()

    def skip(self):
        self.update_part("")
        self.show_part()

    def change_speed(self, event):
        if self.busy or self.project is None:
            return
        if event.widget is self.project_speed_box:
            self.project.speech_speed = SPEED_OPTIONS[self.project_speed.get()]
        elif self.selected is not None:
            self.project.segments[self.selected].speech_speed = SPEED_OPTIONS.get(self.part_speed.get())
        else:
            return
        had_report = self.close_timing_report()
        if had_report or self.stage == "export":
            self.show_review()
        self.schedule_save()

    def provider_key(self):
        return PROVIDER_KEYS[self.provider.get()]

    def select_provider(self, key, voice=""):
        self.provider.set(PROVIDERS[key].label)
        self.voice.set(voice)
        self.gender.set("Tất cả")
        self.region.set("Tất cả")
        self.refresh_voices()

    def refresh_voices(self):
        catalog = self.voice_catalog.get(self.provider_key(), ())
        genders = tuple(dict.fromkeys(GENDERS[v.gender] for v in catalog if v.gender in GENDERS))
        regions = tuple(dict.fromkeys(v.region for v in catalog if v.region))
        self.gender_box.configure(values=("Tất cả", *genders) if genders else ())
        self.region_box.configure(values=("Tất cả", *regions) if regions else ())
        matched = [
            voice for voice in catalog
            if (self.gender.get() == "Tất cả" or GENDERS.get(voice.gender) == self.gender.get())
            and (self.region.get() == "Tất cả" or voice.region == self.region.get())
        ]
        ids = tuple(voice.id for voice in matched)
        self.voice_box.configure(values=ids)
        if catalog and self.voice.get() not in ids:
            self.voice.set(next((voice.id for voice in matched if voice.default), ids[0] if ids else ""))
        for control in (self.voice_box, self.gender_box, self.region_box):
            self.fit_choices(control)
        self.voice_flow.after_idle(self.voice_flow.reflow)
        self.controls()

    def change_provider(self, _event):
        key = self.provider_key()
        preferred, voice = load_voice_setting()
        self.select_provider(key, voice if preferred == key else "")
        if key in self.voice_catalog:
            self.change_voice(None)
        else:
            self.load_provider_voices()

    def load_provider_voices(self, *, save_preference=True):
        key = self.provider_key()
        if self.busy or key in self.voice_catalog:
            return

        def task(progress, cancel):
            return PROVIDERS[key].voices(lambda detail: progress(Progress("preview", detail)), cancel)

        def ready(voices):
            self.voice_catalog[key] = voices
            self.refresh_voices()
            self.change_voice(None, save_preference=save_preference)
            self.show_progress(Progress("preview", f"Đã nạp {len(voices)} giọng đọc"), "idle")

        self.run(task, ready, "preview", cancellable=True, hint=VOICE_HINT)

    def filter_voices(self, _event):
        self.refresh_voices()
        self.change_voice(None)

    def change_voice(self, _event, *, save_preference=True):
        voice = self.voice.get()
        if not voice:
            return
        key = self.provider_key()
        if save_preference:
            target = DATA / "voice-settings.json"
            temp = target.with_name(f".voice-settings-{uuid4().hex}.tmp")
            try:
                temp.write_text(json.dumps({"provider": key, "voice": voice}, ensure_ascii=False), encoding="utf-8")
                temp.replace(target)
            except OSError:
                LOG.exception("Could not save voice settings")
            finally:
                temp.unlink(missing_ok=True)
        if self.project:
            if (key, voice) == (self.project.provider_key, self.project.voice):
                return
            self.project.tts_provider = key
            self.project.voice = voice
            self.schedule_save()
            if self.stage == "export":
                self.show_review()

    def translator_key(self):
        return TRANSLATOR_KEYS[self.translator.get()]

    def hint_text(self):
        mode = ("Chép lời nhanh hơn, có thể cần sửa nhiều hơn ở đoạn khó."
                if self.mode.get() == "Nhanh" else "Ưu tiên chất lượng chép lời và dịch.")
        return f"{mode} {TRANSLATOR_HINTS[self.translator_key()]}"

    def change_mode(self, _event):
        self.mode_hint.set(self.hint_text())

    def change_translator(self, _event):
        target = DATA / "translator-settings.json"
        temp = target.with_name(f".translator-settings-{uuid4().hex}.tmp")
        try:
            temp.write_text(json.dumps({"translator": self.translator_key()}), encoding="utf-8")
            temp.replace(target)
        except OSError:
            LOG.exception("Could not save translator settings")
        finally:
            temp.unlink(missing_ok=True)
        self.mode_hint.set(self.hint_text())

    def confirm_downloads(self, translator):
        """Asks before the one-time Ollama and model download. False means stop here."""
        if translator != "gemma":
            return True
        items = pending_downloads()
        if not items:
            return True
        choice = messagebox.askyesnocancel(
            "Tải TranslateGemma", "Lần đầu dùng TranslateGemma 4B cần tải về máy, chỉ một lần:\n\n"
            + "\n".join(f"• {item}" for item in items)
            + "\n\nCó: tải ngay.  Không: dùng M2M100 cho video này.  Hủy bỏ: không làm gì.", parent=self.root)
        if choice is None:
            return False
        if not choice:
            self.translator.set(TRANSLATORS["m2m100"])
            self.mode_hint.set(self.hint_text())
        return True

    def schedule_save(self):
        self.save_status.set("Đang lưu…")
        if self.save_timer is not None:
            self.root.after_cancel(self.save_timer)
        self.save_timer = self.root.after(350, self.save_draft)

    def save_draft(self):
        if self.save_timer is not None:
            self.root.after_cancel(self.save_timer)
            self.save_timer = None
        if self.project:
            try:
                self.project.save()
            except Exception:
                LOG.exception("Could not save draft")
                self.save_status.set("Chưa lưu được")
                messagebox.showerror("Lồng tiếng Việt", "Không lưu được bản chỉnh sửa. Hãy kiểm tra dung lượng ổ đĩa.")
                return False
            self.save_status.set("Đã lưu trên máy")
        return True

    def close(self):
        if self.busy:
            messagebox.showinfo("Lồng tiếng Việt", "Hãy đợi thao tác hiện tại hoàn tất trước khi đóng.")
            return
        self.store_edit()
        if self.save_draft():
            winsound.PlaySound(None, 0)
            self.release_project()
            shutil.rmtree(self.previews, ignore_errors=True)
            self.root.destroy()

    def start_youtube(self):
        if self.busy:
            return
        try:
            url = youtube_url(self.url.get())
        except PipelineError as error:
            messagebox.showwarning("Lồng tiếng Việt", str(error))
            return
        self.start_project(url, False)

    def start_local(self):
        path = filedialog.askopenfilename(title="Chọn video gốc", filetypes=[
            ("Video", "*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.ts *.wmv"), ("Tất cả tệp", "*.*"),
        ])
        if path:
            self.start_project(path, True)

    def start_project(self, origin, is_local):
        rapid = self.mode.get() == "Nhanh"
        translator = self.translator_key()
        if not self.confirm_downloads(translator):
            return
        workspace = self.folders.workspace
        key, voice = self.provider_key(), self.voice.get()
        self.interrupted_project = None

        def task(progress, cancel):
            project = create_project(origin, is_local, progress, workspace=workspace)
            project.tts_provider, project.voice = key, voice
            project.save()
            # From here a cancel keeps the downloaded video: the saved project can resume later.
            self.interrupted_project = project
            check_cancel(cancel)
            return self.analyze(project, progress, rapid=rapid, translator=translator, cancel=cancel)

        self.run(task, self.analyzed, "source", cancellable=True, hint=TRANSLATE_HINT)

    @staticmethod
    def analyze(project, progress, *, rapid=False, translator="gemma", cancel=None):
        notes = []
        try:
            if not project.segments:
                transcribe(project, progress, rapid=rapid, cancel=cancel)
            notes = translate(project, progress, rapid=rapid, translator=translator, cancel=cancel)
        except TaskCancelled:
            raise
        except Exception as error:
            LOG.exception("Analysis failed")
            text = str(error) if isinstance(error, PipelineError) else (
                "Phân tích bị gián đoạn. Bạn có thể thử lại từ dự án đã lưu."
            )
            return project, text, notes
        return project, "", notes

    def analyzed(self, result):
        project, error, notes = result
        self.export_dir = None
        self.result.set("")
        self.output_path.grid_remove()
        self.show_project(project)
        if error:
            self.show_progress(Progress(self.stage, "Cần xử lý thêm",
                                       detail="Dự án đã lưu. Bạn có thể tiếp tục phân tích hoặc dịch."), "error")
            messagebox.showwarning("Lồng tiếng Việt", "\n\n".join([error, *notes]), parent=self.root)
            return
        if not project.segments:
            self.show_progress(Progress("transcribe", "Chờ chép lời",
                                       detail="Bấm Phân tích / dịch tiếp để tạo bản nháp."), "waiting")
        elif any(part.vietnamese is None for part in project.segments):
            self.show_progress(Progress("translate", "Còn đoạn chưa dịch",
                                       detail="Bạn có thể dịch tiếp hoặc nhập tiếng Việt trực tiếp."), "waiting")
        else:
            self.show_review()
        if notes:
            messagebox.showwarning("Lồng tiếng Việt", "\n\n".join(notes), parent=self.root)

    def show_review(self):
        self.show_progress(Progress("review", "Bản nháp sẵn sàng để duyệt",
                                   detail="Sửa tiếng Việt theo từng đoạn rồi bấm Chốt bản dịch và xuất."), "waiting")

    def retry(self):
        project = self.project
        rapid = self.mode.get() == "Nhanh"
        translator = self.translator_key()
        if not self.confirm_downloads(translator):
            return
        stage = "translate" if project.segments else "transcribe"
        self.run(lambda progress, cancel: self.analyze(project, progress, rapid=rapid, translator=translator,
                                                      cancel=cancel),
                 self.analyzed, stage, cancellable=True, hint=TRANSLATE_HINT)

    def open_results(self):
        folder = self.export_dir if self.export_dir and self.export_dir.is_dir() else self.folders.output
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(folder)
        except OSError:
            LOG.exception("Could not open result folder")
            messagebox.showerror("Lồng tiếng Việt", f"Không mở được thư mục kết quả.\n{folder}", parent=self.root)

    def open_settings(self):
        if self.busy:
            return
        window, panel = self.dialog("Cài đặt thư mục", (620, 285), (300, 205), modal=True, scroll=True)
        panel.columnconfigure(0, weight=1)
        workspace = tk.StringVar(window, value=str(self.folders.workspace))
        output = tk.StringVar(window, value=str(self.folders.output))

        def choose(value, label):
            current = Path(value.get())
            selected = filedialog.askdirectory(
                parent=window, title=label, mustexist=True,
                initialdir=str(current if current.is_dir() else current.parent),
            )
            if selected:
                value.set(str(Path(selected)))

        fields = (
            ("Thư mục làm việc", "Video nguồn, bản nháp và âm thanh của các dự án mới.", workspace),
            ("Thư mục xuất MP3/MP4", "Mỗi lần xuất tạo một thư mục con chứa hai tệp kết quả.", output),
        )
        for row, (label, detail, value) in enumerate(fields):
            ttk.Label(panel, text=label, style="Activity.TLabel").grid(
                row=row * 3, column=0, columnspan=2, sticky="w")
            ttk.Entry(panel, textvariable=value, state="readonly", width=12, font=self.display.fonts["body"]).grid(
                row=row * 3 + 1, column=0, sticky="ew", pady=self.space(4, 2))
            ttk.Button(panel, text="Chọn…", command=lambda v=value, text=label: choose(v, text)).grid(
                row=row * 3 + 1, column=1, padx=(self.px(8), 0))
            caption = ttk.Label(panel, text=detail, style="MutedCard.TLabel", justify="left")
            caption.grid(row=row * 3 + 2, column=0, columnspan=2, sticky="ew", pady=(0, self.px(10)))
            wrap_label(caption, panel, lambda: self.px(24))

        def save():
            settings = self.folders.change(Path(workspace.get()), Path(output.get()))
            try:
                for folder in (settings.workspace, settings.output):
                    folder.mkdir(parents=True, exist_ok=True)
                settings.save()
            except OSError:
                LOG.exception("Could not save folder settings")
                messagebox.showerror("Cài đặt thư mục", "Không lưu được. Hãy kiểm tra quyền ghi thư mục.", parent=window)
                return
            if settings.output != self.folders.output:
                self.export_dir = None
                self.result.set("")
                self.output_path.grid_remove()
            self.folders = settings
            window.destroy()

        buttons = ttk.Frame(panel, style="Card.TFrame")
        buttons.grid(row=6, column=0, columnspan=2, sticky="e")
        ttk.Button(buttons, text="Hủy", command=window.destroy).grid(row=0, column=0, padx=(0, self.px(8)))
        ttk.Button(buttons, text="Lưu cài đặt", command=save, style="Primary.TButton").grid(row=0, column=1)

    def dialog(self, title, preferred, minimum, *, modal=False, scroll=False):
        window = tk.Toplevel(self.root)
        window.title(title)
        if modal:
            window.transient(self.root)
        self.display.size_window(window, preferred, minimum, parent=self.root)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(0, weight=1)
        if scroll:
            page = ScrollPage(window, PAPER, style="Card.TFrame", padding=self.space(12, 10))
            page.grid(row=0, column=0, sticky="nsew")
            panel = page.body
        else:
            panel = ttk.Frame(window, style="Card.TFrame", padding=self.space(12, 10))
            panel.grid(row=0, column=0, sticky="nsew")
        window.bind("<Escape>", lambda _event: window.destroy())
        if modal:
            window.grab_set()
        return window, panel

    @staticmethod
    def table_frame(parent, row, columns, height):
        frame = ttk.Frame(parent, style="Card.TFrame")
        frame.grid(row=row, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse", height=height)
        tree.grid(row=0, column=0, sticky="nsew")
        scrollbars(frame, tree, horizontal=True)
        return tree

    def open_new_window(self):
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        script = Path(__file__).resolve()
        try:
            subprocess.Popen([str(pythonw if pythonw.is_file() else sys.executable), "-X", "utf8", str(script),
                              str(self.offset + 1)], cwd=str(script.parent), creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            LOG.exception("Could not open a new window")
            messagebox.showerror("Lồng tiếng Việt", "Không mở được cửa sổ mới.", parent=self.root)

    def open_recent(self):
        self.store_edit()
        if not self.save_draft():
            return
        paths = self.folders.recent_projects()
        if not paths:
            messagebox.showinfo("Lồng tiếng Việt", "Chưa có dự án đã lưu.")
            return
        window, panel = self.dialog("Mở dự án đã lưu", (640, 370), (300, 200), modal=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=1)
        tree = self.table_frame(panel, 0, ("title", "language"), 5)
        tree.heading("title", text="Video")
        tree.heading("language", text="Ngôn ngữ")
        projects = {}
        for path in paths:
            try:
                project = Project.load(path)
            except Exception:
                LOG.exception("Could not read %s", path)
                continue
            key = str(len(projects))
            projects[key] = project
            tree.insert("", "end", iid=key, values=(project.title, project.language or "—"))
        title_width = max(self.px(230), self.table_text_width(project.title for project in projects.values()))
        tree.column("title", width=title_width, minwidth=title_width)
        language_width = self.table_text_width(("Ngôn ngữ", *(p.language or "—" for p in projects.values())))
        tree.column("language", width=language_width, minwidth=language_width, stretch=False)

        def open_selected(_event=None):
            if tree.selection():
                project = projects[tree.selection()[0]]
                if not self.claim(project):
                    messagebox.showinfo("Lồng tiếng Việt", "Dự án này đang mở ở cửa sổ khác. Hãy dùng cửa sổ đó.",
                                        parent=window)
                    return
                window.destroy()
                self.elapsed.set("")
                self.analyzed((project, "", []))

        tree.bind("<Double-1>", open_selected)
        tree.bind("<Return>", open_selected)
        ttk.Button(panel, text="Mở dự án đã chọn", command=open_selected).grid(
            row=1, column=0, sticky="e", pady=(self.px(8), 0))
        if projects:
            first = next(iter(projects))
            tree.selection_set(first)
            tree.focus(first)
            tree.focus_set()

    def play(self):
        project = self.project
        part = project.segments[self.selected]
        preview = project.folder / "preview.wav"
        winsound.PlaySound(None, 0)

        def task(progress):
            progress(Progress("preview", "Đang chuẩn bị âm thanh gốc"))
            preview_source(project, part, preview)
            return preview

        def ready(path):
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            self.show_progress(Progress("preview", f"Đã mở đoạn gốc từ {format_timestamp(part.start)}"), "idle")

        self.run(task, ready, "preview")

    def play_voice(self, *, sample=False, regenerate=False):
        self.store_edit()
        key, voice = self.provider_key(), self.voice.get()
        if sample:
            speed = effective_speed(self.project) if self.project is not None else 1.0
            project = Project(self.previews, "Nghe giọng mẫu", "", voice=voice, tts_provider=key, speech_speed=speed)
            original = Segment(0, 0, "", SAMPLE_TEXT)
        else:
            project = replace(self.project, voice=voice, tts_provider=key)
            original = self.project.segments[self.selected]
        part = regenerate_segment(project, original) if regenerate else original
        winsound.PlaySound(None, 0)

        def task(progress, cancel):
            project.folder.mkdir(parents=True, exist_ok=True)
            return preview_voice(project, part, lambda update: progress(replace(update, stage="preview")), cancel)

        def ready(path):
            if regenerate:
                original.tts_revisions = part.tts_revisions
                self.save_draft()
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            status = "Đã tạo lại giọng cho đoạn đã chọn" if regenerate else "Đã mở bản nghe thử"
            self.show_progress(Progress("preview", status), "idle")

        self.run(task, ready, "preview", cancellable=True, hint=VOICE_HINT)

    def close_timing_report(self):
        window, self.timing_report = self.timing_report, None
        if window is not None and window.winfo_exists():
            window.destroy()
            return True
        return False

    def check_timing(self):
        project = self.project
        if PROVIDERS[project.provider_key].online and not messagebox.askokcancel(
            "Kiểm tra độ dài",
            "Ứng dụng sẽ dùng Microsoft Edge TTS để tạo âm thanh cho các câu chưa có trong bộ nhớ đệm. "
            "Bạn có muốn kiểm tra toàn bộ bản dịch?",
            parent=self.root,
        ):
            return
        self.close_timing_report()

        def task(progress, cancel):
            return check_voice_timing(project, lambda update: progress(replace(update, stage="preview")), cancel)

        def done(results):
            errors = sum(bool(result.error) for result in results)
            self.show_progress(Progress("preview", "Đã kiểm tra độ dài",
                                        detail=f"{errors}/{len(results)} đoạn cần chỉnh."), "idle")
            self.show_timing_report(project, results)

        self.run(task, done, "preview", cancellable=True, hint=VOICE_HINT)

    def show_timing_report(self, project, results):
        window, panel = self.dialog("Kiểm tra độ dài bản lồng tiếng", (700, 435), (320, 225), scroll=True)
        self.timing_report = window
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        errors = sum(bool(result.error) for result in results)
        heading = ttk.Label(panel, text=f"{errors} đoạn cần chỉnh · {len(results) - errors} đoạn khớp",
                            style="Section.TLabel", justify="left")
        heading.grid(row=0, column=0, sticky="ew", pady=(0, self.px(7)))
        wrap_label(heading, panel, lambda: self.px(24))
        tree = self.table_frame(panel, 1, ("time", "duration", "available", "status"), 4)
        for column, label, sample in (
            ("time", "Mốc", "000:00.0"), ("duration", "Đọc ở 1×", "000:00.0"),
            ("available", "Khung có thể dùng", "000:00.0"), ("status", "Kết quả", "Cần kiểm tra"),
        ):
            tree.heading(column, text=label, anchor="w")
            width = self.table_text_width((label, sample))
            tree.column(column, width=width, minwidth=width, anchor="w", stretch=column == "status")
        tree.tag_configure("problem", background="#ffe7e7", foreground="#9f2323")
        details = {}
        for result in sorted(results, key=lambda item: not item.error):
            key = str(result.index)
            part = project.segments[result.index]
            if result.error:
                status = "Cần rút gọn" if result.too_long else "Cần kiểm tra"
            else:
                status = f"Khớp ở {format_speed(result.speed)}"
            duration = format_timestamp(result.duration) if result.duration is not None else "—"
            tree.insert("", "end", iid=key, values=(
                format_timestamp(part.start), duration, format_timestamp(result.available), status,
            ), tags=("problem",) if result.error else ())
            details[key] = result.error

        instruction = "Bấm đúp vào dòng cần sửa để mở đúng đoạn, rồi kiểm tra lại sau khi sửa."
        detail = tk.StringVar(window, value=instruction)
        caption = ttk.Label(panel, textvariable=detail, style="MutedCard.TLabel", justify="left")
        caption.grid(row=2, column=0, sticky="ew", pady=(self.px(7), 0))
        wrap_label(caption, panel, lambda: self.px(24))

        def describe(_event):
            selection = tree.selection()
            detail.set((details[selection[0]] or instruction) if selection else instruction)

        def go_to(_event=None):
            selection = tree.selection()
            if self.project is project and selection and not self.busy:
                self.table.selection_set(selection[0])
                self.table.see(selection[0])
                self.select_part(None)
                self.root.lift()
                self.editor.focus_set()
                self.page.reveal(self.editor)

        tree.bind("<<TreeviewSelect>>", describe)
        tree.bind("<Double-1>", go_to)
        tree.bind("<Return>", go_to)
        buttons = ttk.Frame(panel, style="Card.TFrame")
        buttons.grid(row=3, column=0, sticky="e", pady=(self.px(7), 0))
        ttk.Button(buttons, text="Đến đoạn", command=go_to).grid(row=0, column=0, padx=(0, self.px(6)))
        ttk.Button(buttons, text="Đóng", command=window.destroy).grid(row=0, column=1)
        tree.focus_set()

    def export(self):
        self.store_edit()
        project = self.project
        folder = self.folders.output
        details = (
            "Văn bản sẽ được gửi tới dịch vụ giọng đọc Microsoft Edge."
            if PROVIDERS[project.provider_key].online else
            "Giọng được tạo trên máy. Lần đầu có thể cần tải mô hình."
        )
        if not messagebox.askokcancel(
            "Chốt bản dịch", "Dùng bản tiếng Việt đang hiển thị để tạo MP3 và MP4?\n\n"
            f"{details} MP4 dùng âm thanh tiếng Việt thay cho âm thanh gốc.\n\nLưu vào\n{folder}",
        ):
            return

        def task(progress, cancel):
            try:
                folder.mkdir(parents=True, exist_ok=True)
                return export_project(project, folder, progress, cancel)
            except (PermissionError, FileNotFoundError) as error:
                raise PipelineError(f"Không ghi được tệp. Hãy kiểm tra thư mục xuất trong Cài đặt.\n{folder}") from error

        def done(result):
            self.export_dir, fast = result
            self.show_progress(Progress("export", "Đã xuất MP3 và MP4 tiếng Việt", 1,
                                       "Hai tệp đã sẵn sàng trong thư mục kết quả."), "done")
            self.result.set(str(self.export_dir))
            self.output_path.grid()
            if fast:
                times = ", ".join(format_timestamp(value) for value in fast[:8])
                extra = "…" if len(fast) > 8 else ""
                messagebox.showinfo("Đã xuất", f"Có {len(fast)} đoạn được đọc ở tốc độ tối đa để khớp hình. "
                                    f"Mốc thời gian: {times}{extra}.")

        self.run(task, done, "voice", cancellable=True, hint=VOICE_HINT)

    def cancel_task(self):
        if self.cancel_signal is not None:
            self.cancel_signal.set()
            self.status.set("Đang hủy tác vụ…")
            self.controls()

    def run(self, task, callback, stage, *, cancellable=False, hint=None):
        if self.busy:
            return
        self.store_edit()
        if not self.save_draft():
            return
        self.busy = True
        cancel = Event() if cancellable else None
        self.cancel_signal = cancel
        self.operation = stage
        self.started_at = monotonic()
        self.current_callback = callback
        self.controls()
        self.elapsed.set("Đã chạy 00:00")
        self.show_progress(Progress(stage, "Đang bắt đầu"))

        def worker():
            last_job = None
            last_update = 0

            def report(update):
                nonlocal last_job, last_update
                now = monotonic()
                key = (update.stage, update.label)
                if key != last_job or now - last_update >= .09 or update.ratio == 1:
                    self.events.put(("progress", update))
                    last_job, last_update = key, now

            try:
                result = task(report, cancel) if cancellable else task(report)
            except TaskCancelled:
                self.events.put(("cancelled", None))
            except Exception as error:
                LOG.exception("Background task failed")
                label = str(error) if isinstance(error, PipelineError) else f"Xử lý thất bại. Xem nhật ký tại {DATA / 'app.log'}."
                if hint and "Microsoft Edge TTS" not in label:
                    label += "\n" + hint
                self.events.put(("error", label))
            else:
                self.events.put(("done", result))

        Thread(target=worker, daemon=True).start()

    def show_progress(self, update, state="running"):
        if update.stage != "preview" and (update.stage, state) != (self.stage, self.stage_state):
            self.stage, self.stage_state = update.stage, state
            self.update_steps()
        self.status.set(update.label)
        self.detail.set(update.detail)
        if state == "running" or update.ratio is not None:
            self.progress.grid()
        else:
            self.progress.grid_remove()
        if update.ratio is None and state == "running":
            self.percent.set("Đang chạy")
            if str(self.progress["mode"]) != "indeterminate":
                self.progress.configure(mode="indeterminate")
                self.progress.start(18)
        else:
            if str(self.progress["mode"]) != "determinate":
                self.progress.stop()
                self.progress.configure(mode="determinate")
            value = max(0, min(100, (update.ratio or 0) * 100))
            self.progress.configure(value=value)
            self.percent.set(f"{int(value)}%" if update.ratio is not None else "")

    def update_steps(self):
        order = [stage for stage, _ in STAGES]
        active = order.index(self.stage) if self.stage in order else -1
        for index, stage in enumerate(order):
            step, heading, label = self.steps[stage]
            if index < active or (index == active and self.stage_state == "done"):
                bg, fg, text = "#e8f5ee", "#196047", "Hoàn tất"
            elif index == active and self.stage_state == "error":
                bg, fg, text = "#fff0e9", "#923914", "Cần xử lý"
            elif index == active:
                text = "Chờ bạn" if self.stage_state == "waiting" else "Đang chạy"
                bg, fg = "#e5edff", "#2149b4"
            else:
                bg, fg, text = SOFT, MUTED, "Chưa bắt đầu"
            step.configure(background=bg)
            heading.configure(background=bg, foreground=fg)
            label.configure(background=bg, foreground=fg, text=text)

    def update_elapsed(self):
        if self.started_at is not None:
            minutes, seconds = divmod(int(monotonic() - self.started_at), 60)
            self.elapsed.set(f"Đã chạy {minutes:02}:{seconds:02}")

    def poll(self):
        self.poll_timer = None
        try:
            self.update_elapsed()
            while True:
                event, data = self.events.get_nowait()
                if event == "progress":
                    if self.cancel_signal is None or not self.cancel_signal.is_set():
                        self.show_progress(data)
                    continue
                self.busy = False
                self.cancel_signal = None
                self.started_at = None
                self.controls()
                if event == "cancelled":
                    # A cancelled analysis still shows the saved project so the user can continue from it.
                    project = self.interrupted_project if self.operation == "source" else self.project
                    self.interrupted_project = None
                    if self.operation in ("source", "transcribe", "translate") and project is not None:
                        self.analyzed((project, "", []))
                    elif self.operation != "preview":
                        self.show_review()
                    self.show_progress(Progress("preview", "Đã hủy tác vụ",
                                               detail="Bản dịch và các đoạn đã tạo vẫn được lưu."), "idle")
                elif event == "error":
                    stage = "preview" if self.operation == "preview" else self.stage
                    self.show_progress(Progress(stage, "Thao tác bị gián đoạn",
                                               detail="Xem thông báo lỗi để biết bước cần xử lý."), "error")
                    messagebox.showerror("Lồng tiếng Việt", data)
                else:
                    self.current_callback(data)
                self.controls()
        except Empty:
            pass
        except Exception:
            LOG.exception("UI event failed")
            self.show_progress(Progress(self.stage, "Không thể cập nhật kết quả"), "error")
        finally:
            self.poll_timer = self.root.after(100, self.poll)


class WindowLogHandler(logging.FileHandler):
    """Appends under a lock shared by all windows; plain append mode can overwrite lines between them."""

    def __init__(self, filename):
        super().__init__(filename, encoding="utf-8")
        # Not self.lock: Handler.acquire() wraps emit() with that threading lock.
        self.file_lock = FileLock(Path(filename).with_suffix(".lock"))

    def emit(self, record):
        self.file_lock.acquire()
        try:
            super().emit(record)
        finally:
            self.file_lock.release()


def main():
    enable_high_dpi()
    offset = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 0
    DATA.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(handlers=[WindowLogHandler(DATA / "app.log")], level=logging.INFO,
                        format="%(asctime)s %(process)d %(levelname)s %(name)s %(message)s")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    root = tk.Tk()
    Studio(root, offset)
    root.mainloop()


if __name__ == "__main__":
    main()
