"""Preview playback of the WAV files the pipeline writes. Windows only; no-ops elsewhere so tests can run."""

import sys

if sys.platform == "win32":
    import winsound


def play(path):
    """Starts playing a WAV asynchronously; call from the GUI thread, which pumps Win32 messages."""
    if sys.platform == "win32":
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)


def stop():
    if sys.platform == "win32":
        winsound.PlaySound(None, 0)
