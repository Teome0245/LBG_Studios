#!/usr/bin/env python3
"""Builder autonome du dataset cohérent « Lia » pour futur LoRA.

1. Blender headless (.143) : 12 vues propres depuis `Lia_Compagnon_v2.vrm` -> `refs_3d/`.
2. ComfyUI (.10:8188, mode `--full`) : garde-fou Strata OFF + jusqu'à 16 variations img2img
   cohérentes (denoise borné 0.38–0.52) -> `variations_comfyui/`, sinon fallback `render_only`.
3. Planche contact `contact_sheet.jpg` (Pillow) + `manifest.json` prêts pour curation humaine.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VRM = REPO_ROOT / "packages" / "compagnon-desktop" / "overlay" / "vrm" / "Lia_Compagnon_v2.vrm"
DEFAULT_OUT_DIR = REPO_ROOT / "transfert_temp" / "lia_dataset_v1"
DEFAULT_AGENT_URL = "http://192.168.0.10:5005"
DEFAULT_COMFY_URL = "http://192.168.0.10:8188"

POSE_PRESETS: dict[str, dict[str, tuple[float, float, float]]] = {
    "relaxed": {
        "J_Bip_L_UpperArm": (0.0, 0.0, -72.0),
        "J_Bip_R_UpperArm": (0.0, 0.0, 72.0),
        "J_Bip_L_LowerArm": (14.0, 0.0, 0.0),
        "J_Bip_R_LowerArm": (14.0, 0.0, 0.0),
        "J_Bip_C_Spine": (0.0, 0.0, 0.0),
        "J_Bip_C_Head": (0.0, 0.0, 0.0),
    },
    "confident": {
        "J_Bip_L_UpperArm": (4.0, 0.0, -68.0),
        "J_Bip_R_UpperArm": (6.0, 0.0, 68.0),
        "J_Bip_L_LowerArm": (26.0, 0.0, 0.0),
        "J_Bip_R_LowerArm": (30.0, 0.0, 0.0),
        "J_Bip_C_Spine": (0.0, -4.0, 0.0),
        "J_Bip_C_Head": (-2.0, 4.0, 2.0),
    },
    "casual_turn": {
        "J_Bip_L_UpperArm": (8.0, 0.0, -74.0),
        "J_Bip_R_UpperArm": (2.0, 0.0, 70.0),
        "J_Bip_L_LowerArm": (20.0, 0.0, 0.0),
        "J_Bip_R_LowerArm": (12.0, 0.0, 0.0),
        "J_Bip_C_Spine": (0.0, 7.0, -2.0),
        "J_Bip_C_Head": (2.0, -6.0, -2.0),
    },
    "portrait_tilt": {
        "J_Bip_L_UpperArm": (0.0, 0.0, -73.0),
        "J_Bip_R_UpperArm": (0.0, 0.0, 73.0),
        "J_Bip_L_LowerArm": (16.0, 0.0, 0.0),
        "J_Bip_R_LowerArm": (16.0, 0.0, 0.0),
        "J_Bip_C_Spine": (2.0, 3.0, 0.0),
        "J_Bip_C_Head": (-3.0, -5.0, 6.0),
    },
}

BG_PRESETS: dict[str, dict[str, Any]] = {
    "studio_soft": {"color": (0.58, 0.63, 0.70, 1.0), "strength": 1.0, "key": (1.0, 1.0, 1.0), "fill": (0.86, 0.91, 1.0), "rim": (0.75, 0.90, 1.0)},
    "warm_interior": {"color": (0.65, 0.54, 0.44, 1.0), "strength": 0.95, "key": (1.0, 0.84, 0.64), "fill": (1.0, 0.90, 0.78), "rim": (1.0, 0.78, 0.55)},
    "daylight_clean": {"color": (0.76, 0.79, 0.82, 1.0), "strength": 1.1, "key": (1.0, 0.98, 0.95), "fill": (0.90, 0.94, 1.0), "rim": (1.0, 1.0, 1.0)},
    "cyber_lab": {"color": (0.14, 0.20, 0.30, 1.0), "strength": 0.9, "key": (0.60, 0.92, 1.0), "fill": (0.78, 0.58, 1.0), "rim": (0.20, 0.95, 1.0)},
}

SHOT_SPECS: tuple[dict[str, Any], ...] = (
    {"name": "front_close", "yaw_deg": 0, "pitch_deg": 0, "dist_mult": 0.62, "focus_z": 0.88, "pose": "relaxed", "bg": "studio_soft", "hide_meshes": ["Lia_Techwear_Visor", "Lia_Techwear_Headset"]},
    {"name": "three_quarter_left", "yaw_deg": -32, "pitch_deg": 4, "dist_mult": 0.72, "focus_z": 0.86, "pose": "portrait_tilt", "bg": "daylight_clean", "hide_meshes": ["Lia_Techwear_Visor", "Lia_Techwear_Headset"]},
    {"name": "three_quarter_right", "yaw_deg": 32, "pitch_deg": 4, "dist_mult": 0.72, "focus_z": 0.86, "pose": "casual_turn", "bg": "warm_interior", "hide_meshes": ["Lia_Techwear_Visor", "Lia_Techwear_Headset"]},
    {"name": "profile_left", "yaw_deg": -82, "pitch_deg": 0, "dist_mult": 0.74, "focus_z": 0.87, "pose": "relaxed", "bg": "studio_soft", "hide_meshes": ["Lia_Techwear_Visor", "Lia_Techwear_Headset"]},
    {"name": "profile_right", "yaw_deg": 82, "pitch_deg": 0, "dist_mult": 0.74, "focus_z": 0.87, "pose": "confident", "bg": "daylight_clean", "hide_meshes": ["Lia_Techwear_Visor", "Lia_Techwear_Headset"]},
    {"name": "bust_studio", "yaw_deg": 10, "pitch_deg": -2, "dist_mult": 0.85, "focus_z": 0.80, "pose": "confident", "bg": "studio_soft", "hide_meshes": ["Lia_Techwear_Visor"]},
    {"name": "warm_light", "yaw_deg": 20, "pitch_deg": 3, "dist_mult": 0.72, "focus_z": 0.86, "pose": "portrait_tilt", "bg": "warm_interior", "hide_meshes": ["Lia_Techwear_Visor", "Lia_Techwear_Headset"]},
    {"name": "neon_cyan_light", "yaw_deg": -20, "pitch_deg": 2, "dist_mult": 0.78, "focus_z": 0.84, "pose": "casual_turn", "bg": "cyber_lab", "hide_meshes": ["Lia_Techwear_Visor"]},
    {"name": "high_angle_portrait", "yaw_deg": 14, "pitch_deg": 18, "dist_mult": 0.76, "focus_z": 0.87, "pose": "portrait_tilt", "bg": "daylight_clean", "hide_meshes": ["Lia_Techwear_Visor", "Lia_Techwear_Headset"]},
    {"name": "full_body_front", "yaw_deg": 0, "pitch_deg": 3, "dist_mult": 1.65, "focus_z": 0.50, "pose": "relaxed", "bg": "studio_soft", "hide_meshes": []},
    {"name": "full_body_34", "yaw_deg": -28, "pitch_deg": 4, "dist_mult": 1.68, "focus_z": 0.50, "pose": "confident", "bg": "cyber_lab", "hide_meshes": []},
    {"name": "back_three_quarter", "yaw_deg": 145, "pitch_deg": 6, "dist_mult": 1.45, "focus_z": 0.56, "pose": "casual_turn", "bg": "warm_interior", "hide_meshes": []},
)

VARIATION_PROMPTS: tuple[str, ...] = (
    "consistent anime-stylized sci-fi woman Lia, short dark teal bob hair, sleek silver-black cyber armor suit, clean soft studio daylight, sharp focus, natural pose",
    "consistent anime-stylized sci-fi woman Lia, short dark teal bob hair, sleek silver-black cyber armor suit, warm indoor architectural background, golden rim lighting, crisp detail",
    "consistent anime-stylized sci-fi woman Lia, short dark teal bob hair, sleek silver-black cyber armor suit, bright neutral seamless backdrop, soft beauty lighting, portrait photography",
    "consistent anime-stylized sci-fi woman Lia, short dark teal bob hair, sleek silver-black cyber armor suit, subtle cool cyan sci-fi lab background, cinematic depth of field",
)


def build_blender_render_script(
    vrm_path: Path,
    out_dir: Path,
    shots: tuple[dict[str, Any], ...] = SHOT_SPECS,
) -> str:
    """Génère un script Python `bpy` autonome V2 (poses naturelles, visière masquée sur portraits, fonds variés)."""
    shots_json = json.dumps(list(shots), ensure_ascii=False)
    poses_json = json.dumps(POSE_PRESETS, ensure_ascii=False)
    bgs_json = json.dumps(BG_PRESETS, ensure_ascii=False)
    return f'''# Auto-généré par lia_lora_dataset_builder.py (V2)
import json
import math
from pathlib import Path
import bpy
from mathutils import Vector

VRM_PATH = Path({str(vrm_path)!r})
OUT_DIR = Path({str(out_dir)!r})
SHOTS = json.loads({shots_json!r})
POSES = json.loads({poses_json!r})
BGS = json.loads({bgs_json!r})

OUT_DIR.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

# Import VRM en tant que glTF (format compatible Blender 4/5)
bpy.ops.import_scene.gltf(filepath=str(VRM_PATH))

meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
if not meshes:
    raise RuntimeError("Aucun mesh importé depuis " + str(VRM_PATH))

armatures = [obj for obj in bpy.context.scene.objects if obj.type == "ARMATURE"]
arm = armatures[0] if armatures else None

# Toujours masquer l'Icosphere utilitaire
ALWAYS_HIDE = {{"Icosphere"}}

def _reset_pose():
    if not arm:
        return
    for pb in arm.pose.bones:
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()

def _apply_pose(pose_name):
    _reset_pose()
    if not arm:
        return
    spec = POSES.get(pose_name, POSES.get("relaxed", {{}}))
    for bone_name, degs in spec.items():
        if bone_name in arm.pose.bones:
            pb = arm.pose.bones[bone_name]
            pb.rotation_mode = "XYZ"
            pb.rotation_euler = (math.radians(degs[0]), math.radians(degs[1]), math.radians(degs[2]))
    bpy.context.view_layer.update()

def _apply_mesh_visibility(hide_list):
    hide_set = ALWAYS_HIDE.union(set(hide_list or []))
    for obj in meshes:
        hidden = obj.name in hide_set
        obj.hide_render = hidden
        obj.hide_viewport = hidden

def _compute_bounds():
    visible_meshes = [o for o in meshes if not o.hide_render and o.name in ("Body", "Face", "Hair")]
    target_meshes = visible_meshes or [o for o in meshes if not o.hide_render]
    min_v = Vector((1e9, 1e9, 1e9))
    max_v = Vector((-1e9, -1e9, -1e9))
    for obj in target_meshes:
        for corner in obj.bound_box:
            wc = obj.matrix_world @ Vector(corner)
            min_v.x = min(min_v.x, wc.x); min_v.y = min(min_v.y, wc.y); min_v.z = min(min_v.z, wc.z)
            max_v.x = max(max_v.x, wc.x); max_v.y = max(max_v.y, wc.y); max_v.z = max(max_v.z, wc.z)
    center = (min_v + max_v) * 0.5
    height = max(0.5, max_v.z - min_v.z)
    return min_v, max_v, center, height

scene = bpy.context.scene
scene.render.resolution_x = 768
scene.render.resolution_y = 768
scene.render.image_settings.file_format = "PNG"
scene.render.film_transparent = False
for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "BLENDER_WORKBENCH"):
    try:
        scene.render.engine = eng
        break
    except Exception:
        continue

world = bpy.data.worlds.new("DatasetWorld")
scene.world = world
world.use_nodes = True
bg_node = world.node_tree.nodes.get("Background")
if bg_node is None:
    bg_node = world.node_tree.nodes.new("ShaderNodeBackground")

cam_data = bpy.data.cameras.new("DatasetCam")
cam_data.lens = 55.0
cam = bpy.data.objects.new("DatasetCam", cam_data)
bpy.context.collection.objects.link(cam)
scene.camera = cam

light_data = bpy.data.lights.new("KeyLight", type="AREA")
light_data.energy = 140.0
light = bpy.data.objects.new("KeyLight", light_data)
bpy.context.collection.objects.link(light)

fill_data = bpy.data.lights.new("FillLight", type="AREA")
fill_data.energy = 75.0
fill = bpy.data.objects.new("FillLight", fill_data)
bpy.context.collection.objects.link(fill)

rim_data = bpy.data.lights.new("RimLight", type="AREA")
rim_data.energy = 110.0
rim = bpy.data.objects.new("RimLight", rim_data)
bpy.context.collection.objects.link(rim)

def _aim(obj, target):
    direction = target - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

for shot in SHOTS:
    _apply_mesh_visibility(shot.get("hide_meshes", []))
    _apply_pose(shot.get("pose", "relaxed"))
    min_v, max_v, center, height = _compute_bounds()

    bg_spec = BGS.get(shot.get("bg", "studio_soft"), BGS["studio_soft"])
    if bg_node is not None:
        bg_node.inputs[0].default_value = tuple(bg_spec["color"])
        bg_node.inputs[1].default_value = float(bg_spec["strength"])
    light_data.color = tuple(bg_spec["key"])
    fill_data.color = tuple(bg_spec["fill"])
    rim_data.color = tuple(bg_spec["rim"])

    light.location = (center.x + 1.4, center.y - 2.1, max_v.z + 0.7)
    fill.location = (center.x - 1.7, center.y - 1.6, center.z + 0.3)
    rim.location = (center.x - 0.6, center.y + 1.9, max_v.z + 0.3)

    target = Vector((center.x, center.y, min_v.z + height * float(shot["focus_z"])))
    dist = height * float(shot["dist_mult"]) * 0.85
    yaw = math.radians(float(shot["yaw_deg"]))
    pitch = math.radians(float(shot["pitch_deg"]))
    cam.location = Vector((
        target.x + dist * math.sin(yaw) * math.cos(pitch),
        target.y - dist * math.cos(yaw) * math.cos(pitch),
        target.z + dist * math.sin(pitch),
    ))
    _aim(cam, target)
    _aim(light, target)
    _aim(fill, target)
    _aim(rim, target)
    scene.render.filepath = str(OUT_DIR / f"{{shot['name']}}.png")
    bpy.ops.render.render(write_still=True)
print("LIA_REFS_RENDER_DONE", len(SHOTS))
'''


def _default_http_json(url: str, *, method: str = "GET", payload: dict[str, Any] | None = None, timeout_s: float = 5.0) -> tuple[bool, Any]:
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
    except Exception as exc:
        return False, {"error": f"{type(exc).__name__}: {exc}"}


def check_strata_and_comfyui(
    agent_url: str = DEFAULT_AGENT_URL,
    comfy_url: str = DEFAULT_COMFY_URL,
    *,
    http_fn: Callable[..., tuple[bool, Any]] | None = None,
) -> dict[str, Any]:
    """Vérifie que Strata n'occupe pas la RTX 3060 et que ComfyUI expose les nœuds img2img."""
    req = http_fn or _default_http_json
    agent_base = agent_url.rstrip("/")
    comfy_base = comfy_url.rstrip("/")

    ok_strata, strata_data = req(f"{agent_base}/strata/status", timeout_s=3.5)
    if ok_strata and isinstance(strata_data, dict) and strata_data.get("active") is True:
        return {"can_use_comfy": False, "reason": "strata_active_gpu_busy"}

    ok_info, info = req(f"{comfy_base}/object_info", timeout_s=5.0)
    if not ok_info or not isinstance(info, dict):
        return {"can_use_comfy": False, "reason": "comfyui_unavailable_or_missing_nodes"}
    if "CheckpointLoaderSimple" not in info or "LoadImage" not in info:
        return {"can_use_comfy": False, "reason": "comfyui_unavailable_or_missing_nodes"}

    ckpt_node = info.get("CheckpointLoaderSimple") or {}
    ckpts = (
        (((ckpt_node.get("input") or {}).get("required") or {}).get("ckpt_name") or [[]])[0]
    )
    if not isinstance(ckpts, list) or not ckpts:
        return {"can_use_comfy": False, "reason": "comfyui_no_checkpoint_found"}
    return {"can_use_comfy": True, "checkpoint": str(ckpts[0])}


def build_comfy_img2img_workflow(
    image_name: str,
    prompt: str,
    checkpoint: str,
    seed: int,
    *,
    denoise: float = 0.45,
) -> dict[str, Any]:
    """Construit un graphe API ComfyUI img2img minimal à denoise borné [0.38, 0.52]."""
    clamped_denoise = max(0.38, min(0.52, float(denoise)))
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
        "2": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["1", 1]}},
        "4": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": "blurry, deformed face, extra limbs, lowres, watermark, text", "clip": ["1", 1]},
        },
        "5": {"class_type": "VAEEncode", "inputs": {"pixels": ["2", 0], "vae": ["1", 2]}},
        "6": {
            "class_type": "KSampler",
            "inputs": {
                "seed": int(seed),
                "steps": 20,
                "cfg": 6.5,
                "sampler_name": "euler",
                "scheduler": "normal",
                "denoise": clamped_denoise,
                "model": ["1", 0],
                "positive": ["3", 0],
                "negative": ["4", 0],
                "latent_image": ["5", 0],
            },
        },
        "7": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "SaveImage", "inputs": {"filename_prefix": "lia_dataset_var", "images": ["7", 0]}},
    }


def _upload_image_comfy(image_path: Path, comfy_url: str) -> str:
    boundary = "----LbgBoundary" + uuid.uuid4().hex
    ctype = mimetypes.guess_type(str(image_path))[0] or "image/png"
    file_bytes = image_path.read_bytes()
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="image"; filename="{image_path.name}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(
        f"{comfy_url.rstrip('/')}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30.0) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    return str(data.get("name") or image_path.name)


def _wait_and_download_comfy(prompt_id: str, comfy_url: str, dest: Path, timeout_s: float = 180.0) -> bool:
    deadline = time.monotonic() + timeout_s
    base = comfy_url.rstrip("/")
    while time.monotonic() < deadline:
        ok, hist = _default_http_json(f"{base}/history/{prompt_id}", timeout_s=5.0)
        if ok and isinstance(hist, dict) and prompt_id in hist:
            outputs = (hist[prompt_id].get("outputs") or {})
            for node_out in outputs.values():
                imgs = node_out.get("images") if isinstance(node_out, dict) else None
                if imgs:
                    img0 = imgs[0]
                    q = urllib.parse.urlencode(
                        {
                            "filename": img0.get("filename", ""),
                            "subfolder": img0.get("subfolder", ""),
                            "type": img0.get("type", "output"),
                        }
                    )
                    with urllib.request.urlopen(f"{base}/view?{q}", timeout=20.0) as resp:
                        dest.write_bytes(resp.read())
                    return True
        time.sleep(2.0)
    return False


def build_contact_sheet(
    image_paths: list[Path],
    out_path: Path,
    *,
    cols: int = 4,
    cell_size: int = 256,
) -> Path:
    """Assemble les images en une planche contact JPEG via Pillow."""
    from PIL import Image, ImageDraw

    valid = [p for p in image_paths if p.is_file()]
    if not valid:
        raise ValueError("Aucune image valide pour générer la planche contact.")
    cols = max(1, int(cols))
    rows = (len(valid) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_size, rows * cell_size), (18, 22, 28))
    draw = ImageDraw.Draw(sheet)
    for idx, p in enumerate(valid):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell_size, r * cell_size
        with Image.open(p) as im:
            thumb = im.convert("RGB")
            thumb.thumbnail((cell_size - 6, cell_size - 22))
            sheet.paste(thumb, (x0 + (cell_size - thumb.width) // 2, y0 + 4))
        draw.text((x0 + 6, y0 + cell_size - 16), p.stem[:26], fill=(220, 232, 244))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="JPEG", quality=88)
    return out_path


def write_manifest(
    out_dir: Path,
    *,
    status: str,
    mode: str,
    refs_3d: list[Path],
    variations: list[Path],
    fallback_reason: str = "",
    contact_sheet: Path | None = None,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "status": status,
        "mode": mode,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "refs_3d_count": len(refs_3d),
        "variations_count": len(variations),
        "fallback_reason": fallback_reason,
        "contact_sheet": str(contact_sheet) if contact_sheet else "",
        "images": [str(p) for p in refs_3d + variations],
    }
    mpath = out_dir / "manifest.json"
    mpath.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return mpath


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Builder dataset cohérent Lia (Blender -> ComfyUI).")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--render-only", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--vrm", default=str(DEFAULT_VRM))
    parser.add_argument("--agent-url", default=DEFAULT_AGENT_URL)
    parser.add_argument("--comfy-url", default=DEFAULT_COMFY_URL)
    parser.add_argument("--max-variations", type=int, default=16)
    args = parser.parse_args(argv)

    vrm_path = Path(args.vrm)
    out_dir = Path(args.out_dir)
    mode = "render_only" if args.render_only and not args.full else "full"

    if args.dry_run:
        print(
            json.dumps(
                {
                    "ok": True,
                    "dry_run": True,
                    "mode": mode,
                    "vrm_exists": vrm_path.is_file(),
                    "vrm_path": str(vrm_path),
                    "out_dir": str(out_dir),
                    "shots_count": len(SHOT_SPECS),
                    "shots": [s["name"] for s in SHOT_SPECS],
                    "max_variations": max(0, int(args.max_variations)),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0 if vrm_path.is_file() else 1

    if not vrm_path.is_file():
        print(json.dumps({"ok": False, "error": "vrm_not_found", "path": str(vrm_path)}, ensure_ascii=False))
        return 1

    blender_bin = shutil.which("blender")
    refs_dir = out_dir / "refs_3d"
    vars_dir = out_dir / "variations_comfyui"
    refs_dir.mkdir(parents=True, exist_ok=True)
    refs: list[Path] = []
    variations: list[Path] = []
    fallback_reason = ""

    if not blender_bin:
        fallback_reason = "blender_not_found"
    else:
        script_path = out_dir / "_render_lia_refs.py"
        script_path.write_text(build_blender_render_script(vrm_path, refs_dir), encoding="utf-8")
        proc = subprocess.run(
            [blender_bin, "--background", "--python", str(script_path)],
            capture_output=True,
            text=True,
            timeout=600,
        )
        if proc.returncode != 0:
            fallback_reason = f"blender_rc_{proc.returncode}"
        refs = sorted(refs_dir.glob("*.png"))

    if mode == "full" and refs:
        check = check_strata_and_comfyui(args.agent_url, args.comfy_url)
        if not check.get("can_use_comfy"):
            mode = "render_only"
            fallback_reason = str(check.get("reason") or "comfyui_skipped")
        else:
            vars_dir.mkdir(parents=True, exist_ok=True)
            ckpt = str(check["checkpoint"])
            limit = max(0, min(16, int(args.max_variations)))
            for idx in range(limit):
                src = refs[idx % len(refs)]
                prompt = VARIATION_PROMPTS[idx % len(VARIATION_PROMPTS)]
                try:
                    uploaded = _upload_image_comfy(src, args.comfy_url)
                    wf = build_comfy_img2img_workflow(uploaded, prompt, ckpt, seed=202612 + idx, denoise=0.40)
                    ok_q, q_res = _default_http_json(
                        f"{args.comfy_url.rstrip('/')}/prompt",
                        method="POST",
                        payload={"prompt": wf},
                        timeout_s=20.0,
                    )
                    if ok_q and isinstance(q_res, dict) and q_res.get("prompt_id"):
                        dest = vars_dir / f"var_{idx:02d}_{src.stem}.png"
                        if _wait_and_download_comfy(str(q_res["prompt_id"]), args.comfy_url, dest):
                            variations.append(dest)
                except Exception as exc:
                    fallback_reason = fallback_reason or f"comfy_error:{type(exc).__name__}"
                    break

    all_imgs = refs + variations
    sheet_path: Path | None = None
    if all_imgs:
        sheet_path = build_contact_sheet(all_imgs, out_dir / "contact_sheet.jpg")

    manifest_path = write_manifest(
        out_dir,
        status="ready_for_human_curation" if all_imgs else "incomplete",
        mode=mode,
        refs_3d=refs,
        variations=variations,
        fallback_reason=fallback_reason,
        contact_sheet=sheet_path,
    )
    print(
        json.dumps(
            {
                "ok": bool(all_imgs),
                "mode": mode,
                "refs_3d_count": len(refs),
                "variations_count": len(variations),
                "fallback_reason": fallback_reason,
                "manifest": str(manifest_path),
                "contact_sheet": str(sheet_path) if sheet_path else "",
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0 if all_imgs else 1


if __name__ == "__main__":
    raise SystemExit(main())
