from pathlib import Path
from types import SimpleNamespace

import pytest

from helpers import FakeOllama
from videovietdub.core import Segment
from videovietdub.core.translation import gemma, ollama
from videovietdub.core.translation.gemma import Translator
from videovietdub.runtime import data_dir


def test_source_language_known_codes():
    assert gemma.source_language("en") == ("en", "English")
    assert gemma.source_language("ja") == ("ja", "Japanese")
    assert gemma.source_language("yue") == ("yue", "Cantonese")


def test_source_language_detects_chinese_script():
    assert gemma.source_language("zh", "們這個來說時間") == ("zh-Hant", "Chinese")
    assert gemma.source_language("zh", "们这个来说时间") == ("zh-Hans", "Chinese")
    assert gemma.source_language("zh") == ("zh-Hans", "Chinese")


def test_source_language_falls_back_to_the_code():
    code, name = gemma.source_language("zzz")
    assert code == "zzz" and isinstance(name, str)


def test_build_prompt_single_line_and_block():
    single = gemma.build_prompt("English", "en", ["Hello"])
    assert single.endswith("\n\n\nHello")
    assert "English (en) to Vietnamese" in single
    block = gemma.build_prompt("Japanese", "ja", ["こんにちは", "さようなら"])
    assert block.endswith("\n\n\n[1] こんにちは\n[2] さようなら")


@pytest.mark.parametrize(
    "output, expected",
    [
        ("[1] Xin chào\n[2] Tạm biệt", ["Xin chào", "Tạm biệt"]),
        ("[1] A [2] B", ["A", "B"]),
        ("[1] A\n[3] B", None),
        ("[1] A", None),
        ("[1] \n[2] B", None),
        ("no markers at all", None),
    ],
)
def test_split_block(output, expected):
    assert gemma.split_block(output, 2 if expected is None or len(expected) == 2 else 2) == expected


def test_blocks_split_by_line_count_and_characters():
    parts = [Segment(i, i + 1, "word " * 10) for i in range(12)]
    groups = list(gemma.blocks(parts, gemma.BLOCK_CHARS))
    assert [len(group) for group in groups] == [10, 2]
    long_parts = [Segment(0, 1, "x" * 700), Segment(1, 2, "y" * 700), Segment(2, 3, "z" * 10)]
    assert [len(group) for group in gemma.blocks(long_parts, gemma.BLOCK_CHARS)] == [1, 2]


@pytest.mark.parametrize(
    "text, expected",
    [
        ('Translation: "Xin chào"\n', "Xin chào"),
        ("target text: một hai\nba", "một hai ba"),
        ("“Trích dẫn“", "Trích dẫn"),
        ("'Single'", "Single"),
        ("", ""),
        ("   \n  ", ""),
    ],
)
def test_clean_text(text, expected):
    assert gemma.clean_text(text) == expected


def test_remaining_text():
    assert gemma.remaining_text(120) == "còn khoảng 2 phút"
    assert gemma.remaining_text(30) == "còn khoảng 30 giây"
    assert gemma.remaining_text(0.2) == "còn khoảng 1 giây"


@pytest.mark.parametrize(
    "version, expected", [("0.24.0", True), ("0.23.9", False), ((0, 24, 0), True), ("", False), (None, False)]
)
def test_supports(version, expected):
    assert ollama.supports(version) == expected


def test_version_tuple_ignores_noise():
    assert ollama.version_tuple("ollama version is 0.40.19 warn") == (0, 40, 19)


def test_ollama_paths_follow_the_data_folder(tmp_path):
    assert ollama.OLLAMA.folder == tmp_path / "data" / "ollama"
    assert ollama.OLLAMA.binary == tmp_path / "data" / "ollama" / "ollama.exe"
    assert ollama.OLLAMA.users == tmp_path / "data" / "ollama-users"
    assert ollama.OLLAMA.owner.name == "ollama-owner.json"
    assert ollama.OLLAMA.gate.name == "ollama-setup.lock"
    assert ollama.OLLAMA.server is None and ollama.OLLAMA.process is None


def test_ollama_custom_storage_excludes_other_servers(monkeypatch, tmp_path):
    model_storage = tmp_path / "AI"
    custom = model_storage / "ollama-models"
    server = (ollama.HOSTS[1], 123, "ollama.exe")
    monkeypatch.setattr(ollama, "model_storage", lambda: model_storage)
    monkeypatch.setattr(ollama, "probe", lambda host: "0.40.19")
    monkeypatch.setattr(ollama.OLLAMA, "managed_server", lambda: (server, None))
    assert ollama.OLLAMA.models == custom
    assert ollama.OLLAMA.running() is None

    monkeypatch.setattr(ollama.OLLAMA, "managed_server", lambda: (None, None))
    assert ollama.OLLAMA.running() is None

    monkeypatch.setattr(ollama.OLLAMA, "server", None)
    monkeypatch.setattr(ollama.OLLAMA, "url", "")
    monkeypatch.setattr(ollama.OLLAMA, "version", "")
    monkeypatch.setattr(ollama.OLLAMA, "managed_server", lambda: (server, custom))
    assert ollama.OLLAMA.running() == "0.40.19"
    assert ollama.OLLAMA.url == f"http://{server[0]}"
    assert ollama.OLLAMA.server == server


def test_pending_downloads_lists_both_items_when_nothing_is_installed(monkeypatch, tmp_path):
    monkeypatch.setattr(ollama.OLLAMA, "running", lambda: None)
    monkeypatch.setattr(ollama.OLLAMA, "find_binary", lambda: None)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    items = ollama.pending_downloads()
    assert len(items) == 2
    assert items[0].startswith("Ollama") and items[1].startswith("mô hình")


def test_pending_downloads_only_the_model_when_a_server_runs(monkeypatch):
    monkeypatch.setattr(ollama.OLLAMA, "running", lambda: "0.40.19")
    monkeypatch.setattr(ollama.OLLAMA, "model_present", lambda: None)
    items = ollama.pending_downloads()
    assert len(items) == 1 and items[0].startswith("mô hình")


def test_pending_downloads_empty_when_ready(monkeypatch):
    monkeypatch.setattr(ollama.OLLAMA, "running", lambda: "0.40.19")
    monkeypatch.setattr(ollama.OLLAMA, "model_present", lambda: {"details": {}})
    assert ollama.pending_downloads() == []


@pytest.mark.parametrize("custom", [False, True])
def test_pending_downloads_skips_downloads_when_files_exist(monkeypatch, tmp_path, custom):
    binary = tmp_path / "ollama.exe"
    binary.write_bytes(b"")
    monkeypatch.delenv("OLLAMA_MODELS", raising=False)
    monkeypatch.setattr(ollama, "model_storage", lambda: tmp_path if custom else None)
    model_dir = tmp_path / "ollama-models" if custom else tmp_path / ".ollama" / "models"
    manifest = model_dir / "manifests" / "registry.ollama.ai" / "library" / "translategemma" / "4b"
    manifest.parent.mkdir(parents=True)
    manifest.write_bytes(b"")
    monkeypatch.setattr(ollama.OLLAMA, "running", lambda: None)
    monkeypatch.setattr(ollama.OLLAMA, "find_binary", lambda: binary)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert ollama.pending_downloads() == []


def test_cache_round_trip_and_language_keys(tmp_path):
    cache = gemma.Cache("model-x")
    try:
        cache.put("en", "Hello", "Xin chào")
        assert cache.get("en", ["Hello", "Other"]) == {cache.key("en", "Hello"): "Xin chào"}
        assert cache.get("de", ["Hello"]) == {}
        assert cache.key("en", "Hello") != cache.key("de", "Hello")
    finally:
        cache.close()
    assert (data_dir() / "translations.sqlite").is_file()


def test_translator_keeps_marked_lines(sample_project):
    parts = sample_project.segments
    ollama_fake = FakeOllama(["[1] Xin chào\n[2] Bạn khỏe không?"])
    translator = Translator(ollama_fake, "English", "en", False)
    assert translator.lines(parts[:2], None) == ["Xin chào", "Bạn khỏe không?"]
    prompt = ollama_fake.requests[0][1]["prompt"]
    assert prompt.endswith("[1] Hello there.\n[2] How are you?")


def test_translator_splits_block_when_markers_are_dropped(sample_project):
    parts = sample_project.segments[:2]
    ollama_fake = FakeOllama(["no markers here", "Xin chào", "Tạm biệt"])
    translator = Translator(ollama_fake, "English", "en", False)
    assert translator.lines(parts, None) == ["Xin chào", "Tạm biệt"]
    assert len(ollama_fake.requests) == 3
    assert ollama_fake.requests[1][1]["prompt"].endswith("Hello there.")


def test_translator_gives_up_on_echoed_line(sample_project):
    ollama_fake = FakeOllama(["Hello there."])
    translator = Translator(ollama_fake, "English", "en", False)
    assert translator.lines([sample_project.segments[0]], None) == [None]


def test_translator_retries_once_on_api_error(sample_project, monkeypatch):
    monkeypatch.setattr(gemma, "sleep", lambda _seconds: None)
    calls = []

    def stream(path, payload, cancel=None, timeout=600):
        calls.append(payload)
        if len(calls) == 1:
            raise ollama.ApiError(500, "boom")
        yield {"response": "Xin chào", "done": True, "done_reason": "stop"}

    translator = Translator(SimpleNamespace(stream=stream), "English", "en", False)
    assert translator.lines([sample_project.segments[0]], None) == ["Xin chào"]
    assert len(calls) == 2


def test_translator_raises_unavailable_after_second_error(sample_project, monkeypatch):
    monkeypatch.setattr(gemma, "sleep", lambda _seconds: None)

    def stream(path, payload, cancel=None, timeout=600):
        raise ollama.ApiError(500, "boom")
        yield  # pragma: no cover

    translator = Translator(SimpleNamespace(stream=stream), "English", "en", False)
    with pytest.raises(ollama.TranslatorUnavailable, match="thiếu bộ nhớ"):
        translator.lines([sample_project.segments[0]], None)
