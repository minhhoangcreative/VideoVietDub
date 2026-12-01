import os
from pathlib import Path

from videovietdub.runtime import APP_ROOT, SRC_DIR, data_dir, paths, reset_data_dir, vc_runtime_dir


def test_env_override_wins(tmp_path):
    assert data_dir() == tmp_path / "data"


def test_dot_data_folder_at_app_root(tmp_path, monkeypatch):
    app_root = tmp_path / "app"
    app_root.mkdir()
    (app_root / ".data-folder").write_text(str(tmp_path / "elsewhere") + "\n", encoding="utf-8")
    monkeypatch.setattr(paths, "APP_ROOT", app_root)
    monkeypatch.delenv("LONGTIENGVIET_DATA")
    reset_data_dir()
    assert data_dir() == tmp_path / "elsewhere"


def test_default_is_localappdata(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "APP_ROOT", tmp_path / "app")
    monkeypatch.delenv("LONGTIENGVIET_DATA")
    reset_data_dir()
    assert data_dir() == Path(os.environ["LOCALAPPDATA"]) / "LongTiengViet"


def test_app_root_is_the_folder_that_ships_src():
    assert SRC_DIR == APP_ROOT / "src"
    assert (SRC_DIR / "videovietdub" / "__main__.py").is_file()
    assert (APP_ROOT / "pyproject.toml").is_file()
    assert (APP_ROOT / "Mo-Long-Tieng-Viet.cmd").is_file()


def test_vc_runtime_dir_under_app_root():
    assert vc_runtime_dir() == APP_ROOT / "vc-runtime"
