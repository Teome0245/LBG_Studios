#!/usr/bin/env python3
"""Entraînement LoRA « Lia » via ComfyUI natif (`TrainLoraNode`) sur `.10:8188`.

- Garde-fou anti-OOM : refuse de démarrer si Strata `:8080` occupe la RTX 3060.
- Utilise jusqu'à 24 images du dataset `transfert_temp/lia_dataset_v2/` (12 vues 3D + variations).
- Chaîne `LoadImage -> ImageScale(512x512) -> ImageBatch -> VAEEncode -> TrainLoraNode -> SaveLoRA + LossGraphNode`.
- Génère dans le même graphe un portrait preview via `LoraModelLoader -> KSampler -> SaveImage`.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET_DIR = REPO_ROOT / "transfert_temp" / "lia_dataset_v2"
DEFAULT_OUT_DIR = REPO_ROOT / "transfert_temp" / "lia_lora_v2_result"
DEFAULT_AGENT_URL = "http://192.168.0.10:5005"
DEFAULT_COMFY_URL = "http://192.168.0.10:8188"
DEFAULT_CHECKPOINT = "DreamShaper_8_pruned.safetensors"
DEFAULT_TRIGGER_PROMPT = (
    "lia_compagnon, anime-stylized sci-fi woman with short dark teal bob hair, "
    "green eyes, sleek silver-black cyber techwear suit"
)
DEFAULT_PREVIEW_PROMPT = (
    "lia_compagnon, anime-stylized sci-fi woman with short dark teal bob hair, "
    "green eyes, sleek silver-black cyber techwear suit, studio portrait, soft natural daylight, sharp focus"
)


def select_training_images(dataset_dir: Path, max_images: int = 24) -> list[Path]:
    """Sélectionne les images d'entraînement (priorité aux 12 vues `refs_3d/` puis `variations_comfyui/`)."""
    limit = max(1, int(max_images))
    refs = sorted((dataset_dir / "refs_3d").glob("*.png")) if (dataset_dir / "refs_3d").is_dir() else []
    vars_ = (
        sorted((dataset_dir / "variations_comfyui").glob("*.png"))
        if (dataset_dir / "variations_comfyui").is_dir()
        else []
    )
    selected = list(refs[:limit])
    if len(selected) < limit:
        selected.extend(vars_[: limit - len(selected)])
    return selected


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout_s: float = 10.0,
) -> tuple[bool, Any]:
    headers = {"Accept": "application/json"}
    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return True, json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:400]
        except Exception:
            pass
        return False, {"error": f"HTTP {exc.code}: {body or exc}"}
    except Exception as exc:
        return False, {"error": f"{type(exc).__name__}: {exc}"}


def check_ready_for_training(
    agent_url: str = DEFAULT_AGENT_URL,
    comfy_url: str = DEFAULT_COMFY_URL,
    *,
    http_fn: Callable[..., tuple[bool, Any]] | None = None,
) -> dict[str, Any]:
    req = http_fn or _http_json
    ok_s, s_data = req(f"{agent_url.rstrip('/')}/strata/status", timeout_s=3.5)
    if ok_s and isinstance(s_data, dict) and s_data.get("active") is True:
        return {"ok": False, "reason": "strata_active_gpu_busy"}

    ok_t, t_info = req(f"{comfy_url.rstrip('/')}/object_info/TrainLoraNode", timeout_s=5.0)
    if not ok_t or not isinstance(t_info, dict) or "TrainLoraNode" not in t_info:
        return {"ok": False, "reason": "comfyui_train_node_missing_or_offline"}
    return {"ok": True}


def build_train_lora_workflow(
    uploaded_names: list[str],
    *,
    checkpoint: str = DEFAULT_CHECKPOINT,
    lora_name: str = "lia_compagnon_v2",
    trigger_prompt: str = DEFAULT_TRIGGER_PROMPT,
    preview_prompt: str = DEFAULT_PREVIEW_PROMPT,
    steps: int = 240,
    rank: int = 16,
    lr: float = 0.0002,
    size: int = 512,
    seed: int = 20261226,
    offloading: bool = False,
) -> dict[str, Any]:
    """Construit le graphe API ComfyUI complet (TrainLoraNode + SaveLoRA + LossGraphNode + preview)."""
    if not uploaded_names:
        raise ValueError("uploaded_names vide.")

    wf: dict[str, Any] = {
        "ckpt": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": checkpoint},
        },
        "cond_pos": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": trigger_prompt, "clip": ["ckpt", 1]},
        },
        "cond_preview": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": preview_prompt, "clip": ["ckpt", 1]},
        },
        "cond_neg": {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "text": "blurry, deformed face, extra limbs, lowres, watermark, text, t-pose, black void background",
                "clip": ["ckpt", 1],
            },
        },
    }

    last_img_ref: list[Any] | None = None
    for idx, name in enumerate(uploaded_names):
        load_id = f"img_load_{idx:02d}"
        scale_id = f"img_scale_{idx:02d}"
        wf[load_id] = {"class_type": "LoadImage", "inputs": {"image": name}}
        wf[scale_id] = {
            "class_type": "ImageScale",
            "inputs": {
                "image": [load_id, 0],
                "upscale_method": "lanczos",
                "width": int(size),
                "height": int(size),
                "crop": "center",
            },
        }
        if last_img_ref is None:
            last_img_ref = [scale_id, 0]
        else:
            batch_id = f"img_batch_{idx:02d}"
            wf[batch_id] = {
                "class_type": "ImageBatch",
                "inputs": {"image1": last_img_ref, "image2": [scale_id, 0]},
            }
            last_img_ref = [batch_id, 0]

    wf["vae_enc"] = {
        "class_type": "VAEEncode",
        "inputs": {"pixels": last_img_ref, "vae": ["ckpt", 2]},
    }
    wf["train"] = {
        "class_type": "TrainLoraNode",
        "inputs": {
            "model": ["ckpt", 0],
            "latents": ["vae_enc", 0],
            "positive": ["cond_pos", 0],
            "batch_size": 1,
            "grad_accumulation_steps": 2,
            "steps": int(steps),
            "learning_rate": float(lr),
            "rank": int(rank),
            "optimizer": "AdamW",
            "loss_function": "MSE",
            "seed": int(seed),
            "training_dtype": "bf16",
            "lora_dtype": "bf16",
            "quantized_backward": False,
            "algorithm": "LoRA",
            "gradient_checkpointing": True,
            "checkpoint_depth": 1,
            "offloading": bool(offloading),
            "existing_lora": "[None]",
            "bucket_mode": False,
            "bypass_mode": False,
        },
    }
    wf["save_lora"] = {
        "class_type": "SaveLoRA",
        "inputs": {
            "lora": ["train", 0],
            "prefix": f"loras/{lora_name}",
            "steps": ["train", 2],
        },
    }
    wf["loss_graph"] = {
        "class_type": "LossGraphNode",
        "inputs": {
            "loss": ["train", 1],
            "filename_prefix": f"{lora_name}_loss",
        },
    }
    # Preview d'inférence directe avec le LoRA fraîchement entraîné
    wf["lora_apply"] = {
        "class_type": "LoraModelLoader",
        "inputs": {
            "model": ["ckpt", 0],
            "lora": ["train", 0],
            "strength_model": 0.85,
            "bypass": False,
        },
    }
    wf["empty_lat"] = {
        "class_type": "EmptyLatentImage",
        "inputs": {"width": int(size), "height": int(size), "batch_size": 1},
    }
    wf["preview_sampler"] = {
        "class_type": "KSampler",
        "inputs": {
            "seed": int(seed) + 7,
            "steps": 24,
            "cfg": 7.0,
            "sampler_name": "euler",
            "scheduler": "normal",
            "denoise": 1.0,
            "model": ["lora_apply", 0],
            "positive": ["cond_preview", 0],
            "negative": ["cond_neg", 0],
            "latent_image": ["empty_lat", 0],
        },
    }
    wf["preview_decode"] = {
        "class_type": "VAEDecode",
        "inputs": {"samples": ["preview_sampler", 0], "vae": ["ckpt", 2]},
    }
    wf["preview_save"] = {
        "class_type": "SaveImage",
        "inputs": {"filename_prefix": f"{lora_name}_preview", "images": ["preview_decode", 0]},
    }
    return wf


def _upload_image(path: Path, comfy_url: str) -> str:
    boundary = "----LbgLoraTrain" + uuid.uuid4().hex
    ctype = mimetypes.guess_type(str(path))[0] or "image/png"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="image"; filename="{path.name}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode("utf-8") + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(
        f"{comfy_url.rstrip('/')}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30.0) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    return str(data.get("name") or path.name)


def _download_outputs(prompt_id: str, comfy_url: str, out_dir: Path, timeout_s: float = 1200.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    base = comfy_url.rstrip("/")
    out_dir.mkdir(parents=True, exist_ok=True)
    while time.monotonic() < deadline:
        ok, hist = _http_json(f"{base}/history/{prompt_id}", timeout_s=8.0)
        if ok and isinstance(hist, dict) and prompt_id in hist:
            item = hist[prompt_id]
            status_obj = item.get("status") or {}
            if status_obj.get("status_str") == "error":
                return {"ok": False, "error": "comfyui_execution_error", "status": status_obj}
            outputs = item.get("outputs") or {}
            downloaded: list[str] = []
            for node_id, node_out in outputs.items():
                if not isinstance(node_out, dict):
                    continue
                for img in node_out.get("images") or []:
                    fname = str(img.get("filename") or "")
                    if not fname:
                        continue
                    q = urllib.parse.urlencode(
                        {
                            "filename": fname,
                            "subfolder": img.get("subfolder", ""),
                            "type": img.get("type", "output"),
                        }
                    )
                    dest = out_dir / f"{node_id}_{fname}"
                    with urllib.request.urlopen(f"{base}/view?{q}", timeout=30.0) as resp:
                        dest.write_bytes(resp.read())
                    downloaded.append(str(dest))
            return {"ok": True, "downloaded": downloaded, "outputs": outputs}
        time.sleep(5.0)
    return {"ok": False, "error": f"timeout>{int(timeout_s)}s"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Entraîne le LoRA Lia via ComfyUI TrainLoraNode (.10:8188).")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--dataset-dir", default=str(DEFAULT_DATASET_DIR))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--lora-name", default="lia_compagnon_v2")
    parser.add_argument("--checkpoint", default=DEFAULT_CHECKPOINT)
    parser.add_argument("--steps", type=int, default=240)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--lr", type=float, default=0.0002)
    parser.add_argument("--max-images", type=int, default=24)
    parser.add_argument("--offloading", action="store_true")
    parser.add_argument("--timeout-s", type=int, default=1200)
    parser.add_argument("--agent-url", default=DEFAULT_AGENT_URL)
    parser.add_argument("--comfy-url", default=DEFAULT_COMFY_URL)
    args = parser.parse_args(argv)

    dataset_dir = Path(args.dataset_dir)
    out_dir = Path(args.out_dir)
    selected = select_training_images(dataset_dir, max_images=args.max_images)

    if args.dry_run:
        fake_names = [p.name for p in selected] or ["dummy.png"]
        wf = build_train_lora_workflow(
            fake_names,
            checkpoint=args.checkpoint,
            lora_name=args.lora_name,
            steps=args.steps,
            rank=args.rank,
            lr=args.lr,
            offloading=args.offloading,
        )
        print(
            json.dumps(
                {
                    "ok": bool(selected),
                    "dry_run": True,
                    "dataset_dir": str(dataset_dir),
                    "images_selected": len(selected),
                    "lora_name": args.lora_name,
                    "checkpoint": args.checkpoint,
                    "steps": args.steps,
                    "rank": args.rank,
                    "nodes_count": len(wf),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0 if selected else 1

    if not selected:
        print(json.dumps({"ok": False, "error": "no_training_images", "dataset_dir": str(dataset_dir)}))
        return 1

    ready = check_ready_for_training(args.agent_url, args.comfy_url)
    if not ready.get("ok"):
        print(json.dumps({"ok": False, "error": ready.get("reason")}, ensure_ascii=False))
        return 1

    uploaded_names = [_upload_image(p, args.comfy_url) for p in selected]
    wf = build_train_lora_workflow(
        uploaded_names,
        checkpoint=args.checkpoint,
        lora_name=args.lora_name,
        steps=args.steps,
        rank=args.rank,
        lr=args.lr,
        offloading=args.offloading,
    )
    ok_q, q_res = _http_json(
        f"{args.comfy_url.rstrip('/')}/prompt",
        method="POST",
        payload={"prompt": wf},
        timeout_s=30.0,
    )
    if not ok_q or not isinstance(q_res, dict) or not q_res.get("prompt_id"):
        print(json.dumps({"ok": False, "error": "prompt_queue_failed", "detail": q_res}, ensure_ascii=False))
        return 1

    prompt_id = str(q_res["prompt_id"])
    t0 = time.monotonic()
    dl = _download_outputs(prompt_id, args.comfy_url, out_dir, timeout_s=float(args.timeout_s))
    elapsed = round(time.monotonic() - t0, 2)

    summary = {
        "ok": bool(dl.get("ok")),
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "prompt_id": prompt_id,
        "elapsed_s": elapsed,
        "lora_name": args.lora_name,
        "lora_prefix": f"loras/{args.lora_name}",
        "checkpoint": args.checkpoint,
        "images_count": len(selected),
        "steps": args.steps,
        "rank": args.rank,
        "lr": args.lr,
        "offloading": args.offloading,
        "downloaded": dl.get("downloaded") or [],
        "error": dl.get("error") or "",
    }
    if not dl.get("ok") and dl.get("status"):
        summary["status"] = dl["status"]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "train_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
