"""avatar_studio_manager.py — Gestionnaire d'Avatars Virtuels & Mise en Scène Studio.

Fournit l'API et la logique pour :
1. Charger, créer, dupliquer ("jouer avec la génétique") et sauvegarder les profils d'avatars (façon CAS Les Sims).
2. Attribuer des voix neurales (Edge TTS) distinctes avec personnalisation de pitch et débit.
3. Générer des samples audio de test de voix instantanés.
4. Préparer des mises en scène multi-avatars (Solo ou Duo Lia + Kaelen / Nyx) pour les vidéos longues et clips.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import random
import re
import struct
import sys
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field

try:
    from fastapi import FastAPI, File, Form, HTTPException, UploadFile
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import FileResponse, JSONResponse
    from fastapi.staticfiles import StaticFiles
except ImportError:  # pragma: no cover - mode CLI léger sans serveur web
    FastAPI = File = Form = HTTPException = UploadFile = None  # type: ignore[assignment]
    CORSMiddleware = FileResponse = JSONResponse = StaticFiles = None  # type: ignore[assignment]

CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))
ROSTER_FILE = CURRENT_DIR / "config" / "avatars_roster.json"
CHOREO_SEQUENCE_FILE = CURRENT_DIR / "config" / "active_choreography.json"
AVATARS_DIR = CURRENT_DIR / "assets" / "avatars"
ACCESSORIES_DIR = CURRENT_DIR / "assets" / "accessories"

logger = logging.getLogger("avatar_studio")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


FRENCH_NEURAL_VOICES = {
    "fr-FR-VivienneMultilingualNeural": {
        "label": "Vivienne (Lia)",
        "gender": "female",
        "style": "Dynamique, jeune femme pétillante, tonique et expressif",
    },
    "fr-FR-HenriNeural": {
        "label": "Henri (Kaelen)",
        "gender": "male",
        "style": "Grave, posé, rassurant, style ingénieur / documentaire",
    },
    "fr-FR-RemyMultilingualNeural": {
        "label": "Rémy",
        "gender": "male",
        "style": "Jeune homme moderne, dynamique, style YouTuber tech",
    },
    "fr-FR-DeniseNeural": {
        "label": "Denise (Nyx)",
        "gender": "female",
        "style": "Précise, professionnelle, mature, style journaliste / experte",
    },
    "fr-FR-EloiseNeural": {
        "label": "Éloïse (Mia)",
        "gender": "female",
        "style": "Douce, mélodieuse, émotionnelle, parfaite pour le chant",
    },
    "fr-FR-LucienMultilingualNeural": {
        "label": "Lucien",
        "gender": "male",
        "style": "Neutre, clair, fluide, idéal pour tutoriels et explications pas à pas",
    },
}

STUDIO_SETS = {
    "tech_stage": {
        "name": "Plateau TV Tech News",
        "description": "Plateau moderne avec grand écran LED 16:9, pupitre néon et éclairage studio bleu/cyan",
        "primary_color": "#00E5FF",
        "accent_color": "#FF007F",
    },
    "homelab_datacenter": {
        "name": "Datacenter & Homelab R720",
        "description": "Salle serveur avec baies 19\", LEDs d'activité clignotantes et ambiance ingénierie sombre",
        "primary_color": "#00FF66",
        "accent_color": "#0088FF",
    },
    "cyber_concert": {
        "name": "Scène de Concert Cyberpunk",
        "description": "Scène musicale avec volumétrie lumineuse, stroboscopes et retour scène géant",
        "primary_color": "#FF0055",
        "accent_color": "#9900FF",
    },
    "mmo_bridge": {
        "name": "Passerelle Spatiale & Hub MMO",
        "description": "Cockpit futuriste et passerelle de commandement pour les démos jeu et simulation",
        "primary_color": "#3399FF",
        "accent_color": "#FFCC00",
    },
}


def load_avatars_roster() -> list[dict[str, Any]]:
    """Charge le roster officiel des avatars depuis le fichier JSON."""
    if not ROSTER_FILE.exists():
        logger.warning("Fichier de roster introuvable : %s", ROSTER_FILE)
        return []
    try:
        with open(ROSTER_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get("avatars", [])
    except Exception as e:
        logger.error("Erreur lecture roster avatars : %s", e)
        return []


def save_avatars_roster(avatars: list[dict[str, Any]]) -> bool:
    """Sauvegarde le roster des avatars dans le fichier JSON."""
    try:
        ROSTER_FILE.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": "1.0",
            "description": "Roster officiel des avatars virtuels LBG Studios (Studio Content Engine & Compagnon)",
            "avatars": avatars,
        }
        with open(ROSTER_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        return True
    except Exception as e:
        logger.error("Erreur sauvegarde roster avatars : %s", e)
        return False


def get_avatar_by_id(avatar_id: str) -> dict[str, Any] | None:
    """Récupère la configuration d'un avatar par son ID."""
    avatars = load_avatars_roster()
    for av in avatars:
        if av.get("id") == avatar_id:
            return av
    return None


def clone_avatar_with_genetics(source_avatar_id: str, new_name: str, new_id: str | None = None) -> dict[str, Any] | None:
    """Duplique un avatar avec variation génétique (comme 'Jouer avec la génétique' dans Les Sims)."""
    source = get_avatar_by_id(source_avatar_id)
    if not source:
        return None

    gen_id = new_id or f"{source_avatar_id}_twin_{random.randint(100, 999)}"
    cloned = json.loads(json.dumps(source))  # Deep copy
    cloned["id"] = gen_id
    cloned["name"] = new_name
    cloned["role"] = f"Variant de {source['name']}"

    # Variation de taille (± 4%)
    h = cloned.get("appearance", {}).get("height_scale", 1.0)
    cloned["appearance"]["height_scale"] = round(h * random.uniform(0.96, 1.04), 2)

    # Variation de teintes (yeux, cheveux)
    hair_palettes = ["#00E5FF", "#9B59B6", "#FF4081", "#E67E22", "#2ECC71", "#F1C40F", "#E74C3C"]
    eyes_palettes = ["#00FFCC", "#3498DB", "#E91E63", "#F39C12", "#1ABC9C", "#9B59B6"]
    cloned["appearance"]["hair_color"] = random.choice(hair_palettes)
    cloned["appearance"]["eyes_color"] = random.choice(eyes_palettes)

    # Variation légère de tonalité de voix
    current_pitch = cloned.get("voice", {}).get("pitch", "+0Hz")
    try:
        val = int(current_pitch.replace("Hz", "").replace("+", ""))
        cloned["voice"]["pitch"] = f"{val + random.randint(-2, 2):+d}Hz"
    except Exception:
        cloned["voice"]["pitch"] = "+0Hz"

    avatars = load_avatars_roster()
    avatars.append(cloned)
    save_avatars_roster(avatars)
    logger.info("Nouvel avatar génétique créé avec succès : %s (ID: %s)", new_name, gen_id)
    return cloned


async def generate_voice_sample(voice_id: str, pitch: str = "+0Hz", rate: str = "+0%", out_path: Path | None = None) -> Path:
    """Génère un extrait audio de test pour une voix donnée via Edge-TTS."""
    import edge_tts

    sample_text = (
        "Bonjour ! Je suis prêt pour le prochain tournage sur le plateau LBG Studios. "
        "Tout le matériel est calibré et opérationnel."
    )
    target_path = out_path or (CURRENT_DIR / "output" / f"sample_{voice_id}.mp3")
    target_path.parent.mkdir(parents=True, exist_ok=True)

    comm = edge_tts.Communicate(sample_text, voice_id, pitch=pitch, rate=rate)
    await comm.save(str(target_path))
    return target_path


def list_available_vrm_models() -> list[str]:
    """Liste tous les modèles .vrm disponibles dans le dossier assets."""
    if not AVATARS_DIR.exists():
        return []
    return sorted([f.name for f in AVATARS_DIR.glob("*.vrm")])


def list_available_accessories() -> list[str]:
    """Liste tous les accessoires .glb disponibles dans le dossier assets."""
    if not ACCESSORIES_DIR.exists():
        return []
    return sorted([f.stem for f in ACCESSORIES_DIR.glob("*.glb")])


class SaveAvatarRequest(BaseModel):
    id: str
    name: str
    role: str
    gender: str = "female"
    vrm_model: str
    voice_id: str
    voice_pitch: str = "+0Hz"
    voice_rate: str = "+0%"
    height_scale: float = 1.0
    shoulders_scale: float = 1.0
    primary_set: str = "tech_stage"
    equipped_accessories: list[str] = []
    customization: dict[str, Any] = {}


class CloneRequest(BaseModel):
    source_id: str
    new_name: str


class TTSSampleRequest(BaseModel):
    voice_id: str
    text: str = "Bonjour ! Je suis prêt pour le prochain tournage sur le plateau LBG Studios."
    pitch: str = "+0Hz"
    rate: str = "+0%"


class ExportVrmRequest(BaseModel):
    source_model: str
    output_name: str
    root_scale: float = 1.0
    bone_scales: dict[str, list[float]] = {}
    materials_override: dict[str, dict[str, Any]] = {}


class BlenderCreateMpfbRequest(BaseModel):
    name: str
    gender: float = 0.5
    age: float = 0.5
    muscle: float = 0.55
    weight: float = 0.45
    height: float = 0.55
    proportions: float = 0.5
    skin_preset: str = ""
    skin_color: str = ""
    hair_preset: str = ""
    hair_color: str = ""
    lips_color: str = "#C96A7B"
    outfit_style: str = "casual_female"
    clothes_list: list[str] = []
    top_color: str = ""
    bottom_color: str = ""
    shoes_color: str = ""
    accent_color: str = "#00E5FF"
    include_hair: bool = True
    include_visor: bool = False
    export_profile: str = "companion"
    cupsize: float | None = None
    firmness: float | None = None
    anatomy_targets: dict[str, float] = Field(default_factory=dict)
    export_body_shapekeys: bool | None = None
    use_secondary_rig: bool | None = None
    keep_intact_body_under_clothes: bool | None = None
    body_proxy: str = ""
    anatomy_attachment: str = ""
    anatomy_skin_auto: bool | None = None
    add_anatomical_subrig: bool | None = None


class BlenderUpgradeAnatomyRequest(BaseModel):
    source_vrm: str
    name: str | None = None
    is_male: bool = False
    add_pelvic_chain: bool = False
    add_breast_if_missing: bool = True
    add_body_morphs: bool = False
    normalize_front: bool = True
    clean_underwear: bool = False
    uniform_body_skin: bool = False
    enhance_skin_pbr: bool = False
    functional_anatomy: bool = False


class BlenderConvertPathRequest(BaseModel):
    source_path: str
    name: str | None = None
    target_height: float = 1.68


class BlenderConvertAnimRequest(BaseModel):
    source_path: str
    name: str | None = None


class BlenderRemixVrmRequest(BaseModel):
    base_model: str
    name: str
    attachments: list[str] = []
    primary_color: str = "#1E293B"
    accent_color: str = "#00E5FF"
    swap_hair_model: str | None = None


class BlenderBuildPackRequest(BaseModel):
    pack_name: str
    theme: str = "dark_scifi"
    custom_avatars: list[dict[str, Any]] | None = None
    render_promo: bool = False
    itch_target: str = ""


class BlenderTurntableRequest(BaseModel):
    vrm_model: str
    name: str | None = None
    accent_color: str = "#00E5FF"
    frames: int = 24
    samples: int = 8
    fps: int = 8


def _hex_to_rgb_srgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (1.0, 1.0, 1.0)
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _recolor_image_bytes(img_bytes: bytes, hex_color: str, mime_type: str = "image/png") -> bytes:
    """Recolore une texture (cheveux/peau/vêtement) en préservant la luminance, les mèches et l'alpha."""
    from PIL import Image
    import numpy as np

    r_t, g_t, b_t = _hex_to_rgb_srgb(hex_color)
    img = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
    arr = np.asarray(img, dtype=np.float32) / 255.0
    rgb = arr[..., :3]
    alpha = arr[..., 3:4]

    # Luminance perceptuelle normalisée pour recolorer même les textures très sombres (cheveux noirs -> blond/cyan)
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    p95 = float(np.percentile(lum, 95)) if lum.size else 1.0
    norm_lum = np.clip(lum / max(0.18, p95), 0.0, 1.25)
    # Légère courbe douce pour conserver le contraste des mèches/ombres sans noircir les teintes claires
    shaped = np.clip(0.22 + 0.78 * (norm_lum ** 0.72), 0.0, 1.15)

    out_r = np.clip(shaped * r_t, 0.0, 1.0)
    out_g = np.clip(shaped * g_t, 0.0, 1.0)
    out_b = np.clip(shaped * b_t, 0.0, 1.0)
    out = np.concatenate(
        [out_r[..., None], out_g[..., None], out_b[..., None], alpha],
        axis=-1,
    )
    out_img = Image.fromarray((out * 255.0).astype(np.uint8), mode="RGBA")
    buf = io.BytesIO()
    if "jpeg" in mime_type.lower() or "jpg" in mime_type.lower():
        out_img.convert("RGB").save(buf, format="JPEG", quality=92)
    else:
        out_img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def export_customized_vrm(
    source_model: str,
    output_name: str,
    root_scale: float = 1.0,
    bone_scales: dict[str, list[float]] | None = None,
    materials_override: dict[str, dict[str, Any]] | None = None,
) -> Path:
    """Génère un vrai fichier .vrm personnalisé (VRM 0.x ou 1.0) à partir d'un modèle source."""
    safe_src = Path(source_model).name
    src_path = AVATARS_DIR / safe_src
    if not src_path.is_file():
        alt = CURRENT_DIR.parent.parent / "packages" / "compagnon-desktop" / "overlay" / "vrm" / safe_src
        if alt.is_file():
            src_path = alt
        else:
            raise FileNotFoundError(f"Modèle source introuvable : {safe_src}")

    clean_stem = re.sub(r"[^a-zA-Z0-9_\-]+", "_", output_name.strip()).strip("_") or "CustomAvatar"
    if clean_stem.lower().endswith(".vrm"):
        clean_stem = clean_stem[:-4]
    out_path = AVATARS_DIR / f"{clean_stem}.vrm"

    raw = src_path.read_bytes()
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise ValueError("Le fichier source n'est pas un GLB/VRM valide")

    magic, version, _total_len = struct.unpack("<4sII", raw[:12])
    json_len, json_type = struct.unpack("<I4s", raw[12:20])
    if json_type != b"JSON":
        raise ValueError("Chunk JSON GLB introuvable")
    gltf = json.loads(raw[20 : 20 + json_len].decode("utf-8"))

    bin_offset = 20 + json_len
    bin_data = bytearray()
    if bin_offset + 8 <= len(raw):
        bin_len, bin_type = struct.unpack("<I4s", raw[bin_offset : bin_offset + 8])
        if bin_type == b"BIN\x00":
            bin_data = bytearray(raw[bin_offset + 8 : bin_offset + 8 + bin_len])

    mat_overrides = materials_override or {}
    bone_sc = bone_scales or {}

    # 1. Appliquer les overrides matériaux (couleurs, émission, visibilité, recoloration texture VRoid)
    gltf_mats = gltf.get("materials", [])
    vrm0_ext = gltf.get("extensions", {}).get("VRM")
    vrm0_mat_props = vrm0_ext.get("materialProperties", []) if isinstance(vrm0_ext, dict) else []
    textures = gltf.get("textures", [])
    images = gltf.get("images", [])
    buffer_views = gltf.get("bufferViews", [])

    hidden_mat_indices: set[int] = set()
    recolored_img_cache: dict[tuple[int, str], int] = {}

    for idx, mat in enumerate(gltf_mats):
        m_name = mat.get("name", "")
        ov = mat_overrides.get(m_name)
        if not ov:
            continue

        if ov.get("visible") is False:
            hidden_mat_indices.add(idx)
            mat["alphaMode"] = "BLEND"
            pbr = mat.setdefault("pbrMetallicRoughness", {})
            bcf = list(pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0]))
            bcf[3] = 0.0
            pbr["baseColorFactor"] = bcf
            if idx < len(vrm0_mat_props):
                vp = vrm0_mat_props[idx].setdefault("vectorProperties", {})
                col0 = list(vp.get("_Color", [1.0, 1.0, 1.0, 1.0]))
                col0[3] = 0.0
                vp["_Color"] = col0
                vrm0_mat_props[idx].setdefault("floatProperties", {})["_BlendMode"] = 2.0
            continue

        color_hex = ov.get("color")
        recolor_tex = bool(ov.get("recolor_texture", False))

        if color_hex:
            r_s, g_s, b_s = _hex_to_rgb_srgb(color_hex)
            r_l, g_l, b_l = _srgb_to_linear(r_s), _srgb_to_linear(g_s), _srgb_to_linear(b_s)

            tex_recolored_ok = False
            if recolor_tex and bin_data:
                tex_idx = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture", {}).get("index")
                if tex_idx is not None and 0 <= tex_idx < len(textures):
                    img_idx = textures[tex_idx].get("source")
                    if img_idx is not None and 0 <= img_idx < len(images):
                        cache_key = (img_idx, color_hex.lower())
                        if cache_key in recolored_img_cache:
                            new_tex_idx = recolored_img_cache[cache_key]
                            mat["pbrMetallicRoughness"]["baseColorTexture"]["index"] = new_tex_idx
                            if idx < len(vrm0_mat_props):
                                tp = vrm0_mat_props[idx].setdefault("textureProperties", {})
                                tp["_MainTex"] = new_tex_idx
                                tp["_ShadeTexture"] = new_tex_idx
                            mtoon1 = mat.get("extensions", {}).get("VRMC_materials_mtoon")
                            if isinstance(mtoon1, dict) and "shadeMultiplyTexture" in mtoon1:
                                mtoon1["shadeMultiplyTexture"]["index"] = new_tex_idx
                            tex_recolored_ok = True
                        else:
                            img_def = images[img_idx]
                            bv_idx = img_def.get("bufferView")
                            if bv_idx is not None and 0 <= bv_idx < len(buffer_views):
                                bv = buffer_views[bv_idx]
                                off = int(bv.get("byteOffset", 0))
                                ln = int(bv.get("byteLength", 0))
                                src_img_bytes = bytes(bin_data[off : off + ln])
                                mime = img_def.get("mimeType", "image/png")
                                try:
                                    new_bytes = _recolor_image_bytes(src_img_bytes, color_hex, mime)
                                    # Aligner sur 4 octets en fin de buffer
                                    while len(bin_data) % 4 != 0:
                                        bin_data.append(0)
                                    new_off = len(bin_data)
                                    bin_data.extend(new_bytes)
                                    while len(bin_data) % 4 != 0:
                                        bin_data.append(0)

                                    new_bv_idx = len(buffer_views)
                                    buffer_views.append({
                                        "buffer": bv.get("buffer", 0),
                                        "byteOffset": new_off,
                                        "byteLength": len(new_bytes),
                                    })
                                    new_img_idx = len(images)
                                    images.append({
                                        "bufferView": new_bv_idx,
                                        "mimeType": mime,
                                        "name": f"{img_def.get('name', 'tex')}_{clean_stem}",
                                    })
                                    new_tex_idx = len(textures)
                                    new_tex = dict(textures[tex_idx])
                                    new_tex["source"] = new_img_idx
                                    textures.append(new_tex)
                                    recolored_img_cache[cache_key] = new_tex_idx

                                    mat["pbrMetallicRoughness"]["baseColorTexture"]["index"] = new_tex_idx
                                    if idx < len(vrm0_mat_props):
                                        tp = vrm0_mat_props[idx].setdefault("textureProperties", {})
                                        tp["_MainTex"] = new_tex_idx
                                        tp["_ShadeTexture"] = new_tex_idx
                                    mtoon1 = mat.get("extensions", {}).get("VRMC_materials_mtoon")
                                    if isinstance(mtoon1, dict) and "shadeMultiplyTexture" in mtoon1:
                                        mtoon1["shadeMultiplyTexture"]["index"] = new_tex_idx
                                    tex_recolored_ok = True
                                except Exception as exc:
                                    logger.warning("Recoloration texture ignorée pour %s : %s", m_name, exc)

            if not tex_recolored_ok:
                pbr = mat.setdefault("pbrMetallicRoughness", {})
                old_a = pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0])[3]
                pbr["baseColorFactor"] = [r_l, g_l, b_l, old_a]
                if idx < len(vrm0_mat_props):
                    vp = vrm0_mat_props[idx].setdefault("vectorProperties", {})
                    vp["_Color"] = [r_l, g_l, b_l, old_a]

            # Teinte d'ombre (shade)
            shade_hex = ov.get("shade")
            if shade_hex:
                sr, sg, sb = _hex_to_rgb_srgb(shade_hex)
                sr_l, sg_l, sb_l = _srgb_to_linear(sr), _srgb_to_linear(sg), _srgb_to_linear(sb)
            else:
                sr_l, sg_l, sb_l = (r_l * 0.72, g_l * 0.72, b_l * 0.78) if not tex_recolored_ok else (0.78, 0.78, 0.82)

            mtoon1 = mat.get("extensions", {}).get("VRMC_materials_mtoon")
            if isinstance(mtoon1, dict):
                mtoon1["shadeColorFactor"] = [sr_l, sg_l, sb_l]
            if idx < len(vrm0_mat_props):
                vp = vrm0_mat_props[idx].setdefault("vectorProperties", {})
                vp["_ShadeColor"] = [sr_l, sg_l, sb_l, 1.0]

        emissive_hex = ov.get("emissive")
        emissive_int = float(ov.get("emissive_intensity", 0.0) or 0.0)
        if emissive_hex and emissive_int > 0.0:
            er, eg, eb = _hex_to_rgb_srgb(emissive_hex)
            er_l = _srgb_to_linear(er) * emissive_int
            eg_l = _srgb_to_linear(eg) * emissive_int
            eb_l = _srgb_to_linear(eb) * emissive_int
            mat["emissiveFactor"] = [min(1.0, er_l), min(1.0, eg_l), min(1.0, eb_l)]
            if idx < len(vrm0_mat_props):
                vp = vrm0_mat_props[idx].setdefault("vectorProperties", {})
                vp["_EmissionColor"] = [er_l, eg_l, eb_l, 1.0]

    # Filtrage des primitives masquées si le mesh en garde au moins une
    if hidden_mat_indices:
        for mesh in gltf.get("meshes", []):
            prims = mesh.get("primitives", [])
            kept = [p for p in prims if p.get("material") not in hidden_mat_indices]
            if kept and len(kept) < len(prims):
                mesh["primitives"] = kept

    # 2. Appliquer les échelles morphologiques sur les bones VRM (0.x et 1.0)
    nodes = gltf.get("nodes", [])
    bone_to_node: dict[str, int] = {}
    vrm1_ext = gltf.get("extensions", {}).get("VRMC_vrm")
    if isinstance(vrm1_ext, dict):
        for b_name, b_def in vrm1_ext.get("humanoid", {}).get("humanBones", {}).items():
            if isinstance(b_def, dict) and "node" in b_def:
                bone_to_node[b_name] = int(b_def["node"])
        meta1 = vrm1_ext.setdefault("meta", {})
        meta1["name"] = clean_stem
    elif isinstance(vrm0_ext, dict):
        for b_def in vrm0_ext.get("humanoid", {}).get("humanBones", []):
            if isinstance(b_def, dict) and "bone" in b_def and "node" in b_def:
                bone_to_node[str(b_def["bone"])] = int(b_def["node"])
        meta0 = vrm0_ext.setdefault("meta", {})
        meta0["title"] = clean_stem

    for b_name, sc in bone_sc.items():
        if b_name in bone_to_node and isinstance(sc, (list, tuple)) and len(sc) == 3:
            n_idx = bone_to_node[b_name]
            if 0 <= n_idx < len(nodes):
                cur = list(nodes[n_idx].get("scale", [1.0, 1.0, 1.0]))
                nodes[n_idx]["scale"] = [
                    round(cur[0] * float(sc[0]), 4),
                    round(cur[1] * float(sc[1]), 4),
                    round(cur[2] * float(sc[2]), 4),
                ]

    # Stature globale sur les nœuds racines de la scène principale
    if abs(root_scale - 1.0) > 0.002:
        scenes = gltf.get("scenes", [])
        if scenes:
            for root_idx in scenes[gltf.get("scene", 0)].get("nodes", []):
                if 0 <= root_idx < len(nodes):
                    cur = list(nodes[root_idx].get("scale", [1.0, 1.0, 1.0]))
                    nodes[root_idx]["scale"] = [round(c * root_scale, 4) for c in cur]

    # Mettre à jour buffers[0].byteLength
    if gltf.get("buffers"):
        gltf["buffers"][0]["byteLength"] = len(bin_data)

    # 3. Ré-assemblage GLB conforme glTF 2.0 (alignement 4 octets)
    json_bytes = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "
    while len(bin_data) % 4 != 0:
        bin_data.append(0)

    total_length = 12 + 8 + len(json_bytes) + (8 + len(bin_data) if bin_data else 0)
    out_buf = bytearray()
    out_buf.extend(struct.pack("<4sII", b"glTF", version, total_length))
    out_buf.extend(struct.pack("<I4s", len(json_bytes), b"JSON"))
    out_buf.extend(json_bytes)
    if bin_data:
        out_buf.extend(struct.pack("<I4s", len(bin_data), b"BIN\x00"))
        out_buf.extend(bin_data)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(bytes(out_buf))
    logger.info("VRM personnalisé exporté avec succès : %s (%.2f Mo)", out_path.name, len(out_buf) / (1024 * 1024))
    return out_path


# ============================================================================
# APPLICATION FASTAPI DU STUDIO CAS (SERVEUR WEB LOCAL 3D & API)
# ============================================================================

def create_studio_app():
    if FastAPI is None:
        raise RuntimeError("FastAPI n'est pas installé dans cet environnement Python.")

    app = FastAPI(title="LBG Studios Virtual Avatar Studio", version="2.0.0")

    @app.get("/")
    async def serve_cas_ui():
        cas_html = CURRENT_DIR / "assets" / "stage3d" / "avatar_studio_cas.html"
        if not cas_html.exists():
            raise HTTPException(status_code=404, detail="Interface CAS introuvable")
        return FileResponse(cas_html, media_type="text/html")

    @app.get("/api/roster")
    async def api_get_roster():
        return {"avatars": load_avatars_roster()}

    @app.post("/api/roster/save")
    async def api_save_avatar(req: SaveAvatarRequest):
        avatars = load_avatars_roster()
        found = False
        for av in avatars:
            if av.get("id") == req.id:
                av["name"] = req.name
                av["role"] = req.role
                av["vrm_model"] = req.vrm_model
                av["voice"]["voice_id"] = req.voice_id
                av["voice"]["pitch"] = req.voice_pitch
                av["voice"]["rate"] = req.voice_rate
                av.setdefault("appearance", {})["height_scale"] = req.height_scale
                av.setdefault("appearance", {})["shoulders_scale"] = req.shoulders_scale
                av.setdefault("stage", {})["primary_set"] = req.primary_set
                av["accessories"] = req.equipped_accessories
                if req.customization:
                    av["customization"] = req.customization
                found = True
                break
        if not found:
            avatars.append({
                "id": req.id,
                "name": req.name,
                "role": req.role,
                "vrm_model": req.vrm_model,
                "voice": {
                    "provider": "edge-tts",
                    "voice_id": req.voice_id,
                    "pitch": req.voice_pitch,
                    "rate": req.voice_rate,
                },
                "appearance": {
                    "height_scale": req.height_scale,
                    "shoulders_scale": req.shoulders_scale,
                    "gender": req.gender,
                },
                "stage": {
                    "primary_set": req.primary_set,
                },
                "accessories": req.equipped_accessories,
                "customization": req.customization,
            })
        if save_avatars_roster(avatars):
            return {"status": "ok", "message": f"Avatar {req.name} enregistré", "avatar_id": req.id}
        raise HTTPException(status_code=500, detail="Échec sauvegarde roster")

    @app.post("/api/roster/clone")
    async def api_clone_avatar(req: CloneRequest):
        cloned = clone_avatar_with_genetics(req.source_id, req.new_name)
        if not cloned:
            raise HTTPException(status_code=404, detail="Avatar source introuvable")
        return {"status": "ok", "cloned": cloned}

    @app.get("/api/models")
    async def api_get_models():
        return {"models": list_available_vrm_models()}

    @app.get("/api/accessories")
    async def api_get_accessories():
        return {"accessories": list_available_accessories()}

    @app.post("/api/vrm/export")
    async def api_export_vrm(req: ExportVrmRequest):
        try:
            out_path = export_customized_vrm(
                source_model=req.source_model,
                output_name=req.output_name,
                root_scale=req.root_scale,
                bone_scales=req.bone_scales,
                materials_override=req.materials_override,
            )
            return {
                "status": "ok",
                "filename": out_path.name,
                "size_mb": round(out_path.stat().st_size / (1024 * 1024), 2),
                "download_url": f"/api/vrm/download/{out_path.name}",
            }
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            logger.exception("Erreur export VRM")
            raise HTTPException(status_code=500, detail=f"Erreur export VRM : {e}")

    @app.get("/api/vrm/download/{filename}")
    async def api_download_vrm(filename: str):
        safe_name = Path(filename).name
        target = AVATARS_DIR / safe_name
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Fichier VRM introuvable")
        return FileResponse(target, media_type="application/octet-stream", filename=safe_name)

    def _inspect_vrm_file(path: Path) -> dict:
        data = path.read_bytes()
        if len(data) < 20 or data[:4] != b"glTF":
            raise ValueError("Fichier non-glTF / non-VRM valide")
        jlen = struct.unpack_from("<I", data, 12)[0]
        gltf = json.loads(data[20 : 20 + jlen].decode("utf-8"))
        exts = gltf.get("extensions") or {}
        if "VRMC_vrm" in exts:
            vrm1 = exts["VRMC_vrm"] or {}
            meta = vrm1.get("meta") or {}
            spec = "1.0"
            title = meta.get("name") or path.stem
            authors = meta.get("authors") or []
            author = ", ".join(authors) if isinstance(authors, list) else str(authors)
            lic = meta.get("licenseUrl") or "VRM 1.0"
            if "zero/1.0" in lic.lower() or "cc0" in lic.lower():
                lic = "CC0"
            commercial = meta.get("commercialUsage") or "unknown"
            bones = len(((vrm1.get("humanoid") or {}).get("humanBones") or {}))
            exprs = len(((vrm1.get("expressions") or {}).get("preset") or {}))
        elif "VRM" in exts:
            vrm0 = exts["VRM"] or {}
            meta = vrm0.get("meta") or {}
            spec = "0.x"
            title = meta.get("title") or path.stem
            author = meta.get("author") or ""
            lic = meta.get("licenseName") or "Other"
            commercial = meta.get("commercialUssageName") or "unknown"
            bones = len(((vrm0.get("humanoid") or {}).get("humanBones") or []))
            exprs = len(((vrm0.get("blendShapeMaster") or {}).get("blendShapeGroups") or []))
        else:
            raise ValueError("Extension VRM / VRMC_vrm absente du fichier")
        return {
            "filename": path.name,
            "size_mb": round(len(data) / (1024 * 1024), 2),
            "spec_version": spec,
            "title": title,
            "author": author,
            "license": lic,
            "commercial": commercial,
            "bones": bones,
            "expressions": exprs,
            "materials": len(gltf.get("materials") or []),
        }

    @app.get("/api/vrm/info/{filename}")
    async def api_vrm_info(filename: str):
        safe_name = Path(filename).name
        target = AVATARS_DIR / safe_name
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Fichier VRM introuvable")
        try:
            return _inspect_vrm_file(target)
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

    @app.post("/api/vrm/upload")
    async def api_upload_vrm(
        file: UploadFile = File(...),
        name: str = Form(""),
    ):
        """Importe directement une base .VRM propre (ex: exportée depuis VRoid Studio) dans la bibliothèque."""
        raw = await file.read()
        if len(raw) < 20 or raw[:4] != b"glTF":
            raise HTTPException(status_code=400, detail="Ce fichier n'est pas un .VRM / glTF binaire valide.")
        raw_stem = (name or "").strip() or Path(file.filename or "VRoid_Base.vrm").stem
        clean_stem = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in raw_stem).strip("_") or "VRoid_Base"
        dest = AVATARS_DIR / f"{clean_stem}.vrm"
        AVATARS_DIR.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        try:
            info = _inspect_vrm_file(dest)
        except Exception as e:
            dest.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=f"Fichier VRM rejeté : {e}")
        return {"ok": True, **info}

    @app.delete("/api/vrm/{filename}")
    async def api_delete_vrm(filename: str):
        """Supprime un modèle .VRM non protégé de la bibliothèque locale."""
        safe_name = Path(filename).name
        protected = {"Compagnon.vrm", "default.vrm", "Saiyan4.vrm", "LadyKoi.vrm", "Mia.vrm"}
        if safe_name in protected:
            raise HTTPException(status_code=403, detail=f"{safe_name} est un modèle protégé du roster.")
        target = AVATARS_DIR / safe_name
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Fichier VRM introuvable")
        target.unlink()
        pack_dir = CURRENT_DIR / "output" / "vrm_factory" / target.stem
        if pack_dir.is_dir():
            import shutil

            shutil.rmtree(pack_dir, ignore_errors=True)
        return {"ok": True, "deleted": safe_name}

    # ========================================================================
    # USINE BLENDER 5.2 + MPFB2 + VRM ADD-ON (PILOTABLE PAR UI CAS & GLADYS)
    # ========================================================================
    @app.get("/api/blender/assets")
    async def api_blender_assets():
        import blender_vrm_factory as factory

        try:
            return await asyncio.to_thread(factory.list_mpfb_assets)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/blender/create_mpfb")
    async def api_blender_create_mpfb(req: BlenderCreateMpfbRequest):
        import blender_vrm_factory as factory

        try:
            res = await asyncio.to_thread(
                factory.create_mpfb_vrm_character,
                name=req.name,
                gender=req.gender,
                age=req.age,
                muscle=req.muscle,
                weight=req.weight,
                height=req.height,
                proportions=req.proportions,
                skin_preset=req.skin_preset,
                skin_color=req.skin_color,
                hair_preset=req.hair_preset,
                hair_color=req.hair_color,
                lips_color=req.lips_color,
                outfit_style=req.outfit_style,
                clothes_list=req.clothes_list,
                top_color=req.top_color,
                bottom_color=req.bottom_color,
                shoes_color=req.shoes_color,
                accent_color=req.accent_color,
                include_hair=req.include_hair,
                include_visor=req.include_visor,
                export_profile=req.export_profile,
                cupsize=req.cupsize,
                firmness=req.firmness,
                anatomy_targets=req.anatomy_targets,
                export_body_shapekeys=req.export_body_shapekeys,
                use_secondary_rig=req.use_secondary_rig,
                keep_intact_body_under_clothes=req.keep_intact_body_under_clothes,
                body_proxy=req.body_proxy,
                anatomy_attachment=req.anatomy_attachment,
                anatomy_skin_auto=req.anatomy_skin_auto,
                add_anatomical_subrig=req.add_anatomical_subrig,
            )
            return res
        except Exception as e:
            logger.exception("Erreur création MPFB2 Blender")
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/blender/upgrade_vrm_anatomy")
    async def api_blender_upgrade_vrm_anatomy(req: BlenderUpgradeAnatomyRequest):
        import blender_vrm_factory as factory

        try:
            return await asyncio.to_thread(
                factory.upgrade_vrm_anatomy,
                source_vrm=req.source_vrm,
                name=req.name,
                is_male=req.is_male,
                add_pelvic_chain=req.add_pelvic_chain,
                add_breast_if_missing=req.add_breast_if_missing,
                add_body_morphs=req.add_body_morphs,
                normalize_front=req.normalize_front,
                clean_underwear=req.clean_underwear,
                uniform_body_skin=req.uniform_body_skin,
                enhance_skin_pbr=req.enhance_skin_pbr,
                functional_anatomy=req.functional_anatomy,
            )
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            logger.exception("Erreur upgrade anatomique VRM Blender")
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/blender/convert_upload")
    async def api_blender_convert_upload(
        file: UploadFile = File(...),
        name: str = Form(""),
        target_height: float = Form(1.68),
    ):
        """Reçoit un .glb/.fbx (ex: Tripo3D, Meshy, Mixamo) et le convertit en VRM 1.0 + GLB Godot."""
        import blender_vrm_factory as factory

        suffix = Path(file.filename or "upload.glb").suffix.lower()
        if suffix not in (".glb", ".gltf", ".fbx", ".vrm"):
            raise HTTPException(status_code=400, detail=f"Format non supporté : {suffix}")

        uploads_dir = CURRENT_DIR / "output" / "vrm_factory" / "_uploads"
        uploads_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = uploads_dir / Path(file.filename or f"model{suffix}").name
        tmp_path.write_bytes(await file.read())

        try:
            res = await asyncio.to_thread(
                factory.convert_external_3d_to_vrm,
                source_path=str(tmp_path),
                name=name.strip() or tmp_path.stem,
                target_height=float(target_height),
            )
            return res
        except Exception as e:
            logger.exception("Erreur conversion Tripo/GLB -> VRM")
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/blender/convert_path")
    async def api_blender_convert_path(req: BlenderConvertPathRequest):
        import blender_vrm_factory as factory

        try:
            return await asyncio.to_thread(
                factory.convert_external_3d_to_vrm,
                source_path=req.source_path,
                name=req.name,
                target_height=req.target_height,
            )
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            logger.exception("Erreur conversion chemin -> VRM")
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/blender/remix_vrm")
    async def api_blender_remix_vrm(req: BlenderRemixVrmRequest):
        import blender_vrm_factory as factory

        try:
            return await asyncio.to_thread(
                factory.remix_vrm_character,
                base_model=req.base_model,
                name=req.name,
                attachments=req.attachments,
                primary_color=req.primary_color,
                accent_color=req.accent_color,
                swap_hair_model=req.swap_hair_model or None,
            )
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            logger.exception("Erreur remix/kitbash VRM Blender")
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/blender/convert_anim")
    async def api_blender_convert_anim(req: BlenderConvertAnimRequest):
        import blender_vrm_factory as factory

        try:
            return await asyncio.to_thread(
                factory.convert_animation_to_vrma,
                source_path=req.source_path,
                name=req.name,
            )
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            logger.exception("Erreur conversion animation -> VRMA")
            raise HTTPException(status_code=500, detail=str(e))

    @app.get("/api/blender/pack/{stem}/fiche")
    async def api_blender_pack_fiche(stem: str):
        safe = Path(stem).name
        fiche = CURRENT_DIR / "output" / "vrm_factory" / safe / "FICHE_BOUTIQUE.md"
        if not fiche.is_file():
            raise HTTPException(status_code=404, detail="Fiche boutique introuvable")
        return FileResponse(fiche, media_type="text/markdown", filename=f"{safe}_FICHE_BOUTIQUE.md")

    @app.get("/api/blender/pack/{stem}/godot")
    async def api_blender_pack_godot(stem: str):
        safe = Path(stem).name
        glb = CURRENT_DIR / "output" / "vrm_factory" / safe / f"{safe}_godot.glb"
        if not glb.is_file():
            raise HTTPException(status_code=404, detail="GLB Godot introuvable")
        return FileResponse(glb, media_type="model/gltf-binary", filename=f"{safe}_godot.glb")

    @app.get("/api/blender/pack/{stem}/thumb")
    async def api_blender_pack_thumb(stem: str):
        safe = Path(stem).name
        png = CURRENT_DIR / "output" / "vrm_factory" / safe / "thumbnail.png"
        if not png.is_file():
            raise HTTPException(status_code=404, detail="Miniature introuvable")
        return FileResponse(png, media_type="image/png", filename=f"{safe}_thumbnail.png")

    @app.get("/api/blender/pack/{stem}/zip")
    async def api_blender_pack_zip(stem: str):
        safe = Path(stem).name
        zp = CURRENT_DIR / "output" / "vrm_factory" / safe / f"{safe}_BOOTH_PACK.zip"
        if not zp.is_file():
            raise HTTPException(status_code=404, detail="Archive ZIP boutique introuvable")
        return FileResponse(zp, media_type="application/zip", filename=f"{safe}_BOOTH_PACK.zip")

    @app.get("/api/blender/pack/{stem}/turntable")
    async def api_blender_pack_turntable(stem: str):
        safe = Path(stem).name
        mp4 = CURRENT_DIR / "output" / "vrm_factory" / safe / "turntable_360_split.mp4"
        if not mp4.is_file():
            raise HTTPException(status_code=404, detail="Turntable 360° introuvable")
        return FileResponse(mp4, media_type="video/mp4", filename=f"{safe}_turntable_360_split.mp4")

    @app.get("/api/blender/pack/{stem}/sheet")
    async def api_blender_pack_sheet(stem: str):
        safe = Path(stem).name
        png = CURRENT_DIR / "output" / "vrm_factory" / safe / "reference_sheet_4views.png"
        if not png.is_file():
            raise HTTPException(status_code=404, detail="Character sheet 4 vues introuvable")
        return FileResponse(png, media_type="image/png", filename=f"{safe}_reference_sheet_4views.png")

    @app.post("/api/blender/turntable_360")
    async def api_blender_turntable_360(req: BlenderTurntableRequest):
        """Génère un turntable 360° split-screen + sheet 4 vues via Blender 5.2 (0 €, AI Video Consistency)."""
        import blender_vrm_factory as bvf

        try:
            return await asyncio.to_thread(
                bvf.render_turntable_360,
                vrm_model=req.vrm_model,
                name=req.name,
                accent_color=req.accent_color,
                frames=req.frames,
                samples=req.samples,
                fps=req.fps,
            )
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            logger.exception("Erreur génération Turntable 360°")
            raise HTTPException(status_code=500, detail=str(e))

    @app.get("/api/blender/launch/{filename}")
    async def api_blender_launch_file(filename: str):
        safe = Path(filename).name
        target = CURRENT_DIR / "output" / "vrm_factory" / "_LAUNCH_PACK_1" / safe
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Fichier de lancement introuvable")
        return FileResponse(target, filename=safe)

    @app.get("/api/blender/launch/{pack_slug}/{filename}")
    async def api_blender_launch_pack_file(pack_slug: str, filename: str):
        safe_slug = Path(pack_slug).name
        safe_file = Path(filename).name
        target = CURRENT_DIR / "output" / "vrm_factory" / f"_LAUNCH_{safe_slug}" / safe_file
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Fichier de pack introuvable")
        return FileResponse(target, filename=safe_file)

    @app.post("/api/blender/build_pack")
    async def api_blender_build_pack(req: BlenderBuildPackRequest):
        """Génère un pack boutique complet (4 avatars CC0 + bannières HD + bundle ZIP + guide itch/Gumroad + clip promo 15s opt + push butler opt)."""
        import pack_launch_builder as plb

        try:
            return await asyncio.to_thread(
                plb.build_complete_shop_pack,
                pack_name=req.pack_name,
                theme=req.theme,
                custom_avatars=req.custom_avatars,
                render_promo=req.render_promo,
                itch_target=req.itch_target or None,
            )
        except Exception as e:
            logger.exception("Erreur construction Pack Boutique")
            raise HTTPException(status_code=500, detail=str(e))

    @app.get("/api/blender/packs")
    async def api_blender_list_packs():
        base = CURRENT_DIR / "output" / "vrm_factory"
        packs = []
        if base.is_dir():
            for d in sorted(base.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
                if not d.is_dir() or d.name.startswith("_"):
                    continue
                stem = d.name
                vrm = d / f"{stem}.vrm"
                zp = d / f"{stem}_BOOTH_PACK.zip"
                th = d / "thumbnail.png"
                tt = d / "turntable_360_split.mp4"
                sh = d / "reference_sheet_4views.png"
                if not vrm.is_file() and not tt.is_file():
                    continue
                packs.append({
                    "name": stem,
                    "vrm_filename": f"{stem}.vrm",
                    "has_thumb": th.is_file(),
                    "has_zip": zp.is_file(),
                    "has_turntable": tt.is_file(),
                    "has_sheet": sh.is_file(),
                    "zip_size_mb": round(zp.stat().st_size / (1024 * 1024), 2) if zp.is_file() else None,
                    "thumb_url": f"/api/blender/pack/{stem}/thumb" if th.is_file() else None,
                    "zip_url": f"/api/blender/pack/{stem}/zip" if zp.is_file() else None,
                    "turntable_url": f"/api/blender/pack/{stem}/turntable" if tt.is_file() else None,
                    "sheet_url": f"/api/blender/pack/{stem}/sheet" if sh.is_file() else None,
                    "godot_url": f"/api/blender/pack/{stem}/godot",
                    "fiche_url": f"/api/blender/pack/{stem}/fiche",
                })
        return {"packs": packs}

    @app.post("/api/tts/sample")
    async def api_tts_sample(req: TTSSampleRequest):
        import edge_tts
        out_file = CURRENT_DIR / "output" / f"sample_{req.voice_id}_{abs(hash(req.text)) % 10000}.mp3"
        out_file.parent.mkdir(parents=True, exist_ok=True)
        comm = edge_tts.Communicate(req.text, req.voice_id, pitch=req.pitch, rate=req.rate)
        await comm.save(str(out_file))
        return FileResponse(out_file, media_type="audio/mpeg")

    # =========================================================================
    # ROUTES FUSIONNÉES : CHORÉGRAPHE 3D & SÉQUENCEUR MULTI-PISTES
    # =========================================================================
    overlay_root = CURRENT_DIR.parent.parent / "packages" / "compagnon-desktop" / "overlay"

    @app.get("/api/choreo/manifest")
    async def api_choreo_manifest():
        """Catalogue complet unifié des animations (225+ VRMA + Mocap 3D perso + Danses IK procédurales)."""
        manifest_file = overlay_root / "vrm" / "animations" / "manifest.json"
        if manifest_file.is_file():
            data = json.loads(manifest_file.read_text(encoding="utf-8"))
        else:
            data = {"total": 0, "categories": {}}

        cats = data.setdefault("categories", {})

        # Garantir les danses IK procédurales en tête de "Danses & Grooves"
        dances = cats.setdefault("Danses & Grooves", [])
        for proc_entry in ("Cyber Groove Live.pose", "Aeysa Viking Live (IK 95 BPM).pose"):
            if proc_entry not in dances:
                dances.insert(0, proc_entry)

        # Synchroniser dynamiquement les clips Mocap 3D depuis mixamo_pack.json
        mixamo_file = overlay_root / "vrm" / "animations" / "mixamo_pack.json"
        if mixamo_file.is_file():
            try:
                mdata = json.loads(mixamo_file.read_text(encoding="utf-8"))
                perso = next((c for c in mdata.get("categories", []) if c.get("id") == "perso"), None)
                if perso and perso.get("clips"):
                    mocap_list = [c["file"] for c in perso["clips"] if c.get("file")]
                    if mocap_list:
                        # Placer la catégorie Mocap 3D en tête du dictionnaire
                        new_cats: dict[str, list[str]] = {"🎬 Mocap 3D (Vidéo → VRMA)": mocap_list}
                        for k, v in cats.items():
                            if k != "🎬 Mocap 3D (Vidéo → VRMA)":
                                new_cats[k] = v
                        cats = new_cats
                        data["categories"] = cats
            except Exception as exc:
                logger.warning("Lecture mixamo_pack.json ignorée : %s", exc)

        data["total"] = sum(len(v) for v in cats.values() if isinstance(v, list))
        return data

    @app.get("/api/choreo/tracks")
    async def api_choreo_tracks():
        """Liste toutes les pistes audio locales (masters Lia + Nexura Domina + extraits studio)."""
        tracks: list[dict[str, Any]] = []
        aeysa_wav = CURRENT_DIR / "output" / "lia_tiktok_7710865158939102486" / "tiktok_master_stereo.wav"
        if aeysa_wav.is_file():
            tracks.append({
                "id": "aeysa_viking_95bpm",
                "label": "Aeysa Festival Cover (95 BPM · 20s)",
                "url": "/api/choreo/audio_aeysa",
                "bpm": 95,
                "duration": 20.04,
            })

        nexura = overlay_root / "nexura_domina_v1.mp3"
        if nexura.is_file():
            tracks.append({
                "id": "nexura_domina",
                "label": "Nexura Domina — Lia Original (128 BPM · 2m37)",
                "url": "/overlay/nexura_domina_v1.mp3",
                "bpm": 128,
                "duration": 157.6,
            })

        audio_dir = overlay_root / "audio"
        if audio_dir.is_dir():
            for f in sorted(audio_dir.iterdir()):
                if f.suffix.lower() not in (".wav", ".mp3", ".ogg"):
                    continue
                if "_instru" in f.stem:
                    continue
                nice = f.stem.replace("_", " ").title()
                bpm = 130 if "energy" in f.stem else (120 if "synthwave" in f.stem else 128)
                tracks.append({
                    "id": f.stem,
                    "label": f"{nice} ({bpm} BPM)",
                    "url": f"/overlay/audio/{f.name}",
                    "bpm": bpm,
                    "duration": 60.0 if "60s" in f.stem else 30.0,
                })
        return {"tracks": tracks}

    @app.get("/api/choreo/audio_aeysa")
    async def api_choreo_audio_aeysa():
        aeysa_wav = CURRENT_DIR / "output" / "lia_tiktok_7710865158939102486" / "tiktok_master_stereo.wav"
        if not aeysa_wav.is_file():
            raise HTTPException(status_code=404, detail="Piste Aeysa introuvable")
        return FileResponse(aeysa_wav, media_type="audio/wav")

    def _default_choreo_sequence() -> dict[str, Any]:
        return {
            "track_id": "aeysa_viking_95bpm",
            "duration": 20.04,
            "bpm": 95,
            "motions": [
                {"start": 0.0, "end": 20.04, "file": "Aeysa Viking Live (IK 95 BPM).pose"},
            ],
            "cameras": [
                {"start": 0.0, "end": 5.6, "preset": "shot1_34", "name": "3/4 Plein Pied"},
                {"start": 5.6, "end": 8.0, "preset": "shot2_back", "name": "Vue de Dos Public"},
                {"start": 8.0, "end": 13.77, "preset": "shot3_profile", "name": "Profil Micro"},
                {"start": 13.77, "end": 20.04, "preset": "shot4_front", "name": "Face Caméra"},
            ],
            "expressions": [
                {"start": 0.0, "end": 8.0, "preset": "diva", "name": "Diva Live"},
                {"start": 8.0, "end": 20.04, "preset": "climax", "name": "Climax Vocal"},
            ],
        }

    @app.get("/api/choreo/sequence")
    @app.get("/api/load_sequence")
    async def api_load_choreo_sequence():
        if CHOREO_SEQUENCE_FILE.is_file():
            try:
                return json.loads(CHOREO_SEQUENCE_FILE.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.warning("Lecture active_choreography.json ignorée : %s", exc)
        return _default_choreo_sequence()

    @app.post("/api/choreo/sequence")
    @app.post("/api/save_sequence")
    async def api_save_choreo_sequence(payload: dict[str, Any]):
        CHOREO_SEQUENCE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CHOREO_SEQUENCE_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return {
            "ok": True,
            "status": "ok",
            "saved_to": str(CHOREO_SEQUENCE_FILE),
            "motions_count": len(payload.get("motions", [])),
            "cameras_count": len(payload.get("cameras", [])),
        }

    # Route dédiée pour les modèles VRM (évite le refus Starlette sur symlinks hors /overlay)
    @app.get("/overlay/vrm/{filename}")
    async def serve_vrm_model(filename: str):
        safe_name = Path(filename).name
        if safe_name.lower().endswith(".vrm"):
            cand_assets = AVATARS_DIR / safe_name
            if cand_assets.is_file():
                return FileResponse(cand_assets, media_type="application/octet-stream")
        overlay_file = (
            CURRENT_DIR.parent.parent / "packages" / "compagnon-desktop" / "overlay" / "vrm" / safe_name
        )
        if overlay_file.is_file():
            return FileResponse(overlay_file)
        raise HTTPException(status_code=404, detail=f"Asset VRM introuvable : {safe_name}")

    # Montages statiques
    overlay_path = CURRENT_DIR.parent.parent / "packages" / "compagnon-desktop" / "overlay"
    if overlay_path.exists():
        app.mount("/overlay", StaticFiles(directory=str(overlay_path)), name="overlay")

    assets_path = CURRENT_DIR / "assets"
    if assets_path.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_path)), name="assets")

    return app


def run_studio_server(host: str = "0.0.0.0", port: int = 8090):
    """Lance le serveur web du Studio CAS interactif."""
    import uvicorn
    app = create_studio_app()
    logger.info("Démarrage du Studio CAS LBG Studios sur http://%s:%d", host, port)
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="LBG Studios Avatar Manager & Studio Server")
    parser.add_argument("--serve", action="store_true", help="Lancer le serveur web interactif du Studio CAS")
    parser.add_argument("--host", default="0.0.0.0", help="Adresse d'écoute")
    parser.add_argument("--port", type=int, default=8090, help="Port d'écoute")
    args = parser.parse_args()

    if args.serve:
        run_studio_server(host=args.host, port=args.port)
    else:
        roster = load_avatars_roster()
        print(f"=== ROSTER ACTUEL ({len(roster)} avatars) ===")
        for a in roster:
            print(f"- [{a['id']}] {a['name']} ({a['role']}) — Modèle: {a['vrm_model']} | Voix: {a['voice']['voice_id']}")

        print("\n=== MODÈLES VRM DISPONIBLES ===")
        for m in list_available_vrm_models():
            print(f"  * {m}")

        print("\n=== ACCESSOIRES 3D DISPONIBLES ===")
        for acc in list_available_accessories():
            print(f"  * {acc}")

