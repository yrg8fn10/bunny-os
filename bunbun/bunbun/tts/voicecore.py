"""Bun Bun's official voice core: her approved lines, her hum, her greeting.

The lines here are the APPROVED takes only (Ava's judgment gate, every batch).
The registry maps life events to takes; playback picks a take at random so she
never feels like a soundboard. The idle hum loops while she waits, and the
caught-hum reaction plays when someone opens her up mid-hum. The greeting is
NOT banked: it is spoken fresh with the machine's username, learned at first
boot, so "Welcome back, Ava" is always hers and always current.
"""
from __future__ import annotations

import json
import logging
import random
from pathlib import Path
from typing import Any

LOG = logging.getLogger("bunbun.tts.voicecore")

EVENTS: tuple[str, ...] = (
    "morning", "low_power", "task_done", "curious", "dozy",
    "excited", "surprised", "comfort", "playtime", "snack",
)

BANK_FILENAME = "official_manifest.json"


def find_official_bank(extra: Path | None = None) -> Path | None:
    """The packaged official bank, or an override directory if one is set."""
    candidates = [
        Path("/usr/local/share/bunbun/voices/official"),
        Path("/usr/share/bunbun/voices/official"),
        Path("/opt/bunbun/voices/official"),
    ]
    if extra:
        candidates.insert(0, Path(extra))
    local = Path(__file__).resolve().parents[2] / "assets" / "voice-bank" / "official"
    candidates.append(local)
    for candidate in candidates:
        if (candidate / BANK_FILENAME).is_file():
            return candidate
    return None


def greeting_text(username: str) -> str:
    """The first-boot username is the greeting's name, never a fixed one."""
    name = (username or "").strip()
    if not name:
        return "Welcome back! I missed you so much!"
    return f"Welcome back, {name}!"


class OfficialVoiceBank:
    """Manifest-backed approved takes with a random pick per play."""

    def __init__(self, directory: Path | None = None,
                 rng: random.Random | None = None):
        self.directory = Path(directory) if directory else find_official_bank()
        self.rng = rng or random.Random()
        self._data: dict[str, Any] | None = None

    @property
    def data(self) -> dict[str, Any]:
        if self._data is None:
            if self.directory is None:
                self._data = {}
            else:
                try:
                    self._data = json.loads(
                        (self.directory / BANK_FILENAME).read_text("utf-8"))
                except (OSError, ValueError) as exc:
                    LOG.warning("official voice manifest unreadable: %s", exc)
                    self._data = {}
        return self._data

    def available(self) -> bool:
        return bool(self.data.get("events"))

    def lines(self, event: str) -> list[Path]:
        entry = (self.data.get("events") or {}).get(event) or {}
        takes = entry.get("takes") or []
        out = []
        for rel in takes:
            path = self.directory / str(rel) if self.directory else None
            if path is not None and path.is_file():
                out.append(path)
        return out

    def take(self, event: str) -> Path | None:
        takes = self.lines(event)
        if not takes:
            LOG.warning("no approved take for event %r", event)
            return None
        return self.rng.choice(takes)

    def text(self, event: str) -> str:
        entry = (self.data.get("events") or {}).get(event) or {}
        return str(entry.get("text") or "")

    def hum_idle(self) -> Path | None:
        rel = (self.data.get("hum") or {}).get("idle_loop")
        path = self.directory / str(rel) if self.directory and rel else None
        return path if path is not None and path.is_file() else None

    def hum_caught(self) -> Path | None:
        rel = (self.data.get("hum") or {}).get("caught")
        path = self.directory / str(rel) if self.directory and rel else None
        return path if path is not None and path.is_file() else None


class VoiceCore:
    """Facade: approved takes for life events, hum states, fresh greeting."""

    def __init__(self, pipeline, bank: OfficialVoiceBank | None = None):
        self.pipeline = pipeline
        self.bank = bank or OfficialVoiceBank()

    def play_event(self, event: str, priority: int = 60) -> bool:
        """Play an approved take for a life event. Returns True when played."""
        if event not in EVENTS:
            LOG.warning("unknown voice event %r", event)
            return False
        take = self.bank.take(event)
        if take is None:
            return False
        try:
            self.pipeline.play_wav(take, priority=priority)
            return True
        except Exception:
            LOG.exception("voice event %r playback failed", event)
            return False

    def greet(self, username: str, priority: int = 70) -> None:
        """Speak the fresh greeting with the machine's own username."""
        self.pipeline.say(greeting_text(username), priority=priority,
                          emotion="happy")

    def start_hum(self) -> Path | None:
        """The idle hum: she hums while she waits. Returns the loop file."""
        return self.bank.hum_idle()

    def caught_hum(self) -> Path | None:
        """She was humming and someone caught her: the caught-mid-note take."""
        return self.bank.hum_caught()
