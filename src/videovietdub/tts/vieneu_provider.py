"""VieNeu-TTS runs in its own venv (SDK 3.8.5 + onnxruntime) and a worker subprocess spoken to over JSON lines."""

from __future__ import annotations

import atexit
import json
import logging
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
from time import monotonic

from videovietdub.runtime.errors import PipelineError, check_cancel
from videovietdub.runtime.locking import FileLock
from videovietdub.runtime.logging_setup import open_process_log
from videovietdub.runtime.paths import SRC_DIR, data_dir, model_storage
from videovietdub.tts.base import TTSProvider, Voice

LOG = logging.getLogger(__name__)
SDK_VERSION = "3.8.5"
PREFERRED_TURBO_VOICES = ("Ngọc Huyền", "Trúc Ly", "Thùy Dung", "Hải Đăng")
VIENEU_ERRORS = {
    "memory": "VieNeu thiếu bộ nhớ khi tạo giọng. Hãy thử v3 Nano.",
    "dependency": "VieNeu thiếu thư viện hoặc Windows không tải được DLL.",
    "model": "VieNeu không tìm thấy tệp mô hình. Hãy kiểm tra kết nối và nạp lại giọng.",
}
WORKER = Path(__file__).with_name("vieneu_worker.py")


class VieNeuError(PipelineError):
    def __init__(self, kind):
        self.kind = kind
        summary = VIENEU_ERRORS.get(kind, f"VieNeu gặp lỗi ({kind}).")
        super().__init__(f"{summary} Xem vieneu.log hoặc chọn Microsoft Edge TTS để tiếp tục.")


def run_setup(command, cancel):
    """Runs a setup command with a 15-minute limit, logging to vieneu.log; raises PipelineError on failure."""
    with open_process_log(data_dir() / "vieneu.log") as log:
        with subprocess.Popen(
            command, stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW
        ) as process:
            try:
                deadline = monotonic() + 900
                while process.poll() is None:
                    check_cancel(cancel)
                    if monotonic() >= deadline:
                        raise PipelineError("Cài VieNeu quá thời gian. Kiểm tra kết nối hoặc chọn Microsoft Edge TTS.")
                    try:
                        process.wait(timeout=0.2)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
            if process.returncode:
                raise PipelineError(
                    "Không cài được VieNeu. Kiểm tra mạng, dung lượng và vieneu.log, hoặc chọn Edge TTS."
                )


def vieneu_python(report, cancel):
    """The venv's python.exe, creating the environment on first use. Windows share one environment and a lock."""
    data_dir().mkdir(parents=True, exist_ok=True)
    root = data_dir() / f"vieneu-{SDK_VERSION}"
    python, marker = root / "Scripts" / "python.exe", root / ".ready"
    if python.is_file() and marker.is_file():
        return python
    lock = FileLock(data_dir() / "vieneu-setup.lock")
    lock.acquire(cancel=cancel, on_wait=lambda: report("Cửa sổ khác đang cài VieNeu. Đang chờ…"))
    try:
        if not (python.is_file() and marker.is_file()):
            report("Đang chuẩn bị môi trường VieNeu CPU…")
            if not python.is_file():
                base = Path(sys._base_executable).with_name("python.exe")
                run_setup([str(base), "-I", "-m", "venv", str(root)], cancel)
            report("Đang cài SDK VieNeu và ONNX Runtime…")
            run_setup(
                [
                    str(python),
                    "-I",
                    "-m",
                    "pip",
                    "--isolated",
                    "install",
                    "--disable-pip-version-check",
                    "--no-compile",
                    "--only-binary=:all:",
                    f"vieneu=={SDK_VERSION}",
                    "onnxruntime==1.32.0",
                ],
                cancel,
            )
            # The check must load the bundled VC++ runtime exactly like the worker does before importing onnxruntime.
            check = (
                f"import sys; sys.path.insert(0, {str(SRC_DIR)!r}); "
                "import videovietdub.runtime as runtime; runtime.use_bundled_vc_runtime(); "
                "from vieneu import Vieneu; import onnxruntime"
            )
            run_setup([str(python), "-I", "-c", check], cancel)
            marker.touch()
    finally:
        lock.release()
    return python


class VieNeuProcess:
    """One worker subprocess per app window, started lazily for the requested mode (v3turbo or v3nano)."""

    def __init__(self):
        self.process = None
        self.mode = None
        self.catalog = []
        atexit.register(self.close)

    def close(self):
        process, self.process = self.process, None
        self.mode = None
        self.catalog = []
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            try:
                process.stdin.close()
            except OSError:
                pass

    @staticmethod
    def read_replies(stream, replies):
        try:
            with stream:
                for line in stream:
                    replies.put(line)
        finally:
            replies.put(None)

    def start(self, mode, report, cancel):
        check_cancel(cancel)
        if self.process is not None and self.process.poll() is None and self.mode == mode:
            return
        self.close()
        python = vieneu_python(report, cancel)
        cache = (model_storage() or data_dir()) / "vieneu-hf"
        cache.mkdir(parents=True, exist_ok=True)
        ready = cache / f".{mode}-{SDK_VERSION}.ready"
        env = {
            **os.environ,
            "HF_HOME": str(cache),
            "HF_HUB_CACHE": str(cache / "hub"),
            "HF_HUB_DISABLE_PROGRESS_BARS": "1",
            "HF_HUB_DISABLE_SYMLINK_WARNING": "1",
            "HF_HUB_DISABLE_XET": "1",
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
        }
        env.pop("PYTHONPATH", None)
        if ready.is_file():
            env["HF_HUB_OFFLINE"] = "1"
        report("Đang nạp mô hình VieNeu. Lần đầu sẽ tự tải từ Hugging Face…")
        self.replies = Queue()
        with open_process_log(data_dir() / "vieneu.log") as log:
            self.process = subprocess.Popen(
                [str(python), "-u", str(WORKER), mode],
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=log,
                encoding="utf-8",
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        Thread(target=self.read_replies, args=(self.process.stdout, self.replies), daemon=True).start()
        self.mode = mode
        try:
            self.catalog = [Voice(**voice) for voice in self.call({"action": "voices"}, cancel, timeout=900)]
            if not self.catalog:
                raise PipelineError("SDK VieNeu chưa trả về giọng dựng sẵn.")
        except PipelineError as error:
            if isinstance(error, VieNeuError) and error.kind == "dependency":
                (python.parents[1] / ".ready").unlink(missing_ok=True)
            else:
                ready.unlink(missing_ok=True)
            self.close()
            raise
        ready.touch()
        LOG.info("VieNeu %s CPU loaded, %d voices", mode, len(self.catalog))

    def call(self, request, cancel, timeout=180):
        try:
            check_cancel(cancel)
            self.process.stdin.write(json.dumps(request, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
            deadline = monotonic() + timeout
            while monotonic() < deadline:
                check_cancel(cancel)
                try:
                    line = self.replies.get(timeout=0.12)
                except Empty:
                    continue
                if line is None:
                    raise PipelineError(
                        "VieNeu dừng khi xử lý. Kiểm tra RAM và vieneu.log, thử Nano hoặc chọn Microsoft Edge TTS."
                    )
                reply = json.loads(line)
                if reply["ok"]:
                    return reply["result"]
                raise VieNeuError(reply["kind"])
            raise PipelineError("VieNeu xử lý quá thời gian. Hãy thử Nano hoặc chọn Microsoft Edge TTS.")
        except (OSError, ValueError) as error:
            self.close()
            raise PipelineError("Không kết nối được với VieNeu. Hãy thử lại hoặc chọn Microsoft Edge TTS.") from error
        except BaseException:
            self.close()
            raise


VIENEU = VieNeuProcess()


class VieNeuTTSProvider(TTSProvider):
    def __init__(self, mode, label):
        self.mode = mode
        self.label = label

    def check_available(self, report, cancel=None):
        VIENEU.start(self.mode, report, cancel)

    def voices(self, report, cancel=None):
        self.check_available(report, cancel)
        if self.mode == "v3turbo":
            rank = {voice: index for index, voice in enumerate(PREFERRED_TURBO_VOICES)}
            return sorted(VIENEU.catalog, key=lambda voice: rank.get(voice.id, len(rank)))
        return VIENEU.catalog

    def cache_voice(self, voice):
        return f"vieneu:{SDK_VERSION}:{self.mode}:cpu:{voice}"

    def generate(self, text, voice, output, report, cancel=None):
        self.check_available(report, cancel)
        VIENEU.call({"action": "generate", "voice": voice, "text": text, "output": str(output)}, cancel)
