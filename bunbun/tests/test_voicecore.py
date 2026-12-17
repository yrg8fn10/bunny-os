"""Tests for Bun Bun's official voice core."""
import json
from pathlib import Path

import pytest

from bunbun.tts import voicecore
from bunbun.tts.voicecore import (EVENTS, OfficialVoiceBank,
                                  find_official_bank, greeting_text)


def test_events_registry_has_every_event():
    assert len(EVENTS) == 10
    assert "low_power" in EVENTS and "morning" in EVENTS


def test_packaged_bank_finds_every_take(tmp_path):
    bank_dir = find_official_bank()
    assert bank_dir is not None, "the packaged official bank must ship"
    bank = OfficialVoiceBank(directory=bank_dir, rng=__import__("random").Random(1))
    assert bank.available()
    for event in EVENTS:
        assert bank.lines(event), f"event {event} has no approved take"
        assert bank.take(event) is not None


def test_hum_files_ship():
    bank_dir = find_official_bank()
    bank = OfficialVoiceBank(directory=bank_dir)
    assert bank.hum_idle() is not None
    assert bank.hum_caught() is not None


def test_missing_event_returns_none(tmp_path):
    empty = tmp_path / "bank"
    empty.mkdir()
    (empty / voicecore.BANK_FILENAME).write_text(json.dumps({"events": {}}))
    bank = OfficialVoiceBank(directory=empty)
    assert bank.take("morning") is None
    assert bank.hum_idle() is None


def test_greeting_uses_machine_username():
    assert greeting_text("Ava") == "Welcome back, Ava!"
    assert greeting_text("  Ava  ") == "Welcome back, Ava!"
    # no username yet: warm but nameless, never a fixed name
    assert greeting_text("") == "Welcome back! I missed you so much!"
    assert greeting_text(None) == "Welcome back! I missed you so much!"


def test_voicecore_unknown_event_is_safe():
    calls = []

    class FakePipeline:
        def play_wav(self, path, priority=50):
            calls.append((path, priority))

    core = voicecore.VoiceCore(FakePipeline())
    assert core.play_event("not_an_event") is False
    assert calls == []
