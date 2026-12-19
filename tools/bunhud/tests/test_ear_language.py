"""Unit checks for bunhud's ear language (spec v1): no Wayland needed."""
import importlib.util
import sys
from pathlib import Path

_TOOLS = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ear_language", _TOOLS / "ear_language.py")
ear_language = importlib.util.module_from_spec(spec)
sys.modules["ear_language"] = ear_language
spec.loader.exec_module(ear_language)

_bunhud_spec = importlib.util.spec_from_file_location("bunhud", _TOOLS / "bunhud.py")
bunhud = importlib.util.module_from_spec(_bunhud_spec)
sys.modules["bunhud"] = bunhud
_bunhud_spec.loader.exec_module(bunhud)


def test_all_cute_names_map():
    names = {spec["cute"] for spec in ear_language.MOODS.values()}
    assert names == {"hop", "droop", "dish", "ponder", "shy", "boing",
                     "grumpy pin", "sit"}


def test_emotion_words_cover_the_brain():
    for word in ("excited", "sad", "curious", "thinking", "embarrassed",
                 "startled", "mad", "calm"):
        e = ear_language.EarLanguage(seed=word)
        assert e.set_emotion(word) is True or e.mood == ear_language.EMOTION_TO_MOOD[word]


def test_spring_settles_on_target():
    e = ear_language.EarLanguage(seed=7)
    e.set_emotion("startled")  # squash target 1.08, dy -10
    t = None
    for i in range(400):
        t = e.update(i * 0.016)
    assert abs(t["squash"] - 1.08) < 0.01
    assert abs(e.dy.value - (-10.0)) < 0.05  # the spring settles; the drawn
    # dy rides breathing (+/-1.6) and the twitch on top of it


def test_unknown_emotion_is_ignored():
    e = ear_language.EarLanguage(seed=1)
    assert e.set_emotion("definitely-not-a-mood") is False
    assert e.mood == "calm"


def test_boogie_changes_the_motion():
    e = ear_language.EarLanguage(seed=3)
    e.set_emotion("happy")
    calm = [e.update(i * 0.15)["dy"] for i in range(12)]
    e.set_boogie(True)
    dance = [e.update((50 + i) * 0.15)["dy"] for i in range(12)]
    assert max(abs(d) for d in dance) > max(abs(c) for c in calm)


def test_neutral_transform_passes_through():
    """A resting pose needs no resample work in the renderer."""
    e = ear_language.EarLanguage(seed=9)
    for i in range(120):
        e.update(i * 0.016)
    e.set_mood("calm", 0.0)
    for i in range(300):
        e.update((1.0 + i) * 0.016)
    t = e.update(30.0)
    assert abs(t["rotate"]) < 10.0 and abs(t["squash"] - 1.0) < 0.05


def test_transform_overflow_never_crashes(tmp_path):
    """Regression: the ear transform can push her past a canvas edge
    (big tilt at scale 3, boing squash, droop sink). The paste must
    crop the overflow instead of raising and taking the overlay down.
    """
    import time as _t
    from PIL import Image

    frames = tmp_path / "frames"
    frames.mkdir()
    Image.new("RGBA", (170, 264), (255, 255, 255, 255)).save(frames / "f00.png")
    hud = bunhud.Bunhud(str(tmp_path / "idle.png"), "bottom-right", 3)
    hud.frame_images = bunhud.load_frames(str(frames))
    hud._prepare_canvas()
    hud.shown = True
    hud._ear_transform = {"rotate": 16.0, "dy": 8.0, "squash": 1.08}
    hud._composite()  # right/bottom overflow: must not raise
    hud._ear_transform = {"rotate": -16.0, "dy": -20.0, "squash": 1.08}
    hud._composite()  # left/top overflow: must not raise
    # the listening branch rides the same helper
    hud.listening_image = Image.new("RGBA", (170, 264), (255, 255, 255, 255))
    hud.listening_until = _t.monotonic() + 5
    hud._composite()
    # and the react branch
    hud.react_pose = Image.new("RGBA", (170, 264), (255, 255, 255, 255))
    hud.react_until = _t.monotonic() + 5
    hud._ear_transform = {"rotate": 16.0, "dy": 8.0, "squash": 1.08}
    hud._composite()
