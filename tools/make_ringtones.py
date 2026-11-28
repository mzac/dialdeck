"""Synthesize DialDeck's built-in ringtones (original works, released CC0 with the project).

    docker run --rm -v "$PWD":/w -w /w python:3.15.2-alpine3.24 sh -c \
      'apk add --no-cache ffmpeg >/dev/null && pip install -q numpy && python tools/make_ringtones.py'

Writes frontend/public/ringtones/<id>.mp3 plus index.json. Each tone is one loopable cycle.
"""

import json
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

SR = 44100
OUT = Path(__file__).resolve().parent.parent / "frontend" / "public" / "ringtones"


def t(seconds: float) -> np.ndarray:
    return np.arange(int(SR * seconds)) / SR


def env(n: int, attack=0.005, decay=0.4, sustain=0.0, release=0.05) -> np.ndarray:
    """ADSR-ish envelope over n samples (decay is a time constant in seconds)."""
    x = np.arange(n) / SR
    a = np.clip(x / max(attack, 1e-4), 0, 1)
    d = sustain + (1 - sustain) * np.exp(-np.maximum(x - attack, 0) / max(decay, 1e-4))
    r = np.clip((n / SR - x) / max(release, 1e-4), 0, 1)
    return a * d * r


def note(freq: float, dur: float, partials=((1, 1.0),), **kw) -> np.ndarray:
    x = t(dur)
    y = sum(amp * np.sin(2 * np.pi * freq * mult * x) for mult, amp in partials)
    return y * env(len(x), **kw)


def fm_bell(freq: float, dur: float, ratio=1.4, index=3.0, decay=0.9) -> np.ndarray:
    x = t(dur)
    e = env(len(x), attack=0.002, decay=decay)
    mod = index * e * np.sin(2 * np.pi * freq * ratio * x)
    return np.sin(2 * np.pi * freq * x + mod) * e


def place(track: np.ndarray, clip: np.ndarray, at: float, gain=1.0) -> None:
    i = int(at * SR)
    j = min(len(track), i + len(clip))
    track[i:j] += clip[: j - i] * gain


def echo(y: np.ndarray, delay=0.18, fb=0.35, taps=4) -> np.ndarray:
    out = y.copy()
    d = int(delay * SR)
    for k in range(1, taps + 1):
        out[d * k :] += y[: len(y) - d * k] * (fb**k)
    return out


MARIMBA = ((1, 1.0), (4, 0.25), (10, 0.06))
KEYS = ((1, 1.0), (2, 0.35), (3, 0.12), (4, 0.06))
A4 = 440.0


def hz(semitones_from_a4: float) -> float:
    return A4 * 2 ** (semitones_from_a4 / 12)


# ---- the tones ---------------------------------------------------------------------------------


def classic():
    """Two-tone desk phone ring: 2 short trills."""
    y = np.zeros(int(SR * 3.0))
    x = t(0.4)
    trill = (np.sin(2 * np.pi * 440 * x) + np.sin(2 * np.pi * 480 * x)) * (0.5 + 0.5 * np.sign(np.sin(2 * np.pi * 20 * x)))
    trill *= env(len(x), attack=0.01, decay=10, sustain=1, release=0.02)
    place(y, trill, 0.0, 0.5)
    place(y, trill, 0.6, 0.5)
    return y


def retro_bell():
    """Mechanical bell: hammer striking two bells at ~25 Hz."""
    y = np.zeros(int(SR * 4.0))
    for burst in (0.0, 2.0):
        for k in range(int(1.0 * 25)):
            f = 1200 if k % 2 else 1450
            place(y, fm_bell(f, 0.25, ratio=2.76, index=1.5, decay=0.08), burst + k / 25, 0.25)
    return y


def marimba():
    """Bright marimba arpeggio, pentatonic."""
    y = np.zeros(int(SR * 2.4))
    seq = [0, 4, 7, 12, 7, 4, 9, 12]
    for i, s in enumerate(seq):
        place(y, note(hz(s + 3), 0.6, MARIMBA, attack=0.002, decay=0.18), i * 0.15, 0.6)
    return echo(y, 0.15, 0.25, 3)


def chime():
    """Glassy chime cascade."""
    y = np.zeros(int(SR * 3.2))
    seq = [24, 19, 16, 12, 19, 24]
    for i, s in enumerate(seq):
        place(y, fm_bell(hz(s), 1.6, ratio=3.5, index=1.2, decay=0.7), i * 0.22, 0.35)
    return echo(y, 0.21, 0.3, 3)


def digital():
    """Crisp triple beep, modern handset style."""
    y = np.zeros(int(SR * 1.6))
    x = t(0.09)
    beep = np.sign(np.sin(2 * np.pi * 1760 * x)) * 0.25 + np.sin(2 * np.pi * 1760 * x) * 0.5
    beep *= env(len(x), attack=0.003, decay=10, sustain=1, release=0.01)
    for i in range(3):
        place(y, beep, i * 0.14, 0.5)
    return y


def pulse():
    """Soft rounded pulses with a gentle echo; calm."""
    y = np.zeros(int(SR * 2.8))
    for i, s in enumerate([0, 0, 7]):
        place(y, note(hz(s - 5), 0.5, ((1, 1), (2, 0.2)), attack=0.03, decay=0.25), i * 0.32, 0.6)
    return echo(y, 0.24, 0.35, 4)


def sunrise():
    """Ascending warm arpeggio over a soft pad."""
    y = np.zeros(int(SR * 4.0))
    pad = sum(note(hz(s - 12), 3.6, KEYS, attack=0.6, decay=4, sustain=0.6, release=0.8) for s in (0, 4, 7))
    place(y, pad, 0, 0.12)
    for i, s in enumerate([0, 4, 7, 11, 12, 16, 19, 24]):
        place(y, note(hz(s), 0.9, KEYS, attack=0.004, decay=0.35), i * 0.2, 0.4)
    return echo(y, 0.2, 0.25, 3)


def ripple():
    """Water-drop glissandi."""
    y = np.zeros(int(SR * 2.4))
    for i, base in enumerate([900, 1200, 1050, 1500]):
        x = t(0.18)
        f = base * (1 + 1.2 * x / 0.18)
        drop = np.sin(2 * np.pi * np.cumsum(f) / SR) * env(len(x), attack=0.002, decay=0.06)
        place(y, drop, i * 0.18, 0.6)
    return echo(y, 0.12, 0.4, 5)


def nocturne():
    """Low, gentle piano motif for quiet places."""
    y = np.zeros(int(SR * 4.0))
    for i, s in enumerate([-5, 2, 7, 2, 10, 7]):
        place(y, note(hz(s - 12), 1.4, KEYS, attack=0.006, decay=0.6), i * 0.38, 0.45)
    return echo(y, 0.3, 0.25, 3)


def urgent():
    """Loud, high-contrast alert (accessibility / noisy places)."""
    y = np.zeros(int(SR * 1.2))
    x = t(0.12)
    for i, f in enumerate([2000, 2600, 2000, 2600]):
        b = np.sign(np.sin(2 * np.pi * f * x)) * env(len(x), attack=0.002, decay=10, sustain=1, release=0.01)
        place(y, b, i * 0.14, 0.35)
    return y


def lullaby():
    """Music-box melody."""
    y = np.zeros(int(SR * 3.6))
    seq = [12, 16, 19, 16, 12, 14, 16, 12]
    for i, s in enumerate(seq):
        place(y, fm_bell(hz(s + 12), 1.0, ratio=5.0, index=0.8, decay=0.35), i * 0.3, 0.35)
    return y


def office():
    """Polite two-note office phone."""
    y = np.zeros(int(SR * 2.6))
    for k in range(2):
        place(y, note(hz(7), 0.3, KEYS, attack=0.004, decay=0.2), k * 0.7, 0.55)
        place(y, note(hz(3), 0.45, KEYS, attack=0.004, decay=0.25), k * 0.7 + 0.16, 0.55)
    return y


TONES = [
    ("classic", "Classic", classic),
    ("retro-bell", "Retro bell", retro_bell),
    ("office", "Office", office),
    ("marimba", "Marimba", marimba),
    ("chime", "Chime", chime),
    ("digital", "Digital", digital),
    ("pulse", "Pulse", pulse),
    ("sunrise", "Sunrise", sunrise),
    ("ripple", "Ripple", ripple),
    ("nocturne", "Nocturne", nocturne),
    ("lullaby", "Music box", lullaby),
    ("urgent", "Urgent", urgent),
]


def normalize(y: np.ndarray, peak=0.89) -> np.ndarray:
    y = y - np.mean(y)
    m = np.max(np.abs(y)) or 1
    y = y / m * peak
    fade = int(0.01 * SR)
    y[:fade] *= np.linspace(0, 1, fade)
    y[-fade:] *= np.linspace(1, 0, fade)
    return y


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    index = []
    for tid, label, fn in TONES:
        y = normalize(fn())
        pcm = (y * 32767).astype("<i2").tobytes()
        with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
            with wave.open(tmp.name, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(SR)
                w.writeframes(pcm)
            mp3 = OUT / f"{tid}.mp3"
            subprocess.run(
                ["ffmpeg", "-loglevel", "error", "-y", "-i", tmp.name, "-codec:a", "libmp3lame", "-q:a", "5", str(mp3)],
                check=True,
            )
        index.append({"id": tid, "label": label, "file": f"/ringtones/{tid}.mp3", "seconds": round(len(y) / SR, 2)})
        print(f"{tid:12s} {len(y) / SR:4.1f}s {mp3.stat().st_size // 1024:3d} KB")
    (OUT / "index.json").write_text(json.dumps(index, indent=2) + "\n")
    (OUT / "LICENSE.txt").write_text(
        "DialDeck ringtones: original sounds synthesized by tools/make_ringtones.py.\n"
        "Dedicated to the public domain under CC0 1.0: https://creativecommons.org/publicdomain/zero/1.0/\n"
    )


if __name__ == "__main__":
    main()
