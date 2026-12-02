"""Read source frames on the video-relative clock used by the review table."""

from videovietdub.runtime import PipelineError, check_cancel


def read_frame(media, stream, seconds, cancel=None):
    origin = stream.start_time or 0
    target = origin + round(seconds / stream.time_base)
    media.seek(max(origin, target), backward=True, stream=stream)
    last = None
    for frame in media.decode(stream):
        check_cancel(cancel)
        last = frame
        if frame.pts is None or frame.pts >= target:
            break
    if last is None:
        raise PipelineError("Không đọc được khung hình ở mốc đã chọn.")
    return last


def quarter_turns(frame):
    return frame.rotation // 90 % 4 if frame.rotation % 90 == 0 else 0


def display_dimensions(frame, stream):
    width, height = frame.width * float(stream.sample_aspect_ratio or 1), frame.height
    return (height, width) if quarter_turns(frame) % 2 else (width, height)


def oriented_pixels(frame, **options):
    image = frame.to_ndarray(**options)
    if turns := quarter_turns(frame):
        import numpy as np

        return np.ascontiguousarray(np.rot90(image, turns))
    return image


def preview_frame(path, seconds, cancel=None):
    import av

    with av.open(str(path)) as media:
        stream = media.streams.video[0]
        frame = read_frame(media, stream, seconds, cancel)
        width, height = frame.width * float(stream.sample_aspect_ratio or 1), frame.height
        scale = min(1, 800 / max(width, height))
        return oriented_pixels(
            frame, width=max(1, round(width * scale)), height=max(1, round(height * scale)), format="rgb24"
        )
