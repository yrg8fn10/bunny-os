"""Unit checks for bunhud's little reaction moments (no Wayland needed)."""
import importlib.util
import sys
from pathlib import Path

_TOOLS = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bunhud", _TOOLS / "bunhud.py")
bunhud = importlib.util.module_from_spec(spec)
sys.modules["bunhud"] = bunhud
spec.loader.exec_module(bunhud)


def make_hud(tmp_path):
    sprite = tmp_path / "idle.png"
    sprite.write_bytes(b"x")
    hud = bunhud.Bunhud(str(sprite), "bottom-right", 1)
    hud.shown = False
    return hud


def test_bouncy_lines_hop(tmp_path):
    import time
    hud = make_hud(tmp_path)
    hud.hop_image = object()
    hud.speak("we did it!", emotion="excited")
    assert hud.react_pose is hud.hop_image
    assert hud.react_until > time.monotonic()


def test_soft_lines_sit_while_talking(tmp_path):
    hud = make_hud(tmp_path)
    hud.sit_image = object()
    hud.speak("it's okay, i'm here", emotion="gentle")
    assert hud.react_pose is hud.sit_image
    assert hud.react_until == hud.bubble_until


def test_unknown_emotion_leaves_idle(tmp_path):
    hud = make_hud(tmp_path)
    hud.hop_image = hud.sit_image = object()
    hud.speak("hmm, let me look", emotion="curious")
    assert hud.react_pose is None


def test_settle_react_clears_after_the_moment(tmp_path):
    hud = make_hud(tmp_path)
    hud.hop_image = object()
    hud.speak("we did it!", emotion="happy")
    calls = []
    hud._redraw = lambda: calls.append(1)
    hud.react_until = 0.0  # pretend the hop already had its moment
    hud.settle_react()
    # settle marks the canvas dirty; the loop redraws on its next tick
    assert hud.react_pose is None and hud._dirty is True


def test_reaction_assets_match_idle_height():
    from PIL import Image
    idle = Image.open(_TOOLS / "assets" / "idle" / "f00.png")
    for name in ("hop", "sit"):
        img = Image.open(_TOOLS / "assets" / f"bunhud-{name}.png")
        assert img.height == idle.height, name
        assert img.getchannel("A").getbbox() is not None, name
