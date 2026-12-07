#!/usr/bin/env python3
"""animatic_to_anime_pipeline.py — Chaînage Animatique 3D Godot → Rendu Anime IA (Wan VACE v2v).

Pipeline de production pro à 0 € (méthode Keya : Histoire → DA → Animatique 3D propre → Style IA) :
1. `render_godot_animatic()` : produit une animatique 3D propre dans `packages/avatar-studio-godot/`
   via Godot Movie Maker (`--write-movie`) + transcodage MP4 (zéro bug d'anatomie, timing verrouillé).
2. `run_animatic_to_anime()` : rédige la fiche `storyboard_da.md`, puis transfère l'animatique dans
   `gladys_cinematic_pipeline.run_video_to_video()` (Wan 2.1 VACE 1.3B Canny sur `.10:8188`)
   avec la Direction Artistique choisie (`cyber_anime`, `ghibli_warm`, `noir_neon`, `viking_epic`).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

CURRENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = CURRENT_DIR.parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
GODOT_PROJECT_DIR = REPO_ROOT / "packages" / "avatar-studio-godot"
ANIMATIC_OUT_DIR = CURRENT_DIR / "output" / "animatic_anime"

for p in (str(CURRENT_DIR), str(TOOLS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

ANIME_STYLE_PRESETS: dict[str, dict[str, str]] = {
    "cyber_anime": {
        "label": "Cyberpunk Anime High-Contrast",
        "prompt": (
            "high quality cyberpunk anime animation, crisp cel-shaded linework, glowing cyan and magenta neon rim lights, "
            "cinematic anime studio sakuga aesthetic, detailed eyes and flowing hair, smooth 24fps motion, no text"
        ),
    },
    "ghibli_warm": {
        "label": "Warm Hand-Painted Anime",
        "prompt": (
            "luminous hand-painted Japanese anime feature film aesthetic, warm golden sunlight, soft painterly backgrounds, "
            "expressive clean character lineart, rich atmosphere, smooth motion, no text"
        ),
    },
    "noir_neon": {
        "label": "Neo-Noir Graphic Anime",
        "prompt": (
            "dramatic neo-noir graphic anime style, deep ink shadows, rain-slicked reflections, sharp rim lighting, "
            "high-budget theatrical anime cinematography, no text"
        ),
    },
    "viking_epic": {
        "label": "Cyber-Nordic Epic Anime",
        "prompt": (
            "epic dark fantasy Nordic anime aesthetic, glowing runes, drifting embers and snow, heroic dramatic lighting, "
            "clean modern anime cel-shading, dynamic hair and cloak physics, no text"
        ),
    },
}


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", (value or "").strip()).strip("_").lower()
    return s or "animatic_anime"


def render_godot_animatic(
    stage: str,
    avatar: str,
    out_mp4: Path,
    *,
    mode: str = "choreo",
    duration_sec: float = 5.0,
    fps: int = 16,
    width: int = 384,
    height: int = 672,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Génère une animatique 3D propre via séquence PNG sans HUD Godot + encodage MP4."""
    godot_bin = os.getenv("GODOT_BIN") or shutil.which("godot") or "/home/lbg/.local/bin/godot"
    bounded_dur = max(2.0, min(float(duration_sec), 20.0))
    num_frames = max(16, int(round(bounded_dur * fps)))
    frames_dir = out_mp4.parent / "animatic_frames"

    cmd = [
        godot_bin,
        "--path",
        str(GODOT_PROJECT_DIR),
        "--rendering-driver",
        "vulkan",
        "--resolution",
        "540x960",
        "--",
        "--no-control-server",
        "--no-hud",
        "--mode",
        mode,
        "--stage",
        stage,
        "--avatar",
        avatar,
        "--capture-seq-dir",
        str(frames_dir),
        "--capture-frames",
        str(num_frames),
        "--capture-fps",
        str(fps),
    ]
    xvfb = shutil.which("xvfb-run")
    godot_cmd = [xvfb, "-a", *cmd] if (xvfb and not os.getenv("DISPLAY")) else cmd

    ff_cmd = [
        "ffmpeg",
        "-y",
        "-framerate",
        str(fps),
        "-i",
        str(frames_dir / "frame_%04d.png"),
        "-t",
        f"{bounded_dur:.2f}",
        "-vf",
        f"scale={width}:{height}:flags=lanczos:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-an",
        str(out_mp4),
    ]

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "animatic_mp4": str(out_mp4),
            "frames_dir": str(frames_dir),
            "godot_cmd": godot_cmd,
            "ffmpeg_cmd": ff_cmd,
        }

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    if frames_dir.exists():
        shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir(parents=True, exist_ok=True)
    if not Path(godot_bin).exists() and not shutil.which(godot_bin):
        return {"ok": False, "error": f"Binaire Godot introuvable : {godot_bin}"}

    last_stderr = ""
    try:
        proc = subprocess.Popen(godot_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            _out, err = proc.communicate(timeout=max(60.0, bounded_dur * 15.0))
            last_stderr = (err or "")[-400:]
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                _out, err = proc.communicate(timeout=5)
                last_stderr = (err or "")[-400:]
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
    except Exception as exc:
        return {"ok": False, "error": f"Erreur lancement Godot capture PNG : {type(exc).__name__}: {exc}"}

    pngs = sorted(frames_dir.glob("frame_*.png"))
    if len(pngs) < max(8, num_frames // 2):
        return {
            "ok": False,
            "error": f"Frames PNG insuffisantes ({len(pngs)}/{num_frames}) dans {frames_dir} ({last_stderr})",
        }

    ff_res = subprocess.run(ff_cmd, capture_output=True, text=True, timeout=60, check=False)
    if ff_res.returncode != 0 or not out_mp4.is_file():
        return {"ok": False, "error": f"Échec encodage ffmpeg : {ff_res.stderr[-300:]}"}

    size_bytes = out_mp4.stat().st_size
    if size_bytes <= 20000:
        return {
            "ok": False,
            "error": f"Animatique vide ou noire détectée ({size_bytes} octets <= 20000) : {out_mp4}",
        }

    shutil.rmtree(frames_dir, ignore_errors=True)
    return {
        "ok": True,
        "driver": "vulkan_png_seq",
        "frames_captured": len(pngs),
        "animatic_mp4": str(out_mp4),
        "size_bytes": size_bytes,
    }


def run_animatic_to_anime(
    *,
    stage: str = "villa_terrace",
    avatar: str = "Lia_NeonEcho.vrm",
    style_preset: str = "cyber_anime",
    prompt_override: str = "",
    input_animatic: Path | None = None,
    style_image: Path | None = None,
    duration_sec: float = 5.0,
    width: int = 384,
    height: int = 672,
    steps: int = 14,
    frames: int = 0,
    strength: float = 0.82,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Orchestre le pipeline complet : Storyboard/DA -> Animatique 3D Godot -> Wan VACE v2v."""
    preset = ANIME_STYLE_PRESETS.get(style_preset) or ANIME_STYLE_PRESETS["cyber_anime"]
    final_prompt = prompt_override.strip() or preset["prompt"]

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    slug = _slugify(f"{Path(avatar).stem}_{stage}_{style_preset}_{stamp}")
    work_dir = ANIMATIC_OUT_DIR / slug
    work_dir.mkdir(parents=True, exist_ok=True)

    animatic_mp4 = Path(input_animatic).expanduser().resolve() if input_animatic else (work_dir / "animatic_godot.mp4")
    if input_animatic and not dry_run and not animatic_mp4.is_file():
        return {"ok": False, "error": f"Animatique fournie introuvable : {animatic_mp4}"}

    if input_animatic:
        anim_res: dict[str, Any] = {"ok": True, "animatic_mp4": str(animatic_mp4), "source": "external_input"}
    else:
        anim_res = render_godot_animatic(
            stage=stage,
            avatar=avatar,
            out_mp4=animatic_mp4,
            duration_sec=duration_sec,
            width=width,
            height=height,
            dry_run=dry_run,
        )
        if not anim_res.get("ok"):
            return anim_res

    storyboard_md = work_dir / "storyboard_da.md"
    storyboard_md.write_text(
        "\n".join(
            [
                f"# Storyboard & DA — Animatique 3D → Anime ({slug})",
                "",
                f"- **Décor 3D Godot** : `{stage}`",
                f"- **Avatar VRM** : `{avatar}`",
                f"- **Direction Artistique (Preset `{style_preset}`)** : {preset['label']}",
                f"- **Durée / Contrôle Canny** : `{duration_sec}s` · `{width}×{height}` · `{steps} steps` · `strength={strength}` (`control_mode=canny`)",
                f"- **Animatique source** : `{animatic_mp4}`",
                "",
                "## Étapes Pipeline (Méthode Studio)",
                "1. **Blocage & Animatique 3D propre** : mouvements/caméra verrouillés dans Godot 4.6 (0 artefact anatomique).",
                "2. **Transfert DA Wan 2.1 VACE (`v2v`)** : habillage anime haute fidélité sur `.10:8188`.",
                "3. **Preuve / DoD** : MP4 final `1080×1920` lisible (`ffprobe` > 0 s, contours préservés sans drift).",
                "",
                "## Prompt DA utilisé",
                f"> {final_prompt}",
                "",
            ]
        ),
        encoding="utf-8",
    )

    v2v_plan = {
        "input_video": str(animatic_mp4),
        "style_image": str(style_image) if style_image else None,
        "prompt": final_prompt,
        "duration_sec": float(duration_sec),
        "width": int(width),
        "height": int(height),
        "frames": int(frames),
        "steps": int(steps),
        "control_mode": "canny",
        "strength": float(strength),
    }

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "work_dir": str(work_dir),
            "storyboard_da": str(storyboard_md),
            "animatic": anim_res,
            "v2v_plan": v2v_plan,
        }

    from gladys_cinematic_pipeline import run_video_to_video

    v2v_res = run_video_to_video(
        input_video=animatic_mp4,
        style_image=style_image,
        prompt=final_prompt,
        duration_sec=duration_sec,
        width=width,
        height=height,
        frames=frames,
        steps=steps,
        control_mode="canny",
        strength=strength,
    )
    return {
        "ok": bool(v2v_res.get("ok")),
        "work_dir": str(work_dir),
        "storyboard_da": str(storyboard_md),
        "animatic": anim_res,
        "v2v": v2v_res,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Pipeline Animatique 3D Godot -> Rendu Anime Wan VACE v2v")
    parser.add_argument("--stage", default="villa_terrace")
    parser.add_argument("--avatar", default="Lia_NeonEcho.vrm")
    parser.add_argument("--preset", default="cyber_anime", choices=sorted(ANIME_STYLE_PRESETS.keys()))
    parser.add_argument("--prompt", default="")
    parser.add_argument("--input-animatic", type=Path, default=None)
    parser.add_argument("--style-image", type=Path, default=None)
    parser.add_argument("--duration", type=float, default=5.0)
    parser.add_argument("--width", type=int, default=384)
    parser.add_argument("--height", type=int, default=672)
    parser.add_argument("--steps", type=int, default=14)
    parser.add_argument("--frames", type=int, default=0)
    parser.add_argument("--strength", type=float, default=0.82)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    res = run_animatic_to_anime(
        stage=args.stage,
        avatar=args.avatar,
        style_preset=args.preset,
        prompt_override=args.prompt,
        input_animatic=args.input_animatic,
        style_image=args.style_image,
        duration_sec=args.duration,
        width=args.width,
        height=args.height,
        steps=args.steps,
        frames=args.frames,
        strength=args.strength,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
