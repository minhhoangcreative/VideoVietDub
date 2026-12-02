"""Speech engines: Microsoft Edge (online), Piper, Kokoro and VieNeu-TTS v3 Turbo / Nano."""

from videovietdub.tts.base import LOCAL_VOICE, TTSProvider, Voice, cancellable
from videovietdub.tts.edge import EdgeTTSProvider
from videovietdub.tts.kokoro import KokoroTTSProvider
from videovietdub.tts.piper import PiperTTSProvider
from videovietdub.tts.vieneu_provider import VieNeuTTSProvider

PROVIDERS = {
    "edge": EdgeTTSProvider(),
    "piper": PiperTTSProvider(),
    "kokoro": KokoroTTSProvider(),
    "v3turbo": VieNeuTTSProvider("v3turbo", "VieNeu-TTS v3 Turbo"),
    "v3nano": VieNeuTTSProvider("v3nano", "VieNeu-TTS v3 Nano"),
}

__all__ = ["LOCAL_VOICE", "PROVIDERS", "TTSProvider", "Voice", "cancellable"]
