"""Persisted batch jobs. Each job uses the same source, transcription and translation as the editor."""

from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
from uuid import uuid4

from videovietdub.core.analysis import analyze
from videovietdub.core.downloads import video_url
from videovietdub.core.models import Progress, Project
from videovietdub.core.source import create_project
from videovietdub.runtime import FileLock, PipelineError, check_cancel, data_dir

STEP_LABELS = {"source": "Nhập video", "transcribe": "Chép lời", "translate": "Dịch"}
ACTIVE_STATES = {"source": "Đang nhập / tải", "transcribe": "Đang chép lời", "translate": "Đang dịch"}


@dataclass(frozen=True)
class BatchJob:
    id: str
    source: str
    local: bool
    workspace: str
    rapid: bool
    translator: str
    provider: str
    voice: str
    state: str = "waiting"
    step: str = "source"
    title: str = ""
    detail: str = ""
    dubbing_enabled: bool = True

    @property
    def project_file(self):
        return Path(self.workspace) / self.id / "project.json"

    @property
    def label(self):
        return self.title or (Path(self.source).name if self.local else self.source)

    def export_folder(self):
        try:
            with self.project_file.open(encoding="utf-8") as stream:
                value = json.load(stream).get("last_export", "")
            return value if value and (Path(value) / "Tieng Viet.mp4").is_file() else ""
        except (OSError, ValueError, TypeError, AttributeError):
            return ""


class BatchStore:
    def __init__(self, path=None):
        self.path = path or data_dir() / "batch.json"
        self.lock = FileLock(self.path.with_suffix(".lock"))

    def load(self):
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            if payload["version"] != 1:
                raise ValueError("unsupported batch version")
            jobs = [BatchJob(**item) for item in payload["jobs"]]
            for job in jobs:
                if not isinstance(job.id, str) or len(job.id) != 32 or any(c not in "0123456789abcdef" for c in job.id):
                    raise ValueError("invalid project ID")
                if job.step not in STEP_LABELS or job.state not in {
                    *ACTIVE_STATES,
                    "waiting",
                    "review",
                    "error",
                    "cancelled",
                }:
                    raise ValueError("invalid batch state")
        except FileNotFoundError:
            return []
        except (OSError, ValueError, TypeError, KeyError) as error:
            raise PipelineError(f"Không mở được hàng đợi. Xem Nhật ký.\n{self.path}") from error
        return [
            replace(job, state="waiting", detail="Có thể tiếp tục.") if job.state in ACTIVE_STATES else job
            for job in jobs
        ]

    def save(self, jobs):
        temp = self.path.with_name(f".batch-{uuid4().hex}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp.write_text(
                json.dumps({"version": 1, "jobs": [asdict(job) for job in jobs]}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temp.replace(self.path)
        except OSError as error:
            raise PipelineError(f"Không lưu được hàng đợi. Kiểm tra dung lượng và quyền ghi.\n{self.path}") from error
        finally:
            temp.unlink(missing_ok=True)


def add_batch_jobs(jobs, sources, *, local, workspace, rapid, translator, provider, voice, dubbing_enabled=True):
    existing = {(item.local, item.source) for item in jobs if item.state in {*ACTIVE_STATES, "waiting"}}
    added, invalid = [], []
    for source in sources:
        value = source.strip()
        if not value:
            continue
        try:
            value = str(Path(value).resolve()) if local else video_url(value)
        except (PipelineError, OSError, ValueError):
            invalid.append(value)
            continue
        if (local, value) not in existing:
            added.append(
                BatchJob(
                    uuid4().hex,
                    value,
                    local,
                    str(workspace),
                    rapid,
                    translator,
                    provider,
                    voice,
                    dubbing_enabled=dubbing_enabled,
                )
            )
            existing.add((local, value))
    return added, invalid


def run_batch_job(job, progress, cancel):
    """Resume from the last saved source, transcript or untranslated segment."""
    lock = FileLock(job.project_file.parent / ".open.lock")
    if not lock.acquire(blocking=False, cancel=cancel):
        raise PipelineError("Dự án đang mở ở một cửa sổ khác. Hãy đóng dự án đó và thử lại.")
    try:
        if job.project_file.is_file():
            project = Project.load(job.project_file)
        else:
            progress(Progress("source", "Đang chuẩn bị video"))
            project = create_project(
                job.source,
                job.local,
                progress,
                workspace=Path(job.workspace),
                project_id=job.id,
                initial_voice=(job.provider, job.voice),
                dubbing_enabled=job.dubbing_enabled,
                cancel=cancel,
            )
        check_cancel(cancel)
        if not project.segments:
            progress(Progress("transcribe", "Đang chuẩn bị chép lời"))
        elif any(part.vietnamese is None for part in project.segments):
            progress(Progress("translate", "Đang tiếp tục dịch"))
        return analyze(project, progress, rapid=job.rapid, translator=job.translator, cancel=cancel)
    finally:
        lock.release()
