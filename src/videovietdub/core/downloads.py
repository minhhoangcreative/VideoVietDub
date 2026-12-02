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
BILIBILI_HOSTS = {"bilibili.com", "www.bilibili.com", "m.bilibili.com"}
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".flv", ".3gp", ".mov", ".ts"}


def _parse_video_link(value):
    try:
        url = urlsplit(value.strip())
        if url.scheme in {"http", "https"} and url.username is None and url.password is None and url.port is None:
            return url
    except ValueError:
        pass
    return None


def _youtube_link(url):
    parts = url.path.strip("/").split("/")
    video_id = ""
    if url.hostname == "youtu.be" and len(parts) == 1:
        video_id = parts[0]
    elif url.hostname in YOUTUBE_HOSTS:
        if parts == ["watch"]:
            video_id = parse_qs(url.query).get("v", [""])[0]
        elif len(parts) == 2 and parts[0] in {"shorts", "live", "embed"}:
            video_id = parts[1]
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        return f"https://www.youtube.com/watch?v={video_id}"
    return None


def _bilibili_link(url):
    clip = re.fullmatch(r"/video/(BV[A-Za-z0-9]{10}|av[0-9]+)/?", url.path)
    pages = parse_qs(url.query, keep_blank_values=True).get("p", ["1"])
    if not clip or len(pages) != 1 or not re.fullmatch(r"[0-9]{1,9}", pages[0]):
        return None
    page = int(pages[0])
    if page < 1:
        return None
    suffix = f"?p={page}" if page > 1 else ""
    return f"https://www.bilibili.com/video/{clip[1]}{suffix}"


def youtube_url(value):
    url = _parse_video_link(value)
    if url is not None and (link := _youtube_link(url)):
        return link
    raise PipelineError("Hãy nhập link YouTube của một video, Shorts hoặc bản phát lại.")


def video_url(value):
    url = _parse_video_link(value)
    if url is not None:
        link = _bilibili_link(url) if url.hostname in BILIBILI_HOSTS else _youtube_link(url)
        if link:
            return link
    raise PipelineError("Hãy nhập link của một video YouTube hoặc Bilibili.")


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

    url = video_url(url)
    bilibili = urlsplit(url).hostname == "www.bilibili.com"
    platform = "Bilibili" if bilibili else "YouTube"
    check_cancel(cancel)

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
            if info.get("width") and info.get("height"):
                detail += f"   ·   {info['width']} × {info['height']}"
                if info.get("fps"):
                    detail += f" · {info['fps']:g} fps"
            progress(Progress("source", f"Đang tải {stream}", received / total if total else None, detail))
        elif event["status"] == "finished":
            progress(Progress("source", f"Đã tải {stream}", 1, "Có thể cần ghép hình và tiếng sau khi tải."))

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
        "format": "bv*+ba/b",
        "format_sort": ["res", "fps", "hdr:12", "vbr", "lang", "asr", "abr"],
        "format_sort_force": True,
        "check_formats": "selected",
        "merge_output_format": "mkv",
        "outtmpl": str(folder / "download.%(ext)s"),
        "match_filter": lambda info, *, incomplete: (
            "Ứng dụng chỉ xử lý video đã phát xong." if info.get("is_live") else None
        ),
    }
    if bilibili:
        options["http_chunk_size"] = 4 * 1024 * 1024
    else:
        runtime, executable = find_javascript_runtime()
        options["js_runtimes"] = {runtime: {"path": executable}}
    progress(Progress("source", f"Đang kết nối {platform}"))
    try:
        with YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=True)
    except DownloadError as error:
        check_cancel(cancel)
        raise PipelineError(f"Không tải được video từ {platform}.\n{error}") from error
    files = list(folder.glob("download.*"))
    videos = [path for path in files if path.suffix.lower() in VIDEO_EXTENSIONS]
    if not info or len(videos) != 1:
        raise PipelineError("Không tìm thấy video tải về. Hãy dùng video công khai đã phát xong.")
    return videos[0], info.get("title") or f"Video {platform}"
