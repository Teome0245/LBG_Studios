#!/usr/bin/env python3
"""Pipeline 3D -> Live-Action (inspiré FqxE9O6Heys) via Wan 2.1 VACE First-Last-Frame (.10:8188).

Enchaîne :
1. Capture 3D source (`--start-image` ou dernière frame extraite de `--source-video` via ffmpeg)
2. Cible photoréaliste alignée (`--end-image`)
3. Génération du graphe Wan 2.1 VACE FLF (`build_wan_vace_flf_workflow`)
4. En `--mode live` : upload ComfyUI + rendu + montage optionnel avec la vidéo source + planche preview.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import gladys_cinematic_pipeline as gcp  # noqa: E402

DEFAULT_COMFY_URL = "http://192.168.0.10:8188"
DEFAULT_PROMPT = (
    "smooth cinematic transition from 3D game character to photorealistic live-action 35mm movie still, "
    "exact same pose, costume, lighting and camera framing, natural skin texture, dramatic desert dusk"
)


def extract_last_frame(video_path: Path, dest_png: Path) -> Path:
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["ffmpeg", "-y", "-sseof", "-0.15", "-i", str(video_path), "-frames:v", "1", "-q:v", "2", str(dest_png)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0 or not dest_png.is_file():
        raise RuntimeError(f"Extraction dernière frame échouée: {proc.stderr[-300:]}")
    return dest_png


def run_game_to_real(
    *,
    start_image: str | None = None,
    source_video: str | None = None,
    end_image: str,
    prompt: str = DEFAULT_PROMPT,
    out_dir: Path,
    width: int = 480,
    height: int = 832,
    frames: int = 33,
    steps: int = 18,
    seed: int = 42,
    mode: str = "dry_run",
    comfy_url: str = DEFAULT_COMFY_URL,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)

    resolved_start: Path | None = None
    if start_image:
        resolved_start = Path(start_image).expanduser().resolve()
    elif source_video:
        vid_p = Path(source_video).expanduser().resolve()
        if mode == "live":
            resolved_start = extract_last_frame(vid_p, out_dir / "extracted_start_3d.png")
        else:
            resolved_start = vid_p
    else:
        raise ValueError("Fournir --start-image ou --source-video")

    resolved_end = Path(end_image).expanduser().resolve()
    start_name = resolved_start.name if resolved_start else "start_3d.png"
    end_name = resolved_end.name

    workflow = gcp.build_wan_vace_flf_workflow(
        start_image_name=start_name,
        end_image_name=end_name,
        prompt=prompt,
        width=width,
        height=height,
        frames=frames,
        steps=steps,
        seed=seed,
        filename_prefix="video/prime_game_to_real",
    )
    wf_path = out_dir / "wan_vace_flf_workflow.json"
    wf_path.write_text(json.dumps(workflow, indent=2, ensure_ascii=False), encoding="utf-8")

    manifest: dict[str, Any] = {
        "ok": True,
        "mode": mode,
        "start_image": str(resolved_start),
        "end_image": str(resolved_end),
        "source_video": str(Path(source_video).resolve()) if source_video else None,
        "workflow_path": str(wf_path),
        "width": workflow["7"]["inputs"]["width"],
        "height": workflow["7"]["inputs"]["height"],
        "frames": workflow["7"]["inputs"]["length"],
        "steps": steps,
        "comfy_url": comfy_url,
        "montage_plan": [
            {"segment": "01_3d_capture", "duration_s": 1.5, "source": start_name},
            {"segment": "02_vace_flf_morph", "frames": workflow["7"]["inputs"]["length"], "fps": 16},
            {"segment": "03_live_action_hold", "duration_s": 1.5, "source": end_name},
        ],
    }

    if mode != "live":
        manifest_path = out_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        return manifest

    if not resolved_start or not resolved_start.is_file():
        raise FileNotFoundError(f"Image start introuvable: {resolved_start}")
    if not resolved_end.is_file():
        raise FileNotFoundError(f"Image end introuvable: {resolved_end}")

    up_start = gcp.upload_media_to_comfyui(resolved_start, base_url=comfy_url)
    if not up_start.get("ok"):
        raise RuntimeError(f"Upload start_image échoué: {up_start}")
    up_end = gcp.upload_media_to_comfyui(resolved_end, base_url=comfy_url)
    if not up_end.get("ok"):
        raise RuntimeError(f"Upload end_image échoué: {up_end}")

    start_ref = f"{up_start['subfolder']}/{up_start['name']}" if up_start.get("subfolder") else str(up_start["name"])
    end_ref = f"{up_end['subfolder']}/{up_end['name']}" if up_end.get("subfolder") else str(up_end["name"])

    workflow = gcp.build_wan_vace_flf_workflow(
        start_image_name=start_ref,
        end_image_name=end_ref,
        prompt=prompt,
        width=width,
        height=height,
        frames=frames,
        steps=steps,
        seed=seed,
        filename_prefix="video/prime_game_to_real",
    )
    wf_path.write_text(json.dumps(workflow, indent=2, ensure_ascii=False), encoding="utf-8")

    trig = gcp.trigger_workflow(workflow_graph=workflow, base_url=comfy_url)
    if not trig.get("ok") or not trig.get("prompt_id"):
        raise RuntimeError(f"Soumission ComfyUI échouée: {trig}")
    prompt_id = str(trig["prompt_id"])

    vid_dest = out_dir / "morph_vace_raw.mp4"
    wait_res = gcp.wait_for_comfyui_video(prompt_id, vid_dest, base_url=comfy_url, timeout_s=900.0)
    if not wait_res.get("ok"):
        raise RuntimeError(f"Rendu ComfyUI échoué: {wait_res}")

    manifest["prompt_id"] = prompt_id
    manifest["morph_video"] = str(vid_dest)
    manifest["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Pipeline 3D -> Live-Action (Wan 2.1 VACE First-Last-Frame)")
    p.add_argument("--start-image", default=None, help="Capture PNG/JPG 3D source")
    p.add_argument("--source-video", default=None, help="Vidéo 3D dont extraire la dernière frame")
    p.add_argument("--end-image", required=True, help="Image cible photoréaliste alignée")
    p.add_argument("--prompt", default=DEFAULT_PROMPT)
    p.add_argument("--out-dir", default="output/game_to_real")
    p.add_argument("--width", type=int, default=480)
    p.add_argument("--height", type=int, default=832)
    p.add_argument("--frames", type=int, default=33)
    p.add_argument("--steps", type=int, default=18)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--mode", choices=["dry_run", "live"], default="dry_run")
    p.add_argument("--comfy-url", default=DEFAULT_COMFY_URL)
    args = p.parse_args(argv)

    res = run_game_to_real(
        start_image=args.start_image,
        source_video=args.source_video,
        end_image=args.end_image,
        prompt=args.prompt,
        out_dir=Path(args.out_dir),
        width=args.width,
        height=args.height,
        frames=args.frames,
        steps=args.steps,
        seed=args.seed,
        mode=args.mode,
        comfy_url=args.comfy_url,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
