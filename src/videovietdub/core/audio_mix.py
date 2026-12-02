"""Mix the fitted Vietnamese voice with optional stereo background audio."""

from pathlib import Path
import tempfile
import wave

from videovietdub.core.ffmpeg import encode_media
from videovietdub.core.models import Progress
from videovietdub.runtime import PipelineError, check_cancel

_BLOCK = 8192
_ATTACK = 0.045
_RELEASE = 0.18

MIX_LABELS = {
    "voice": "Chỉ lời Việt",
    "original": "Giữ âm thanh gốc",
    "track": "Tệp nền riêng",
    "separate": "Nền tách từ video",
}


def validate_mix(project, mix):
    if mix.mode not in MIX_LABELS:
        raise PipelineError("Chế độ âm thanh nền không hợp lệ.")
    if not (-24 <= mix.voice_db <= 6 and -36 <= mix.background_db <= 0 and 0 <= mix.duck_db <= 36):
        raise PipelineError("Mức âm lượng nằm ngoài giới hạn.")
    if mix.mode == "original" and not project.video.is_file():
        raise PipelineError("Không tìm thấy video để đọc âm thanh gốc.")
    if mix.mode == "track" and (not mix.track or not Path(mix.track).is_file()):
        raise PipelineError("Không tìm thấy tệp nhạc nền. Hãy chọn tệp khác hoặc dùng Chỉ lời Việt.")
    if mix.mode == "separate":
        from videovietdub.core.separation import separated_background

        if not separated_background(project).is_file():
            raise PipelineError("Chưa có âm thanh nền đã tách. Hãy tách nền hoặc chọn tệp nền khác.")


def _background_path(project, mix):
    if mix.mode == "original":
        return project.video
    if mix.mode == "separate":
        from videovietdub.core.separation import separated_background

        return separated_background(project)
    return Path(mix.track)


def _db(number):
    return 10 ** (number / 20)


def _limited(values):
    import numpy as np

    amplitude = np.abs(values)
    high = amplitude > 0.88
    values[high] = np.sign(values[high]) * (0.88 + 0.10 * np.tanh((amplitude[high] - 0.88) / 0.10))
    return np.rint(values * 32767).astype("<i2").tobytes()


def _write_mix(voice, background, destination, frames, rate, intervals, mix, progress, cancel):
    import numpy as np

    attack, release = round(_ATTACK * rate), round(_RELEASE * rate)
    speech = [(round(low * rate), round(high * rate)) for low, high in intervals]
    gain_voice = _db(mix.voice_db)
    floor = _db(-mix.duck_db)
    gain_background = _db(mix.background_db)
    active = 0
    for cursor in range(0, frames, _BLOCK):
        check_cancel(cancel)
        length = min(_BLOCK, frames - cursor)
        words = np.frombuffer(voice.read(length * 2), dtype="<i2").astype(np.float32) / 32768
        if len(words) != length:
            raise PipelineError("Dữ liệu lời Việt bị thiếu khi trộn âm thanh.")
        words *= gain_voice
        if background is None:
            values = words
        else:
            track = np.frombuffer(background.read(length * 4), dtype="<i2").reshape(-1, 2).astype(np.float32)
            if len(track) < length:
                track = np.pad(track, ((0, length - len(track)), (0, 0)))
            track /= 32768
            gain = np.ones(length, dtype=np.float32)
            while active < len(speech) and speech[active][1] + release <= cursor:
                active += 1
            for index in range(active, len(speech)):
                low, high = speech[index]
                if low - attack >= cursor + length:
                    break
                left, right = max(0, low - attack - cursor), min(length, high + release - cursor)
                if left >= right:
                    continue
                points = np.arange(cursor + left, cursor + right)
                fade = np.minimum((points - (low - attack)) / attack, ((high + release) - points) / release)
                attenuation = 1 - (1 - floor) * np.clip(fade, 0, 1)
                np.minimum(gain[left:right], attenuation, out=gain[left:right])
            values = words[:, None] + track * (gain * gain_background)[:, None]
        destination.write(_limited(values))
        if cursor % (_BLOCK * 16) == 0:
            progress(Progress("export", "Đang trộn âm thanh", cursor / max(1, frames)))


def mix_audio(project, voice, destination, rate, intervals, progress, cancel, *, start=0, duration=None):
    """Return the PCM path and channels. All timing uses the video-relative clock."""
    mix = project.audio_mix
    validate_mix(project, mix)
    if mix.mode == "voice" and mix.voice_db == 0:
        return voice, 1
    duration = project.duration if duration is None else duration
    frames = round(duration * rate)
    with voice.open("rb") as words, destination.open("wb") as result:
        if mix.mode == "voice":
            _write_mix(words, None, result, frames, rate, intervals, mix, progress, cancel)
            return destination, 1
        with tempfile.TemporaryDirectory(prefix="background-", dir=project.folder) as temporary:
            raw = Path(temporary) / "background.pcm"
            audio = _background_path(project, mix)
            original = mix.mode == "original"
            # Source timestamps are relative to the container. The mixing timeline starts with the first video frame.
            seek = start + project.video_offset if original else start
            filters = "aresample=async=1:first_pts=0,apad" if original else "apad"
            label = "Đang đọc âm thanh gốc" if original else "Đang đọc âm thanh nền"
            try:
                encode_media(
                    (
                        "-ss",
                        f"{seek:.9f}",
                        "-i",
                        audio,
                        "-map",
                        "0:a:0",
                        "-vn",
                        "-ac",
                        2,
                        "-ar",
                        rate,
                        "-af",
                        filters,
                        "-t",
                        f"{duration:.9f}",
                        "-f",
                        "s16le",
                        raw,
                    ),
                    duration,
                    progress,
                    "export",
                    label,
                    cancel,
                )
            except PipelineError as error:
                source = "âm thanh gốc" if original else "âm thanh nền"
                raise PipelineError(
                    f"Không đọc được {source}. Hãy chọn tệp nền riêng hoặc dùng Chỉ lời Việt."
                ) from error
            with raw.open("rb") as background:
                _write_mix(words, background, result, frames, rate, intervals, mix, progress, cancel)
    return destination, 2


def preview_mix(project, index, progress, cancel=None, *, timing=None):
    from videovietdub.core.timeline import preview_segment

    part = project.segments[index]
    preview, measured = preview_segment(project, index, part, progress, cancel, timing=timing)
    onset = timing.placed_start if timing and timing.placed_start is not None else part.start
    start = max(0, onset - 0.35)
    with tempfile.TemporaryDirectory(prefix="mix-preview-", dir=project.folder) as temporary:
        path = Path(temporary)
        with wave.open(str(preview), "rb") as input_audio:
            rate = input_audio.getframerate()
            count = min(input_audio.getnframes(), 8 * rate)
            words = input_audio.readframes(count)
        before = round((onset - start) * rate)
        after = min(round(0.8 * rate), max(0, round((project.duration - start) * rate) - before - count))
        voice = path / "voice.pcm"
        voice.write_bytes(bytes(2 * before) + words + bytes(2 * after))
        intervals = [(before / rate, (before + count) / rate)]
        duration = (before + count + after) / rate
        pcm, channels = mix_audio(
            project, voice, path / "preview.pcm", rate, intervals, progress, cancel, start=start, duration=duration
        )
        check_cancel(cancel)
        result = project.folder / "preview-mix.wav"
        with wave.open(str(result), "wb") as output:
            output.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
            output.writeframes(pcm.read_bytes())
    return result, measured
