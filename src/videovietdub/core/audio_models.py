"""On-demand CPU ONNX assets for speaker grouping and background separation."""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import file_digest, sha256
from pathlib import Path
import shutil
from urllib.request import Request, urlopen
from uuid import uuid4

from videovietdub.core.config import THREADS
from videovietdub.core.models import Progress
from videovietdub.runtime import FileLock, PipelineError, check_cancel, data_dir, use_bundled_vc_runtime
from videovietdub.runtime.paths import model_storage


@dataclass(frozen=True)
class AudioAsset:
    filename: str
    size: int
    checksum: str
    release: str
    group: str = "audio-tools"

    @property
    def path(self):
        return (model_storage() or data_dir()) / "models" / self.group / self.filename

    @property
    def size_mb(self):
        return f"{self.size / 1_000_000:.0f} MB"

    def ready(self, *, verify=False):
        try:
            path = self.path
            return _present(path, self) if verify else path.stat().st_size == self.size
        except OSError:
            return False


SPEAKER_ASSET = AudioAsset(
    "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",
    28_281_165,
    "53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b",
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/",
)
SEPARATION_ASSET = AudioAsset(
    "UVR-MDX-NET-Inst_HQ_3.onnx",
    66_759_214,
    "317554b07fe1ea5279a77f2b1520a41ea4b93432560c4ffd08792c30fddf9adc",
    "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/",
)


@lru_cache(maxsize=4)
def _verified(path, size, modified, checksum):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest() == checksum


def _present(path, asset):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return False
    return stat.st_size == asset.size and _verified(path, stat.st_size, stat.st_mtime_ns, asset.checksum)


def ensure_audio_asset(asset, progress, cancel, *, download=False):
    path = asset.path
    check_cancel(cancel)
    try:
        if _present(path, asset):
            return path
        if not download:
            raise PipelineError("Model còn thiếu hoặc sai mã kiểm tra. Hãy nạp lại model từ mục thử nghiệm.")
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = FileLock(path.with_suffix(".lock"))
        lock.acquire(cancel=cancel, timeout=600)
        try:
            if _present(path, asset):
                return path
            if shutil.disk_usage(path.parent).free < asset.size:
                raise PipelineError(f"Kho model còn thiếu chỗ trống. Model cần {asset.size_mb}.")
            temp = path.with_name(f".{uuid4().hex}.download")
            digest = sha256()
            written = 0
            try:
                request = Request(asset.release + asset.filename, headers={"User-Agent": "VideoVietDub"})
                with urlopen(request, timeout=30) as source, temp.open("xb") as output:
                    while data := source.read(512 * 1024):
                        check_cancel(cancel)
                        written += len(data)
                        if written > asset.size:
                            raise PipelineError("Tệp model tải về có kích thước khác dự kiến.")
                        output.write(data)
                        digest.update(data)
                        progress(Progress("preview", f"Đang tải model · {asset.size_mb}", written / asset.size))
                if written != asset.size or digest.hexdigest() != asset.checksum:
                    raise PipelineError("Tệp model tải về sai kích thước hoặc mã kiểm tra.")
                check_cancel(cancel)
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
        finally:
            lock.release()
    except OSError as error:
        raise PipelineError(f"Không tải hoặc đọc được model. Kiểm tra mạng, ổ đĩa và quyền ghi.\n{error}") from error
    return path


@lru_cache(maxsize=2)
def _session(path: Path, modified):
    use_bundled_vc_runtime()
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = min(THREADS, 4)
    options.inter_op_num_threads = 1
    return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


def audio_session(path):
    return _session(path, path.stat().st_mtime_ns)
