"""The Ollama server that hosts TranslateGemma: found, installed, started and shared by every app window."""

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
import subprocess
from time import monotonic, sleep
import urllib.error
import urllib.request
import zipfile

from videovietdub.core.models import Progress
from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.runtime.locking import FileLock
from videovietdub.runtime.logging_setup import open_process_log
from videovietdub.runtime.paths import data_dir, model_storage, vc_runtime_dir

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
GB = 1_000_000_000


class TranslatorUnavailable(PipelineError):
    """TranslateGemma cannot be set up; the caller falls back to M2M100."""


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def announce(progress, label, ratio=None, detail=""):
    progress(Progress("translate", label, ratio, detail))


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
    """Downloads with resume support and a SHA-256 check; ``report(ratio, received, total)`` shows progress."""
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
        executable = next(
            (path for path in (staging / "ollama.exe", *staging.glob("*/ollama.exe")) if path.is_file()), None
        )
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
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    )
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
    subprocess.run(
        ["taskkill", "/PID", str(pid), "/T", "/F"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


class Ollama:
    """Finds, installs and runs one Ollama server shared by every app window.

    Each window holds a lock file in ``users`` while it may use the server. The window that
    starts a server records it in ``owner``; the last window to close stops it. A server the
    user runs themselves is only ever used, never stopped. Paths are resolved on use so that
    tests can redirect the data folder.
    """

    def __init__(self):
        self.process = None  # Popen, only in the window that started the server
        self.server = None  # (host, pid, executable) of a server this app may stop
        self.log = None
        self.url = f"http://{HOSTS[0]}"
        self.version = ""
        self.user = None
        atexit.register(self.exit)

    @property
    def folder(self):
        return data_dir() / "ollama"

    @property
    def binary(self):
        return self.folder / "ollama.exe"

    @property
    def model_override(self):
        storage = model_storage()
        return storage / "ollama-models" if storage is not None else None

    @property
    def models(self):
        if self.model_override is not None:
            return self.model_override
        if directory := os.environ.get("OLLAMA_MODELS"):
            return Path(directory)
        return Path.home() / ".ollama" / "models"

    @property
    def users(self):
        return data_dir() / "ollama-users"

    @property
    def owner(self):
        return data_dir() / "ollama-owner.json"

    @property
    def gate(self):
        return data_dir() / "ollama-setup.lock"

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

    def managed_server(self):
        """Returns the app-owned server and its model override, including servers from older versions."""
        try:
            server = json.loads(self.owner.read_text(encoding="utf-8"))
            host, pid, path = server["host"], int(server["pid"]), server["path"]
            if host in HOSTS and process_path(pid) == os.path.normcase(path):
                models = Path(server["models"]) if server.get("models") else None
                return (host, pid, path), models
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None, None

    def running(self):
        server, models = self.managed_server()
        if server is not None and models == self.model_override:
            host = server[0]
            if supports(version := probe(host)):
                self.server = server
                self.url = f"http://{host}"
                self.version = version
                return version
        if self.model_override is None:
            for host in HOSTS:
                if server is not None and host == server[0]:
                    continue
                if supports(version := probe(host)):
                    self.url = f"http://{host}"
                    self.version = version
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
            result = subprocess.run(
                [str(binary), "--version"],
                capture_output=True,
                text=True,
                timeout=60,
                encoding="utf-8",
                errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return version_tuple(result.stdout + result.stderr)
        except (OSError, subprocess.SubprocessError):
            return ()

    def install(self, progress, cancel):
        # This volume holds the archive and the extracted runtime. Check the model volume separately.
        need = 2 * OLLAMA_BYTES + GB
        free = disk_free(data_dir())
        if free < need:
            raise TranslatorUnavailable(
                f"Ổ đĩa chứa dữ liệu ứng dụng còn {free / GB:.1f} GB, cần khoảng {need / GB:.1f} GB "
                "để cài Ollama. Hãy giải phóng chỗ hoặc chọn M2M100."
            )
        archive = data_dir() / "downloads" / OLLAMA_FILE
        if archive.is_file() and file_digest(archive) != OLLAMA_SHA256:
            archive.unlink()
        if not archive.is_file():
            announce(progress, "Đang tải Ollama (~1.7 GB)", detail="Lần đầu có thể mất vài phút.")
            download(
                OLLAMA_URL,
                archive,
                OLLAMA_SHA256,
                OLLAMA_BYTES,
                lambda ratio, received, total: announce(
                    progress, "Đang tải Ollama", ratio, f"{received / 2**20:.0f} / {total / 2**20:.0f} MB"
                ),
                cancel,
            )
        announce(progress, "Đang giải nén Ollama…")
        extract(archive, self.folder, lambda ratio: announce(progress, "Đang giải nén Ollama", ratio), cancel)
        version = self.binary_version(self.binary)
        if not supports(version):
            raise TranslatorUnavailable(
                "Ollama vừa cài không chạy được. Chạy lại bộ cài để cập nhật Microsoft "
                "Visual C++ Runtime, hoặc chọn M2M100."
            )
        LOG.info("Installed Ollama %s", ".".join(map(str, version)))
        return self.binary

    def start(self, binary, progress, cancel):
        host = next((host for host in HOSTS if probe(host) is None), None)
        if host is None:
            raise TranslatorUnavailable(
                "Cổng 11434 và 11435 đang bị chương trình khác chiếm. Hãy đóng chương trình đó hoặc chọn M2M100."
            )
        announce(progress, "Đang khởi động Ollama…")
        self.url = f"http://{host}"
        environment = {**os.environ, "OLLAMA_HOST": host, "OLLAMA_NUM_PARALLEL": "1", "OLLAMA_MAX_LOADED_MODELS": "1"}
        override = self.model_override
        if override is not None:
            try:
                override.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                raise TranslatorUnavailable(
                    f"Không mở được thư mục model AI. Hãy kiểm tra ổ đĩa và quyền ghi.\n{override}"
                ) from error
            environment["OLLAMA_MODELS"] = str(override)
        # os.add_dll_directory() in the app does not reach child processes: hand Ollama the bundled
        # Visual C++ Runtime through PATH so it also starts on a clean PC.
        runtime = vc_runtime_dir()
        if runtime.is_dir():
            environment["PATH"] = f"{runtime};{environment.get('PATH', '')}"
        self.log = open_process_log(data_dir() / "ollama.log")
        try:
            self.process = subprocess.Popen(
                [str(binary), "serve"],
                cwd=str(binary.parent),
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=self.log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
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
                owner = {
                    "host": host,
                    "pid": self.process.pid,
                    "path": str(binary),
                    "models": str(override) if override is not None else None,
                }
                temporary.write_text(json.dumps(owner), encoding="utf-8")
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
        gate.acquire(cancel=cancel, on_wait=lambda: announce(progress, "Cửa sổ khác đang cài Ollama. Đang chờ…"))
        try:
            check_cancel(cancel)
            found = self.running()
            if found:
                return found
            server, _ = self.managed_server()
            if server is not None:
                raise TranslatorUnavailable(
                    "Ollama của VideoVietDub vẫn đang chạy. Hãy đóng tất cả cửa sổ VideoVietDub rồi mở lại."
                )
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
                server = self.server or self.managed_server()[0]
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
        request = urllib.request.Request(
            self.url + path,
            data=data,
            method="POST" if data is not None else "GET",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            raise ApiError(error.code, error.read().decode("utf-8", errors="replace")) from error
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise ApiError(0, str(error)) from error

    def stream(self, path, payload, cancel, timeout=600):
        request = urllib.request.Request(
            self.url + path,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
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
            folder = self.models
            # Ollama creates its default model directory on first pull.
            while not folder.exists() and folder != folder.parent:
                folder = folder.parent
            free = disk_free(folder)
            if free < MODEL_BYTES:
                raise TranslatorUnavailable(
                    f"Ổ đĩa còn {free / GB:.1f} GB, cần khoảng {MODEL_BYTES / GB:.1f} GB cho mô hình "
                    "TranslateGemma. Hãy giải phóng chỗ hoặc chọn M2M100."
                )
            announce(progress, f"Đang tải mô hình {LABEL} (~3.3 GB)", detail="Lần đầu có thể mất vài phút.")
            for event in self.stream("/api/pull", {"model": MODEL, "stream": True}, cancel, timeout=120):
                completed, total = event.get("completed") or 0, event.get("total") or 0
                if total:
                    announce(
                        progress,
                        f"Đang tải mô hình {LABEL}",
                        completed / total,
                        f"{completed / 2**20:.0f} / {total / 2**20:.0f} MB",
                    )
                elif event.get("status"):
                    announce(progress, f"Đang tải mô hình {LABEL}", detail=event["status"])
            shown = self.model_present()
        if shown is None:
            raise TranslatorUnavailable(f"Ollama không tải được mô hình {LABEL}. Xem ollama.log hoặc chọn M2M100.")
        details = shown.get("details") or {}
        info = shown.get("model_info") or {}
        return (
            f"{MODEL}:{details.get('parameter_size', '')}:{details.get('quantization_level', '')}:"
            f"{info.get('general.architecture', '')}"
        )

    def unload(self):
        try:
            self.call("/api/generate", {"model": MODEL, "keep_alive": 0}, timeout=60)
        except ApiError as error:
            LOG.warning("Could not unload TranslateGemma: %s", error)


OLLAMA = Ollama()


def pending_downloads():
    """Items that still need downloading before TranslateGemma can run; empty when it is ready."""
    items = []
    running = OLLAMA.running()
    if running is None and OLLAMA.find_binary() is None:
        items.append("Ollama (~1.7 GB)")
    if running is not None:
        present = OLLAMA.model_present() is not None
    else:
        present = (OLLAMA.models / "manifests" / "registry.ollama.ai" / "library" / "translategemma" / "4b").is_file()
    if not present:
        items.append(f"mô hình {LABEL} (~3.3 GB)")
    return items
