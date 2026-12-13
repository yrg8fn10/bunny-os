"""Unit checks for bunhud's sidekick peek (no Wayland or service needed)."""
import importlib.util
import sys
from pathlib import Path

_TOOLS = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bunhud", _TOOLS / "bunhud.py")
bunhud = importlib.util.module_from_spec(spec)
sys.modules["bunhud"] = bunhud
spec.loader.exec_module(bunhud)


def make_hud(tmp_path, peek_png=None):
    sprite = tmp_path / "idle.png"
    sprite.write_bytes(b"x")
    hud = bunhud.Bunhud(
        str(sprite), "bottom-right", 1,
        peek_sprite=str(peek_png) if peek_png else None,
    )
    hud.is_gaming = True
    hud.shown = False
    return hud


def test_peek_falls_back_to_show_without_sprite(tmp_path):
    hud = make_hud(tmp_path)
    hud.peek_image = None
    called = []
    hud.show = lambda: called.append("show")
    hud.peek_in()
    assert called == ["show"]


def test_peek_composite_draws_the_peek_pose(tmp_path):
    from PIL import Image
    hud = make_hud(tmp_path)
    hud.peek_image = Image.new("RGBA", (159, 264), (255, 0, 255, 255))
    hud.peek_x, hud.peek_y = 20, 0
    hud.canvas = Image.new("RGBA", (400, 264), (0, 0, 0, 0))
    hud.canvas_w, hud.canvas_h = 400, 264
    hud.frame_images = []
    hud.listening_image = None
    hud.bubble_text = None
    hud.tucked = True
    hud._composite()
    # her peek pose is on the canvas: the magenta pixel lands where she sits
    assert hud.canvas.getpixel((hud.peek_x + 5, 130)) == (255, 0, 255, 255)
    # and tucked wins over the ear perk: no idle body was drawn elsewhere
    hud.listening_until = 1.0
    hud._composite()
    assert hud.canvas.getpixel((hud.peek_x + 5, 130)) == (255, 0, 255, 255)


def test_show_steps_out_and_settle_tucks_back(tmp_path):
    hud = make_hud(tmp_path)
    hud.in_peek = True
    hud.tucked = True
    hud.peek_image = object()
    calls = []
    hud._redraw = lambda: calls.append("redraw")
    hud.show()          # she steps out from the edge to talk
    assert hud.tucked is False and "redraw" in calls
    hud.settle_peek()   # back to the edge peek after her say
    assert hud.tucked is True


def test_peek_asset_matches_idle_height():
    from PIL import Image
    idle = Image.open(_TOOLS / "assets" / "idle" / "f00.png")
    peek = Image.open(_TOOLS / "assets" / "bunhud-peek.png")
    assert peek.height == idle.height
    assert peek.getchannel("A").getbbox() is not None
