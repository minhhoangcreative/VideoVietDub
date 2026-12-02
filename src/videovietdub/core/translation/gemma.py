"""TranslateGemma 4B prompts, block splitting, the SQLite cache and the translation loop."""

from __future__ import annotations

import hashlib
import logging
import re
import sqlite3
from time import monotonic, sleep

from videovietdub.core.glossary import apply_terms, translation_rules
from videovietdub.core.translation.ollama import (
    LABEL,
    MODEL,
    OLLAMA,
    ApiError,
    TranslatorUnavailable,
    announce,
    supports,
)
from videovietdub.runtime.errors import check_cancel
from videovietdub.runtime.formatting import format_timestamp
from videovietdub.runtime.paths import data_dir

LOG = logging.getLogger(__name__)
KEEP_ALIVE = "10m"
NUM_CTX = 4096
PROMPT_VERSION = 3
BLOCK_LINES = 10
BLOCK_CHARS = 1200
SCRIPT_LANGUAGES = {"ja", "zh", "zh-Hans", "zh-Hant", "ko", "yue"}

# Whisper language codes -> (TranslateGemma code, English name). Unknown codes fall back to langcodes.
LANGUAGES = {
    "en": ("en", "English"),
    "zh": ("zh-Hans", "Chinese"),
    "de": ("de", "German"),
    "es": ("es", "Spanish"),
    "ru": ("ru", "Russian"),
    "ko": ("ko", "Korean"),
    "fr": ("fr", "French"),
    "ja": ("ja", "Japanese"),
    "pt": ("pt", "Portuguese"),
    "tr": ("tr", "Turkish"),
    "pl": ("pl", "Polish"),
    "ca": ("ca", "Catalan"),
    "nl": ("nl", "Dutch"),
    "ar": ("ar", "Arabic"),
    "sv": ("sv", "Swedish"),
    "it": ("it", "Italian"),
    "id": ("id", "Indonesian"),
    "hi": ("hi", "Hindi"),
    "fi": ("fi", "Finnish"),
    "vi": ("vi", "Vietnamese"),
    "he": ("he", "Hebrew"),
    "uk": ("uk", "Ukrainian"),
    "el": ("el", "Greek"),
    "ms": ("ms", "Malay"),
    "cs": ("cs", "Czech"),
    "ro": ("ro", "Romanian"),
    "da": ("da", "Danish"),
    "hu": ("hu", "Hungarian"),
    "ta": ("ta", "Tamil"),
    "no": ("no", "Norwegian"),
    "th": ("th", "Thai"),
    "ur": ("ur", "Urdu"),
    "hr": ("hr", "Croatian"),
    "bg": ("bg", "Bulgarian"),
    "lt": ("lt", "Lithuanian"),
    "la": ("la", "Latin"),
    "mi": ("mi", "Maori"),
    "ml": ("ml", "Malayalam"),
    "cy": ("cy", "Welsh"),
    "sk": ("sk", "Slovak"),
    "te": ("te", "Telugu"),
    "fa": ("fa", "Persian"),
    "lv": ("lv", "Latvian"),
    "bn": ("bn", "Bengali"),
    "sr": ("sr", "Serbian"),
    "az": ("az", "Azerbaijani"),
    "sl": ("sl", "Slovenian"),
    "kn": ("kn", "Kannada"),
    "et": ("et", "Estonian"),
    "mk": ("mk", "Macedonian"),
    "br": ("br", "Breton"),
    "eu": ("eu", "Basque"),
    "is": ("is", "Icelandic"),
    "hy": ("hy", "Armenian"),
    "ne": ("ne", "Nepali"),
    "mn": ("mn", "Mongolian"),
    "bs": ("bs", "Bosnian"),
    "kk": ("kk", "Kazakh"),
    "sq": ("sq", "Albanian"),
    "sw": ("sw", "Swahili"),
    "gl": ("gl", "Galician"),
    "mr": ("mr", "Marathi"),
    "pa": ("pa", "Punjabi"),
    "si": ("si", "Sinhala"),
    "km": ("km", "Central Khmer"),
    "sn": ("sn", "Shona"),
    "yo": ("yo", "Yoruba"),
    "so": ("so", "Somali"),
    "af": ("af", "Afrikaans"),
    "oc": ("oc", "Occitan"),
    "ka": ("ka", "Georgian"),
    "be": ("be", "Belarusian"),
    "tg": ("tg", "Tajik"),
    "sd": ("sd", "Sindhi"),
    "gu": ("gu", "Gujarati"),
    "am": ("am", "Amharic"),
    "yi": ("yi", "Yiddish"),
    "lo": ("lo", "Lao"),
    "uz": ("uz", "Uzbek"),
    "fo": ("fo", "Faroese"),
    "ht": ("ht", "Haitian"),
    "ps": ("ps", "Pashto"),
    "tk": ("tk", "Turkmen"),
    "nn": ("nn", "Norwegian Nynorsk"),
    "mt": ("mt", "Maltese"),
    "sa": ("sa", "Sanskrit"),
    "lb": ("lb", "Luxembourgish"),
    "my": ("my", "Burmese"),
    "bo": ("bo", "Tibetan"),
    "tl": ("tl", "Tagalog"),
    "mg": ("mg", "Malagasy"),
    "as": ("as", "Assamese"),
    "tt": ("tt", "Tatar"),
    "haw": ("haw", "Hawaiian"),
    "ln": ("ln", "Lingala"),
    "ha": ("ha", "Hausa"),
    "ba": ("ba", "Bashkir"),
    "jw": ("jv", "Javanese"),
    "jv": ("jv", "Javanese"),
    "su": ("su", "Sundanese"),
    "yue": ("yue", "Cantonese"),
}
SIMPLIFIED = "们这个来说时间对为与国学后么经还开关门问长体样实现发点无电"
TRADITIONAL = "們這個來說時間對為與國學後麼經還開關門問長體樣實現發點無電"

PROMPT = (
    "You are a professional {source} ({source_code}) to Vietnamese (vi) translator. Your goal is to accurately "
    "convey the meaning and nuances of the original {source} text while adhering to Vietnamese grammar, "
    "vocabulary, and cultural sensitivities.\n"
    "Produce only the Vietnamese translation, without any additional explanations or commentary. "
    "Please translate the following {source} text into Vietnamese:"
)
# TranslateGemma translates everything after the prompt and follows no extra instructions, so context is
# given as a block of numbered lines. The model keeps the "[n]" markers, which map each line back to its
# own segment (and therefore its own timestamp).
MARKER = re.compile(r"\[(\d{1,3})\]")
LEADING = re.compile(r"^(?:target text|bản dịch|translation|dịch)\s*[:：]\s*", re.IGNORECASE)


def source_language(code, text=""):
    """(TranslateGemma code, English name) for a Whisper language code; Chinese picks the script actually used."""
    if code == "zh" and sum(text.count(char) for char in TRADITIONAL) > sum(text.count(char) for char in SIMPLIFIED):
        return "zh-Hant", "Chinese"
    if code in LANGUAGES:
        return LANGUAGES[code]
    try:
        from langcodes import Language

        name = Language.get(code).display_name("en")
    except Exception:
        name = ""
    # langcodes never fails; it labels anything it does not know this way.
    return (code, name) if name and not name.startswith("Unknown language") else (code, code)


def build_prompt(source, code, lines, rules=""):
    """One line, or several numbered lines that the model translates as one passage."""
    body = "\n".join(f"[{number}] {line}" for number, line in enumerate(lines, 1)) if len(lines) > 1 else lines[0]
    # TranslateGemma is trained with two blank lines before the text.
    return PROMPT.format(source=source, source_code=code) + rules + "\n\n\n" + body


def split_block(output, count):
    """Translations in line order, or None when the model did not keep every "[n]" marker."""
    marks = list(MARKER.finditer(output))
    if [int(mark.group(1)) for mark in marks] != list(range(1, count + 1)):
        return None
    pieces = []
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(output)
        piece = clean_text(output[mark.end() : end])
        if not piece:
            return None
        pieces.append(piece)
    return pieces


def blocks(parts, characters):
    """Consecutive groups small enough to keep their markers and fit the context window."""
    group, size = [], 0
    for part in parts:
        if group and (len(group) >= BLOCK_LINES or size + len(part.original) > characters):
            yield group
            group, size = [], 0
        group.append(part)
        size += len(part.original)
    if group:
        yield group


def clean_text(text):
    text = LEADING.sub("", text.strip())
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    joined = " ".join(lines)
    if len(joined) > 1 and joined[0] == joined[-1] and joined[0] in "\"“”'‘’":
        joined = joined[1:-1].strip() or joined
    return joined


def remaining_text(seconds):
    if seconds >= 90:
        return f"còn khoảng {round(seconds / 60)} phút"
    return f"còn khoảng {max(1, round(seconds))} giây"


class Cache:
    """Translations keyed by prompt version, model, source language and sentence."""

    def __init__(self, model):
        data_dir().mkdir(parents=True, exist_ok=True)
        self.model = model
        self.connection = sqlite3.connect(data_dir() / "translations.sqlite", timeout=30)
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS translations ("
            "key TEXT PRIMARY KEY, source TEXT NOT NULL, vietnamese TEXT NOT NULL, created REAL NOT NULL)"
        )

    def key(self, language, text):
        seed = f"{PROMPT_VERSION}\n{self.model}\n{language}\n{text}".encode()
        return hashlib.sha256(seed).hexdigest()

    def get(self, language, texts):
        keys = [self.key(language, text) for text in texts]
        found = {}
        # SQLite caps the number of bound parameters per statement.
        for offset in range(0, len(keys), 500):
            chunk = keys[offset : offset + 500]
            rows = self.connection.execute(
                f"SELECT key, vietnamese FROM translations WHERE key IN ({','.join('?' * len(chunk))})", chunk
            ).fetchall()
            found.update(rows)
        return found

    def put(self, language, text, vietnamese):
        self.connection.execute(
            "INSERT OR REPLACE INTO translations VALUES (?, ?, ?, ?)",
            (self.key(language, text), text, vietnamese, monotonic()),
        )

    def close(self):
        self.connection.execute(
            "DELETE FROM translations WHERE rowid IN ("
            "SELECT rowid FROM translations ORDER BY created DESC LIMIT -100000)"
        )
        self.connection.commit()
        self.connection.close()


def translate_line(ollama, prompt, limit, cancel):
    """Returns (raw output, done_reason)."""
    options = {"temperature": 0, "seed": 0, "num_ctx": NUM_CTX, "num_predict": limit}
    output, reason = "", ""
    for event in ollama.stream(
        "/api/generate",
        {"model": MODEL, "prompt": prompt, "stream": True, "options": options, "keep_alive": KEEP_ALIVE},
        cancel,
    ):
        output += event.get("response", "")
        if event.get("done"):
            reason = event.get("done_reason") or "stop"
    return output, reason


class Translator:
    """Sends blocks of numbered lines, splitting a block in halves until every line is translated."""

    def __init__(self, ollama, source, code, script, glossary=(), address_style=""):
        self.glossary = glossary
        self.address_style = address_style
        self.ollama = ollama
        self.source = source
        self.code = code
        self.script = script

    def limit(self, parts):
        size = sum(len(part.original) for part in parts)
        return min(2048, int(size * (1.6 if self.script else 0.9)) + 100)

    def request(self, parts, limit, cancel):
        rules = translation_rules(self.glossary, self.address_style, parts)
        prompt = build_prompt(self.source, self.code, [part.original for part in parts], rules)
        for attempt in range(2):
            try:
                return translate_line(self.ollama, prompt, limit, cancel)
            except ApiError as error:
                LOG.warning("TranslateGemma failed at %.2fs (attempt %s): %s", parts[0].start, attempt + 1, error)
                if attempt:
                    raise TranslatorUnavailable(
                        f"Ollama gặp lỗi khi dịch đoạn tại {format_timestamp(parts[0].start)}. "
                        f"Máy có thể thiếu bộ nhớ. Hãy chọn M2M100 hoặc thử lại.\n{str(error)[:300]}"
                    ) from error
                sleep(2)
        return "", ""

    def one(self, part, cancel):
        output, reason = self.request([part], self.limit([part]), cancel)
        text = clean_text(output)
        echoed = self.code not in {"vi", "yue"}
        if (not text or (echoed and text == part.original.strip())) and reason == "length":
            output, _ = self.request([part], self.limit([part]) * 2, cancel)
            text = clean_text(output)
        if not text or (echoed and text == part.original.strip()):
            LOG.info("TranslateGemma could not translate the line at %.2fs", part.start)
            return None
        return text

    def lines(self, parts, cancel):
        """Translations aligned with parts; None for a line the model would not translate."""
        check_cancel(cancel)
        if len(parts) == 1:
            return [self.one(parts[0], cancel)]
        output, reason = self.request(parts, self.limit(parts), cancel)
        pieces = split_block(output, len(parts))
        if pieces is None and reason == "length":
            output, _ = self.request(parts, self.limit(parts) * 2, cancel)
            pieces = split_block(output, len(parts))
        if pieces is not None:
            return pieces
        LOG.info("TranslateGemma dropped the line markers on %s lines; splitting the block", len(parts))
        middle = len(parts) // 2
        return self.lines(parts[:middle], cancel) + self.lines(parts[middle:], cancel)


def translate_gemma(project, progress, cancel=None):
    """Fill vietnamese for pending segments. Returns notes; raises TranslatorUnavailable if unusable."""
    parts = [part for part in project.segments if part.vietnamese is None and part.original.strip()]
    if not parts:
        return []
    code, source = source_language(project.language, " ".join(part.original for part in project.segments[:200]))
    script = code in SCRIPT_LANGUAGES
    label = f"Đang dịch bằng {LABEL}"
    ollama = OLLAMA
    version = ollama.ensure(progress, cancel)
    if not supports(version):
        ollama.stop()
        raise TranslatorUnavailable(
            f"Ollama {version} trên máy quá cũ cho {LABEL} (cần từ 0.24.0). Hãy cập nhật Ollama hoặc chọn M2M100."
        )
    model = ollama.ensure_model(progress, cancel)
    if project.glossary or project.address_style:
        config = [(entry.source, entry.vietnamese) for entry in project.glossary], project.address_style
        model += ":glossary:" + hashlib.sha256(repr(config).encode("utf-8")).hexdigest()
    cache = Cache(model)
    notes = []
    failed = 0
    try:
        total = len(parts)
        known = cache.get(code, [part.original for part in parts])
        for part in parts:
            part.vietnamese = known.get(cache.key(code, part.original))
        remaining = [part for part in parts if part.vietnamese is None]
        cached = total - len(remaining)
        announce(
            progress,
            label,
            cached / total,
            f"{cached}/{total} đoạn đã dịch" + (f" · {cached} đoạn lấy từ bộ nhớ đệm" if cached else ""),
        )
        if cached:
            project.save()
        translator = Translator(ollama, source, code, script, project.glossary, project.address_style)
        started = monotonic()
        handled = 0
        for group in blocks(remaining, BLOCK_CHARS // 2 if script else BLOCK_CHARS):
            check_cancel(cancel)
            pieces = translator.lines(group, cancel)
            for part, text in zip(group, pieces, strict=True):
                if text is None:
                    failed += 1
                    continue
                text = apply_terms(project.glossary, part.original, text)
                part.vietnamese = text
                cache.put(code, part.original, text)
            project.save()
            handled += len(group)
            left = (monotonic() - started) / handled * (len(remaining) - handled)
            announce(
                progress,
                label,
                (cached + handled) / total,
                f"{cached + handled}/{total} đoạn đã dịch · {remaining_text(left)}"
                if left > 5
                else f"{cached + handled}/{total} đoạn đã dịch",
            )
        if failed:
            notes.append(f"{failed} đoạn {LABEL} không dịch được nên đã chuyển sang M2M100.")
    finally:
        cache.close()
        ollama.unload()
    return notes
