#!/usr/bin/env python3
"""Gladys Cinematic Video Pipeline V2 — Multi-Backend RTX 3060 (.10:8188).

Orchestre la production vidéo IA locale 0 € pour Gladys, Lia et le MMO :
1. Sonde ComfyUI (.10:8188), la VRAM libre RTX 3060 (12 Go) et les moteurs installés
   (`wan_vace`, `wan_phantom`, `ltx2`, `svd_xt`).
2. Uploade les références visuelles (ex: `reference_sheet_4views.png`, `turntable_360_split.mp4`
   produits par l'Usine Blender) vers ComfyUI.
3. Génère et soumet des workflows calibrés 12 Go VRAM :
   - `wan_vace` : Wan 2.1/2.2 VACE multi-références (alternative gratuite à MAGI-2 / Seedance 2.5)
   - `ltx2`     : LTX-2 / LTX-Video (vidéo + audio synchronisé natif)
   - `svd_xt`   : fallback historique SVD-XT
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
COMFYUI_URL = os.environ.get("LBG_COMFYUI_URL", "http://192.168.0.10:8188")
WORKFLOW_DIR = REPO_ROOT / "packages" / "cortex" / "compagnon_ui" / "public" / "vrm"

# Signatures de nœuds ComfyUI permettant d'identifier les moteurs vidéo installés sur .10
BACKEND_NODE_SIGNATURES: dict[str, list[str]] = {
    "wan_vace": ["WanVaceToVideo", "WanVideoVACEEncode", "WanVideoModelLoader"],
    "wan_phantom": ["WanPhantomSubjectToVideo"],
    "ltx2": ["LTXVConditioning", "LTXVImgToVideo", "LTXVBaseModelLoader", "LTXVModelLoader"],
    "svd_xt": ["SVD_img2vid_Conditioning", "ImageOnlyCheckpointLoader"],
}

RTX3060_12GB_SETUP_GUIDE: dict[str, dict[str, Any]] = {
    "wan_vace": {
        "description": "Wan 2.1/2.2 VACE (multi-références personnages/objets/décors, alternative open-source à MAGI-2 / Seedance 2.5)",
        "vram_profile": "RTX 3060 12 Go : 1.3B FP16 fluide OU 14B GGUF Q4_K_M + offload RAM (832x480, 49 frames)",
        "custom_nodes": [
            "ComfyUI natif >= v0.3.30 (nœud WanVaceToVideo intégré) ou kijai/ComfyUI-WanVideoWrapper",
            "city96/ComfyUI-GGUF (pour charger Wan 14B en Q4_K_M sur 12 Go VRAM)",
            "Kosinkadink/ComfyUI-VideoHelperSuite (nœuds VHS_LoadVideo / VHS_VideoCombine)",
        ],
        "checkpoints": [
            "diffusion_models/wan2.1_vace_1.3B_fp16.safetensors (rapide 12 Go) ou wan2.1_vace_14B_Q4_K_M.gguf",
            "text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
            "vae/wan_2.1_vae.safetensors",
        ],
    },
    "ltx2": {
        "description": "LTX-2 / LTX-Video (Lightricks, open-source : vidéo rapide + audio synchronisé natif)",
        "vram_profile": "RTX 3060 12 Go : quantifié FP8/GGUF Q4 (768x512, 65-97 frames)",
        "custom_nodes": [
            "Lightricks/ComfyUI-LTXVideo",
            "Kosinkadink/ComfyUI-VideoHelperSuite",
        ],
        "checkpoints": [
            "checkpoints/ltx-2-19b-dev-fp8.safetensors (ou ltxv-2b-0.9.8-distilled-fp8.safetensors pour vitesse max 12 Go)",
            "text_encoders/t5xxl_fp8_e4m3fn_scaled.safetensors",
        ],
    },
}


def _http_get(url: str, timeout: float = 5.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "Gladys-Cinematic-Agent/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        sys.stderr.write(f"[Gladys Cinematic] GET {url} error: {e}\n")
    return None


def get_gpu_status(base_url: str = COMFYUI_URL) -> dict[str, Any]:
    """Récupère l'état live de la RTX 3060 et de ComfyUI."""
    stats = _http_get(f"{base_url}/system_stats")
    if not stats or not isinstance(stats, dict):
        return {"online": False, "base_url": base_url, "error": "comfyui_offline"}

    devices = stats.get("devices", [])
    gpu_info = devices[0] if devices else {}
    vram_total_mb = int(gpu_info.get("vram_total", 0)) // (1024 * 1024)
    vram_free_mb = int(gpu_info.get("vram_free", 0)) // (1024 * 1024)

    queue = _http_get(f"{base_url}/queue") or {}
    running_count = len(queue.get("queue_running", []))
    pending_count = len(queue.get("queue_pending", []))

    return {
        "online": True,
        "base_url": base_url,
        "gpu_name": gpu_info.get("name", "Inconnu"),
        "vram_total_mb": vram_total_mb,
        "vram_free_mb": vram_free_mb,
        "vram_used_percent": round(((vram_total_mb - vram_free_mb) / max(1, vram_total_mb)) * 100, 1),
        "queue_running": running_count,
        "queue_pending": pending_count,
    }


def detect_comfyui_capabilities(base_url: str = COMFYUI_URL) -> dict[str, Any]:
    """Interroge /object_info pour détecter les moteurs vidéo installés (Wan VACE, Phantom, LTX-2, SVD-XT)."""
    gpu = get_gpu_status(base_url=base_url)
    if not gpu.get("online"):
        return {
            "online": False,
            "base_url": base_url,
            "error": gpu.get("error", "comfyui_offline"),
            "available_backends": [],
            "recommended_backend": "wan_vace",
            "setup_guide": RTX3060_12GB_SETUP_GUIDE,
        }

    obj_info = _http_get(f"{base_url}/object_info", timeout=12.0) or {}
    installed_nodes = set(obj_info.keys()) if isinstance(obj_info, dict) else set()

    backend_details: dict[str, dict[str, Any]] = {}
    available: list[str] = []
    for backend, sig_nodes in BACKEND_NODE_SIGNATURES.items():
        present = [n for n in sig_nodes if n in installed_nodes]
        is_ready = bool(present)
        backend_details[backend] = {
            "ready": is_ready,
            "matched_nodes": present,
            "expected_any_of": sig_nodes,
        }
        if is_ready:
            available.append(backend)

    has_vhs = "VHS_VideoCombine" in installed_nodes
    has_gguf = "UnetLoaderGGUF" in installed_nodes

    preferred_order = ["wan_vace", "wan_phantom", "ltx2", "svd_xt"]
    recommended = next((b for b in preferred_order if b in available), "wan_vace")

    return {
        "online": True,
        "base_url": base_url,
        "gpu": gpu,
        "installed_node_count": len(installed_nodes),
        "has_video_helper_suite": has_vhs,
        "has_gguf_loader": has_gguf,
        "available_backends": available,
        "recommended_backend": recommended,
        "backends": backend_details,
        "missing_setup_guide": {
            k: v for k, v in RTX3060_12GB_SETUP_GUIDE.items() if k not in available
        },
    }


def upload_media_to_comfyui(file_path: Path, base_url: str = COMFYUI_URL, subfolder: str = "gladys_refs") -> dict[str, Any]:
    """Envoie une image (reference_sheet_4views.png) ou vidéo (turntable_360_split.mp4) vers ComfyUI /upload/image."""
    if not file_path.is_file():
        return {"ok": False, "error": f"Fichier média introuvable : {file_path}"}

    boundary = f"----GladysBoundary{uuid.uuid4().hex}"
    mime = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
    file_bytes = file_path.read_bytes()

    parts = [
        f"--{boundary}\r\n".encode(),
        f'Content-Disposition: form-data; name="image"; filename="{file_path.name}"\r\n'.encode(),
        f"Content-Type: {mime}\r\n\r\n".encode(),
        file_bytes,
        b"\r\n",
        f"--{boundary}\r\n".encode(),
        b'Content-Disposition: form-data; name="subfolder"\r\n\r\n',
        subfolder.encode("utf-8"),
        b"\r\n",
        f"--{boundary}\r\n".encode(),
        b'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n',
        f"--{boundary}--\r\n".encode(),
    ]
    body = b"".join(parts)

    req = urllib.request.Request(
        f"{base_url}/upload/image",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "Gladys-Cinematic-Agent/2.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20.0) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                return {"ok": True, "name": data.get("name", file_path.name), "subfolder": data.get("subfolder", subfolder)}
    except Exception as e:
        return {"ok": False, "error": f"Upload ComfyUI échoué : {e}"}
    return {"ok": False, "error": "upload_unknown_failure"}


def build_wan_vace_multiref_workflow(
    prompt: str,
    negative_prompt: str = "blurry, deformed face, swapped left right, low quality, watermark, jitter, static",
    ref_image_name: str = "reference_sheet_4views.png",
    ref_video_name: str | None = None,
    unet_name: str = "wan2.1_vace_1.3B_fp16.safetensors",
    clip_name: str = "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
    vae_name: str = "wan_2.1_vae.safetensors",
    width: int = 832,
    height: int = 480,
    frames: int = 49,
    steps: int = 20,
    cfg: float = 5.5,
    seed: int = 42,
    filename_prefix: str = "gladys_wan_vace",
) -> dict[str, Any]:
    """Construit un graphe API ComfyUI Wan VACE multi-références calibré pour RTX 3060 12 Go VRAM."""
    graph: dict[str, Any] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": unet_name, "weight_dtype": "fp8_e4m3fn"},
            "_meta": {"title": "Wan VACE UNET (12Go VRAM)"},
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip_name, "type": "wan"},
            "_meta": {"title": "UMT5-XXL Text Encoder FP8"},
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": vae_name},
            "_meta": {"title": "Wan 2.1 VAE"},
        },
        "4": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": prompt, "clip": ["2", 0]},
            "_meta": {"title": "Prompt Positif"},
        },
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": negative_prompt, "clip": ["2", 0]},
            "_meta": {"title": "Prompt Négatif"},
        },
        "6": {
            "class_type": "LoadImage",
            "inputs": {"image": ref_image_name},
            "_meta": {"title": "Référence Personnage (Sheet 4 vues / Avatar)"},
        },
        "7": {
            "class_type": "WanVaceToVideo",
            "inputs": {
                "positive": ["4", 0],
                "negative": ["5", 0],
                "vae": ["3", 0],
                "width": width,
                "height": height,
                "length": frames,
                "batch_size": 1,
                "strength": 1.0,
                "reference_image": ["6", 0],
            },
            "_meta": {"title": "Wan VACE Multi-Reference Conditioning"},
        },
        "8": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": steps,
                "cfg": cfg,
                "sampler_name": "uni_pc",
                "scheduler": "simple",
                "denoise": 1.0,
                "model": ["1", 0],
                "positive": ["7", 0],
                "negative": ["7", 1],
                "latent_image": ["7", 2],
            },
            "_meta": {"title": "KSampler Wan VACE RTX 3060"},
        },
        "9": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["8", 0], "vae": ["3", 0]},
            "_meta": {"title": "VAE Decode"},
        },
        "10": {
            "class_type": "SaveWEBM",
            "inputs": {
                "filename_prefix": filename_prefix,
                "codec": "vp9",
                "fps": 16.0,
                "crf": 24.0,
                "images": ["9", 0],
            },
            "_meta": {"title": "Export Vidéo Wan VACE"},
        },
    }
    if ref_video_name:
        graph["11"] = {
            "class_type": "VHS_LoadVideo",
            "inputs": {
                "video": ref_video_name,
                "force_rate": 16,
                "force_size": "Custom",
                "custom_width": width,
                "custom_height": height,
                "frame_load_cap": frames,
                "skip_first_frames": 0,
                "select_every_nth": 1,
            },
            "_meta": {"title": "Référence Vidéo Turntable 360°"},
        }
        graph["7"]["inputs"]["control_video"] = ["11", 0]
    return graph


def build_ltx2_av_workflow(
    prompt: str,
    negative_prompt: str = "low quality, worst quality, deformed, jittery, watermark, artifacts",
    start_image_name: str | None = None,
    ckpt_name: str = "ltxv-2b-0.9.8-distilled-fp8.safetensors",
    clip_name: str = "t5xxl_fp8_e4m3fn_scaled.safetensors",
    width: int = 768,
    height: int = 512,
    frames: int = 65,
    fps: float = 24.0,
    steps: int = 18,
    cfg: float = 3.0,
    seed: int = 42,
    filename_prefix: str = "gladys_ltx2",
) -> dict[str, Any]:
    """Construit un graphe API ComfyUI LTX-2 / LTX-Video calibré pour RTX 3060 12 Go VRAM."""
    graph: dict[str, Any] = {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": ckpt_name},
            "_meta": {"title": "LTX-2 / LTX-Video Checkpoint FP8"},
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip_name, "type": "ltxv"},
            "_meta": {"title": "T5-XXL Encoder FP8"},
        },
        "3": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": prompt, "clip": ["2", 0]},
            "_meta": {"title": "Prompt Positif (Visuel + Ambiance Audio)"},
        },
        "4": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": negative_prompt, "clip": ["2", 0]},
            "_meta": {"title": "Prompt Négatif"},
        },
        "5": {
            "class_type": "LTXVConditioning",
            "inputs": {"positive": ["3", 0], "negative": ["4", 0], "frame_rate": fps},
            "_meta": {"title": "LTXV Conditioning"},
        },
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": steps,
                "cfg": cfg,
                "sampler_name": "euler",
                "scheduler": "normal",
                "denoise": 1.0,
                "model": ["1", 0],
                "positive": ["5", 0],
                "negative": ["5", 1],
                "latent_image": ["6", 0],
            },
            "_meta": {"title": "KSampler LTX RTX 3060"},
        },
        "8": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["7", 0], "vae": ["1", 2]},
            "_meta": {"title": "VAE Decode"},
        },
        "9": {
            "class_type": "SaveWEBM",
            "inputs": {
                "filename_prefix": filename_prefix,
                "codec": "vp9",
                "fps": fps,
                "crf": 24.0,
                "images": ["8", 0],
            },
            "_meta": {"title": "Export Vidéo LTX-2"},
        },
    }
    if start_image_name:
        graph["10"] = {
            "class_type": "LoadImage",
            "inputs": {"image": start_image_name},
            "_meta": {"title": "Image de Départ (Avatar / Concept)"},
        }
        graph["6"] = {
            "class_type": "LTXVImgToVideo",
            "inputs": {
                "positive": ["5", 0],
                "negative": ["5", 1],
                "vae": ["1", 2],
                "image": ["10", 0],
                "width": width,
                "height": height,
                "length": frames,
                "batch_size": 1,
                "strength": 0.9,
            },
            "_meta": {"title": "LTXV Image-to-Video"},
        }
        graph["7"]["inputs"]["positive"] = ["6", 0]
        graph["7"]["inputs"]["negative"] = ["6", 1]
        graph["7"]["inputs"]["latent_image"] = ["6", 2]
    else:
        graph["6"] = {
            "class_type": "EmptyLTXVLatentVideo",
            "inputs": {"width": width, "height": height, "length": frames, "batch_size": 1},
            "_meta": {"title": "Latent Vidéo LTX"},
        }
    return graph


def trigger_workflow(workflow_path: Path | None = None, workflow_graph: dict[str, Any] | None = None, base_url: str = COMFYUI_URL) -> dict[str, Any]:
    """Soumet un workflow JSON (fichier ou dict) à l'API ComfyUI sur le poste .10."""
    if workflow_graph is not None:
        wf_data = workflow_graph
    elif workflow_path is not None:
        if not workflow_path.exists():
            return {"ok": False, "error": f"Workflow introuvable: {workflow_path}"}
        with open(workflow_path, encoding="utf-8") as f:
            wf_data = json.load(f)
    else:
        return {"ok": False, "error": "Aucun workflow fourni"}

    prompt_payload = {"prompt": wf_data.get("prompt", wf_data)}
    data_bytes = json.dumps(prompt_payload).encode("utf-8")

    req = urllib.request.Request(
        f"{base_url}/prompt",
        data=data_bytes,
        headers={"Content-Type": "application/json", "User-Agent": "Gladys-Cinematic-Agent/2.0"},
    )

    try:
        with urllib.request.urlopen(req, timeout=15.0) as resp:
            if resp.status == 200:
                res_json = json.loads(resp.read().decode("utf-8"))
                return {
                    "ok": True,
                    "prompt_id": res_json.get("prompt_id"),
                    "number": res_json.get("number"),
                    "node_errors": res_json.get("node_errors") or {},
                }
    except Exception as e:
        return {"ok": False, "error": str(e)}

    return {"ok": False, "error": "unknown_failure"}


def generate_cinematic_clip(
    prompt: str,
    backend: str = "auto",
    ref_image: Path | None = None,
    ref_video: Path | None = None,
    width: int = 832,
    height: int = 480,
    frames: int = 49,
    steps: int = 20,
    seed: int = 42,
    dry_run: bool = False,
    base_url: str = COMFYUI_URL,
) -> dict[str, Any]:
    """Point d'entrée haut niveau pour Gladys : choisit le moteur, uploade les refs 360°/4-vues et soumet le rendu."""
    caps = detect_comfyui_capabilities(base_url=base_url) if not dry_run else {
        "online": False,
        "available_backends": ["wan_vace", "ltx2", "svd_xt"],
        "recommended_backend": "wan_vace",
    }

    chosen = backend
    if chosen == "auto":
        if ref_video or ref_image:
            chosen = "wan_vace" if "wan_vace" in caps.get("available_backends", []) or dry_run else caps.get("recommended_backend", "wan_vace")
        else:
            chosen = "ltx2" if "ltx2" in caps.get("available_backends", []) or dry_run else caps.get("recommended_backend", "ltx2")

    uploaded_img = ref_image.name if ref_image else "reference_sheet_4views.png"
    uploaded_vid = ref_video.name if ref_video else None

    if not dry_run:
        if not caps.get("online"):
            return {
                "ok": False,
                "backend": chosen,
                "error": "ComfyUI (.10:8188) est hors ligne — allume ComfyUI sur le poste .10 ou utilise --dry-run pour exporter le workflow JSON.",
                "setup_guide": RTX3060_12GB_SETUP_GUIDE.get(chosen),
            }
        if chosen not in caps.get("available_backends", []):
            return {
                "ok": False,
                "backend": chosen,
                "error": f"Le moteur '{chosen}' n'est pas encore installé sur ComfyUI .10:8188.",
                "available_backends": caps.get("available_backends", []),
                "setup_guide": RTX3060_12GB_SETUP_GUIDE.get(chosen),
            }
        if ref_image and ref_image.is_file():
            up = upload_media_to_comfyui(ref_image, base_url=base_url)
            if not up.get("ok"):
                return {"ok": False, "backend": chosen, "error": up.get("error")}
            uploaded_img = f"{up['subfolder']}/{up['name']}" if up.get("subfolder") else up["name"]
        if ref_video and ref_video.is_file():
            upv = upload_media_to_comfyui(ref_video, base_url=base_url)
            if not upv.get("ok"):
                return {"ok": False, "backend": chosen, "error": upv.get("error")}
            uploaded_vid = f"{upv['subfolder']}/{upv['name']}" if upv.get("subfolder") else upv["name"]

    if chosen == "wan_vace":
        wf = build_wan_vace_multiref_workflow(
            prompt=prompt,
            ref_image_name=uploaded_img,
            ref_video_name=uploaded_vid,
            width=width,
            height=height,
            frames=frames,
            steps=steps,
            seed=seed,
        )
    elif chosen == "ltx2":
        wf = build_ltx2_av_workflow(
            prompt=prompt,
            start_image_name=uploaded_img if ref_image else None,
            width=min(width, 768),
            height=min(height, 512),
            frames=frames,
            steps=steps,
            seed=seed,
        )
    else:
        svd_path = WORKFLOW_DIR / "lia_svd_rtx3060_workflow.json"
        if dry_run:
            return {"ok": True, "dry_run": True, "backend": "svd_xt", "workflow_path": str(svd_path)}
        return trigger_workflow(workflow_path=svd_path, base_url=base_url)

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "backend": chosen,
            "node_count": len(wf),
            "ref_image": uploaded_img,
            "ref_video": uploaded_vid,
            "workflow": wf,
        }

    res = trigger_workflow(workflow_graph=wf, base_url=base_url)
    res["backend"] = chosen
    res["ref_image"] = uploaded_img
    res["ref_video"] = uploaded_vid
    return res


def export_default_workflows() -> list[str]:
    """Écrit les templates JSON Wan VACE (multi-réf) et LTX-2 (vidéo+audio) prêts pour ComfyUI .10."""
    WORKFLOW_DIR.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []

    wan_path = WORKFLOW_DIR / "wan_vace_multiref_rtx3060_workflow.json"
    wan_wf = build_wan_vace_multiref_workflow(
        prompt="Cinematic shot of the character from the 4-view reference sheet walking confidently in a neon cyberpunk studio, consistent face and armor details, smooth camera tracking, 35mm film grain",
        ref_image_name="reference_sheet_4views.png",
    )
    wan_path.write_text(json.dumps(wan_wf, indent=2, ensure_ascii=False), encoding="utf-8")
    saved.append(str(wan_path))

    ltx_path = WORKFLOW_DIR / "ltx2_av_rtx3060_workflow.json"
    ltx_wf = build_ltx2_av_workflow(
        prompt="Futuristic AI companion Lia presenting a glowing holographic dashboard in a sleek dark studio, soft synthwave ambient sound, expressive natural motion",
        start_image_name="thumbnail.png",
    )
    ltx_path.write_text(json.dumps(ltx_wf, indent=2, ensure_ascii=False), encoding="utf-8")
    saved.append(str(ltx_path))
    return saved


def main() -> int:
    parser = argparse.ArgumentParser(description="Gladys Cinematic Pipeline V2 (Wan VACE / LTX-2 / SVD-XT sur RTX 3060)")
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    p_stat = subparsers.add_parser("status", help="État de la RTX 3060 et de la file d'attente")
    p_stat.add_argument("--json", action="store_true")

    p_caps = subparsers.add_parser("capabilities", help="Détecte les moteurs vidéo (Wan VACE, Phantom, LTX-2, SVD-XT) sur .10:8188")
    p_caps.add_argument("--json", action="store_true")

    p_gen = subparsers.add_parser("generate", help="Génère un clip vidéo IA via Wan VACE (multi-réf) ou LTX-2")
    p_gen.add_argument("--backend", choices=["auto", "wan_vace", "ltx2", "svd_xt"], default="auto")
    p_gen.add_argument("--prompt", required=True)
    p_gen.add_argument("--ref-image", type=Path, default=None, help="Image de référence (ex: reference_sheet_4views.png)")
    p_gen.add_argument("--ref-video", type=Path, default=None, help="Vidéo de référence (ex: turntable_360_split.mp4)")
    p_gen.add_argument("--width", type=int, default=832)
    p_gen.add_argument("--height", type=int, default=480)
    p_gen.add_argument("--frames", type=int, default=49)
    p_gen.add_argument("--steps", type=int, default=20)
    p_gen.add_argument("--seed", type=int, default=42)
    p_gen.add_argument("--dry-run", action="store_true", help="Construit le workflow sans soumettre à ComfyUI")

    p_render = subparsers.add_parser("render", help="Soumet un fichier workflow JSON ComfyUI existant")
    p_render.add_argument("--workflow", type=Path, help="Fichier JSON du workflow")
    p_render.add_argument("--json", action="store_true")

    subparsers.add_parser("export-templates", help="Génère les templates JSON Wan VACE et LTX-2 RTX 3060")

    args = parser.parse_args()

    if args.cmd == "status":
        stat = get_gpu_status()
        if args.json:
            print(json.dumps(stat, indent=2, ensure_ascii=False))
        else:
            print(f"=== [Gladys Cinematic V2] État GPU RTX 3060 ({COMFYUI_URL}) ===")
            if stat.get("online"):
                print(f"GPU            : {stat['gpu_name']}")
                print(f"VRAM Totale    : {stat['vram_total_mb']} Mo")
                print(f"VRAM Libre     : {stat['vram_free_mb']} Mo ({stat['vram_used_percent']}% utilisé)")
                print(f"File d'attente : {stat['queue_running']} en cours, {stat['queue_pending']} en attente")
            else:
                print(f"ComfyUI hors ligne : {stat.get('error')}")

    elif args.cmd == "capabilities":
        caps = detect_comfyui_capabilities()
        print(json.dumps(caps, indent=2, ensure_ascii=False))

    elif args.cmd == "generate":
        res = generate_cinematic_clip(
            prompt=args.prompt,
            backend=args.backend,
            ref_image=args.ref_image,
            ref_video=args.ref_video,
            width=args.width,
            height=args.height,
            frames=args.frames,
            steps=args.steps,
            seed=args.seed,
            dry_run=args.dry_run,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))

    elif args.cmd == "render":
        wf_path = args.workflow or (WORKFLOW_DIR / "wan_vace_multiref_rtx3060_workflow.json")
        if not wf_path.is_file():
            wf_path = WORKFLOW_DIR / "lia_svd_rtx3060_workflow.json"
        res = trigger_workflow(workflow_path=wf_path)
        print(json.dumps(res, indent=2, ensure_ascii=False))

    elif args.cmd == "export-templates":
        files = export_default_workflows()
        print(json.dumps({"ok": True, "templates": files}, indent=2, ensure_ascii=False))

    return 0


if __name__ == "__main__":
    sys.exit(main())
