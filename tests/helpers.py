"""Fakes for Whisper, M2M100 and Ollama that behave enough like the real engines for the pipeline."""

from dataclasses import dataclass
import math
from pathlib import Path
import struct
import wave


def tone(path, seconds, rate=24000, frequency=440):
    """Writes a mono 16-bit sine WAV, the shape of a synthesized speech clip."""
    frames = int(seconds * rate)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(
            b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * frequency * i / rate))) for i in range(frames))
        )
    return Path(path)


@dataclass
class FakePart:
    start: float
    end: float
    text: str


class FakeWhisper:
    """Returns a fixed transcript; ``model.transcribe(video)`` is the only method the pipeline calls."""

    def __init__(self, parts, language="en", probability=0.95):
        self.parts = parts
        self.language = language
        self.probability = probability

    def transcribe(self, video, **_options):
        info = type("Info", (), {"language": self.language, "language_probability": self.probability})()
        return iter(self.parts), info


class FakeTokenizer:
    """Splits on spaces; decode joins the tokens back with spaces, dropping the target prefix."""

    def encode(self, text, out_type=None):
        return text.split()

    def decode(self, tokens):
        return " ".join(token for token in tokens if token not in {"__vi__", "</s>"})


class FakeEngine:
    def __init__(self, prefix="Xin chào:"):
        self.prefix = prefix
        self.calls = []

    def translate_batch(self, sources, target_prefix=None, **_options):
        self.calls.append(sources)
        results = []
        for source in sources:
            tokens = ["__vi__", *self.prefix.split(), *source[1:-1]]
            results.append(type("Result", (), {"hypotheses": [tokens]})())
        return results


class FakeOllama:
    """Streams canned responses per prompt; records every request for assertions.

    ``responses`` holds one string (or list of string chunks) per request; the last one repeats.
    """

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def stream(self, path, payload, cancel=None, timeout=600):
        self.requests.append((path, payload))
        output = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        for piece in output if isinstance(output, list) else [output]:
            yield {"response": piece}
        yield {"response": "", "done": True, "done_reason": "stop"}
