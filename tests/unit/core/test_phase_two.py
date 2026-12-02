from dataclasses import replace
from hashlib import sha256
import json
from threading import Event
from types import SimpleNamespace

import pytest

from videovietdub.core.audio_models import AudioAsset, ensure_audio_asset
from videovietdub.core.glossary import apply_terms, matched_entries, missing_terms, speech_text, translation_rules
from videovietdub.core.models import AudioMix, GlossaryEntry, Project, Speaker
from videovietdub.core.speaker_detection import _cluster
from videovietdub.core.speech import prepare_voice_clips, resolve_voice, speech_clip, uses_online_voice
from videovietdub.runtime import PipelineError, TaskCancelled


def test_glossary_keeps_written_terms_and_separately_transforms_pronunciation(sample_project):
    entries = [GlossaryEntry("BMS", "Hệ thống BMS", "hệ thống bê em ét"), GlossaryEntry("电池", "pin")]
    sample_project.glossary = entries
    part = sample_project.segments[0]
    part.original = "BMS：查看电池容量"
    part.vietnamese = apply_terms(entries, part.original, "Xem BMS và pin.")
    assert part.vietnamese == "Xem Hệ thống BMS và pin."
    assert apply_terms(entries, part.original, part.vietnamese) == part.vietnamese
    assert speech_text(sample_project, part) == "Xem hệ thống bê em ét và pin."
    assert missing_terms(entries, part.original, "Xem mạch quản lý và pin.") == ("Hệ thống BMS",)
    assert not matched_entries(entries, "ABMSX")
    assert "tôi và bạn" in translation_rules(entries, "tôi và bạn", [part])


def test_changed_pronunciation_or_speaker_only_synthesizes_affected_clips(sample_project, fake_provider):
    project = sample_project
    first, second, third = project.segments
    first.vietnamese, second.vietnamese, third.vietnamese = "Pin V16", "Xin chào", "Tạm biệt"
    project.speakers = {"host": Speaker("host", "Người dẫn", "fake", "Giọng A")}
    first.speaker_id = "host"
    initial = [speech_clip(project, part) for part in project.segments]
    prepare_voice_clips(project, initial, lambda _: None, None)
    assert len(fake_provider.calls) == 3

    project.glossary = [GlossaryEntry("Pin V16", "Pin V16", "pin vê mười sáu")]
    spoken = [speech_clip(project, part) for part in project.segments]
    assert spoken[0].path != initial[0].path and spoken[1:] == initial[1:]
    prepare_voice_clips(project, spoken, lambda _: None, None)
    assert fake_provider.calls[-1] == "pin vê mười sáu" and len(fake_provider.calls) == 4

    project.speakers["host"] = replace(project.speakers["host"], voice="Giọng B")
    swapped = [speech_clip(project, part) for part in project.segments]
    assert swapped[0].voice == "Giọng B" and swapped[1:] == spoken[1:]
    prepare_voice_clips(project, swapped, lambda _: None, None)
    assert len(fake_provider.calls) == 5


def test_voice_override_and_online_confirmation_follow_effective_spoken_parts(sample_project):
    project = sample_project
    part = project.segments[0]
    part.speaker_id, part.vietnamese = "guest", "Xin chào"
    project.speakers["guest"] = Speaker("guest", "Khách", "edge", "Hoài Mỹ")
    assert resolve_voice(project, part) == ("edge", "Hoài Mỹ")
    assert uses_online_voice(project)
    part.voice_provider, part.voice = "piper", "Piper (trên máy)"
    assert resolve_voice(project, part) == ("piper", "Piper (trên máy)")
    assert not uses_online_voice(project)


def test_legacy_metadata_and_new_settings_survive_save(sample_project):
    file = sample_project.folder / "project.json"
    old = json.loads(file.read_text(encoding="utf-8"))
    for key in ("glossary", "address_style", "speakers", "audio_mix"):
        old.pop(key)
    for item in old["segments"]:
        for key in ("reviewed", "speaker_id", "voice_provider", "voice"):
            item.pop(key)
    old["segments"][0]["vietnamese"] = "Lời Việt cũ"
    file.write_text(json.dumps(old), encoding="utf-8")
    restored = Project.load(file)
    assert restored.segments[0].reviewed and not restored.segments[1].reviewed
    assert restored.audio_mix == AudioMix()
    restored.glossary = [GlossaryEntry("BMS", "BMS", "bê em ét")]
    restored.speakers = {"host": Speaker("host", "Người dẫn", "edge", "Nam Minh")}
    restored.segments[0].speaker_id = "host"
    restored.audio_mix = AudioMix("track", "D:/Music.wav", 1, -15, 12)
    restored.save()
    assert Project.load(file) == restored


def test_groups_skip_missing_embeddings_and_join_similar_voices():
    import numpy as np

    embeddings = [
        (0, np.array([1, 0])),
        (1, np.array([0, 1])),
        (2, np.array([0.98, 0.02])),
        (3, None),
        (4, np.array([0.03, 0.99])),
    ]
    assert _cluster(embeddings) == [[0, 2], [1, 4]]


def test_audio_asset_cache_and_explicit_cancel(tmp_path, monkeypatch):
    from videovietdub.core import audio_models

    monkeypatch.setattr(audio_models, "model_storage", lambda: tmp_path)
    payload = b"test onnx placeholder"
    asset = AudioAsset("test.onnx", len(payload), sha256(payload).hexdigest(), "https://example.com/")
    with pytest.raises(PipelineError, match="Model còn thiếu"):
        ensure_audio_asset(asset, lambda _: None, None)
    event = Event()
    event.set()
    with pytest.raises(TaskCancelled):
        ensure_audio_asset(asset, lambda _: None, event, download=True)
    assert not asset.path.exists()
    with monkeypatch.context() as unavailable_disk:
        unavailable_disk.setattr(audio_models.shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
        with pytest.raises(PipelineError, match="thiếu chỗ trống"):
            ensure_audio_asset(asset, lambda _: None, None, download=True)
    assert not asset.path.exists()
    asset.path.parent.mkdir(parents=True, exist_ok=True)
    asset.path.write_bytes(payload)
    assert ensure_audio_asset(asset, lambda _: None, None) == asset.path
