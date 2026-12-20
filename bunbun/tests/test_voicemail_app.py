"""Tests for the bunny-voicemail answering machine.

The script is a plain python file under system/bin; it is imported by path
so the tests run without installing anything. Every input (keys, audio,
sink, voice backend) is faked, so the whole flow is exercised without a
real Deck, real mic or real audio device.
"""
import array
import importlib.util
import json
import math
import os
import sys
import tempfile
import wave
from pathlib import Path
from importlib.machinery import SourceFileLoader

import pytest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "system", "bin", "bunny-voicemail")

_loader = SourceFileLoader("bunny_voicemail", SCRIPT)
_spec = importlib.util.spec_from_loader("bunny_voicemail", _loader)
vm = importlib.util.module_from_spec(_spec)
_loader.exec_module(vm)


class FakeBackend:
    """A voice backend that always "speaks": a short tone-filled wav."""

    name = "fake"

    def __init__(self):
        self.calls = 0

    def available(self):
        return True

    def synthesize(self, text, out, instruct=None):
        self.calls += 1
        vm.tone_wav(out, 500, 0.3)
        return True


class ListSink:
    def __init__(self):
        self.played = []

    def play(self, path, duration=0.0):
        self.played.append(Path(path))
        return True


class Notifier:
    def __init__(self):
        self.notes = []


@pytest.fixture()
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setattr(vm, "state_dir", lambda: _mk(data / "bunny" / "voicemail"))
    return data


def _mk(path):
    path.mkdir(parents=True, exist_ok=True)
    return path


def tone(key, seconds=0.3):
    return vm.dtmf_tone_frames(key, seconds)


def machine(env, backend=None, **kw):
    g = vm.Greeting("Sorry, the Chief Carrot Officer can't come to the phone "
                    "right now. Press 1 or leave a message.",
                    env / "cache", backend or FakeBackend(), None, 1.0)
    m = vm.Machine(g, ListSink(), **kw)
    notes = Notifier()
    return m, notes


class TestDtmf:
    @pytest.mark.parametrize("key", ["1", "0", "#", "5"])
    def test_decodes_each_key(self, key):
        assert vm.decode_dtmf(tone(key), vm.RATE) == key

    def test_silence_decodes_nothing(self):
        quiet = array.array("h", (0 for _ in range(vm.RATE // 5)))
        assert vm.decode_dtmf(quiet) is None

    def test_short_block_decodes_nothing(self):
        assert vm.decode_dtmf(array.array("h", (1, 2, 3))) is None


class TestMenu:
    def test_press_one_is_ringback_and_notifies(self, env):
        m, notes = machine(env)
        notes_target = vm
        # route notifications into the fake notifier
        original = notes_target.notify
        notes_target.notify = notes.notes.append
        try:
            r = m.handle_call("kate", key_feed=lambda: "1")
        finally:
            notes_target.notify = original
        assert r["choice"] == "ringback"
        assert r["file"] is None
        assert notes.notes == [vm.NOTIFY_RINGBACK]

    def test_press_zero_hangs_up_quietly(self, env):
        m, notes = machine(env)
        original = vm.notify
        vm.notify = notes.notes.append
        try:
            r = m.handle_call("kate", key_feed=lambda: "0")
        finally:
            vm.notify = original
        assert r["choice"] == "hangup"
        assert r["file"] is None
        assert notes.notes == []  # no message, no save notice

    def test_silence_in_menu_falls_through_to_record(self, env):
        m, notes = machine(env, menu_window=0.5)
        speech = vm.dtmf_tone_frames("5", 0.1, amplitude=9000)
        quiet = array.array("h", (0 for _ in range(vm.RATE // 5)))
        plan = [quiet] * 2 + [speech] * 6 + [quiet] * 40  # ~4s speak, quiet out
        it = iter(plan)
        original = vm.notify
        vm.notify = notes.notes.append
        try:
            r = m.handle_call("kate", audio_source=lambda: next(it, None))
        finally:
            vm.notify = original
        assert r["choice"] == "message"
        assert r["seconds"] > 0.0
        assert r["ended_by"] == "silence"
        assert Path(r["file"]).is_file()
        assert notes.notes == [vm.NOTIFY_SAVED]


class TestRecord:
    def test_hash_key_ends_the_message(self, env):
        m, notes = machine(env, menu_window=0.3)
        speech = vm.dtmf_tone_frames("5", 0.1, amplitude=9000)
        quiet = array.array("h", (0 for _ in range(vm.RATE // 5)))
        plan = [quiet] * 3 + [speech] * 4 + [tone("#", 0.3), quiet]
        it = iter(plan)
        original = vm.notify
        vm.notify = notes.notes.append
        try:
            r = m.handle_call("kate", audio_source=lambda: next(it, None))
        finally:
            vm.notify = original
        assert r["choice"] == "message"
        assert r["ended_by"] == "#"
        assert r["seconds"] > 0.0

    def test_message_is_saved_to_the_inbox_index(self, env):
        m, notes = machine(env, menu_window=0.3)
        speech = vm.dtmf_tone_frames("5", 0.1, amplitude=9000)
        plan = ([array.array("h", (0 for _ in range(vm.RATE // 10)))]
                + [speech] * 4
                + [array.array("h", (0 for _ in range(vm.RATE * 2)))])
        it = iter(plan)
        original = vm.notify
        vm.notify = notes.notes.append
        try:
            r = m.handle_call("kate", audio_source=lambda: next(it, None))
        finally:
            vm.notify = original
        index = json.loads((vm.state_dir() / "index.json").read_text())
        assert index["messages"][-1]["file"] == r["file"]
        assert index["messages"][-1]["caller"] == "kate"

    def test_cap_respects_max_seconds(self, env):
        m, notes = machine(env, menu_window=0.2, max_message=0.5)
        speech = vm.dtmf_tone_frames("5", 0.1, amplitude=9000)
        it = iter(lambda: speech, None)  # endless speech
        original = vm.notify
        vm.notify = notes.notes.append
        try:
            r = m.handle_call("kate", audio_source=lambda: next(it, None))
        finally:
            vm.notify = original
        assert r["seconds"] <= 0.6


class TestGreeting:
    def test_renders_once_then_serves_from_cache(self, env):
        backend = FakeBackend()
        g = vm.Greeting("Hello there, how may I help you today?",
                        env / "cache", backend, None, 1.0)
        first, name = g.render()
        second, name2 = g.render()
        assert first == second
        assert name == name2 == "fake"
        assert backend.calls == 1  # one synth call, then the cache serves it
        assert wav_sane(first)

    def test_split_lines_buckets_short_sentences(self):
        lines = vm.split_lines("One sentence here. Another one follows! Short?")
        # short sentences share one synth call; nothing is lost
        assert " ".join(lines) == "One sentence here. Another one follows! Short?"
        assert all(len(l) <= 70 for l in lines)

    def test_split_lines_never_exceeds_the_cap(self):
        lines = vm.split_lines("word " * 30)
        assert len(lines) >= 2
        assert all(len(l) <= 75 for l in lines)
        assert " ".join(lines) == ("word " * 30).strip()

    def test_no_backend_is_honest(self, env):
        class Dead:
            name = "none"
            def available(self):
                return False
            def synthesize(self, text, out, instruct=None):
                return False
        g = vm.Greeting("hi", env / "cache", Dead(), None, 1.0)
        path, name = g.render()
        assert path is None
        assert name == "none"


def wav_sane(path):
    with wave.open(str(path), "rb") as w:
        return w.getnframes() > 0 and w.getframerate() > 0


class TestCli:
    def test_status_runs_headless(self, env, capsys):
        assert vm.main(["status"]) == 0
        out = capsys.readouterr().out
        assert "inbox" in out
        assert "greeting" in out

    def test_inbox_empty_is_fine(self, env, capsys):
        assert vm.main(["inbox"]) == 0
        assert "empty" in capsys.readouterr().out

    def test_play_missing_number_is_honest(self, env, capsys, tmp_path):
        # seed one message, then ask for a number that does not exist
        fake = tmp_path / "msg_fake.wav"
        vm._write_index("kate", fake, 3.2)
        assert vm.main(["play", "9"]) == 1
        assert "no message" in capsys.readouterr().out
