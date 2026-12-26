#!/usr/bin/env python3
"""Gladys Cinematic Video Pipeline V3 — Multi-Backend RTX 3060 (.10:8188) + Vitrine 10s 9:16.

Orchestre la production vidéo IA locale 0 € pour Gladys, Lia, les Avatars Boutique 3D et le MMO :
1. Sonde ComfyUI (.10:8188), la VRAM libre RTX 3060 (12 Go), les nœuds ET les poids réellement
   installés (`wan22_ti2v`, `wan_vace`, `wan_phantom`, `ltx2`, `svd_xt`).
2. Uploade les références visuelles (`thumbnail.png`, `reference_sheet_4views.png`,
   `turntable_360_split.mp4` ou photo produit) vers ComfyUI.
3. Génère et soumet des workflows 100 % nœuds natifs ComfyUI 0.20+ calibrés 12 Go VRAM :
   - `wan22_ti2v` : Wan 2.2 TI2V 5B (FP8 natif, 24 FPS, 9:16 ou 16:9, MP4 H.264, 0 custom node)
   - `wan_vace`   : Wan 2.1 VACE 1.3B multi-références (avatars 4 vues / micro-sketches 25 s)
   - `ltx2`       : LTX-2 / LTX-Video (vidéo + audio synchronisé natif)
   - `svd_xt`     : fallback historique SVD-XT
4. Pipeline `showcase-10s` (Options 1 & 3) : produit une vidéo vitrine verticale 9:16 de 10 s
   (2 plans enchaînés de 5 s avec continuité sur la dernière frame, assemblés en 1080×1920 30 fps)
   pour un avatar 3D boutique (`--avatar LBG_Nova_Valkyrie`) ou une photo produit (`--image ...`).
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
COMFYUI_URL = os.environ.get("LBG_COMFYUI_URL", "http://192.168.0.10:8188")
WORKFLOW_DIR = REPO_ROOT / "packages" / "cortex" / "compagnon_ui" / "public" / "vrm"
VRM_FACTORY_DIR = REPO_ROOT / "tools" / "studio_content_engine" / "output" / "vrm_factory"
SHOWCASE_OUT_DIR = REPO_ROOT / "tools" / "studio_content_engine" / "output" / "showcases"
V2V_OUT_DIR = REPO_ROOT / "tools" / "studio_content_engine" / "output" / "v2v"
PROMO_QUEUE_PATH = VRM_FACTORY_DIR / "_promo_publish_queue.json"
WIN10_INSTALLER_CMD = r"A:\LBG_Studios\tools\comfyui_win10\INSTALL_WAN_MODELS.cmd"
WIN10_WAN14B_INSTALLER_CMD = r"A:\LBG_Studios\tools\comfyui_win10\INSTALL_WAN22_14B_GGUF.cmd"

# Profil studio par défaut « Qualité d'abord » (moins fréquent, qualité max 0 € RTX 3060)
QUALITY_FIRST_PROFILE: dict[str, Any] = {
    "backend": "wan22_14b_gguf",
    "width": 544,
    "height": 960,
    "frames": 65,
    "fps": 16.0,
    "steps": 6,
    "cfg": 1.0,
    "shift": 5.0,
    "upscale_model": "4x-UltraSharp.pth",
    "upscale_width": 1080,
    "upscale_height": 1920,
    "target_fps": 24,
    "timeout_s": 3600.0,
}

# Signatures de nœuds ComfyUI permettant d'identifier les moteurs vidéo disponibles sur .10
BACKEND_NODE_SIGNATURES: dict[str, list[str]] = {
    "wan22_ti2v": ["Wan22ImageToVideoLatent"],
    "wan22_14b_gguf": ["UnetLoaderGGUF", "WanImageToVideo", "KSamplerAdvanced"],
    "wan_vace": ["WanVaceToVideo", "WanVideoVACEEncode", "WanVideoModelLoader"],
    "wan_phantom": ["WanPhantomSubjectToVideo"],
    "ltx2": ["LTXVConditioning", "LTXVImgToVideo", "LTXVBaseModelLoader", "LTXVModelLoader"],
    "svd_xt": ["SVD_img2vid_Conditioning", "ImageOnlyCheckpointLoader"],
}

# Poids requis par backend (vérifiés en live via /object_info/UNETLoader, CLIPLoader, VAELoader, CheckpointLoaderSimple)
BACKEND_REQUIRED_WEIGHTS: dict[str, dict[str, list[str]]] = {
    "wan22_ti2v": {
        "diffusion_models": ["wan2.2_ti2v_5B"],
        "text_encoders": ["umt5_xxl"],
        "vaes": ["wan2.2_vae"],
    },
    "wan22_14b_gguf": {
        "gguf_unets": ["wan2.2_i2v_high_noise_14b", "wan2.2_i2v_low_noise_14b"],
        "loras": [
            "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise",
            "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise",
        ],
        "text_encoders": ["umt5_xxl"],
        "vaes": ["wan_2.1_vae"],
    },
    "wan_vace": {
        "diffusion_models": ["wan2.1_vace"],
        "text_encoders": ["umt5_xxl"],
        "vaes": ["wan_2.1_vae"],
    },
    "wan_phantom": {
        "diffusion_models": ["phantom"],
        "text_encoders": ["umt5_xxl"],
        "vaes": ["wan_2.1_vae"],
    },
    "ltx2": {
        "checkpoints": ["ltx"],
        "text_encoders": ["t5xxl"],
    },
    "svd_xt": {
        "checkpoints": ["svd_xt"],
    },
}

RTX3060_12GB_SETUP_GUIDE: dict[str, dict[str, Any]] = {
    "wan22_ti2v": {
        "description": "Wan 2.2 TI2V 5B (24 FPS natif, 720p / 9:16 vertical, 0 custom node requis sur ComfyUI 0.20+)",
        "vram_profile": "RTX 3060 12 Go + 32 Go RAM (--lowvram) : UNETLoader fp8_e4m3fn + CLIPLoader CPU (512x896, 121 frames = 5s)",
        "installer_win10": WIN10_INSTALLER_CMD,
        "checkpoints": [
            "models/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors (9.99 Go)",
            "models/vae/wan2.2_vae.safetensors (1.41 Go)",
            "models/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors (6.74 Go)",
        ],
    },
    "wan22_14b_gguf": {
        "description": "Wan 2.2 I2V A14B GGUF Q4_K_M + LightX2V 4-step LoRAs + 4x-UltraSharp (qualité max locale 0 €)",
        "vram_profile": "RTX 3060 12 Go + 32 Go RAM (--lowvram) : UnetLoaderGGUF High/Low Noise + LightX2V 6 steps (3+3, CFG 1.0, 544x960 @ 16fps)",
        "installer_win10": WIN10_WAN14B_INSTALLER_CMD,
        "checkpoints": [
            "models/unet/wan2.2_i2v_high_noise_14B_Q4_K_M.gguf (8.99 Go)",
            "models/unet/wan2.2_i2v_low_noise_14B_Q4_K_M.gguf (8.99 Go)",
            "models/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors (1.14 Go)",
            "models/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors (1.14 Go)",
            "models/upscale_models/4x-UltraSharp.pth (64 Mo)",
            "models/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors (déjà présent)",
            "models/vae/wan_2.1_vae.safetensors (déjà présent)",
        ],
    },
    "wan_vace": {
        "description": "Wan 2.1 VACE 1.3B (multi-références avatars 4 vues / turntable 360°, alternative 0 € à MAGI-2 / Seedance)",
        "vram_profile": "RTX 3060 12 Go : 1.3B FP8 natif + CLIPLoader CPU (480x832 ou 832x480, 49-81 frames)",
        "installer_win10": WIN10_INSTALLER_CMD,
        "checkpoints": [
            "models/diffusion_models/wan2.1_vace_1.3B_fp16.safetensors (4.31 Go)",
            "models/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors (6.74 Go)",
            "models/vae/wan_2.1_vae.safetensors (254 Mo)",
        ],
    },
    "ltx2": {
        "description": "LTX-2 / LTX-Video (Lightricks, open-source : vidéo rapide + audio synchronisé natif)",
        "vram_profile": "RTX 3060 12 Go : quantifié FP8 (768x512, 65-97 frames)",
        "checkpoints": [
            "models/checkpoints/ltxv-2b-0.9.8-distilled-fp8.safetensors",
            "models/text_encoders/t5xxl_fp8_e4m3fn_scaled.safetensors",
        ],
    },
}

SHOWCASE_PRESETS: dict[str, dict[str, Any]] = {
    "avatar_boutique": {
        "label": "Vitrine Avatar 3D Boutique (10s 9:16)",
        "shot1_prompt": (
            "Vertical 9:16 studio showcase video of {subject}, smooth natural breathing and subtle confident pose shift, "
            "gentle hair and fabric physics, soft rim neon studio lighting, eye contact with camera, slow graceful shoulder turn "
            "highlighting the outfit silhouette and accessories, crisp 3D photoreal studio aesthetic, ultra smooth 24fps motion, no text"
        ),
        "shot2_prompt": (
            "Continuous vertical 9:16 studio showcase of {subject}, slow cinematic camera push-in toward upper outfit details "
            "and glowing accents, then smooth gentle pull-back to full waist-up hero pose with a charismatic smile and subtle hand gesture, "
            "consistent face and clothing details, studio bokeh lighting, silky smooth camera motion, no text"
        ),
        "negative_prompt": (
            "blurry, deformed hands, extra fingers, distorted face, flickering outfit, text overlay, watermark, "
            "sudden jump cut, jitter, low quality, bad anatomy, mutated limbs"
        ),
        "hashtags": "#vrm #vtuber #3davatar #godot #blender3d #cc0 #gamedev #lbgstudios",
    },
    "product_fashion": {
        "label": "Vitrine Produit / Tenue IA (10s 9:16 style TikTok Shop)",
        "shot1_prompt": (
            "Vertical 9:16 photorealistic fashion showcase video of {subject}, natural confident model posing in bright clean studio lighting, "
            "gentle posture shift and graceful hand movement holding prop naturally, realistic fabric texture and natural skin details, "
            "warm charming smile looking into camera, smooth 24fps handheld studio camera, no text"
        ),
        "shot2_prompt": (
            "Continuous vertical 9:16 photorealistic fashion showcase of {subject}, slow smooth camera zoom-in highlighting fine fabric texture "
            "and garment craftsmanship, subtle natural torso movement, followed by a graceful slow zoom-out back to medium portrait pose, "
            "consistent identity and garment details, soft diffused commercial studio lighting, 24fps, no text"
        ),
        "negative_prompt": (
            "blurry, deformed hands, extra fingers, plastic skin, distorted face, morphing fabric, watermark, text, "
            "jump cut, flickering, low quality, bad proportions"
        ),
        "hashtags": "#fashion #showcase #aivideo #lookbook #style #tiktokshop",
    },
    "cyber_hero": {
        "label": "Vitrine Héros Cyber / MMO (10s 9:16)",
        "shot1_prompt": (
            "Vertical 9:16 cinematic hero reveal of {subject}, dramatic dark cyberpunk studio with volumetric cyan and magenta rim lights, "
            "subtle glowing energy particles floating around armor and visor, confident poised stance with slow heroic head turn toward lens, "
            "crisp metallic reflections, smooth 24fps cinematic motion, no text"
        ),
        "shot2_prompt": (
            "Continuous vertical 9:16 cinematic hero showcase of {subject}, smooth camera dolly-in showcasing glowing cyber armor details "
            "and luminous eyes, subtle energetic aura pulse, then smooth heroic pull-back into a dynamic signature stance, "
            "consistent character design, high contrast neon cinematography, 24fps, no text"
        ),
        "negative_prompt": (
            "blurry, deformed face, warped armor, extra limbs, watermark, text overlay, flicker, low quality, static image"
        ),
        "hashtags": "#cyberpunk #scifi #3davatar #vrm #godot #mmo #lbgstudios",
    },
}


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip()).strip("_").lower()
    return s or "showcase"


def _align_multiple(value: int, step: int, minimum: int) -> int:
    aligned = max(minimum, (int(value) // step) * step)
    return aligned


def _align_wan_frames(frames: int) -> int:
    """Wan attend length = 4*k + 1 (ex: 49, 81, 121)."""
    f = max(17, int(frames))
    return ((f - 1) // 4) * 4 + 1


def _extract_combo_options(obj_info: dict[str, Any], node_name: str, field_name: str) -> list[str]:
    node = obj_info.get(node_name)
    if not isinstance(node, dict):
        return []
    req = node.get("input", {}).get("required", {})
    spec = req.get(field_name)
    if not isinstance(spec, list) or not spec:
        return []
    first = spec[0]
    if isinstance(first, list):
        return [str(x) for x in first]
    if first == "COMBO" and len(spec) > 1 and isinstance(spec[1], dict):
        opts = spec[1].get("options")
        if isinstance(opts, list):
            return [str(x) for x in opts]
    return []


def _find_installed_match(candidates: list[str], pattern: str) -> str | None:
    pat = pattern.lower()
    for item in candidates:
        if pat in item.lower():
            return item
    return None


def _http_get(url: str, timeout: float = 5.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "Gladys-Cinematic-Agent/3.0"})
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
    sys_info = stats.get("system", {})

    queue = _http_get(f"{base_url}/queue") or {}
    running_count = len(queue.get("queue_running", []))
    pending_count = len(queue.get("queue_pending", []))

    return {
        "online": True,
        "base_url": base_url,
        "comfyui_version": sys_info.get("comfyui_version", "unknown"),
        "gpu_name": gpu_info.get("name", "Inconnu"),
        "vram_total_mb": vram_total_mb,
        "vram_free_mb": vram_free_mb,
        "vram_used_percent": round(((vram_total_mb - vram_free_mb) / max(1, vram_total_mb)) * 100, 1),
        "queue_running": running_count,
        "queue_pending": pending_count,
    }


def detect_comfyui_capabilities(base_url: str = COMFYUI_URL) -> dict[str, Any]:
    """Interroge /object_info pour détecter les nœuds ET les poids réellement installés sur .10:8188."""
    gpu = get_gpu_status(base_url=base_url)
    if not gpu.get("online"):
        return {
            "online": False,
            "base_url": base_url,
            "error": gpu.get("error", "comfyui_offline"),
            "available_backends": [],
            "ready_backends": [],
            "recommended_backend": "wan22_ti2v",
            "installer_win10": WIN10_INSTALLER_CMD,
            "setup_guide": RTX3060_12GB_SETUP_GUIDE,
        }

    obj_info = _http_get(f"{base_url}/object_info", timeout=12.0) or {}
    installed_nodes = set(obj_info.keys()) if isinstance(obj_info, dict) else set()

    models_installed = {
        "diffusion_models": _extract_combo_options(obj_info, "UNETLoader", "unet_name"),
        "gguf_unets": _extract_combo_options(obj_info, "UnetLoaderGGUF", "unet_name"),
        "loras": _extract_combo_options(obj_info, "LoraLoaderModelOnly", "lora_name"),
        "upscale_models": _extract_combo_options(obj_info, "UpscaleModelLoader", "model_name"),
        "text_encoders": _extract_combo_options(obj_info, "CLIPLoader", "clip_name"),
        "vaes": _extract_combo_options(obj_info, "VAELoader", "vae_name"),
        "checkpoints": _extract_combo_options(obj_info, "CheckpointLoaderSimple", "ckpt_name"),
    }

    backend_details: dict[str, dict[str, Any]] = {}
    available: list[str] = []
    ready_with_weights: list[str] = []

    for backend, sig_nodes in BACKEND_NODE_SIGNATURES.items():
        present = [n for n in sig_nodes if n in installed_nodes]
        nodes_ready = len(present) == len(sig_nodes) if backend == "wan22_14b_gguf" else bool(present)
        req_weights = BACKEND_REQUIRED_WEIGHTS.get(backend, {})
        matched_weights: dict[str, str] = {}
        missing_weights: list[str] = []
        for bucket, patterns in req_weights.items():
            installed_bucket = models_installed.get(bucket, [])
            for pat in patterns:
                hit = _find_installed_match(installed_bucket, pat)
                if hit:
                    if len(patterns) > 1:
                        matched_weights[f"{bucket}:{pat}"] = hit
                    else:
                        matched_weights[bucket] = hit
                else:
                    missing_weights.append(f"{bucket}:{pat}")

        weights_ready = nodes_ready and not missing_weights
        backend_details[backend] = {
            "ready": nodes_ready,
            "weights_ready": weights_ready,
            "matched_nodes": present,
            "matched_weights": matched_weights,
            "missing_weights": missing_weights,
            "expected_any_of": sig_nodes,
        }
        if nodes_ready:
            available.append(backend)
        if weights_ready:
            ready_with_weights.append(backend)

    has_native_video = "CreateVideo" in installed_nodes and "SaveVideo" in installed_nodes
    has_vhs = "VHS_VideoCombine" in installed_nodes
    has_gguf = "UnetLoaderGGUF" in installed_nodes

    preferred_order = ["wan22_14b_gguf", "wan22_ti2v", "wan_vace", "ltx2", "svd_xt"]
    recommended = next((b for b in preferred_order if b in ready_with_weights), None)
    if recommended is None:
        recommended = next((b for b in preferred_order if b in available), "wan22_ti2v")

    return {
        "online": True,
        "base_url": base_url,
        "gpu": gpu,
        "installed_node_count": len(installed_nodes),
        "has_native_mp4_video": has_native_video,
        "has_video_helper_suite": has_vhs,
        "has_gguf_loader": has_gguf,
        "models_installed": models_installed,
        "available_backends": available,
        "ready_backends": ready_with_weights,
        "recommended_backend": recommended,
        "backends": backend_details,
        "installer_win10": WIN10_INSTALLER_CMD,
        "missing_setup_guide": {
            k: v for k, v in RTX3060_12GB_SETUP_GUIDE.items() if k not in ready_with_weights
        },
    }


def upload_media_to_comfyui(
    file_path: Path, base_url: str = COMFYUI_URL, subfolder: str = "gladys_refs"
) -> dict[str, Any]:
    """Envoie une image ou vidéo de référence vers ComfyUI /upload/image."""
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
            "User-Agent": "Gladys-Cinematic-Agent/3.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30.0) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                return {
                    "ok": True,
                    "name": data.get("name", file_path.name),
                    "subfolder": data.get("subfolder", subfolder),
                }
    except Exception as e:
        return {"ok": False, "error": f"Upload ComfyUI échoué : {e}"}
    return {"ok": False, "error": "upload_unknown_failure"}


def build_wan22_ti2v_workflow(
    prompt: str,
    negative_prompt: str = (
        "blurry, deformed hands, extra fingers, distorted face, flickering, watermark, text, jitter, low quality"
    ),
    start_image_name: str | None = None,
    unet_name: str = "wan2.2_ti2v_5B_fp16.safetensors",
    clip_name: str = "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
    vae_name: str = "wan2.2_vae.safetensors",
    width: int = 512,
    height: int = 896,
    frames: int = 121,
    fps: float = 24.0,
    steps: int = 20,
    cfg: float = 5.0,
    shift: float = 8.0,
    seed: int = 42,
    filename_prefix: str = "video/gladys_wan22_showcase",
) -> dict[str, Any]:
    """Workflow API ComfyUI 0.20+ Wan 2.2 TI2V 5B (100 % nœuds natifs, FP8 RTX 3060 12 Go, MP4 H.264 24 FPS)."""
    w32 = _align_multiple(width, 32, 256)
    h32 = _align_multiple(height, 32, 256)
    length = _align_wan_frames(frames)

    graph: dict[str, Any] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": unet_name, "weight_dtype": "fp8_e4m3fn"},
            "_meta": {"title": "Wan 2.2 TI2V 5B (FP8 RTX 3060)"},
        },
        "2": {
            "class_type": "ModelSamplingSD3",
            "inputs": {"model": ["1", 0], "shift": shift},
            "_meta": {"title": "Wan 2.2 Flow Shift"},
        },
        "3": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip_name, "type": "wan", "device": "cpu"},
            "_meta": {"title": "UMT5-XXL FP8 (CPU offload VRAM)"},
        },
        "4": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": vae_name},
            "_meta": {"title": "Wan 2.2 VAE"},
        },
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": prompt, "clip": ["3", 0]},
            "_meta": {"title": "Prompt Positif"},
        },
        "6": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": negative_prompt, "clip": ["3", 0]},
            "_meta": {"title": "Prompt Négatif"},
        },
        "9": {
            "class_type": "Wan22ImageToVideoLatent",
            "inputs": {
                "vae": ["4", 0],
                "width": w32,
                "height": h32,
                "length": length,
                "batch_size": 1,
            },
            "_meta": {"title": "Wan 2.2 TI2V Latent (9:16 / 24fps)"},
        },
        "10": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": steps,
                "cfg": cfg,
                "sampler_name": "uni_pc",
                "scheduler": "simple",
                "denoise": 1.0,
                "model": ["2", 0],
                "positive": ["5", 0],
                "negative": ["6", 0],
                "latent_image": ["9", 0],
            },
            "_meta": {"title": "KSampler Wan 2.2 RTX 3060"},
        },
        "11": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["10", 0], "vae": ["4", 0]},
            "_meta": {"title": "VAE Decode"},
        },
        "12": {
            "class_type": "CreateVideo",
            "inputs": {"images": ["11", 0], "fps": fps},
            "_meta": {"title": "Create Video 24 FPS"},
        },
        "13": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["12", 0],
                "filename_prefix": filename_prefix,
                "format": "mp4",
                "codec": "h264",
            },
            "_meta": {"title": "Export MP4 H.264 Natif"},
        },
    }

    if start_image_name:
        graph["7"] = {
            "class_type": "LoadImage",
            "inputs": {"image": start_image_name},
            "_meta": {"title": "Image de Départ (Avatar / Produit)"},
        }
        graph["8"] = {
            "class_type": "ImageScale",
            "inputs": {
                "image": ["7", 0],
                "upscale_method": "lanczos",
                "width": w32,
                "height": h32,
                "crop": "center",
            },
            "_meta": {"title": "Recadrage 9:16 Exact"},
        }
        graph["9"]["inputs"]["start_image"] = ["8", 0]

    return graph


def build_wan22_i2v_14b_gguf_workflow(
    prompt: str,
    negative_prompt: str = (
        "blurry, deformed hands, extra fingers, distorted face, flickering, watermark, text, jitter, "
        "low quality, static frozen image, morphing artifacts, muddy lighting"
    ),
    start_image_name: str | None = None,
    high_noise_unet: str = "wan2.2_i2v_high_noise_14B_Q4_K_M.gguf",
    low_noise_unet: str = "wan2.2_i2v_low_noise_14B_Q4_K_M.gguf",
    high_noise_lora: str = "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors",
    low_noise_lora: str = "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors",
    use_lightx2v: bool = True,
    clip_name: str = "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
    vae_name: str = "wan_2.1_vae.safetensors",
    width: int = 544,
    height: int = 960,
    frames: int = 65,
    fps: float = 16.0,
    steps: int = 6,
    split_step: int | None = None,
    cfg: float | None = None,
    shift: float = 5.0,
    seed: int = 42,
    upscale_model: str | None = None,
    upscale_width: int = 1080,
    upscale_height: int = 1920,
    filename_prefix: str = "video/gladys_wan22_14b",
) -> dict[str, Any]:
    """Workflow API ComfyUI Wan 2.2 I2V A14B GGUF (High/Low Noise + LightX2V 4-step LoRAs + upscale optionnel)."""
    w16 = _align_multiple(width, 16, 256)
    h16 = _align_multiple(height, 16, 256)
    length = _align_wan_frames(frames)
    total_steps = max(2, int(steps))
    split = max(1, min(total_steps - 1, int(split_step) if split_step is not None else total_steps // 2))
    eff_cfg = float(cfg) if cfg is not None else (1.0 if use_lightx2v else 3.5)

    graph: dict[str, Any] = {
        "1a": {
            "class_type": "UnetLoaderGGUF",
            "inputs": {"unet_name": high_noise_unet},
            "_meta": {"title": "Wan 2.2 I2V A14B High-Noise (GGUF)"},
        },
        "1b": {
            "class_type": "UnetLoaderGGUF",
            "inputs": {"unet_name": low_noise_unet},
            "_meta": {"title": "Wan 2.2 I2V A14B Low-Noise (GGUF)"},
        },
    }

    high_model_ref = ["1a", 0]
    low_model_ref = ["1b", 0]
    if use_lightx2v and high_noise_lora and low_noise_lora:
        graph["2a"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {"model": ["1a", 0], "lora_name": high_noise_lora, "strength_model": 1.0},
            "_meta": {"title": "LightX2V 4-step LoRA High-Noise"},
        }
        graph["2b"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {"model": ["1b", 0], "lora_name": low_noise_lora, "strength_model": 1.0},
            "_meta": {"title": "LightX2V 4-step LoRA Low-Noise"},
        }
        high_model_ref = ["2a", 0]
        low_model_ref = ["2b", 0]

    graph.update(
        {
            "3a": {
                "class_type": "ModelSamplingSD3",
                "inputs": {"model": high_model_ref, "shift": shift},
                "_meta": {"title": "Wan 2.2 Flow Shift (High)"},
            },
            "3b": {
                "class_type": "ModelSamplingSD3",
                "inputs": {"model": low_model_ref, "shift": shift},
                "_meta": {"title": "Wan 2.2 Flow Shift (Low)"},
            },
            "4": {
                "class_type": "CLIPLoader",
                "inputs": {"clip_name": clip_name, "type": "wan", "device": "cpu"},
                "_meta": {"title": "UMT5-XXL FP8 (CPU offload VRAM)"},
            },
            "5": {
                "class_type": "VAELoader",
                "inputs": {"vae_name": vae_name},
                "_meta": {"title": "Wan 2.1 VAE (A14B)"},
            },
            "6": {
                "class_type": "CLIPTextEncode",
                "inputs": {"text": prompt, "clip": ["4", 0]},
                "_meta": {"title": "Prompt Positif"},
            },
            "7": {
                "class_type": "CLIPTextEncode",
                "inputs": {"text": negative_prompt, "clip": ["4", 0]},
                "_meta": {"title": "Prompt Négatif"},
            },
            "10": {
                "class_type": "WanImageToVideo",
                "inputs": {
                    "positive": ["6", 0],
                    "negative": ["7", 0],
                    "vae": ["5", 0],
                    "width": w16,
                    "height": h16,
                    "length": length,
                    "batch_size": 1,
                },
                "_meta": {"title": "Wan 2.2 I2V Conditioning"},
            },
            "11": {
                "class_type": "KSamplerAdvanced",
                "inputs": {
                    "model": ["3a", 0],
                    "add_noise": "enable",
                    "noise_seed": seed,
                    "steps": total_steps,
                    "cfg": eff_cfg,
                    "sampler_name": "euler",
                    "scheduler": "simple",
                    "positive": ["10", 0],
                    "negative": ["10", 1],
                    "latent_image": ["10", 2],
                    "start_at_step": 0,
                    "end_at_step": split,
                    "return_with_leftover_noise": "enable",
                },
                "_meta": {"title": f"KSampler High-Noise (0->{split})"},
            },
            "12": {
                "class_type": "KSamplerAdvanced",
                "inputs": {
                    "model": ["3b", 0],
                    "add_noise": "disable",
                    "noise_seed": 0,
                    "steps": total_steps,
                    "cfg": eff_cfg,
                    "sampler_name": "euler",
                    "scheduler": "simple",
                    "positive": ["10", 0],
                    "negative": ["10", 1],
                    "latent_image": ["11", 0],
                    "start_at_step": split,
                    "end_at_step": 10000,
                    "return_with_leftover_noise": "disable",
                },
                "_meta": {"title": f"KSampler Low-Noise ({split}->{total_steps})"},
            },
            "13": {
                "class_type": "VAEDecode",
                "inputs": {"samples": ["12", 0], "vae": ["5", 0]},
                "_meta": {"title": "VAE Decode"},
            },
        }
    )

    if start_image_name:
        graph["8"] = {
            "class_type": "LoadImage",
            "inputs": {"image": start_image_name},
            "_meta": {"title": "Image de Départ (Keyframe)"},
        }
        graph["9"] = {
            "class_type": "ImageScale",
            "inputs": {
                "image": ["8", 0],
                "upscale_method": "lanczos",
                "width": w16,
                "height": h16,
                "crop": "center",
            },
            "_meta": {"title": "Recadrage 9:16 Exact"},
        }
        graph["10"]["inputs"]["start_image"] = ["9", 0]

    video_images_ref = ["13", 0]
    if upscale_model:
        graph["14"] = {
            "class_type": "UpscaleModelLoader",
            "inputs": {"model_name": upscale_model},
            "_meta": {"title": "Upscale Model (4x-UltraSharp)"},
        }
        graph["15"] = {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {"upscale_model": ["14", 0], "image": ["13", 0]},
            "_meta": {"title": "AI Upscale 4x"},
        }
        graph["16"] = {
            "class_type": "ImageScale",
            "inputs": {
                "image": ["15", 0],
                "upscale_method": "lanczos",
                "width": int(upscale_width),
                "height": int(upscale_height),
                "crop": "center",
            },
            "_meta": {"title": f"Resize {upscale_width}x{upscale_height}"},
        }
        video_images_ref = ["16", 0]

    graph["17"] = {
        "class_type": "CreateVideo",
        "inputs": {"images": video_images_ref, "fps": fps},
        "_meta": {"title": f"Create Video {int(fps)} FPS"},
    }
    graph["18"] = {
        "class_type": "SaveVideo",
        "inputs": {
            "video": ["17", 0],
            "filename_prefix": filename_prefix,
            "format": "mp4",
            "codec": "h264",
        },
        "_meta": {"title": "Export MP4 H.264 Natif"},
    }
    return graph


def build_wan_vace_multiref_workflow(
    prompt: str,
    negative_prompt: str = "blurry, deformed face, swapped left right, low quality, watermark, jitter, static",
    ref_image_name: str | None = "reference_sheet_4views.png",
    ref_video_name: str | None = None,
    unet_name: str = "wan2.1_vace_1.3B_fp16.safetensors",
    clip_name: str = "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
    vae_name: str = "wan_2.1_vae.safetensors",
    width: int = 480,
    height: int = 832,
    frames: int = 49,
    steps: int = 20,
    cfg: float = 5.5,
    shift: float = 5.0,
    strength: float = 1.0,
    control_mode: str = "raw",
    canny_low: float = 0.12,
    canny_high: float = 0.30,
    seed: int = 42,
    filename_prefix: str = "video/gladys_wan_vace",
    prev_tail_video_name: str | None = None,
    overlap_frames: int = 0,
) -> dict[str, Any]:
    """Workflow API ComfyUI 0.20+ Wan 2.1 VACE multi-références / v2v (avec TrimVideoLatent + SaveVideo MP4 natif)."""
    w16 = _align_multiple(width, 16, 256)
    h16 = _align_multiple(height, 16, 256)
    use_chaining = bool(ref_video_name and prev_tail_video_name and int(overlap_frames) > 0)
    if use_chaining:
        ov = max(5, ((int(overlap_frames) - 1) // 4) * 4 + 1)
        raw_f = max(ov + 4, int(frames))
        length = ((raw_f - 1) // 4) * 4 + 1
        new_frames = max(4, length - ov)
    else:
        ov = 0
        length = _align_wan_frames(frames)
        new_frames = length
    safe_strength = max(0.0, min(float(strength), 2.0))
    mode_norm = (control_mode or "raw").strip().lower()

    vace_inputs: dict[str, Any] = {
        "positive": ["4", 0],
        "negative": ["5", 0],
        "vae": ["3", 0],
        "width": w16,
        "height": h16,
        "length": length,
        "batch_size": 1,
        "strength": safe_strength,
    }

    graph: dict[str, Any] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": unet_name, "weight_dtype": "fp8_e4m3fn"},
            "_meta": {"title": "Wan VACE UNET (12Go VRAM)"},
        },
        "1b": {
            "class_type": "ModelSamplingSD3",
            "inputs": {"model": ["1", 0], "shift": shift},
            "_meta": {"title": "Wan 2.1 Flow Shift"},
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip_name, "type": "wan", "device": "cpu"},
            "_meta": {"title": "UMT5-XXL Text Encoder FP8 (CPU)"},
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
    }
    if ref_image_name:
        graph["6"] = {
            "class_type": "LoadImage",
            "inputs": {"image": ref_image_name},
            "_meta": {"title": "Référence Personnage / Style"},
        }
        vace_inputs["reference_image"] = ["6", 0]

    graph.update(
        {
            "7": {
                "class_type": "WanVaceToVideo",
                "inputs": vace_inputs,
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
                    "model": ["1b", 0],
                    "positive": ["7", 0],
                    "negative": ["7", 1],
                    "latent_image": ["7", 2],
                },
                "_meta": {"title": "KSampler Wan VACE RTX 3060"},
            },
            "8b": {
                "class_type": "TrimVideoLatent",
                "inputs": {"samples": ["8", 0], "trim_amount": ["7", 3]},
                "_meta": {"title": "Trim Reference Frame Latent"},
            },
            "9": {
                "class_type": "VAEDecode",
                "inputs": {"samples": ["8b", 0], "vae": ["3", 0]},
                "_meta": {"title": "VAE Decode"},
            },
            "10": {
                "class_type": "CreateVideo",
                "inputs": {"images": ["9", 0], "fps": 16.0},
                "_meta": {"title": "Create Video 16 FPS"},
            },
            "10b": {
                "class_type": "SaveVideo",
                "inputs": {
                    "video": ["10", 0],
                    "filename_prefix": filename_prefix,
                    "format": "mp4",
                    "codec": "h264",
                },
                "_meta": {"title": "Export MP4 H.264 Wan VACE"},
            },
        }
    )
    if ref_video_name:
        graph["11"] = {
            "class_type": "LoadVideo",
            "inputs": {"file": ref_video_name},
            "_meta": {"title": "Vidéo Contrôle V2V"},
        }
        graph["12"] = {
            "class_type": "GetVideoComponents",
            "inputs": {"video": ["11", 0]},
            "_meta": {"title": "Extraction Frames Contrôle"},
        }
        graph["12b"] = {
            "class_type": "ImageScale",
            "inputs": {
                "image": ["12", 0],
                "upscale_method": "lanczos",
                "width": w16,
                "height": h16,
                "crop": "center",
            },
            "_meta": {"title": "Resize Frames Contrôle"},
        }
        if use_chaining:
            graph["12b_trim"] = {
                "class_type": "ImageFromBatch",
                "inputs": {"image": ["12b", 0], "batch_index": 0, "length": new_frames},
                "_meta": {"title": "Troncature Frames Contrôle"},
            }
            ctrl_src: list[Any] = ["12b_trim", 0]
        else:
            ctrl_src = ["12b", 0]

        if mode_norm == "canny":
            graph["12c"] = {
                "class_type": "Canny",
                "inputs": {
                    "image": ctrl_src,
                    "low_threshold": float(canny_low),
                    "high_threshold": float(canny_high),
                },
                "_meta": {"title": "Contours Canny V2V"},
            }
            new_ctrl_ref: list[Any] = ["12c", 0]
        else:
            new_ctrl_ref = ctrl_src

        if use_chaining:
            graph["13"] = {
                "class_type": "LoadVideo",
                "inputs": {"file": prev_tail_video_name},
                "_meta": {"title": "Tail RGB Segment Précédent"},
            }
            graph["14"] = {
                "class_type": "GetVideoComponents",
                "inputs": {"video": ["13", 0]},
                "_meta": {"title": "Extraction Frames Tail"},
            }
            graph["14b"] = {
                "class_type": "ImageScale",
                "inputs": {
                    "image": ["14", 0],
                    "upscale_method": "lanczos",
                    "width": w16,
                    "height": h16,
                    "crop": "center",
                },
                "_meta": {"title": "Resize Tail RGB"},
            }
            graph["14c"] = {
                "class_type": "ImageFromBatch",
                "inputs": {"image": ["14b", 0], "batch_index": 0, "length": ov},
                "_meta": {"title": "Sélection Frames Overlap"},
            }
            graph["15"] = {
                "class_type": "ImageBatch",
                "inputs": {"image1": ["14c", 0], "image2": new_ctrl_ref},
                "_meta": {"title": "Concat Tail RGB + Contrôle"},
            }
            graph["7"]["inputs"]["control_video"] = ["15", 0]

            # Masque temporel VACE : 0.0 (inactive) préserve le tail RGB, 1.0 (reactive) génère le nouveau contrôle
            graph["16a"] = {
                "class_type": "SolidMask",
                "inputs": {"value": 0.0, "width": w16, "height": h16},
                "_meta": {"title": "Masque Préservation (0.0)"},
            }
            graph["16b"] = {
                "class_type": "MaskToImage",
                "inputs": {"mask": ["16a", 0]},
                "_meta": {"title": "MaskToImage Tail"},
            }
            graph["16c"] = {
                "class_type": "RepeatImageBatch",
                "inputs": {"image": ["16b", 0], "amount": ov},
                "_meta": {"title": "Répétition Masque Tail"},
            }
            graph["17a"] = {
                "class_type": "SolidMask",
                "inputs": {"value": 1.0, "width": w16, "height": h16},
                "_meta": {"title": "Masque Génération (1.0)"},
            }
            graph["17b"] = {
                "class_type": "MaskToImage",
                "inputs": {"mask": ["17a", 0]},
                "_meta": {"title": "MaskToImage Nouveau"},
            }
            graph["17c"] = {
                "class_type": "RepeatImageBatch",
                "inputs": {"image": ["17b", 0], "amount": new_frames},
                "_meta": {"title": "Répétition Masque Nouveau"},
            }
            graph["18a"] = {
                "class_type": "ImageBatch",
                "inputs": {"image1": ["16c", 0], "image2": ["17c", 0]},
                "_meta": {"title": "Concat Séquence Masques"},
            }
            graph["18b"] = {
                "class_type": "ImageToMask",
                "inputs": {"image": ["18a", 0], "channel": "red"},
                "_meta": {"title": "Masque Contrôle Wan VACE"},
            }
            graph["7"]["inputs"]["control_masks"] = ["18b", 0]
        else:
            graph["7"]["inputs"]["control_video"] = new_ctrl_ref
    return graph


def build_wan_vace_flf_workflow(
    start_image_name: str,
    end_image_name: str,
    prompt: str,
    negative_prompt: str = "blurry, deformed face, swapped left right, low quality, watermark, jitter, static",
    ref_image_name: str | None = None,
    unet_name: str = "wan2.1_vace_1.3B_fp16.safetensors",
    clip_name: str = "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
    vae_name: str = "wan_2.1_vae.safetensors",
    width: int = 480,
    height: int = 832,
    frames: int = 33,
    steps: int = 18,
    cfg: float = 5.5,
    shift: float = 5.0,
    strength: float = 1.0,
    seed: int = 42,
    filename_prefix: str = "video/gladys_game_to_real",
) -> dict[str, Any]:
    """Workflow Wan 2.1 VACE First-Last-Frame (morphing 3D -> Live-Action) sans duplication."""
    w16 = _align_multiple(width, 16, 256)
    h16 = _align_multiple(height, 16, 256)
    length = _align_wan_frames(max(9, int(frames)))
    mid_frames = max(1, length - 2)

    graph = build_wan_vace_multiref_workflow(
        prompt=prompt,
        negative_prompt=negative_prompt,
        ref_image_name=ref_image_name or end_image_name,
        ref_video_name=None,
        unet_name=unet_name,
        clip_name=clip_name,
        vae_name=vae_name,
        width=w16,
        height=h16,
        frames=length,
        steps=steps,
        cfg=cfg,
        shift=shift,
        strength=strength,
        control_mode="raw",
        seed=seed,
        filename_prefix=filename_prefix,
    )

    graph.update(
        {
            "20": {
                "class_type": "LoadImage",
                "inputs": {"image": start_image_name},
                "_meta": {"title": "First Frame (Capture 3D)"},
            },
            "20b": {
                "class_type": "ImageScale",
                "inputs": {
                    "image": ["20", 0],
                    "upscale_method": "lanczos",
                    "width": w16,
                    "height": h16,
                    "crop": "center",
                },
                "_meta": {"title": "Resize First Frame"},
            },
            "21": {
                "class_type": "LoadImage",
                "inputs": {"image": end_image_name},
                "_meta": {"title": "Last Frame (Cible Live-Action)"},
            },
            "21b": {
                "class_type": "ImageScale",
                "inputs": {
                    "image": ["21", 0],
                    "upscale_method": "lanczos",
                    "width": w16,
                    "height": h16,
                    "crop": "center",
                },
                "_meta": {"title": "Resize Last Frame"},
            },
            "22a": {
                "class_type": "SolidMask",
                "inputs": {"value": 0.5, "width": w16, "height": h16},
                "_meta": {"title": "Gris Neutre Intermédiaire"},
            },
            "22b": {
                "class_type": "MaskToImage",
                "inputs": {"mask": ["22a", 0]},
                "_meta": {"title": "Image Grise Intermédiaire"},
            },
            "22c": {
                "class_type": "RepeatImageBatch",
                "inputs": {"image": ["22b", 0], "amount": mid_frames},
                "_meta": {"title": "Répétition Frames Transition"},
            },
            "23a": {
                "class_type": "ImageBatch",
                "inputs": {"image1": ["20b", 0], "image2": ["22c", 0]},
                "_meta": {"title": "First + Mid"},
            },
            "23b": {
                "class_type": "ImageBatch",
                "inputs": {"image1": ["23a", 0], "image2": ["21b", 0]},
                "_meta": {"title": "Control Video First-Mid-Last"},
            },
            "24a": {
                "class_type": "SolidMask",
                "inputs": {"value": 0.0, "width": w16, "height": h16},
                "_meta": {"title": "Masque Verrouillé (0.0)"},
            },
            "24b": {
                "class_type": "MaskToImage",
                "inputs": {"mask": ["24a", 0]},
                "_meta": {"title": "MaskToImage Verrouillé"},
            },
            "25a": {
                "class_type": "SolidMask",
                "inputs": {"value": 1.0, "width": w16, "height": h16},
                "_meta": {"title": "Masque Génération (1.0)"},
            },
            "25b": {
                "class_type": "MaskToImage",
                "inputs": {"mask": ["25a", 0]},
                "_meta": {"title": "MaskToImage Génération"},
            },
            "25c": {
                "class_type": "RepeatImageBatch",
                "inputs": {"image": ["25b", 0], "amount": mid_frames},
                "_meta": {"title": "Répétition Masque Transition"},
            },
            "26a": {
                "class_type": "ImageBatch",
                "inputs": {"image1": ["24b", 0], "image2": ["25c", 0]},
                "_meta": {"title": "Masques First + Mid"},
            },
            "26b": {
                "class_type": "ImageBatch",
                "inputs": {"image1": ["26a", 0], "image2": ["24b", 0]},
                "_meta": {"title": "Masques First-Mid-Last"},
            },
            "27": {
                "class_type": "ImageToMask",
                "inputs": {"image": ["26b", 0], "channel": "red"},
                "_meta": {"title": "Control Masks Wan VACE FLF"},
            },
        }
    )
    graph["7"]["inputs"]["control_video"] = ["23b", 0]
    graph["7"]["inputs"]["control_masks"] = ["27", 0]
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
    filename_prefix: str = "video/gladys_ltx2",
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
            "inputs": {"clip_name": clip_name, "type": "ltxv", "device": "cpu"},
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
            "class_type": "CreateVideo",
            "inputs": {"images": ["8", 0], "fps": fps},
            "_meta": {"title": "Create Video LTX"},
        },
        "9b": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["9", 0],
                "filename_prefix": filename_prefix,
                "format": "mp4",
                "codec": "h264",
            },
            "_meta": {"title": "Export MP4 LTX-2"},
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


def trigger_workflow(
    workflow_path: Path | None = None,
    workflow_graph: dict[str, Any] | None = None,
    base_url: str = COMFYUI_URL,
) -> dict[str, Any]:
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
        headers={"Content-Type": "application/json", "User-Agent": "Gladys-Cinematic-Agent/3.0"},
    )

    try:
        with urllib.request.urlopen(req, timeout=20.0) as resp:
            if resp.status == 200:
                res_json = json.loads(resp.read().decode("utf-8"))
                return {
                    "ok": True,
                    "prompt_id": res_json.get("prompt_id"),
                    "number": res_json.get("number"),
                    "node_errors": res_json.get("node_errors") or {},
                }
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:500]
        return {"ok": False, "error": f"HTTP {e.code}: {body}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}

    return {"ok": False, "error": "unknown_failure"}


def wait_for_comfyui_video(
    prompt_id: str,
    dest_path: Path,
    base_url: str = COMFYUI_URL,
    timeout_s: float = 900.0,
    poll_interval_s: float = 4.0,
) -> dict[str, Any]:
    """Attend la fin d'un job ComfyUI et télécharge le MP4/WEBM généré vers `dest_path`."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        hist = _http_get(f"{base_url}/history/{prompt_id}", timeout=10.0)
        if isinstance(hist, dict) and prompt_id in hist:
            entry = hist[prompt_id]
            status = entry.get("status", {})
            if status.get("status_str") == "error":
                return {"ok": False, "error": f"ComfyUI execution error: {status}"}
            outputs = entry.get("outputs", {})
            for node_out in outputs.values():
                if not isinstance(node_out, dict):
                    continue
                for key in ("videos", "gifs", "images"):
                    items = node_out.get(key)
                    if not isinstance(items, list):
                        continue
                    for item in items:
                        fname = str(item.get("filename", ""))
                        if not fname.lower().endswith((".mp4", ".webm", ".mkv", ".mov")):
                            continue
                        sub = str(item.get("subfolder", ""))
                        ftype = str(item.get("type", "output"))
                        qs = urllib.parse.urlencode({"filename": fname, "subfolder": sub, "type": ftype})
                        dl_url = f"{base_url}/view?{qs}"
                        dest_path.parent.mkdir(parents=True, exist_ok=True)
                        with urllib.request.urlopen(dl_url, timeout=60.0) as resp:
                            dest_path.write_bytes(resp.read())
                        return {
                            "ok": True,
                            "local_path": str(dest_path),
                            "comfy_filename": fname,
                            "comfy_subfolder": sub,
                            "size_bytes": dest_path.stat().st_size,
                        }
            if status.get("completed"):
                return {"ok": False, "error": f"Job {prompt_id} terminé sans sortie vidéo détectée."}
        time.sleep(poll_interval_s)
    return {"ok": False, "error": f"Timeout ({timeout_s}s) en attendant ComfyUI prompt_id={prompt_id}"}


def _extract_last_frame(video_path: Path, out_png: Path) -> bool:
    """Extrait proprement la dernière frame d'un MP4 pour enchaîner le Plan 2 sans coupure."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-sseof",
        "-0.12",
        "-i",
        str(video_path),
        "-update",
        "1",
        "-q:v",
        "2",
        str(out_png),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return proc.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 1000


def _stitch_showcase_clips(shot1_mp4: Path, shot2_mp4: Path, final_mp4: Path) -> dict[str, Any]:
    """Assemble Plan 1 (5s) + Plan 2 (5s) en un MP4 vertical 1080×1920 30fps H.264 prêt TikTok/Shorts."""
    final_mp4.parent.mkdir(parents=True, exist_ok=True)
    # Crossfade ultra-court 0.12s ou concat propre + upscale lanczos 1080x1920 30fps
    filter_complex = (
        "[0:v]fps=30,scale=1080:1920:flags=lanczos:force_original_aspect_ratio=increase,"
        "crop=1080:1920,setsar=1[v0];"
        "[1:v]fps=30,scale=1080:1920:flags=lanczos:force_original_aspect_ratio=increase,"
        "crop=1080:1920,setsar=1[v1];"
        "[v0][v1]concat=n=2:v=1:a=0,format=yuv420p[v]"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(shot1_mp4),
        "-i",
        str(shot2_mp4),
        "-filter_complex",
        filter_complex,
        "-map",
        "[v]",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "19",
        "-movflags",
        "+faststart",
        str(final_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not final_mp4.is_file():
        return {"ok": False, "error": f"ffmpeg stitch échoué: {proc.stderr[-300:]}"}
    return {
        "ok": True,
        "final_mp4": str(final_mp4),
        "size_mb": round(final_mp4.stat().st_size / (1024 * 1024), 2),
    }


def _resolve_avatar_reference(avatar_stem: str) -> tuple[Path | None, Path | None, str]:
    """Résout (start_image, sheet_4views, display_name) depuis tools/studio_content_engine/output/vrm_factory/."""
    stem = avatar_stem.strip()
    if not stem:
        return None, None, ""
    avatar_dir = VRM_FACTORY_DIR / stem
    if not avatar_dir.is_dir():
        # Recherche souple insensible à la casse
        for child in VRM_FACTORY_DIR.iterdir() if VRM_FACTORY_DIR.is_dir() else []:
            if child.is_dir() and child.name.lower() == stem.lower():
                avatar_dir = child
                break
    if not avatar_dir.is_dir():
        return None, None, stem.replace("_", " ")

    # Chercher la meilleure image plein-pied portrait (thumbnail > vue FRONT > sheet)
    start_img: Path | None = None
    for candidate in (
        avatar_dir / "thumbnail.png",
        avatar_dir / "_sheet_views" / "view_FACE.png",
        avatar_dir / "_sheet_views" / "view_3_4.png",
        avatar_dir / "_sheet_views" / "01_FRONT.png",
        avatar_dir / "_sheet_views" / "front.png",
    ):
        if candidate.is_file():
            start_img = candidate
            break
    if start_img is None:
        pngs = sorted(p for p in avatar_dir.glob("*.png") if "sheet" not in p.name.lower())
        if pngs:
            start_img = pngs[0]

    sheet_img: Path | None = None
    for candidate in (
        avatar_dir / "reference_sheet_4views.png",
        avatar_dir / f"{avatar_dir.name.lower()}_sheet_4views.png",
    ):
        if candidate.is_file():
            sheet_img = candidate
            break
    if sheet_img is None:
        sheets = sorted(avatar_dir.glob("*sheet*4views*.png"))
        if sheets:
            sheet_img = sheets[0]

    if start_img is None:
        start_img = sheet_img

    display = avatar_dir.name.replace("LBG_", "").replace("_", " ").strip()
    return start_img, sheet_img, display


def _enqueue_promo_video(
    slug: str,
    title: str,
    mp4_path: Path,
    hashtags: str,
    itch_url: str = "https://sdesharches.itch.io/cyber-fantasy-avatar-pack-1",
    gumroad_url: str = "https://teome.gumroad.com/l/cyber-fantasy-avatar-pack-1",
) -> dict[str, Any]:
    """Ajoute une vitrine 10s finalisée en tête de la file promo YouTube Shorts + TikTok."""
    queue: list[dict[str, Any]] = []
    if PROMO_QUEUE_PATH.is_file():
        try:
            loaded = json.loads(PROMO_QUEUE_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                queue = loaded
        except Exception:
            queue = []

    entry = {
        "pack_slug": f"SHOWCASE_{slug.upper()}",
        "title": title[:95],
        "mp4_path": str(mp4_path.resolve()),
        "youtube_description": (
            f"✨ {title}\n"
            f"Rendu IA 100 % local (Wan 2.2 · RTX 3060) à partir de nos avatars 3D CC0 (.VRM + Godot 4 .GLB).\n\n"
            f"📥 Pack complet sur itch.io : {itch_url}\n"
            f"📥 Pack complet sur Gumroad : {gumroad_url}\n\n"
            f"#Shorts {hashtags}"
        ),
        "youtube_tags": ["shorts", "vrm", "vtuber", "3d avatar", "godot", "cc0", "ai video", "lbg studios"],
        "tiktok_caption": f"{title} ✨ Lien en bio ({itch_url}) #fyp {hashtags}",
        "status": "pending",
        "queued_at": datetime.now().isoformat(timespec="seconds"),
    }
    queue.insert(0, entry)
    PROMO_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROMO_QUEUE_PATH.write_text(json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "queue_path": str(PROMO_QUEUE_PATH), "entry": entry}


def build_showcase_10s(
    avatar_stem: str = "",
    image_path: Path | None = None,
    subject: str = "",
    preset: str = "avatar_boutique",
    custom_prompt_shot1: str = "",
    custom_prompt_shot2: str = "",
    width: int = 512,
    height: int = 896,
    frames_per_shot: int = 121,
    steps: int = 20,
    seed: int = 42,
    dry_run: bool = False,
    wait_and_stitch: bool = True,
    queue_promo: bool = False,
    base_url: str = COMFYUI_URL,
) -> dict[str, Any]:
    """Produit (ou prépare) une vidéo Vitrine 10 s verticale 9:16 (2×5 s enchaînés via Wan 2.2 TI2V 5B).

    Compatible à la fois avec :
    - Option 3 : un avatar 3D / pack boutique (`avatar_stem="LBG_Nova_Valkyrie"` ou `"Lia_NeonEcho"`)
    - Option 1 : n'importe quelle photo produit / tenue (`image_path=Path(...)`)
    """
    preset_key = preset if preset in SHOWCASE_PRESETS else "avatar_boutique"
    preset_cfg = SHOWCASE_PRESETS[preset_key]

    resolved_img = image_path
    sheet_img: Path | None = None
    display_name = subject.strip()

    if avatar_stem.strip():
        av_img, av_sheet, av_display = _resolve_avatar_reference(avatar_stem)
        if resolved_img is None:
            resolved_img = av_img
        sheet_img = av_sheet
        if not display_name:
            display_name = f"3D cyber-fantasy character {av_display}"

    if not display_name:
        if resolved_img is not None:
            display_name = resolved_img.stem.replace("_", " ")
        else:
            display_name = "futuristic cyber-fantasy avatar"

    slug = _slugify(avatar_stem or (resolved_img.stem if resolved_img else display_name))
    out_dir = SHOWCASE_OUT_DIR / f"{slug}_{preset_key}"
    out_dir.mkdir(parents=True, exist_ok=True)

    p1 = custom_prompt_shot1.strip() or preset_cfg["shot1_prompt"].format(subject=display_name)
    p2 = custom_prompt_shot2.strip() or preset_cfg["shot2_prompt"].format(subject=display_name)
    neg = preset_cfg["negative_prompt"]

    w32 = _align_multiple(width, 32, 256)
    h32 = _align_multiple(height, 32, 256)
    f_aligned = _align_wan_frames(frames_per_shot)
    approx_duration_s = round((f_aligned * 2) / 24.0, 1)

    # Vérifier ComfyUI + poids Wan 2.2 TI2V si pas dry_run
    caps = detect_comfyui_capabilities(base_url=base_url) if not dry_run else None
    weights_ok = bool(caps and "wan22_ti2v" in caps.get("ready_backends", []))
    matched_w = (caps or {}).get("backends", {}).get("wan22_ti2v", {}).get("matched_weights", {})
    unet_name = matched_w.get("diffusion_models", "wan2.2_ti2v_5B_fp16.safetensors")
    clip_name = matched_w.get("text_encoders", "umt5_xxl_fp8_e4m3fn_scaled.safetensors")
    vae_name = matched_w.get("vaes", "wan2.2_vae.safetensors")

    ref_name_preview = resolved_img.name if resolved_img else "start_image.png"
    wf1 = build_wan22_ti2v_workflow(
        prompt=p1,
        negative_prompt=neg,
        start_image_name=ref_name_preview if resolved_img else None,
        unet_name=unet_name,
        clip_name=clip_name,
        vae_name=vae_name,
        width=w32,
        height=h32,
        frames=f_aligned,
        steps=steps,
        seed=seed,
        filename_prefix=f"video/showcase_{slug}_shot1",
    )
    wf2 = build_wan22_ti2v_workflow(
        prompt=p2,
        negative_prompt=neg,
        start_image_name=f"gladys_refs/{slug}_shot1_lastframe.png",
        unet_name=unet_name,
        clip_name=clip_name,
        vae_name=vae_name,
        width=w32,
        height=h32,
        frames=f_aligned,
        steps=steps,
        seed=seed + 1,
        filename_prefix=f"video/showcase_{slug}_shot2",
    )

    wf1_path = out_dir / "shot_01_wan22.json"
    wf2_path = out_dir / "shot_02_wan22.json"
    wf1_path.write_text(json.dumps(wf1, indent=2, ensure_ascii=False), encoding="utf-8")
    wf2_path.write_text(json.dumps(wf2, indent=2, ensure_ascii=False), encoding="utf-8")

    plan_md = out_dir / "SHOWCASE_PLAN.md"
    plan_md.write_text(
        "\n".join(
            [
                f"# Vitrine 10 s 9:16 — {display_name}",
                "",
                f"- **Preset** : `{preset_key}` ({preset_cfg['label']})",
                f"- **Backend** : `wan22_ti2v` (Wan 2.2 TI2V 5B FP8, 24 FPS natif, 0 € local RTX 3060 `.10:8188`)",
                f"- **Résolution génération** : `{w32}×{h32}` → assemblage final `1080×1920` 30 FPS H.264",
                f"- **Durée cible** : `{approx_duration_s} s` (`2 × {f_aligned} frames @ 24 fps`)",
                f"- **Image source** : `{resolved_img or 'Text-to-Video (aucune image)'}`",
                f"- **Sheet 4 vues (réf)** : `{sheet_img or 'N/A'}`",
                "",
                "## Plan 1 (0–5 s) — Hook & Pose",
                f"> {p1}",
                "",
                "## Plan 2 (5–10 s) — Zoom Détails & Pose Finale (chaîné sur la dernière frame du Plan 1)",
                f"> {p2}",
                "",
                "## Lancer le rendu complet sur .10 (après installation des poids)",
                "```bash",
                f"python3 tools/gladys_cinematic_pipeline.py showcase-10s "
                + (f"--avatar {avatar_stem} " if avatar_stem else "")
                + (f"--image {resolved_img} " if (resolved_img and not avatar_stem) else "")
                + f"--preset {preset_key} --queue-promo",
                "```",
                "",
            ]
        ),
        encoding="utf-8",
    )

    result: dict[str, Any] = {
        "ok": True,
        "mode": "showcase_10s",
        "backend": "wan22_ti2v",
        "preset": preset_key,
        "subject": display_name,
        "resolution_gen": f"{w32}x{h32}",
        "resolution_final": "1080x1920",
        "duration_target_s": approx_duration_s,
        "source_image": str(resolved_img) if resolved_img else None,
        "output_dir": str(out_dir),
        "plan_md": str(plan_md),
        "workflows": [str(wf1_path), str(wf2_path)],
    }

    if dry_run:
        result["dry_run"] = True
        result["status"] = "workflows_exported"
        return result

    if not caps or not caps.get("online"):
        result["ok"] = False
        result["status"] = "comfyui_offline"
        result["error"] = "ComfyUI (.10:8188) est hors ligne. Workflows exportés prêts à l'emploi."
        return result

    if not weights_ok:
        result["ok"] = False
        result["status"] = "weights_missing"
        result["missing_weights"] = caps.get("backends", {}).get("wan22_ti2v", {}).get("missing_weights", [])
        result["installer_win10"] = WIN10_INSTALLER_CMD
        result["error"] = (
            "Les poids Wan 2.2 TI2V 5B ne sont pas encore téléchargés sur .10. "
            f"Lance {WIN10_INSTALLER_CMD} sur le PC Windows (.10) puis relance cette commande."
        )
        return result

    # --- Exécution live 2×5 s sur ComfyUI .10:8188 ---
    if resolved_img and resolved_img.is_file():
        up1 = upload_media_to_comfyui(resolved_img, base_url=base_url)
        if not up1.get("ok"):
            result["ok"] = False
            result["error"] = up1.get("error")
            return result
        uploaded_img1 = f"{up1['subfolder']}/{up1['name']}" if up1.get("subfolder") else up1["name"]
        wf1["7"]["inputs"]["image"] = uploaded_img1
        wf1_path.write_text(json.dumps(wf1, indent=2, ensure_ascii=False), encoding="utf-8")

    sub1 = trigger_workflow(workflow_graph=wf1, base_url=base_url)
    if not sub1.get("ok"):
        result["ok"] = False
        result["error"] = f"Soumission Plan 1 échouée : {sub1.get('error')}"
        return result

    result["shot1_prompt_id"] = sub1.get("prompt_id")
    if not wait_and_stitch:
        result["status"] = "shot1_submitted_async"
        return result

    shot1_mp4 = out_dir / "shot_01_raw.mp4"
    dl1 = wait_for_comfyui_video(str(sub1["prompt_id"]), shot1_mp4, base_url=base_url)
    if not dl1.get("ok"):
        result["ok"] = False
        result["error"] = dl1.get("error")
        return result
    result["shot1_mp4"] = str(shot1_mp4)

    last_frame_png = out_dir / f"{slug}_shot1_lastframe.png"
    if not _extract_last_frame(shot1_mp4, last_frame_png):
        result["ok"] = False
        result["error"] = "Extraction de la dernière frame du Plan 1 échouée (ffmpeg)."
        return result

    up2 = upload_media_to_comfyui(last_frame_png, base_url=base_url)
    if not up2.get("ok"):
        result["ok"] = False
        result["error"] = up2.get("error")
        return result
    uploaded_img2 = f"{up2['subfolder']}/{up2['name']}" if up2.get("subfolder") else up2["name"]
    wf2["7"]["inputs"]["image"] = uploaded_img2
    wf2_path.write_text(json.dumps(wf2, indent=2, ensure_ascii=False), encoding="utf-8")

    sub2 = trigger_workflow(workflow_graph=wf2, base_url=base_url)
    if not sub2.get("ok"):
        result["ok"] = False
        result["error"] = f"Soumission Plan 2 échouée : {sub2.get('error')}"
        return result
    result["shot2_prompt_id"] = sub2.get("prompt_id")

    shot2_mp4 = out_dir / "shot_02_raw.mp4"
    dl2 = wait_for_comfyui_video(str(sub2["prompt_id"]), shot2_mp4, base_url=base_url)
    if not dl2.get("ok"):
        result["ok"] = False
        result["error"] = dl2.get("error")
        return result
    result["shot2_mp4"] = str(shot2_mp4)

    final_mp4 = out_dir / f"showcase_10s_{slug}.mp4"
    stitched = _stitch_showcase_clips(shot1_mp4, shot2_mp4, final_mp4)
    if not stitched.get("ok"):
        result["ok"] = False
        result["error"] = stitched.get("error")
        return result

    result["status"] = "rendered"
    result["final_mp4"] = stitched["final_mp4"]
    result["final_size_mb"] = stitched["size_mb"]

    if queue_promo:
        qres = _enqueue_promo_video(
            slug=slug,
            title=f"{display_name} — Vitrine 3D Showcase",
            mp4_path=final_mp4,
            hashtags=preset_cfg["hashtags"],
        )
        result["promo_queued"] = qres.get("ok", False)
        result["promo_queue_path"] = qres.get("queue_path")

    return result


def generate_cinematic_clip(
    prompt: str,
    backend: str = "auto",
    ref_image: Path | None = None,
    ref_video: Path | None = None,
    width: int = 512,
    height: int = 896,
    frames: int = 81,
    steps: int = 20,
    seed: int = 42,
    upscale_model: str | None = None,
    dry_run: bool = False,
    base_url: str = COMFYUI_URL,
) -> dict[str, Any]:
    """Point d'entrée haut niveau pour Gladys : choisit le moteur, uploade les refs et soumet le rendu."""
    caps = (
        detect_comfyui_capabilities(base_url=base_url)
        if not dry_run
        else {
            "online": False,
            "available_backends": ["wan22_ti2v", "wan22_14b_gguf", "wan_vace", "ltx2", "svd_xt"],
            "ready_backends": ["wan22_ti2v", "wan22_14b_gguf", "wan_vace", "ltx2", "svd_xt"],
            "recommended_backend": "wan22_ti2v",
            "backends": {},
        }
    )

    chosen = backend
    if chosen == "auto":
        if ref_video:
            chosen = "wan_vace"
        elif "wan22_ti2v" in caps.get("ready_backends", []) or dry_run:
            chosen = "wan22_ti2v"
        elif ref_image:
            chosen = "wan_vace" if "wan_vace" in caps.get("ready_backends", []) else caps.get("recommended_backend", "wan22_ti2v")
        else:
            chosen = caps.get("recommended_backend", "wan22_ti2v")

    uploaded_img = ref_image.name if ref_image else "reference_sheet_4views.png"
    uploaded_vid = ref_video.name if ref_video else None

    if not dry_run:
        if not caps.get("online"):
            return {
                "ok": False,
                "backend": chosen,
                "error": "ComfyUI (.10:8188) est hors ligne — allume ComfyUI sur le poste .10 ou utilise --dry-run.",
                "setup_guide": RTX3060_12GB_SETUP_GUIDE.get(chosen),
            }
        b_info = caps.get("backends", {}).get(chosen, {})
        if chosen not in caps.get("available_backends", []):
            return {
                "ok": False,
                "backend": chosen,
                "error": f"Le moteur '{chosen}' n'est pas installé sur ComfyUI .10:8188.",
                "available_backends": caps.get("available_backends", []),
                "setup_guide": RTX3060_12GB_SETUP_GUIDE.get(chosen),
            }
        if not b_info.get("weights_ready", False):
            inst_cmd = WIN10_WAN14B_INSTALLER_CMD if chosen == "wan22_14b_gguf" else WIN10_INSTALLER_CMD
            return {
                "ok": False,
                "backend": chosen,
                "error": (
                    f"Les poids du moteur '{chosen}' manquent sur ComfyUI .10:8188 : "
                    f"{', '.join(b_info.get('missing_weights', []))}. "
                    f"Lance {inst_cmd} sur le PC Windows (.10)."
                ),
                "missing_weights": b_info.get("missing_weights", []),
                "installer_win10": inst_cmd,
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

    matched_w = caps.get("backends", {}).get(chosen, {}).get("matched_weights", {})
    if chosen == "wan22_ti2v":
        wf = build_wan22_ti2v_workflow(
            prompt=prompt,
            start_image_name=uploaded_img if ref_image else None,
            unet_name=matched_w.get("diffusion_models", "wan2.2_ti2v_5B_fp16.safetensors"),
            clip_name=matched_w.get("text_encoders", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
            vae_name=matched_w.get("vaes", "wan2.2_vae.safetensors"),
            width=width,
            height=height,
            frames=frames,
            steps=steps,
            seed=seed,
        )
    elif chosen == "wan22_14b_gguf":
        wf = build_wan22_i2v_14b_gguf_workflow(
            prompt=prompt,
            start_image_name=uploaded_img if ref_image else None,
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
            steps=steps,
            seed=seed,
            upscale_model=(upscale_model or None),
        )
    elif chosen == "wan_vace":
        wf = build_wan_vace_multiref_workflow(
            prompt=prompt,
            ref_image_name=uploaded_img,
            ref_video_name=uploaded_vid,
            unet_name=matched_w.get("diffusion_models", "wan2.1_vace_1.3B_fp16.safetensors"),
            clip_name=matched_w.get("text_encoders", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
            vae_name=matched_w.get("vaes", "wan_2.1_vae.safetensors"),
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


def _probe_video_info(video_path: Path) -> dict[str, Any]:
    """Retourne durée et présence d'une piste audio via ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type",
        "-of",
        "json",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return {"duration": 0.0, "has_audio": False}
    try:
        data = json.loads(proc.stdout or "{}")
    except Exception:
        return {"duration": 0.0, "has_audio": False}
    dur = float((data.get("format") or {}).get("duration") or 0.0)
    streams = data.get("streams") or []
    has_audio = any(isinstance(s, dict) and s.get("codec_type") == "audio" for s in streams)
    return {"duration": dur, "has_audio": has_audio}


def _make_preview_strip(video_path: Path, out_jpg: Path) -> bool:
    """Crée une planche de contrôle 4 frames horizontales."""
    info = _probe_video_info(video_path)
    dur = max(0.5, float(info.get("duration") or 5.0))
    fps_expr = f"4/{dur:.3f}"
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-vf",
        f"fps={fps_expr},scale=360:-1,tile=4x1",
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(out_jpg),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return proc.returncode == 0 and out_jpg.is_file() and out_jpg.stat().st_size > 1000


def run_video_to_video(
    *,
    input_video: Path,
    style_image: Path | None = None,
    style_video: Path | None = None,
    prompt: str = "",
    start_sec: float = 0.0,
    duration_sec: float = 5.0,
    width: int = 480,
    height: int = 832,
    frames: int = 81,
    steps: int = 20,
    cfg: float = 5.5,
    strength: float = 0.85,
    control_mode: str = "canny",
    crop_hud: bool = False,
    seed: int = 42,
    output_path: Path | None = None,
    copy_to_transfert: bool = True,
    dry_run: bool = False,
    base_url: str = COMFYUI_URL,
) -> dict[str, Any]:
    """Pipeline Video-to-Video Wan 2.1 VACE : contrôle mouvement + transfert de style + audio original."""
    in_path = Path(input_video).expanduser()
    if not in_path.is_absolute():
        in_path = (REPO_ROOT / in_path).resolve()
    if not in_path.is_file():
        return {"ok": False, "error": f"Vidéo d'entrée introuvable : {in_path}"}

    s_img_path = Path(style_image).expanduser() if style_image else None
    if s_img_path and not s_img_path.is_absolute():
        s_img_path = (REPO_ROOT / s_img_path).resolve()
    if s_img_path and not s_img_path.is_file():
        return {"ok": False, "error": f"Image de style introuvable : {s_img_path}"}

    s_vid_path = Path(style_video).expanduser() if style_video else None
    if s_vid_path and not s_vid_path.is_absolute():
        s_vid_path = (REPO_ROOT / s_vid_path).resolve()
    if s_vid_path and not s_vid_path.is_file():
        return {"ok": False, "error": f"Vidéo de style introuvable : {s_vid_path}"}

    w16 = _align_multiple(width, 16, 256)
    h16 = _align_multiple(height, 16, 256)
    target_frames = frames if frames > 0 else max(17, int(round(duration_sec * 16.0)) + 1)
    length = _align_wan_frames(target_frames)
    clip_dur = round(length / 16.0, 3)

    slug_base = _slugify(in_path.stem)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    work_dir = V2V_OUT_DIR / f"{slug_base}_{int(start_sec)}s_{stamp}"
    work_dir.mkdir(parents=True, exist_ok=True)

    control_clip = work_dir / "control_clip.mp4"
    scale_filter = f"fps=16,scale={w16}:{h16}:flags=lanczos:force_original_aspect_ratio=increase,crop={w16}:{h16},setsar=1"
    if crop_hud:
        vf_ctrl = f"crop=iw*0.76:ih*0.76:(iw-iw*0.76)/2:ih*0.13,{scale_filter}"
    else:
        vf_ctrl = scale_filter

    ctrl_cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{max(0.0, float(start_sec)):.3f}",
        "-i",
        str(in_path),
        "-vf",
        vf_ctrl,
        "-frames:v",
        str(length),
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "16",
        "-pix_fmt",
        "yuv420p",
        str(control_clip),
    ]
    ctrl_proc = subprocess.run(ctrl_cmd, capture_output=True, text=True, check=False)
    if ctrl_proc.returncode != 0 or not control_clip.is_file():
        return {"ok": False, "error": f"Extraction clip contrôle échouée : {ctrl_proc.stderr[-300:]}"}

    style_ref_png: Path | None = None
    if s_img_path:
        style_ref_png = work_dir / "style_ref.png"
        shutil.copy2(s_img_path, style_ref_png)
    elif s_vid_path:
        style_ref_png = work_dir / "style_ref.png"
        sv_info = _probe_video_info(s_vid_path)
        sv_dur = float(sv_info.get("duration") or 4.0)
        seek_t = min(2.0, max(0.2, sv_dur * 0.4))
        ref_cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{seek_t:.2f}",
            "-i",
            str(s_vid_path),
            "-vf",
            "crop=iw:ih*0.93:0:0",
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(style_ref_png),
        ]
        ref_proc = subprocess.run(ref_cmd, capture_output=True, text=True, check=False)
        if ref_proc.returncode != 0 or not style_ref_png.is_file():
            return {"ok": False, "error": f"Extraction frame style échouée : {ref_proc.stderr[-300:]}"}

    effective_prompt = (prompt or "").strip() or (
        "Photorealistic cinematic live concert footage of the futuristic female cyborg singer from the reference image, "
        "glowing cyan bob haircut, sleek white and metallic silver cybernetic armor bodysuit with glowing turquoise neon seams, "
        "dancing energetically on a dark smoky concert stage with dramatic magenta and cyan spotlights, "
        "35mm cinema lens, crisp natural motion, no text, no HUD, no watermark"
    )

    if dry_run:
        wf = build_wan_vace_multiref_workflow(
            prompt=effective_prompt,
            ref_image_name=style_ref_png.name if style_ref_png else None,
            ref_video_name=control_clip.name,
            width=w16,
            height=h16,
            frames=length,
            steps=steps,
            cfg=cfg,
            strength=strength,
            control_mode=control_mode,
            seed=seed,
            filename_prefix=f"video/v2v_{slug_base}",
        )
        wf_path = work_dir / "v2v_workflow.json"
        wf_path.write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")
        return {
            "ok": True,
            "dry_run": True,
            "backend": "wan_vace",
            "work_dir": str(work_dir),
            "control_clip": str(control_clip),
            "style_ref": str(style_ref_png) if style_ref_png else None,
            "workflow_path": str(wf_path),
            "node_count": len(wf),
            "width": w16,
            "height": h16,
            "frames": length,
            "strength": strength,
            "control_mode": control_mode,
            "crop_hud": crop_hud,
            "workflow": wf,
        }

    caps = detect_comfyui_capabilities(base_url=base_url)
    if not caps.get("online"):
        return {"ok": False, "error": "ComfyUI (.10:8188) est hors ligne."}
    b_info = (caps.get("backends") or {}).get("wan_vace", {})
    if not b_info.get("weights_ready", False):
        return {
            "ok": False,
            "error": f"Poids wan_vace manquants sur .10:8188 : {b_info.get('missing_weights', [])}",
        }

    uploaded_img_name: str | None = None
    if style_ref_png:
        up_img = upload_media_to_comfyui(style_ref_png, base_url=base_url)
        if not up_img.get("ok"):
            return {"ok": False, "error": up_img.get("error")}
        uploaded_img_name = f"{up_img['subfolder']}/{up_img['name']}" if up_img.get("subfolder") else up_img["name"]

    up_vid = upload_media_to_comfyui(control_clip, base_url=base_url)
    if not up_vid.get("ok"):
        return {"ok": False, "error": up_vid.get("error")}
    uploaded_vid_name = f"{up_vid['subfolder']}/{up_vid['name']}" if up_vid.get("subfolder") else up_vid["name"]

    matched_w = b_info.get("matched_weights", {})
    wf = build_wan_vace_multiref_workflow(
        prompt=effective_prompt,
        ref_image_name=uploaded_img_name,
        ref_video_name=uploaded_vid_name,
        unet_name=matched_w.get("diffusion_models", "wan2.1_vace_1.3B_fp16.safetensors"),
        clip_name=matched_w.get("text_encoders", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
        vae_name=matched_w.get("vaes", "wan_2.1_vae.safetensors"),
        width=w16,
        height=h16,
        frames=length,
        steps=steps,
        cfg=cfg,
        strength=strength,
        control_mode=control_mode,
        seed=seed,
        filename_prefix=f"video/v2v_{slug_base}",
    )
    wf_path = work_dir / "v2v_workflow.json"
    wf_path.write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")

    trig = trigger_workflow(workflow_graph=wf, base_url=base_url)
    if not trig.get("ok") or not trig.get("prompt_id"):
        return {"ok": False, "error": trig.get("error") or "Soumission Wan VACE échouée", "trigger": trig}

    prompt_id = str(trig["prompt_id"])
    raw_v2v = work_dir / "raw_v2v.mp4"
    wait_res = wait_for_comfyui_video(prompt_id, raw_v2v, base_url=base_url, timeout_s=1500.0)
    if not wait_res.get("ok"):
        return {"ok": False, "prompt_id": prompt_id, "error": wait_res.get("error")}

    if output_path:
        final_mp4 = Path(output_path).expanduser()
        if not final_mp4.is_absolute():
            final_mp4 = (REPO_ROOT / final_mp4).resolve()
    else:
        final_mp4 = work_dir / f"{slug_base}_v2v_1080x1920.mp4"
    final_mp4.parent.mkdir(parents=True, exist_ok=True)

    in_info = _probe_video_info(in_path)
    up_filter = "fps=30,scale=1080:1920:flags=lanczos:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,format=yuv420p"
    if in_info.get("has_audio"):
        post_cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_v2v),
            "-ss",
            f"{max(0.0, float(start_sec)):.3f}",
            "-t",
            f"{clip_dur:.3f}",
            "-i",
            str(in_path),
            "-vf",
            up_filter,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(final_mp4),
        ]
    else:
        post_cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_v2v),
            "-vf",
            up_filter,
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-movflags",
            "+faststart",
            str(final_mp4),
        ]
    post_proc = subprocess.run(post_cmd, capture_output=True, text=True, check=False)
    if post_proc.returncode != 0 or not final_mp4.is_file():
        return {"ok": False, "prompt_id": prompt_id, "error": f"Post-traitement ffmpeg échoué : {post_proc.stderr[-300:]}"}

    preview_jpg = work_dir / "preview_4frames.jpg"
    _make_preview_strip(final_mp4, preview_jpg)

    transfert_copy: str | None = None
    if copy_to_transfert:
        t_dir = REPO_ROOT / "transfert_temp"
        t_dir.mkdir(parents=True, exist_ok=True)
        t_dest = (t_dir / final_mp4.name).resolve()
        if t_dest != final_mp4.resolve():
            shutil.copy2(final_mp4, t_dest)
        transfert_copy = str(t_dest)

    final_info = _probe_video_info(final_mp4)
    return {
        "ok": True,
        "backend": "wan_vace",
        "prompt_id": prompt_id,
        "final_mp4": str(final_mp4),
        "transfert_copy": transfert_copy,
        "windows_path": f"A:\\LBG_Studios\\transfert_temp\\{Path(transfert_copy).name}" if transfert_copy else None,
        "raw_v2v": str(raw_v2v),
        "control_clip": str(control_clip),
        "style_ref": str(style_ref_png) if style_ref_png else None,
        "preview_4frames": str(preview_jpg) if preview_jpg.is_file() else None,
        "duration_sec": round(float(final_info.get("duration") or clip_dur), 2),
        "has_audio": bool(final_info.get("has_audio")),
        "size_mb": round(final_mp4.stat().st_size / (1024 * 1024), 2),
        "control_mode": control_mode,
        "strength": strength,
        "crop_hud": crop_hud,
    }


def export_default_workflows() -> list[str]:
    """Écrit les templates JSON Wan 2.2 TI2V (9:16), Wan VACE (multi-réf) et LTX-2 prêts pour ComfyUI .10."""
    WORKFLOW_DIR.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []

    wan22_path = WORKFLOW_DIR / "wan22_ti2v_showcase_9x16_rtx3060_workflow.json"
    wan22_wf = build_wan22_ti2v_workflow(
        prompt=SHOWCASE_PRESETS["avatar_boutique"]["shot1_prompt"].format(subject="Nova Valkyrie 3D avatar"),
        start_image_name="thumbnail.png",
        width=512,
        height=896,
        frames=121,
    )
    wan22_path.write_text(json.dumps(wan22_wf, indent=2, ensure_ascii=False), encoding="utf-8")
    saved.append(str(wan22_path))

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


def postprocess_cinema_1080p(
    src_mp4: Path,
    dst_mp4: Path,
    target_fps: int = 24,
    upscale_lanczos: bool = False,
    interpolate_fps: bool = True,
) -> dict[str, Any]:
    """Post-traitement cinéma 1080×1920 : upscale Lanczos optionnel, interpolation 16→24 fps et grade H.264 CRF 17."""
    dst_mp4.parent.mkdir(parents=True, exist_ok=True)
    filters: list[str] = []
    if upscale_lanczos:
        filters.append("scale=1080:1920:flags=lanczos:force_original_aspect_ratio=increase,crop=1080:1920")
    if interpolate_fps and int(target_fps) > 16:
        filters.append(f"minterpolate=fps={int(target_fps)}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1")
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
    return {
        "ok": True,
        "output_mp4": str(dst_mp4),
        "size_bytes": dst_mp4.stat().st_size,
        "target_fps": int(target_fps) if interpolate_fps else 16,
    }


def _is_oom_error_msg(err_str: str) -> bool:
    low = (err_str or "").lower()
    return any(
        k in low
        for k in ("out of memory", "cuda oom", "allocation on device", "memoryerror", "not enough memory", "oom")
    )


def run_quality_clip(
    image_path: Path,
    prompt: str,
    negative_prompt: str = (
        "blurry, deformed hands, extra fingers, distorted face, flickering, watermark, text, jitter, "
        "low quality, static frozen image, morphing artifacts, muddy lighting"
    ),
    output_mp4: Path | None = None,
    width: int | None = None,
    height: int | None = None,
    frames: int | None = None,
    steps: int | None = None,
    upscale_model: str | None = None,
    use_upscale: bool = True,
    target_fps: int | None = None,
    interpolate_fps: bool = True,
    timeout_s: float | None = None,
    seed: int = 42,
    dry_run: bool = False,
    base_url: str = COMFYUI_URL,
) -> dict[str, Any]:
    """Pipeline studio « Qualité d'abord » : Wan 2.2 I2V A14B GGUF + LightX2V + 4x-UltraSharp + 16→24 fps."""
    prof = QUALITY_FIRST_PROFILE
    eff_w = int(width or prof["width"])
    eff_h = int(height or prof["height"])
    eff_f = int(frames or prof["frames"])
    eff_steps = int(steps or prof["steps"])
    eff_fps = float(prof["fps"])
    eff_target_fps = int(target_fps or prof["target_fps"])
    eff_timeout = float(timeout_s or prof["timeout_s"])
    eff_upscale = (upscale_model or str(prof["upscale_model"])) if use_upscale else None

    if not image_path.is_file():
        return {"ok": False, "error": f"Image de départ introuvable : {image_path}"}

    slug = _slugify(image_path.stem)
    run_dir = SHOWCASE_OUT_DIR / f"quality_{slug}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    final_mp4 = output_mp4 or (REPO_ROOT / "transfert_temp" / f"quality14b_{slug}_1080p.mp4")

    if dry_run:
        wf = build_wan22_i2v_14b_gguf_workflow(
            prompt=prompt,
            negative_prompt=negative_prompt,
            start_image_name=f"gladys_refs/{image_path.name}",
            width=eff_w,
            height=eff_h,
            frames=eff_f,
            fps=eff_fps,
            steps=eff_steps,
            cfg=float(prof["cfg"]),
            shift=float(prof["shift"]),
            seed=seed,
            upscale_model=eff_upscale,
            upscale_width=int(prof["upscale_width"]),
            upscale_height=int(prof["upscale_height"]),
            filename_prefix=f"video/quality14b_{slug}",
        )
        run_dir.mkdir(parents=True, exist_ok=True)
        wf_path = run_dir / "quality_workflow_dryrun.json"
        wf_path.write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")
        return {
            "ok": True,
            "dry_run": True,
            "profile": prof,
            "workflow_path": str(wf_path),
            "node_count": len(wf),
            "upscale_model": eff_upscale,
            "target_fps": eff_target_fps,
            "interpolate_fps": interpolate_fps,
            "timeout_s": eff_timeout,
            "output_mp4": str(final_mp4),
        }

    caps = detect_comfyui_capabilities(base_url=base_url)
    if not caps.get("online"):
        return {"ok": False, "error": "ComfyUI (.10:8188) est hors ligne."}
    b_info = caps.get("backends", {}).get("wan22_14b_gguf", {})
    if not b_info.get("weights_ready"):
        return {
            "ok": False,
            "error": "Poids Wan 2.2 I2V A14B GGUF manquants sur .10:8188.",
            "missing_weights": b_info.get("missing_weights", []),
            "installer_win10": WIN10_WAN14B_INSTALLER_CMD,
        }

    installed_upscalers = caps.get("models_installed", {}).get("upscale_models", [])
    if eff_upscale and eff_upscale not in installed_upscalers:
        eff_upscale = None

    up = upload_media_to_comfyui(image_path, base_url=base_url)
    if not up.get("ok"):
        return {"ok": False, "error": up.get("error")}
    uploaded_name = f"{up['subfolder']}/{up['name']}" if up.get("subfolder") else up["name"]
    matched_w = b_info.get("matched_weights", {})

    attempts = [eff_upscale]
    if eff_upscale:
        attempts.append(None)

    run_dir.mkdir(parents=True, exist_ok=True)
    raw_mp4 = run_dir / f"{slug}_raw.mp4"
    last_err = None
    for idx, cur_upscale in enumerate(attempts):
        wf = build_wan22_i2v_14b_gguf_workflow(
            prompt=prompt,
            negative_prompt=negative_prompt,
            start_image_name=uploaded_name,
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
            width=eff_w,
            height=eff_h,
            frames=eff_f,
            fps=eff_fps,
            steps=eff_steps,
            cfg=float(prof["cfg"]),
            shift=float(prof["shift"]),
            seed=seed,
            upscale_model=cur_upscale,
            upscale_width=int(prof["upscale_width"]),
            upscale_height=int(prof["upscale_height"]),
            filename_prefix=f"video/quality14b_{slug}",
        )
        (run_dir / "quality_workflow.json").write_text(
            json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        t0 = time.monotonic()
        trig = trigger_workflow(workflow_graph=wf, base_url=base_url)
        if not trig.get("ok"):
            last_err = str(trig.get("error"))
            break
        prompt_id = trig["prompt_id"]
        res = wait_for_comfyui_video(
            prompt_id=prompt_id,
            dest_path=raw_mp4,
            base_url=base_url,
            timeout_s=eff_timeout,
            poll_interval_s=5.0,
        )
        elapsed = round(time.monotonic() - t0, 2)
        if res.get("ok"):
            pp = postprocess_cinema_1080p(
                src_mp4=raw_mp4,
                dst_mp4=final_mp4,
                target_fps=eff_target_fps,
                upscale_lanczos=(cur_upscale is None),
                interpolate_fps=interpolate_fps,
            )
            return {
                "ok": bool(pp.get("ok")),
                "prompt_id": prompt_id,
                "elapsed_s": elapsed,
                "upscale_model": cur_upscale,
                "fallback_no_ai_upscale": idx > 0,
                "raw_mp4": str(raw_mp4),
                "output_mp4": pp.get("output_mp4"),
                "size_bytes": pp.get("size_bytes"),
                "target_fps": pp.get("target_fps"),
                "error": pp.get("error"),
            }
        last_err = str(res.get("error"))
        if cur_upscale and _is_oom_error_msg(last_err):
            continue
        break

    return {"ok": False, "error": last_err or "quality_clip_failed"}


def _stitch_quality_sequence(
    segment_entries: list[dict[str, Any]],
    dst_mp4: Path,
    target_fps: int = 24,
    interpolate_fps: bool = True,
    audio_path: Path | None = None,
) -> dict[str, Any]:
    """Assemble des segments bruts 16 fps (chaînés last-frame ou multi-angles) en un MP4 cinéma 1080×1920 unique.

    - Les segments avec `chained=True` retirent leur frame 0 (`trim=start_frame=1`) pour éviter tout micro-gel.
    - Un seul passage `minterpolate` 16→24 fps + grade cinéma + CRF 17 est appliqué à la fin.
    """
    if not segment_entries:
        return {"ok": False, "error": "no_segments_to_stitch"}
    dst_mp4.parent.mkdir(parents=True, exist_ok=True)

    inputs: list[str] = []
    chains: list[str] = []
    concat_labels: list[str] = []
    est_dur_s = 0.0
    for idx, entry in enumerate(segment_entries):
        seg_path = Path(entry["path"])
        if not seg_path.is_file():
            return {"ok": False, "error": f"segment_missing:{seg_path}"}
        chained = bool(entry.get("chained", False))
        inputs.extend(["-i", str(seg_path)])
        info = _probe_video_info(seg_path)
        seg_dur = float(info.get("duration") or 0.0)
        est_dur_s += max(0.0, seg_dur - (1.0 / 16.0 if chained else 0.0))
        trim_expr = "trim=start_frame=1,setpts=PTS-STARTPTS" if chained else "setpts=PTS-STARTPTS"
        chains.append(
            f"[{idx}:v]scale=1080:1920:flags=lanczos:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,setsar=1,fps=16,{trim_expr}[v{idx}]"
        )
        concat_labels.append(f"[v{idx}]")

    n_seg = len(segment_entries)
    post_filters: list[str] = []
    if interpolate_fps and int(target_fps) > 16:
        post_filters.append(f"minterpolate=fps={int(target_fps)}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1")
    post_filters.extend(["noise=alls=3:allf=t+u", "eq=contrast=1.03:saturation=1.04", "format=yuv420p"])
    chains.append(f"{''.join(concat_labels)}concat=n={n_seg}:v=1:a=0,{','.join(post_filters)}[vout]")

    use_audio = bool(audio_path and Path(audio_path).is_file())
    if use_audio:
        a_idx = n_seg
        inputs.extend(["-i", str(audio_path)])
        fade_parts = ["afade=t=in:st=0:d=0.6"]
        if est_dur_s > 2.2:
            fade_out_st = max(0.6, round(est_dur_s - 1.2, 2))
            fade_parts.append(f"afade=t=out:st={fade_out_st}:d=1.1")
        chains.append(f"[{a_idx}:a]{','.join(fade_parts)}[aout]")

    cmd = [
        "ffmpeg",
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(chains),
        "-map",
        "[vout]",
    ]
    if use_audio:
        cmd.extend(["-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-shortest"])
    cmd.extend(["-c:v", "libx264", "-preset", "slow", "-crf", "17", "-movflags", "+faststart", str(dst_mp4)])

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not dst_mp4.is_file():
        return {"ok": False, "error": proc.stderr[-500:]}
    return {
        "ok": True,
        "output_mp4": str(dst_mp4),
        "size_bytes": dst_mp4.stat().st_size,
        "segment_count": n_seg,
        "target_fps": int(target_fps) if interpolate_fps else 16,
        "has_audio": use_audio,
    }


def _save_seq_state(state_path: Path, state: dict[str, Any]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = datetime.now().isoformat(timespec="seconds")
    state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def run_quality_sequence(
    plan_cfg: dict[str, Any],
    dry_run: bool = False,
    base_url: str = COMFYUI_URL,
) -> dict[str, Any]:
    """Pipeline résumable multi-segments (chaînage last-frame + multi-angles Blender) sur Wan 2.2 A14B GGUF."""
    prof = QUALITY_FIRST_PROFILE
    name = _slugify(str(plan_cfg.get("name") or "quality_seq"))
    work_dir = Path(str(plan_cfg.get("work_dir") or (REPO_ROOT / "tools" / "studio_content_engine" / "output" / "sequences" / name)))
    output_mp4 = Path(str(plan_cfg.get("output_mp4") or (REPO_ROOT / "transfert_temp" / f"seq14b_{name}_1080p_24fps.mp4")))
    audio_raw = plan_cfg.get("audio_path")
    audio_path = Path(str(audio_raw)) if audio_raw else None

    width = int(plan_cfg.get("width") or prof["width"])
    height = int(plan_cfg.get("height") or prof["height"])
    frames_per_seg = int(plan_cfg.get("frames_per_segment") or prof["frames"])
    steps = int(plan_cfg.get("steps") or prof["steps"])
    cfg_val = float(plan_cfg.get("cfg") if plan_cfg.get("cfg") is not None else prof["cfg"])
    shift_val = float(plan_cfg.get("shift") if plan_cfg.get("shift") is not None else prof["shift"])
    fps = float(plan_cfg.get("fps") or prof["fps"])
    target_fps = int(plan_cfg.get("target_fps") or prof["target_fps"])
    interpolate_fps = bool(plan_cfg.get("interpolate_fps", True))
    timeout_s = float(plan_cfg.get("timeout_s") or prof["timeout_s"])
    neg_prompt = str(
        plan_cfg.get("negative_prompt")
        or (
            "blurry, deformed hands, extra fingers, distorted face, flickering, watermark, text, jitter, "
            "low quality, static frozen image, morphing artifacts, muddy lighting"
        )
    )
    upscale_model_raw = plan_cfg.get("upscale_model", prof["upscale_model"])
    upscale_model: str | None = str(upscale_model_raw) if upscale_model_raw else None

    shots = plan_cfg.get("shots") or []
    if not shots:
        return {"ok": False, "error": "empty_shots_plan"}

    work_dir.mkdir(parents=True, exist_ok=True)
    state_path = work_dir / "state.json"

    planned_entries: list[dict[str, Any]] = []
    for s_idx, shot in enumerate(shots):
        shot_id = _slugify(str(shot.get("id") or f"shot{s_idx + 1:02d}"))
        start_img = Path(str(shot.get("start_image") or ""))
        seg_count = max(1, int(shot.get("segments") or 1))
        base_seed = int(shot.get("seed", 42))
        prompts = shot.get("prompts") or [str(shot.get("prompt") or "")]
        if not prompts or not any(str(p).strip() for p in prompts):
            return {"ok": False, "error": f"missing_prompt_for_{shot_id}"}
        for k in range(1, seg_count + 1):
            prompt_k = str(prompts[min(k - 1, len(prompts) - 1)])
            raw_mp4 = work_dir / f"{shot_id}_seg{k:02d}_raw.mp4"
            last_png = work_dir / f"{shot_id}_seg{k - 1:02d}_last.png" if k >= 2 else None
            planned_entries.append(
                {
                    "shot_id": shot_id,
                    "seg_index": k,
                    "chained": k >= 2,
                    "start_image": str(start_img) if k == 1 else str(last_png),
                    "prev_raw": str(work_dir / f"{shot_id}_seg{k - 1:02d}_raw.mp4") if k >= 2 else None,
                    "raw_mp4": str(raw_mp4),
                    "prompt": prompt_k,
                    "seed": base_seed + (k - 1),
                }
            )

    state: dict[str, Any] = {
        "name": name,
        "output_mp4": str(output_mp4),
        "audio_path": str(audio_path) if audio_path else None,
        "width": width,
        "height": height,
        "frames_per_segment": frames_per_seg,
        "steps": steps,
        "upscale_model": upscale_model,
        "target_fps": target_fps,
        "interpolate_fps": interpolate_fps,
        "total_segments": len(planned_entries),
        "segments": {},
        "status": "dry_run" if dry_run else "running",
    }

    if dry_run:
        wf_files: list[str] = []
        for entry in planned_entries:
            key = f"{entry['shot_id']}_seg{entry['seg_index']:02d}"
            wf = build_wan22_i2v_14b_gguf_workflow(
                prompt=entry["prompt"],
                negative_prompt=neg_prompt,
                start_image_name=f"gladys_refs/{Path(entry['start_image']).name}",
                width=width,
                height=height,
                frames=frames_per_seg,
                fps=fps,
                steps=steps,
                cfg=cfg_val,
                shift=shift_val,
                seed=entry["seed"],
                upscale_model=upscale_model,
                upscale_width=int(prof["upscale_width"]),
                upscale_height=int(prof["upscale_height"]),
                filename_prefix=f"video/seq14b_{name}_{key}",
            )
            wf_path = work_dir / f"{key}_dryrun_workflow.json"
            wf_path.write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")
            wf_files.append(str(wf_path))
            state["segments"][key] = {
                "status": "planned",
                "chained": entry["chained"],
                "raw_mp4": entry["raw_mp4"],
                "workflow_path": str(wf_path),
            }
        _save_seq_state(state_path, state)
        return {
            "ok": True,
            "dry_run": True,
            "name": name,
            "work_dir": str(work_dir),
            "state_path": str(state_path),
            "total_segments": len(planned_entries),
            "workflows": wf_files,
            "stitch_preview": [
                {"path": e["raw_mp4"], "chained": e["chained"]} for e in planned_entries
            ],
            "output_mp4": str(output_mp4),
        }

    caps = detect_comfyui_capabilities(base_url=base_url)
    if not caps.get("online"):
        state["status"] = "offline"
        _save_seq_state(state_path, state)
        return {"ok": False, "partial": False, "error": "ComfyUI (.10:8188) est hors ligne.", "state_path": str(state_path)}
    b_info = caps.get("backends", {}).get("wan22_14b_gguf", {})
    if not b_info.get("weights_ready"):
        state["status"] = "missing_weights"
        _save_seq_state(state_path, state)
        return {
            "ok": False,
            "partial": False,
            "error": "Poids Wan 2.2 I2V A14B GGUF manquants sur .10:8188.",
            "missing_weights": b_info.get("missing_weights", []),
            "installer_win10": WIN10_WAN14B_INSTALLER_CMD,
        }

    installed_upscalers = caps.get("models_installed", {}).get("upscale_models", [])
    if upscale_model and upscale_model not in installed_upscalers:
        upscale_model = None
    matched_w = b_info.get("matched_weights", {})

    stitch_entries: list[dict[str, Any]] = []
    for entry in planned_entries:
        key = f"{entry['shot_id']}_seg{entry['seg_index']:02d}"
        raw_mp4 = Path(entry["raw_mp4"])

        # Reprise automatique si le segment brut est déjà rendu et valide
        if raw_mp4.is_file() and raw_mp4.stat().st_size > 50_000:
            info = _probe_video_info(raw_mp4)
            if float(info.get("duration") or 0.0) > 0.5:
                print(f"[SKIP] {key} déjà rendu ({raw_mp4.stat().st_size} bytes, {info['duration']:.2f}s)", flush=True)
                state["segments"][key] = {
                    "status": "done",
                    "reused": True,
                    "chained": entry["chained"],
                    "raw_mp4": str(raw_mp4),
                    "size_bytes": raw_mp4.stat().st_size,
                    "duration_s": round(float(info["duration"]), 2),
                }
                _save_seq_state(state_path, state)
                stitch_entries.append({"path": raw_mp4, "chained": entry["chained"]})
                continue

        # Vérifier la disponibilité de ComfyUI avant chaque nouveau segment (ex: arrêt nocturne .10)
        gpu_live = get_gpu_status(base_url=base_url)
        if not gpu_live.get("online"):
            state["status"] = "interrupted_offline"
            _save_seq_state(state_path, state)
            return {
                "ok": False,
                "partial": True,
                "error": f"ComfyUI (.10:8188) injoignable avant {key}.",
                "completed_segments": len(stitch_entries),
                "total_segments": len(planned_entries),
                "state_path": str(state_path),
            }

        input_img = Path(entry["start_image"])
        if entry["chained"]:
            prev_raw = Path(str(entry["prev_raw"]))
            if not prev_raw.is_file() or not _extract_last_frame(prev_raw, input_img):
                state["status"] = "error"
                _save_seq_state(state_path, state)
                return {
                    "ok": False,
                    "partial": bool(stitch_entries),
                    "error": f"Impossible d'extraire la dernière frame de {prev_raw} vers {input_img}.",
                    "state_path": str(state_path),
                }
        if not input_img.is_file():
            state["status"] = "error"
            _save_seq_state(state_path, state)
            return {"ok": False, "partial": bool(stitch_entries), "error": f"Image d'entrée introuvable : {input_img}"}

        up = upload_media_to_comfyui(input_img, base_url=base_url)
        if not up.get("ok"):
            state["status"] = "interrupted_upload"
            _save_seq_state(state_path, state)
            return {"ok": False, "partial": bool(stitch_entries), "error": up.get("error"), "state_path": str(state_path)}
        uploaded_name = f"{up['subfolder']}/{up['name']}" if up.get("subfolder") else up["name"]

        attempts = [upscale_model]
        if upscale_model:
            attempts.append(None)

        seg_ok = False
        last_err = None
        for idx, cur_upscale in enumerate(attempts):
            wf = build_wan22_i2v_14b_gguf_workflow(
                prompt=entry["prompt"],
                negative_prompt=neg_prompt,
                start_image_name=uploaded_name,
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
                frames=frames_per_seg,
                fps=fps,
                steps=steps,
                cfg=cfg_val,
                shift=shift_val,
                seed=entry["seed"],
                upscale_model=cur_upscale,
                upscale_width=int(prof["upscale_width"]),
                upscale_height=int(prof["upscale_height"]),
                filename_prefix=f"video/seq14b_{name}_{key}",
            )
            (work_dir / f"{key}_workflow.json").write_text(
                json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            print(
                f"[{datetime.now().strftime('%H:%M:%S')}] >>> START {key} "
                f"(chained={entry['chained']}, img={input_img.name}, steps={steps}, "
                f"upscale={cur_upscale or 'lanczos'}, seed={entry['seed']})",
                flush=True,
            )
            t0 = time.monotonic()
            trig = trigger_workflow(workflow_graph=wf, base_url=base_url)
            if not trig.get("ok"):
                last_err = str(trig.get("error"))
                break
            prompt_id = trig["prompt_id"]
            res = wait_for_comfyui_video(
                prompt_id=prompt_id,
                dest_path=raw_mp4,
                base_url=base_url,
                timeout_s=timeout_s,
                poll_interval_s=5.0,
            )
            elapsed = round(time.monotonic() - t0, 2)
            if res.get("ok"):
                info = _probe_video_info(raw_mp4)
                print(
                    f"[{datetime.now().strftime('%H:%M:%S')}] <<< END {key}: "
                    f"ok=True elapsed={elapsed}s size={raw_mp4.stat().st_size} fallback={idx > 0}",
                    flush=True,
                )
                state["segments"][key] = {
                    "status": "done",
                    "reused": False,
                    "chained": entry["chained"],
                    "prompt_id": prompt_id,
                    "elapsed_s": elapsed,
                    "upscale_model": cur_upscale,
                    "fallback_no_ai_upscale": idx > 0,
                    "raw_mp4": str(raw_mp4),
                    "size_bytes": raw_mp4.stat().st_size,
                    "duration_s": round(float(info.get("duration") or 0.0), 2),
                }
                _save_seq_state(state_path, state)
                stitch_entries.append({"path": raw_mp4, "chained": entry["chained"]})
                seg_ok = True
                break
            last_err = str(res.get("error"))
            print(f"[WARN] {key} failed ({elapsed}s): {last_err}", flush=True)
            if cur_upscale and _is_oom_error_msg(last_err):
                continue
            break

        if not seg_ok:
            state["status"] = "failed"
            state["segments"][key] = {"status": "failed", "error": last_err}
            _save_seq_state(state_path, state)
            return {
                "ok": False,
                "partial": bool(stitch_entries),
                "failed_segment": key,
                "error": last_err,
                "completed_segments": len(stitch_entries),
                "total_segments": len(planned_entries),
                "state_path": str(state_path),
            }

    print(f"[{datetime.now().strftime('%H:%M:%S')}] >>> STITCHING {len(stitch_entries)} segments -> {output_mp4}", flush=True)
    stitched = _stitch_quality_sequence(
        stitch_entries,
        dst_mp4=output_mp4,
        target_fps=target_fps,
        interpolate_fps=interpolate_fps,
        audio_path=audio_path,
    )
    state["status"] = "completed" if stitched.get("ok") else "stitch_failed"
    state["stitch"] = stitched
    _save_seq_state(state_path, state)
    return {
        **stitched,
        "name": name,
        "work_dir": str(work_dir),
        "state_path": str(state_path),
        "total_segments": len(planned_entries),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Gladys Cinematic Pipeline V3 (Wan 2.2 TI2V 5B / Wan VACE / LTX-2 / Vitrine 10s 9:16 sur RTX 3060)"
    )
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    p_stat = subparsers.add_parser("status", help="État de la RTX 3060 et de la file d'attente")
    p_stat.add_argument("--json", action="store_true")

    p_caps = subparsers.add_parser("capabilities", help="Détecte les nœuds ET les poids installés sur .10:8188")
    p_caps.add_argument("--json", action="store_true")

    p_gen = subparsers.add_parser("generate", help="Génère un clip vidéo IA via Wan 2.2 TI2V, Wan 2.2 A14B GGUF, Wan VACE ou LTX-2")
    p_gen.add_argument(
        "--backend",
        choices=["auto", "wan22_ti2v", "wan22_14b_gguf", "wan_vace", "ltx2", "svd_xt"],
        default="auto",
    )
    p_gen.add_argument("--prompt", required=True)
    p_gen.add_argument("--ref-image", type=Path, default=None, help="Image de départ / référence")
    p_gen.add_argument("--ref-video", type=Path, default=None, help="Vidéo de référence (ex: turntable_360_split.mp4)")
    p_gen.add_argument("--width", type=int, default=512)
    p_gen.add_argument("--height", type=int, default=896)
    p_gen.add_argument("--frames", type=int, default=81)
    p_gen.add_argument("--steps", type=int, default=20)
    p_gen.add_argument("--seed", type=int, default=42)
    p_gen.add_argument("--upscale-model", default="", help="Modèle upscale optionnel (ex: 4x-UltraSharp.pth)")
    p_gen.add_argument("--dry-run", action="store_true", help="Construit le workflow sans soumettre à ComfyUI")

    p_show = subparsers.add_parser(
        "showcase-10s",
        help="Produit une vidéo Vitrine 10s 9:16 (2x5s enchaînés Wan 2.2 TI2V 5B) pour avatar 3D ou photo produit",
    )
    p_show.add_argument("--avatar", default="", help="Nom dossier avatar vrm_factory (ex: LBG_Nova_Valkyrie, Lia_NeonEcho)")
    p_show.add_argument("--image", type=Path, default=None, help="Photo produit ou portrait de départ")
    p_show.add_argument("--subject", default="", help="Description courte du sujet (auto-rempli depuis --avatar)")
    p_show.add_argument(
        "--preset",
        choices=list(SHOWCASE_PRESETS.keys()),
        default="avatar_boutique",
        help="Style de mise en scène (avatar_boutique, product_fashion, cyber_hero)",
    )
    p_show.add_argument("--prompt-shot1", default="", help="Surcharge prompt Plan 1 (0-5s)")
    p_show.add_argument("--prompt-shot2", default="", help="Surcharge prompt Plan 2 (5-10s)")
    p_show.add_argument("--width", type=int, default=512)
    p_show.add_argument("--height", type=int, default=896)
    p_show.add_argument("--frames-per-shot", type=int, default=121)
    p_show.add_argument("--steps", type=int, default=20)
    p_show.add_argument("--seed", type=int, default=42)
    p_show.add_argument("--no-wait", action="store_true", help="Soumet le Plan 1 sans attendre l'assemblage 10s")
    p_show.add_argument("--queue-promo", action="store_true", help="Ajoute le MP4 10s à la file auto TikTok/Shorts")
    p_show.add_argument("--dry-run", action="store_true", help="Exporte les 2 workflows JSON + SHOWCASE_PLAN.md sans soumettre")

    p_render = subparsers.add_parser("render", help="Soumet un fichier workflow JSON ComfyUI existant")
    p_render.add_argument("--workflow", type=Path, help="Fichier JSON du workflow")
    p_render.add_argument("--json", action="store_true")

    p_v2v = subparsers.add_parser("v2v", help="Transfert Video-to-Video via Wan 2.1 VACE sur RTX 3060")
    p_v2v.add_argument("--input-video", type=Path, required=True, help="Vidéo d'entrée (mouvement + audio)")
    p_v2v.add_argument("--style-image", type=Path, default=None, help="Image de référence de style")
    p_v2v.add_argument("--style-video", type=Path, default=None, help="Vidéo de référence de style (ex: Kling)")
    p_v2v.add_argument("--prompt", default="", help="Prompt de style / scène")
    p_v2v.add_argument("--start-sec", type=float, default=0.0)
    p_v2v.add_argument("--duration-sec", type=float, default=5.0)
    p_v2v.add_argument("--width", type=int, default=480)
    p_v2v.add_argument("--height", type=int, default=832)
    p_v2v.add_argument("--frames", type=int, default=81)
    p_v2v.add_argument("--steps", type=int, default=20)
    p_v2v.add_argument("--cfg", type=float, default=5.5)
    p_v2v.add_argument("--strength", type=float, default=0.85)
    p_v2v.add_argument("--control-mode", choices=["canny", "raw"], default="canny")
    p_v2v.add_argument("--crop-hud", action="store_true", help="Recadre les bandeaux HUD haut/bas du clip source")
    p_v2v.add_argument("--seed", type=int, default=42)
    p_v2v.add_argument("--output", type=Path, default=None, help="Chemin MP4 final")
    p_v2v.add_argument("--no-transfert-copy", action="store_true")
    p_v2v.add_argument("--dry-run", action="store_true")

    p_qual = subparsers.add_parser(
        "quality-clip",
        help="Rendu studio « Qualité d'abord » (Wan 2.2 A14B GGUF + LightX2V + 4x-UltraSharp + 16→24 fps)",
    )
    p_qual.add_argument("--image", type=Path, required=True, help="Keyframe 9:16 de départ (hors T-pose recommandé)")
    p_qual.add_argument("--prompt", required=True, help="Prompt vidéo détaillé")
    p_qual.add_argument("--negative-prompt", default="")
    p_qual.add_argument("--width", type=int, default=int(QUALITY_FIRST_PROFILE["width"]))
    p_qual.add_argument("--height", type=int, default=int(QUALITY_FIRST_PROFILE["height"]))
    p_qual.add_argument("--frames", type=int, default=int(QUALITY_FIRST_PROFILE["frames"]))
    p_qual.add_argument("--steps", type=int, default=int(QUALITY_FIRST_PROFILE["steps"]))
    p_qual.add_argument("--upscale-model", default=str(QUALITY_FIRST_PROFILE["upscale_model"]))
    p_qual.add_argument("--no-upscale", action="store_true")
    p_qual.add_argument("--target-fps", type=int, default=int(QUALITY_FIRST_PROFILE["target_fps"]))
    p_qual.add_argument("--no-interpolate", action="store_true")
    p_qual.add_argument("--timeout-s", type=float, default=float(QUALITY_FIRST_PROFILE["timeout_s"]))
    p_qual.add_argument("--seed", type=int, default=42)
    p_qual.add_argument("--output", type=Path, default=None)
    p_qual.add_argument("--dry-run", action="store_true")

    p_seq = subparsers.add_parser(
        "quality-sequence",
        help="Séquence résumable multi-segments (chaînage last-frame et/ou multi-angles Blender) sur Wan 2.2 A14B GGUF",
    )
    p_seq.add_argument("--plan", type=Path, default=None, help="Fichier JSON de plan de séquence")
    p_seq.add_argument("--image", type=Path, default=None, help="Mode rapide : keyframe unique de départ")
    p_seq.add_argument("--prompt", default="", help="Mode rapide : prompt principal")
    p_seq.add_argument("--segments", type=int, default=3, help="Mode rapide : nombre de segments chaînés")
    p_seq.add_argument("--name", default="quick_seq")
    p_seq.add_argument("--output", type=Path, default=None)
    p_seq.add_argument("--audio", type=Path, default=None)
    p_seq.add_argument("--steps", type=int, default=None)
    p_seq.add_argument("--timeout-s", type=float, default=None)
    p_seq.add_argument("--no-upscale", action="store_true")
    p_seq.add_argument("--no-interpolate", action="store_true")
    p_seq.add_argument("--dry-run", action="store_true")

    subparsers.add_parser("export-templates", help="Génère les templates JSON Wan 2.2, Wan VACE et LTX-2 RTX 3060")

    args = parser.parse_args()

    if args.cmd == "status":
        stat = get_gpu_status()
        if args.json:
            print(json.dumps(stat, indent=2, ensure_ascii=False))
        else:
            print(f"=== [Gladys Cinematic V3] État GPU RTX 3060 ({COMFYUI_URL}) ===")
            if stat.get("online"):
                print(f"ComfyUI        : v{stat.get('comfyui_version')}")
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
            upscale_model=(args.upscale_model or None),
            dry_run=args.dry_run,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))

    elif args.cmd == "showcase-10s":
        res = build_showcase_10s(
            avatar_stem=args.avatar,
            image_path=args.image,
            subject=args.subject,
            preset=args.preset,
            custom_prompt_shot1=args.prompt_shot1,
            custom_prompt_shot2=args.prompt_shot2,
            width=args.width,
            height=args.height,
            frames_per_shot=args.frames_per_shot,
            steps=args.steps,
            seed=args.seed,
            dry_run=args.dry_run,
            wait_and_stitch=not args.no_wait,
            queue_promo=args.queue_promo,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))

    elif args.cmd == "render":
        wf_path = args.workflow or (WORKFLOW_DIR / "wan22_ti2v_showcase_9x16_rtx3060_workflow.json")
        if not wf_path.is_file():
            wf_path = WORKFLOW_DIR / "wan_vace_multiref_rtx3060_workflow.json"
        res = trigger_workflow(workflow_path=wf_path)
        print(json.dumps(res, indent=2, ensure_ascii=False))

    elif args.cmd == "v2v":
        res = run_video_to_video(
            input_video=args.input_video,
            style_image=args.style_image,
            style_video=args.style_video,
            prompt=args.prompt,
            start_sec=args.start_sec,
            duration_sec=args.duration_sec,
            width=args.width,
            height=args.height,
            frames=args.frames,
            steps=args.steps,
            cfg=args.cfg,
            strength=args.strength,
            control_mode=args.control_mode,
            crop_hud=args.crop_hud,
            seed=args.seed,
            output_path=args.output,
            copy_to_transfert=not args.no_transfert_copy,
            dry_run=args.dry_run,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))

    elif args.cmd == "quality-clip":
        kw: dict[str, Any] = {
            "image_path": args.image,
            "prompt": args.prompt,
            "output_mp4": args.output,
            "width": args.width,
            "height": args.height,
            "frames": args.frames,
            "steps": args.steps,
            "upscale_model": args.upscale_model,
            "use_upscale": not args.no_upscale,
            "target_fps": args.target_fps,
            "interpolate_fps": not args.no_interpolate,
            "timeout_s": args.timeout_s,
            "seed": args.seed,
            "dry_run": args.dry_run,
        }
        if args.negative_prompt:
            kw["negative_prompt"] = args.negative_prompt
        res = run_quality_clip(**kw)
        print(json.dumps(res, indent=2, ensure_ascii=False))

    elif args.cmd == "quality-sequence":
        if args.plan is not None:
            if not args.plan.is_file():
                print(json.dumps({"ok": False, "error": f"Plan introuvable : {args.plan}"}, ensure_ascii=False))
                return 2
            plan_cfg = json.loads(args.plan.read_text(encoding="utf-8"))
        elif args.image is not None and args.prompt:
            plan_cfg = {
                "name": args.name,
                "shots": [
                    {
                        "id": "shot01",
                        "start_image": str(args.image),
                        "segments": args.segments,
                        "prompts": [args.prompt],
                    }
                ],
            }
        else:
            print(json.dumps({"ok": False, "error": "Spécifier --plan <file.json> ou (--image + --prompt)."}, ensure_ascii=False))
            return 2
        if args.output is not None:
            plan_cfg["output_mp4"] = str(args.output)
        if args.audio is not None:
            plan_cfg["audio_path"] = str(args.audio)
        if args.steps is not None:
            plan_cfg["steps"] = args.steps
        if args.timeout_s is not None:
            plan_cfg["timeout_s"] = args.timeout_s
        if args.no_upscale:
            plan_cfg["upscale_model"] = None
        if args.no_interpolate:
            plan_cfg["interpolate_fps"] = False
        res = run_quality_sequence(plan_cfg=plan_cfg, dry_run=args.dry_run)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("ok") else 1

    elif args.cmd == "export-templates":
        files = export_default_workflows()
        print(json.dumps({"ok": True, "templates": files}, indent=2, ensure_ascii=False))

    return 0


if __name__ == "__main__":
    sys.exit(main())
