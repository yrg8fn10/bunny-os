"""Tiny local DSP for Bun Bun's voice: tempo/pitch shaping and breaths.

The post-pass is deliberately boring: a linear resample of a short WAV
(faster also reads a touch higher, slower a touch lower, which is exactly
the little-kid energy we want) and an optional soft silence before the
line. Pure standard library so it ships and runs anywhere. Any input it
cannot parse is copied through unchanged; the speak path never breaks
because of decoration.
"""
from __future__ import annotations

import array
import shutil
import wave
from pathlib import Path


def _resample(frames: array.array, nframes: int, nchannels: int,
              tempo: float) -> array.array:
    """Linear-interpolation resample of interleaved frames by 1/tempo."""
    out_frames = max(1, int(nframes / tempo))
    out = array.array(frames.typecode, bytes(out_frames * nchannels * frames.itemsize))
    step = tempo
    for i in range(out_frames):
        pos = i * step
        i0 = int(pos)
        frac = pos - i0
        i1 = min(i0 + 1, nframes - 1)
        base_out = i * nchannels
        for ch in range(nchannels):
            a = frames[i0 * nchannels + ch]
            b = frames[i1 * nchannels + ch]
            out[base_out + ch] = int(a + (b - a) * frac)
    return out


def shape(src: Path, dst: Path, tempo: float = 1.0, breath: float = 0.0) -> bool:
    """Decorate `src` into `dst`. Returns False (after a plain copy) on any
    input this pass cannot handle, so playback still happens."""
    src, dst = Path(src), Path(dst)
    tempo = max(0.5, min(2.0, float(tempo or 1.0)))
    breath = max(0.0, min(2.0, float(breath or 0.0)))
    if abs(tempo - 1.0) < 1e-3 and breath <= 0.0:
        try:
            shutil.copyfile(src, dst)
            return True
        except OSError:
            return False
    try:
        with wave.open(str(src), "rb") as reader:
            nchannels = reader.getnchannels()
            sampwidth = reader.getsampwidth()
            framerate = reader.getframerate()
            nframes = reader.getnframes()
            comptype = reader.getcomptype()
            raw = reader.readframes(nframes)
        if comptype != "NONE" or sampwidth not in (1, 2) or nframes <= 0:
            raise ValueError("unsupported wav shape")
        typecode = "h" if sampwidth == 2 else "B"
        frames = array.array(typecode)
        frames.frombytes(raw[: nframes * nchannels * sampwidth])
        shifted = _resample(frames, nframes, nchannels, tempo) if abs(tempo - 1.0) >= 1e-3 else frames
        out_frames = len(shifted) // nchannels
        pad = int(breath * framerate) if breath > 0 else 0
        if pad > 0:
            silence = array.array(typecode, bytes(pad * nchannels * sampwidth))
            if sampwidth == 1:
                silence = array.array(typecode, [128]) * (pad * nchannels)
            silence.extend(shifted)
            shifted = silence
        with wave.open(str(dst), "wb") as writer:
            writer.setnchannels(nchannels)
            writer.setsampwidth(sampwidth)
            writer.setframerate(framerate)
            writer.writeframes(shifted.tobytes())
        return dst.is_file() and dst.stat().st_size > 0
    except Exception:  # noqa: BLE001 - decoration must never break speech
        try:
            shutil.copyfile(src, dst)
        except OSError:
            pass
        return False
