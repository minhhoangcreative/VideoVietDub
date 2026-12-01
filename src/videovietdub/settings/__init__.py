"""User settings stored in the data folder: folder locations and the preferred voice and translator."""

from videovietdub.settings.folders import FolderSettings, desktop_folder
from videovietdub.settings.preferences import (
    load_translator_setting,
    load_voice_setting,
    save_translator_setting,
    save_voice_setting,
)

__all__ = [
    "FolderSettings",
    "desktop_folder",
    "load_translator_setting",
    "load_voice_setting",
    "save_translator_setting",
    "save_voice_setting",
]
