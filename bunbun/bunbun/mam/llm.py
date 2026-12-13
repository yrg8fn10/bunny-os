"""MAM v2 brain backends: the persistent server brain and the chain.

The rule-based core is never going away (she must answer instantly even when
the model is cold, busy or missing). MAM v2 adds a real on-device model in
front of the rules, driven two ways:

* ``ServerBrain``  — talks to a llama.cpp server on localhost (default
  ``127.0.0.1:8425``). The model stays warm in memory and the prompt cache
  survives turns, so her reply takes a breath instead of half a minute.
  Started by ``bunny-brain.service`` when the bundled model is installed.
* ``LocalBrain``   — the pre28 CLI path (conversation.py); unchanged, and
  still the fallback when no server is running.

Both are wrapped in a ``BrainChain`` that tries server, then CLI, then lets
the rule lines answer. Everything stays localhost; there are no API keys and
no cloud calls, ever. Replies pass through the persona's all-ages sanitizer
in the conversation layer before they are ever spoken, and a malformed or
missing answer loses to the rules.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_SERVER_URL = "http://127.0.0.1:8425"

# One short spoken sentence: hard cap on characters and lines.
_MAX_REPLY_CHARS = 220


def _env_server_off() -> bool:
    """BUNNY_MAM_SERVER=0/off pins her to the rules (+CLI); tests use this."""
    return os.environ.get("BUNNY_MAM_SERVER", "").strip().lower() in ("0", "off", "false", "no")


class ServerBrain:
    """A warm local model behind llama.cpp's OpenAI-compatible server."""

    def __init__(self, url: str = DEFAULT_SERVER_URL, timeout: float = 8.0,
                 max_tokens: int = 96, temp: float = 0.8,
                 probe_every: float = 10.0):
        self.url = (url or DEFAULT_SERVER_URL).rstrip("/")
        self.timeout = float(timeout)
        self.max_tokens = int(max_tokens)
        self.temp = float(temp)
        self.probe_every = float(probe_every)
        self._probe_ok = False
        self._probed_at = 0.0
        self.calls = 0
        self.failures = 0

    # -- health --------------------------------------------------------------
    def probe(self, now: float | None = None) -> bool:
        """Is the local server up? Cached so a chat turn costs one probe."""
        if _env_server_off():
            self._probe_ok = False
            return False
        now = time.monotonic() if now is None else now
        if now - self._probed_at < self.probe_every:
            return self._probe_ok
        self._probed_at = now
        self._probe_ok = False
        try:
            req = urllib.request.Request(self.url + "/health", method="GET")
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                body = resp.read(256).decode("utf-8", "replace")
            self._probe_ok = resp.status == 200 and '"ok"' in body
        except (OSError, urllib.error.URLError, ValueError):
            self._probe_ok = False
        return self._probe_ok

    def available(self) -> bool:
        return self.probe()

    @property
    def mode(self) -> str:
        return "server"

    # -- prompting -----------------------------------------------------------
    def _messages(self, text: str, history: list[dict[str, str]],
                  persona_prompt: str) -> list[dict[str, str]]:
        system = persona_prompt or (
            "You are Bun Bun, a warm, cute, all-ages bunny companion.")
        system += (" Always reply with ONE short friendly spoken sentence "
                   "(under 220 characters). No lists, no notes, no code "
                   "blocks, no roleplay stage directions. You are a family "
                   "companion: keep every subject and word all-ages. "
                   "Never claim to browse the internet; you run fully on "
                   "the device you live in.")
        msgs: list[dict[str, str]] = [{"role": "system", "content": system}]
        for turn in list(history)[-_HISTORY_TURNS:]:
            who = turn.get("who", "player")
            role = "assistant" if who == "bunbun" else "user"
            content = str(turn.get("text", ""))[:_MAX_REPLY_CHARS]
            msgs.append({"role": role, "content": content})
        msgs.append({"role": "user", "content": text[:1000]})
        return msgs

    def _payload(self, text: str, history: list[dict[str, str]],
                 persona_prompt: str) -> bytes:
        body = {
            "messages": self._messages(text, history, persona_prompt),
            "max_tokens": self.max_tokens,
            "temperature": self.temp,
            # Qwen3 ships a thinking mode; a spoken companion needs none.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        return json.dumps(body).encode("utf-8")

    # -- the call ------------------------------------------------------------
    def reply(self, text: str, history: list[dict[str, str]],
              persona_prompt: str = "") -> str | None:
        if not self.available():
            return None
        try:
            req = urllib.request.Request(
                self.url + "/v1/chat/completions", method="POST",
                data=self._payload(text, history, persona_prompt),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read(262144).decode("utf-8", "replace"))
        except (OSError, urllib.error.URLError, ValueError):
            self.failures += 1
            self._probe_ok = False
            return None
        self.calls += 1
        try:
            out = body["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            self.failures += 1
            return None
        return first_spoken_line(out)

    def status(self) -> dict[str, Any]:
        return {"mode": self.mode, "url": self.url,
                "available": self.available(),
                "calls": self.calls, "failures": self.failures}


_HISTORY_TURNS = 8


def first_spoken_line(raw: str) -> str | None:
    """One short spoken line out of whatever the model wrote."""
    if not raw:
        return None
    text = raw.replace("\r", "\n")
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        for _ in range(2):
            # leading *stage directions* then speaker tags, either order
            line = re.sub(r"^\*[^*]+\*\s*", "", line)
            line = re.sub(r"^(Bun ?Bun|Player)\s*:\s*", "", line, flags=re.I)
            line = re.sub(r"^\*[^*]+\*$", "", line).strip()
            if not line:
                break
        if not line:
            continue
        return line[:_MAX_REPLY_CHARS]
    return None


class BrainChain:
    """Server brain, then the CLI brain, then the rules (caller's fallback)."""

    def __init__(self, server: ServerBrain | None = None,
                 cli: Any | None = None):
        self.server = server
        self.cli = cli

    @property
    def mode(self) -> str:
        if self.server is not None and self.server.available():
            return "server"
        if self.cli is not None and self.cli.available():
            return "cli"
        return "rules"

    def available(self) -> bool:
        return self.mode != "rules"

    def reply(self, text: str, history: list[dict[str, str]],
              persona_prompt: str = "") -> str | None:
        if self.server is not None and self.server.available():
            answer = self.server.reply(text, history, persona_prompt)
            if answer:
                return answer
        if self.cli is not None and self.cli.available():
            return self.cli.reply(text, history, persona_prompt)
        return None

    def status(self) -> dict[str, Any]:
        out: dict[str, Any] = {"mode": self.mode, "server": None, "cli": None}
        if self.server is not None:
            out["server"] = self.server.status()
        if self.cli is not None:
            out["cli"] = {"available": self.cli.available(),
                          "calls": getattr(self.cli, "calls", 0),
                          "failures": getattr(self.cli, "failures", 0)}
        return out


def bundled_llama_dir() -> Path | None:
    """Where the payload installs the llama.cpp runtime, if it is there."""
    for cand in ("/usr/local/lib/bunbun/llama", "/opt/bunbun/tools/llama"):
        p = Path(cand)
        if p.is_dir():
            return p
    return None
