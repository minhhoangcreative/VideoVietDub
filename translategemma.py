"""TranslateGemma 4B through a local Ollama server. Everything stays on this machine."""

from __future__ import annotations

import atexit
import ctypes
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
from time import monotonic, sleep
import urllib.error
import urllib.request
import zipfile

from runtime import DATA, FileLock, PipelineError, check_cancel, format_timestamp


LOG = logging.getLogger(__name__)
MODEL = "translategemma:4b"
LABEL = "TranslateGemma 4B"
OLLAMA_VERSION = "0.40.19"
OLLAMA_FILE = "ollama-windows-amd64.zip"
OLLAMA_URL = f"https://github.com/ollama/ollama/releases/download/v{OLLAMA_VERSION}/{OLLAMA_FILE}"
OLLAMA_SHA256 = "0114b9f103d783b96f14390cf7f11d0fa360040b3ee9941f370fdee503cca308"
OLLAMA_BYTES = 1_718_318_809
MODEL_BYTES = 3_300_000_000
# TranslateGemma first shipped in Ollama 0.24.0; older servers reject the model.
MIN_OLLAMA = (0, 24, 0)
HOSTS = ("127.0.0.1:11434", "127.0.0.1:11435")
KEEP_ALIVE = "10m"
NUM_CTX = 4096
PROMPT_VERSION = 3
BLOCK_LINES = 10
BLOCK_CHARS = 1200
GB = 1_000_000_000
SCRIPT_LANGUAGES = {"ja", "zh", "zh-Hans", "zh-Hant", "ko", "yue"}

# Whisper language codes -> (TranslateGemma code, English name). Unknown codes fall back to langcodes.
LANGUAGES = {
    "en": ("en", "English"), "zh": ("zh-Hans", "Chinese"), "de": ("de", "German"), "es": ("es", "Spanish"),
    "ru": ("ru", "Russian"), "ko": ("ko", "Korean"), "fr": ("fr", "French"), "ja": ("ja", "Japanese"),
    "pt": ("pt", "Portuguese"), "tr": ("tr", "Turkish"), "pl": ("pl", "Polish"), "ca": ("ca", "Catalan"),
    "nl": ("nl", "Dutch"), "ar": ("ar", "Arabic"), "sv": ("sv", "Swedish"), "it": ("it", "Italian"),
    "id": ("id", "Indonesian"), "hi": ("hi", "Hindi"), "fi": ("fi", "Finnish"), "vi": ("vi", "Vietnamese"),
    "he": ("he", "Hebrew"), "uk": ("uk", "Ukrainian"), "el": ("el", "Greek"), "ms": ("ms", "Malay"),
    "cs": ("cs", "Czech"), "ro": ("ro", "Romanian"), "da": ("da", "Danish"), "hu": ("hu", "Hungarian"),
    "ta": ("ta", "Tamil"), "no": ("no", "Norwegian"), "th": ("th", "Thai"), "ur": ("ur", "Urdu"),
    "hr": ("hr", "Croatian"), "bg": ("bg", "Bulgarian"), "lt": ("lt", "Lithuanian"), "la": ("la", "Latin"),
    "mi": ("mi", "Maori"), "ml": ("ml", "Malayalam"), "cy": ("cy", "Welsh"), "sk": ("sk", "Slovak"),
    "te": ("te", "Telugu"), "fa": ("fa", "Persian"), "lv": ("lv", "Latvian"), "bn": ("bn", "Bengali"),
    "sr": ("sr", "Serbian"), "az": ("az", "Azerbaijani"), "sl": ("sl", "Slovenian"), "kn": ("kn", "Kannada"),
    "et": ("et", "Estonian"), "mk": ("mk", "Macedonian"), "br": ("br", "Breton"), "eu": ("eu", "Basque"),
    "is": ("is", "Icelandic"), "hy": ("hy", "Armenian"), "ne": ("ne", "Nepali"), "mn": ("mn", "Mongolian"),
    "bs": ("bs", "Bosnian"), "kk": ("kk", "Kazakh"), "sq": ("sq", "Albanian"), "sw": ("sw", "Swahili"),
    "gl": ("gl", "Galician"), "mr": ("mr", "Marathi"), "pa": ("pa", "Punjabi"), "si": ("si", "Sinhala"),
    "km": ("km", "Central Khmer"), "sn": ("sn", "Shona"), "yo": ("yo", "Yoruba"), "so": ("so", "Somali"),
    "af": ("af", "Afrikaans"), "oc": ("oc", "Occitan"), "ka": ("ka", "Georgian"), "be": ("be", "Belarusian"),
    "tg": ("tg", "Tajik"), "sd": ("sd", "Sindhi"), "gu": ("gu", "Gujarati"), "am": ("am", "Amharic"),
    "yi": ("yi", "Yiddish"), "lo": ("lo", "Lao"), "uz": ("uz", "Uzbek"), "fo": ("fo", "Faroese"),
    "ht": ("ht", "Haitian"), "ps": ("ps", "Pashto"), "tk": ("tk", "Turkmen"), "nn": ("nn", "Norwegian Nynorsk"),
    "mt": ("mt", "Maltese"), "sa": ("sa", "Sanskrit"), "lb": ("lb", "Luxembourgish"), "my": ("my", "Burmese"),
    "bo": ("bo", "Tibetan"), "tl": ("tl", "Tagalog"), "mg": ("mg", "Malagasy"), "as": ("as", "Assamese"),
    "tt": ("tt", "Tatar"), "haw": ("haw", "Hawaiian"), "ln": ("ln", "Lingala"), "ha": ("ha", "Hausa"),
    "ba": ("ba", "Bashkir"), "jw": ("jv", "Javanese"), "jv": ("jv", "Javanese"), "su": ("su", "Sundanese"),
    "yue": ("yue", "Cantonese"),
}
SIMPLIFIED = "们这个来说时间对为与国学后么经还开关门问长体样实现发点无电"
TRADITIONAL = "們這個來說時間對為與國學後麼經還開關門問長體樣實現發點無電"

PROMPT = (
    "You are a professional {source} ({source_code}) to Vietnamese (vi) translator. Your goal is to accurately "
    "convey the meaning and nuances of the original {source} text while adhering to Vietnamese grammar, "
    "vocabulary, and cultural sensitivities.\n"
    "Produce only the Vietnamese translation, without any additional explanations or commentary. "
    "Please translate the following {source} text into Vietnamese:"
)
# TranslateGemma translates everything after the prompt and follows no extra instructions, so context is
# given as a block of numbered lines. The model keeps the "[n]" markers, which map each line back to its
# own segment (and therefore its own timestamp).
MARKER = re.compile(r"\[(\d{1,3})\]")
LEADING = re.compile(r"^(?:target text|bản dịch|translation|dịch)\s*[:：]\s*", re.IGNORECASE)


class TranslatorUnavailable(PipelineError):
    """TranslateGemma cannot be set up; the caller falls back to M2M100."""


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def source_language(code, text=""):
    if code == "zh" and sum(text.count(char) for char in TRADITIONAL) > sum(text.count(char) for char in SIMPLIFIED):
        return "zh-Hant", "Chinese"
    if code in LANGUAGES:
        return LANGUAGES[code]
    try:
        from langcodes import Language

        name = Language.get(code).display_name("en")
    except Exception:
        name = ""
    # langcodes never fails; it labels anything it does not know this way.
    return (code, name) if name and not name.startswith("Unknown language") else (code, code)


def build_prompt(source, code, lines):
    """One line, or several numbered lines that the model translates as one passage."""
    body = "\n".join(f"[{number}] {line}" for number, line in enumerate(lines, 1)) if len(lines) > 1 else lines[0]
    # TranslateGemma is trained with two blank lines before the text.
    return PROMPT.format(source=source, source_code=code) + "\n\n\n" + body


def split_block(output, count):
    """Translations in line order, or None when the model did not keep every "[n]" marker."""
    marks = list(MARKER.finditer(output))
    if [int(mark.group(1)) for mark in marks] != list(range(1, count + 1)):
        return None
    pieces = []
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(output)
        piece = clean_text(output[mark.end():end])
        if not piece:
            return None
        pieces.append(piece)
    return pieces


def blocks(parts, characters):
    """Consecutive groups small enough to keep their markers and fit the context window."""
    group, size = [], 0
    for part in parts:
        if group and (len(group) >= BLOCK_LINES or size + len(part.original) > characters):
            yield group
            group, size = [], 0
        group.append(part)
        size += len(part.original)
    if group:
        yield group


def clean_text(text):
    text = LEADING.sub("", text.strip())
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    joined = " ".join(lines)
    if len(joined) > 1 and joined[0] == joined[-1] and joined[0] in "\"“”'‘’":
        joined = joined[1:-1].strip() or joined
    return joined


def announce(progress, label, ratio=None, detail=""):
    from pipeline import Progress

    progress(Progress("translate", label, ratio, detail))


def remaining_text(seconds):
    if seconds >= 90:
        return f"còn khoảng {round(seconds / 60)} phút"
    return f"còn khoảng {max(1, round(seconds))} giây"


def version_tuple(version):
    numbers = re.findall(r"\d+", version or "")
    return tuple(int(number) for number in numbers[:3])


def supports(version):
    parts = version_tuple(version) if isinstance(version, str) else tuple(version or ())
    return len(parts) == 3 and parts >= MIN_OLLAMA


def probe(host):
    """Ollama version for a host, "" when another program holds the port, None when nothing listens."""
    address, _, port = host.rpartition(":")
    try:
        socket.create_connection((address, int(port)), timeout=0.5).close()
    except OSError:
        return None
    try:
        with urllib.request.urlopen(f"http://{host}/api/version", timeout=2) as response:
            return json.loads(response.read()).get("version", "")
    except Exception:
        return ""


def disk_free(folder):
    try:
        return shutil.disk_usage(folder).free
    except OSError:
        return 0


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url, target, sha256, size, report, cancel):
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    for attempt in range(3):
        try:
            offset = part.stat().st_size if part.is_file() else 0
            if offset >= size:
                break
            headers = {"User-Agent": "LongTiengViet/1.0"}
            if offset:
                headers["Range"] = f"bytes={offset}-"
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as response:
                if offset and response.status != 206:
                    offset = 0
                length = response.headers.get("Content-Length")
                total = offset + int(length) if offset and length else size
                with part.open("ab" if offset else "wb") as output:
                    received, shown = offset, 0
                    while True:
                        check_cancel(cancel)
                        chunk = response.read(1 << 20)
                        if not chunk:
                            break
                        output.write(chunk)
                        received += len(chunk)
                        if received - shown >= 32 << 20 or received >= total:
                            report(min(1, received / total), received, total)
                            shown = received
            break
        except (urllib.error.URLError, OSError, ValueError) as error:
            if attempt == 2:
                raise TranslatorUnavailable(
                    f"Không tải được Ollama. Kiểm tra kết nối và thử lại, hoặc chọn M2M100.\n{error}"
                ) from error
            LOG.warning("Ollama download attempt %s failed: %s", attempt + 1, error)
            sleep(3)
    if file_digest(part) != sha256:
        part.unlink(missing_ok=True)
        raise TranslatorUnavailable("Tệp Ollama tải về không đúng checksum. Hãy thử lại, hoặc chọn M2M100.")
    part.replace(target)


def extract(archive, folder, report, cancel):
    staging = folder.with_name(f"{folder.name}.partial-{os.getpid()}")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        with zipfile.ZipFile(archive) as zipped:
            members = zipped.infolist()
            total = sum(member.file_size for member in members) or 1
            done = 0
            for member in members:
                check_cancel(cancel)
                name = Path(member.filename)
                if name.is_absolute() or ".." in name.parts:
                    raise TranslatorUnavailable("Gói Ollama có đường dẫn không hợp lệ.")
                zipped.extract(member, staging)
                done += member.file_size
                report(done / total)
        executable = next((path for path in (staging / "ollama.exe", *staging.glob("*/ollama.exe")) if path.is_file()),
                          None)
        if executable is None:
            raise TranslatorUnavailable("Không tìm thấy ollama.exe trong gói tải về.")
        if executable.parent != staging:
            for item in executable.parent.iterdir():
                shutil.move(str(item), staging / item.name)
        shutil.rmtree(folder, ignore_errors=True)
        staging.replace(folder)
    except zipfile.BadZipFile as error:
        archive.unlink(missing_ok=True)
        raise TranslatorUnavailable("Gói Ollama tải về bị hỏng. Hãy thử lại, hoặc chọn M2M100.") from error
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def process_path(pid):
    """Executable of a running process (normalised for comparison), or None when it is gone."""
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return os.path.normcase(buffer.value)
        return None
    finally:
        kernel32.CloseHandle(handle)


def kill_tree(pid):
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)


class Ollama:
    """Finds, installs and runs one Ollama server shared by every app window.

    Each window holds a lock file in ``users`` while it may use the server. The window that
    starts a server records it in ``owner``; the last window to close stops it. A server the
    user runs themselves is only ever used, never stopped.
    """

    folder = DATA / "ollama"
    binary = folder / "ollama.exe"
    users = DATA / "ollama-users"
    owner = DATA / "ollama-owner.json"
    gate = DATA / "ollama-setup.lock"

    def __init__(self):
        self.process = None   # Popen, only in the window that started the server
        self.server = None    # (host, pid, executable) of a server this app may stop
        self.log = None
        self.url = f"http://{HOSTS[0]}"
        self.version = ""
        self.user = None
        atexit.register(self.exit)

    def register(self):
        if self.user is None:
            self.user = FileLock(self.users / f"{os.getpid()}.lock")
            self.user.acquire()

    def others_alive(self):
        alive = False
        for path in self.users.glob("*.lock"):
            if self.user is not None and path == self.user.path:
                continue
            lock = FileLock(path)
            if lock.acquire(blocking=False):
                lock.release()
                path.unlink(missing_ok=True)
            else:
                alive = True
        return alive

    def adopt(self, host):
        """Remembers a server another window started, so this window can stop it when it is the last."""
        try:
            server = json.loads(self.owner.read_text(encoding="utf-8"))
            pid = int(server["pid"])
            if server.get("host") == host and process_path(pid) == os.path.normcase(str(server.get("path"))):
                self.server = (host, pid, server["path"])
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def running(self):
        for host in HOSTS:
            version = probe(host)
            if supports(version):
                self.url = f"http://{host}"
                self.version = version
                self.adopt(host)
                return version
        return None

    def find_binary(self):
        candidates = [self.binary, shutil.which("ollama"), shutil.which("ollama.exe")]
        for variable in ("LOCALAPPDATA", "ProgramFiles"):
            if os.environ.get(variable):
                candidates.append(Path(os.environ[variable]) / "Programs" / "Ollama" / "ollama.exe")
        return next((Path(candidate) for candidate in candidates if candidate and Path(candidate).is_file()), None)

    def binary_version(self, binary):
        try:
            result = subprocess.run([str(binary), "--version"], capture_output=True, text=True, timeout=60,
                                    encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
            return version_tuple(result.stdout + result.stderr)
        except (OSError, subprocess.SubprocessError):
            return ()

    def install(self, progress, cancel):
        need = OLLAMA_BYTES + MODEL_BYTES + GB
        free = disk_free(DATA)
        if free < need:
            raise TranslatorUnavailable(
                f"Ổ đĩa còn {free / GB:.1f} GB, cần khoảng {need / GB:.1f} GB cho Ollama và mô hình "
                "TranslateGemma. Hãy giải phóng chỗ hoặc chọn M2M100."
            )
        archive = DATA / "downloads" / OLLAMA_FILE
        if archive.is_file() and file_digest(archive) != OLLAMA_SHA256:
            archive.unlink()
        if not archive.is_file():
            announce(progress, "Đang tải Ollama (~1.7 GB)", detail="Lần đầu có thể mất vài phút.")
            download(OLLAMA_URL, archive, OLLAMA_SHA256, OLLAMA_BYTES,
                     lambda ratio, received, total: announce(
                         progress, "Đang tải Ollama", ratio, f"{received / 2**20:.0f} / {total / 2**20:.0f} MB"),
                     cancel)
        announce(progress, "Đang giải nén Ollama…")
        extract(archive, self.folder, lambda ratio: announce(progress, "Đang giải nén Ollama", ratio), cancel)
        version = self.binary_version(self.binary)
        if not supports(version):
            raise TranslatorUnavailable("Ollama vừa cài không chạy được. Chạy lại bộ cài để cập nhật Microsoft "
                                        "Visual C++ Runtime, hoặc chọn M2M100.")
        LOG.info("Installed Ollama %s", ".".join(map(str, version)))
        return self.binary

    def start(self, binary, progress, cancel):
        host = next((host for host in HOSTS if probe(host) is None), None)
        if host is None:
            raise TranslatorUnavailable("Cổng 11434 và 11435 đang bị chương trình khác chiếm. Hãy đóng chương "
                                        "trình đó hoặc chọn M2M100.")
        announce(progress, "Đang khởi động Ollama…")
        self.url = f"http://{host}"
        environment = {**os.environ, "OLLAMA_HOST": host, "OLLAMA_NUM_PARALLEL": "1", "OLLAMA_MAX_LOADED_MODELS": "1"}
        # os.add_dll_directory() in the app does not reach child processes: hand Ollama the bundled
        # Visual C++ Runtime through PATH so it also starts on a clean PC.
        runtime = Path(__file__).resolve().parent / "vc-runtime"
        if runtime.is_dir():
            environment["PATH"] = f"{runtime};{environment.get('PATH', '')}"
        self.log = (DATA / "ollama.log").open("ab")
        try:
            self.process = subprocess.Popen(
                [str(binary), "serve"], cwd=str(binary.parent), env=environment, stdin=subprocess.DEVNULL,
                stdout=self.log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError as error:
            self.stop()
            raise TranslatorUnavailable(f"Không khởi động được Ollama.\n{error}") from error
        deadline = monotonic() + 180
        while monotonic() < deadline:
            check_cancel(cancel)
            if self.process.poll() is not None:
                self.stop()
                raise TranslatorUnavailable(
                    "Ollama thoát ngay sau khi khởi động. Chạy lại bộ cài để cập nhật Microsoft Visual C++ "
                    "Runtime, hoặc chọn M2M100. Chi tiết trong ollama.log."
                )
            version = probe(host)
            if version:
                self.version = version
                self.server = (host, self.process.pid, str(binary))
                temporary = self.owner.with_suffix(f".{os.getpid()}.tmp")
                temporary.write_text(json.dumps({"host": host, "pid": self.process.pid, "path": str(binary)}),
                                     encoding="utf-8")
                temporary.replace(self.owner)
                LOG.info("Ollama %s listening on %s", version, host)
                return version
            sleep(0.5)
        self.stop()
        raise TranslatorUnavailable("Ollama không phản hồi sau 3 phút. Xem ollama.log hoặc chọn M2M100.")

    def ensure(self, progress, cancel):
        announce(progress, "Đang kiểm tra Ollama…")
        self.register()
        found = self.running()
        if found:
            return found
        # One window sets Ollama up; the others wait for it instead of downloading everything twice.
        gate = FileLock(self.gate)
        gate.acquire(cancel=cancel,
                     on_wait=lambda: announce(progress, "Cửa sổ khác đang cài Ollama. Đang chờ…"))
        try:
            check_cancel(cancel)
            found = self.running()
            if found:
                return found
            binary = self.find_binary()
            if binary is None or not supports(self.binary_version(binary)):
                binary = self.install(progress, cancel)
            return self.start(binary, progress, cancel)
        finally:
            gate.release()

    def forget(self):
        self.server = None
        self.owner.unlink(missing_ok=True)

    def stop(self):
        """Stops the server this window started itself, for instance right after a failed start."""
        process, self.process = self.process, None
        log, self.log = self.log, None
        if process is not None and process.poll() is None:
            # Take the model runner down with the server so no memory stays allocated.
            kill_tree(process.pid)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
        if log is not None:
            log.close()
        if self.server is not None and self.server[1] == (process.pid if process else None):
            self.forget()

    def exit(self):
        """The last window to close stops a server this app started; the user's own server is left alone."""
        try:
            if not self.others_alive():
                server = self.server
                if self.process is not None and self.process.poll() is None:
                    self.stop()
                elif server is not None:
                    if process_path(server[1]) == os.path.normcase(server[2]):
                        kill_tree(server[1])
                    self.forget()
            if self.log is not None:
                self.log.close()
                self.log = None
            if self.user is not None:
                self.user.release()
                self.user.path.unlink(missing_ok=True)
        except Exception:
            LOG.warning("Could not shut down Ollama cleanly", exc_info=True)

    def call(self, path, payload=None, timeout=60):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(self.url + path, data=data, method="POST" if data is not None else "GET",
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            raise ApiError(error.code, error.read().decode("utf-8", errors="replace")) from error
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise ApiError(0, str(error)) from error

    def stream(self, path, payload, cancel, timeout=600):
        request = urllib.request.Request(self.url + path, data=json.dumps(payload).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json"})
        try:
            # Closing the response early (cancel) makes Ollama stop generating.
            with urllib.request.urlopen(request, timeout=timeout) as response:
                for line in response:
                    check_cancel(cancel)
                    if line.strip():
                        event = json.loads(line)
                        if event.get("error"):
                            raise ApiError(0, event["error"])
                        yield event
        except urllib.error.HTTPError as error:
            raise ApiError(error.code, error.read().decode("utf-8", errors="replace")) from error
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise ApiError(0, str(error)) from error

    def model_present(self):
        try:
            return self.call("/api/show", {"model": MODEL})
        except ApiError as error:
            if error.status == 404:
                return None
            raise

    def ensure_model(self, progress, cancel):
        shown = self.model_present()
        if shown is None:
            free = disk_free(Path.home())
            if free < MODEL_BYTES:
                raise TranslatorUnavailable(
                    f"Ổ đĩa còn {free / GB:.1f} GB, cần khoảng {MODEL_BYTES / GB:.1f} GB cho mô hình "
                    "TranslateGemma. Hãy giải phóng chỗ hoặc chọn M2M100."
                )
            announce(progress, f"Đang tải mô hình {LABEL} (~3.3 GB)", detail="Lần đầu có thể mất vài phút.")
            for event in self.stream("/api/pull", {"model": MODEL, "stream": True}, cancel, timeout=120):
                completed, total = event.get("completed") or 0, event.get("total") or 0
                if total:
                    announce(progress, f"Đang tải mô hình {LABEL}", completed / total,
                             f"{completed / 2**20:.0f} / {total / 2**20:.0f} MB")
                elif event.get("status"):
                    announce(progress, f"Đang tải mô hình {LABEL}", detail=event["status"])
            shown = self.model_present()
        if shown is None:
            raise TranslatorUnavailable(f"Ollama không tải được mô hình {LABEL}. Xem ollama.log hoặc chọn M2M100.")
        details = shown.get("details") or {}
        info = shown.get("model_info") or {}
        return (f"{MODEL}:{details.get('parameter_size', '')}:{details.get('quantization_level', '')}:"
                f"{info.get('general.architecture', '')}")

    def unload(self):
        try:
            self.call("/api/generate", {"model": MODEL, "keep_alive": 0}, timeout=60)
        except ApiError as error:
            LOG.warning("Could not unload TranslateGemma: %s", error)


OLLAMA = Ollama()


class Cache:
    def __init__(self, model):
        DATA.mkdir(parents=True, exist_ok=True)
        self.model = model
        self.connection = sqlite3.connect(DATA / "translations.sqlite", timeout=30)
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS translations ("
            "key TEXT PRIMARY KEY, source TEXT NOT NULL, vietnamese TEXT NOT NULL, created REAL NOT NULL)"
        )

    def key(self, language, text):
        seed = f"{PROMPT_VERSION}\n{self.model}\n{language}\n{text}".encode("utf-8")
        return hashlib.sha256(seed).hexdigest()

    def get(self, language, texts):
        keys = [self.key(language, text) for text in texts]
        found = {}
        # SQLite caps the number of bound parameters per statement.
        for offset in range(0, len(keys), 500):
            chunk = keys[offset:offset + 500]
            rows = self.connection.execute(
                f"SELECT key, vietnamese FROM translations WHERE key IN ({','.join('?' * len(chunk))})", chunk
            ).fetchall()
            found.update(rows)
        return found

    def put(self, language, text, vietnamese):
        self.connection.execute("INSERT OR REPLACE INTO translations VALUES (?, ?, ?, ?)",
                                (self.key(language, text), text, vietnamese, monotonic()))

    def close(self):
        self.connection.execute(
            "DELETE FROM translations WHERE rowid IN ("
            "SELECT rowid FROM translations ORDER BY created DESC LIMIT -100000)"
        )
        self.connection.commit()
        self.connection.close()


def pending_downloads():
    """Items that still need downloading before TranslateGemma can run; empty when it is ready."""
    items = []
    running = OLLAMA.running()
    if running is None and OLLAMA.find_binary() is None:
        items.append("Ollama (~1.7 GB)")
    if running is not None:
        present = OLLAMA.model_present() is not None
    else:
        present = (Path.home() / ".ollama" / "models" / "manifests" / "registry.ollama.ai" / "library"
                   / "translategemma" / "4b").is_file()
    if not present:
        items.append(f"mô hình {LABEL} (~3.3 GB)")
    return items


def translate_line(ollama, prompt, limit, cancel):
    """Returns (raw output, done_reason)."""
    options = {"temperature": 0, "seed": 0, "num_ctx": NUM_CTX, "num_predict": limit}
    output, reason = "", ""
    for event in ollama.stream("/api/generate", {"model": MODEL, "prompt": prompt, "stream": True,
                                                  "options": options, "keep_alive": KEEP_ALIVE}, cancel):
        output += event.get("response", "")
        if event.get("done"):
            reason = event.get("done_reason") or "stop"
    return output, reason


class Translator:
    """Sends blocks of numbered lines, splitting a block in halves until every line is translated."""

    def __init__(self, ollama, source, code, script):
        self.ollama = ollama
        self.source = source
        self.code = code
        self.script = script

    def limit(self, parts):
        size = sum(len(part.original) for part in parts)
        return min(2048, int(size * (1.6 if self.script else 0.9)) + 100)

    def request(self, parts, limit, cancel):
        prompt = build_prompt(self.source, self.code, [part.original for part in parts])
        for attempt in range(2):
            try:
                return translate_line(self.ollama, prompt, limit, cancel)
            except ApiError as error:
                LOG.warning("TranslateGemma failed at %.2fs (attempt %s): %s", parts[0].start, attempt + 1, error)
                if attempt:
                    raise TranslatorUnavailable(
                        f"Ollama gặp lỗi khi dịch đoạn tại {format_timestamp(parts[0].start)}. Máy có thể thiếu bộ nhớ. "
                        f"Hãy chọn M2M100 hoặc thử lại.\n{str(error)[:300]}"
                    ) from error
                sleep(2)
        return "", ""

    def one(self, part, cancel):
        output, reason = self.request([part], self.limit([part]), cancel)
        text = clean_text(output)
        echoed = self.code not in {"vi", "yue"}
        if (not text or (echoed and text == part.original.strip())) and reason == "length":
            output, _ = self.request([part], self.limit([part]) * 2, cancel)
            text = clean_text(output)
        if not text or (echoed and text == part.original.strip()):
            LOG.info("TranslateGemma could not translate the line at %.2fs", part.start)
            return None
        return text

    def lines(self, parts, cancel):
        """Translations aligned with parts; None for a line the model would not translate."""
        check_cancel(cancel)
        if len(parts) == 1:
            return [self.one(parts[0], cancel)]
        output, reason = self.request(parts, self.limit(parts), cancel)
        pieces = split_block(output, len(parts))
        if pieces is None and reason == "length":
            output, _ = self.request(parts, self.limit(parts) * 2, cancel)
            pieces = split_block(output, len(parts))
        if pieces is not None:
            return pieces
        LOG.info("TranslateGemma dropped the line markers on %s lines; splitting the block", len(parts))
        middle = len(parts) // 2
        return self.lines(parts[:middle], cancel) + self.lines(parts[middle:], cancel)


def translate_gemma(project, progress, cancel=None):
    """Fill vietnamese for pending segments. Returns notes; raises TranslatorUnavailable if unusable."""
    parts = [part for part in project.segments if part.vietnamese is None and part.original.strip()]
    if not parts:
        return []
    code, source = source_language(project.language, " ".join(part.original for part in project.segments[:200]))
    script = code in SCRIPT_LANGUAGES
    label = f"Đang dịch bằng {LABEL}"
    ollama = OLLAMA
    version = ollama.ensure(progress, cancel)
    if not supports(version):
        ollama.stop()
        raise TranslatorUnavailable(f"Ollama {version} trên máy quá cũ cho {LABEL} (cần từ 0.24.0). "
                                    "Hãy cập nhật Ollama hoặc chọn M2M100.")
    model = ollama.ensure_model(progress, cancel)
    cache = Cache(model)
    notes = []
    failed = 0
    try:
        total = len(parts)
        known = cache.get(code, [part.original for part in parts])
        for part in parts:
            part.vietnamese = known.get(cache.key(code, part.original))
        remaining = [part for part in parts if part.vietnamese is None]
        cached = total - len(remaining)
        announce(progress, label, cached / total,
                 f"{cached}/{total} đoạn đã dịch" + (f" · {cached} đoạn lấy từ bộ nhớ đệm" if cached else ""))
        if cached:
            project.save()
        translator = Translator(ollama, source, code, script)
        started = monotonic()
        handled = 0
        for group in blocks(remaining, BLOCK_CHARS // 2 if script else BLOCK_CHARS):
            check_cancel(cancel)
            pieces = translator.lines(group, cancel)
            for part, text in zip(group, pieces, strict=True):
                if text is None:
                    failed += 1
                    continue
                part.vietnamese = text
                cache.put(code, part.original, text)
            project.save()
            handled += len(group)
            left = (monotonic() - started) / handled * (len(remaining) - handled)
            announce(progress, label, (cached + handled) / total,
                     f"{cached + handled}/{total} đoạn đã dịch · {remaining_text(left)}" if left > 5 else
                     f"{cached + handled}/{total} đoạn đã dịch")
        if failed:
            notes.append(f"{failed} đoạn {LABEL} không dịch được nên đã chuyển sang M2M100.")
    finally:
        cache.close()
        ollama.unload()
    return notes
