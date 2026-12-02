from __future__ import annotations

import logging
import re
import shutil
from urllib.parse import parse_qs, urlsplit

from videovietdub.core.ffmpeg import ffmpeg_path
from videovietdub.core.models import Progress
from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.runtime.paths import APP_ROOT

LOG = logging.getLogger(__name__)
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".flv", ".3gp"}


def youtube_url(value):
    try:
        url = urlsplit(value.strip())
        host = url.hostname
        parts = url.path.strip("/").split("/")
        video_id = ""
        if host == "youtu.be" and len(parts) == 1:
            video_id = parts[0]
        elif host in YOUTUBE_HOSTS:
            if parts == ["watch"]:
                video_id = parse_qs(url.query).get("v", [""])[0]
            elif len(parts) == 2 and parts[0] in {"shorts", "live", "embed"}:
                video_id = parts[1]
        if (
            url.scheme in {"http", "https"}
            and not url.username
            and not url.password
            and url.port is None
            and re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id)
        ):
            return f"https://www.youtube.com/watch?v={video_id}"
    except ValueError:
        pass
    raise PipelineError("Hãy nhập link YouTube của một video, Shorts hoặc bản phát lại.")


class DownloadLogger:
    def debug(self, message):
        LOG.debug("%s", message)

    def warning(self, message):
        LOG.warning("%s", message)

    def error(self, message):
        LOG.error("%s", message)


def find_javascript_runtime():
    """yt-dlp needs Node.js 22+ or Deno 2.3+ to solve YouTube's player challenges; node.exe ships next to the app."""
    runtime = "deno" if shutil.which("deno") else "node"
    executable = shutil.which(runtime)
    if not executable and runtime == "node":
        bundled = APP_ROOT / "node.exe"
        executable = str(bundled) if bundled.is_file() else None
    if not executable:
        raise PipelineError("Cần Node.js 22 trở lên hoặc Deno 2.3 trở lên để tải video YouTube.")
    return runtime, executable


def download_video(url, folder, progress, *, cancel=None):
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError

    runtime, executable = find_javascript_runtime()

    def report_download(event):
        check_cancel(cancel)
        info = event.get("info_dict", {})
        if info.get("vcodec") == "none":
            stream = "âm thanh"
        elif info.get("acodec") == "none":
            stream = "hình ảnh"
        else:
            stream = "video"
        if event["status"] == "downloading":
            total = event.get("total_bytes") or event.get("total_bytes_estimate")
            received = event.get("downloaded_bytes", 0)
            detail = f"{received / 1024**2:.1f} MB đã tải"
            if event.get("speed"):
                detail += f"   ·   {event['speed'] / 1024**2:.1f} MB/s"
            progress(Progress("source", f"Đang tải {stream}", received / total if total else None, detail))
        elif event["status"] == "finished":
            progress(Progress("source", f"Đã tải {stream}", 1, "YouTube có thể cung cấp hình và tiếng riêng."))

    options = {
        "noplaylist": True,
        "quiet": True,
        "noprogress": True,
        "logger": DownloadLogger(),
        "progress_hooks": [report_download],
        "postprocessor_hooks": [lambda _event: check_cancel(cancel)],
        "socket_timeout": 25,
        "retries": 3,
        "fragment_retries": 3,
        "concurrent_fragment_downloads": 4,
        "ffmpeg_location": ffmpeg_path(),
        "js_runtimes": {runtime: {"path": executable}},
        "format": "bv[height<=720][ext=mp4][vcodec^=avc]+ba[ext=m4a]/"
        "b[height<=720][ext=mp4]/bv[height<=720]+ba/b[height<=720]/bv+ba/b",
        "merge_output_format": "mp4/mkv",
        "outtmpl": str(folder / "download.%(ext)s"),
        "match_filter": lambda info, *, incomplete: (
            "Ứng dụng chỉ xử lý video đã phát xong." if info.get("is_live") else None
        ),
    }
    progress(Progress("source", "Đang kết nối YouTube"))
    try:
        with YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=True)
    except DownloadError as error:
        check_cancel(cancel)
        raise PipelineError(f"Không tải được video từ YouTube.\n{error}") from error
    files = list(folder.glob("download.*"))
    videos = [path for path in files if path.suffix.lower() in VIDEO_EXTENSIONS]
    if not info or len(videos) != 1:
        raise PipelineError("Không tìm thấy video tải về. Hãy dùng video công khai đã phát xong.")
    return videos[0], info.get("title") or "Video YouTube"
