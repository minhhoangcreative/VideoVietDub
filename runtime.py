import logging
import msvcrt
import os
from pathlib import Path
from time import monotonic, sleep

def app_data_folder():
    if override := os.environ.get("LONGTIENGVIET_DATA"):
        return Path(override)
    location = Path(__file__).resolve().with_name(".data-folder")
    if location.is_file():
        return Path(location.read_text(encoding="utf-8").strip())
    return Path(os.environ["LOCALAPPDATA"]) / "LongTiengViet"


DATA = app_data_folder()
VC_RUNTIME = Path(__file__).resolve().parent / "vc-runtime"
# msvcp140 needs vcruntime140, so the base names come first.
RUNTIME_DLLS = ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
                "msvcp140_atomic_wait.dll", "msvcp140_codecvt_ids.dll", "concrt140.dll")
_runtime_dlls = None
LOG = logging.getLogger(__name__)


class PipelineError(Exception):
    pass


class TaskCancelled(Exception):
    pass


def format_timestamp(seconds):
    hours, remaining = divmod(max(0, round(seconds * 10)), 36000)
    minutes, remaining = divmod(remaining, 600)
    whole_seconds, tenths = divmod(remaining, 10)
    prefix = f"{hours:02}:" if hours else ""
    return f"{prefix}{minutes:02}:{whole_seconds:02}.{tenths}"


def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise TaskCancelled()


def use_bundled_vc_runtime():
    """Load the Visual C++ runtime shipped next to the app before any native package imports.

    Resolved by name, Windows hands packages whatever msvcp140.dll System32 carries, and the
    14.32 build crashes onnxruntime with 0xC0000005. A DLL loaded by absolute path answers every
    later request for its name, so the bundled build wins on every machine. Keep the references.
    """
    global _runtime_dlls
    if _runtime_dlls is not None or not VC_RUNTIME.is_dir():
        return
    import ctypes

    _runtime_dlls = []
    for name in RUNTIME_DLLS:
        path = VC_RUNTIME / name
        if not path.is_file():
            continue
        try:
            # DLL_LOAD_DIR | DEFAULT_DIRS: the bundled folder also serves each DLL's own dependencies.
            _runtime_dlls.append(ctypes.WinDLL(str(path), winmode=0x00000100 | 0x00001000))
        except OSError:
            LOG.warning("Could not load %s", path)


class FileLock:
    """Exclusive lock shared by all app windows. Windows releases it when the holder exits."""

    def __init__(self, path):
        self.path = Path(path)
        self.handle = None

    def acquire(self, *, blocking=True, cancel=None, on_wait=None, timeout=1800):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+b")
        deadline = monotonic() + timeout
        try:
            while True:
                check_cancel(cancel)
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    pass
                if not blocking:
                    handle.close()
                    return False
                if on_wait:
                    on_wait()
                    on_wait = None
                if monotonic() >= deadline:
                    raise PipelineError("Hết thời gian chờ cửa sổ khác hoàn tất. Hãy thử lại.")
                sleep(.2)
        except BaseException:
            handle.close()
            raise
        self.handle = handle
        return True

    def release(self):
        handle, self.handle = self.handle, None
        if handle is not None:
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            handle.close()


def model_files(model):
    from huggingface_hub import snapshot_download

    repo, revision, assets = model
    options = dict(repo_id=repo, revision=revision, allow_patterns=assets, cache_dir=DATA / "models")
    try:
        cached = Path(snapshot_download(**options, local_files_only=True))
        if all((cached / asset).is_file() for asset in assets):
            return cached
    except OSError:
        pass
    return Path(snapshot_download(**options, max_workers=3))
