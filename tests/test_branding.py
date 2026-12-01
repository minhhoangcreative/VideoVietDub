"""The application icon and its packaging: assets exist, the ICO has every size, installer scripts point at it."""

from pathlib import Path
import struct

import pytest

from videovietdub.runtime.paths import APP_ROOT
from videovietdub.ui import branding

ASSETS = APP_ROOT / "assets"
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def ico_frames(path: Path):
    data = path.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind) == (0, 1)
    return [struct.unpack_from("<B", data, 6 + 16 * index)[0] or 256 for index in range(count)]


def test_assets_exist():
    assert (ASSETS / "app_icon.svg").read_text(encoding="utf-8").lstrip().startswith("<svg")
    assert (ASSETS / "app_icon.png").stat().st_size > 1000
    assert ico_frames(ASSETS / "app_icon.ico") == list(ICO_SIZES)
    assert not (ASSETS / "VideoVietDub.ico").exists()


def test_branding_package_copy_matches_assets():
    package = Path(branding.__file__).with_name("branding")
    assert (package / "app_icon.ico").read_bytes() == (ASSETS / "app_icon.ico").read_bytes()
    assert (package / "app_icon.svg").read_bytes() == (ASSETS / "app_icon.svg").read_bytes()
    assert branding.icon_path().is_file() and branding.svg_path().is_file()


@pytest.mark.gui
def test_app_icon_has_multiple_sizes(qtbot):
    icon = branding.app_icon()
    assert icon.isNull() is False
    assert len(icon.availableSizes()) >= 6
    assert branding.APP_NAME == "Lồng tiếng Việt"


def test_package_data_declared():
    text = (APP_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"icons/*.svg"' in text and '"branding/*"' in text


def test_installer_and_build_scripts_use_the_new_icon():
    iss = (APP_ROOT / "installer" / "LongTiengViet.iss").read_text(encoding="utf-8")
    assert "SetupIconFile={#BuildRoot}\\app\\app_icon.ico" in iss
    assert "UninstallDisplayIcon={app}\\app_icon.ico" in iss
    assert iss.count('IconFilename: "{app}\\app_icon.ico"') == 2
    build = (APP_ROOT / "Xay-Dung-Setup.ps1").read_text(encoding="utf-8")
    assert "assets\\app_icon.ico" in build and "VideoVietDub.ico" not in build + iss


def test_app_sets_window_icon_and_identity():
    text = (APP_ROOT / "src" / "videovietdub" / "app.py").read_text(encoding="utf-8")
    assert "setWindowIcon(branding.app_icon())" in text
    assert "set_app_user_model_id()" in text


def test_app_user_model_id_is_applied():
    branding.set_app_user_model_id()
    assert branding.current_app_user_model_id() == branding.APP_USER_MODEL_ID
