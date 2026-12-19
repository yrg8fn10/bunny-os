"""TTS orchestration: sanitise -> synthesise -> duck -> play.

One worker thread and a small bounded queue keep Bun Bun from ever flooding
the audio device, even if a game spams events.  Speaking is cancellable: a new
high-priority line (or the player pressing the overlay) clears the queue.
"""
from __future__ import annotations

import inspect
import logging
import os
import queue
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .. import express
from .backends import Backend, NullBackend, detect
from .clips import ClipBank
from . import dsp

LOG = logging.getLogger("bunbun.tts")

PLAYERS = (
    ("pw-play", ["--volume"]),
    ("paplay", []),
    ("aplay", ["-q"]),
)


@dataclass(order=True)
class Utterance:
    priority: int
    seq: int
    text: str
    emotion: str = ""
    intensity: int = 0


class TTSPipeline:
    def __init__(self, config, backend: Backend | None = None,
                 on_spoken: Callable | None = None,
                 voice_params: Callable[[], dict[str, float]] | None = None,
                 mode_style: Callable[[], str | None] | None = None,
                 max_queue: int = 8, clips: ClipBank | None = None,
                 rng: random.Random | None = None):
        self.config = config
        self.backend = backend or detect(config)
        # Kid register: the approved pitch-up post-pass (SERENA + ~18%,
        # Ava Dec 14 2026). config.voice_pitch=1.0 turns it off.
        try:
            self.pitch = max(0.5, min(1.5, float(getattr(config, "voice_pitch", 1.18))))
        except (TypeError, ValueError):
            self.pitch = 1.18
        self.on_spoken = on_spoken
        # Per-mode voice style provider (kid / adult / bedtime); the session
        # wires it, the backend turns it into an instruct string.
        self.mode_style = mode_style
        # on_spoken gained a meta dict (emotion, intensity, clip key) in
        # pre22; legacy single-argument callbacks keep working.
        self._meta_spoken = False
        if on_spoken is not None:
            try:
                self._meta_spoken = len(
                    inspect.signature(on_spoken).parameters) >= 2
            except (TypeError, ValueError):
                self._meta_spoken = False
        self.clips = clips if clips is not None else ClipBank(rng=rng)
        self.rng = rng or random.Random()
        self.voice_params = voice_params
        self.queue: queue.Queue[Utterance] = queue.Queue(maxsize=max_queue)
        self._seq = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._current: subprocess.Popen[bytes] | None = None
        self._thread: threading.Thread | None = None
        self._last_text = ""
        self._last_at = 0.0
        self._last_hiccup = 0.0
        self.runtime_dir = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "bunbun"
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.stats = {"queued": 0, "spoken": 0, "dropped": 0, "failed": 0}

    # -- public ------------------------------------------------------------
    @property
    def available(self) -> bool:
        return not isinstance(self.backend, NullBackend) and self.backend.available()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._worker, name="bunbun-tts", daemon=True)
        self._thread.start()

    def say(self, text: str, priority: int = 50, emotion: str | None = None,
            intensity: int | None = None) -> bool:
        text = (text or "").strip()
        if not text or not self.available:
            return False
        now = time.monotonic()
        if text == self._last_text and now - self._last_at < 5:
            return False
        with self._lock:
            self._seq += 1
            item = Utterance(priority=-int(priority), seq=self._seq, text=text,
                             emotion=str(emotion or ""),
                             intensity=int(intensity or 0))
        try:
            self.queue.put_nowait(item)
        except queue.Full:
            # Drop the oldest low-priority item, not the newest emergency.
            try:
                self.queue.get_nowait()
                self.queue.put_nowait(item)
                self.stats["dropped"] += 1
            except queue.Empty:
                self.stats["dropped"] += 1
                return False
        self.stats["queued"] += 1
        self._last_text, self._last_at = text, now
        if not self._thread or not self._thread.is_alive():
            self.start()
        return True

    def interrupt(self) -> None:
        """Barge-in: silence current audio and flush pending lines."""
        while not self.queue.empty():
            try:
                self.queue.get_nowait()
            except queue.Empty:
                break
        proc = self._current
        if proc and proc.poll() is None:
            proc.terminate()

    def close(self) -> None:
        self._stop.set()
        self.interrupt()
        if self._thread:
            self._thread.join(timeout=3)
        self._cleanup()

    # -- worker ------------------------------------------------------------
    def _worker(self) -> None:
        while not self._stop.is_set():
            try:
                item = self.queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if self._stop.is_set():
                break
            try:
                self._speak_now(item)
            except Exception:
                LOG.exception("utterance failed")
                self.stats["failed"] += 1

    def _speak_now(self, item: Utterance) -> None:
        text = self._clean_for_speech(item.text)
        if not text:
            return
        # Tier-0: the little sounds she already knows play instantly, no
        # synthesis on the critical path. Every play is jittered.
        if self.clips is not None and self.clips.available():
            key = self.clips.match(text)
            if key and self._play_clip(key):
                self.stats["clips"] = self.stats.get("clips", 0) + 1
                self._announce(text, item, clip=key)
                return
        with tempfile.NamedTemporaryFile(dir=self.runtime_dir, suffix=".wav", delete=False) as fh:
            wav = Path(fh.name)
        raw = wav
        profile = express.profile(item.emotion, item.intensity) if item.emotion else None
        instruct = profile["instruct"] if profile else None
        if ((profile and (abs(profile["tempo"] - 1.0) > 1e-3
                          or profile["breath"] > 0.0))
                or abs(self.pitch - 1.0) > 1e-3):
            with tempfile.NamedTemporaryFile(dir=self.runtime_dir, suffix=".wav", delete=False) as fh:
                raw = Path(fh.name)
        params = {}
        if self.voice_params:
            try:
                params = dict(self.voice_params() or {})
            except Exception:
                LOG.debug("voice params unavailable", exc_info=True)
        if self.mode_style:
            try:
                style = self.mode_style()
                if style:
                    params["style"] = style
            except Exception:
                LOG.debug("voice mode style unavailable", exc_info=True)
        set_params = getattr(self.backend, "set_params", None)
        if callable(set_params):
            set_params(**params)
        try:
            if not self.backend.synthesize(text, raw, instruct=instruct):
                # She hiccuped on the line: own it cutely, then try once
                # more instead of covering the stumble up.
                self._hiccup()
                if not self.backend.synthesize(text, raw, instruct=instruct):
                    self.stats["failed"] += 1
                    return
            if raw != wav:
                shaped = dsp.shape(raw, wav,
                                   tempo=profile["tempo"] if profile else 1.0,
                                   breath=profile["breath"] if profile else 0.0,
                                   pitch=self.pitch)
                if not shaped:
                    LOG.debug("dsp post-pass skipped; playing the raw take")
            self._play(wav)
            self.stats["spoken"] += 1
            self._announce(text, item)
        finally:
            wav.unlink(missing_ok=True)
            if raw != wav:
                raw.unlink(missing_ok=True)

    def _play_clip(self, key: str) -> bool:
        """Play one tier-0 clip, jittered so no two plays are identical."""
        picked = self.clips.pick(key)
        if not picked:
            return False
        source, jitter = picked
        with tempfile.NamedTemporaryFile(dir=self.runtime_dir, suffix=".wav", delete=False) as fh:
            wav = Path(fh.name)
        try:
            if not dsp.shape(source, wav, tempo=jitter, pitch=self.pitch):
                return False
            self._play(wav)
            return True
        finally:
            wav.unlink(missing_ok=True)

    def _hiccup(self) -> None:
        """She stumbled mid-line: play the hiccup reaction, rate-limited.

        A stumble inside the rate-limit window stays silent, so a broken
        engine can never hiccup-loop at the player.
        """
        now = time.monotonic()
        if now - self._last_hiccup < 90.0:
            return
        self._last_hiccup = now
        if self.clips is not None and self.clips.available():
            if self._play_clip("hiccup"):
                self.stats["hiccups"] = self.stats.get("hiccups", 0) + 1

    def play_wav(self, wav: Path, priority: int = 50) -> None:
        """Play an approved voice-bank take directly: no synthesis, interruptible."""
        self.interrupt()
        self._play(Path(wav))

    def _announce(self, text: str, item: Utterance, clip: str | None = None) -> None:
        if not self.on_spoken:
            return
        meta: dict = {}
        if item.emotion:
            meta["emotion"] = item.emotion
            meta["intensity"] = item.intensity
        if clip:
            meta["clip"] = clip
        try:
            if self._meta_spoken:
                self.on_spoken(text, meta)
            else:
                self.on_spoken(text)
        except Exception:
            LOG.debug("on_spoken callback failed", exc_info=True)

    def _play(self, wav: Path) -> None:
        volume = float(getattr(self.config, "extra", {}).get("volume", 0.85) or 0.85)
        for binary, extra in PLAYERS:
            if not shutil.which(binary):
                continue
            argv = [binary, *extra]
            if binary == "pw-play":
                argv.append(f"--volume={max(0.0, min(volume, 1.0)):.2f}")
            argv.append(str(wav))
            try:
                proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
                self._current = proc
                proc.wait(timeout=60)
                self._current = None
                if proc.returncode == 0:
                    return
            except (OSError, subprocess.SubprocessError) as exc:
                LOG.warning("playback with %s failed: %s", binary, exc)
        LOG.debug("no working audio player found")

    @staticmethod
    def _clean_for_speech(text: str) -> str:
        # TTS engines read "~" as "tilde" in some locales.
        text = re.sub(r"~", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text[:400]

    def _cleanup(self) -> None:
        for leftover in self.runtime_dir.glob("*.wav"):
            try:
                leftover.unlink()
            except OSError:
                pass
