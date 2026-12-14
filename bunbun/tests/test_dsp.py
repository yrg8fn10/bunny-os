"""Tests for the tiny local DSP post-pass."""
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from bunbun.tts.dsp import shape


def make_wav(path: Path, seconds=1.0, framerate=24000, frequency=440.0,
             amplitude=12000):
    frames = int(seconds * framerate)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(framerate)
        data = b"".join(
            struct.pack("<h", int(amplitude * math.sin(2 * math.pi *
                        frequency * i / framerate)))
            for i in range(frames))
        w.writeframes(data)


class TestShape(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.src = self.dir / "in.wav"
        make_wav(self.src)

    def test_tempo_shortens_the_audio(self):
        out = self.dir / "fast.wav"
        self.assertTrue(shape(self.src, out, tempo=1.2))
        with wave.open(str(out), "rb") as w:
            self.assertLess(w.getnframes(), 24000)

    def test_slow_tempo_lengthens_and_adds_breath(self):
        out = self.dir / "slow.wav"
        self.assertTrue(shape(self.src, out, tempo=0.9, breath=0.5))
        with wave.open(str(out), "rb") as w:
            self.assertGreater(w.getnframes(), 24000)

    def test_identity_is_a_copy(self):
        out = self.dir / "same.wav"
        self.assertTrue(shape(self.src, out, tempo=1.0))
        self.assertEqual(self.src.stat().st_size, out.stat().st_size)

    def test_garbage_input_fails_open_with_a_copy(self):
        bad = self.dir / "bad.wav"
        bad.write_bytes(b"not a wav at all")
        out = self.dir / "out.wav"
        self.assertFalse(shape(bad, out, tempo=1.1))
        self.assertEqual(bad.stat().st_size, out.stat().st_size)

    def test_stereo_sixteen_bit_survives(self):
        stereo = self.dir / "stereo.wav"
        frames = 24000
        with wave.open(str(stereo), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(24000)
            data = b"".join(
                struct.pack("<hh", 5000, -5000) for _ in range(frames))
            w.writeframes(data)
        out = self.dir / "stereo_out.wav"
        self.assertTrue(shape(stereo, out, tempo=1.05, breath=0.1))
        with wave.open(str(out), "rb") as w:
            self.assertEqual(w.getnchannels(), 2)


if __name__ == "__main__":
    unittest.main()


class TestKidRegister(unittest.TestCase):
    """The approved kid register: pitch up, tempo preserved (Dec 14 2026)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_pitch_raises_the_note_and_keeps_the_length(self):
        src = self.dir / "in.wav"
        make_wav(src, seconds=2.0, framerate=24000, frequency=440.0)
        out = self.dir / "kid.wav"
        self.assertTrue(shape(src, out, pitch=1.18))
        with wave.open(str(out), "rb") as w:
            frames = w.getnframes()
            rate = w.getframerate()
            data = w.readframes(frames)
        self.assertAlmostEqual(frames / rate, 2.0, delta=0.2)
        samples = struct.unpack("<%dh" % (len(data) // 2), data)
        crossings = sum(1 for a, b in zip(samples, samples[1:])
                        if (a < 0) != (b < 0))
        freq = crossings / 2.0 / (len(samples) / rate)
        self.assertGreater(freq, 440.0 * 1.08)
        self.assertLess(freq, 440.0 * 1.30)

    def test_pitch_one_is_a_plain_copy(self):
        src = self.dir / "in.wav"
        make_wav(src)
        out = self.dir / "same.wav"
        self.assertTrue(shape(src, out))
        self.assertEqual(src.read_bytes(), out.read_bytes())

    def test_pitch_with_tempo_together(self):
        src = self.dir / "in.wav"
        make_wav(src, seconds=2.0, framerate=24000)
        out = self.dir / "both.wav"
        self.assertTrue(shape(src, out, tempo=1.04, pitch=1.18))
        with wave.open(str(out), "rb") as w:
            self.assertLess(w.getnframes(), 24000 * 2)

    def test_stereo_pitch_keeps_both_channels(self):
        src = self.dir / "st.wav"
        frames = int(1.5 * 24000)
        with wave.open(str(src), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(b"".join(
                struct.pack("<hh",
                            int(9000 * math.sin(2 * math.pi * 500 * i / 24000)),
                            int(9000 * math.sin(2 * math.pi * 700 * i / 24000)))
                for i in range(frames)))
        out = self.dir / "st_kid.wav"
        self.assertTrue(shape(src, out, pitch=1.18))
        with wave.open(str(out), "rb") as w:
            self.assertEqual(w.getnchannels(), 2)
            self.assertAlmostEqual(w.getnframes() / w.getframerate(), 1.5, delta=0.15)
