#!/usr/bin/env python3
"""Pipeline Video-to-Video complet résumable (Wan 2.1 VACE sur RTX 3060 .10:8188).

Découpe un clip long (ex. 2 min 37 s -> 32 segments de ~5 s) avec reprise sur
incident par segment (`state.json` + skip si `seg_XX_raw.mp4` déjà rendu),
conserve une image de référence style unique (zéro drift), normalise en
1080x1920 30 fps H.264, remuxe la piste audio originale complète et notifie
par DM Slack.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import gladys_cinematic_pipeline as gcp  # noqa: E402

DEFAULT_INPUT_VIDEO = REPO_ROOT / "tools" / "clip_nexura_domina_v3_perfect.mp4"
DEFAULT_STYLE_VIDEO = REPO_ROOT / "transfert_temp" / "kling_20261112_VIDEO_singing_pa_1835_0.mp4"
DEFAULT_WORK_DIR = gcp.V2V_OUT_DIR / "nexura_domina_full_384x672_s14"
DEFAULT_OUTPUT_MP4 = REPO_ROOT / "transfert_temp" / "v2v_nexura_domina_full_1080x1920.mp4"
DEFAULT_PROMPT = (
    "Photorealistic cinematic live concert footage of the futuristic female cyborg singer "
    "from the reference image, glowing cyan bob haircut, sleek white and metallic silver "
    "cybernetic armor bodysuit with glowing turquoise neon seams, expressive realistic human "
    "face with subtle cybernetic lines, dancing energetically on a dark smoky concert stage "
    "with dramatic magenta and cyan spotlights, floating confetti and embers, silhouettes of "
    "cheering crowd, wet reflective stage floor, 35mm cinema lens, crisp natural motion, "
    "no text, no HUD, no watermark"
)


def _utc_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _notify_slack_dm(text: str) -> bool:
    """Envoie un DM Slack à Stève en best-effort (ne lève jamais)."""
    try:
        import gladys_slack_bridge as gsb

        cfg = gsb.load_config()
        bot_token = str(cfg.get("bot_token") or "").strip()
        if not bot_token:
            return False
        dm_ch = gsb.resolve_dm_channel(cfg)
        if not dm_ch:
            return False
        res = gsb.slack_api("chat.postMessage", bot_token, {"channel": dm_ch, "text": text})
        return bool(res.get("ok"))
    except Exception:
        return False


def _save_state_atomic(state_path: Path, state: dict[str, Any]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_path.with_name(f".{state_path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, state_path)


def build_segment_plan(total_duration_sec: float, seg_len_sec: float = 5.0) -> list[dict[str, Any]]:
    """Construit le découpage exact sans chevauchement ni trou sur toute la durée."""
    total = max(0.5, float(total_duration_sec))
    step = max(1.0, float(seg_len_sec))
    count = max(1, int(math.ceil(total / step - 1e-6)))
    plan: list[dict[str, Any]] = []
    for idx in range(count):
        t0 = round(idx * step, 4)
        t1 = round(min(total, (idx + 1) * step), 4)
        dur = round(t1 - t0, 4)
        if dur < 0.25 and plan:
            # Fusionner un reliquat minuscule (<0.25 s) sur le dernier segment
            plan[-1]["end_sec"] = t1
            plan[-1]["duration_sec"] = round(t1 - plan[-1]["start_sec"], 4)
            plan[-1]["frames"] = gcp._align_wan_frames(
                max(17, int(round(plan[-1]["duration_sec"] * 16.0)) + 1)
            )
            break
        frames = gcp._align_wan_frames(max(17, int(round(dur * 16.0)) + 1))
        plan.append(
            {
                "index": idx,
                "start_sec": t0,
                "end_sec": t1,
                "duration_sec": dur,
                "frames": frames,
            }
        )
    return plan


def _extract_style_ref(style_image: Path | None, style_video: Path | None, dest_png: Path) -> Path:
    if dest_png.is_file() and dest_png.stat().st_size > 10_000:
        return dest_png
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    if style_image and style_image.is_file():
        shutil.copy2(style_image, dest_png)
        return dest_png
    if style_video and style_video.is_file():
        info = gcp._probe_video_info(style_video)
        dur = float(info.get("duration") or 4.0)
        seek_t = min(2.0, max(0.2, dur * 0.4))
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{seek_t:.2f}",
            "-i",
            str(style_video),
            "-vf",
            "crop=iw:ih*0.93:0:0",
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(dest_png),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not dest_png.is_file():
            raise RuntimeError(f"Extraction frame style échouée : {proc.stderr[-300:]}")
        return dest_png
    raise FileNotFoundError("Aucune référence style (--style-image ou --style-video) valide.")


def _extract_control_segment(
    input_video: Path,
    dest_mp4: Path,
    *,
    start_sec: float,
    frames: int,
    width: int,
    height: int,
    crop_hud: bool,
) -> None:
    if dest_mp4.is_file() and dest_mp4.stat().st_size > 10_000:
        return
    dest_mp4.parent.mkdir(parents=True, exist_ok=True)
    scale_filter = (
        f"fps=16,scale={width}:{height}:flags=lanczos:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1"
    )
    vf = (
        f"crop=iw*0.76:ih*0.76:(iw-iw*0.76)/2:ih*0.13,{scale_filter}"
        if crop_hud
        else scale_filter
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{max(0.0, start_sec):.3f}",
        "-i",
        str(input_video),
        "-vf",
        vf,
        "-frames:v",
        str(frames),
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "16",
        "-pix_fmt",
        "yuv420p",
        str(dest_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not dest_mp4.is_file():
        raise RuntimeError(f"Extraction segment contrôle {dest_mp4.name} échouée : {proc.stderr[-300:]}")


def _normalize_hd_segment(raw_mp4: Path, hd_mp4: Path, *, exact_duration_sec: float) -> None:
    if hd_mp4.is_file() and hd_mp4.stat().st_size > 50_000:
        return
    hd_mp4.parent.mkdir(parents=True, exist_ok=True)
    vf = (
        "fps=30,scale=1080:1920:flags=lanczos:force_original_aspect_ratio=increase,"
        "crop=1080:1920,setsar=1,format=yuv420p"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(raw_mp4),
        "-t",
        f"{exact_duration_sec:.4f}",
        "-vf",
        vf,
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        str(hd_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not hd_mp4.is_file():
        raise RuntimeError(f"Normalisation HD {hd_mp4.name} échouée : {proc.stderr[-300:]}")


def _make_preview_12frames(video_path: Path, out_jpg: Path) -> bool:
    info = gcp._probe_video_info(video_path)
    dur = max(1.0, float(info.get("duration") or 60.0))
    fps_expr = f"12/{dur:.3f}"
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-vf",
        f"fps={fps_expr},scale=320:-1,tile=4x3",
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(out_jpg),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return proc.returncode == 0 and out_jpg.is_file() and out_jpg.stat().st_size > 1000


def run_full_v2v(
    *,
    input_video: Path,
    style_video: Path | None,
    style_image: Path | None,
    work_dir: Path,
    output_mp4: Path,
    prompt: str,
    width: int = 384,
    height: int = 672,
    steps: int = 14,
    cfg: float = 5.5,
    strength: float = 0.85,
    control_mode: str = "canny",
    crop_hud: bool = True,
    seed: int = 42,
    dry_run: bool = False,
    base_url: str = gcp.COMFYUI_URL,
) -> dict[str, Any]:
    in_path = input_video.expanduser().resolve()
    if not in_path.is_file():
        return {"ok": False, "error": f"Vidéo source introuvable : {in_path}"}

    s_vid = style_video.expanduser().resolve() if style_video else None
    s_img = style_image.expanduser().resolve() if style_image else None

    w16 = gcp._align_multiple(width, 16, 256)
    h16 = gcp._align_multiple(height, 16, 256)

    in_info = gcp._probe_video_info(in_path)
    total_dur = float(in_info.get("duration") or 0.0)
    if total_dur <= 0.0:
        return {"ok": False, "error": f"Impossible de lire la durée de {in_path}"}

    segments = build_segment_plan(total_dur, seg_len_sec=5.0)
    work_dir = work_dir.expanduser().resolve()
    seg_dir = work_dir / "segments"
    seg_dir.mkdir(parents=True, exist_ok=True)
    state_path = work_dir / "state.json"

    style_png = _extract_style_ref(s_img, s_vid, work_dir / "style_ref.png")

    state: dict[str, Any] = {
        "status": "dry_run" if dry_run else "running",
        "started_at": _utc_iso(),
        "updated_at": _utc_iso(),
        "input_video": str(in_path),
        "style_ref": str(style_png),
        "output_mp4": str(output_mp4),
        "width": w16,
        "height": h16,
        "steps": steps,
        "cfg": cfg,
        "strength": strength,
        "control_mode": control_mode,
        "crop_hud": crop_hud,
        "total_duration_sec": round(total_dur, 3),
        "total_segments": len(segments),
        "completed_segments": 0,
        "avg_seg_s": None,
        "eta_min": None,
        "last_prompt_id": None,
        "segments": segments,
    }
    _save_state_atomic(state_path, state)

    if dry_run:
        # Vérifie aussi l'extraction du 1er segment contrôle sans soumettre à ComfyUI
        _extract_control_segment(
            in_path,
            seg_dir / "seg_00_ctrl.mp4",
            start_sec=segments[0]["start_sec"],
            frames=segments[0]["frames"],
            width=w16,
            height=h16,
            crop_hud=crop_hud,
        )
        return {
            "ok": True,
            "dry_run": True,
            "work_dir": str(work_dir),
            "state_path": str(state_path),
            "style_ref": str(style_png),
            "total_duration_sec": round(total_dur, 3),
            "total_segments": len(segments),
            "first_segment": segments[0],
            "last_segment": segments[-1],
        }

    caps = gcp.detect_comfyui_capabilities(base_url=base_url)
    if not caps.get("online"):
        state["status"] = "error"
        state["error"] = "ComfyUI (.10:8188) hors ligne"
        _save_state_atomic(state_path, state)
        return {"ok": False, "error": state["error"]}

    b_info = (caps.get("backends") or {}).get("wan_vace", {})
    if not b_info.get("weights_ready", False):
        state["status"] = "error"
        state["error"] = f"Poids wan_vace manquants : {b_info.get('missing_weights', [])}"
        _save_state_atomic(state_path, state)
        return {"ok": False, "error": state["error"]}
    matched_w = b_info.get("matched_weights", {})

    up_img = gcp.upload_media_to_comfyui(style_png, base_url=base_url)
    if not up_img.get("ok"):
        return {"ok": False, "error": f"Upload style_ref échoué : {up_img.get('error')}"}
    uploaded_style_name = (
        f"{up_img['subfolder']}/{up_img['name']}" if up_img.get("subfolder") else up_img["name"]
    )

    already_done = sum(
        1
        for s in segments
        if (seg_dir / f"seg_{s['index']:02d}_raw.mp4").is_file()
        and (seg_dir / f"seg_{s['index']:02d}_raw.mp4").stat().st_size > 50_000
    )
    _notify_slack_dm(
        f"🎬 *V2V Complet démarré* (`{in_path.name}`, `{round(total_dur, 1)} s`)\n"
        f"• Segments : `{already_done}/{len(segments)}` déjà prêts · `{w16}×{h16}`, `{steps} steps`, `canny`, `strength={strength}`\n"
        f"• Sortie cible : `A:\\LBG_Studios\\transfert_temp\\{output_mp4.name}`"
    )

    t_batch_start = time.time()
    seg_durations: list[float] = []
    half_idx = len(segments) // 2
    half_notified = already_done >= half_idx

    for seg in segments:
        idx = int(seg["index"])
        raw_mp4 = seg_dir / f"seg_{idx:02d}_raw.mp4"
        if raw_mp4.is_file() and raw_mp4.stat().st_size > 50_000:
            print(f"[SKIP] Segment {idx:02d}/{len(segments) - 1} déjà présent ({raw_mp4.name})", flush=True)
            continue

        ctrl_mp4 = seg_dir / f"seg_{idx:02d}_ctrl.mp4"
        _extract_control_segment(
            in_path,
            ctrl_mp4,
            start_sec=float(seg["start_sec"]),
            frames=int(seg["frames"]),
            width=w16,
            height=h16,
            crop_hud=crop_hud,
        )

        t_seg0 = time.time()
        last_err = ""
        seg_ok = False
        for attempt in range(1, 3):
            up_vid = gcp.upload_media_to_comfyui(ctrl_mp4, base_url=base_url)
            if not up_vid.get("ok"):
                last_err = f"Upload seg_{idx:02d}_ctrl échoué: {up_vid.get('error')}"
                time.sleep(10)
                continue
            uploaded_vid_name = (
                f"{up_vid['subfolder']}/{up_vid['name']}" if up_vid.get("subfolder") else up_vid["name"]
            )
            wf = gcp.build_wan_vace_multiref_workflow(
                prompt=prompt,
                ref_image_name=uploaded_style_name,
                ref_video_name=uploaded_vid_name,
                unet_name=matched_w.get("diffusion_models", "wan2.1_vace_1.3B_fp16.safetensors"),
                clip_name=matched_w.get("text_encoders", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
                vae_name=matched_w.get("vaes", "wan_2.1_vae.safetensors"),
                width=w16,
                height=h16,
                frames=int(seg["frames"]),
                steps=steps,
                cfg=cfg,
                strength=strength,
                control_mode=control_mode,
                seed=seed,
                filename_prefix=f"video/v2v_full_seg_{idx:02d}",
            )
            trig = gcp.trigger_workflow(workflow_graph=wf, base_url=base_url)
            if not trig.get("ok") or not trig.get("prompt_id"):
                last_err = f"Trigger seg_{idx:02d} échoué: {trig.get('error')}"
                time.sleep(10)
                continue

            pid = str(trig["prompt_id"])
            state["last_prompt_id"] = pid
            state["updated_at"] = _utc_iso()
            _save_state_atomic(state_path, state)

            wait_res = gcp.wait_for_comfyui_video(
                pid, raw_mp4, base_url=base_url, timeout_s=1200.0, poll_interval_s=5.0
            )
            if wait_res.get("ok") and raw_mp4.is_file() and raw_mp4.stat().st_size > 50_000:
                seg_ok = True
                break
            last_err = f"Wait seg_{idx:02d} (attempt {attempt}) échoué: {wait_res.get('error')}"
            time.sleep(10)

        if not seg_ok:
            state["status"] = "error"
            state["error"] = last_err
            state["updated_at"] = _utc_iso()
            _save_state_atomic(state_path, state)
            _notify_slack_dm(
                f"❌ *V2V Complet interrompu au segment {idx:02d}/{len(segments)}*\n"
                f"Erreur : `{last_err[:300]}`\n"
                f"Relance possible sans perte (reprise auto à `seg_{idx:02d}`)."
            )
            return {"ok": False, "failed_segment": idx, "error": last_err}

        seg_dt = round(time.time() - t_seg0, 1)
        seg_durations.append(seg_dt)
        done_count = sum(
            1
            for s in segments
            if (seg_dir / f"seg_{s['index']:02d}_raw.mp4").is_file()
            and (seg_dir / f"seg_{s['index']:02d}_raw.mp4").stat().st_size > 50_000
        )
        avg_s = round(sum(seg_durations) / len(seg_durations), 1)
        remaining = len(segments) - done_count
        eta_min = round((remaining * avg_s) / 60.0, 1)
        state.update(
            {
                "completed_segments": done_count,
                "avg_seg_s": avg_s,
                "eta_min": eta_min,
                "updated_at": _utc_iso(),
            }
        )
        _save_state_atomic(state_path, state)
        print(
            f"[OK] Segment {idx + 1}/{len(segments)} rendu en {seg_dt}s "
            f"(moy {avg_s}s/seg · ETA {eta_min} min)",
            flush=True,
        )

        if not half_notified and done_count >= half_idx:
            half_notified = True
            _notify_slack_dm(
                f"⏳ *V2V Complet mi-parcours ({done_count}/{len(segments)})*\n"
                f"Moyenne : `{avg_s}s/segment` · Temps restant estimé : `{eta_min} min`."
            )

    # Normalisation HD 1080x1920 30fps + concat + audio original complet
    hd_files: list[Path] = []
    for seg in segments:
        idx = int(seg["index"])
        raw_mp4 = seg_dir / f"seg_{idx:02d}_raw.mp4"
        hd_mp4 = seg_dir / f"seg_{idx:02d}_hd.mp4"
        _normalize_hd_segment(raw_mp4, hd_mp4, exact_duration_sec=float(seg["duration_sec"]))
        hd_files.append(hd_mp4)

    concat_list = work_dir / "concat_list.txt"
    concat_lines = [f"file '{str(p).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for p in hd_files]
    concat_list.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    stitched_silent = work_dir / "stitched_silent_1080x1920.mp4"
    concat_cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_list),
        "-c",
        "copy",
        str(stitched_silent),
    ]
    c_proc = subprocess.run(concat_cmd, capture_output=True, text=True, check=False)
    if c_proc.returncode != 0 or not stitched_silent.is_file():
        err = f"Concat ffmpeg échoué : {c_proc.stderr[-300:]}"
        state["status"] = "error"
        state["error"] = err
        _save_state_atomic(state_path, state)
        _notify_slack_dm(f"❌ *V2V Complet : échec concaténation*\n`{err}`")
        return {"ok": False, "error": err}

    final_work_mp4 = work_dir / output_mp4.name
    if in_info.get("has_audio"):
        mux_cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(stitched_silent),
            "-i",
            str(in_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(final_work_mp4),
        ]
    else:
        mux_cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(stitched_silent),
            "-c:v",
            "copy",
            "-movflags",
            "+faststart",
            str(final_work_mp4),
        ]
    m_proc = subprocess.run(mux_cmd, capture_output=True, text=True, check=False)
    if m_proc.returncode != 0 or not final_work_mp4.is_file():
        err = f"Mux audio ffmpeg échoué : {m_proc.stderr[-300:]}"
        state["status"] = "error"
        state["error"] = err
        _save_state_atomic(state_path, state)
        _notify_slack_dm(f"❌ *V2V Complet : échec mux audio*\n`{err}`")
        return {"ok": False, "error": err}

    out_dest = output_mp4.expanduser().resolve()
    out_dest.parent.mkdir(parents=True, exist_ok=True)
    if out_dest != final_work_mp4.resolve():
        shutil.copy2(final_work_mp4, out_dest)

    preview_12 = work_dir / "preview_12frames.jpg"
    _make_preview_12frames(out_dest, preview_12)

    final_info = gcp._probe_video_info(out_dest)
    size_mb = round(out_dest.stat().st_size / (1024 * 1024), 2)
    elapsed_min = round((time.time() - t_batch_start) / 60.0, 1)

    state.update(
        {
            "status": "done",
            "finished_at": _utc_iso(),
            "updated_at": _utc_iso(),
            "completed_segments": len(segments),
            "eta_min": 0.0,
            "final_mp4": str(out_dest),
            "preview_12frames": str(preview_12) if preview_12.is_file() else None,
            "final_duration_sec": round(float(final_info.get("duration") or total_dur), 2),
            "has_audio": bool(final_info.get("has_audio")),
            "size_mb": size_mb,
            "elapsed_min": elapsed_min,
        }
    )
    _save_state_atomic(state_path, state)

    _notify_slack_dm(
        f"✅ *V2V Complet terminé !* (`{len(segments)}/{len(segments)}` segments en `{elapsed_min} min`)\n"
        f"• Vidéo HD + audio : `{state['final_duration_sec']} s` · `{size_mb} Mo`\n"
        f"• Fichier Windows : `A:\\LBG_Studios\\transfert_temp\\{out_dest.name}`\n"
        f"• Planche 12 frames : `{preview_12}`"
    )
    return {"ok": True, **state}


def main() -> int:
    parser = argparse.ArgumentParser(description="Gladys V2V Complet Résumable (Wan 2.1 VACE RTX 3060)")
    parser.add_argument("--input-video", type=Path, default=DEFAULT_INPUT_VIDEO)
    parser.add_argument("--style-video", type=Path, default=DEFAULT_STYLE_VIDEO)
    parser.add_argument("--style-image", type=Path, default=None)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_MP4)
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    parser.add_argument("--width", type=int, default=384)
    parser.add_argument("--height", type=int, default=672)
    parser.add_argument("--steps", type=int, default=14)
    parser.add_argument("--cfg", type=float, default=5.5)
    parser.add_argument("--strength", type=float, default=0.85)
    parser.add_argument("--control-mode", choices=["canny", "raw"], default="canny")
    parser.add_argument("--crop-hud", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    res = run_full_v2v(
        input_video=args.input_video,
        style_video=args.style_video,
        style_image=args.style_image,
        work_dir=args.work_dir,
        output_mp4=args.output,
        prompt=args.prompt,
        width=args.width,
        height=args.height,
        steps=args.steps,
        cfg=args.cfg,
        strength=args.strength,
        control_mode=args.control_mode,
        crop_hud=args.crop_hud,
        seed=args.seed,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
