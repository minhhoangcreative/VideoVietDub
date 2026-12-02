"""Suggest speaker groups from source audio using CAM++ embeddings on the CPU."""

from functools import lru_cache
from pathlib import Path
import tempfile

from videovietdub.core.audio_models import SPEAKER_ASSET, audio_session, ensure_audio_asset
from videovietdub.core.ffmpeg import encode_media
from videovietdub.core.models import Progress
from videovietdub.runtime import PipelineError, TaskCancelled, check_cancel

RATE = 16_000
MIN_SAMPLES = round(0.65 * RATE)
MAX_SAMPLES = 6 * RATE
SIMILARITY = 0.64


@lru_cache(maxsize=1)
def _frontend():
    import numpy as np

    size, fft = 400, 512

    def mel(hz):
        return 1127 * np.log1p(hz / 700)

    points = np.linspace(mel(20), mel(RATE / 2), 82)
    frequencies = mel(np.fft.rfftfreq(fft, 1 / RATE))[:, None]
    lower = (frequencies - points[:-2]) / np.diff(points)[:-1]
    upper = (points[2:] - frequencies) / np.diff(points)[1:]
    return np.hanning(size).astype(np.float32) ** 0.85, np.maximum(0, np.minimum(lower, upper)).astype(np.float32)


def _embedding(session, samples):
    import numpy as np

    if len(samples) < MIN_SAMPLES or float(np.sqrt(np.mean(samples**2))) < 0.002:
        return None
    window, banks = _frontend()
    frames = np.lib.stride_tricks.sliding_window_view(samples, 400)[::160].copy()
    frames -= frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= 0.97 * frames[:, :-1].copy()
    frames[:, 0] *= 0.03
    power = np.abs(np.fft.rfft(frames * window, n=512)) ** 2
    features = np.log(np.maximum(power @ banks, np.finfo(np.float32).eps)).astype(np.float32)
    features -= features.mean(axis=0)
    (output,) = session.run(None, {"x": features[None]})
    embedding = output[0]
    scale = np.linalg.norm(embedding)
    return embedding / scale if scale > 0 and np.isfinite(scale) else None


def _cluster(embeddings):
    import numpy as np

    centroids, groups = [], []
    for index, vector in embeddings:
        if vector is None:
            continue
        scores = [float(vector @ center) for center in centroids]
        best = max(range(len(scores)), key=scores.__getitem__) if scores else None
        if best is not None and scores[best] >= SIMILARITY:
            others = [score for candidate, score in enumerate(scores) if candidate != best]
            if others and scores[best] - max(others) < 0.045:
                continue
            updated = centroids[best] * len(groups[best]) + vector
            norm = np.linalg.norm(updated)
            centroids[best] = updated / norm
            groups[best].append(index)
        elif len(groups) < 32:
            centroids.append(vector)
            groups.append([index])
    return groups


def suggest_speakers(project, progress, cancel=None, *, download=False):
    """Return project row indexes for unassigned segments, leaving uncertain rows unchanged."""
    import numpy as np

    targets = [(row, part) for row, part in enumerate(project.segments) if not part.speaker_id]
    if not targets:
        return []
    asset = ensure_audio_asset(SPEAKER_ASSET, progress, cancel, download=download)
    try:
        with tempfile.TemporaryDirectory(prefix="speakers-", dir=project.folder) as temporary:
            raw = Path(temporary) / "dialogue.pcm"
            encode_media(
                (
                    "-ss",
                    f"{project.video_offset:.9f}",
                    "-i",
                    project.video,
                    "-map",
                    "0:a:0",
                    "-vn",
                    "-ar",
                    RATE,
                    "-ac",
                    1,
                    "-af",
                    "aresample=async=1:first_pts=0,apad",
                    "-t",
                    f"{project.duration:.9f}",
                    "-f",
                    "s16le",
                    raw,
                ),
                project.duration,
                progress,
                "preview",
                "Đang đọc lời gốc",
                cancel,
            )
            engine = audio_session(asset)
            vectors = []
            with raw.open("rb") as audio:
                for position, (row, part) in enumerate(targets, 1):
                    check_cancel(cancel)
                    samples = max(0, min(MAX_SAMPLES, round((part.end - part.start) * RATE)))
                    audio.seek(max(0, round(part.start * RATE)) * 2)
                    mono = np.frombuffer(audio.read(samples * 2), dtype="<i2").astype(np.float32) / 32768
                    vectors.append((row, _embedding(engine, mono)))
                    progress(Progress("preview", "Đang phân nhóm người nói trên CPU", position / len(targets)))
            check_cancel(cancel)
            return _cluster(vectors)
    except (PipelineError, TaskCancelled):
        raise
    except Exception as error:
        raise PipelineError(f"Không phân nhóm được người nói. Bạn vẫn có thể gán tay.\n{error}") from error
