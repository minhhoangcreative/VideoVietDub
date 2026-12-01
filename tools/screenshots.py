"""Render the real widgets to PNG files for design review: ``python tools/screenshots.py --out docs/screenshots``.

Uses the native ``windows`` platform (so Segoe UI renders like on a user's desktop) and QWidget.grab(), which
works even when the screen is locked. Each Windows scaling factor runs in a child process because Qt reads
QT_SCALE_FACTOR once, before QApplication is created. Nothing touches the user's data folder: the app runs with
LONGTIENGVIET_DATA pointing at a scratch directory that is deleted afterwards.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

from PySide6.QtCore import QEvent

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

DEFAULT_PAGES = ("source", "review", "export", "settings")
DEFAULT_SIZES = ("1280x800", "1050x680", "1440x900")
DEFAULT_SCALES = ("1", "1.25", "1.5")


def build_studio(data_dir: Path):
    os.environ["LONGTIENGVIET_DATA"] = str(data_dir)
    os.environ.setdefault("QT_QPA_PLATFORM", "windows")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")

    from PySide6.QtWidgets import QApplication

    from videovietdub.runtime import reset_data_dir, use_bundled_vc_runtime

    use_bundled_vc_runtime()
    reset_data_dir()
    from videovietdub.core import Progress, Project, Segment
    from videovietdub.runtime import data_dir
    from videovietdub.settings import save_voice_setting
    from videovietdub.ui import branding, theme
    from videovietdub.ui.mainwindow import MainWindow
    from videovietdub.ui.studio import Studio

    data_dir().mkdir(parents=True, exist_ok=True)
    save_voice_setting("edge", "Hoài Mỹ")
    app = QApplication(sys.argv[:1])
    app.setWindowIcon(branding.app_icon())
    theme.apply_theme(app)
    window = MainWindow(0)
    studio = Studio(window)
    window.show()
    app.processEvents()
    return app, window, studio, Project, Segment, Progress


def sample_project(Project, Segment):
    from videovietdub.runtime import data_dir

    project = Project(
        data_dir() / "projects" / "demo",
        "Are You Turning Your HV48100 On & Off the Right Way?",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        duration=259.9,
        language="en",
        confidence=1.0,
        segments=[
            Segment(
                0.4,
                3.1,
                "Hello everyone, welcome back to the channel.",
                "Xin chào mọi người, chào mừng trở lại với kênh.",
            ),
            Segment(
                3.1,
                6.8,
                "Today we are making bread at home with just four ingredients.",
                "Hôm nay chúng ta sẽ làm bánh mì tại nhà chỉ với bốn nguyên liệu.",
            ),
            Segment(6.8, 9.9, "Let's get started.", "Bắt đầu thôi."),
            Segment(9.9, 14.2, "First, mix the flour with warm water.", "Đầu tiên, trộn bột với nước ấm."),
            Segment(14.2, 19.5, "Then add the yeast and a little salt.", "Sau đó thêm men và một ít muối."),
            Segment(19.5, 24.0, "Knead the dough for ten minutes.", "Nhào bột trong mười phút."),
            Segment(
                24.0,
                31.2,
                "Cover it and let it rise for two hours in a warm place, until it doubles in size.",
                "Đậy lại và để bột nở trong hai giờ ở nơi ấm, cho đến khi bột tăng gấp đôi.",
            ),
            Segment(
                31.2,
                36.0,
                "Meanwhile, preheat your oven to 230 degrees.",
                "Trong lúc đó, làm nóng lò trước đến 230 độ.",
            ),
            Segment(
                36.0,
                42.5,
                "Shape the dough into a round loaf and score the top with a sharp knife.",
                "Tạo hình khối bột thành ổ tròn và rạch mặt trên bằng dao sắc.",
            ),
            Segment(
                42.5,
                48.0,
                "Bake for thirty five minutes until golden brown.",
                "Nướng ba mươi lăm phút cho đến khi vàng nâu.",
            ),
            Segment(
                48.0,
                55.0,
                "Let it cool before slicing. Enjoy!",
                "Để bánh nguội trước khi cắt. Thưởng thức nhé!",
            ),
        ],
        tts_provider="edge",
        voice="Hoài Mỹ",
    )
    project.folder.mkdir(parents=True, exist_ok=True)
    (project.folder / "source.mp4").write_bytes(b"")
    project.save()
    return project


def shot(window, path: Path, app=None):
    if app is not None:
        # Widgets replaced with deleteLater() must be gone before the grab, as they would be in the real loop.
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
    window.repaint()
    path.parent.mkdir(parents=True, exist_ok=True)
    window.grab().save(str(path))
    print("wrote", path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default="docs/screenshots")
    parser.add_argument("--pages", default=",".join(DEFAULT_PAGES))
    parser.add_argument("--sizes", default=",".join(DEFAULT_SIZES))
    parser.add_argument("--scales", default=",".join(DEFAULT_SCALES))
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    options = parser.parse_args()
    out = (ROOT / options.out).resolve()
    scales = [s for s in options.scales.split(",") if s]
    if not options.child and len(scales) > 1:
        # Each scale factor is a separate Qt process; scale 1 is rendered by this process below.
        for scale in scales[1:]:
            env = {**os.environ, "QT_SCALE_FACTOR": scale}
            subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--out",
                    options.out,
                    "--pages",
                    options.pages,
                    "--sizes",
                    options.sizes,
                    "--scales",
                    scale,
                    "--child",
                ],
                env=env,
                cwd=ROOT,
                check=True,
            )
        scales = scales[:1]
    scale = scales[0]
    os.environ["QT_SCALE_FACTOR"] = scale
    scratch = out / ".shots-data"
    shutil.rmtree(scratch, ignore_errors=True)
    app, window, studio, Project, Segment, Progress = build_studio(scratch)
    from videovietdub.ui.state import StepId

    pages = options.pages.split(",")
    sizes = options.sizes.split(",")

    def resize(size):
        width, height = (int(part) for part in size.split("x"))
        window.resize(width, height)
        app.processEvents()
        app.processEvents()

    def name(page, size):
        return out / f"{page}-{size}@{scale}x.png"

    if "source-empty" in pages:
        resize("1280x800")
        shot(window, app=app, path=name("source-empty", "1280x800"))
    project = sample_project(Project, Segment)
    studio.analyzed((project, "", []))
    if "source" in pages:
        studio.show_page(StepId.SOURCE)
        studio.show_progress(
            Progress(
                "review",
                "Bản nháp sẵn sàng để duyệt",
                None,
                "Sửa tiếng Việt theo từng đoạn rồi bấm Chốt bản dịch và xuất.",
            ),
            "waiting",
        )
        for size in sizes:
            resize(size)
            shot(window, app=app, path=name("source", size))
    if "review" in pages:
        studio.show_page(StepId.REVIEW)
        studio.review.table.selectRow(6)
        for size in sizes:
            resize(size)
            shot(window, app=app, path=name("review", size))
    if "translate" in pages:
        studio.show_page(StepId.TRANSLATE)
        studio.show_progress(
            Progress("translate", "Đang dịch bằng TranslateGemma 4B", 0.62, "7/11 đoạn đã dịch · còn khoảng 2 phút"),
            "running",
        )
        resize("1280x800")
        shot(window, app=app, path=name("translate", "1280x800"))
    if "voice" in pages:
        studio.show_page(StepId.VOICE)
        studio.show_progress(
            Progress("voice", "Đang tạo giọng · Microsoft Edge TTS", 0.4, "4/10 câu giọng đọc đã sẵn sàng"), "running"
        )
        resize("1280x800")
        shot(window, app=app, path=name("voice", "1280x800"))
    if "export" in pages:
        studio.show_page(StepId.EXPORT)
        studio.show_progress(Progress("export", "Đang xuất MP4 · Tệp 2/2", 0.8), "running")
        resize("1280x800")
        shot(window, app=app, path=name("export", "1280x800"))
    if "settings" in pages:
        from videovietdub.ui.dialogs.settings import SettingsDialog

        studio.show_page(StepId.SOURCE)
        dialog = SettingsDialog(studio.folders, window)
        dialog.show()
        app.processEvents()
        shot(dialog, app=app, path=out / f"settings-{'1280x800'}@{scale}x.png")
        dialog.close()
    if "timing" in pages:
        studio.show_timing_report(
            project,
            [
                type(
                    "T",
                    (),
                    {"index": 0, "duration": 3.4, "available": 2.7, "speed": 1.26, "error": "", "too_long": False},
                )(),
                type(
                    "T",
                    (),
                    {
                        "index": 6,
                        "duration": 7.9,
                        "available": 4.8,
                        "speed": 2.0,
                        "error": "Đoạn này vẫn quá dài khi đọc ở tốc độ tối đa 2×. Hãy rút gọn bản dịch.",
                        "too_long": True,
                    },
                )(),
            ],
        )
        app.processEvents()
        shot(studio.timing_report, app=app, path=out / f"timing-1280x800@{scale}x.png")
    studio.elapsed_timer.stop()
    studio.session.cleanup()
    window.close()
    shutil.rmtree(scratch, ignore_errors=True)
    print("rendered to", out)


if __name__ == "__main__":
    main()
