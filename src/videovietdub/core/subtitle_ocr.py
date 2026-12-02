"""Experimental recognition of horizontal Chinese hard subtitles on CPU."""

from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from videovietdub.core.audio_models import AudioAsset, audio_session, ensure_audio_asset
from videovietdub.core.models import Progress
from videovietdub.core.translation import translate
from videovietdub.core.video_frames import oriented_pixels, read_frame
from videovietdub.runtime import PipelineError, TaskCancelled, check_cancel, format_timestamp

_MODEL_HOST = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv4/"
OCR_DETECTION = AudioAsset(
    "ch_PP-OCRv4_det_mobile.onnx",
    4_745_517,
    "d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9",
    _MODEL_HOST + "det/",
    "ocr",
)
OCR_RECOGNITION = AudioAsset(
    "ch_PP-OCRv4_rec_mobile.onnx",
    10_857_958,
    "48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b",
    _MODEL_HOST + "rec/",
    "ocr",
)
OCR_ASSETS = (OCR_DETECTION, OCR_RECOGNITION)
DEFAULT_AREA = (0.09, 0.69, 0.91, 0.98)
_CJK = re.compile(r"[\u3400-\u9fff]")
_NORMALIZE = re.compile(r"[\W_]+", flags=re.UNICODE)


@dataclass(frozen=True)
class OCRResult:
    index: int
    original: str
    text: str
    confidence: float
    stamp: float

    @property
    def differs(self):
        return bool(self.text) and normalize(self.original) != normalize(self.text)


def normalize(text):
    return _NORMALIZE.sub("", text).casefold()


def _resize(image, width, height):
    import av
    import numpy as np

    frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(image), format="bgr24")
    return frame.to_ndarray(width=width, height=height, format="bgr24")


def _boxes(detector, region):
    import numpy as np

    height, width = region.shape[:2]
    scale = min(1.5, 800 / max(height, width))
    resized_w = max(32, 32 * round(width * scale / 32))
    resized_h = max(32, 32 * round(height * scale / 32))
    resized = _resize(region, resized_w, resized_h).astype(np.float32) / 255.0
    resized = (resized - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array(
        [0.229, 0.224, 0.225], dtype=np.float32
    )
    mask = detector.run(None, {detector.get_inputs()[0].name: resized.transpose(2, 0, 1)[None]})[0][0, 0] > 0.32
    row_mask = mask.sum(axis=1) >= max(3, round(mask.shape[1] * 0.012))
    # Bridge a blank row within a character so one subtitle line remains together.
    row_mask[1:-1] |= row_mask[:-2] & row_mask[2:]
    edges = np.flatnonzero(np.diff(np.r_[False, row_mask, False]))
    lines = [(top, bottom) for top, bottom in zip(edges[::2], edges[1::2], strict=True) if bottom - top >= 5]
    for index, (top, bottom) in enumerate(lines):
        columns = np.flatnonzero(mask[top:bottom].any(axis=0))
        if len(columns) < 8:
            continue
        x_pad = max(6, round((bottom - top) * 0.80))
        y_pad = max(7, round((bottom - top) * 0.95))
        upper_limit = (lines[index - 1][1] + top) / 2 if index else 0
        lower_limit = (bottom + lines[index + 1][0]) / 2 if index + 1 < len(lines) else resized_h
        x0 = max(0, round((columns[0] - x_pad) * width / resized_w))
        x1 = min(width, round((columns[-1] + x_pad + 1) * width / resized_w))
        y0 = round(max(upper_limit, top - y_pad) * height / resized_h)
        y1 = round(min(lower_limit, bottom + y_pad) * height / resized_h)
        if x1 - x0 >= 14 and y1 - y0 >= 8:
            yield region[y0:y1, x0:x1]


def _recognize(recognizer, labels, image):
    import numpy as np

    height, width = image.shape[:2]
    width = max(12, min(1280, round(width * 48 / height)))
    resized = _resize(image, width, 48).astype(np.float32)
    normalized = (resized / 127.5 - 1).transpose(2, 0, 1)
    tensor = np.zeros((1, 3, 48, max(320, 16 * ((width + 15) // 16))), dtype=np.float32)
    tensor[0, :, :, :width] = normalized
    predictions = recognizer.run(None, {recognizer.get_inputs()[0].name: tensor})[0][0]
    tokens = predictions.argmax(axis=1)
    positions = np.flatnonzero((tokens > 0) & (tokens != np.r_[0, tokens[:-1]]))
    word = "".join(labels[tokens[index] - 1] for index in positions).strip()
    score = float(predictions[positions, tokens[positions]].mean()) if len(positions) else 0.0
    return word, score


def _text_from_frame(frame, area, detector, recognizer, labels):
    image = oriented_pixels(frame, format="bgr24")
    height, width = image.shape[:2]
    left, top, right, bottom = area
    region = image[round(top * height) : round(bottom * height), round(left * width) : round(right * width)]
    texts, scores = [], []
    for line in _boxes(detector, region):
        text, score = _recognize(recognizer, labels, line)
        if len(normalize(text)) >= 2 and score >= 0.60 and _CJK.search(text):
            texts.append(text)
            scores.append(score)
    return " ".join(texts), (sum(scores) / len(scores) if scores else 0)


def _points(project, start, end):
    result = []
    for index, part in enumerate(project.segments):
        low, high = max(part.start, start), min(part.end, end)
        if high <= low:
            continue
        length = high - low
        samples = 1 if length < 0.45 else min(6, max(3, round(length / 1.6)))
        result.extend((low + length * (offset + 0.5) / samples, index) for offset in range(samples))
    return sorted(result)


def _best(observations):
    by_text = defaultdict(list)
    for text, score, stamp in observations:
        by_text[normalize(text)].append((text, score, stamp))
    if not by_text:
        return "", 0.0, 0.0
    group = max(by_text.values(), key=lambda rows: (len(rows), sum(row[1] for row in rows)))
    return max(group, key=lambda row: row[1])


def scan_subtitles(project, area, start, end, progress, cancel=None, *, download=False):
    import av

    left, top, right, bottom = area
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1 and right - left >= 0.05 and bottom - top >= 0.04):
        raise PipelineError("Vùng đọc phụ đề quá nhỏ. Hãy kéo một vùng bao quanh dòng chữ.")
    if not 0 <= start < end <= project.duration:
        raise PipelineError("Khoảng quét phụ đề phải nằm trong video và mốc kết thúc phải sau mốc bắt đầu.")
    points = _points(project, start, end)
    if not points:
        raise PipelineError("Không có đoạn đã chép lời trong khoảng đã chọn.")
    stamp = start
    try:
        detector, recognizer = [
            audio_session(ensure_audio_asset(asset, progress, cancel, download=download)) for asset in OCR_ASSETS
        ]
        labels = recognizer.get_modelmeta().custom_metadata_map["character"].splitlines() + [" "]
        observations = defaultdict(list)
        with av.open(str(project.video)) as media:
            stream = media.streams.video[0]
            for count, (stamp, index) in enumerate(points, 1):
                frame = read_frame(media, stream, stamp, cancel)
                text, score = _text_from_frame(frame, area, detector, recognizer, labels)
                if text:
                    observations[index].append((text, score, stamp))
                progress(
                    Progress(
                        "preview",
                        "Đang đọc phụ đề cứng",
                        count / len(points),
                        f"{count}/{len(points)} khung · {format_timestamp(stamp)}",
                    )
                )
        check_cancel(cancel)
    except TaskCancelled:
        raise
    except Exception as error:
        raise PipelineError(f"OCR gặp lỗi tại {format_timestamp(stamp)}.\n{error}") from error
    return [
        OCRResult(index, project.segments[index].original, *_best(observations[index]))
        for index in sorted({index for _, index in points})
    ]


def translate_ocr_edits(project, replacements, progress, cancel=None, *, translator):
    changed = [
        (index, replace(project.segments[index], original=value, vietnamese=None, reviewed=False, tts_revisions={}))
        for index, value in sorted(replacements.items())
        if value.strip() and value.strip() != project.segments[index].original.strip()
    ]
    if not changed:
        return [], []
    # Intermediate translation checkpoints stay in scratch space until the whole edit is ready.
    with TemporaryDirectory(prefix="ocr-translation-", dir=project.folder) as temporary:
        draft = replace(project, folder=Path(temporary), language="zh", segments=[part for _, part in changed])
        notes = translate(draft, progress, translator=translator, cancel=cancel)
        check_cancel(cancel)
        if any(not (part.vietnamese or "").strip() for part in draft.segments):
            raise PipelineError("Chưa dịch được tất cả đoạn OCR đã chọn. Dự án vẫn giữ bản đã lưu.")
    return [(index, 1, (part,)) for index, part in changed], notes
