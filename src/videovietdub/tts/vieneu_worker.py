"""One local VieNeu model per process; stdout carries only JSON replies.

Runs inside the separate VieNeu venv, which does not have this package installed: the first lines put ``src``
on sys.path so the bundled Visual C++ runtime loads before onnxruntime, exactly like the app does.
"""

from contextlib import redirect_stdout
import json
from pathlib import Path
import sys
import traceback

# Remove the script directory so sibling modules cannot shadow the VieNeu SDK.
worker_path = Path(__file__).resolve()
if sys.path and Path(sys.path[0]).resolve() == worker_path.parent:
    sys.path.pop(0)
sys.path.insert(0, str(worker_path.parents[2]))

from videovietdub.runtime import use_bundled_vc_runtime  # noqa: E402

use_bundled_vc_runtime()


def error_kind(error):
    details = str(error).casefold()
    if isinstance(error, MemoryError) or any(
        word in details
        for word in (
            "out of memory",
            "not enough memory",
            "failed to allocate",
            "bad allocation",
            "bad_alloc",
        )
    ):
        return "memory"
    if isinstance(error, ImportError) or "dll load failed" in details:
        return "dependency"
    if isinstance(error, FileNotFoundError) or type(error).__name__ in (
        "LocalEntryNotFoundError",
        "EntryNotFoundError",
        "RemoteEntryNotFoundError",
    ):
        return "model"
    return type(error).__name__


def preset_voices(engine):
    voices = []
    default = engine.get_preset_voice()
    for _, name in engine.list_preset_voices():
        metadata = engine.get_preset_voice(name)
        region = metadata.get("region", "")
        if not region:
            description = metadata.get("description", "").split(" · ")
            if len(description) >= 2 and description[1] in {"Bắc", "Trung", "Nam"}:
                region = description[1]
        voices.append(
            {
                "id": name,
                "name": name,
                "gender": metadata.get("gender", ""),
                "region": region,
                "default": metadata is default,
            }
        )
    return voices


def main():
    protocol = sys.stdout
    with redirect_stdout(sys.stderr):
        engine = None
        for line in sys.stdin:
            try:
                request = json.loads(line)
                if engine is None:
                    from vieneu import Vieneu

                    engine = Vieneu(mode=sys.argv[1], backend="onnx", device="cpu")
                if request["action"] == "voices":
                    result = preset_voices(engine)
                elif request["action"] == "generate":
                    voice = request["voice"]
                    if voice not in {name for _, name in engine.list_preset_voices()}:
                        raise ValueError("Unknown preset voice")
                    audio = engine.infer(request["text"], voice=voice)
                    if not len(audio):
                        raise ValueError("The model returned empty audio")
                    engine.save(audio, request["output"])
                    result = None
                else:
                    raise ValueError("Unknown request")
                reply = {"ok": True, "result": result}
            except Exception as error:
                traceback.print_exc(file=sys.stderr)
                reply = {"ok": False, "kind": error_kind(error)}
            protocol.write(json.dumps(reply, ensure_ascii=False) + "\n")
            protocol.flush()


if __name__ == "__main__":
    main()
