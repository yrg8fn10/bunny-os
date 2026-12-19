"""Tests for the tier-0 reaction bank."""
import json
import random
import tempfile
import unittest
import wave
from pathlib import Path

from bunbun.tts.clips import (TIER0_LINES, ClipBank, _split_wav_stream,
                              normalize)


def make_wav(path: Path, seconds=0.4):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\x00\x00" * int(seconds * 24000))


class TestBank(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "clips").mkdir()
        files = []
        for n in range(3):
            rel = f"clips/uh_oh_{n}.wav"
            make_wav(self.dir / rel)
            files.append(rel)
        self.files = files
        (self.dir / "manifest.json").write_text(json.dumps({
            "version": 1,
            "clips": {"uh_oh": {"text": "Uh oh!", "files": files}},
        }))

    def test_match_by_text(self):
        bank = ClipBank(self.dir, rng=random.Random(1))
        self.assertEqual(bank.match("Uh oh!"), "uh_oh")
        self.assertEqual(bank.match("uh oh"), "uh_oh")
        self.assertIsNone(bank.match("hello there"))

    def test_hiccup_reaction_is_in_the_bank(self):
        self.assertIn("hiccup", TIER0_LINES)
        self.assertTrue(all(TIER0_LINES["hiccup"]))

    def test_pick_jitters_between_plays(self):
        bank = ClipBank(self.dir, rng=random.Random(7))
        picks = {bank.pick("uh_oh") for _ in range(40)}
        self.assertGreater(len({p[0] for p in picks}), 1)
        self.assertTrue(all(0.9 <= p[1] <= 1.1 for p in picks))

    def test_missing_bank_is_quiet(self):
        bank = ClipBank(Path(tempfile.mkdtemp()))
        self.assertFalse(bank.available())
        self.assertIsNone(bank.match("Uh oh!"))


class TestStreamSplit(unittest.TestCase):
    def test_splits_two_wavs(self):
        one = self._wav(b"aaaa")
        two = self._wav(b"bbbb")
        parts = _split_wav_stream(one + two)
        self.assertEqual(len(parts), 2)
        self.assertEqual(parts[0][8:12], b"WAVE")
        self.assertEqual(parts[1][8:12], b"WAVE")

    @staticmethod
    def _wav(payload: bytes) -> bytes:
        import struct
        fmt = struct.pack("<HHIIHH", 1, 1, 24000, 24000, 2, 16)
        data = b"fmt " + struct.pack("<I", len(fmt)) + fmt
        data += b"data" + struct.pack("<I", len(payload)) + payload
        size = 4 + (8 + len(fmt)) + (8 + len(payload))
        return b"RIFF" + struct.pack("<I", size) + b"WAVE" + data

    def test_split_stream_placeholder_sizes(self):
        """The engine streams WAVs with 0x7fffffff placeholder sizes."""
        import struct
        one = b"RIFF" + struct.pack("<I", 0x7FFFFFFF) + b"WAVE" + \
            b"fmt " + struct.pack("<I", 16) + struct.pack("<HHIIHH", 1, 1, 24000, 48000, 2, 16) + \
            b"data" + struct.pack("<I", 0x7FFFFFFF) + b"aaaa"
        two = one.replace(b"aaaa", b"bbbb")
        parts = _split_wav_stream(one + two)
        self.assertEqual(len(parts), 2)
        import wave, io
        for part in parts:
            with wave.open(io.BytesIO(part), "rb") as w:
                self.assertEqual(w.getnframes(), 2)

    def test_all_lines_have_variants(self):
        for key, lines in TIER0_LINES.items():
            self.assertTrue(lines, key)
            cap = 60 if key == "hiccup" else 24
            self.assertTrue(all(len(text) <= cap for text in lines), key)


if __name__ == "__main__":
    unittest.main()
