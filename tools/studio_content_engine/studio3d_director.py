#!/usr/bin/env python3
"""studio3d_director.py — Réalisateur automatique de clips & micro-sketchs 3D Godot (0 €).

Relie `micro_sketch_builder.py` (scénarios 8 plans / 25s) au moteur natif
`packages/avatar-studio-godot/` (multi-acteurs VRM, props, lumières, caméras posées,
marche IK, `--storyboard` + Movie Maker + encodage MP4 `ffmpeg` prêt TikTok/Shorts).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

CURRENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = CURRENT_DIR.parent.parent
GODOT_PROJECT_DIR = REPO_ROOT / "packages" / "avatar-studio-godot"
DIRECTOR_OUT_DIR = CURRENT_DIR / "output" / "studio3d_shoots"

if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

from gladys_avatar_studio_control import send_studio_command  # noqa: E402
from micro_sketch_builder import PRESET_MICRO_SKETCHES  # noqa: E402

STUDIO_SHOWCASE_PRESETS: dict[str, dict[str, Any]] = {
    "villa_showcase": {
        "title": "Lia visite la Terrasse Villa 3D · Godot 4.6 🌴✨",
        "stage": "villa_terrace",
        "avatar": "Lia_NeonEcho.vrm",
        "secondary_avatar": "",
        "hashtags": "#Godot4 #Avatar3D #LBGStudios #VRM #Shorts",
        "props": [
            {"source": "builtin:armchair", "name": "Fauteuil Villa", "x": 1.4, "y": 0.0, "z": -0.5, "yaw_deg": -28.0, "scale": 1.0},
            {"source": "builtin:plant", "name": "Plante Terrasse", "x": -1.6, "y": 0.0, "z": -0.8, "yaw_deg": 0.0, "scale": 1.15},
        ],
        "lighting": {"key_energy": 1.45, "ambient_energy": 0.72, "key_color": "#fff4df"},
        "shots": [
            {"start": 0.0, "end": 3.5, "cam_preset": "shot1_34", "actor_idx": 0, "from_pos": [-1.2, 0.6], "to_pos": [0.0, 0.2], "pose": "walk", "expression": "idol"},
            {"start": 3.5, "end": 7.0, "cam_preset": "mid", "actor_idx": 0, "x": 0.0, "z": 0.2, "yaw_deg": 0.0, "pose": "idolPose", "expression": "idol"},
            {"start": 7.0, "end": 10.5, "cam_preset": "bust", "actor_idx": 0, "x": 1.38, "z": -0.45, "yaw_deg": -28.0, "pose": "sit", "expression": "diva"},
            {"start": 10.5, "end": 14.0, "cam_preset": "low_hero", "actor_idx": 0, "x": 0.0, "z": 0.0, "yaw_deg": 12.0, "pose": "cyberGroove", "expression": "climax"},
        ],
    },
    "lounge_duo": {
        "title": "Duo Lia & Compagnon dans le Salon Lounge 3D 🍷🎬",
        "stage": "lounge_suite",
        "avatar": "Lia_NeonEcho.vrm",
        "secondary_avatar": "Compagnon.vrm",
        "hashtags": "#Godot4 #Studio3D #MultiAvatar #VRM #Shorts",
        "props": [
            {"source": "builtin:table", "name": "Table Lounge", "x": 0.0, "y": 0.0, "z": -0.4, "yaw_deg": 0.0, "scale": 1.0},
            {"source": "builtin:spotlight", "name": "Spot Cinéma", "x": -2.2, "y": 0.0, "z": 1.6, "yaw_deg": 38.0, "scale": 1.0},
        ],
        "lighting": {"key_energy": 1.05, "ambient_energy": 0.46, "key_color": "#ffd8bc"},
        "shots": [
            {"start": 0.0, "end": 3.5, "cam_preset": "full", "actor_idx": 0, "x": -0.75, "z": 0.25, "yaw_deg": 24.0, "pose": "idolPose", "expression": "idol"},
            {"start": 3.5, "end": 7.0, "cam_preset": "shot1_34", "actor_idx": 1, "from_pos": [1.8, 0.8], "to_pos": [0.75, 0.25], "pose": "walk", "expression": "diva"},
            {"start": 7.0, "end": 11.0, "cam_preset": "mid", "actor_idx": 1, "x": 0.75, "z": 0.25, "yaw_deg": -24.0, "pose": "aeysaSinging", "expression": "diva"},
            {"start": 11.0, "end": 14.0, "cam_preset": "shot4_front", "actor_idx": 0, "x": -0.75, "z": 0.25, "yaw_deg": 10.0, "pose": "cyberGroove", "expression": "climax"},
        ],
    },
}

STAGE_BY_SKETCH: dict[str, str] = {
    "lia_server_3am": "tech_stage",
    "invisible_bug_duel": "tech_stage",
    "scrapaltai_campfire": "cyber_viking",
    "cyber_forge_katana": "cyber_concert",
    "wrong_loot_box": "library_candle",
}

CAM_CYCLE = ("shot1_34", "mid", "bust", "low_hero", "shot3_profile", "full", "shot2_back", "shot4_front")
POSE_BY_BEAT = (
    ("walk", ("stumble", "entrance", "escape", "tracking", "walk")),
    ("cyberGroove", ("action", "boxing", "spin", "climax", "explosion", "counter", "duel", "zap")),
    ("aeysaSinging", ("typing", "hologram", "overcharge", "finishing", "miracle")),
    ("sit", ("sit", "calm", "sip", "aftermath")),
    ("idolPose", ("punchline", "smile", "victory", "hook", "reveal", "discovery")),
)


def _infer_pose(text: str) -> str:
    low = text.lower()
    for pose_id, keywords in POSE_BY_BEAT:
        if any(kw in low for kw in keywords):
            return pose_id
    return "idle"


def _infer_expression(text: str) -> str:
    low = text.lower()
    if any(k in low for k in ("explosion", "climax", "shock", "zap", "overcharge", "furious")):
        return "climax"
    if any(k in low for k in ("smile", "victory", "punchline", "wink", "happy", "peace")):
        return "idol"
    if any(k in low for k in ("sing", "demo", "hero", "cool")):
        return "diva"
    return "neutral"


def list_director_presets() -> list[str]:
    return sorted(set(PRESET_MICRO_SKETCHES.keys()) | set(STUDIO_SHOWCASE_PRESETS.keys()))


def build_godot_storyboard(
    preset: str,
    *,
    stage: str | None = None,
    avatar: str | None = None,
    secondary_avatar: str | None = None,
    quit_at_end: bool = True,
) -> dict[str, Any]:
    """Convertit un preset `micro_sketch_builder` ou showcase en storyboard Godot exécutable."""
    if preset in STUDIO_SHOWCASE_PRESETS:
        base = STUDIO_SHOWCASE_PRESETS[preset]
        av1 = avatar or str(base["avatar"])
        av2 = secondary_avatar if secondary_avatar is not None else str(base.get("secondary_avatar", ""))
        actors: list[dict[str, Any]] = [
            {"name": "Acteur 1", "avatar": av1, "x": 0.0, "z": 0.0, "yaw_deg": 0.0, "pose": "idle", "expression": "idol"}
        ]
        if av2:
            actors.append({"name": "Acteur 2", "avatar": av2, "x": 0.85, "z": 0.25, "yaw_deg": -22.0, "pose": "idle", "expression": "neutral"})
        return {
            "preset": preset,
            "title": base["title"],
            "hashtags": base["hashtags"],
            "stage": stage or base["stage"],
            "hud_visible": False,
            "auto_play": True,
            "quit_at_end": quit_at_end,
            "lighting": dict(base.get("lighting", {})),
            "actors": actors,
            "props": list(base.get("props", [])),
            "placed_cameras": [
                {"name": "CAM WIDE", "pos": [0.0, 1.45, 3.8], "target": [0.0, 1.0, 0.0], "fov": 30.0},
                {"name": "CAM CLOSE", "pos": [0.65, 1.35, 1.85], "target": [0.0, 1.25, 0.0], "fov": 25.0},
            ],
            "shots": list(base["shots"]),
        }

    if preset not in PRESET_MICRO_SKETCHES:
        raise ValueError(f"Preset inconnu '{preset}'. Disponibles: {', '.join(list_director_presets())}")

    sk = PRESET_MICRO_SKETCHES[preset]
    chosen_stage = stage or STAGE_BY_SKETCH.get(preset, "tech_stage")
    stem = str(sk.get("avatar_stem", "Compagnon"))
    default_av = "Compagnon.vrm" if stem == "Compagnon" else "Lia_NeonEcho.vrm"
    av1 = avatar or default_av

    actors_list: list[dict[str, Any]] = [
        {"name": "Acteur 1", "avatar": av1, "x": 0.0, "z": 0.0, "yaw_deg": 0.0, "pose": "idle", "expression": "neutral"}
    ]
    if secondary_avatar:
        actors_list.append({"name": "Acteur 2", "avatar": secondary_avatar, "x": 1.05, "z": 0.2, "yaw_deg": -25.0, "pose": "idle", "expression": "neutral"})

    godot_shots: list[dict[str, Any]] = []
    for idx, sh in enumerate(sk.get("shots", [])):
        start_s = float(sh.get("start_s", idx * 3.0))
        dur_s = float(sh.get("dur_s", 3.0))
        beat_txt = f"{sh.get('beat', '')} {sh.get('visual', '')}"
        pose_id = _infer_pose(beat_txt)
        exp_id = _infer_expression(beat_txt)
        shot_entry: dict[str, Any] = {
            "start": round(start_s, 2),
            "end": round(start_s + dur_s, 2),
            "cam_preset": CAM_CYCLE[idx % len(CAM_CYCLE)],
            "actor_idx": 0 if len(actors_list) == 1 else (idx % len(actors_list)),
            "pose": pose_id,
            "expression": exp_id,
            "beat": str(sh.get("beat", "")),
        }
        if pose_id == "walk":
            shot_entry["from_pos"] = [-1.1 if idx % 2 == 0 else 1.1, 0.4]
            shot_entry["to_pos"] = [0.0, 0.0]
        else:
            shot_entry["x"] = 0.0 if shot_entry["actor_idx"] == 0 else 0.95
            shot_entry["z"] = 0.0
            shot_entry["yaw_deg"] = 0.0 if shot_entry["actor_idx"] == 0 else -22.0
        godot_shots.append(shot_entry)

    return {
        "preset": preset,
        "title": str(sk.get("title", preset)),
        "hashtags": str(sk.get("hashtags", "#Godot4 #LBGStudios #Shorts")),
        "stage": chosen_stage,
        "hud_visible": False,
        "auto_play": True,
        "quit_at_end": quit_at_end,
        "lighting": {"key_energy": 1.30, "ambient_energy": 0.48, "key_color": "#eef6ff"},
        "actors": actors_list,
        "props": [
            {"source": "builtin:spotlight", "name": "Spot Principal", "x": -2.1, "y": 0.0, "z": 1.5, "yaw_deg": 35.0, "scale": 1.0},
        ],
        "placed_cameras": [
            {"name": "CAM 1 PLAN LARGE", "pos": [0.0, 1.4, 3.6], "target": [0.0, 1.0, 0.0], "fov": 29.0},
            {"name": "CAM 2 PORTRAIT", "pos": [0.55, 1.32, 1.75], "target": [0.0, 1.25, 0.0], "fov": 25.0},
        ],
        "shots": godot_shots,
    }


def _find_godot_bin() -> str | None:
    for cand in (
        os.getenv("GODOT_BIN", "").strip(),
        "/home/lbg/.local/bin/godot",
        shutil.which("godot") or "",
        shutil.which("godot4") or "",
    ):
        if cand and Path(cand).is_file():
            return cand
    return None


def shoot_storyboard(
    preset: str,
    *,
    mode: str = "dry_run",
    stage: str | None = None,
    avatar: str | None = None,
    secondary_avatar: str | None = None,
    vertical: bool = True,
    fps: int = 30,
    url: str | None = None,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    """Exécute un tournage 3D Godot en mode `dry_run`, `live` (:8790) ou `render` (Movie Maker + MP4)."""
    sb = build_godot_storyboard(
        preset,
        stage=stage,
        avatar=avatar,
        secondary_avatar=secondary_avatar,
        quit_at_end=(mode == "render"),
    )
    stamp = time.strftime("%Y%m%d_%H%M%S")
    target_dir = out_dir or (DIRECTOR_OUT_DIR / f"{preset}_{stamp}")
    target_dir.mkdir(parents=True, exist_ok=True)

    sb_path = target_dir / "godot_storyboard.json"
    sb_path.write_text(json.dumps(sb, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    packaging = {
        "preset": preset,
        "title": sb["title"],
        "hashtags": sb["hashtags"],
        "stage": sb["stage"],
        "actors": [a["avatar"] for a in sb["actors"]],
        "shots_count": len(sb["shots"]),
        "duration_s": max((float(s.get("end", 0.0)) for s in sb["shots"]), default=0.0),
        "aspect": "9:16" if vertical else "16:9",
        "storyboard_path": str(sb_path),
    }
    pkg_path = target_dir / "packaging.json"
    pkg_path.write_text(json.dumps(packaging, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if mode == "dry_run":
        return {
            "ok": True,
            "mode": "dry_run",
            "preset": preset,
            "storyboard_path": str(sb_path),
            "packaging_path": str(pkg_path),
            "shots_count": len(sb["shots"]),
            "duration_s": packaging["duration_s"],
        }

    if mode == "live":
        res = send_studio_command("load_storyboard", sb, url=url, timeout_s=15.0)
        return {
            "ok": bool(res.get("ok", False)),
            "mode": "live",
            "preset": preset,
            "storyboard_path": str(sb_path),
            "packaging_path": str(pkg_path),
            "studio_response": res,
        }

    if mode == "render":
        godot_bin = _find_godot_bin()
        ffmpeg_bin = shutil.which("ffmpeg")
        if not godot_bin:
            return {"ok": False, "error": "Binaire Godot introuvable sur cet hôte."}
        if not ffmpeg_bin:
            return {"ok": False, "error": "Binaire ffmpeg introuvable."}

        raw_avi = target_dir / f"{preset}_raw.avi"
        final_mp4 = target_dir / f"{preset}_{'9x16' if vertical else '16x9'}.mp4"
        godot_cmd = [
            godot_bin,
            "--path",
            str(GODOT_PROJECT_DIR),
            "--write-movie",
            str(raw_avi),
            "--fixed-fps",
            str(int(fps)),
            "--",
            "--no-control-server",
            "--storyboard",
            str(sb_path),
        ]
        if not os.getenv("DISPLAY") and shutil.which("xvfb-run"):
            godot_cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x24"] + godot_cmd

        proc = subprocess.run(godot_cmd, capture_output=True, text=True, timeout=300, check=False)
        if not raw_avi.is_file() or raw_avi.stat().st_size == 0:
            return {
                "ok": False,
                "mode": "render",
                "error": f"Movie Maker Godot n'a pas généré {raw_avi} (rc={proc.returncode})",
                "stderr": proc.stderr[-500:],
            }

        vf = "crop=ih*9/16:ih,scale=1080:1920:flags=lanczos" if vertical else "scale=1920:1080:flags=lanczos"
        ff_cmd = [
            ffmpeg_bin,
            "-y",
            "-i",
            str(raw_avi),
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(final_mp4),
        ]
        ff_proc = subprocess.run(ff_cmd, capture_output=True, text=True, timeout=180, check=False)
        if ff_proc.returncode != 0 or not final_mp4.is_file():
            return {"ok": False, "mode": "render", "error": f"Échec ffmpeg (rc={ff_proc.returncode})", "stderr": ff_proc.stderr[-500:]}
        return {
            "ok": True,
            "mode": "render",
            "preset": preset,
            "storyboard_path": str(sb_path),
            "packaging_path": str(pkg_path),
            "mp4_path": str(final_mp4),
            "size_bytes": final_mp4.stat().st_size,
            "duration_s": packaging["duration_s"],
        }

    return {"ok": False, "error": f"Mode inconnu '{mode}' (attendu: dry_run|live|render)"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Réalisateur auto 3D Godot (micro-sketchs & clips multi-plans)")
    parser.add_argument("--preset", default="villa_showcase", choices=list_director_presets())
    parser.add_argument("--mode", default="dry_run", choices=("dry_run", "live", "render"))
    parser.add_argument("--stage", default=None)
    parser.add_argument("--avatar", default=None)
    parser.add_argument("--secondary-avatar", default=None)
    parser.add_argument("--horizontal", action="store_true", help="Format 16:9 (défaut 9:16 Shorts/TikTok)")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--url", default=None)
    args = parser.parse_args(argv)

    res = shoot_storyboard(
        args.preset,
        mode=args.mode,
        stage=args.stage,
        avatar=args.avatar,
        secondary_avatar=args.secondary_avatar,
        vertical=not args.horizontal,
        fps=args.fps,
        url=args.url,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
