"""Project terminology for translation, review and TTS pronunciation."""

from functools import lru_cache
import json
import re
from unicodedata import name

from videovietdub.runtime import PipelineError


def _word_edge(char):
    return char.isdigit() or name(char, "").startswith("LATIN")


@lru_cache(maxsize=64)
def _pattern(words):
    terms = []
    for word in sorted(words, key=len, reverse=True):
        left = r"(?<!\w)" if _word_edge(word[0]) else ""
        right = r"(?!\w)" if _word_edge(word[-1]) else ""
        terms.append(f"{left}{re.escape(word)}{right}")
    return re.compile("|".join(terms), re.IGNORECASE) if terms else None


def _fold(text):
    return text.casefold()


def validate_glossary(entries):
    sources = set()
    pronunciations = {}
    for entry in entries:
        if not entry.source or not entry.vietnamese:
            raise PipelineError("Mỗi thuật ngữ cần có từ gốc và cách viết tiếng Việt.")
        key = _fold(entry.source)
        if key in sources:
            raise PipelineError(f"Từ gốc bị trùng: {entry.source}")
        sources.add(key)
        if entry.pronunciation:
            key = _fold(entry.vietnamese)
            if key in pronunciations and pronunciations[key] != entry.pronunciation:
                raise PipelineError(f"Có hai cách đọc cho cùng một cụm: {entry.vietnamese}")
            pronunciations[key] = entry.pronunciation


def matched_entries(entries, source):
    pattern = _pattern(tuple(entry.source for entry in entries))
    keys = {_fold(hit.group()) for hit in pattern.finditer(source)} if pattern is not None else set()
    return [entry for entry in entries if _fold(entry.source) in keys]


def _substitute(text, replacements):
    pattern = _pattern(tuple(replacements))
    if pattern is None:
        return text
    lookup = {_fold(key): value for key, value in replacements.items()}
    return pattern.sub(lambda match: lookup.get(_fold(match.group()), match.group()), text)


def apply_terms(entries, source, vietnamese):
    if not vietnamese:
        return vietnamese
    matched = matched_entries(entries, source)
    replacements = {entry.source: entry.vietnamese for entry in matched}
    # Match existing full renderings first so a term inside its own rendering is never doubled.
    replacements.update({entry.vietnamese: entry.vietnamese for entry in matched})
    return _substitute(vietnamese, replacements)


def missing_terms(entries, source, vietnamese):
    if not vietnamese or not vietnamese.strip():
        return ()
    return tuple(
        dict.fromkeys(
            entry.vietnamese
            for entry in matched_entries(entries, source)
            if not _pattern((entry.vietnamese,)).search(vietnamese)
        )
    )


def speech_text(project, part):
    text = (part.vietnamese or "").strip()
    replacements = {entry.vietnamese: entry.pronunciation for entry in project.glossary if entry.pronunciation}
    return _substitute(text, replacements)


def translation_rules(entries, address, parts):
    matched = matched_entries(entries, " ".join(part.original for part in parts))
    if not matched and not address:
        return ""
    rules = []
    if matched:
        terms = {entry.source: entry.vietnamese for entry in matched}
        rules.append("Required Vietnamese terms: " + json.dumps(terms, ensure_ascii=False))
    if address:
        rules.append("Vietnamese forms of address: " + json.dumps(address, ensure_ascii=False))
    return "\n" + "\n".join(rules)
