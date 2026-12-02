import logging
import subprocess
import sys

import pytest
import yt_dlp

from videovietdub.core import downloads, video_url
from videovietdub.core.batch import add_batch_jobs
from videovietdub.runtime import PipelineError
from videovietdub.runtime.logging_setup import WindowLogHandler, clear_log_file, open_process_log

BILIBILI = "https://www.bilibili.com/video/BV12W421A7tU"
YOUTUBE = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_batch_accepts_bilibili_video_parts_and_drops_playback_offsets(tmp_path):
    jobs, invalid = add_batch_jobs(
        [],
        [BILIBILI + "?t=15.9", BILIBILI + "?p=1#t=12", BILIBILI + "?p=02&t=8", YOUTUBE],
        local=False,
        workspace=tmp_path,
        rapid=True,
        translator="m2m100",
        provider="piper",
        voice="Piper",
    )
    assert not invalid
    assert [job.source for job in jobs] == [BILIBILI, BILIBILI + "?p=2", YOUTUBE]
    assert video_url("http://m.bilibili.com/video/av123456?p=2") == "https://www.bilibili.com/video/av123456?p=2"
    for invalid in (
        "https://www.bilibili.com.example/video/BV12W421A7tU",
        BILIBILI + "?p=0",
        BILIBILI + "?p=2&p=3",
        "https://www.bilibili.com/playlist",
    ):
        with pytest.raises(PipelineError):
            video_url(invalid)


@pytest.mark.parametrize(("source", "needs_node"), [(BILIBILI, False), (YOUTUBE, True)])
def test_download_uses_node_only_for_youtube(tmp_path, monkeypatch, source, needs_node):
    runtimes = []
    messages = []

    def find_runtime():
        runtimes.append(True)
        return "node", "node.exe"

    class Downloader:
        def __init__(self, options):
            assert options["noplaylist"]
            assert options["format"] == "bv*+ba/b"
            assert options["format_sort"][:2] == ["res", "fps"]
            assert options["check_formats"] == "selected"
            assert ("js_runtimes" in options) == needs_node

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def extract_info(self, url, *, download):
            assert url == source and download
            (tmp_path / "download.mp4").touch()
            return {"title": "Video mẫu"}

    monkeypatch.setattr(downloads, "find_javascript_runtime", find_runtime)
    monkeypatch.setattr(yt_dlp, "YoutubeDL", Downloader)
    path, title = downloads.download_video(source, tmp_path, messages.append)
    assert title == "Video mẫu" and path.is_file()
    assert bool(runtimes) == needs_node
    assert messages[0].label == ("Đang kết nối YouTube" if needs_node else "Đang kết nối Bilibili")


def test_clear_log_keeps_existing_handlers_and_subprocesses_writing(tmp_path):
    app_log = tmp_path / "app.log"
    handler = WindowLogHandler(app_log)
    logger = logging.Logger("clear-log-test")
    logger.addHandler(handler)
    try:
        logger.warning("old")
        clear_log_file(app_log)
        logger.warning("new")
        assert app_log.read_text(encoding="utf-8") == "new\n"
    finally:
        handler.close()

    worker_log = tmp_path / "ollama.log"
    worker_log.write_bytes(b"old bytes\n")
    with (
        open_process_log(worker_log) as log,
        subprocess.Popen(
            [
                sys.executable,
                "-u",
                "-c",
                "import sys; print('before'); print('ready', file=sys.stderr); sys.stdin.readline(); print('after')",
            ],
            stdin=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdout=log,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as child,
    ):
        assert child.stderr.readline().strip() == b"ready"
        assert b"before" in worker_log.read_bytes()
        clear_log_file(worker_log)
        child.communicate(b"\n", timeout=5)
    assert worker_log.read_bytes().splitlines() == [b"after"]
