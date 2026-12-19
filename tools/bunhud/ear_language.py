#!/usr/bin/env python3
"""Bun Bun's ear language: her ears speak her mood (spec v1, Dec 18 2026).

The ear-language spec lives in Ava's Drive ("Bun Bun ear language +
emotion animation spec (v1)"). This module is its bunhud half: a mood
meter feeds pose targets, a damped spring adds the follow-through, and
an idle layer keeps her alive under every mood.

The overlay draws a 2D sprite, so ear poses are expressed the way the
sprite can carry them: a body tilt stands in for the ear pose, a sink
for droop, a squash-overshoot for boing. When her 3D avatar lands in
the taskbar, the same mood meter and spring drive her real ear bones
(ear_L / ear_R); nothing here is baked, everything is live targets.
"""
from __future__ import annotations

import math
import random

# Cute display names are Ava's pick (Dec 18, 8:02 PM ET); the SCIENTIFIC
# keys stay the rig-code names so the 3D stage can adopt them as-is.
MOODS = {
    "happy":       {"cute": "hop",        "rotate": 0.0,  "dy": -4.0, "squash": 1.03},
    "sad":         {"cute": "droop",      "rotate": -4.0, "dy": 6.0,  "squash": 0.98},
    "curious":     {"cute": "dish",       "rotate": 6.0,  "dy": 0.0,  "squash": 1.0},
    "thinking":    {"cute": "ponder",     "rotate": -3.0, "dy": 1.0,  "squash": 0.99},
    "embarrassed": {"cute": "shy",        "rotate": -7.0, "dy": 3.0,  "squash": 0.97},
    "startled":    {"cute": "boing",      "rotate": 0.0,  "dy": -10.0, "squash": 1.08},
    "mad":         {"cute": "grumpy pin", "rotate": 0.0,  "dy": 2.0,  "squash": 0.96},
    "calm":        {"cute": "sit",        "rotate": 0.0,  "dy": 0.0,  "squash": 1.0},
}

# How the companion brain's emotion words land on the meter.
EMOTION_TO_MOOD = {
    "excited": "happy", "proud": "happy", "playful": "happy", "happy": "happy",
    "sad": "sad", "disappointed": "sad", "lonely": "sad", "down": "sad",
    "curious": "curious", "interested": "curious",
    "thinking": "thinking", "thoughtful": "thinking",
    "embarrassed": "embarrassed", "shy": "embarrassed", "oops": "embarrassed",
    "startled": "startled", "surprised": "startled", "boing": "startled",
    "mad": "mad", "angry": "mad", "frustrated": "mad", "grumpy": "mad",
    "calm": "calm", "gentle": "calm", "comfort": "calm", "soft": "calm",
}


class Spring:
    """One damped spring: overshoot a little, settle out. The cute part."""

    def __init__(self, value: float = 0.0, stiffness: float = 90.0, damping: float = 9.0):
        self.value = value
        self.target = value
        self.vel = 0.0
        self.stiffness = stiffness
        self.damping = damping

    def set_target(self, target: float) -> None:
        self.target = target

    def update(self, dt: float) -> float:
        dt = min(max(dt, 0.0), 0.05)
        a = (self.target - self.value) * self.stiffness - self.vel * self.damping
        self.vel += a * dt
        self.value += self.vel * dt
        return self.value

    @property
    def settled(self) -> bool:
        return abs(self.value - self.target) < 0.05 and abs(self.vel) < 0.05


class EarLanguage:
    """The mood meter + spring + idle layer, driving one sprite transform."""

    def __init__(self, seed: int | None = None):
        self.rng = random.Random(seed)
        self.mood = "calm"
        self.weight = 0.0
        self.boogie = False  # music is playing; she dances instead
        self.rot = Spring()
        self.dy = Spring()
        self.squash = Spring(value=1.0, stiffness=140.0, damping=7.5)  # springier for boing
        self.next_twitch = self.rng.uniform(4.0, 9.0)
        self.twitch_decay = 0.0
        self._twitch_sign = 1.0
        self.last_now: float | None = None

    # ---- mood meter ---------------------------------------------------
    def set_mood(self, mood: str, weight: float = 1.0) -> bool:
        """Set the live mood target. Returns True if the pose changed."""
        if mood not in MOODS:
            return False
        weight = min(max(weight, 0.0), 1.0)
        changed = mood != self.mood
        self.mood = mood
        self.weight = weight
        spec = MOODS[mood]
        self.rot.set_target(spec["rotate"] * weight)
        self.dy.set_target(spec["dy"] * weight)
        self.squash.set_target(1.0 + (spec["squash"] - 1.0) * weight)
        return changed

    def set_emotion(self, emotion: str | None) -> bool:
        """Map a companion-brain emotion word onto the meter."""
        mood = EMOTION_TO_MOOD.get((emotion or "").lower())
        return self.set_mood(mood, 1.0) if mood else False

    def set_boogie(self, playing: bool) -> None:
        self.boogie = bool(playing)

    # ---- idle layer + step ---------------------------------------------
    def update(self, now: float) -> dict:
        """Advance the springs and idle layer; return the render transform."""
        if self.last_now is None:
            self.last_now = now
        dt = min(max(now - self.last_now, 0.0), 0.1)
        self.last_now = now
        # Idle ear twitch: one quick flick every 4-9 s, either side.
        if now >= self.next_twitch:
            self.twitch_decay = 0.28
            self._twitch_sign = self.rng.choice((-1.0, 1.0))
            self.next_twitch = now + self.rng.uniform(4.0, 9.0)
        twitch = 0.0
        if self.twitch_decay > 0.0:
            twitch = self._twitch_sign * 9.0 * math.sin(self.twitch_decay * 11.0)
            self.twitch_decay = max(0.0, self.twitch_decay - dt)

        # Breathing: slow ~4 s lift the whole pose rides.
        breath = 1.6 * math.sin(now * (2.0 * math.pi / 4.0))

        # Happy bounce while the happy weight is high.
        bounce = 0.0
        if self.mood == "happy" and self.weight > 0.4:
            bounce = 2.5 * abs(math.sin(now * (2.0 * math.pi / 1.1)))

        self.rot.update(dt)
        self.dy.update(dt)
        self.squash.update(dt)

        dy = self.dy.value + breath + bounce
        rot = self.rot.value + twitch
        if self.boogie:
            # Boogie mode: the idle layer steps aside; she bounces to the
            # beat until the dance frames land with the 3D avatar.
            dy += 3.0 * abs(math.sin(now * (2.0 * math.pi / 0.5)))
            rot += 2.0 * math.sin(now * (2.0 * math.pi / 1.0))
        return {"rotate": rot, "dy": dy, "squash": self.squash.value}
