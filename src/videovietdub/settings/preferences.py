from __future__ import annotations

import json
import logging
from uuid import uuid4

from videovietdub.core.translation import TRANSLATORS
from videovietdub.runtime.paths import data_dir
from videovietdub.tts import PROVIDERS

LOG = logging.getLogger(__name__)
DEFAULT_PROVIDER = "v3turbo"
DEFAULT_TRANSLATOR = "gemma"


def _write(name, payload):
    target = data_dir() / name
    temp = target.with_name(f".{name}-{uuid4().hex}.tmp")
    try:
        temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        temp.replace(target)
    except OSError:
        LOG.exception("Could not save %s", name)
    finally:
        temp.unlink(missing_ok=True)


def load_voice_setting():
    """(provider key, voice id) the user picked last, used for new projects."""
    try:
        data = json.loads((data_dir() / "voice-settings.json").read_text(encoding="utf-8"))
        key, voice = data["provider"], data["voice"]
        if key in PROVIDERS and isinstance(voice, str):
            return key, voice
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return DEFAULT_PROVIDER, ""


def save_voice_setting(provider, voice):
    _write("voice-settings.json", {"provider": provider, "voice": voice})


def load_translator_setting():
    try:
        key = json.loads((data_dir() / "translator-settings.json").read_text(encoding="utf-8"))["translator"]
        if key in TRANSLATORS:
            return key
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return DEFAULT_TRANSLATOR


def save_translator_setting(translator):
    _write("translator-settings.json", {"translator": translator})
