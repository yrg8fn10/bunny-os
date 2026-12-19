"""Bun Bun's tier-0 reaction bank: the little sounds, instant.

Short pre-rendered clips (laughs, gasps, "hm?", "ooh!") played directly,
no synthesis on the critical path. The bank ships baked by the official
Qwen3-TTS engine (Serena preset), and a Deck without the bank bakes its
own in the background on first boot, so the placeholders are still her
voice. Every playback is jittered (a random variant plus a small tempo
wobble) so she never says the same little sound the same way twice.
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import shutil
import struct
import subprocess
import unicodedata
from pathlib import Path
from typing import Any, Callable

LOG = logging.getLogger("bunbun.tts.clips")

# The little sounds and their placeholder lines. Keys are stable; Ava can
# re-record any of these one day and the manifest keeps working.
TIER0_LINES: dict[str, list[str]] = {
    "uh_oh": ["Uh oh!", "Uh oh..."],
    "almost": ["You almost had it!", "Ooh, so close!"],
    "ooh": ["Ooh!", "Ooh ooh!"],
    "hmm": ["Hm?", "Hm hm?"],
    "gasp": ["Huh!", "Ah!"],
    "giggle": ["Hee hee!", "Tee hee hee!"],
    "yes": ["Yes!", "Yay!"],
    "aww": ["Aww...", "Aww, it's okay."],
    "wow": ["Wow!", "Wowie!"],
    "nice": ["Nice one!", "Ooh, nice!"],
    "hum": ["Hm hm hm~", "Hmm hmm..."],
    "okay": ["Okay!", "Okay okay!"],
    "hiccup": ["Hic! 'Scuse me, that one snuck up on me.",
               "Hic! Oh, hehe, excuse me, that one snuck up on me."],
}

# Bank manifest version. v2 adds the hiccup reaction; a bank baked at v1
# tops up in the background instead of re-baking everything.
BANK_VERSION = 2

BANK_FILENAMES = ("manifest.json",)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = re.sub(r"[^a-z0-9']+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def find_bank(extra: Path | None = None) -> Path | None:
    """The packaged tier-0 bank, or the user data dir after a local bake."""
    candidates = [
        Path("/usr/local/share/bunbun/voices/tier0"),
        Path("/usr/share/bunbun/voices/tier0"),
        Path("/opt/bunbun/voices/tier0"),
    ]
    if extra:
        candidates.insert(0, Path(extra))
    local = Path(__file__).resolve().parents[2] / "assets" / "tier0-clips"
    candidates.append(local)
    for candidate in candidates:
        if (candidate / "manifest.json").is_file():
            return candidate
    return None


class ClipBank:
    """Manifest-backed instant clips with per-play jitter."""

    def __init__(self, directory: Path | None = None,
                 rng: random.Random | None = None):
        self.directory = Path(directory) if directory else find_bank()
        self.rng = rng or random.Random()
        self._entries: dict[str, dict[str, Any]] = {}
        self._mtime: float = -1.0

    def refresh(self) -> bool:
        if not self.directory:
            return False
        manifest = self.directory / "manifest.json"
        if not manifest.is_file():
            return False
        mtime = manifest.stat().st_mtime
        if mtime == self._mtime and self._entries:
            return True
        try:
            data = json.loads(manifest.read_text("utf-8"))
        except (OSError, ValueError) as exc:
            LOG.warning("tier-0 bank manifest unreadable: %s", exc)
            return False
        entries: dict[str, dict[str, Any]] = {}
        for key, entry in (data.get("clips") or {}).items():
            if not isinstance(entry, dict):
                continue
            files = [self.directory / rel for rel in entry.get("files", [])
                     if (self.directory / rel).is_file()]
            if files:
                entries[str(key)] = {"text": str(entry.get("text", "")),
                                     "files": files}
        self._entries = entries
        self._mtime = mtime
        return bool(entries)

    def available(self) -> bool:
        return bool(self.refresh())

    def match(self, text: str) -> str | None:
        """The bank key for an exactly-known little sound, else None."""
        if not self.refresh():
            return None
        norm = normalize(text or "")
        if not norm:
            return None
        for key, entry in self._entries.items():
            if normalize(entry.get("text", "")) == norm:
                return key
            if normalize(str(key).replace("_", " ")) == norm:
                return key
        return None

    def pick(self, key: str) -> tuple[Path, float] | None:
        """A random variant plus its playback jitter (tempo multiplier)."""
        if not self.refresh():
            return None
        entry = self._entries.get(key)
        if not entry:
            return None
        path = self.rng.choice(entry["files"])
        jitter = 1.0 + self.rng.uniform(-0.06, 0.06)
        return path, jitter


def _split_wav_stream(data: bytes) -> list[bytes]:
    """Split a --stream-by-line stdout stream into single WAV files.

    The engine streams one WAV per line with PLACEHOLDER sizes (the
    length is unknown while it streams), so chunk boundaries are the
    next RIFF marker and each emitted file gets its real sizes written
    back into the header.
    """
    starts = [i for i in range(len(data) - 4) if data[i:i + 4] == b"RIFF"]
    chunks: list[bytes] = []
    for n, start in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(data)
        chunk = bytearray(data[start:end])
        if len(chunk) < 44 or bytes(chunk[8:12]) != b"WAVE":
            continue
        total = len(chunk) - 8
        struct.pack_into("<I", chunk, 4, total)
        # PCM: find the data chunk in the first 44 bytes and fix its size.
        data_at = chunk.find(b"data", 12, 44)
        if data_at >= 0:
            struct.pack_into("<I", chunk, data_at + 4, len(chunk) - data_at - 8)
        chunks.append(bytes(chunk))
    return chunks


def bake_bank(engine_cmd: list[str], out_dir: Path,
              instruct: str, lines: dict[str, list[str]] | None = None,
              speaker: str = "serena", lang: str = "English",
              max_new: int = 150, codec_chunk: float = 4.0,
              timeout: float = 1800.0) -> int:
    """Bake the tier-0 bank with the bundled Qwen3-TTS engine.

    One engine load synthesises every placeholder line (`--stream-by-line`
    streams one WAV per input line on stdout); the stream is split back
    into clip files and a manifest. Returns the number of clips written.
    """
    lines = lines or TIER0_LINES
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    order: list[tuple[str, str]] = []
    for key, variants in lines.items():
        for n, text in enumerate(variants):
            order.append((key, text))
    if not order:
        return 0
    cmd = [*engine_cmd, "--speaker", speaker, "--lang", lang,
           "--instruct", instruct, "--max-new", str(max_new),
           "--codec-chunk-dur", str(codec_chunk), "--stream-by-line", "-o", "-"]
    LOG.info("baking %d tier-0 clips with %s", len(order), engine_cmd[-1])
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL)
    try:
        payload = ("\n".join(text for _, text in order) + "\n").encode("utf-8")
        stdout, _ = proc.communicate(payload, timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        LOG.warning("tier-0 bake timed out")
        return 0
    if proc.returncode != 0 or not stdout:
        LOG.warning("tier-0 bake failed (rc=%s)", proc.returncode)
        return 0
    chunks = _split_wav_stream(stdout)
    if len(chunks) != len(order):
        LOG.warning("tier-0 bake produced %d chunks for %d lines",
                    len(chunks), len(order))
    written = 0
    files_by_key: dict[str, list[str]] = {}
    for (key, text), chunk in zip(order, chunks):
        rel = f"clips/{key}_{written:03d}.wav"
        path = out_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(chunk)
        if path.stat().st_size > 44:
            files_by_key.setdefault(key, []).append(rel)
            written += 1
    manifest = {
        "version": 1,
        "instruct": instruct,
        "clips": {key: {"text": next(t for k, t in order if k == key),
                        "files": rels}
                  for key, rels in files_by_key.items()},
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True), "utf-8")
    LOG.info("tier-0 bank baked: %d clips -> %s", written, out_dir)
    return written


def bake_if_missing(config: Any, log: Callable[[str], None] | None = None) -> bool:
    """Background first-boot bake for a Deck that shipped without the bank."""
    say = log or (lambda message: LOG.info(message))
    if find_bank(getattr(config, "data_dir", None)):
        return False
    from .backends import QwenTTSBackend  # local import: no cycle at load
    from .. import express
    backend = QwenTTSBackend()
    if not backend.available():
        say("tier-0 bake skipped: official voice engine unavailable")
        return False
    binary = backend._find_binary()
    if not binary:
        return False
    target = Path(config.data_dir).expanduser() / "tier0-clips"
    lock = target.parent / ".tier0-baking"
    if lock.exists():
        return False
    try:
        lock.write_text("baking")
        count = bake_bank(
            [binary, "--model", str(backend.model), "--codec", str(backend.codec)],
            target, instruct=express.INSTRUCT_DEFAULT)
        say(f"tier-0 bank baked locally: {count} clips")
        return count > 0
    except Exception as exc:  # noqa: BLE001 - a failed bake is never fatal
        say(f"tier-0 bake failed: {exc}")
        return False
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def top_up_bank(config: Any, log: Callable[[str], None] | None = None) -> bool:
    """Bake any clip keys an existing bank lacks, merging into its manifest.

    Older banks (manifest version 1) predate the hiccup reaction; this
    tops them up in the background instead of re-baking everything.
    Returns True when new clips landed.
    """
    say = log or (lambda message: LOG.info(message))
    bank = find_bank(getattr(config, "data_dir", None))
    if not bank:
        return False
    manifest_path = bank / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text("utf-8"))
    except (OSError, ValueError):
        return False
    if int(manifest.get("version", 1)) >= BANK_VERSION:
        return False
    have = set(manifest.get("clips") or {})
    missing = {key: lines for key, lines in TIER0_LINES.items()
               if key not in have}
    if not missing:
        manifest["version"] = BANK_VERSION
        manifest_path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True), "utf-8")
        return False
    from .backends import QwenTTSBackend  # local import: no cycle at load
    backend = QwenTTSBackend()
    if not backend.available():
        say("tier-0 top-up skipped: official voice engine unavailable")
        return False
    binary = backend._find_binary()
    if not binary:
        return False
    instruct = str(manifest.get("instruct") or "")
    if not instruct:
        from .. import express
        instruct = express.INSTRUCT_DEFAULT
    old_clips = dict(manifest.get("clips") or {})
    try:
        if not bake_bank(
                [binary, "--model", str(backend.model),
                 "--codec", str(backend.codec)],
                bank, instruct=instruct, lines=missing):
            return False
        fresh = json.loads(manifest_path.read_text("utf-8"))
        merged = dict(old_clips)
        merged.update(fresh.get("clips") or {})
        manifest["instruct"] = instruct
        manifest["version"] = BANK_VERSION
        manifest["clips"] = merged
        manifest_path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True), "utf-8")
        added = sum(len(v.get("files", []))
                    for v in (fresh.get("clips") or {}).values())
        say(f"tier-0 bank topped up: {added} new clips")
        return True
    except Exception as exc:  # noqa: BLE001 - a failed top-up is never fatal
        say(f"tier-0 top-up failed: {exc}")
        return False


def ensure_bank(config: Any, log: Callable[[str], None] | None = None) -> bool:
    """Bake the tier-0 bank when missing, top it up when it is old."""
    say = log or (lambda message: LOG.info(message))
    if find_bank(getattr(config, "data_dir", None)):
        return top_up_bank(config, log=say)
    return bake_if_missing(config, log=say)
