"""Platform helpers shared by every layer: folders, errors, locking, the bundled VC++ runtime, logging."""

from videovietdub.runtime.errors import PipelineError, TaskCancelled, check_cancel
from videovietdub.runtime.formatting import format_timestamp
from videovietdub.runtime.locking import FileLock
from videovietdub.runtime.logging_setup import WindowLogHandler, setup_logging
from videovietdub.runtime.models import model_files
from videovietdub.runtime.paths import APP_ROOT, SRC_DIR, data_dir, reset_data_dir, vc_runtime_dir
from videovietdub.runtime.vcruntime import RUNTIME_DLLS, use_bundled_vc_runtime

__all__ = [
    "APP_ROOT",
    "PipelineError",
    "RUNTIME_DLLS",
    "SRC_DIR",
    "FileLock",
    "TaskCancelled",
    "WindowLogHandler",
    "check_cancel",
    "data_dir",
    "format_timestamp",
    "model_files",
    "reset_data_dir",
    "setup_logging",
    "use_bundled_vc_runtime",
    "vc_runtime_dir",
]
