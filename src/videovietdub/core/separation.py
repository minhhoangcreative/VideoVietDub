"""Extract instrumental background with the UVR MDX-Net CPU ONNX model."""

from hashlib import sha256
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4
import wave

from videovietdub.core.audio_models import SEPARATION_ASSET, audio_session, ensure_audio_asset
from videovietdub.core.ffmpeg import encode_media
from videovietdub.core.models import Progress
from videovietdub.runtime import PipelineError, TaskCancelled, check_cancel

RATE = 44_100
FFT = 6144
HOP = 1024
TIME_FRAMES = 256
FREQ_BINS = FFT // 2
CONTEXT = FFT // 2
CHUNK = HOP * (TIME_FRAMES - 1)
STEP = CHUNK - 2 * CONTEXT
COMPENSATION = 1.022


def separated_background(project):
    stat = project.video.stat()
    identity = f"{stat.st_size}:{stat.st_mtime_ns}:{project.video_offset}:{SEPARATION_ASSET.checksum}"
    key = sha256(identity.encode("utf-8")).hexdigest()[:16]
    return project.folder / f"background-{key}.wav"


def _prediction(session, samples, window):
    import numpy as np

    centered = np.pad(samples.T, ((0, 0), (CONTEXT, CONTEXT)), mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(centered, FFT, axis=1)[:, ::HOP]
    spectrum = np.fft.rfft(frames * window).transpose(0, 2, 1)[:, :FREQ_BINS, :]
    packed = np.stack((spectrum[0].real, spectrum[0].imag, spectrum[1].real, spectrum[1].imag))
    (prediction,) = session.run(None, {"input": packed[None].astype(np.float32)})
    pairs = prediction[0, 0::2] + 1j * prediction[0, 1::2]
    restored = np.fft.irfft(np.pad(pairs, ((0, 0), (0, 1), (0, 0))).transpose(0, 2, 1), n=FFT)
    signal = np.zeros((2, CHUNK + FFT), dtype=np.float32)
    weight = np.zeros(CHUNK + FFT, dtype=np.float32)
    overlap_gain = window**2
    for index in range(TIME_FRAMES):
        start = index * HOP
        signal[:, start : start + FFT] += restored[:, index, :] * window
        weight[start : start + FFT] += overlap_gain
    low, high = 2 * CONTEXT, CHUNK
    return (signal[:, low:high] / weight[low:high]).T * COMPENSATION


def _write_background(session, raw, destination, frames, progress, cancel):
    import numpy as np

    window = np.hanning(FFT + 1)[:-1].astype(np.float32)
    with raw.open("rb") as input_audio, wave.open(str(destination), "wb") as output:
        output.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        for cursor in range(0, frames, STEP):
            check_cancel(cancel)
            begin = max(0, cursor - CONTEXT)
            prefix = begin - (cursor - CONTEXT)
            input_audio.seek(begin * 8)
            data = np.frombuffer(input_audio.read((CHUNK - prefix) * 8), dtype="<f4").reshape(-1, 2)
            samples = np.zeros((CHUNK, 2), dtype=np.float32)
            samples[prefix : prefix + len(data)] = data
            stem = _prediction(session, samples, window)[: min(STEP, frames - cursor)]
            if not np.isfinite(stem).all():
                raise PipelineError("Model trả về dữ liệu âm thanh không hợp lệ.")
            output.writeframesraw(np.rint(np.clip(stem, -0.98, 0.98) * 32767).astype("<i2").tobytes())
            progress(Progress("preview", "Đang tách nền trên CPU", min(1, (cursor + len(stem)) / frames)))


def separate_background(project, progress, cancel=None, *, download=False):
    """Build and publish a reusable stem. A cancelled run leaves the prior settings untouched."""
    output = separated_background(project)
    if output.is_file() and output.stat().st_size > 44:
        return output
    frames = round(project.duration * RATE)
    if frames < 1:
        raise PipelineError("Video chưa có thời lượng hợp lệ.")
    if shutil.disk_usage(project.folder).free < frames * 12 + 1_000_000:
        raise PipelineError("Ổ chứa dự án thiếu dung lượng tạm để tách nền. Hãy chọn tệp nền riêng.")
    asset = ensure_audio_asset(SEPARATION_ASSET, progress, cancel, download=download)
    staging = output.with_name(f".background-{uuid4().hex}.wav")
    try:
        with tempfile.TemporaryDirectory(prefix="separation-", dir=project.folder) as temporary:
            raw = Path(temporary) / "source.f32"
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
                    2,
                    "-af",
                    "aresample=async=1:first_pts=0,apad",
                    "-t",
                    f"{project.duration:.9f}",
                    "-f",
                    "f32le",
                    raw,
                ),
                project.duration,
                progress,
                "preview",
                "Đang đọc âm thanh gốc",
                cancel,
            )
            check_cancel(cancel)
            _write_background(audio_session(asset), raw, staging, frames, progress, cancel)
            check_cancel(cancel)
            staging.replace(output)
    except (PipelineError, TaskCancelled):
        raise
    except Exception as error:
        raise PipelineError(f"Tách nền gặp lỗi. Hãy chọn tệp nhạc riêng hoặc dùng Chỉ lời Việt.\n{error}") from error
    finally:
        staging.unlink(missing_ok=True)
    return output
