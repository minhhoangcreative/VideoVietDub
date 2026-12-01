"""The isolated VieNeu worker must load the SDK even if a stale sibling module exists."""

import json
import os
import subprocess
import sys

import pytest

from videovietdub.runtime import SRC_DIR

pytestmark = pytest.mark.integration


def test_worker_prefers_sdk_over_stale_sibling_module(tmp_path):
    worker_dir = tmp_path / "src" / "videovietdub" / "tts"
    worker_dir.mkdir(parents=True)
    worker = worker_dir / "vieneu_worker.py"
    original = SRC_DIR / "videovietdub" / "tts" / worker.name
    worker.write_bytes(original.read_bytes())
    (worker_dir / "vieneu.py").write_text("raise ImportError('Imported the stale module')\n", encoding="utf-8")

    sdk = tmp_path / "sdk" / "vieneu"
    sdk.mkdir(parents=True)
    (sdk / "__init__.py").write_text(
        """
class Vieneu:
    def __init__(self, *, mode, backend, device):
        assert (mode, backend, device) == ("v3turbo", "onnx", "cpu")

    def list_preset_voices(self):
        return [(0, "Test voice")]

    def get_preset_voice(self, name=None):
        return {"gender": "female", "region": "Bắc"}
""",
        encoding="utf-8",
    )
    env = {**os.environ, "PYTHONPATH": os.pathsep.join((str(SRC_DIR), str(sdk.parent)))}
    env.pop("PYTHONSAFEPATH", None)
    result = subprocess.run(
        [sys.executable, "-S", "-X", "utf8", str(worker), "v3turbo"],
        input=json.dumps({"action": "voices"}) + "\n",
        capture_output=True,
        encoding="utf-8",
        env=env,
        cwd=tmp_path,
        timeout=30,
        check=True,
    )

    reply = json.loads(result.stdout)
    assert reply["ok"], result.stderr
    assert [voice["id"] for voice in reply["result"]] == ["Test voice"]
    assert reply["result"][0]["region"] == "Bắc"
