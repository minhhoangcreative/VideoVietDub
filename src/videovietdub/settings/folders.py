from __future__ import annotations

from ctypes import byref, c_ubyte, c_wchar_p, windll
from dataclasses import dataclass
import json
import logging
from pathlib import Path
from uuid import UUID, uuid4

from videovietdub.runtime.paths import data_dir

LOG = logging.getLogger(__name__)
FOLDERID_DESKTOP = UUID("b4bfcc3a-db2c-424c-b029-7fe99a87c641")


def desktop_folder():
    folder_id = (c_ubyte * 16).from_buffer_copy(FOLDERID_DESKTOP.bytes_le)
    path = c_wchar_p()
    if windll.shell32.SHGetKnownFolderPath(byref(folder_id), 0, None, byref(path)) != 0:
        return Path.home() / "Desktop"
    try:
        return Path(path.value)
    finally:
        windll.ole32.CoTaskMemFree(path)


def saved_path(value):
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("A folder setting must contain an absolute path.")
    return path


@dataclass(frozen=True)
class FolderSettings:
    workspace: Path
    output: Path
    previous_workspaces: tuple[Path, ...] = ()
    models: Path | None = None

    @classmethod
    def load(cls):
        path = data_dir() / "folders.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(
                saved_path(data["workspace"]),
                saved_path(data["output"]),
                tuple(saved_path(folder) for folder in data.get("previous_workspaces", [])),
                saved_path(data["models"]) if data.get("models") else None,
            )
        except FileNotFoundError:
            pass
        except (OSError, TypeError, ValueError, KeyError):
            LOG.warning("Could not load folder settings. Using defaults.", exc_info=True)
        return cls(data_dir() / "projects", desktop_folder() / "LongTiengViet-Ket-Qua")

    def change(self, workspace, output, models):
        history = (self.workspace, *self.previous_workspaces)
        return FolderSettings(
            workspace, output, tuple(folder for folder in dict.fromkeys(history) if folder != workspace), models
        )

    def save(self):
        path = data_dir() / "folders.json"
        temp = path.with_name(f".folders-{uuid4().hex}.tmp")
        data = {
            "workspace": str(self.workspace),
            "output": str(self.output),
            "previous_workspaces": [str(folder) for folder in self.previous_workspaces],
            "models": str(self.models) if self.models is not None else None,
        }
        try:
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)

    def recent_projects(self):
        projects = []
        folders = dict.fromkeys((self.workspace, *self.previous_workspaces, data_dir() / "projects"))
        for folder in folders:
            try:
                for path in folder.glob("*/project.json"):
                    try:
                        projects.append((path.stat().st_mtime, path))
                    except OSError:
                        continue
            except OSError:
                LOG.warning("Could not read project folder %s", folder)
        projects.sort(key=lambda item: item[0], reverse=True)
        return [path for _, path in projects]
