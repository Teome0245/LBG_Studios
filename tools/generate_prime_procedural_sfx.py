#!/usr/bin/env python3
"""Générateur Python (0 dépendance externe) de bruitages procéduraux pour Prime Client.

Produit des fichiers WAV PCM16 mono 22050 Hz déterministes dans
`packages/prime-client/assets/audio/sfx/` :
- step_sand_01.wav / step_sand_02.wav (pas dans le sable)
- step_rock_01.wav / step_rock_02.wav (pas sur roche/plaza)
- step_road_01.wav / step_road_02.wav (pas sur piste/terre battue)
- desert_wind_loop.wav (vent désertique bouclable sans clic)
- colony_ambience_loop.wav (ambiance générateur/colonie bouclable sans clic)
"""

from __future__ import annotations

import argparse
import math
import random
import struct
import wave
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = REPO_ROOT / "packages" / "prime-client" / "assets" / "audio" / "sfx"
SAMPLE_RATE = 22050


def _write_wav_pcm16(path: Path, samples: list[float], sample_rate: int = SAMPLE_RATE) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = bytearray()
    for s in samples:
        clamped = max(-1.0, min(1.0, s))
        pcm.extend(struct.pack("<h", int(clamped * 32767.0)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(pcm))
    return path.stat().st_size


def _make_sand_step(seed: int) -> list[float]:
    rng = random.Random(seed)
    dur = 0.19
    n = int(SAMPLE_RATE * dur)
    out = [0.0] * n
    lp = 0.0
    hp_prev_in = 0.0
    hp_prev_out = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        white = rng.uniform(-1.0, 1.0)
        # Filtre passe-haut doux suivi passe-bas pour le crissement de grains de sable
        hp_prev_out = 0.88 * (hp_prev_out + white - hp_prev_in)
        hp_prev_in = white
        lp = lp + 0.34 * (hp_prev_out - lp)
        # Double attaque talon -> pointe + léger thud grave
        heel = math.exp(-((t - 0.025) / 0.022) ** 2)
        toe = 0.85 * math.exp(-((t - 0.082) / 0.045) ** 2)
        thud = math.sin(2.0 * math.pi * (88.0 - 25.0 * (t / dur)) * t) * math.exp(-t * 28.0) * 0.25
        fade_out = 1.0 if i < n - 300 else (n - i) / 300.0
        out[i] = (lp * (heel + toe) * 0.85 + thud) * fade_out
    return out


def _make_rock_step(seed: int) -> list[float]:
    rng = random.Random(seed)
    dur = 0.13
    n = int(SAMPLE_RATE * dur)
    out = [0.0] * n
    lp = 0.0
    f1 = 290.0 + rng.uniform(-15.0, 15.0)
    f2 = 640.0 + rng.uniform(-25.0, 25.0)
    for i in range(n):
        t = i / SAMPLE_RATE
        white = rng.uniform(-1.0, 1.0)
        lp = lp + 0.45 * (white - lp)
        click = (
            math.sin(2.0 * math.pi * f1 * t) * math.exp(-t * 46.0) * 0.45
            + math.sin(2.0 * math.pi * f2 * t) * math.exp(-t * 62.0) * 0.28
        )
        grit = lp * math.exp(-t * 32.0) * 0.42
        fade_out = 1.0 if i < n - 200 else (n - i) / 200.0
        out[i] = (click + grit) * fade_out
    return out


def _make_road_step(seed: int) -> list[float]:
    rng = random.Random(seed)
    dur = 0.16
    n = int(SAMPLE_RATE * dur)
    out = [0.0] * n
    lp = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        white = rng.uniform(-1.0, 1.0)
        lp = lp + 0.26 * (white - lp)
        env = math.exp(-t * 24.0) * (1.0 - math.exp(-t * 180.0))
        thump = math.sin(2.0 * math.pi * 118.0 * t) * math.exp(-t * 36.0) * 0.35
        gravel = lp * env * 0.72
        fade_out = 1.0 if i < n - 240 else (n - i) / 240.0
        out[i] = (gravel + thump) * fade_out
    return out


def _crossfade_loop(samples: list[float], fade_samples: int) -> list[float]:
    n = len(samples)
    f = min(fade_samples, n // 4)
    out = list(samples)
    for i in range(f):
        alpha = i / float(f)
        tail_idx = n - f + i
        out[i] = samples[i] * alpha + samples[tail_idx] * (1.0 - alpha)
    return out[: n - f]


def _make_desert_wind_loop(seed: int) -> list[float]:
    rng = random.Random(seed)
    dur = 4.5
    fade_samples = int(SAMPLE_RATE * 0.5)
    n = int(SAMPLE_RATE * dur) + fade_samples
    raw = [0.0] * n
    b0 = b1 = b2 = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        white = rng.uniform(-1.0, 1.0)
        # Bruit rose/brun doux
        b0 = 0.996 * b0 + white * 0.045
        b1 = 0.972 * b1 + white * 0.065
        b2 = 0.910 * b2 + white * 0.040
        pink = b0 + b1 * 0.55 + b2 * 0.25
        gust = 0.45 + 0.35 * math.sin(2.0 * math.pi * (t / 4.0) + 0.4) + 0.20 * math.sin(2.0 * math.pi * (t / 2.0) * 1.0)
        whistle = math.sin(2.0 * math.pi * (215.0 + 35.0 * math.sin(t * 1.4)) * t) * 0.018 * gust
        raw[i] = max(-0.85, min(0.85, pink * gust * 0.55 + whistle))
    return _crossfade_loop(raw, fade_samples)


def _make_colony_ambience_loop(seed: int) -> list[float]:
    rng = random.Random(seed)
    dur = 4.5
    fade_samples = int(SAMPLE_RATE * 0.5)
    n = int(SAMPLE_RATE * dur) + fade_samples
    raw = [0.0] * n
    lp = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        white = rng.uniform(-1.0, 1.0)
        lp = lp + 0.04 * (white - lp)
        hum = (
            math.sin(2.0 * math.pi * 60.0 * t) * 0.08
            + math.sin(2.0 * math.pi * 120.0 * t) * 0.04
            + math.sin(2.0 * math.pi * 180.0 * t) * 0.02
        )
        pulse = 0.85 + 0.15 * math.sin(2.0 * math.pi * 0.5 * t)
        raw[i] = (hum * pulse) + lp * 0.32
    return _crossfade_loop(raw, fade_samples)


def generate_all(out_dir: Path = DEFAULT_OUT_DIR) -> dict[str, int]:
    generators = {
        "step_sand_01.wav": _make_sand_step(101),
        "step_sand_02.wav": _make_sand_step(102),
        "step_rock_01.wav": _make_rock_step(201),
        "step_rock_02.wav": _make_rock_step(202),
        "step_road_01.wav": _make_road_step(301),
        "step_road_02.wav": _make_road_step(302),
        "desert_wind_loop.wav": _make_desert_wind_loop(401),
        "colony_ambience_loop.wav": _make_colony_ambience_loop(501),
    }
    sizes: dict[str, int] = {}
    for fname, samples in generators.items():
        sizes[fname] = _write_wav_pcm16(out_dir / fname, samples)
    return sizes


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Génère les WAV procéduraux de Prime Client.")
    p.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    args = p.parse_args(argv)
    sizes = generate_all(Path(args.out_dir))
    total = sum(sizes.values())
    for k, v in sizes.items():
        print(f"  [OK] {k}: {v} octets")
    print(f"Total généré : {len(sizes)} fichiers ({total / 1024.0:.1f} Ko) -> {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
