"""The feeling detector (AES phase 2, detector v1): rules only, local only.

Reads what the session already knows (deaths, restarts, input patterns,
menu time, what the player just said) and returns a verdict with a
confidence and the reasons behind it. It never reads the screen, never
takes a screenshot, never records audio: mic prosody stays behind the
mic-on gate and lives in memory only, never stored.

Low confidence means a gentle ask, not a lecture. High frustration means
calmer prosody, the smallest hint first, and never the same hint twice.
"""
from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Iterable

# Giving-up language: the words that usually mean the wall, not the mood.
GIVE_UP_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bi (?:can'?t|cannot)\b",
        r"\bwhy won'?t\b",
        r"\bagain\b[?!.]*",
        r"\bthis is impossible\b",
        r"\bi give up\b",
        r"\bi quit\b",
        r"\bstupid (?:game|boss|level)\b",
        r"\bnot fair\b",
        r"\bthis game hates me\b",
    )
)

# Joking language: the words that mean they're actually fine.
JOKING_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\blol\b", r"\blmao\b", r"\bhaha+\b", r"\bhehe+\b", r"\bgg\b",
        r"\bnice\b", r"\beasy\b", r"\byay\b", r"\bwow\b",
    )
)

# How long the player's own words stay in evidence.
UTTERANCE_WINDOW_SECONDS = 120.0
# How often one verdict may repeat before it needs fresh signals.
VERDICT_COOLDOWN_SECONDS = 180.0


@dataclass
class FeelVerdict:
    state: str                 # frustrated|confused|bored|tired|proud|none
    confidence: float          # 0.0 - 0.95
    why: list[str] = field(default_factory=list)

    @property
    def mode(self) -> str:
        """How Bun Bun should respond, in one word."""
        if self.state == "frustrated":
            return "calm_help" if self.confidence >= 0.6 else (
                "gentle_ask" if self.confidence >= 0.25 else "none")
        if self.state == "confused":
            # Menus and stuck spots: a soft ask is worth it earlier than
            # a full comfort moment.
            return "gentle_ask" if self.confidence >= 0.3 else "none"
        if self.state == "proud":
            return "celebrate" if self.confidence >= 0.5 else "none"
        if self.state == "tired":
            return "wind_down" if self.confidence >= 0.5 else "none"
        if self.state == "bored":
            # Quiet: she does not chatter at someone resting. But a
            # longer quiet stretch deserves one gentle check-in.
            return "gentle_ask" if self.confidence >= 0.25 else "quiet"
        return "none"

    def to_dict(self) -> dict[str, Any]:
        return {"state": self.state, "confidence": round(self.confidence, 2),
                "why": list(self.why), "mode": self.mode}


class FeelDetector:
    """Rule-based reading of how the session is going. Never a net call."""

    def __init__(self, clock: Any = time.monotonic,
                 hour_provider: Any = None):
        self.clock = clock
        # Real wall-clock hour by default; the engine's tick reads it
        # from the provider, so scenes in tests can pin their own hour.
        self.hour_provider = hour_provider or (
            lambda: time.localtime().tm_hour)
        self._utterances: deque[tuple[float, str]] = deque(maxlen=32)
        self._deaths: deque[float] = deque(maxlen=64)
        self._last_death_count: int = 0
        self._last_hint_text: str = ""
        self._proud_until: float = 0.0
        self._last_verdict: tuple[float, str] = (0.0, "none")

    # -- inputs -------------------------------------------------------------
    def observe_player_text(self, text: str, now: float | None = None) -> dict[str, Any]:
        """Classify one player utterance into feeling signals."""
        now = self.clock() if now is None else now
        clean = (text or "").strip()
        signals: dict[str, Any] = {"give_up": False, "joking": False}
        if clean:
            signals["give_up"] = any(p.search(clean) for p in GIVE_UP_PATTERNS)
            signals["joking"] = any(p.search(clean) for p in JOKING_PATTERNS)
            self._utterances.append((now, clean))
        return signals

    def observe_state(self, state: Any, now: float | None = None) -> None:
        """Fold the current game state into the feeling evidence."""
        now = self.clock() if now is None else now
        deaths = int(getattr(state, "deaths_recent", 0) or 0)
        if deaths > self._last_death_count:
            for _ in range(deaths - self._last_death_count):
                self._deaths.append(now)
        self._last_death_count = deaths
        if getattr(state, "mood", "") == "victory":
            self._proud_until = now + 60.0

    def mark_hint(self, text: str) -> None:
        self._last_hint_text = text or ""

    def last_hint_text(self) -> str:
        return self._last_hint_text

    # -- the verdict ---------------------------------------------------------
    def verdict(self, state: Any = None, now: float | None = None,
                hour: int | None = None, refresh: bool = True) -> FeelVerdict:
        if hour is None:
            hour = self.hour_provider()
        now = self.clock() if now is None else now
        weights: dict[str, float] = {
            "frustrated": 0.0, "confused": 0.0, "bored": 0.0,
            "tired": 0.0, "proud": 0.0,
        }
        why: list[str] = []

        recent = [(ts, text) for ts, text in self._utterances
                  if now - ts <= UTTERANCE_WINDOW_SECONDS]
        gave_up = [t for _, t in recent if any(p.search(t) for p in GIVE_UP_PATTERNS)]
        joking = [t for _, t in recent if any(p.search(t) for p in JOKING_PATTERNS)]

        deaths = len([ts for ts in self._deaths if now - ts <= 300.0])
        if deaths >= 3:
            weights["frustrated"] += 0.35
            why.append(f"{deaths} deaths in the last few minutes")
        if deaths >= 5:
            weights["frustrated"] += 0.10
        if gave_up:
            weights["frustrated"] += 0.30
            why.append("gave-up words")
        if joking:
            weights["frustrated"] -= 0.30
            why.append("joking words")

        if state is not None:
            stuck = int(getattr(state, "stuck_seconds", 0) or 0)
            if stuck >= 90:
                weights["confused"] += 0.30
                why.append(f"stuck {stuck}s")
            menu = int(getattr(state, "menu_focus_seconds", 0) or 0)
            if menu >= 60:
                weights["confused"] += 0.30
                why.append(f"{menu}s in menus")
            idle = float(getattr(state, "input_idle_seconds", 0) or 0)
            if idle >= 45:
                weights["bored"] += 0.20
                why.append(f"no input for {int(idle)}s")
            if getattr(state, "button_mash", False):
                weights["frustrated"] += 0.15
                why.append("button mashing")
            elapsed = int(getattr(state, "elapsed_seconds", 0) or 0)
            if elapsed >= 7200:
                weights["tired"] += 0.15
                why.append("long session")

        if hour is not None and (hour >= 23 or hour < 5):
            weights["tired"] += 0.25
            why.append("late at night")
            idle = float(getattr(state, "input_idle_seconds", 0) or 0) if state else 0
            if idle >= 30:
                weights["tired"] += 0.15

        if now < self._proud_until:
            weights["proud"] += 0.60
            why.append("just won something")

        best_state = max(weights, key=lambda key: weights[key])
        best = max(0.0, weights[best_state])
        if joking and best_state == "frustrated" and best < 0.5:
            best = 0.0  # the jokes win: they're fine
        if best <= 0.15:
            state_name = "none"
            confidence = round(best, 2)
        else:
            state_name = best_state
            confidence = round(min(0.95, best / 0.8), 2)
        verdict = FeelVerdict(state_name, confidence, why)
        if not refresh:
            # A read-only peek (status displays) books no cooldown.
            return verdict
        # One verdict may not repeat on stale evidence.
        if (verdict.mode != "none"
                and now - self._last_verdict[0] < VERDICT_COOLDOWN_SECONDS
                and self._last_verdict[1] == verdict.mode
                and not self._fresh_signal(verdict, recent, deaths)):
            verdict.state, verdict.confidence = "none", 0.0
            verdict.why = ["no fresh signals"]
        else:
            self._last_verdict = (now, verdict.mode)
        return verdict

    def _fresh_signal(self, verdict: FeelVerdict, recent: list, deaths: int) -> bool:
        """Was there anything new since the last similar verdict?"""
        for _, text in recent[-2:]:
            if any(p.search(text) for p in GIVE_UP_PATTERNS):
                return True
        return deaths >= 3
