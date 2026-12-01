from functools import lru_cache
import os
from pathlib import Path

# src/videovietdub/runtime/paths.py -> src (parents[2]) -> the folder that ships the app (parents[3]).
# The app root holds node.exe, vc-runtime/ and .data-folder in both the ZIP and the installer layouts.
APP_ROOT = Path(__file__).resolve().parents[3]
SRC_DIR = Path(__file__).resolve().parents[2]
DATA_ENV = "LONGTIENGVIET_DATA"


def app_data_folder():
    if override := os.environ.get(DATA_ENV):
        return Path(override)
    location = APP_ROOT / ".data-folder"
    if location.is_file():
        return Path(location.read_text(encoding="utf-8").strip())
    return Path(os.environ["LOCALAPPDATA"]) / "LongTiengViet"


@lru_cache(maxsize=1)
def data_dir():
    """Projects, settings, models and logs. Tests redirect it through LONGTIENGVIET_DATA and reset_data_dir()."""
    return app_data_folder()


@lru_cache(maxsize=1)
def model_storage():
    """The model folder selected when this app process started, or None for the default locations."""
    from videovietdub.settings.folders import FolderSettings

    return FolderSettings.load().models


def reset_data_dir():
    data_dir.cache_clear()
    model_storage.cache_clear()


def vc_runtime_dir():
    return APP_ROOT / "vc-runtime"
