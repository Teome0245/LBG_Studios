#!/usr/bin/env python3
"""Gladys 3D Prop & Kitbash Pipeline — Usine d'assets 3D locale sur ComfyUI (.10:8188).

Pilote la génération locale 0 € d'objets 3D (.glb) à partir d'une image de référence :
1. `hunyuan3d_v2` : 100 % nœuds natifs ComfyUI 0.20+ (Python 3.11.9 + cu118, 0 custom node),
   utilisant `ImageOnlyCheckpointLoader` (`hunyuan_3d_v2.1.safetensors`), `Hunyuan3Dv2Conditioning`,
   `VAEDecodeHunyuan3D`, `VoxelToMesh`, `SaveGLB`.
2. `direct3d_v3` : template Low-VRAM (8-10 Go INT8) `VecShape + Direct3D-V3` prêt pour un
   environnement isolé Python 3.12+ / CUDA 12.x. Garde-fou licence intégré : interdit pour
   `target="shop_cc0"` tant que l'encodeur DINOv3 (Meta non-commercial) est requis.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import random
import re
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
PROPS_OUT_DIR = REPO_ROOT / "tools" / "studio_content_engine" / "output" / "props_3d"
WIN10_3D_INSTALLER_CMD = r"A:\LBG_Studios\tools\comfyui_win10\INSTALL_3D_PROPS_MODELS.cmd"

BACKEND_3D_SPECS: dict[str, dict[str, Any]] = {
    "hunyuan3d_v2": {
        "label": "Hunyuan3D 2.1 / 2.0 (Natif ComfyUI 0.20+)",
        "required_nodes": [
            "ImageOnlyCheckpointLoader",
            "CLIPVisionEncode",
            "Hunyuan3Dv2Conditioning",
            "EmptyLatentHunyuan3Dv2",
            "ModelSamplingAuraFlow",
            "KSampler",
            "VAEDecodeHunyuan3D",
            "VoxelToMesh",
            "SaveGLB",
        ],
        "weight_patterns": ["hunyuan_3d", "hunyuan3d"],
        "commercial_cc0_safe": True,
        "requires_python_312_cu12": False,
        "compat_notes": "Compatible Python 3.11.9 + PyTorch cu118 actuel sur .10 (0 custom node).",
    },
    "direct3d_v3": {
        "label": "VecShape + Direct3D V3 (Low-VRAM INT8)",
        "required_nodes": ["Direct3D", "VecShape"],
        "weight_patterns": ["direct3d", "vecshape"],
        "commercial_cc0_safe": False,
        "requires_python_312_cu12": True,
        "compat_notes": (
            "Exige environnement isolé Python 3.12+ / CUDA 12.x + flash-attn + DINOv3 "
            "(licence recherche non-commerciale : réservé R&D / MMO interne, interdit pour shop_cc0)."
        ),
    },
}


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", (value or "").strip()).strip("_").lower()
    return s or "prop_3d"


def _http_get_json(url: str, timeout: float = 6.0) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_post_json(url: str, payload: dict[str, Any], timeout: float = 15.0) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _upload_image_to_comfy(image_path: Path, comfy_url: str) -> str:
    boundary = f"----LBG3DPropBoundary{uuid.uuid4().hex}"
    mime_type = mimetypes.guess_type(str(image_path))[0] or "image/png"
    img_bytes = image_path.read_bytes()
    parts = [
        f"--{boundary}\r\n".encode("utf-8"),
        f'Content-Disposition: form-data; name="image"; filename="{image_path.name}"\r\n'.encode("utf-8"),
        f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"),
        img_bytes,
        b"\r\n",
        f"--{boundary}\r\n".encode("utf-8"),
        b'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n',
        f"--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{comfy_url.rstrip('/')}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data.get("name") or image_path.name)


def _extract_ckpt_list(object_info: dict[str, Any]) -> list[str]:
    node = object_info.get("ImageOnlyCheckpointLoader") or {}
    req = node.get("input", {}).get("required", {})
    raw = req.get("ckpt_name")
    if isinstance(raw, list) and raw and isinstance(raw[0], list):
        return [str(x) for x in raw[0]]
    return []


def detect_3d_capabilities(comfy_url: str = COMFYUI_URL) -> dict[str, Any]:
    """Sonde ComfyUI (.10:8188) et vérifie les nœuds + poids 3D réellement disponibles."""
    base = comfy_url.rstrip("/")
    try:
        stats = _http_get_json(f"{base}/system_stats", timeout=4.0)
        obj_info = _http_get_json(f"{base}/object_info", timeout=6.0)
    except Exception as exc:
        return {
            "ok": False,
            "online": False,
            "comfy_url": base,
            "error": f"ComfyUI injoignable ({type(exc).__name__}: {exc})",
            "backends": {},
            "ready_backends": [],
            "recommended_installer": WIN10_3D_INSTALLER_CMD,
        }

    sys_info = stats.get("system") or {}
    devices = stats.get("devices") or []
    gpu = devices[0] if devices else {}
    vram_free_gb = round(float(gpu.get("vram_free", 0)) / (1024**3), 2)
    node_names = set(obj_info.keys())
    ckpts = _extract_ckpt_list(obj_info)

    backends: dict[str, dict[str, Any]] = {}
    ready_backends: list[str] = []

    # 1. Hunyuan3D-2 / 2.1 natif
    h_spec = BACKEND_3D_SPECS["hunyuan3d_v2"]
    h_missing_nodes = [n for n in h_spec["required_nodes"] if n not in node_names]
    h_matched_ckpts = [
        c for c in ckpts if any(pat in c.lower() for pat in h_spec["weight_patterns"])
    ]
    h_nodes_ready = len(h_missing_nodes) == 0
    h_weights_ready = len(h_matched_ckpts) > 0
    h_ready = h_nodes_ready and h_weights_ready
    if h_ready:
        ready_backends.append("hunyuan3d_v2")
    backends["hunyuan3d_v2"] = {
        "label": h_spec["label"],
        "nodes_ready": h_nodes_ready,
        "weights_ready": h_weights_ready,
        "ready": h_ready,
        "missing_nodes": h_missing_nodes,
        "missing_weights": [] if h_weights_ready else ["checkpoints/hunyuan_3d_v2.1.safetensors"],
        "matched_checkpoints": h_matched_ckpts,
        "commercial_cc0_safe": True,
        "requires_python_312_cu12": False,
        "compat_notes": h_spec["compat_notes"],
    }

    # 2. Direct3D-V3 + VecShape
    d_spec = BACKEND_3D_SPECS["direct3d_v3"]
    d_has_direct3d = any("direct3d" in n.lower() for n in node_names)
    d_has_coarse = any("vecshape" in n.lower() or "trellis" in n.lower() for n in node_names)
    d_missing = []
    if not d_has_direct3d:
        d_missing.append("ComfyUI-Direct3D-V3")
    if not d_has_coarse:
        d_missing.append("ComfyUI-VecShape (ou Trellis2)")
    d_nodes_ready = len(d_missing) == 0
    d_weights_ready = False
    d_ready = False
    backends["direct3d_v3"] = {
        "label": d_spec["label"],
        "nodes_ready": d_nodes_ready,
        "weights_ready": d_weights_ready,
        "ready": d_ready,
        "missing_nodes": d_missing,
        "missing_weights": ["Direct3D-V3-INT8 + VecShape + DINOv3 (env isolé Python 3.12)"],
        "commercial_cc0_safe": False,
        "requires_python_312_cu12": True,
        "compat_notes": d_spec["compat_notes"],
    }

    return {
        "ok": True,
        "online": True,
        "comfy_url": base,
        "comfyui_version": sys_info.get("comfyui_version"),
        "python_version": str(sys_info.get("python_version") or "").split()[0],
        "pytorch_version": sys_info.get("pytorch_version"),
        "gpu_name": gpu.get("name"),
        "vram_free_gb": vram_free_gb,
        "backends": backends,
        "ready_backends": ready_backends,
        "recommended_installer": WIN10_3D_INSTALLER_CMD,
    }


def build_hunyuan3d_v2_workflow(
    image_name: str,
    ckpt_name: str = "hunyuan_3d_v2.1.safetensors",
    *,
    filename_prefix: str = "props_3d/gladys_prop",
    steps: int = 20,
    cfg: float = 5.0,
    octree_resolution: int = 256,
    seed: int | None = None,
) -> dict[str, Any]:
    """Construit un graphe API ComfyUI 100 % natif pour Hunyuan3D 2.0 / 2.1 -> SaveGLB."""
    resolved_seed = int(seed if seed is not None else random.randint(1, 2**31 - 1))
    bounded_steps = max(5, min(int(steps), 60))
    bounded_octree = max(64, min(int(octree_resolution), 512))
    return {
        "1": {
            "class_type": "LoadImage",
            "inputs": {"image": image_name},
        },
        "2": {
            "class_type": "ImageOnlyCheckpointLoader",
            "inputs": {"ckpt_name": ckpt_name},
        },
        "3": {
            "class_type": "CLIPVisionEncode",
            "inputs": {
                "clip_vision": ["2", 1],
                "image": ["1", 0],
                "crop": "center",
            },
        },
        "4": {
            "class_type": "Hunyuan3Dv2Conditioning",
            "inputs": {
                "clip_vision_output": ["3", 0],
            },
        },
        "5": {
            "class_type": "EmptyLatentHunyuan3Dv2",
            "inputs": {
                "resolution": 3072,
                "batch_size": 1,
            },
        },
        "6": {
            "class_type": "ModelSamplingAuraFlow",
            "inputs": {
                "model": ["2", 0],
                "shift": 1.0,
            },
        },
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["6", 0],
                "seed": resolved_seed,
                "steps": bounded_steps,
                "cfg": float(cfg),
                "sampler_name": "euler",
                "scheduler": "normal",
                "positive": ["4", 0],
                "negative": ["4", 1],
                "latent_image": ["5", 0],
                "denoise": 1.0,
            },
        },
        "8": {
            "class_type": "VAEDecodeHunyuan3D",
            "inputs": {
                "samples": ["7", 0],
                "vae": ["2", 2],
                "num_chunks": 8000,
                "octree_resolution": bounded_octree,
            },
        },
        "9": {
            "class_type": "VoxelToMesh",
            "inputs": {
                "voxel": ["8", 0],
                "algorithm": "surface net",
                "threshold": 0.6,
            },
        },
        "10": {
            "class_type": "SaveGLB",
            "inputs": {
                "mesh": ["9", 0],
                "filename_prefix": filename_prefix,
            },
        },
    }


def build_direct3d_v3_workflow(
    image_name: str,
    *,
    filename_prefix: str = "props_3d/gladys_d3d_prop",
    low_vram: bool = True,
) -> dict[str, Any]:
    """Template JSON VecShape + Direct3D-V3 Low-VRAM (8-10 Go INT8) pour env isolé Python 3.12."""
    return {
        "_meta": {
            "name": "VecShape + Direct3D-V3 Low-VRAM Template (RTX 3060 12 Go)",
            "requires": "Python 3.12+, CUDA 12.x, flash-attn, visualbruno/ComfyUI-Direct3D-V3, ComfyUI-VecShape",
            "license_warning": "DINOv3 (Meta non-commercial) — interdit pour target=shop_cc0 ; réservé R&D / MMO interne.",
            "low_vram": low_vram,
        },
        "1": {
            "class_type": "LoadImage",
            "inputs": {"image": image_name},
        },
        "2": {
            "class_type": "VecShapeImageToMesh",
            "inputs": {
                "image": ["1", 0],
                "precision": "fp16" if not low_vram else "fp8_e4m3fn",
                "offload_cpu": True,
            },
        },
        "3": {
            "class_type": "Direct3DV3RefineMesh",
            "inputs": {
                "image": ["1", 0],
                "coarse_mesh": ["2", 0],
                "quantization": "int8_w8g32" if low_vram else "fp16",
                "voxel_resolution": 512 if low_vram else 1024,
                "chunk_tokens": True,
            },
        },
        "4": {
            "class_type": "SaveGLB",
            "inputs": {
                "mesh": ["3", 0],
                "filename_prefix": filename_prefix,
            },
        },
    }


def export_3d_workflows(out_dir: Path = WORKFLOW_DIR) -> dict[str, str]:
    """Exporte les deux templates JSON calibrés RTX 3060 dans public/vrm/."""
    out_dir.mkdir(parents=True, exist_ok=True)
    wf_hunyuan = out_dir / "hunyuan3d_v2_prop_rtx3060_workflow.json"
    wf_direct3d = out_dir / "direct3d_v3_vecshape_rtx3060_workflow.json"
    wf_hunyuan.write_text(
        json.dumps(build_hunyuan3d_v2_workflow("example.png"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    wf_direct3d.write_text(
        json.dumps(build_direct3d_v3_workflow("example.png"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return {
        "hunyuan3d_v2": str(wf_hunyuan),
        "direct3d_v3": str(wf_direct3d),
    }


def _poll_glb_output(comfy_url: str, prompt_id: str, timeout_s: float = 360.0) -> dict[str, Any] | None:
    deadline = time.time() + timeout_s
    base = comfy_url.rstrip("/")
    while time.time() < deadline:
        try:
            hist = _http_get_json(f"{base}/history/{prompt_id}", timeout=6.0)
        except Exception:
            time.sleep(2.5)
            continue
        entry = hist.get(prompt_id)
        if not entry:
            time.sleep(2.5)
            continue
        status = entry.get("status") or {}
        if status.get("status_str") == "error":
            return {"error": f"ComfyUI execution error: {json.dumps(status)[:300]}"}
        outputs = entry.get("outputs") or {}
        for node_out in outputs.values():
            for key in ("3d", "meshes", "glb", "files"):
                items = node_out.get(key)
                if isinstance(items, list) and items:
                    return items[0]
        if status.get("completed"):
            return {"error": "Job terminé sans fichier 3D dans /history"}
        time.sleep(2.5)
    return {"error": f"Timeout génération 3D après {timeout_s:.0f}s"}


def generate_3d_prop(
    image_path: str,
    name: str,
    *,
    backend: str = "auto",
    target: str = "mmo",
    octree_resolution: int = 256,
    steps: int = 20,
    dry_run: bool = False,
    comfy_url: str = COMFYUI_URL,
) -> dict[str, Any]:
    """Génère un prop 3D `.glb` depuis une image via ComfyUI (.10:8188), avec garde-fou licence."""
    tgt = (target or "mmo").strip().lower()
    req_backend = (backend or "auto").strip().lower()

    if tgt == "shop_cc0" and req_backend == "direct3d_v3":
        return {
            "ok": False,
            "error": (
                "Direct3D-V3 dépend de DINOv3 (licence recherche non-commerciale) — "
                "interdit pour target=shop_cc0. Utilise hunyuan3d_v2 ou Blender CC0."
            ),
        }

    src_img = Path(image_path).expanduser()
    if not dry_run and not src_img.is_file():
        return {"ok": False, "error": f"Image source introuvable : {image_path}"}

    slug = _slugify(name)
    prop_dir = PROPS_OUT_DIR / slug
    prop_dir.mkdir(parents=True, exist_ok=True)
    wf_path = prop_dir / "workflow.json"
    meta_path = prop_dir / "metadata.json"

    caps = detect_3d_capabilities(comfy_url)
    chosen_backend = req_backend
    if chosen_backend == "auto":
        ready = caps.get("ready_backends") or []
        if "hunyuan3d_v2" in ready:
            chosen_backend = "hunyuan3d_v2"
        elif "direct3d_v3" in ready and tgt != "shop_cc0":
            chosen_backend = "direct3d_v3"
        else:
            chosen_backend = "hunyuan3d_v2"

    ckpt_name = "hunyuan_3d_v2.1.safetensors"
    h_info = (caps.get("backends") or {}).get("hunyuan3d_v2") or {}
    if h_info.get("matched_checkpoints"):
        ckpt_name = str(h_info["matched_checkpoints"][0])

    img_label = src_img.name if src_img.name else "reference.png"
    if chosen_backend == "direct3d_v3":
        wf = build_direct3d_v3_workflow(img_label, filename_prefix=f"props_3d/{slug}")
    else:
        wf = build_hunyuan3d_v2_workflow(
            img_label,
            ckpt_name=ckpt_name,
            filename_prefix=f"props_3d/{slug}",
            steps=steps,
            octree_resolution=octree_resolution,
        )
    wf_path.write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")

    b_state = (caps.get("backends") or {}).get(chosen_backend) or {}
    is_ready = bool(caps.get("online")) and bool(b_state.get("ready"))

    meta = {
        "name": name,
        "slug": slug,
        "backend": chosen_backend,
        "target": tgt,
        "license_note": (
            "Commercial / CC0-compatible workflow (vérifier assets source)"
            if chosen_backend == "hunyuan3d_v2"
            else "R&D / MMO interne uniquement (DINOv3 non-commercial)"
        ),
        "godot_import_hint": "Importer le .glb dans packages/prime-client/assets/props/ ou Blender pour kitbash",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "workflow_path": str(wf_path),
    }

    if dry_run or not is_ready:
        meta["status"] = "dry_run" if dry_run else "weights_or_nodes_missing"
        meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        return {
            "ok": True if dry_run else False,
            "dry_run": dry_run,
            "ready": is_ready,
            "backend": chosen_backend,
            "target": tgt,
            "workflow_path": str(wf_path),
            "metadata_path": str(meta_path),
            "missing_nodes": b_state.get("missing_nodes", []),
            "missing_weights": b_state.get("missing_weights", []),
            "recommended_installer": WIN10_3D_INSTALLER_CMD,
            "capabilities": caps,
        }

    uploaded_name = _upload_image_to_comfy(src_img, comfy_url)
    wf["1"]["inputs"]["image"] = uploaded_name
    wf_path.write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")

    submit = _http_post_json(f"{comfy_url.rstrip('/')}/prompt", {"prompt": wf})
    prompt_id = str(submit.get("prompt_id") or "")
    if not prompt_id:
        return {"ok": False, "error": f"Échec soumission ComfyUI : {submit}"}

    out_item = _poll_glb_output(comfy_url, prompt_id, timeout_s=360.0)
    if not out_item or out_item.get("error"):
        return {"ok": False, "prompt_id": prompt_id, "error": (out_item or {}).get("error", "Sortie 3D absente")}

    fname = str(out_item.get("filename") or f"{slug}.glb")
    subfolder = str(out_item.get("subfolder") or "")
    ftype = str(out_item.get("type") or "output")
    q = urllib.parse.urlencode({"filename": fname, "subfolder": subfolder, "type": ftype})
    glb_dest = prop_dir / f"{slug}.glb"
    with urllib.request.urlopen(f"{comfy_url.rstrip('/')}/view?{q}", timeout=30) as resp:
        glb_dest.write_bytes(resp.read())

    meta["status"] = "generated"
    meta["glb_path"] = str(glb_dest)
    meta["prompt_id"] = prompt_id
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "ok": True,
        "backend": chosen_backend,
        "target": tgt,
        "prompt_id": prompt_id,
        "glb_path": str(glb_dest),
        "workflow_path": str(wf_path),
        "metadata_path": str(meta_path),
        "size_bytes": glb_dest.stat().st_size,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Gladys 3D Prop & Kitbash Pipeline (ComfyUI .10)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cap = sub.add_parser("capabilities", help="Sonde ComfyUI .10:8188 et l'état des moteurs 3D")
    p_cap.add_argument("--comfy-url", default=COMFYUI_URL)

    p_exp = sub.add_parser("export-workflows", help="Exporte les workflows JSON calibrés RTX 3060")
    p_exp.add_argument("--out-dir", default=str(WORKFLOW_DIR))

    p_gen = sub.add_parser("generate", help="Génère un prop 3D .glb depuis une image")
    p_gen.add_argument("--image", required=True, help="Chemin vers l'image de référence")
    p_gen.add_argument("--name", required=True, help="Nom du prop 3D")
    p_gen.add_argument("--backend", default="auto", choices=["auto", "hunyuan3d_v2", "direct3d_v3"])
    p_gen.add_argument("--target", default="mmo", choices=["mmo", "shop_cc0", "rd"])
    p_gen.add_argument("--octree", type=int, default=256)
    p_gen.add_argument("--steps", type=int, default=20)
    p_gen.add_argument("--dry-run", action="store_true")
    p_gen.add_argument("--comfy-url", default=COMFYUI_URL)

    args = parser.parse_args()
    if args.cmd == "capabilities":
        res = detect_3d_capabilities(args.comfy_url)
    elif args.cmd == "export-workflows":
        res = {"ok": True, "exported": export_3d_workflows(Path(args.out_dir))}
    else:
        res = generate_3d_prop(
            args.image,
            args.name,
            backend=args.backend,
            target=args.target,
            octree_resolution=args.octree,
            steps=args.steps,
            dry_run=args.dry_run,
            comfy_url=args.comfy_url,
        )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
