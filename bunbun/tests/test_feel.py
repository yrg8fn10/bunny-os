"""The five test scenes from the AES proposal, as scripted pytest cases.

Each scene plays a whole evening: signals go in, the detector reads them,
and the MAM engine proposes what Bun Bun actually says and how she feels
saying it. Rules only, local only, no recordings anywhere.
"""
import unittest

from bunbun.config import PACKAGE_DATA
from bunbun.hints import HintLibrary
from bunbun.mam.engine import MAMEngine
from bunbun.perception.feel import FeelDetector
from bunbun.persona import Persona


class FakeClock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, dt):
        self.t += dt


CALM_HELP_POOL = (
    "Want a smaller hint this time? I can co-pilot.",
    "Tough spot, huh? Want me to sit with you while you try again?",
    "Hey, deep breath. I'll give you the tiniest hint, okay?",
)
GENTLE_ASK_POOL = (
    "Hm? Everything okay?",
    "Tough boss, huh?",
    "You've gone quiet. Want quiet company, or a hint?",
)
WIND_DOWN_POOL = (
    "It's late. I'll keep the music on if you stay.",
    "Getting sleepy? I can hum with you for a while.",
    "Rest is a strategy too. I'll be here in the morning.",
)


def make_engine(clock, hour=20):
    engine = MAMEngine(
        persona=Persona.load(),
        hints=HintLibrary.from_directory(PACKAGE_DATA / "hints"),
        settings_provider=lambda: {},
        speaker=lambda text, emotion=None, intensity=None: True,
        clock=clock,
    )
    engine.feel.hour_provider = lambda: hour
    return engine


def spoken_with_feeling(outcomes):
    """The speak outcomes that carry a feeling (the ones MAM chose)."""
    return [o for o in outcomes if o.kind == "speak" and o.executed
            and o.extra.get("payload", {}).get("emotion")]


class TestScene1RepeatedBossDeath(unittest.TestCase):
    """She dies to the same boss five times, and snaps 'AGAIN?!'."""

    def test_detector_reads_frustration_with_confidence(self):
        clock = FakeClock()
        feel = FeelDetector(clock=clock)
        state = type("S", (), {"deaths_recent": 5, "elapsed_seconds": 2400,
                               "stuck_seconds": 0, "menu_focus_seconds": 0,
                               "input_idle_seconds": 0, "button_mash": False,
                               "mood": ""})()
        for _ in range(5):
            feel.observe_state(state, now=clock())
        feel.observe_player_text("again?!", now=clock())
        clock.advance(30)
        verdict = feel.verdict(state, now=clock(), hour=20)
        self.assertEqual(verdict.state, "frustrated")
        self.assertGreaterEqual(verdict.confidence, 0.6)
        self.assertEqual(verdict.mode, "calm_help")
        self.assertTrue(any("deaths" in reason for reason in verdict.why))

    def test_engine_answers_with_gentle_calm_not_cheer(self):
        clock = FakeClock()
        engine = make_engine(clock)
        engine.observe({"game_id": "boss.run", "title": "Boss Rush"})
        engine.observe({"game_id": "boss.run", "deaths_recent": 5,
                        "elapsed_seconds": 2400})
        engine.chat("again?!")
        clock.advance(60)
        outcomes = engine.tick()
        spoken = spoken_with_feeling(outcomes)
        self.assertTrue(spoken, "no feeling-carrying line was spoken")
        first = spoken[0]
        self.assertEqual(first.extra["payload"]["emotion"], "gentle")
        self.assertEqual(first.extra["payload"]["intensity"], 2)
        self.assertIn(first.text, CALM_HELP_POOL)


class TestScene2GoingQuiet(unittest.TestCase):
    """No deaths, no give-up words; the player just goes quiet."""

    def test_low_confidence_becomes_a_gentle_ask(self):
        clock = FakeClock()
        feel = FeelDetector(clock=clock)
        state = type("S", (), {"deaths_recent": 0, "elapsed_seconds": 600,
                               "stuck_seconds": 0, "menu_focus_seconds": 0,
                               "input_idle_seconds": 60, "button_mash": False,
                               "mood": ""})()
        verdict = feel.verdict(state, now=clock(), hour=15)
        self.assertEqual(verdict.state, "bored")
        self.assertLess(verdict.confidence, 0.6)
        self.assertEqual(verdict.mode, "gentle_ask")

    def test_the_ask_never_is_a_lecture(self):
        clock = FakeClock()
        engine = make_engine(clock)
        engine.observe({"game_id": "quiet", "title": "Cozy Farm"})
        clock.advance(60)
        engine.observe({"game_id": "quiet", "input_idle_seconds": 90,
                        "elapsed_seconds": 900})
        outcomes = engine.tick()
        spoken = spoken_with_feeling(outcomes)
        self.assertTrue(spoken)
        line = spoken[0]
        self.assertEqual(line.extra["payload"]["emotion"], "playful")
        self.assertIn(line.text, GENTLE_ASK_POOL)


class TestScene3FinallyWinning(unittest.TestCase):
    """After the wall, the boss falls."""

    def test_victory_is_the_excited_celebration(self):
        clock = FakeClock()
        engine = make_engine(clock)
        engine.observe({"game_id": "win", "title": "Boss Rush"})
        clock.advance(60)
        engine.observe({"game_id": "win", "mood": "victory"})
        clock.advance(60)
        outcomes = engine.tick()
        spoken = spoken_with_feeling(outcomes)
        self.assertTrue(spoken)
        celebration = spoken[-1]
        self.assertEqual(celebration.extra["payload"]["emotion"], "excited")
        self.assertEqual(celebration.extra["payload"]["intensity"], 3)

    def test_win_after_deaths_swings_proud(self):
        clock = FakeClock()
        feel = FeelDetector(clock=clock)
        state = type("S", (), {"deaths_recent": 4, "elapsed_seconds": 1800,
                               "stuck_seconds": 0, "menu_focus_seconds": 0,
                               "input_idle_seconds": 0, "button_mash": False,
                               "mood": "victory"})()
        feel.observe_state(state, now=clock())
        clock.advance(10)
        verdict = feel.verdict(state, now=clock(), hour=20)
        self.assertEqual(verdict.state, "proud")
        self.assertEqual(verdict.mode, "celebrate")


class TestScene4ConfusedInMenus(unittest.TestCase):
    """Ten minutes of clicking through settings, not stuck in a level."""

    def test_menu_time_reads_confused_and_she_asks(self):
        clock = FakeClock()
        feel = FeelDetector(clock=clock)
        state = type("S", (), {"deaths_recent": 0, "elapsed_seconds": 600,
                               "stuck_seconds": 0, "menu_focus_seconds": 600,
                               "input_idle_seconds": 0, "button_mash": False,
                               "mood": ""})()
        verdict = feel.verdict(state, now=clock(), hour=14)
        self.assertEqual(verdict.state, "confused")
        self.assertGreaterEqual(verdict.confidence, 0.3)
        self.assertEqual(verdict.mode, "gentle_ask")
        engine = make_engine(clock)
        engine.observe({"game_id": "menus", "title": "Settings Sim"})
        clock.advance(60)
        engine.observe({"game_id": "menus", "menu_focus_seconds": 600,
                        "elapsed_seconds": 600})
        outcomes = engine.tick()
        spoken = spoken_with_feeling(outcomes)
        self.assertTrue(spoken)
        self.assertEqual(spoken[0].extra["payload"]["emotion"], "playful")
        self.assertIn(spoken[0].text, GENTLE_ASK_POOL)


class TestScene5TiredLateNight(unittest.TestCase):
    """1 AM, inputs slow down, she winds down — never a lockout."""

    def test_late_night_slow_inputs_read_tired(self):
        clock = FakeClock()
        feel = FeelDetector(clock=clock)
        state = type("S", (), {"deaths_recent": 0, "elapsed_seconds": 300,
                               "stuck_seconds": 0, "menu_focus_seconds": 0,
                               "input_idle_seconds": 45, "button_mash": False,
                               "mood": ""})()
        verdict = feel.verdict(state, now=clock(), hour=1)
        self.assertEqual(verdict.state, "tired")
        self.assertGreaterEqual(verdict.confidence, 0.5)
        self.assertEqual(verdict.mode, "wind_down")

    def test_engine_offers_company_and_the_music_keeps_playing(self):
        clock = FakeClock()
        engine = make_engine(clock, hour=1)
        engine.observe({"game_id": "latenight", "title": "Stardew"})
        clock.advance(60)
        engine.observe({"game_id": "latenight", "input_idle_seconds": 45,
                        "elapsed_seconds": 300})
        outcomes = engine.tick()
        spoken = spoken_with_feeling(outcomes)
        self.assertTrue(spoken)
        line = spoken[-1]
        self.assertEqual(line.extra["payload"]["emotion"], "sleepy")
        self.assertIn(line.text, WIND_DOWN_POOL)
        # The bedtime protocol: company, never a lockout.
        lowered = line.text.lower()
        self.assertNotIn("later", lowered)
        self.assertNotIn("tomorrow only", lowered)


class TestNeverTheSameHintTwice(unittest.TestCase):
    def test_detector_remembers_its_last_hint(self):
        feel = FeelDetector()
        feel.mark_hint("Look behind the waterfall.")
        self.assertEqual(feel.last_hint_text(), "Look behind the waterfall.")


if __name__ == "__main__":
    unittest.main()
