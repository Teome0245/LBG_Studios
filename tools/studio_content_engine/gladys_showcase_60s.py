#!/usr/bin/env python3
"""gladys_showcase_60s.py — Production Vidéo 61s 9:16 (6 Actes / 12 Plans Wan 2.2 TI2V 5B + Synthwave Orchestral Local).

Conçu pour produire un clip vertical > 60 s (éligible TikTok Creator Rewards & YouTube Shorts)
sans dérive d'identité sur RTX 3060 12 Go (.10:8188) :
- Réutilise les 2 premiers plans déjà rendus (Acte 1 : 0:00-0:10) si présents.
- Génère 5 ancres visuelles HD 9:16 variées (cadrages + palettes lumineuses cohérentes) à partir
  de l'image mascotte détourée (zéro damier, zéro bras coupés).
- Enchaîne 6 actes × 2 plans (12 plans totaux, 100 % résumable plan par plan).
- Synthétise localement (0 €) une bande-son synthwave / électro-orchestrale 120 BPM synchronisée
  sur les 6 actes (intro → pulse → thème → crescendo → symphonie → apothéose).
- Assemble le master final 1080×1920 30 fps H.264 + AAC 192 kbps (~61,2 s).
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import wave
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

CURRENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = CURRENT_DIR.parent.parent
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import gladys_cinematic_pipeline as gcp  # noqa: E402

DEFAULT_SRC_IMAGE = Path(
    "/home/lbg/.gemini/antigravity/brain/da7fbbad-a9e9-445c-9728-1fdfa0e19c4d/.user_uploaded/media_1796383653406_69e021a5.jpg"
)
EXISTING_ACT1_DIR = REPO_ROOT / "tools" / "studio_content_engine" / "output" / "showcases" / "start_9x16_clean_cyber_hero"
OUT_ROOT = REPO_ROOT / "tools" / "studio_content_engine" / "output" / "showcases" / "gladys_conductor_60s"

NEGATIVE_PROMPT = (
    "blurry, deformed hands, extra limbs, merged arms, distorted face, broken batons, "
    "text overlay, watermark, checkerboard, low quality, flickering, jump cut, mutated anatomy"
)

# 6 actes × 2 plans (A part de l'ancre HD propre, B enchaîne sur la dernière frame de A)
ACTS_STORYBOARD: list[dict[str, Any]] = [
    {
        "act": 1,
        "name": "eveil_push_in",
        "anchor": "act1_reuse",
        "shot_a": 1,
        "shot_b": 2,
        "prompt_a": "Existing Act 1 Shot 1",
        "prompt_b": "Existing Act 1 Shot 2",
    },
    {
        "act": 2,
        "name": "orchestration_holographique",
        "anchor": "anchor_act2_holo.png",
        "shot_a": 3,
        "shot_b": 4,
        "prompt_a": (
            "Vertical 9:16 stylized 2D/3D cyber-anime animation of the blue multi-armed robotic chibi conductor mascot "
            "hovering gracefully in a dark cyan holographic studio, smoothly conducting in rhythmic tempo with her batons, "
            "luminous cyan musical wave ribbons and glowing geometric equalizer arcs flowing around her arms, "
            "warm confident smile, subtle eye blink, crisp metallic shading, steady smooth camera, 24fps, no text"
        ),
        "prompt_b": (
            "Continuous vertical 9:16 stylized cyber-anime animation of the blue multi-armed robotic chibi conductor mascot "
            "continuing her smooth orchestral baton wave as glowing cyan sound waves expand in gentle rings behind her, "
            "slow subtle camera drift upward showcasing her expressive glowing eyes and sleek metallic armor, "
            "consistent six robotic arms and batons, silky smooth 24fps motion, no text"
        ),
    },
    {
        "act": 3,
        "name": "gros_plan_regard",
        "anchor": "anchor_act3_closeup.png",
        "shot_a": 5,
        "shot_b": 6,
        "prompt_a": (
            "Vertical 9:16 stylized cyber-anime close-up portrait of the blue robotic chibi conductor mascot, "
            "soft luminous cyan eyes blinking expressively with a cheerful mischievous smile, subtle gentle head tilt, "
            "shimmering cyan and electric-blue rim light gliding smoothly across her glossy dark blue hair and cheek armor, "
            "floating glowing dust motes in dark studio bokeh, very calm stable camera, crisp linework, 24fps, no text"
        ),
        "prompt_b": (
            "Continuous vertical 9:16 stylized cyber-anime close-up portrait of the blue robotic chibi conductor mascot, "
            "slow graceful camera pull-back revealing her raised robotic hands smoothly conducting with glowing cyan baton tips, "
            "radiant confident smile, sparkling cyan energy wisps drifting softly past her shoulders, "
            "consistent face and glossy metallic details, smooth 24fps animation, no text"
        ),
    },
    {
        "act": 4,
        "name": "crescendo_cyber",
        "anchor": "anchor_act4_crescendo.png",
        "shot_a": 7,
        "shot_b": 8,
        "prompt_a": (
            "Vertical 9:16 stylized cyber-anime animation of the blue multi-armed robotic chibi conductor mascot "
            "rising gently in an electric-blue and neon-violet cyber crescendo, her six robotic arms sweeping her batons "
            "in synchronized rhythmic harmony, bright glowing cyan and magenta holographic rings rotating smoothly beneath her, "
            "luminous rim light reflections on sleek dark armor, steady heroic framing, 24fps, no text"
        ),
        "prompt_b": (
            "Continuous vertical 9:16 stylized cyber-anime animation of the blue multi-armed robotic chibi conductor mascot "
            "at the peak of her cyber symphony, glowing violet and cyan light ribbons orbiting smoothly around her silhouette, "
            "slow cinematic push-in highlighting her radiant cyan eyes and joyful confident expression, "
            "consistent robotic arms and batons, fluid 24fps motion, no text"
        ),
    },
    {
        "act": 5,
        "name": "symphonie_particules",
        "anchor": "anchor_act5_symphony.png",
        "shot_a": 9,
        "shot_b": 10,
        "prompt_a": (
            "Vertical 9:16 stylized cyber-anime animation of the blue multi-armed robotic chibi conductor mascot "
            "surrounded by a shimmering constellation of glowing cyan and soft gold holographic light particles, "
            "graceful rhythmic conducting gestures guiding streams of luminous data orbs across the dark studio, "
            "gentle floating hover, expressive smiling face, crisp cel-metallic shading, smooth 24fps, no text"
        ),
        "prompt_b": (
            "Continuous vertical 9:16 stylized cyber-anime animation of the blue multi-armed robotic chibi conductor mascot "
            "weaving glowing cyan light streams in smooth circular arcs around her with poised baton movements, "
            "gentle floating camera glide with rich atmospheric cyber bokeh and subtle lens bloom, "
            "consistent multi-arm anatomy and sleek metallic sheen, 24fps, no text"
        ),
    },
    {
        "act": 6,
        "name": "apotheose_finale",
        "anchor": "anchor_act6_finale.png",
        "shot_a": 11,
        "shot_b": 12,
        "prompt_a": (
            "Vertical 9:16 stylized cyber-anime animation of the blue multi-armed robotic chibi conductor mascot "
            "hovering serenely above radiant glowing cyan rings in a sleek dark studio, graceful finale conducting gesture "
            "as luminous cyan aurora arcs settle calmly around her, radiant confident smile and natural eye blink, "
            "crisp high-contrast studio lighting, smooth 24fps, no text"
        ),
        "prompt_b": (
            "Continuous vertical 9:16 stylized cyber-anime animation of the blue multi-armed robotic chibi conductor mascot "
            "bringing her batons gently back to her poised iconic conductor stance as glowing cyan particles softly fade "
            "into tranquil dark studio space, warm triumphant smile toward the camera, calm lingering hover, "
            "consistent clean silhouette and armor details, smooth 24fps, no text"
        ),
    },
]


def extract_clean_mascot_rgba(src_path: Path) -> Image.Image:
    """Détoure proprement la mascotte (supprime le damier gris/blanc + filigrane, garde les yeux cyan intacts)."""
    im = Image.open(src_path).convert("RGB")
    arr = np.array(im, dtype=np.int16)
    h, w, _ = arr.shape
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    chroma = maxc - minc
    is_bg_cand = (minc >= 180) & (chroma <= 24)

    visited = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        if is_bg_cand[0, x]:
            visited[0, x] = True
            q.append((0, x))
        if is_bg_cand[h - 1, x]:
            visited[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if is_bg_cand[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            q.append((y, 0))
        if is_bg_cand[y, w - 1] and not visited[y, w - 1]:
            visited[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and is_bg_cand[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    interior_checker = (minc >= 215) & (chroma <= 12) & (~visited)
    bg_mask = visited | interior_checker

    alpha = (~bg_mask).astype(np.uint8) * 255
    alpha_im = Image.fromarray(alpha, mode="L")
    alpha_im = alpha_im.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.8))

    fg = im.convert("RGBA")
    fg.putalpha(alpha_im)
    bbox = fg.getbbox()
    return fg.crop(bbox) if bbox else fg


def _render_anchor(
    fg: Image.Image,
    out_path: Path,
    *,
    scale_width_ratio: float = 0.90,
    center_y_ratio: float = 0.46,
    bg_core_rgb: tuple[int, int, int] = (17, 54, 98),
    bg_edge_rgb: tuple[int, int, int] = (7, 12, 26),
    ring_rgb: tuple[int, int, int] = (0, 229, 255),
    accent_rgb: tuple[int, int, int] = (56, 189, 248),
    glow_rgb: tuple[int, int, int] = (0, 229, 255),
    glow_strength: float = 0.44,
    particles_seed: int = 10,
    particles_count: int = 32,
    draw_platform: bool = True,
    draw_equalizer: bool = False,
    tint_fg: tuple[float, float, float] | None = None,
) -> Path:
    W, H = 1024, 1792
    yy, xx = np.mgrid[0:H, 0:W]
    cx_bg, cy_bg = W * 0.5, H * center_y_ratio
    dist = np.sqrt(((xx - cx_bg) / (W * 0.68)) ** 2 + ((yy - cy_bg) / (H * 0.44)) ** 2)
    glow = np.clip(1.0 - dist, 0.0, 1.0) ** 2.0

    bg_r = np.clip(bg_edge_rgb[0] + glow * (bg_core_rgb[0] - bg_edge_rgb[0]), 0, 255).astype(np.uint8)
    bg_g = np.clip(bg_edge_rgb[1] + glow * (bg_core_rgb[1] - bg_edge_rgb[1]), 0, 255).astype(np.uint8)
    bg_b = np.clip(bg_edge_rgb[2] + glow * (bg_core_rgb[2] - bg_edge_rgb[2]), 0, 255).astype(np.uint8)
    bg = Image.fromarray(np.stack([bg_r, bg_g, bg_b], axis=-1), mode="RGB").convert("RGBA")

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    cy_px = int(H * center_y_ratio)
    for rad, a in [(340, 48), (420, 30), (500, 18)]:
        draw.ellipse((W // 2 - rad, cy_px - rad, W // 2 + rad, cy_px + rad), outline=(*ring_rgb, a), width=3)

    if draw_equalizer:
        # Subtiles ondes holographiques d'orchestre derrière les baguettes
        for y_off, amp, col in [(-140, 34, ring_rgb), (0, 48, accent_rgb), (140, 28, ring_rgb)]:
            pts = []
            for x in range(40, W - 40, 16):
                t = (x / W) * math.pi * 4.0
                y = cy_px + y_off + int(math.sin(t) * amp * math.sin((x / W) * math.pi))
                pts.append((x, y))
            draw.line(pts, fill=(*col, 72), width=4)

    if draw_platform:
        plat_y = int(H * 0.78)
        draw.ellipse((W // 2 - 360, plat_y - 58, W // 2 + 360, plat_y + 58), outline=(*ring_rgb, 95), width=5)
        draw.ellipse((W // 2 - 270, plat_y - 42, W // 2 + 270, plat_y + 42), outline=(*accent_rgb, 65), width=3)
        draw.ellipse((W // 2 - 180, plat_y - 26, W // 2 + 180, plat_y + 26), outline=(*ring_rgb, 45), width=2)

    rng = np.random.default_rng(particles_seed)
    for _ in range(particles_count):
        px_p = int(rng.integers(50, W - 50))
        py_p = int(rng.integers(140, H - 180))
        rad_p = int(rng.integers(3, 10))
        col_p = ring_rgb if rng.random() > 0.35 else accent_rgb
        alpha_p = int(rng.integers(55, 155))
        draw.ellipse((px_p - rad_p, py_p - rad_p, px_p + rad_p, py_p + rad_p), fill=(*col_p, alpha_p))

    overlay = overlay.filter(ImageFilter.GaussianBlur(2.2))
    bg = Image.alpha_composite(bg, overlay)

    fg_work = fg.copy()
    if tint_fg is not None:
        r_ch, g_ch, b_ch, a_ch = fg_work.split()
        r_ch = r_ch.point(lambda v: min(255, int(v * tint_fg[0])))
        g_ch = g_ch.point(lambda v: min(255, int(v * tint_fg[1])))
        b_ch = b_ch.point(lambda v: min(255, int(v * tint_fg[2])))
        fg_work = Image.merge("RGBA", (r_ch, g_ch, b_ch, a_ch))
        fg_work = ImageEnhance.Contrast(fg_work).enhance(1.05)

    target_w = int(W * scale_width_ratio)
    scale = target_w / fg_work.width
    new_w = int(fg_work.width * scale)
    new_h = int(fg_work.height * scale)
    fg_resized = fg_work.resize((new_w, new_h), Image.Resampling.LANCZOS)

    px = (W - new_w) // 2
    py = int(H * center_y_ratio - new_h * 0.48)

    glow_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    alpha_mask = fg_resized.split()[3]
    sil = Image.new("RGBA", (new_w, new_h), (*glow_rgb, 115))
    sil.putalpha(alpha_mask.point(lambda p: int(p * glow_strength)))
    glow_layer.paste(sil, (px, py))
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(26))

    bg = Image.alpha_composite(bg, glow_layer)
    bg.alpha_composite(fg_resized, (px, py))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bg.convert("RGB").save(out_path, format="PNG")
    return out_path


def build_all_anchors(src_image: Path, anchors_dir: Path) -> dict[str, Path]:
    """Génère les 5 ancres HD 9:16 propres pour les Actes 2 à 6."""
    fg = extract_clean_mascot_rgba(src_image)
    anchors_dir.mkdir(parents=True, exist_ok=True)
    built: dict[str, Path] = {}

    # Acte 2 : Plan moyen large + ondes holographiques cyan
    built["anchor_act2_holo.png"] = _render_anchor(
        fg,
        anchors_dir / "anchor_act2_holo.png",
        scale_width_ratio=0.88,
        center_y_ratio=0.45,
        bg_core_rgb=(12, 66, 110),
        bg_edge_rgb=(5, 11, 24),
        ring_rgb=(0, 240, 255),
        accent_rgb=(34, 211, 238),
        glow_rgb=(0, 235, 255),
        glow_strength=0.48,
        particles_seed=22,
        particles_count=36,
        draw_platform=True,
        draw_equalizer=True,
    )

    # Acte 3 : Gros plan portrait visage/yeux + haut des épaules (zoom naturel jusqu'au bas du cadre, zéro ligne de coupe)
    built["anchor_act3_closeup.png"] = _render_anchor(
        fg,
        anchors_dir / "anchor_act3_closeup.png",
        scale_width_ratio=1.62,
        center_y_ratio=0.72,
        bg_core_rgb=(18, 52, 112),
        bg_edge_rgb=(6, 10, 22),
        ring_rgb=(56, 189, 248),
        accent_rgb=(129, 140, 248),
        glow_rgb=(0, 229, 255),
        glow_strength=0.50,
        particles_seed=33,
        particles_count=42,
        draw_platform=False,
        draw_equalizer=False,
    )

    # Acte 4 : Crescendo bleu électrique + violet/magenta
    built["anchor_act4_crescendo.png"] = _render_anchor(
        fg,
        anchors_dir / "anchor_act4_crescendo.png",
        scale_width_ratio=0.92,
        center_y_ratio=0.43,
        bg_core_rgb=(54, 28, 120),
        bg_edge_rgb=(9, 8, 28),
        ring_rgb=(192, 132, 252),
        accent_rgb=(0, 229, 255),
        glow_rgb=(168, 85, 247),
        glow_strength=0.56,
        particles_seed=44,
        particles_count=55,
        draw_platform=True,
        draw_equalizer=True,
        tint_fg=(1.06, 0.98, 1.08),
    )

    # Acte 5 : Symphonie de particules cyan & or/bleu
    built["anchor_act5_symphony.png"] = _render_anchor(
        fg,
        anchors_dir / "anchor_act5_symphony.png",
        scale_width_ratio=0.90,
        center_y_ratio=0.47,
        bg_core_rgb=(16, 60, 108),
        bg_edge_rgb=(6, 12, 26),
        ring_rgb=(0, 229, 255),
        accent_rgb=(251, 191, 36),
        glow_rgb=(56, 189, 248),
        glow_strength=0.48,
        particles_seed=55,
        particles_count=85,
        draw_platform=True,
        draw_equalizer=False,
    )

    # Acte 6 : Apothéose & retour vers la silhouette iconique (boucle fluide vers 0:00)
    built["anchor_act6_finale.png"] = _render_anchor(
        fg,
        anchors_dir / "anchor_act6_finale.png",
        scale_width_ratio=0.92,
        center_y_ratio=0.46,
        bg_core_rgb=(17, 58, 104),
        bg_edge_rgb=(7, 12, 26),
        ring_rgb=(0, 229, 255),
        accent_rgb=(125, 211, 252),
        glow_rgb=(0, 229, 255),
        glow_strength=0.52,
        particles_seed=66,
        particles_count=40,
        draw_platform=True,
        draw_equalizer=False,
    )
    return built


def _midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def _one_pole_lowpass(sig: np.ndarray, cutoff_hz: float, sr: int) -> np.ndarray:
    """Filtre passe-bas analogique simple (vectorisé via blocs courts pour rester rapide en numpy pur)."""
    # Approximation FFT douce sans artefact de bloc : filtre fréquentiel lisse en bande de base
    n = len(sig)
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    spec = np.fft.rfft(sig)
    # Pente douce 12 dB/oct
    resp = 1.0 / np.sqrt(1.0 + (freqs / max(40.0, cutoff_hz)) ** 4)
    return np.fft.irfft(spec * resp, n=n)


def build_synthwave_orchestral_61s(out_wav: Path, duration_s: float = 61.5, sr: int = 44100) -> Path:
    """Synthétise une bande-son synthwave / électro-orchestrale 120 BPM stéréo calibrée sur les 6 actes (0 €)."""
    n_samples = int(duration_s * sr)
    t = np.arange(n_samples, dtype=np.float64) / sr
    bpm = 120.0
    beat_s = 60.0 / bpm  # 0.5 s / beat, 2.0 s / bar (4 beats)

    left = np.zeros(n_samples, dtype=np.float64)
    right = np.zeros(n_samples, dtype=np.float64)

    # Progression héroïque (Am - F - C - G) avec modulation crescendo sur l'Acte 4 (30-46s : Dm - Bb - F - C)
    # Chaque accord dure 1 mesure = 2.0 s -> 31 mesures couvrent 62 s
    chords_main = [
        (45, [57, 60, 64, 69]),  # Am
        (41, [53, 57, 60, 65]),  # F
        (48, [55, 60, 64, 67]),  # C
        (43, [55, 59, 62, 67]),  # G
    ]
    chords_crescendo = [
        (50, [57, 62, 65, 69]),  # Dm
        (46, [53, 58, 62, 65]),  # Bb
        (41, [53, 57, 60, 65]),  # F
        (48, [55, 60, 64, 67]),  # C
    ]

    # 1. Nappes orchestrales Strings stéréo chaudes (Actes 1 → 6, ouverture dynamique)
    pad_l = np.zeros(n_samples, dtype=np.float64)
    pad_r = np.zeros(n_samples, dtype=np.float64)
    bar_s = 2.0
    n_bars = int(math.ceil(duration_s / bar_s))
    for b in range(n_bars):
        start_s = b * bar_s
        i0 = int(start_s * sr)
        i1 = min(n_samples, int((start_s + bar_s + 0.15) * sr))
        if i0 >= n_samples:
            break
        seg_t = np.arange(i1 - i0, dtype=np.float64) / sr
        prog = chords_crescendo if (15 <= b < 23) else chords_main
        _, notes = prog[b % 4]

        # Enveloppe douce d'archet
        atk = np.clip(seg_t / 0.35, 0.0, 1.0)
        rel = np.clip((bar_s + 0.15 - seg_t) / 0.28, 0.0, 1.0)
        env = atk * rel

        # Intensité par acte
        act_gain = 0.22
        if start_s >= 10.0:
            act_gain = 0.30
        if start_s >= 28.0:
            act_gain = 0.40
        if start_s >= 52.0:
            act_gain = 0.26

        for idx_n, midi in enumerate(notes):
            f0 = _midi_to_hz(midi)
            # 3 voix légèrement désaccordées = texture strings symphonique
            v1 = np.sin(2 * np.pi * f0 * seg_t) + 0.35 * np.sin(4 * np.pi * f0 * seg_t) + 0.15 * np.sin(6 * np.pi * f0 * seg_t)
            v2 = np.sin(2 * np.pi * (f0 * 1.0035) * seg_t + 0.7) + 0.3 * np.sin(4 * np.pi * (f0 * 1.0035) * seg_t)
            v3 = np.sin(2 * np.pi * (f0 * 0.9965) * seg_t + 1.9) + 0.3 * np.sin(4 * np.pi * (f0 * 0.9965) * seg_t)
            pan = 0.35 + 0.30 * (idx_n / max(1, len(notes) - 1))
            pad_l[i0:i1] += env * act_gain * (0.5 * v1 + 0.5 * v2) * (1.0 - pan * 0.4) * 0.22
            pad_r[i0:i1] += env * act_gain * (0.5 * v1 + 0.5 * v3) * (0.6 + pan * 0.4) * 0.22

    pad_l = _one_pole_lowpass(pad_l, 2200.0, sr)
    pad_r = _one_pole_lowpass(pad_r, 2200.0, sr)
    left += pad_l
    right += pad_r

    # 2. Basse Synthwave 8e de note (entre à 8 s, monte à 30 s, retombe à 54 s)
    bass = np.zeros(n_samples, dtype=np.float64)
    step_s = beat_s / 2.0  # 0.25 s (croches)
    n_steps = int(duration_s / step_s)
    for s_idx in range(n_steps):
        st = s_idx * step_s
        if st < 8.0 or st > 56.0:
            continue
        i0 = int(st * sr)
        i1 = min(n_samples, int((st + step_s) * sr))
        seg_t = np.arange(i1 - i0, dtype=np.float64) / sr
        bar_idx = int(st // bar_s)
        prog = chords_crescendo if (15 <= bar_idx < 23) else chords_main
        root_midi, _ = prog[bar_idx % 4]
        octave_bump = 12 if (s_idx % 4 == 2 and st >= 28.0) else 0
        f_b = _midi_to_hz(root_midi - 12 + octave_bump)
        # Sawtooth band-limited (somme d'harmoniques)
        saw = (
            np.sin(2 * np.pi * f_b * seg_t)
            + 0.50 * np.sin(4 * np.pi * f_b * seg_t)
            + 0.30 * np.sin(6 * np.pi * f_b * seg_t)
            + 0.18 * np.sin(8 * np.pi * f_b * seg_t)
        )
        env = np.exp(-seg_t * 10.5) * np.clip(seg_t / 0.008, 0.0, 1.0)
        intensity = 0.24 if st < 28.0 else (0.34 if st < 50.0 else 0.20)
        bass[i0:i1] += saw * env * intensity

    bass = _one_pole_lowpass(bass, 650.0, sr)
    left += bass
    right += bass

    # 3. Arpège cristallin « Baguettes de Chef d'Orchestre » (cloches FM douces)
    arp_l = np.zeros(n_samples, dtype=np.float64)
    arp_r = np.zeros(n_samples, dtype=np.float64)
    arp_step = beat_s / 2.0
    arp_pattern = [0, 1, 2, 3, 2, 1, 3, 2]
    for s_idx in range(n_steps):
        st = s_idx * arp_step
        if st < 2.0 or st > 58.5:
            continue
        i0 = int(st * sr)
        i1 = min(n_samples, int((st + 0.55) * sr))
        seg_t = np.arange(i1 - i0, dtype=np.float64) / sr
        bar_idx = int(st // bar_s)
        prog = chords_crescendo if (15 <= bar_idx < 23) else chords_main
        _, notes = prog[bar_idx % 4]
        midi_note = notes[arp_pattern[s_idx % len(arp_pattern)]] + 12
        f_a = _midi_to_hz(midi_note)
        # Pluck FM cristallin
        mod = 1.4 * np.exp(-seg_t * 14.0) * np.sin(2 * np.pi * (f_a * 2.0) * seg_t)
        bell = np.sin(2 * np.pi * f_a * seg_t + mod) * np.exp(-seg_t * 6.5) * np.clip(seg_t / 0.006, 0.0, 1.0)
        gain = 0.11 if st < 20.0 else (0.15 if st < 50.0 else 0.10)
        pan_l = 0.72 if (s_idx % 2 == 0) else 0.35
        pan_r = 0.35 if (s_idx % 2 == 0) else 0.72
        arp_l[i0:i1] += bell * gain * pan_l
        arp_r[i0:i1] += bell * gain * pan_r

    left += arp_l
    right += arp_r

    # 4. Percussions électro-cinéma (Kick sur les temps dès 10 s, Snare douce dès 20 s, Hi-hat léger 30-50 s)
    rng = np.random.default_rng(2026)
    n_beats = int(duration_s / beat_s)
    for b_idx in range(n_beats):
        bt = b_idx * beat_s
        if bt < 10.0 or bt > 54.0:
            continue
        # Kick
        i0 = int(bt * sr)
        i1 = min(n_samples, i0 + int(0.18 * sr))
        kt = np.arange(i1 - i0, dtype=np.float64) / sr
        k_freq = 48.0 + 115.0 * np.exp(-kt * 32.0)
        k_phase = 2.0 * np.pi * np.cumsum(k_freq) / sr
        kick = np.sin(k_phase) * np.exp(-kt * 16.0) * (0.36 if bt >= 28.0 else 0.25)
        left[i0:i1] += kick
        right[i0:i1] += kick

        # Snare / Clap cinéma sur les temps 2 et 4 (dès 20 s)
        if bt >= 20.0 and (b_idx % 2 == 1):
            s1 = min(n_samples, i0 + int(0.16 * sr))
            st_arr = np.arange(s1 - i0, dtype=np.float64) / sr
            noise = rng.standard_normal(s1 - i0)
            snare = (0.7 * noise + 0.3 * np.sin(2 * np.pi * 195.0 * st_arr)) * np.exp(-st_arr * 22.0)
            snare = _one_pole_lowpass(snare, 4200.0, sr) * (0.14 if bt >= 28.0 else 0.09)
            left[i0:s1] += snare
            right[i0:s1] += snare

    # Enveloppe globale fade-in 0.5s / fade-out 2.2s + soft limiter tanh
    fade_in = np.clip(t / 0.5, 0.0, 1.0)
    fade_out = np.clip((duration_s - t) / 2.2, 0.0, 1.0)
    master_env = fade_in * fade_out
    left = np.tanh(left * master_env * 1.15) * 0.88
    right = np.tanh(right * master_env * 1.15) * 0.88

    stereo = np.stack([left, right], axis=-1)
    pcm16 = np.clip(stereo * 32767.0, -32768, 32767).astype(np.int16)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    return out_wav


def _probe_duration(path: Path) -> float:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        return float(proc.stdout.strip())
    except Exception:
        return 5.0


def stitch_60s_master(shot_paths: list[Path], audio_wav: Path, final_mp4: Path) -> dict[str, Any]:
    """Assemble les 12 plans en 1080×1920 30 fps H.264 avec xfade 0.20s entre actes + piste synthwave 61s."""
    # 1. Normaliser chaque plan en 1080x1920 30fps strict (sans perte de sync xfade)
    norm_dir = final_mp4.parent / "_norm_shots"
    norm_dir.mkdir(parents=True, exist_ok=True)
    norm_files: list[Path] = []
    durations: list[float] = []

    for idx, sp in enumerate(shot_paths, start=1):
        nf = norm_dir / f"norm_{idx:02d}.mp4"
        cmd_norm = [
            "ffmpeg",
            "-y",
            "-i",
            str(sp),
            "-vf",
            "fps=30,scale=1080:1920:flags=lanczos:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,format=yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "16",
            "-an",
            str(nf),
        ]
        p = subprocess.run(cmd_norm, capture_output=True, text=True, check=False)
        if p.returncode != 0 or not nf.is_file():
            return {"ok": False, "error": f"Normalisation plan {idx} échouée : {p.stderr[-300:]}"}
        norm_files.append(nf)
        durations.append(_probe_duration(nf))

    # 2. Concaténer chaque acte (paire A+B sans coupure) puis xfade 0.20s entre les 6 actes
    act_files: list[Path] = []
    act_durs: list[float] = []
    for act_i in range(0, len(norm_files), 2):
        af = norm_dir / f"act_{act_i // 2 + 1:02d}.mp4"
        f_a = norm_files[act_i]
        f_b = norm_files[act_i + 1]
        cmd_act = [
            "ffmpeg",
            "-y",
            "-i",
            str(f_a),
            "-i",
            str(f_b),
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "16",
            "-an",
            str(af),
        ]
        p = subprocess.run(cmd_act, capture_output=True, text=True, check=False)
        if p.returncode != 0 or not af.is_file():
            return {"ok": False, "error": f"Concat acte {act_i // 2 + 1} échoué : {p.stderr[-300:]}"}
        act_files.append(af)
        act_durs.append(_probe_duration(af))

    # 3. Chaîne xfade=fade 0.20s entre les 6 actes + mixage audio AAC 192 kbps
    fade_d = 0.20
    inputs: list[str] = []
    for af in act_files:
        inputs.extend(["-i", str(af)])
    inputs.extend(["-i", str(audio_wav)])
    audio_idx = len(act_files)

    filter_parts: list[str] = []
    prev_label = "[0:v]"
    offset = act_durs[0] - fade_d
    for i in range(1, len(act_files)):
        out_label = f"[vx{i}]" if i < len(act_files) - 1 else "[vfinal]"
        filter_parts.append(
            f"{prev_label}[{i}:v]xfade=transition=fade:duration={fade_d:.3f}:offset={offset:.3f}{out_label}"
        )
        prev_label = out_label
        offset += act_durs[i] - fade_d

    total_v_dur = sum(act_durs) - fade_d * (len(act_files) - 1)
    filter_parts.append(
        f"[{audio_idx}:a]atrim=0:{total_v_dur:.3f},afade=t=in:st=0:d=0.4,afade=t=out:st={max(0.0, total_v_dur - 2.0):.3f}:d=2.0[afinal]"
    )

    cmd_final = [
        "ffmpeg",
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[vfinal]",
        "-map",
        "[afinal]",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "44100",
        "-movflags",
        "+faststart",
        str(final_mp4),
    ]
    p_fin = subprocess.run(cmd_final, capture_output=True, text=True, check=False)
    if p_fin.returncode != 0 or not final_mp4.is_file():
        return {"ok": False, "error": f"Assemblage final 60s échoué : {p_fin.stderr[-400:]}"}

    return {
        "ok": True,
        "final_mp4": str(final_mp4),
        "duration_s": round(_probe_duration(final_mp4), 2),
        "size_mb": round(final_mp4.stat().st_size / (1024 * 1024), 2),
    }


def run_60s_production(
    src_image: Path = DEFAULT_SRC_IMAGE,
    out_dir: Path = OUT_ROOT,
    steps: int = 20,
    frames_per_shot: int = 125,
    prepare_only: bool = False,
    base_url: str = gcp.COMFYUI_URL,
) -> dict[str, Any]:
    """Orchestre les 6 actes (12 plans) + musique 61s + montage final 1080×1920 30 fps (100 % résumable)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    anchors_dir = out_dir / "anchors"
    shots_dir = out_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    anchors = build_all_anchors(src_image, anchors_dir)
    audio_wav = out_dir / "gladys_symphony_61s.wav"
    build_synthwave_orchestral_61s(audio_wav, duration_s=62.5)

    # Réutiliser Acte 1 (shot_01 + shot_02) déjà validés s'ils existent
    for idx in (1, 2):
        dst = shots_dir / f"shot_{idx:02d}.mp4"
        src_existing = EXISTING_ACT1_DIR / f"shot_{idx:02d}_raw.mp4"
        if not dst.is_file() and src_existing.is_file() and src_existing.stat().st_size > 100_000:
            shutil.copy2(src_existing, dst)
            print(f"[REUSE] Copie Acte 1 Plan {idx:02d} : {dst}", flush=True)

    if prepare_only:
        return {
            "ok": True,
            "mode": "prepare_only",
            "anchors": {k: str(v) for k, v in anchors.items()},
            "audio_wav": str(audio_wav),
            "audio_size_mb": round(audio_wav.stat().st_size / (1024 * 1024), 2),
            "reused_act1": [(shots_dir / f"shot_{i:02d}.mp4").is_file() for i in (1, 2)],
        }

    caps = gcp.detect_comfyui_capabilities(base_url=base_url)
    if not caps.get("online") or "wan22_ti2v" not in caps.get("ready_backends", []):
        return {"ok": False, "error": "ComfyUI (.10:8188) ou Wan 2.2 TI2V indisponible.", "capabilities": caps}

    matched_w = caps["backends"]["wan22_ti2v"]["matched_weights"]
    unet_name = matched_w.get("diffusion_models", "wan2.2_ti2v_5B_fp16.safetensors")
    clip_name = matched_w.get("text_encoders", "umt5_xxl_fp8_e4m3fn_scaled.safetensors")
    vae_name = matched_w.get("vaes", "wan2.2_vae.safetensors")

    f_aligned = gcp._align_wan_frames(frames_per_shot)
    all_shots: list[Path] = []

    for act in ACTS_STORYBOARD:
        act_num = act["act"]
        s_a = shots_dir / f"shot_{act['shot_a']:02d}.mp4"
        s_b = shots_dir / f"shot_{act['shot_b']:02d}.mp4"

        if act_num == 1 and s_a.is_file() and s_b.is_file():
            print(f"[SKIP] Acte 1 déjà prêt ({s_a.name}, {s_b.name})", flush=True)
            all_shots.extend([s_a, s_b])
            continue

        anchor_path = anchors[act["anchor"]]

        # --- Plan A (ancre HD propre) ---
        if not (s_a.is_file() and s_a.stat().st_size > 100_000):
            print(f"[ACT {act_num} / Plan {act['shot_a']:02d}] Upload ancre {anchor_path.name}...", flush=True)
            up_a = gcp.upload_media_to_comfyui(anchor_path, base_url=base_url, subfolder="gladys_60s")
            if not up_a.get("ok"):
                return {"ok": False, "error": up_a.get("error")}
            img_a = f"{up_a['subfolder']}/{up_a['name']}" if up_a.get("subfolder") else up_a["name"]
            wf_a = gcp.build_wan22_ti2v_workflow(
                prompt=act["prompt_a"],
                negative_prompt=NEGATIVE_PROMPT,
                start_image_name=img_a,
                unet_name=unet_name,
                clip_name=clip_name,
                vae_name=vae_name,
                width=512,
                height=896,
                frames=f_aligned,
                steps=steps,
                cfg=5.0,
                shift=8.0,
                seed=100 + act["shot_a"] * 17,
                filename_prefix=f"video/gladys60_shot_{act['shot_a']:02d}",
            )
            (shots_dir / f"shot_{act['shot_a']:02d}.json").write_text(json.dumps(wf_a, indent=2), encoding="utf-8")
            sub_a = gcp.trigger_workflow(workflow_graph=wf_a, base_url=base_url)
            if not sub_a.get("ok"):
                return {"ok": False, "error": f"Plan {act['shot_a']:02d} submit error: {sub_a.get('error')}"}
            print(f"[ACT {act_num} / Plan {act['shot_a']:02d}] En cours GPU (prompt_id={sub_a['prompt_id']})...", flush=True)
            dl_a = gcp.wait_for_comfyui_video(str(sub_a["prompt_id"]), s_a, base_url=base_url, timeout_s=1200.0)
            if not dl_a.get("ok"):
                return {"ok": False, "error": dl_a.get("error")}
            print(f"[OK] Plan {act['shot_a']:02d} terminé ({round(s_a.stat().st_size / 1024, 1)} Ko)", flush=True)
        else:
            print(f"[SKIP] Plan {act['shot_a']:02d} déjà présent", flush=True)

        # --- Plan B (enchaîné sur la dernière frame du Plan A) ---
        if not (s_b.is_file() and s_b.stat().st_size > 100_000):
            last_png = shots_dir / f"shot_{act['shot_a']:02d}_lastframe.png"
            if not gcp._extract_last_frame(s_a, last_png):
                return {"ok": False, "error": f"Extraction dernière frame Plan {act['shot_a']:02d} échouée"}
            up_b = gcp.upload_media_to_comfyui(last_png, base_url=base_url, subfolder="gladys_60s")
            if not up_b.get("ok"):
                return {"ok": False, "error": up_b.get("error")}
            img_b = f"{up_b['subfolder']}/{up_b['name']}" if up_b.get("subfolder") else up_b["name"]
            wf_b = gcp.build_wan22_ti2v_workflow(
                prompt=act["prompt_b"],
                negative_prompt=NEGATIVE_PROMPT,
                start_image_name=img_b,
                unet_name=unet_name,
                clip_name=clip_name,
                vae_name=vae_name,
                width=512,
                height=896,
                frames=f_aligned,
                steps=steps,
                cfg=5.0,
                shift=8.0,
                seed=100 + act["shot_b"] * 17,
                filename_prefix=f"video/gladys60_shot_{act['shot_b']:02d}",
            )
            (shots_dir / f"shot_{act['shot_b']:02d}.json").write_text(json.dumps(wf_b, indent=2), encoding="utf-8")
            sub_b = gcp.trigger_workflow(workflow_graph=wf_b, base_url=base_url)
            if not sub_b.get("ok"):
                return {"ok": False, "error": f"Plan {act['shot_b']:02d} submit error: {sub_b.get('error')}"}
            print(f"[ACT {act_num} / Plan {act['shot_b']:02d}] En cours GPU (prompt_id={sub_b['prompt_id']})...", flush=True)
            dl_b = gcp.wait_for_comfyui_video(str(sub_b["prompt_id"]), s_b, base_url=base_url, timeout_s=1200.0)
            if not dl_b.get("ok"):
                return {"ok": False, "error": dl_b.get("error")}
            print(f"[OK] Plan {act['shot_b']:02d} terminé ({round(s_b.stat().st_size / 1024, 1)} Ko)", flush=True)
        else:
            print(f"[SKIP] Plan {act['shot_b']:02d} déjà présent", flush=True)

        all_shots.extend([s_a, s_b])

    final_mp4 = out_dir / "gladys_conductor_showcase_61s_1080x1920.mp4"
    print("[MONTAGE] Assemblage final 61s 1080×1920 30fps + audio synthwave orchestral...", flush=True)
    stitched = stitch_60s_master(all_shots, audio_wav, final_mp4)
    stitched["audio_wav"] = str(audio_wav)
    stitched["shots_count"] = len(all_shots)
    return stitched


def main() -> int:
    parser = argparse.ArgumentParser(description="Vitrine 61s 9:16 Gladys Conductor (6 Actes Wan 2.2 + Synthwave)")
    parser.add_argument("--src-image", type=Path, default=DEFAULT_SRC_IMAGE)
    parser.add_argument("--out-dir", type=Path, default=OUT_ROOT)
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--frames-per-shot", type=int, default=125)
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()

    res = run_60s_production(
        src_image=args.src_image,
        out_dir=args.out_dir,
        steps=args.steps,
        frames_per_shot=args.frames_per_shot,
        prepare_only=args.prepare_only,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False), flush=True)
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
