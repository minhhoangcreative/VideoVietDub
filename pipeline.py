from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from functools import lru_cache
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
import wave

from runtime import DATA, PipelineError, TaskCancelled, check_cancel, format_timestamp, model_files
from translategemma import LABEL as GEMMA_LABEL, TranslatorUnavailable, translate_gemma
from tts_providers import LOCAL_VOICE, PROVIDERS

RATE = 24000
MIN_TEMPO = 0.75
MAX_TEMPO = 2.0
MAX_LEADING_PAUSE = 0.45
LOG = logging.getLogger(__name__)
TRANSLATORS = {"gemma": GEMMA_LABEL, "m2m100": "M2M100"}
WHISPER_MODEL = ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120",
                 ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"))
WHISPER_BASE_MODEL = ("Systran/faster-whisper-base", "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66", WHISPER_MODEL[2])
TRANSLATION_MODEL = ("gn64/M2M100_418M_CTranslate2", "18e406c615ef2991fa74d53734bf66b0a6b10cb4",
                     ("config.json", "model.bin", "shared_vocabulary.json", "sentencepiece.bpe.model"))
LANGUAGE_ALIASES = {"jw": "jv", "yue": "zh"}
THREADS = min(os.cpu_count() or 4, 8)


@dataclass(frozen=True)
class Progress:
    stage: str
    label: str
    ratio: float | None = None
    detail: str = ""


@dataclass(frozen=True)
class VoiceTiming:
    index: int
    duration: float | None = None
    available: float = 0
    speed: float = 1
    error: str = ""
    too_long: bool = False


class VoiceTooLong(PipelineError):
    pass


@dataclass
class Segment:
    start: float
    end: float
    original: str
    vietnamese: str | None = None
    tts_revisions: dict[str, str] = field(default_factory=dict)
    speech_speed: float | None = None


@dataclass
class Project:
    folder: Path
    title: str
    origin: str
    duration: float = 0
    audio_offset: float = 0
    video_offset: float = 0
    language: str = ""
    confidence: float = 0
    segments: list[Segment] = field(default_factory=list)
    voice: str = "Hoài Mỹ"
    tts_provider: str = ""
    speech_speed: float = 1.0

    @property
    def provider_key(self):
        return self.tts_provider or ("piper" if self.voice == LOCAL_VOICE else "edge")

    @property
    def video(self):
        return self.folder / "source.mp4"

    def save(self):
        # Keep the old project readable if writing fails partway.
        payload = {**vars(self), "segments": [asdict(part) for part in self.segments], "version": 1}
        del payload["folder"]
        temporary = self.folder / f".project-{uuid4().hex}.tmp"
        try:
            temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(self.folder / "project.json")
        finally:
            temporary.unlink(missing_ok=True)

    @classmethod
    def load(cls, path):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.pop("version", None) != 1:
            raise PipelineError("Phiên bản tệp dự án không được hỗ trợ.")
        data["segments"] = [Segment(**part) for part in data["segments"]]
        project = cls(folder=path.parent, **data)
        if not project.video.is_file():
            raise PipelineError("Thiếu source.mp4 trong thư mục dự án.")
        return project


def youtube_url(value):
    try:
        url = urlsplit(value.strip())
        host = url.hostname
        parts = url.path.strip("/").split("/")
        video_id = ""
        if host == "youtu.be" and len(parts) == 1:
            video_id = parts[0]
        elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
            if parts == ["watch"]:
                video_id = parse_qs(url.query).get("v", [""])[0]
            elif len(parts) == 2 and parts[0] in {"shorts", "live", "embed"}:
                video_id = parts[1]
        if (url.scheme in {"http", "https"} and not url.username and not url.password
                and url.port is None and re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id)):
            return f"https://www.youtube.com/watch?v={video_id}"
    except ValueError:
        pass
    raise PipelineError("Hãy nhập link YouTube của một video, Shorts hoặc bản phát lại.")


@lru_cache(maxsize=1)
def ffmpeg_path():
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def ffmpeg_command(arguments):
    return [ffmpeg_path(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *map(str, arguments)]


def check_ffmpeg(code, stderr):
    if code:
        detail = stderr.decode("utf-8", errors="replace").strip()
        LOG.error("FFmpeg: %s", detail)
        raise PipelineError(f"FFmpeg gặp lỗi.\n{detail[-700:]}")


def ffmpeg(*arguments, timeout=None):
    result = subprocess.run(
        ffmpeg_command(arguments),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    check_ffmpeg(result.returncode, result.stderr)
    return result.stdout


def encode_media(arguments, duration, progress, stage, label, cancel=None):
    check_cancel(cancel)
    if progress is None:
        ffmpeg(*arguments)
        return
    has_duration = bool(duration and duration > 0 and math.isfinite(duration))
    progress(Progress(stage, label, 0 if has_duration else None))
    command = ffmpeg_command(("-progress", "pipe:1", "-nostats", *arguments))
    with tempfile.TemporaryFile() as errors:
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors, text=True,
                              encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW) as process:
            try:
                for line in process.stdout:
                    check_cancel(cancel)
                    key, _, value = line.strip().partition("=")
                    if has_duration and key == "out_time_us" and value.lstrip("-").isdigit():
                        ratio = min(1, max(0, int(value) / 1_000_000 / duration))
                        progress(Progress(stage, label, ratio))
                code = process.wait()
                check_cancel(cancel)
            except TaskCancelled:
                if process.poll() is None:
                    process.kill()
                raise
        errors.seek(0)
        check_ffmpeg(code, errors.read())
    progress(Progress(stage, label, 1))


class DownloadLogger:
    def debug(self, message):
        LOG.debug("%s", message)

    def warning(self, message):
        LOG.warning("%s", message)

    def error(self, message):
        LOG.error("%s", message)


def download_video(url, folder, progress):
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError

    runtime = "deno" if shutil.which("deno") else "node"
    executable = shutil.which(runtime)
    if not executable and runtime == "node":
        # The desktop package ships node.exe next to the app for machines without Node.js.
        bundled = Path(__file__).with_name("node.exe")
        executable = str(bundled) if bundled.is_file() else None
    if not executable:
        raise PipelineError("Cần Node.js 22 trở lên hoặc Deno 2.3 trở lên để tải video YouTube.")

    def report_download(event):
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
        "noplaylist": True, "quiet": True, "noprogress": True,
        "logger": DownloadLogger(), "progress_hooks": [report_download],
        "socket_timeout": 25, "retries": 3, "fragment_retries": 3, "concurrent_fragment_downloads": 4,
        "ffmpeg_location": ffmpeg_path(), "js_runtimes": {runtime: {"path": executable}},
        "format": "bv[height<=720][ext=mp4][vcodec^=avc]+ba[ext=m4a]/"
                  "b[height<=720][ext=mp4]/bv[height<=720]+ba/b[height<=720]/bv+ba/b",
        "merge_output_format": "mp4/mkv", "outtmpl": str(folder / "download.%(ext)s"),
        "match_filter": lambda info, *, incomplete: (
            "Ứng dụng chỉ xử lý video đã phát xong." if info.get("is_live") else None
        ),
    }
    progress(Progress("source", "Đang kết nối YouTube"))
    try:
        with YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=True)
    except DownloadError as error:
        raise PipelineError(f"Không tải được video từ YouTube.\n{error}") from error
    files = list(folder.glob("download.*"))
    videos = [path for path in files if path.suffix.lower() in {".mp4", ".mkv", ".webm", ".flv", ".3gp"}]
    if not info or len(videos) != 1:
        raise PipelineError("Không tìm thấy video tải về. Hãy dùng video công khai đã phát xong.")
    return videos[0], info.get("title") or "Video YouTube"


def prepare_source(project, path, progress=None):
    import av

    with av.open(str(path)) as container:
        if not container.streams.video or not container.streams.audio:
            raise PipelineError("Tệp nguồn cần có hình ảnh và âm thanh.")
        video = container.streams.video[0]
        audio = container.streams.audio[0]
        copy_video = video.codec_context.name == "h264" and video.codec_context.pix_fmt == "yuv420p"
        audio_options = ["-c:a", "copy"] if audio.codec_context.name == "aac" else [
            "-c:a", "aac", "-b:a", "160k",
        ]
        duration = container.duration / av.time_base if container.duration else None

    video_options = ["-c:v", "copy"] if copy_video else [
        "-c:v", "libx264", "-preset", "fast", "-crf", "19",
        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-pix_fmt", "yuv420p",
    ]
    encode_media(("-i", path, "-map", "0:v:0", "-map", "0:a:0", "-map_chapters", "-1",
                  *video_options, *audio_options, "-movflags", "+faststart", project.video),
                 duration, progress, "source", "Đang chuẩn bị video gốc")
    with av.open(str(project.video)) as container:
        video = container.streams.video[0]
        audio = container.streams.audio[0]
        if video.duration is not None:
            project.duration = float(video.duration * video.time_base)
        elif container.duration:
            project.duration = container.duration / av.time_base
        project.audio_offset = float(
            (audio.start_time or 0) * audio.time_base - (video.start_time or 0) * video.time_base
        )
        project.video_offset = max(0, float(
            (video.start_time or 0) * video.time_base - (container.start_time or 0) / av.time_base
        ))
    if not math.isfinite(project.duration) or project.duration <= 0:
        raise PipelineError("Không đọc được thời lượng video.")


def create_project(source, is_local, progress, *, workspace=None):
    origin = source if is_local else youtube_url(source)
    folder = (workspace if workspace is not None else DATA / "projects") / uuid4().hex
    try:
        folder.mkdir(parents=True)
    except OSError as error:
        raise PipelineError(f"Không tạo được dự án. Hãy kiểm tra thư mục làm việc trong Cài đặt.\n{folder.parent}") from error
    project = Project(folder, Path(origin).stem if is_local else "Video YouTube", origin)
    try:
        with tempfile.TemporaryDirectory(prefix="input-", dir=folder) as temporary:
            path = Path(origin)
            if not is_local:
                path, project.title = download_video(origin, Path(temporary), progress)
            prepare_source(project, path, progress)
        project.save()
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return project


@lru_cache(maxsize=1)
def whisper_model(model):
    from faster_whisper import WhisperModel

    return WhisperModel(str(model_files(model)), device="cpu", compute_type="int8",
                        cpu_threads=THREADS)


def transcribe(project, progress, *, rapid=False, cancel=None):
    model_spec = WHISPER_BASE_MODEL if rapid else WHISPER_MODEL
    progress(Progress("transcribe", "Đang nạp Whisper", detail="Lần đầu dùng chế độ này có thể cần tải mô hình."))
    try:
        model = whisper_model(model_spec)
    except Exception as error:
        raise PipelineError("Không nạp được Whisper. Kiểm tra kết nối Hugging Face và dung lượng ổ đĩa.") from error
    progress(Progress("transcribe", "Đang nhận diện lời nói và ngôn ngữ"))
    segments, info = model.transcribe(str(project.video), vad_filter=True, beam_size=2 if rapid else 5)
    transcript = []
    position = 0
    for part in segments:
        check_cancel(cancel)
        original = part.text.strip()
        start = max(0, part.start + project.audio_offset)
        end = min(project.duration, part.end + project.audio_offset)
        if start < end and original:
            if transcript and start - transcript[-1].start < 0.15:
                transcript[-1].end = max(transcript[-1].end, end)
                transcript[-1].original += " " + original
            else:
                transcript.append(Segment(start, end, original))
        position = max(position, end)
        progress(Progress("transcribe", "Đang chép lời video", position / project.duration,
                          f"{len(transcript)} đoạn đã nhận diện"))
    if not transcript:
        raise PipelineError("Không tìm thấy lời nói rõ trong video.")
    project.segments = transcript
    project.language = info.language
    project.confidence = info.language_probability
    project.save()
    progress(Progress("transcribe", "Đã chép lời video", 1, f"{len(transcript)} đoạn"))


@lru_cache(maxsize=1)
def translation_model():
    import ctranslate2
    import sentencepiece

    path = model_files(TRANSLATION_MODEL)
    vocabulary = set(json.loads((path / "shared_vocabulary.json").read_text(encoding="utf-8")))
    # From bytes: sentencepiece opens narrow paths, failing when DATA has letters outside the ANSI code page.
    tokenizer = sentencepiece.SentencePieceProcessor(model_proto=(path / "sentencepiece.bpe.model").read_bytes())
    translator = ctranslate2.Translator(str(path), device="cpu", compute_type="int8", intra_threads=THREADS)
    return tokenizer, translator, vocabulary


def translate(project, progress, *, rapid=False, translator="gemma", cancel=None):
    """Translates pending segments. Returns notes about anything the user should know, such as a fallback."""
    pending = [part for part in project.segments if part.vietnamese is None]
    if not pending:
        return []
    if project.language == "vi":
        for part in pending:
            part.vietnamese = part.original
        project.save()
        progress(Progress("translate", "Đã chuẩn bị bản tiếng Việt", 1, "Video gốc đã dùng tiếng Việt."))
        return []

    notes = []
    if translator == "gemma":
        try:
            notes = translate_gemma(project, progress, cancel)
        except TranslatorUnavailable as error:
            LOG.warning("TranslateGemma unavailable, using M2M100: %s", error)
            notes.append(f"{GEMMA_LABEL} không sẵn sàng nên các đoạn còn lại đã được dịch bằng M2M100.\n{error}")
            progress(Progress("translate", "Đang dùng M2M100 dự phòng", detail=str(error).splitlines()[0]))
        pending = [part for part in project.segments if part.vietnamese is None]
        if not pending:
            return notes

    progress(Progress("translate", "Đang nạp mô hình dịch", detail="Lần đầu có thể cần tải mô hình."))
    try:
        tokenizer, translator_engine, vocabulary = translation_model()
    except Exception as error:
        raise PipelineError("Không nạp được mô hình dịch. Bản chép lời đã được lưu để bạn sửa hoặc thử lại.") from error
    language = LANGUAGE_ALIASES.get(project.language, project.language)
    source_token = f"__{language}__"
    if source_token not in vocabulary:
        raise PipelineError(f"Mô hình dịch chưa hỗ trợ mã ngôn ngữ {project.language}. Bạn có thể nhập tiếng Việt thủ công.")

    batch_size = 8
    progress(Progress("translate", "Đang dịch sang tiếng Việt", 0, f"0/{len(pending)} đoạn đã xử lý"))
    for offset in range(0, len(pending), batch_size):
        check_cancel(cancel)
        batch = pending[offset:offset + batch_size]
        sources = [[source_token, *tokenizer.encode(part.original, out_type=str), "</s>"] for part in batch]
        results = translator_engine.translate_batch(sources, target_prefix=[["__vi__"]] * len(batch),
                                                    beam_size=2 if rapid else 4, max_decoding_length=350)
        for part, result in zip(batch, results, strict=True):
            translated = tokenizer.decode(result.hypotheses[0][1:]).strip()
            if translated:
                part.vietnamese = translated
        project.save()
        done = offset + len(batch)
        progress(Progress("translate", "Đang dịch sang tiếng Việt", done / len(pending),
                          f"{done}/{len(pending)} đoạn đã xử lý"))
    if any(part.vietnamese is None for part in pending):
        raise PipelineError("Một số đoạn chưa dịch được. Bạn có thể nhập bản dịch hoặc thử dịch lại.")
    return notes


def preview_source(project, part, output):
    start = max(part.start, project.audio_offset) + project.video_offset
    duration = part.end - max(part.start, project.audio_offset)
    ffmpeg("-ss", f"{start:.5f}", "-i", project.video, "-t", f"{duration:.5f}",
           "-vn", "-ac", 1, "-ar", RATE, output, timeout=90)


def write_silence(file, frames, rate):
    silence = bytes(2 * rate)
    while frames >= rate:
        file.write(silence)
        frames -= rate
    file.write(silence[: 2 * frames])


def normalize_pcm(pcm):
    import numpy as np

    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
    peak = float(np.abs(samples).max())
    if peak <= 0:
        return pcm
    speech = samples[np.abs(samples) >= peak * .04]
    rms = float(np.sqrt(np.mean(speech * speech)))
    gain = min(2.0, 4125 / rms, 31000 / peak)
    return np.rint(samples * gain).astype("<i2").tobytes()


def decode_clip(clip, rate):
    import av

    # Decode in-process. Launch FFmpeg only when this line needs a tempo adjustment.
    try:
        resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
        blocks = []
        with av.open(str(clip)) as container:
            for frame in container.decode(audio=0):
                blocks.extend(bytes(block.planes[0])[: 2 * block.samples] for block in resampler.resample(frame))
            blocks.extend(bytes(block.planes[0])[: 2 * block.samples] for block in resampler.resample(None))
        pcm = b"".join(blocks)
    except (av.FFmpegError, IndexError) as error:
        clip.unlink(missing_ok=True)
        raise PipelineError("Không đọc được âm thanh đã tạo. Hãy thử xuất lại.") from error

    if not pcm:
        clip.unlink(missing_ok=True)
        raise PipelineError("Một đoạn giọng đọc không có âm thanh. Hãy kiểm tra câu chữ.")
    return pcm


def format_speed(speed):
    return f"{speed:.2f}".rstrip("0").rstrip(".").replace(".", ",") + "×"


def bounded_speed(speed):
    return min(MAX_TEMPO, max(MIN_TEMPO, speed)) if isinstance(speed, (int, float)) and math.isfinite(speed) else 1.0


def effective_speed(project, part=None):
    speed = part.speech_speed if part is not None and part.speech_speed is not None else project.speech_speed
    return bounded_speed(speed)


def fit_clip(clip, pcm, available, rate, *, preferred_speed=1.0):
    preferred_speed = bounded_speed(preferred_speed)
    frames = len(pcm) // 2
    arguments = ["-f", "s16le", "-acodec", "pcm_s16le", "-ac", 1, "-ar", rate, "pipe:1"]

    def at_speed(speed):
        return ffmpeg("-i", clip, "-af", f"atempo={speed:.8f}", *arguments, timeout=180)

    adjusted = pcm if preferred_speed == 1 else at_speed(preferred_speed)
    if not adjusted:
        raise PipelineError("Không tạo được âm thanh ở tốc độ đã chọn. Hãy thử một tốc độ khác.")
    if available is None or len(adjusted) // 2 <= available:
        return normalize_pcm(adjusted), preferred_speed
    speed = min(MAX_TEMPO, max(preferred_speed * 1.02, (frames / available) * 1.04))
    for attempt in range(4):
        if attempt == 3:
            speed = MAX_TEMPO
        if speed <= preferred_speed:
            break
        sped_up = at_speed(speed)
        if 0 < len(sped_up) // 2 <= available:
            return normalize_pcm(sped_up), speed
        if speed >= MAX_TEMPO:
            break
        speed = min(MAX_TEMPO, speed * 1.09)
    raise VoiceTooLong(f"Đoạn này vẫn quá dài khi đọc ở tốc độ tối đa {format_speed(MAX_TEMPO)}. Hãy rút gọn bản dịch.")


def clip_pcm(clip, available, rate=RATE, *, preferred_speed=1.0):
    return fit_clip(clip, decode_clip(clip, rate), available, rate, preferred_speed=preferred_speed)


def speech_key(project, part):
    provider = PROVIDERS[project.provider_key]
    text = part.vietnamese.strip()
    key = f"{provider.cache_voice(project.voice)}\n{text}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def regenerate_segment(project, part):
    key = speech_key(project, part)
    return replace(part, tts_revisions={**part.tts_revisions, key: uuid4().hex})


def speech_clip(project, part):
    provider = PROVIDERS[project.provider_key]
    cache = project.folder / "speech"
    cache.mkdir(exist_ok=True)
    key = speech_key(project, part)
    revision = part.tts_revisions.get(key)
    filename = f"{key}-{revision}" if revision else key
    return cache / f"{filename}{provider.suffix}", part.vietnamese.strip(), part.start


def prepare_voice_clips(project, clips, progress, cancel):
    provider = PROVIDERS[project.provider_key]
    unique = {item[0]: item for item in clips}
    missing = [item for path, item in unique.items() if not path.is_file() or path.stat().st_size <= 44]
    total = len(unique)
    ready = total - len(missing)

    def show(detail=None):
        progress(Progress("voice", f"Đang tạo giọng · {provider.label}", ready / total,
                          detail or f"{ready}/{total} câu giọng đọc đã sẵn sàng"))

    def report(detail=None):
        nonlocal ready
        if detail is None:
            ready += 1
        show(detail)

    check_cancel(cancel)
    show()
    if missing:
        provider.generate_many(missing, project.voice, report, cancel)


def voice_rate(project):
    return 48000 if project.provider_key == "v3turbo" else RATE


def preview_voice(project, part, progress, cancel):
    if not part.vietnamese or not part.vietnamese.strip():
        raise PipelineError("Cần có lời tiếng Việt để nghe thử.")
    item = speech_clip(project, part)
    prepare_voice_clips(project, [item], progress, cancel)
    rate = voice_rate(project)
    pcm, _ = clip_pcm(item[0], None, rate, preferred_speed=effective_speed(project, part))
    check_cancel(cancel)
    output = project.folder / "preview-vi.wav"
    with wave.open(str(output), "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(pcm)
    return output


def segment_deadline(project, index):
    if index + 1 < len(project.segments):
        return min(project.duration, project.segments[index + 1].start)
    return project.duration


def fit_voice(project, progress, cancel=None, *, check_all=False):
    segments = project.segments
    spoken = [(index, part) for index, part in enumerate(segments) if (part.vietnamese or "").strip()]
    clips = [speech_clip(project, part) for _, part in spoken]
    prepare_voice_clips(project, clips, progress, cancel)
    rate = voice_rate(project)
    leading_pause = round(MAX_LEADING_PAUSE * rate)
    cursor = 0
    label = "Đang kiểm tra độ dài" if check_all else "Đang căn giọng theo video"
    progress(Progress("voice", label, 0, f"0/{len(spoken)} đoạn đã xử lý"))
    for done, ((index, part), (clip, _, _)) in enumerate(zip(spoken, clips, strict=True), 1):
        check_cancel(cancel)
        start = round(part.start * rate)
        latest = round(segment_deadline(project, index) * rate)
        previous_end = round(segments[index - 1].end * rate) if index else 0
        end = min(latest, round(part.end * rate))
        # Reserve the original speech intervals, including segments marked to skip.
        earliest = max(cursor, min(previous_end, start), start - leading_pause)
        available = max(0, latest - earliest)
        duration = None
        try:
            if start < cursor or end <= start:
                raise PipelineError("Mốc lời thoại bị trùng.")
            pcm = decode_clip(clip, rate)
            duration = len(pcm) / (2 * rate)
            pcm, speed = fit_clip(clip, pcm, available, rate, preferred_speed=effective_speed(project, part))
        except PipelineError as error:
            if not check_all:
                raise PipelineError(f"Lỗi giọng đọc tại {format_timestamp(part.start)}.\n{error}") from error
            # Use the original end for a failing row so the remaining rows can still be checked.
            cursor = max(cursor, end)
            yield VoiceTiming(index, duration, available / rate, error=str(error),
                              too_long=isinstance(error, VoiceTooLong)), 0, b""
        else:
            frames = len(pcm) // 2
            # Keep the original onset whenever the speech fits using only the trailing pause.
            placed_start = min(start, latest - frames)
            cursor = placed_start + frames
            yield VoiceTiming(index, duration, available / rate, speed), placed_start, pcm
        progress(Progress("voice", label, done / len(spoken), f"{done}/{len(spoken)} đoạn đã xử lý"))


def render_voice(project, timeline, progress, cancel=None):
    rate = voice_rate(project)
    total = round(project.duration * rate)
    cursor = 0
    fast = []
    with timeline.open("wb") as output:
        for timing, placed_start, pcm in fit_voice(project, progress, cancel):
            part = project.segments[timing.index]
            if timing.speed >= MAX_TEMPO and timing.speed > effective_speed(project, part):
                fast.append(part.start)
            write_silence(output, placed_start - cursor, rate)
            output.write(pcm)
            cursor = placed_start + len(pcm) // 2
        write_silence(output, total - cursor, rate)
    return fast


def validate_voice_project(project):
    if any(part.vietnamese is None for part in project.segments):
        raise PipelineError("Vẫn còn đoạn chưa có bản dịch. Hãy nhập tiếng Việt hoặc bỏ qua đoạn đó.")
    if not any(part.vietnamese.strip() for part in project.segments):
        raise PipelineError("Cần ít nhất một đoạn tiếng Việt để xuất.")
    if project.provider_key not in PROVIDERS or not project.voice:
        raise PipelineError("Hãy chọn giọng tiếng Việt.")


def check_voice_timing(project, progress, cancel=None):
    validate_voice_project(project)
    return [timing for timing, _, _ in fit_voice(project, progress, cancel, check_all=True)]


def export_project(project, destination, progress, cancel=None):
    validate_voice_project(project)
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", project.title).strip(" .")[:70].rstrip(" .") or "Video"
    label = f"{title} - Tieng Viet - {uuid4().hex[:6]}"
    with tempfile.TemporaryDirectory(prefix="render-", dir=project.folder) as temp:
        timeline = Path(temp) / "voice.pcm"
        fast = render_voice(project, timeline, progress, cancel)
        check_cancel(cancel)
        staging = Path(tempfile.mkdtemp(prefix=".long-tieng-viet-", dir=destination))
        try:
            audio_args = ["-f", "s16le", "-ar", voice_rate(project), "-ac", 1, "-i", timeline]
            encode_media((*audio_args, "-c:a", "libmp3lame", "-q:a", 2, staging / "Tieng Viet.mp3"),
                         project.duration, progress, "export", "Đang xuất MP3 · Tệp 1/2", cancel)
            encode_media(("-i", project.video, "-itsoffset", f"{project.video_offset:.8f}", *audio_args,
                          "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
                          "-metadata:s:a:0", "language=vie", "-movflags", "+faststart", staging / "Tieng Viet.mp4"),
                         project.duration + project.video_offset, progress, "export", "Đang xuất MP4 · Tệp 2/2", cancel)
            check_cancel(cancel)
            final = destination / label
            staging.rename(final)
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
    return final, fast
