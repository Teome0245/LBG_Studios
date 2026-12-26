#!/usr/bin/env python3
"""Benchmark comparatif Wan 2.2 I2V A14B GGUF (LightX2V + 4x-UltraSharp) vs Wan 2.2 5B sur RTX 3060 (.10:8188)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import gladys_cinematic_pipeline as gcp  # noqa: E402

KEYFRAME_DIR = REPO_ROOT / "tools" / "studio_content_engine" / "output" / "bench_3060_ceiling_20261223"
KF_ANUBIS = KEYFRAME_DIR / "keyframe_a_anubis.png"
KF_AVATAR = KEYFRAME_DIR / "keyframe_b_avatar.png"
BASELINE_5B_JSON = KEYFRAME_DIR / "bench_results.json"

OUT_DIR = REPO_ROOT / "tools" / "studio_content_engine" / "output" / "bench_wan14b_20261223"
TRANSFERT_DIR = REPO_ROOT / "transfert_temp"
RESULTS_JSON = OUT_DIR / "bench_wan14b_results.json"

PROMPT_ANUBIS = (
    "Cinematic 35mm dark fantasy film shot, realistic Egyptian god Anubis in ornate golden collar "
    "and dark armor standing inside a softly lit museum hall, slow ominous head turn toward camera, "
    "glowing amber eyes narrowing slightly, subtle breathing motion, fine dust motes floating in warm "
    "museum spotlights, shallow depth of field, ultra crisp skin and gold reflections, natural film "
    "motion, no text, no watermark"
)

PROMPT_AVATAR = (
    "High-end stylized 3D CGI cinematic studio portrait shot of a futuristic cyber-idol girl with "
    "white bob hair, heterochromia green and cyan eyes, and glowing blue-white techwear outfit "
    "standing on a sleek dark neon-lit circular stage, slow graceful camera push-in, gentle natural "
    "breathing and subtle confident head tilt toward camera, soft cyan and amber rim lighting, subtle "
    "hair sway, crisp PBR metallic and skin reflections, shallow depth of field, ultra smooth motion, "
    "no text, no watermark"
)

NEG_PROMPT = (
    "blurry, deformed hands, extra fingers, distorted face, flickering, watermark, text, jitter, "
    "low quality, static frozen image, morphing artifacts, muddy lighting"
)


def _is_oom_error(err_str: str) -> bool:
    low = (err_str or "").lower()
    return any(
        k in low
        for k in ("out of memory", "cuda oom", "allocation on device", "memoryerror", "not enough memory", "oom")
    )


def _grade_cinema_1080p(src_mp4: Path, dst_mp4: Path, upscale_lanczos: bool) -> dict[str, Any]:
    """Applique un léger grade cinéma H.264 1080x1920 CRF 17."""
    dst_mp4.parent.mkdir(parents=True, exist_ok=True)
    filters = []
    if upscale_lanczos:
        filters.append("scale=1080:1920:flags=lanczos:force_original_aspect_ratio=increase,crop=1080:1920")
    filters.extend(["noise=alls=3:allf=t+u", "eq=contrast=1.03:saturation=1.04", "setsar=1", "format=yuv420p"])
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(src_mp4),
        "-vf",
        ",".join(filters),
        "-c:v",
        "libx264",
        "-preset",
        "slow",
        "-crf",
        "17",
        "-movflags",
        "+faststart",
        str(dst_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not dst_mp4.is_file():
        return {"ok": False, "error": proc.stderr[-300:]}
    return {"ok": True, "path": str(dst_mp4), "size_bytes": dst_mp4.stat().st_size}


def _load_5b_reference() -> dict[str, Any]:
    if not BASELINE_5B_JSON.is_file():
        return {}
    try:
        data = json.loads(BASELINE_5B_JSON.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {
        r.get("label"): {
            "width": r.get("width"),
            "height": r.get("height"),
            "frames": r.get("frames"),
            "steps": r.get("steps"),
            "elapsed_s": r.get("elapsed_s"),
        }
        for r in data.get("runs", [])
        if isinstance(r, dict) and r.get("ok")
    }


def _run_job(
    label: str,
    uploaded_img: str,
    prompt: str,
    matched_w: dict[str, str],
    width: int,
    height: int,
    frames: int,
    steps: int,
    upscale_model: str | None,
    dest_raw: Path,
    dest_final: Path,
    timeout_s: float,
) -> dict[str, Any]:
    attempts = [upscale_model]
    if upscale_model:
        attempts.append(None)

    last_err = None
    for idx, eff_upscale in enumerate(attempts):
        used_fallback = idx > 0
        wf = gcp.build_wan22_i2v_14b_gguf_workflow(
            prompt=prompt,
            negative_prompt=NEG_PROMPT,
            start_image_name=uploaded_img,
            high_noise_unet=matched_w.get(
                "gguf_unets:wan2.2_i2v_high_noise_14b",
                "wan2.2_i2v_high_noise_14B_Q4_K_M.gguf",
            ),
            low_noise_unet=matched_w.get(
                "gguf_unets:wan2.2_i2v_low_noise_14b",
                "wan2.2_i2v_low_noise_14B_Q4_K_M.gguf",
            ),
            high_noise_lora=matched_w.get(
                "loras:wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise",
                "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors",
            ),
            low_noise_lora=matched_w.get(
                "loras:wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise",
                "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors",
            ),
            clip_name=matched_w.get("text_encoders", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
            vae_name=matched_w.get("vaes", "wan_2.1_vae.safetensors"),
            width=width,
            height=height,
            frames=frames,
            fps=16.0,
            steps=steps,
            cfg=1.0,
            shift=5.0,
            seed=42,
            upscale_model=eff_upscale,
            filename_prefix=f"video/bench14b_{label}",
        )
        (OUT_DIR / f"{label}_workflow.json").write_text(
            json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        gpu_before = gcp.get_gpu_status()
        print(
            f"\n[{datetime.now().strftime('%H:%M:%S')}] >>> START {label} "
            f"({width}x{height}, {frames}f, {steps} steps, upscale={eff_upscale or 'ffmpeg_lanczos'}, "
            f"vram_free={gpu_before.get('vram_free_mb')}MB)",
            flush=True,
        )
        t0 = time.monotonic()
        trig = gcp.trigger_workflow(workflow_graph=wf)
        if not trig.get("ok"):
            last_err = str(trig.get("error"))
            print(f"[FAIL] trigger {label}: {last_err}", flush=True)
            break
        prompt_id = trig["prompt_id"]
        res = gcp.wait_for_comfyui_video(
            prompt_id=prompt_id,
            dest_path=dest_raw,
            timeout_s=timeout_s,
            poll_interval_s=5.0,
        )
        elapsed = round(time.monotonic() - t0, 2)
        if res.get("ok"):
            grade = _grade_cinema_1080p(dest_raw, dest_final, upscale_lanczos=(eff_upscale is None))
            print(
                f"[{datetime.now().strftime('%H:%M:%S')}] <<< END {label}: "
                f"ok=True elapsed={elapsed}s fallback_no_ai_upscale={used_fallback} grade_ok={grade.get('ok')}",
                flush=True,
            )
            return {
                "label": label,
                "ok": True,
                "prompt_id": prompt_id,
                "width": width,
                "height": height,
                "frames": frames,
                "fps": 16,
                "duration_s": round(frames / 16.0, 2),
                "steps": steps,
                "cfg": 1.0,
                "shift": 5.0,
                "upscale_model": eff_upscale,
                "fallback_no_ai_upscale": used_fallback,
                "elapsed_s": elapsed,
                "raw_path": str(dest_raw),
                "final_path": grade.get("path"),
                "final_size_bytes": grade.get("size_bytes"),
                "grade_error": grade.get("error"),
            }
        last_err = str(res.get("error"))
        print(f"[WARN] {label} failed ({elapsed}s): {last_err}", flush=True)
        if eff_upscale and _is_oom_error(last_err):
            print("[FALLBACK] OOM avec upscale IA -> nouvelle tentative sans ImageUpscaleWithModel...", flush=True)
            continue
        break

    return {
        "label": label,
        "ok": False,
        "width": width,
        "height": height,
        "frames": frames,
        "steps": steps,
        "error": last_err,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark Wan 2.2 I2V A14B GGUF vs 5B sur RTX 3060")
    parser.add_argument("--width", type=int, default=544)
    parser.add_argument("--height", type=int, default=960)
    parser.add_argument("--frames", type=int, default=65)
    parser.add_argument("--steps", type=int, default=6)
    parser.add_argument("--no-upscale", action="store_true", help="Désactive 4x-UltraSharp (upscale FFmpeg Lanczos)")
    parser.add_argument("--timeout-s", type=float, default=3600.0)
    parser.add_argument("--dry-run", action="store_true", help="Exporte uniquement les workflows JSON")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    jobs = [
        ("anubis", KF_ANUBIS, PROMPT_ANUBIS, TRANSFERT_DIR / "bench3060_wan14b_anubis_1080p.mp4"),
        ("avatar", KF_AVATAR, PROMPT_AVATAR, TRANSFERT_DIR / "bench3060_wan14b_avatar_1080p.mp4"),
    ]
    upscale_model = None if args.no_upscale else "4x-UltraSharp.pth"

    if args.dry_run:
        exported = []
        for label, kf, prompt, _ in jobs:
            wf = gcp.build_wan22_i2v_14b_gguf_workflow(
                prompt=prompt,
                negative_prompt=NEG_PROMPT,
                start_image_name=f"gladys_refs/{kf.name}",
                width=args.width,
                height=args.height,
                frames=args.frames,
                fps=16.0,
                steps=args.steps,
                cfg=1.0,
                shift=5.0,
                seed=42,
                upscale_model=upscale_model,
                filename_prefix=f"video/bench14b_{label}",
            )
            wf_path = OUT_DIR / f"{label}_dryrun_workflow.json"
            wf_path.write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")
            exported.append({"label": label, "workflow_path": str(wf_path), "node_count": len(wf)})
        print(
            json.dumps(
                {
                    "ok": True,
                    "dry_run": True,
                    "width": args.width,
                    "height": args.height,
                    "frames": args.frames,
                    "steps": args.steps,
                    "upscale_model": upscale_model,
                    "workflows": exported,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    caps = gcp.detect_comfyui_capabilities()
    if not caps.get("online"):
        print(json.dumps({"ok": False, "error": "ComfyUI .10:8188 hors ligne."}, indent=2, ensure_ascii=False))
        return 2
    b_info = caps.get("backends", {}).get("wan22_14b_gguf", {})
    if not b_info.get("weights_ready"):
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "Poids Wan 2.2 I2V A14B GGUF manquants sur ComfyUI .10:8188.",
                    "missing_weights": b_info.get("missing_weights", []),
                    "installer_win10": gcp.WIN10_WAN14B_INSTALLER_CMD,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 2

    installed_upscalers = caps.get("models_installed", {}).get("upscale_models", [])
    if upscale_model and upscale_model not in installed_upscalers:
        print(f"[INFO] {upscale_model} absent ({installed_upscalers}) -> fallback FFmpeg Lanczos.", flush=True)
        upscale_model = None

    gpu = caps.get("gpu", {})
    if gpu.get("queue_running", 0) or gpu.get("queue_pending", 0):
        print("ERROR: ComfyUI queue non vide.", gpu)
        return 2

    matched_w = b_info.get("matched_weights", {})
    results: dict[str, Any] = {
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "baseline_5b_ref": _load_5b_reference(),
        "runs": [],
    }
    all_ok = True
    for label, kf, prompt, dest_final in jobs:
        if not kf.is_file():
            print(f"ERROR: keyframe introuvable: {kf}")
            return 2
        up = gcp.upload_media_to_comfyui(kf)
        if not up.get("ok"):
            print("ERROR: upload échoué:", up)
            return 2
        uploaded_name = f"{up['subfolder']}/{up['name']}" if up.get("subfolder") else up["name"]
        r = _run_job(
            label=label,
            uploaded_img=uploaded_name,
            prompt=prompt,
            matched_w=matched_w,
            width=args.width,
            height=args.height,
            frames=args.frames,
            steps=args.steps,
            upscale_model=upscale_model,
            dest_raw=OUT_DIR / f"wan14b_{label}_raw.mp4",
            dest_final=dest_final,
            timeout_s=args.timeout_s,
        )
        results["runs"].append(r)
        if not r["ok"]:
            all_ok = False
        RESULTS_JSON.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    results["finished_at"] = datetime.now().isoformat(timespec="seconds")
    RESULTS_JSON.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
