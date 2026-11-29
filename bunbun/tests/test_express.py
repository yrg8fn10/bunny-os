"""Tests for the expression layer: emotion -> delivery profiles."""
import unittest

from bunbun.express import (EMOTIONS, INSTRUCT_DEFAULT, INSTRUCT_SLOW,
                            pick_emotion, profile)


class TestProfiles(unittest.TestCase):
    def test_all_emotions_have_full_intensity_range(self):
        for emotion in EMOTIONS:
            for level in (1, 2, 3):
                found = profile(emotion, level)
                self.assertIn("instruct", found)
                self.assertIn("tempo", found)
                self.assertIn("breath", found)

    def test_excited_runs_faster_than_gentle(self):
        self.assertGreater(profile("excited", 3)["tempo"],
                           profile("gentle", 2)["tempo"])

    def test_gentle_carries_a_breath_and_excited_does_not(self):
        self.assertGreater(profile("gentle", 2)["breath"], 0.0)
        self.assertEqual(profile("excited", 2)["breath"], 0.0)

    def test_unknown_emotion_falls_back_to_her_default(self):
        found = profile("mysterious", 2)
        self.assertEqual(found["instruct"], INSTRUCT_DEFAULT)
        self.assertEqual(found["tempo"], 1.0)

    def test_tempo_is_clamped(self):
        for emotion in EMOTIONS:
            for level in (1, 2, 3):
                tempo = profile(emotion, level)["tempo"]
                self.assertGreaterEqual(tempo, 0.8)
                self.assertLessEqual(tempo, 1.2)

    def test_intensity_clamps_to_three(self):
        self.assertEqual(profile("excited", 9)["instruct"],
                         profile("excited", 3)["instruct"])


class TestPicker(unittest.TestCase):
    def test_kind_mapping(self):
        self.assertEqual(pick_emotion("victory"), ("excited", 3))
        self.assertEqual(pick_emotion("calm_help"), ("gentle", 2))
        self.assertEqual(pick_emotion("wind_down"), ("sleepy", 2))
        self.assertEqual(pick_emotion("gentle_ask"), ("playful", 1))

    def test_unknown_kind_is_neutral(self):
        self.assertEqual(pick_emotion("whatever"), ("", 1))

    def test_late_night_softens_but_never_kills_a_win(self):
        emotion, level = pick_emotion("victory", hour=1)
        self.assertEqual(emotion, "excited")
        self.assertEqual(level, 2)
        emotion, level = pick_emotion("encourage", hour=2)
        self.assertEqual((emotion, level), ("gentle", 1))

    def test_wind_down_survives_late_night(self):
        self.assertEqual(pick_emotion("wind_down", hour=23), ("sleepy", 2))


if __name__ == "__main__":
    unittest.main()
