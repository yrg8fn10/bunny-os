"""Bun Bun's expression layer (AES phase 2): feel first, then speak.

MAM picks an emotion and an intensity BEFORE composing a line; this module
maps that pick onto the delivery: the instruct style the voice engine uses,
a tempo/pitch post-pass, and the little breaths and pauses that make her
sound alive instead of flat.

Everything is local and cheap: the DSP post-pass is a resample plus an
optional leading pause on a short WAV, pure standard library. The new
instruct styles stay inside the little-kid family Ava approved (Nov 27
2026) and are always backed by the DSP post-pass, so the emotion survives
even if the engine renders an instruct flat.
"""
from __future__ import annotations

from typing import Any

EMOTIONS = ("excited", "proud", "gentle", "worried", "sleepy", "playful")

# The three approved styles stay pinned; the new ones extend the family.
INSTRUCT_DEFAULT = "cheerful playful little kid"
INSTRUCT_SLOW = "gentle sleepy little kid"
INSTRUCT_ENCOURAGING = "encouraging small child"
INSTRUCT_EXCITED = "excited giggly little kid"
INSTRUCT_PROUD = "proud bouncy little kid"
INSTRUCT_PLAYFUL = "curious playful little kid"
INSTRUCT_WORRIED = "soft worried little kid"

# tempo: playback-rate multiplier applied by the DSP post-pass (above 1 is
# a touch faster and higher, below 1 slower and lower; clamped 0.8-1.2).
# breath: seconds of soft silence spoken before the line.
_PROFILES: dict[tuple[str, int], dict[str, Any]] = {
    # excited: bouncy and quick
    ("excited", 1): {"instruct": INSTRUCT_DEFAULT, "tempo": 1.04, "breath": 0.0},
    ("excited", 2): {"instruct": INSTRUCT_EXCITED, "tempo": 1.08, "breath": 0.0},
    ("excited", 3): {"instruct": INSTRUCT_EXCITED, "tempo": 1.12, "breath": 0.0},
    # proud: a warm little swell
    ("proud", 1): {"instruct": INSTRUCT_DEFAULT, "tempo": 1.03, "breath": 0.0},
    ("proud", 2): {"instruct": INSTRUCT_PROUD, "tempo": 1.05, "breath": 0.0},
    ("proud", 3): {"instruct": INSTRUCT_PROUD, "tempo": 1.07, "breath": 0.0},
    # gentle: soft, a hair slow, small breath first
    ("gentle", 1): {"instruct": INSTRUCT_SLOW, "tempo": 0.96, "breath": 0.25},
    ("gentle", 2): {"instruct": INSTRUCT_SLOW, "tempo": 0.93, "breath": 0.30},
    ("gentle", 3): {"instruct": INSTRUCT_SLOW, "tempo": 0.90, "breath": 0.35},
    # worried: careful, a breath before the words
    ("worried", 1): {"instruct": INSTRUCT_WORRIED, "tempo": 0.96, "breath": 0.30},
    ("worried", 2): {"instruct": INSTRUCT_WORRIED, "tempo": 0.93, "breath": 0.35},
    ("worried", 3): {"instruct": INSTRUCT_WORRIED, "tempo": 0.91, "breath": 0.40},
    # sleepy: slow and low, the bedtime voice
    ("sleepy", 1): {"instruct": INSTRUCT_SLOW, "tempo": 0.92, "breath": 0.30},
    ("sleepy", 2): {"instruct": INSTRUCT_SLOW, "tempo": 0.88, "breath": 0.35},
    ("sleepy", 3): {"instruct": INSTRUCT_SLOW, "tempo": 0.85, "breath": 0.40},
    # playful: curious, quick, a little spring in it
    ("playful", 1): {"instruct": INSTRUCT_PLAYFUL, "tempo": 1.03, "breath": 0.0},
    ("playful", 2): {"instruct": INSTRUCT_PLAYFUL, "tempo": 1.05, "breath": 0.0},
    ("playful", 3): {"instruct": INSTRUCT_PLAYFUL, "tempo": 1.06, "breath": 0.0},
}

_NEUTRAL = {"instruct": INSTRUCT_DEFAULT, "tempo": 1.0, "breath": 0.0}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def profile(emotion: str | None, intensity: int | None = 1) -> dict[str, Any]:
    """The delivery profile for an emotion at an intensity (1-3)."""
    if not emotion:
        return dict(_NEUTRAL)
    try:
        level = max(1, min(3, int(intensity or 1)))
    except (TypeError, ValueError):
        level = 1
    found = _PROFILES.get((str(emotion).lower(), level))
    if found is None:
        return dict(_NEUTRAL)
    shaped = dict(found)
    shaped["tempo"] = _clamp(float(shaped["tempo"]), 0.8, 1.2)
    shaped["breath"] = max(0.0, float(shaped["breath"]))
    return shaped


# MAM event kinds -> (emotion, intensity). The late-night bias in
# pick_emotion softens anything that is not a celebration.
_KIND_EMOTION = {
    "greeting": ("playful", 2),
    "encourage": ("excited", 2),
    "victory": ("excited", 3),
    "celebrate": ("proud", 2),
    "proud": ("proud", 2),
    "frustration": ("worried", 2),
    "calm_help": ("gentle", 2),
    "break": ("gentle", 2),
    "gentle_ask": ("playful", 1),
    "stuck": ("playful", 1),
    "hint": ("playful", 1),
    "wind_down": ("sleepy", 2),
    "bedtime": ("sleepy", 3),
    "comfort": ("gentle", 2),
    "error": ("playful", 1),
    "coop_invite": ("excited", 2),
}


def pick_emotion(kind: str, hour: int | None = None) -> tuple[str, int]:
    """Which feeling goes with this line, and how strong.

    `hour` is the player's local hour; past 11 PM and before 5 AM she
    keeps her energy down without ever dropping a celebration.
    """
    emotion, intensity = _KIND_EMOTION.get(str(kind or "").lower(), ("", 1))
    if hour is not None and (hour >= 23 or hour < 5):
        if kind in {"victory", "celebrate", "proud"}:
            intensity = max(1, intensity - 1)
        elif kind in {"wind_down", "bedtime"}:
            pass
        else:
            intensity = max(1, intensity - 1)
            if emotion in {"excited", "playful"}:
                emotion, intensity = "gentle", 1
    return emotion, int(intensity)
