#!/usr/bin/env python3
"""prime_casting_bridge.py — Pont Casting Live `.246:8787` (Scrapaltaï) → Studio 3D Godot.

Interroge en lecture seule la simulation de vie `prime-hub` sur `.246:8787`
(`/healthz`, `/v1/bots`, `/v1/show/public/status`, `/v1/world/stream`), sélectionne
les artistes/joueurs IA actifs et traduit l'horloge monde + leurs objectifs réels en
un storyboard multi-acteurs exécutable par `packages/avatar-studio-godot/` (`:8790` ou MP4).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

CURRENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = CURRENT_DIR.parent.parent
CAST_OUT_DIR = CURRENT_DIR / "output" / "prime_casting"
DEFAULT_PRIME_URL = os.getenv("LBG_PRIME_HUB_URL", "http://192.168.0.246:8787").rstrip("/")

if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

from gladys_avatar_studio_control import send_studio_command  # noqa: E402
from studio3d_director import GODOT_PROJECT_DIR, _find_godot_bin  # noqa: E402

BOT_AVATAR_MAP: dict[str, str] = {
    "lia": "Lia_NeonEcho.vrm",
    "artiste de scène": "Compagnon.vrm",
    "mira": "Anna.vrm",
    "sola": "Aurora.vrm",
    "tess": "Aurora_Valkyrie.vrm",
    "kael": "Greeny.vrm",
    "nix": "Lia_Variant_Custom.vrm",
    "renn": "Compagnon.vrm",
    "vex": "Aurora.vrm",
    "ori": "Anna.vrm",
    "bram": "Greeny.vrm",
}

GOAL_TO_POSE: dict[str, tuple[str, str]] = {
    "inn": ("sit", "neutral"),
    "train": ("cyberGroove", "climax"),
    "market": ("idolPose", "idol"),
    "plaza": ("idolPose", "idol"),
    "board": ("idle", "neutral"),
    "hall": ("idle", "neutral"),
    "quest_accept": ("custom_studio_wave", "idol"),
    "gate_east": ("walk", "neutral"),
    "ring_sample": ("walk", "neutral"),
    "apron": ("walk", "neutral"),
}


def _get_json(url: str, timeout_s: float = 3.0) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_prime_live_snapshot(hub_url: str = DEFAULT_PRIME_URL) -> dict[str, Any]:
    """Lit en lecture seule l'état live de la simulation Scrapaltaï sur `.246:8787`."""
    base = hub_url.rstrip("/")
    health = _get_json(f"{base}/healthz", timeout_s=3.5)
    bots_raw = _get_json(f"{base}/v1/bots", timeout_s=3.5)
    show_raw = _get_json(f"{base}/v1/show/public/status", timeout_s=3.5)
    stream_raw = _get_json(f"{base}/v1/world/stream?limit=12", timeout_s=3.5)
    return {
        "ok": bool(health.get("ok", False)),
        "hub_url": base,
        "health": health,
        "bots": list(bots_raw.get("bots", [])) if isinstance(bots_raw, dict) else [],
        "show_status": show_raw if isinstance(show_raw, dict) else {},
        "stream_events": list(stream_raw.get("events", [])) if isinstance(stream_raw, dict) else [],
    }


def _avatar_for_actor(name: str, fallback_idx: int) -> str:
    low = name.strip().lower()
    if low in BOT_AVATAR_MAP:
        return BOT_AVATAR_MAP[low]
    fallbacks = ("Lia_NeonEcho.vrm", "Compagnon.vrm", "Anna.vrm", "Aurora.vrm")
    return fallbacks[fallback_idx % len(fallbacks)]


def _lighting_from_clock(clock: dict[str, Any]) -> dict[str, Any]:
    is_night = bool(clock.get("is_night", False))
    phase = str(clock.get("day_phase", "day")).lower()
    if is_night or "night" in phase:
        return {"key_energy": 0.78, "ambient_energy": 0.34, "key_color": "#94b8ff"}
    if "dawn" in phase or "dusk" in phase or "evening" in phase:
        return {"key_energy": 1.15, "ambient_energy": 0.52, "key_color": "#ffcaa0"}
    return {"key_energy": 1.45, "ambient_energy": 0.70, "key_color": "#fff4de"}


def build_storyboard_from_prime(
    snapshot: dict[str, Any],
    *,
    focus: str = "auto",
    max_actors: int = 3,
    stage_override: str | None = None,
    quit_at_end: bool = False,
) -> dict[str, Any]:
    """Transforme un instantané live `.246` en storyboard multi-acteurs Godot 4.6."""
    health = snapshot.get("health", {})
    active_event = health.get("active_event", {})
    clock = active_event.get("world_clock", {})
    show_info = snapshot.get("show_status", {}).get("show", health.get("show", {}))
    bots: list[dict[str, Any]] = list(snapshot.get("bots", []))

    show_live = bool(show_info.get("live", False))
    use_show = (focus == "show") or (focus == "auto" and show_live)
    chosen_stage = stage_override or ("cyber_concert" if use_show else "villa_terrace")
    lighting = _lighting_from_clock(clock)

    capped = max(1, min(int(max_actors), 4))
    actors: list[dict[str, Any]] = []
    props: list[dict[str, Any]] = []

    if use_show:
        artiste_name = str(show_info.get("artiste", "Artiste de scène"))
        actors.append({
            "name": f"{artiste_name} (La Perle)",
            "avatar": _avatar_for_actor(artiste_name, 0),
            "x": 0.0,
            "z": -0.2,
            "yaw_deg": 0.0,
            "pose": "aeysaSinging",
            "expression": "diva",
        })
        props.append({"source": "builtin:spotlight", "name": "Spot La Perle", "x": -2.1, "y": 0.0, "z": 1.6, "yaw_deg": 35.0, "scale": 1.0})
    else:
        props.append({"source": "builtin:armchair", "name": "Banc Hub", "x": 1.45, "y": 0.0, "z": -0.5, "yaw_deg": -25.0, "scale": 1.0})

    # Prioriser Lia puis les autres bots actifs du monde
    ordered_bots = sorted(bots, key=lambda b: (0 if str(b.get("name", "")).lower() == "lia" else 1, str(b.get("name", ""))))
    positions = [(0.0, 0.0, 0.0), (-1.15, 0.55, 22.0), (1.15, 0.55, -22.0), (0.0, 1.15, 0.0)]

    for bot in ordered_bots:
        if len(actors) >= capped:
            break
        bname = str(bot.get("name", "Bot"))
        goal = str(bot.get("goal", "")).lower()
        pose_id, exp_id = GOAL_TO_POSE.get(goal, ("walk" if bot.get("play_mode") == "explore" else "idolPose", "idol"))
        px, pz, pyaw = positions[len(actors) % len(positions)]
        actors.append({
            "name": f"{bname} ({goal or bot.get('play_mode', 'hub')})",
            "avatar": _avatar_for_actor(bname, len(actors)),
            "x": px,
            "z": pz,
            "yaw_deg": pyaw,
            "pose": pose_id,
            "expression": exp_id,
        })

    if not actors:
        actors.append({"name": "Lia (Scrapaltaï)", "avatar": "Lia_NeonEcho.vrm", "x": 0.0, "z": 0.0, "yaw_deg": 0.0, "pose": "idolPose", "expression": "idol"})

    shots: list[dict[str, Any]] = []
    cam_seq = ("shot1_34", "mid", "bust", "low_hero", "full", "shot4_front")
    cur_t = 0.0
    for idx, act in enumerate(actors):
        dur = 3.5
        sh: dict[str, Any] = {
            "start": round(cur_t, 2),
            "end": round(cur_t + dur, 2),
            "cam_preset": cam_seq[idx % len(cam_seq)],
            "actor_idx": idx,
            "pose": act["pose"],
            "expression": act["expression"],
            "beat": f"Casting live .246 — {act['name']}",
        }
        if act["pose"] == "walk":
            sh["from_pos"] = [round(act["x"] - 0.9, 2), round(act["z"] + 0.5, 2)]
            sh["to_pos"] = [act["x"], act["z"]]
        else:
            sh["x"] = act["x"]
            sh["z"] = act["z"]
            sh["yaw_deg"] = act["yaw_deg"]
        shots.append(sh)
        cur_t += dur

    # Plan final d'ensemble sur tout le casting
    shots.append({
        "start": round(cur_t, 2),
        "end": round(cur_t + 3.5, 2),
        "cam_preset": "full",
        "actor_idx": 0,
        "pose": "aeysaSinging" if use_show else "idolPose",
        "expression": "climax" if use_show else "idol",
        "beat": f"Plan final ensemble — Jour {clock.get('game_day', '?')} ({clock.get('day_phase_label', 'Scrapaltaï')})",
    })

    game_day = clock.get("game_day", "?")
    phase_lbl = clock.get("day_phase_label", "Scrapaltaï")
    title = (
        f"Live La Perle · Jour {game_day} ({phase_lbl}) 🎤✨"
        if use_show
        else f"Chronique Live Scrapaltaï · Jour {game_day} ({phase_lbl}) 🌍🤖"
    )
    return {
        "preset": f"prime_live_{'show' if use_show else 'hub'}",
        "source": "prime_hub_246",
        "title": title,
        "hashtags": "#Scrapaltai #Godot4 #MMOIA #LBGStudios #Shorts",
        "prime_meta": {
            "game_day": game_day,
            "time_string": clock.get("time_string", ""),
            "day_phase": clock.get("day_phase", ""),
            "npc_count": health.get("npc_count", 0),
            "bot_count": health.get("bot_count", 0),
            "show_live": show_live,
            "show_id": show_info.get("show_id", 0),
        },
        "stage": chosen_stage,
        "hud_visible": False,
        "auto_play": True,
        "quit_at_end": quit_at_end,
        "lighting": lighting,
        "actors": actors,
        "props": props,
        "placed_cameras": [
            {"name": "CAM PRIME LARGE", "pos": [0.0, 1.55, 4.0], "target": [0.0, 1.0, 0.0], "fov": 30.0},
            {"name": "CAM PRIME SCENE", "pos": [1.3, 1.30, 2.2], "target": [0.0, 1.1, 0.0], "fov": 26.0},
        ],
        "shots": shots,
    }


def run_prime_casting(
    *,
    hub_url: str = DEFAULT_PRIME_URL,
    focus: str = "auto",
    max_actors: int = 3,
    stage: str | None = None,
    mode: str = "dry_run",
    studio_url: str | None = None,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    """Exécute le pont `.246` → Studio 3D (`dry_run` ou `live` `:8790`)."""
    snap = fetch_prime_live_snapshot(hub_url)
    sb = build_storyboard_from_prime(
        snap,
        focus=focus,
        max_actors=max_actors,
        stage_override=stage,
        quit_at_end=(mode == "render"),
    )
    stamp = time.strftime("%Y%m%d_%H%M%S")
    target_dir = out_dir or (CAST_OUT_DIR / f"prime_cast_{stamp}")
    target_dir.mkdir(parents=True, exist_ok=True)
    sb_path = target_dir / "godot_storyboard.json"
    sb_path.write_text(json.dumps(sb, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    out: dict[str, Any] = {
        "ok": True,
        "mode": mode,
        "prime_meta": sb["prime_meta"],
        "stage": sb["stage"],
        "actors": [a["name"] + " -> " + a["avatar"] for a in sb["actors"]],
        "shots_count": len(sb["shots"]),
        "storyboard_path": str(sb_path),
    }
    if mode == "live":
        res = send_studio_command("load_storyboard", sb, url=studio_url, timeout_s=15.0)
        out["studio_response"] = res
        out["ok"] = bool(res.get("ok", False))
    elif mode == "render":
        # Réutilise la mécanique Movie Maker de studio3d_director si demandé
        import subprocess, shutil  # noqa: PLC0415, E401
        godot_bin = _find_godot_bin()
        ffmpeg_bin = shutil.which("ffmpeg")
        if not godot_bin or not ffmpeg_bin:
            return {"ok": False, "error": "Godot ou ffmpeg indisponible pour render."}
        raw_avi = target_dir / "prime_cast_raw.avi"
        final_mp4 = target_dir / "prime_cast_9x16.mp4"
        gcmd = [godot_bin, "--path", str(GODOT_PROJECT_DIR), "--write-movie", str(raw_avi), "--fixed-fps", "30", "--", "--no-control-server", "--storyboard", str(sb_path)]
        if not os.getenv("DISPLAY") and shutil.which("xvfb-run"):
            gcmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x24"] + gcmd
        subprocess.run(gcmd, capture_output=True, text=True, timeout=300, check=False)
        if not raw_avi.is_file() or raw_avi.stat().st_size == 0:
            return {"ok": False, "error": "Échec rendu Movie Maker Godot."}
        subprocess.run(
            [ffmpeg_bin, "-y", "-i", str(raw_avi), "-vf", "crop=ih*9/16:ih,scale=1080:1920:flags=lanczos", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", str(final_mp4)],
            capture_output=True, text=True, timeout=180, check=False,
        )
        out["mp4_path"] = str(final_mp4)
        out["ok"] = final_mp4.is_file() and final_mp4.stat().st_size > 0
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pont Casting Live .246 (prime-hub) -> Studio 3D Godot")
    parser.add_argument("--hub-url", default=DEFAULT_PRIME_URL)
    parser.add_argument("--focus", choices=("auto", "show", "hub"), default="auto")
    parser.add_argument("--max-actors", type=int, default=3)
    parser.add_argument("--stage", default=None)
    parser.add_argument("--mode", choices=("dry_run", "live", "render"), default="dry_run")
    parser.add_argument("--studio-url", default=None)
    args = parser.parse_args(argv)
    res = run_prime_casting(
        hub_url=args.hub_url,
        focus=args.focus,
        max_actors=args.max_actors,
        stage=args.stage,
        mode=args.mode,
        studio_url=args.studio_url,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
