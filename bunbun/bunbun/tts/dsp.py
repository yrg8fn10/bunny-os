"""Tiny local DSP for Bun Bun's voice: tempo/pitch shaping and breaths.

The post-pass is deliberately boring: a linear resample of a short WAV
(faster also reads a touch higher, slower a touch lower, which is exactly
the little-kid energy we want) and an optional soft silence before the
line. On top of those sits the register shift: raise her pitch while
keeping the tempo (the kid-voice trick Ava approved Dec 14 2026: the
SERENA base voice plus about 18% up, so the same voice reads years
younger without changing who she is). Pure standard library so it ships
and runs anywhere. Any input it cannot parse is copied through
unchanged; the speak path never breaks because of decoration.
"""
from __future__ import annotations

import array
import math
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


def _stretch(frames: array.array, nframes: int, nchannels: int,
             factor: float, framerate: int) -> tuple[array.array, int]:
    """Overlap-add time-stretch: duration x factor, pitch unchanged.

    A fixed-grid overlap-add with a Hann window at half-window overlap.
    Small factors only (the speak path never asks beyond 0.8-1.5); short
    speech lines are exactly what this is for.
    """
    if abs(factor - 1.0) < 1e-3 or nframes < 4:
        return frames, nframes
    win = 2048 if (framerate or 44100) > 24000 else 1024
    if nframes < win * 2:
        return frames, nframes
    hop_a = win // 2
    out_n = max(win, int(nframes * factor))
    acc = [0.0] * (out_n * nchannels)
    norm = [0.0] * out_n
    hann = [0.5 - 0.5 * math.cos(2.0 * math.pi * i / win) for i in range(win)]
    pos = 0
    while pos + win <= nframes:
        base = int(round(pos * factor))
        if base + win > out_n:
            break
        for i in range(win):
            w = hann[i]
            src_i = (pos + i) * nchannels
            dst_i = (base + i) * nchannels
            for ch in range(nchannels):
                acc[dst_i + ch] += frames[src_i + ch] * w
            norm[base + i] += w
        pos += hop_a
    out = array.array(frames.typecode, bytes(out_n * nchannels * frames.itemsize))
    for i in range(out_n):
        n = norm[i]
        base = i * nchannels
        if n > 1e-6:
            for ch in range(nchannels):
                v = acc[base + ch] / n
                if v > 32767.0:
                    v = 32767.0
                elif v < -32768.0:
                    v = -32768.0
                out[base + ch] = int(v)
    return out, out_n


def shape(src: Path, dst: Path, tempo: float = 1.0, breath: float = 0.0,
          pitch: float = 1.0) -> bool:
    """Decorate `src` into `dst`. Returns False (after a plain copy) on any
    input this pass cannot handle, so playback still happens."""
    src, dst = Path(src), Path(dst)
    tempo = max(0.5, min(2.0, float(tempo or 1.0)))
    breath = max(0.0, min(2.0, float(breath or 0.0)))
    pitch = max(0.5, min(1.5, float(pitch or 1.0)))
    if (abs(tempo - 1.0) < 1e-3 and breath <= 0.0
            and abs(pitch - 1.0) < 1e-3):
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
        # The register shift first (kid voice): pitch the take up, then
        # stretch the duration back so the tempo she speaks at survives.
        # Only 16-bit gets the shift; 8-bit inputs skip it.
        shifted = frames
        if sampwidth == 2 and abs(pitch - 1.0) >= 1e-3:
            shifted = _resample(frames, nframes, nchannels, pitch)
            shifted, nframes = _stretch(shifted, len(shifted) // nchannels,
                                        nchannels, pitch, framerate)
        if abs(tempo - 1.0) >= 1e-3:
            shifted = _resample(shifted, nframes, nchannels, tempo)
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
