"""blender_vrm_worker.py — Script interne exécuté dans Blender 5.2 LTS (headless).

Ne pas importer directement depuis Python système : appelé via
`blender --background --python blender_vrm_worker.py -- <job.json>`.

Modes supportés :
- `create_mpfb` : Génère un personnage 3D 100% original (licence CC0) via MPFB2 + packs
  d'assets officiels MakeHuman CC0 (peau PBR HD, yeux 3D, sourcils, cils, dents, vraies
  coiffures 3D, vrais vêtements & chaussures 3D riggés), supprime HelperGeometry, mappe
  les 52 bones Mixamo en VRM 1.0, et exporte `.vrm` + `.glb` Godot.
- `list_mpfb_assets` : Retourne la liste des coiffures, vêtements et peaux CC0 installés.
- `convert_to_vrm` : Convertit un fichier `.glb` / `.fbx` (Tripo3D, Meshy, Mixamo)
  en avatar `.vrm` 1.0 riggé + `.glb` Godot.
- `convert_anim` : Convertit une animation `.fbx` / `.bvh` en `.vrma` natif pour Three-VRM.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import bpy
from mathutils import Vector


def _clear_scene() -> None:
    """Vide tous les objets/meshes/armatures sans désactiver les extensions Blender 5.2."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in list(bpy.data.meshes):
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    for arm in list(bpy.data.armatures):
        if arm.users == 0:
            bpy.data.armatures.remove(arm)
    for mat in list(bpy.data.materials):
        if mat.users == 0:
            bpy.data.materials.remove(mat)


def _hex_to_linear_rgba(hex_color: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    h = (hex_color or "#ffffff").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (1.0, 1.0, 1.0, alpha)
    rgb = [int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return (lin[0], lin[1], lin[2], alpha)


def _find_asset(asset_dict: dict[str, Any], preferred_names: list[str]) -> tuple[str | None, str | None]:
    """Trouve le premier asset correspondant (exact puis insensible à la casse/sous-chaîne)."""
    if not asset_dict:
        return (None, None)
    lower_map = {k.lower(): (k, v) for k, v in asset_dict.items()}
    for pref in preferred_names:
        if not pref:
            continue
        pl = pref.strip().lower()
        if pl in lower_map:
            k, v = lower_map[pl]
            return (k, v["full_path"] if isinstance(v, dict) else str(v))
        for kl, (k, v) in lower_map.items():
            if pl in kl:
                return (k, v["full_path"] if isinstance(v, dict) else str(v))
    # Fallback : premier disponible
    first_k = sorted(asset_dict.keys())[0]
    first_v = asset_dict[first_k]
    return (first_k, first_v["full_path"] if isinstance(first_v, dict) else str(first_v))


def _rename_and_tint_object_materials(
    obj: bpy.types.Object,
    name_prefix: str,
    tint_hex: str | None = None,
    alpha_mask: bool = False,
) -> None:
    """Renomme les matériaux selon la convention CAS et force OPAQUE (ou MASK pour cheveux/cils)."""
    if not obj or obj.type != "MESH":
        return
    for poly in obj.data.polygons:
        poly.use_smooth = True

    for idx, mat in enumerate(obj.data.materials):
        if mat is None:
            continue
        suffix = f"_{idx:02d}" if idx > 0 else ""
        mat.name = f"{name_prefix}{suffix}"

        if mat.use_nodes and mat.node_tree:
            nt = mat.node_tree
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf:
                # Critique WebGL / Three-VRM : les matériaux solides (peau, vêtements, yeux, dents)
                # DOIVENT être OPAQUES (sinon le corps transperce les vêtements et le visage est creux !)
                alpha_in = bsdf.inputs.get("Alpha")
                if alpha_in is not None and not alpha_mask:
                    for lnk in list(alpha_in.links):
                        nt.links.remove(lnk)
                    alpha_in.default_value = 1.0

                if tint_hex:
                    base_in = bsdf.inputs.get("Base Color")
                    if base_in is not None:
                        rgba = _hex_to_linear_rgba(tint_hex, 1.0)
                        if not base_in.is_linked:
                            base_in.default_value = rgba
                        else:
                            orig_link = base_in.links[0]
                            from_sock = orig_link.from_socket
                            nt.links.remove(orig_link)
                            mix = nt.nodes.new("ShaderNodeMix")
                            mix.data_type = "RGBA"
                            mix.blend_type = "MULTIPLY"
                            mix.inputs["Factor"].default_value = 0.72
                            mix.inputs[7].default_value = rgba
                            nt.links.new(from_sock, mix.inputs[6])
                            nt.links.new(mix.outputs[2], base_in)


def _fix_glb_material_alpha_modes(glb_path: Path) -> None:
    """Post-traitement GLB/VRM : garantit alphaMode=OPAQUE sur peau/vêtements et MASK sur cheveux/cils/sourcils."""
    import struct

    if not glb_path.is_file():
        return
    raw = glb_path.read_bytes()
    if len(raw) < 20 or raw[:4] != b"glTF":
        return
    magic, version, _ = struct.unpack("<4sII", raw[:12])
    jlen, jtype = struct.unpack("<I4s", raw[12:20])
    if jtype != b"JSON":
        return
    gltf = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
    rest = raw[20 + jlen :]

    changed = False
    for mat in gltf.get("materials", []):
        mlow = (mat.get("name") or "").lower()
        is_cutout = any(k in mlow for k in ("hair", "brow", "eyelash", "eyeline"))
        if is_cutout:
            if mat.get("alphaMode") != "MASK":
                mat["alphaMode"] = "MASK"
                mat["alphaCutoff"] = 0.45
                changed = True
            mat["doubleSided"] = True
        else:
            if mat.get("alphaMode") and mat.get("alphaMode") != "OPAQUE":
                mat["alphaMode"] = "OPAQUE"
                mat.pop("alphaCutoff", None)
                changed = True
            # Peau et yeux en backface culling standard, vêtements en doubleSided propre
            mat["doubleSided"] = any(k in mlow for k in ("cloth", "tops", "bottoms", "shoes"))

    if not changed:
        return

    jbytes = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    while len(jbytes) % 4 != 0:
        jbytes += b" "
    total_len = 12 + 8 + len(jbytes) + len(rest)
    out = struct.pack("<4sII", magic, version, total_len) + struct.pack("<I4s", len(jbytes), b"JSON") + jbytes + rest
    glb_path.write_bytes(out)


def _set_vrm1_metadata(rig_obj: bpy.types.Object, title: str, author: str = "LBG Studios") -> None:
    ext = rig_obj.data.vrm_addon_extension
    ext.spec_version = "1.0"
    meta = ext.vrm1.meta
    meta.vrm_name = title
    meta.version = "1.0.0"
    meta.avatar_permission = "everyone"
    meta.commercial_usage = "corporation"
    meta.credit_notation = "unnecessary"
    meta.modification = "allowModificationRedistribution"
    meta.allow_redistribution = True
    try:
        if len(meta.authors) == 0:
            a = meta.authors.add()
            a.value = author
        else:
            meta.authors[0].value = author
    except Exception:
        pass


def _select_rig_and_meshes(rig_obj: bpy.types.Object) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    rig_obj.select_set(True)
    for child in rig_obj.children_recursive:
        if child.type == "MESH":
            child.select_set(True)
    bpy.context.view_layer.objects.active = rig_obj


def _export_vrm_and_godot_glb(
    rig_obj: bpy.types.Object,
    out_vrm: Path,
    out_glb: Path | None = None,
) -> dict[str, Any]:
    out_vrm.parent.mkdir(parents=True, exist_ok=True)
    _select_rig_and_meshes(rig_obj)

    vrm_res = bpy.ops.export_scene.vrm(filepath=str(out_vrm))
    if "FINISHED" not in vrm_res or not out_vrm.is_file():
        raise RuntimeError(f"Échec export VRM 1.0 : {vrm_res}")
    _fix_glb_material_alpha_modes(out_vrm)

    glb_size = 0
    if out_glb is not None:
        out_glb.parent.mkdir(parents=True, exist_ok=True)
        _select_rig_and_meshes(rig_obj)
        bpy.ops.export_scene.gltf(
            filepath=str(out_glb),
            export_format="GLB",
            use_selection=True,
            export_materials="EXPORT",
            export_skins=True,
            export_morph=True,
            export_animations=True,
            export_yup=True,
        )
        if out_glb.is_file():
            _fix_glb_material_alpha_modes(out_glb)
            glb_size = out_glb.stat().st_size

    tri_count = 0
    shapekey_set: set[str] = set()
    for obj in rig_obj.children_recursive:
        if obj.type == "MESH":
            tri_count += sum(max(1, len(p.vertices) - 2) for p in obj.data.polygons)
            sk = getattr(obj.data, "shape_keys", None)
            if sk and sk.key_blocks:
                for kb in sk.key_blocks:
                    if kb.name and kb.name != "Basis":
                        shapekey_set.add(kb.name)
    shapekey_names = sorted(shapekey_set)

    return {
        "vrm_path": str(out_vrm),
        "vrm_size_bytes": out_vrm.stat().st_size,
        "glb_path": str(out_glb) if out_glb else None,
        "glb_size_bytes": glb_size,
        "triangles": tri_count,
        "bones": len(rig_obj.data.bones),
        "shapekeys_count": len(shapekey_names),
        "shapekey_names": shapekey_names,
    }


EXPORT_PROFILES: tuple[str, ...] = ("studio_hd", "companion", "mmo_lod")
LOCAL_ANATOMY_DIR: Path = Path(__file__).resolve().parent / "assets" / "anatomy"
ANATOMY_PROXY_KEYWORDS: tuple[str, ...] = ("genital", "penis", "vulva", "anatomy", "anatomical")
DEFAULT_ANATOMY_PROXIES_FEMALE: tuple[str, ...] = (
    "Adult female genitalia remapped",
    "Female generic with simplified genitals (fixed)",
    "Female muscular with simplified genitals",
)
DEFAULT_ANATOMY_PROXIES_MALE: tuple[str, ...] = (
    "Adult Male Genitalia",
    "Simple penis",
)
DEFAULT_ANATOMY_SKINS_FEMALE: tuple[str, ...] = (
    "Young Caucasian Female with Genitals",
    "Saltycowdawg genuine caucasian female with genitals",
    "Spreadcore alana caucasian female with genitals skin",
)
DEFAULT_ANATOMY_SKINS_MALE: tuple[str, ...] = (
    "Young Caucasian Male with Genitals",
    "Young Asian Male with Genitals",
    "Young African Male with Genitals",
)

STUDIO_HD_RUNTIME_TARGETS: dict[str, str] = {
    "Body_Bust_Incr": "torso/measure-bust-circ-incr.target.gz",
    "Body_Bust_Decr": "torso/measure-bust-circ-decr.target.gz",
    "Body_BreastDist_Incr": "breast/breast-dist-incr.target.gz",
    "Body_BreastDist_Decr": "breast/breast-dist-decr.target.gz",
    "Body_BreastPoint_Incr": "breast/breast-point-incr.target.gz",
    "Body_BreastPoint_Decr": "breast/breast-point-decr.target.gz",
    "Body_BreastHeight_Up": "breast/breast-trans-up.target.gz",
    "Body_BreastHeight_Down": "breast/breast-trans-down.target.gz",
    "Body_BreastVolumeVert_Up": "breast/breast-volume-vert-up.target.gz",
    "Body_BreastVolumeVert_Down": "breast/breast-volume-vert-down.target.gz",
    "Body_NippleSize_Incr": "breast/nipple-size-incr.target.gz",
    "Body_NippleSize_Decr": "breast/nipple-size-decr.target.gz",
    "Body_NipplePoint_Incr": "breast/nipple-point-incr.target.gz",
    "Body_Waist_Incr": "torso/measure-waist-circ-incr.target.gz",
    "Body_Waist_Decr": "torso/measure-waist-circ-decr.target.gz",
    "Body_TorsoPectoral_Incr": "torso/torso-muscle-pectoral-incr.target.gz",
    "Body_TorsoVShape_Incr": "torso/torso-vshape-incr.target.gz",
    "Body_TorsoDorsi_Incr": "torso/torso-muscle-dorsi-incr.target.gz",
    "Body_Hips_Incr": "hip/hip-scale-horiz-incr.target.gz",
    "Body_Hips_Decr": "hip/hip-scale-horiz-decr.target.gz",
    "Body_HipsCirc_Incr": "torso/measure-hips-circ-incr.target.gz",
    "Body_HipsCirc_Decr": "torso/measure-hips-circ-decr.target.gz",
    "Body_Buttocks_Incr": "buttocks/buttocks-volume-incr.target.gz",
    "Body_Buttocks_Decr": "buttocks/buttocks-volume-decr.target.gz",
    "Body_StomachTone_Incr": "stomach/stomach-tone-incr.target.gz",
    "Body_StomachTone_Decr": "stomach/stomach-tone-decr.target.gz",
    "Body_StomachPregnant_Incr": "stomach/stomach-pregnant-incr.target.gz",
    "Body_PelvisBulge_Incr": "pelvis/bulge-incr.target.gz",
    "Body_PelvisBulge_Decr": "pelvis/bulge-decr.target.gz",
    "Body_PelvisTone_Incr": "pelvis/pelvis-tone-incr.target.gz",
    "Body_GenitalLength_Incr": "genitals/penis-length-incr.target.gz",
    "Body_GenitalCirc_Incr": "genitals/penis-circ-incr.target.gz",
    "Body_GenitalTesticles_Incr": "genitals/penis-testicles-incr.target.gz",
}


def resolve_anatomy_target_path(ref: str, targets_root: Path) -> Path | None:
    """Résout de manière sécurisée un alias ou chemin relatif de target MPFB2 sous targets_root."""
    raw = str(ref or "").strip()
    if not raw:
        return None
    rel = STUDIO_HD_RUNTIME_TARGETS.get(raw, raw)
    if not rel or rel.startswith("/") or "\\" in rel:
        return None
    rel_path = Path(rel)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        return None
    root_resolved = targets_root.resolve()
    resolved = (root_resolved / rel_path).resolve()
    if not resolved.is_relative_to(root_resolved) or not resolved.is_file():
        return None
    return resolved


def list_local_anatomy_assets(anatomy_dir: Path | None = None) -> dict[str, list[str]]:
    """Liste les assets anatomiques locaux (`.proxy`, `.mhclo`, `.glb`/`.gltf`)."""
    base = anatomy_dir if anatomy_dir is not None else LOCAL_ANATOMY_DIR
    out: dict[str, list[str]] = {"proxies": [], "mhclo": [], "glb": []}
    if not base.is_dir():
        return out
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        rel = p.relative_to(base).as_posix()
        if ext == ".proxy":
            out["proxies"].append(rel)
        elif ext == ".mhclo":
            out["mhclo"].append(rel)
        elif ext in (".glb", ".gltf"):
            out["glb"].append(rel)
    return out


def resolve_local_anatomy_file(ref: str, anatomy_dir: Path | None = None) -> Path | None:
    """Résout de façon sécurisée un fichier anatomique local sous anatomy_dir (exact ou stem)."""
    raw = str(ref or "").strip()
    if not raw or raw.startswith("/") or "\\" in raw:
        return None
    rel_path = Path(raw)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        return None
    base = (anatomy_dir if anatomy_dir is not None else LOCAL_ANATOMY_DIR).resolve()
    if not base.is_dir():
        return None
    cand = (base / rel_path).resolve()
    if cand.is_relative_to(base) and cand.is_file():
        return cand
    # Recherche par nom de fichier ou stem insensible à la casse dans anatomy_dir
    raw_low = raw.lower()
    for p in sorted(base.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in (".proxy", ".mhclo", ".glb", ".gltf"):
            continue
        if p.name.lower() == raw_low or p.stem.lower() == raw_low:
            resolved = p.resolve()
            if resolved.is_relative_to(base):
                return resolved
    return None


def resolve_export_profile_options(cfg: dict[str, Any]) -> dict[str, Any]:
    """Résout le profil d'export (`studio_hd`, `companion`, `mmo_lod`) et ses flags dérivés."""
    raw_profile = str(cfg.get("export_profile") or "companion").strip().lower()
    export_profile = raw_profile if raw_profile in EXPORT_PROFILES else "companion"
    use_secondary_rig = (
        bool(cfg["use_secondary_rig"])
        if cfg.get("use_secondary_rig") is not None
        else (export_profile == "studio_hd")
    )
    export_body_shapekeys = (
        bool(cfg["export_body_shapekeys"])
        if cfg.get("export_body_shapekeys") is not None
        else (export_profile == "studio_hd")
    )
    keep_intact_body = (
        bool(cfg["keep_intact_body_under_clothes"])
        if cfg.get("keep_intact_body_under_clothes") is not None
        else (export_profile == "studio_hd")
    )
    anatomy_skin_auto = (
        bool(cfg["anatomy_skin_auto"])
        if cfg.get("anatomy_skin_auto") is not None
        else (export_profile == "studio_hd")
    )
    add_anatomical_subrig = (
        bool(cfg["add_anatomical_subrig"])
        if cfg.get("add_anatomical_subrig") is not None
        else (export_profile == "studio_hd")
    )
    rig_name = "game_engine_with_breast" if use_secondary_rig else "game_engine"
    return {
        "export_profile": export_profile,
        "use_secondary_rig": use_secondary_rig,
        "rig_name": rig_name,
        "export_body_shapekeys": export_body_shapekeys,
        "keep_intact_body_under_clothes": keep_intact_body,
        "anatomy_skin_auto": anatomy_skin_auto,
        "add_anatomical_subrig": add_anatomical_subrig,
        "body_proxy": str(cfg.get("body_proxy") or "").strip(),
        "anatomy_attachment": str(cfg.get("anatomy_attachment") or "").strip(),
    }


def compute_gaussian_weight(dist: float, radius: float, max_weight: float) -> float:
    """Calcule un poids gaussien lissé et borné `[0.0, max_weight]` (testable hors Blender)."""
    if radius <= 0.0 or max_weight <= 0.0 or dist >= radius * 2.5:
        return 0.0
    if dist <= 0.0:
        return max_weight
    val = max_weight * math.exp(-((dist / radius) ** 2))
    return max(0.0, min(max_weight, val))


def _find_bone_name_ci(rig: bpy.types.Object, candidates: tuple[str, ...]) -> str | None:
    import re

    ignored_tokens = ("scalecompensation", "targeting", "_ik_", "ctrl_", "ik_", "twist")
    bones_low = {
        b.name.lower(): b.name
        for b in rig.data.bones
        if not any(tok in b.name.lower() for tok in ignored_tokens)
    }
    bones_norm = {re.sub(r"(?:_\d+)+$", "", bn): orig for bn, orig in bones_low.items()}
    for cand in candidates:
        if cand in bones_low:
            return bones_low[cand]
    for cand in candidates:
        if cand in bones_norm:
            return bones_norm[cand]
    for cand in candidates:
        for bn_norm, bn_orig in bones_norm.items():
            if bn_norm.endswith(cand):
                return bn_orig
    return None


def _map_known_humanoid_bones(rig: bpy.types.Object) -> int:
    """Force un mapping VRM 1.0 propre pour les rigs Mixamo (`mixamorig:*`) et Reallusion (`b_*`)."""
    ext_vrm = rig.data.vrm_addon_extension
    hb_root = ext_vrm.vrm1.humanoid.human_bones
    known_map = {
        "hips": ("mixamorig:hips", "b_pelvis", "hips"),
        "spine": ("mixamorig:spine", "b_spine1", "spine.001", "spine"),
        "chest": ("mixamorig:spine1", "b_spine2", "spine1"),
        "upper_chest": ("mixamorig:spine2", "b_spine3", "spine2"),
        "neck": ("mixamorig:neck", "b_neck", "neck"),
        "head": ("mixamorig:head", "b_head", "head"),
        "left_shoulder": ("mixamorig:leftshoulder", "b_clavicle_l", "shoulder.l"),
        "left_upper_arm": ("mixamorig:leftarm", "b_arm_l", "arm.l"),
        "left_lower_arm": ("mixamorig:leftforearm", "b_forearm_l", "forearm.l"),
        "left_hand": ("mixamorig:lefthand", "b_hand_l", "hand.l"),
        "right_shoulder": ("mixamorig:rightshoulder", "b_clavicle_r", "shoulder.r"),
        "right_upper_arm": ("mixamorig:rightarm", "b_arm_r", "arm.r"),
        "right_lower_arm": ("mixamorig:rightforearm", "b_forearm_r", "forearm.r"),
        "right_hand": ("mixamorig:righthand", "b_hand_r", "hand.r"),
        "left_upper_leg": ("mixamorig:leftupleg", "b_thigh_l", "upleg.l"),
        "left_lower_leg": ("mixamorig:leftleg", "b_calf_l", "leg.l"),
        "left_foot": ("mixamorig:leftfoot", "b_foot_l", "foot.l"),
        "left_toes": ("mixamorig:lefttoebase", "b_toe_l", "toebase.l"),
        "right_upper_leg": ("mixamorig:rightupleg", "b_thigh_r", "upleg.r"),
        "right_lower_leg": ("mixamorig:rightleg", "b_calf_r", "leg.r"),
        "right_foot": ("mixamorig:rightfoot", "b_foot_r", "foot.r"),
        "right_toes": ("mixamorig:righttoebase", "b_toe_r", "toebase.r"),
    }
    mapped = 0
    for vrm_attr, cands in known_map.items():
        bname = _find_bone_name_ci(rig, cands)
        prop = getattr(hb_root, vrm_attr, None)
        if bname and prop is not None and getattr(prop, "node", None) is not None:
            prop.node.bone_name = bname
            mapped += 1
    # Ne pas mapper les orteils asymétriques/inversés (ex. Win10_Succubus4K : +0.106 vs -0.082 m)
    lt_prop = getattr(hb_root, "left_toes", None)
    rt_prop = getattr(hb_root, "right_toes", None)
    lt_name = lt_prop.node.bone_name if lt_prop and lt_prop.node else ""
    rt_name = rt_prop.node.bone_name if rt_prop and rt_prop.node else ""
    if lt_name and rt_name and lt_name in rig.data.bones and rt_name in rig.data.bones:
        lz = (rig.matrix_world @ rig.data.bones[lt_name].head_local).z
        rz = (rig.matrix_world @ rig.data.bones[rt_name].head_local).z
        if abs(lz - rz) > 0.08:
            print(f"[blender_vrm_worker] Clearing asymmetric toes mapping ({lt_name}={lz:.3f}, {rt_name}={rz:.3f})", flush=True)
            lt_prop.node.bone_name = ""
            rt_prop.node.bone_name = ""
            mapped = max(0, mapped - 2)
    if mapped:
        print(f"[blender_vrm_worker] _map_known_humanoid_bones mapped {mapped} bones", flush=True)
    return mapped


def _add_anatomical_secondary_bones(
    rig: bpy.types.Object,
    meshes: list[bpy.types.Object],
    *,
    is_male: bool = False,
    add_pelvic_chain: bool = True,
    add_breast_if_missing: bool = False,
) -> list[str]:
    """Injecte les os secondaires anatomiques (`glute_l/r`, `genital_base/tip`, `breast_l/r`) avec poids gaussiens normalisés."""
    pelvis_name = _find_bone_name_ci(rig, ("pelvis", "b_pelvis", "j_bip_c_hips", "hips", "mixamorig:hips"))
    if not pelvis_name:
        print("[blender_vrm_worker] Warn _add_anatomical_secondary_bones: os pelvis/hips introuvable", flush=True)
        return []

    thigh_l_name = _find_bone_name_ci(rig, ("thigh_l", "b_thigh_l", "j_bip_l_upperleg", "leftupperleg", "leftupleg", "upleg.l", "mixamorig:leftupleg"))
    thigh_r_name = _find_bone_name_ci(rig, ("thigh_r", "b_thigh_r", "j_bip_r_upperleg", "rightupperleg", "rightupleg", "upleg.r", "mixamorig:rightupleg"))
    chest_name = _find_bone_name_ci(rig, ("spine_02", "b_spine3", "b_spine2", "j_bip_c_chest", "chest", "spine2", "spine1", "spine_03", "mixamorig:spine2", "mixamorig:spine1"))
    existing_low = {b.name.lower() for b in rig.data.bones}
    has_breast = any(("breast" in n or "bust" in n) for n in existing_low)

    pelvis_b = rig.data.bones[pelvis_name]
    p_head = pelvis_b.head_local.copy()
    hip_w = 0.10
    left_sign = 1.0
    if thigh_l_name and thigh_r_name:
        hl = rig.data.bones[thigh_l_name].head_local
        hr = rig.data.bones[thigh_r_name].head_local
        hip_w = max(0.06, min(0.18, abs(hl.x - hr.x) * 0.5))
        left_sign = 1.0 if hl.x >= hr.x else -1.0
    elif thigh_l_name:
        left_sign = 1.0 if rig.data.bones[thigh_l_name].head_local.x >= 0.0 else -1.0

    # Détection robuste de l'axe avant/arrière (MPFB2 / VRM 1.0 : face vers -Y => forward_sign = -1.0)
    forward_sign = -1.0
    breast_ref_name = _find_bone_name_ci(rig, ("breast_l", "breast_r", "j_sec_l_bust2", "j_sec_r_bust2", "j_sec_l_bust1"))
    if breast_ref_name:
        bb = rig.data.bones[breast_ref_name]
        dy_b = bb.tail_local.y - bb.head_local.y
        if abs(dy_b) > 0.005:
            forward_sign = -1.0 if dy_b < 0.0 else 1.0
    else:
        foot_ref = _find_bone_name_ci(rig, ("foot_l", "b_foot_l", "j_bip_l_foot", "leftfoot", "foot.l", "mixamorig:leftfoot"))
        toe_ref = _find_bone_name_ci(rig, ("ball_l", "b_toe_l", "toes_l", "j_bip_l_toebase", "lefttoes", "lefttoebase", "toebase.l", "mixamorig:lefttoebase"))
        if foot_ref and toe_ref:
            dy = rig.data.bones[toe_ref].head_local.y - rig.data.bones[foot_ref].head_local.y
            if abs(dy) > 0.01:
                forward_sign = -1.0 if dy < 0.0 else 1.0

    # Spécification des os à créer : (name, parent_name, head, tail, zone, radius, max_w)
    specs: list[tuple[str, str, Vector, Vector, str, float, float]] = []
    if "glute_l" not in existing_low:
        specs.append((
            "glute_l",
            pelvis_name,
            Vector((p_head.x + left_sign * 0.78 * hip_w, p_head.y - forward_sign * 0.03, p_head.z - 0.01)),
            Vector((p_head.x + left_sign * 0.92 * hip_w, p_head.y - forward_sign * 0.14, p_head.z - 0.03)),
            "glute_l",
            0.095,
            0.45,
        ))
    if "glute_r" not in existing_low:
        specs.append((
            "glute_r",
            pelvis_name,
            Vector((p_head.x - left_sign * 0.78 * hip_w, p_head.y - forward_sign * 0.03, p_head.z - 0.01)),
            Vector((p_head.x - left_sign * 0.92 * hip_w, p_head.y - forward_sign * 0.14, p_head.z - 0.03)),
            "glute_r",
            0.095,
            0.45,
        ))
    if add_pelvic_chain:
        gb_head = Vector((p_head.x, p_head.y + forward_sign * 0.055, p_head.z - 0.055))
        gb_tail = Vector((p_head.x, p_head.y + forward_sign * 0.115, p_head.z - 0.095))
        if "genital_base" not in existing_low:
            specs.append(("genital_base", pelvis_name, gb_head, gb_tail, "genital", 0.055, 0.80))
        if is_male and "genital_tip" not in existing_low:
            specs.append((
                "genital_tip",
                "genital_base",
                gb_tail.copy(),
                Vector((p_head.x, p_head.y + forward_sign * 0.165, p_head.z - 0.135)),
                "genital",
                0.055,
                0.75,
            ))
    if add_breast_if_missing and not has_breast and chest_name:
        ch = rig.data.bones[chest_name].head_local
        specs.append((
            "breast_l",
            chest_name,
            Vector((ch.x + left_sign * 0.045, ch.y + forward_sign * 0.04, ch.z + 0.08)),
            Vector((ch.x + left_sign * 0.095, ch.y + forward_sign * 0.15, ch.z + 0.06)),
            "breast_l",
            0.085,
            0.45,
        ))
        specs.append((
            "breast_r",
            chest_name,
            Vector((ch.x - left_sign * 0.045, ch.y + forward_sign * 0.04, ch.z + 0.08)),
            Vector((ch.x - left_sign * 0.095, ch.y + forward_sign * 0.15, ch.z + 0.06)),
            "breast_r",
            0.085,
            0.45,
        ))

    if not specs:
        return []

    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    created_names: list[str] = []
    for bname, parent_name, head, tail, _zone, _rad, _mw in specs:
        eb = rig.data.edit_bones.new(bname)
        eb.head = head
        eb.tail = tail
        eb.use_connect = False
        parent_eb = rig.data.edit_bones.get(parent_name)
        if parent_eb is not None:
            eb.parent = parent_eb
        created_names.append(bname)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()

    # Pondération gaussienne conservatrice sur chaque mesh cible
    rig_inv = rig.matrix_world.inverted()
    for mesh_obj in meshes:
        if mesh_obj is None or mesh_obj.type != "MESH" or not mesh_obj.data.vertices:
            continue
        vg_map: dict[str, Any] = {}
        for bname, *_rest in specs:
            vg = mesh_obj.vertex_groups.get(bname)
            if vg is None:
                vg = mesh_obj.vertex_groups.new(name=bname)
            vg_map[bname] = vg
        new_vg_indices = {vg.index for vg in vg_map.values()}
        obj_to_rig = rig_inv @ mesh_obj.matrix_world

        for v in mesh_obj.data.vertices:
            co = obj_to_rig @ v.co
            assigned: dict[str, float] = {}
            for bname, _parent, head, tail, zone, radius, max_w in specs:
                center = head * 0.35 + tail * 0.65
                if zone == "glute_l":
                    if (co.x - p_head.x) * left_sign <= 0.005 or (co.y - p_head.y) * (-forward_sign) <= 0.015:
                        continue
                elif zone == "glute_r":
                    if (co.x - p_head.x) * left_sign >= -0.005 or (co.y - p_head.y) * (-forward_sign) <= 0.015:
                        continue
                elif zone == "genital":
                    if abs(co.x - p_head.x) >= 0.065 or (co.y - p_head.y) * forward_sign <= 0.025 or co.z >= p_head.z + 0.01:
                        continue
                elif zone == "breast_l":
                    if (co.x - p_head.x) * left_sign <= 0.005 or (co.y - p_head.y) * forward_sign <= 0.015:
                        continue
                elif zone == "breast_r":
                    if (co.x - p_head.x) * left_sign >= -0.005 or (co.y - p_head.y) * forward_sign <= 0.015:
                        continue
                w = compute_gaussian_weight((co - center).length, radius, max_w)
                if w > 0.005:
                    assigned[bname] = w

            if not assigned:
                continue
            w_sum = sum(assigned.values())
            if w_sum > 0.90:
                scale = 0.90 / w_sum
                assigned = {k: val * scale for k, val in assigned.items()}
                w_sum = 0.90
            keep_factor = max(0.0, 1.0 - w_sum)
            for g in list(v.groups):
                if g.group not in new_vg_indices and g.weight > 0.0:
                    vg_old = mesh_obj.vertex_groups[g.group]
                    vg_old.add([v.index], g.weight * keep_factor, "REPLACE")
            for bname, w in assigned.items():
                vg_map[bname].add([v.index], w, "REPLACE")

    print(f"[blender_vrm_worker] Added secondary anatomical bones: {created_names}", flush=True)
    return created_names


def _remove_orphan_icospheres(rig: bpy.types.Object) -> None:
    """Supprime les objets helpers Icosphere non parentés au rig."""
    for obj in list(bpy.data.objects):
        if obj.type == "MESH" and obj.parent is None and obj.name.lower().startswith("icosphere"):
            bpy.data.objects.remove(obj, do_unlink=True)


def _normalize_vrm0_to_vrm1_front(rig: bpy.types.Object) -> bool:
    """Tourne un rig VRM 0.x (face +Y Blender) de 180° autour de Z pour la convention VRM 1.0 (face -Y / +Z glTF)."""
    foot_l = _find_bone_name_ci(rig, ("j_bip_l_foot", "foot_l", "leftfoot"))
    toe_l = _find_bone_name_ci(rig, ("j_bip_l_toebase", "ball_l", "toes_l", "lefttoebase", "lefttoes"))
    needs_flip = False
    if foot_l and toe_l:
        needs_flip = rig.data.bones[toe_l].head_local.y > rig.data.bones[foot_l].head_local.y + 0.01
    else:
        thigh_l = _find_bone_name_ci(rig, ("j_bip_l_upperleg", "thigh_l", "leftupperleg", "leftupleg"))
        thigh_r = _find_bone_name_ci(rig, ("j_bip_r_upperleg", "thigh_r", "rightupperleg", "rightupleg"))
        if thigh_l and thigh_r:
            needs_flip = rig.data.bones[thigh_l].head_local.x < rig.data.bones[thigh_r].head_local.x

    if not needs_flip:
        return False

    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for eb in rig.data.edit_bones:
        eb.head.x = -eb.head.x
        eb.head.y = -eb.head.y
        eb.tail.x = -eb.tail.x
        eb.tail.y = -eb.tail.y
    bpy.ops.object.mode_set(mode="OBJECT")

    for obj in rig.children_recursive:
        if obj.type != "MESH":
            continue
        for v in obj.data.vertices:
            v.co.x = -v.co.x
            v.co.y = -v.co.y
        sk_data = getattr(obj.data, "shape_keys", None)
        if sk_data and sk_data.key_blocks:
            for kb in sk_data.key_blocks:
                for kd in kb.data:
                    kd.co.x = -kd.co.x
                    kd.co.y = -kd.co.y
        obj.data.update()

    bpy.context.view_layer.update()
    print("[blender_vrm_worker] Normalized VRM 0.x orientation -> VRM 1.0 front (-Y Blender / +Z glTF)", flush=True)
    return True


SCULPTED_BODY_MORPH_NAMES: tuple[str, ...] = (
    "Body_Bust_Incr",
    "Body_Bust_Decr",
    "Body_BreastHeight_Up",
    "Body_BreastHeight_Down",
    "Body_BreastDist_Incr",
    "Body_BreastDist_Decr",
    "Body_BreastPoint_Incr",
    "Body_Waist_Incr",
    "Body_Waist_Decr",
    "Body_TorsoDepth_Incr",
    "Body_Hips_Incr",
    "Body_Hips_Decr",
    "Body_Buttocks_Incr",
    "Body_Buttocks_Decr",
    "Body_Thighs_Incr",
    "Body_Thighs_Decr",
    "Body_Stomach_Incr",
    "Body_Pelvis_Curve_Incr",
)


def _add_sculpted_body_morphs(
    rig: bpy.types.Object,
    body_mesh: bpy.types.Object,
    *,
    is_male: bool = False,
) -> list[str]:
    """Ajoute 18 shape keys anatomiques symétriques `Body_*` sur le mesh corps d'une base VRoid/VRM existante."""
    if body_mesh is None or body_mesh.type != "MESH" or not body_mesh.data.vertices:
        return []

    # Ne déformer QUE les sommets appartenant à une face peau (`skin` / `body_00` / `m_body` / `femalepbr`), jamais cheveux/vêtements
    skin_verts: set[int] = set()
    mats = body_mesh.data.materials
    for poly in body_mesh.data.polygons:
        mat = mats[poly.material_index] if poly.material_index < len(mats) else None
        mlow = mat.name.lower() if mat else ""
        if any(k in mlow for k in ("skin", "body_00", "m_body", "femalepbr", "sukkub")) and not any(k in mlow for k in ("hair", "cloth", "shoe", "eye")):
            skin_verts.update(poly.vertices)
    if not skin_verts:
        skin_verts = set(range(len(body_mesh.data.vertices)))

    hips_name = _find_bone_name_ci(rig, ("j_bip_c_hips", "pelvis", "b_pelvis", "hips", "mixamorig:hips"))
    spine_name = _find_bone_name_ci(rig, ("j_bip_c_spine", "spine_01", "b_spine1", "spine1", "spine", "mixamorig:spine"))
    chest_name = _find_bone_name_ci(rig, ("j_bip_c_chest", "spine_02", "b_spine3", "b_spine2", "chest", "spine2", "mixamorig:spine2", "mixamorig:spine1"))
    thigh_l_name = _find_bone_name_ci(rig, ("j_bip_l_upperleg", "thigh_l", "b_thigh_l", "leftupperleg", "leftupleg", "upleg.l", "mixamorig:leftupleg"))
    thigh_r_name = _find_bone_name_ci(rig, ("j_bip_r_upperleg", "thigh_r", "b_thigh_r", "rightupperleg", "rightupleg", "upleg.r", "mixamorig:rightupleg"))
    bust_l_name = _find_bone_name_ci(rig, ("j_sec_l_bust2", "j_sec_l_bust1", "breast_l", "b_breast_l"))
    bust_r_name = _find_bone_name_ci(rig, ("j_sec_r_bust2", "j_sec_r_bust1", "breast_r", "b_breast_r"))
    glute_l_name = _find_bone_name_ci(rig, ("glute_l",))
    glute_r_name = _find_bone_name_ci(rig, ("glute_r",))

    if not hips_name or not spine_name or not chest_name:
        print("[blender_vrm_worker] Warn _add_sculpted_body_morphs: os torse manquants", flush=True)
        return []

    hips_p = rig.data.bones[hips_name].head_local.copy()
    spine_p = rig.data.bones[spine_name].head_local.copy()
    chest_p = rig.data.bones[chest_name].head_local.copy()

    hip_w = 0.08
    if thigh_l_name and thigh_r_name:
        hip_w = max(0.055, min(0.16, abs(rig.data.bones[thigh_l_name].head_local.x - rig.data.bones[thigh_r_name].head_local.x) * 0.5))

    forward_sign = -1.0
    foot_l = _find_bone_name_ci(rig, ("j_bip_l_foot", "foot_l", "leftfoot"))
    toe_l = _find_bone_name_ci(rig, ("j_bip_l_toebase", "ball_l", "toes_l", "lefttoebase", "lefttoes"))
    if foot_l and toe_l:
        dy = rig.data.bones[toe_l].head_local.y - rig.data.bones[foot_l].head_local.y
        if abs(dy) > 0.01:
            forward_sign = -1.0 if dy < 0.0 else 1.0

    # Centres poitrine, fessiers, cuisses (en espace local du rig)
    if bust_l_name and bust_r_name:
        bust_l = rig.data.bones[bust_l_name].head_local.copy()
        bust_r = rig.data.bones[bust_r_name].head_local.copy()
    else:
        bust_z = chest_p.z + 0.09
        bust_y = chest_p.y + forward_sign * 0.09
        bust_l = Vector((hip_w * 0.85, bust_y, bust_z))
        bust_r = Vector((-hip_w * 0.85, bust_y, bust_z))

    if glute_l_name and glute_r_name:
        glute_l = rig.data.bones[glute_l_name].head_local * 0.35 + rig.data.bones[glute_l_name].tail_local * 0.65
        glute_r = rig.data.bones[glute_r_name].head_local * 0.35 + rig.data.bones[glute_r_name].tail_local * 0.65
    else:
        glute_l = Vector((hip_w * 0.85, hips_p.y - forward_sign * 0.10, hips_p.z - 0.02))
        glute_r = Vector((-hip_w * 0.85, hips_p.y - forward_sign * 0.10, hips_p.z - 0.02))

    torso_max_x = hip_w * 2.15
    waist_z = spine_p.z * 0.35 + chest_p.z * 0.65
    stomach_p = Vector((hips_p.x, hips_p.y + forward_sign * 0.09, hips_p.z * 0.45 + chest_p.z * 0.55))
    pelvis_p = Vector((hips_p.x, hips_p.y + forward_sign * 0.08, hips_p.z - 0.04))

    thigh_l_x = rig.data.bones[thigh_l_name].head_local.x if thigh_l_name else hip_w
    thigh_r_x = rig.data.bones[thigh_r_name].head_local.x if thigh_r_name else -hip_w

    rig_inv = rig.matrix_world.inverted()
    obj_to_rig = rig_inv @ body_mesh.matrix_world
    rig_to_obj = obj_to_rig.inverted()

    if body_mesh.data.shape_keys is None:
        body_mesh.shape_key_add(name="Basis", from_mix=False)
    sk_blocks = body_mesh.data.shape_keys.key_blocks

    # Coordonnées Basis en espace rig (pré-calcul pour rapidité)
    base_obj = [v.co.copy() for v in body_mesh.data.vertices]
    base_rig = [obj_to_rig @ c for c in base_obj]
    bust_scale = 0.7 if is_male else 1.0

    def _compute_delta(morph_name: str, co: Vector) -> Vector:
        # Filtre anti-bras strict sur toutes les déformations tronc/bassin
        if abs(co.x) > torso_max_x:
            return Vector((0.0, 0.0, 0.0))

        # --- Poitrine (7) ---
        if morph_name.startswith(("Body_Bust_", "Body_Breast")):
            d_l = (co - bust_l).length
            d_r = (co - bust_r).length
            center = bust_l if d_l <= d_r else bust_r
            dist = min(d_l, d_r)
            if (co.y - chest_p.y) * forward_sign <= 0.005:
                return Vector((0.0, 0.0, 0.0))
            w = compute_gaussian_weight(dist, 0.085, 1.0) * bust_scale
            if w <= 0.002:
                return Vector((0.0, 0.0, 0.0))
            rel = co - center
            out_dir = rel.normalized() if rel.length > 1e-4 else Vector((0.0, forward_sign, 0.0))
            fwd = Vector((0.0, forward_sign, 0.0))
            side_sign = 1.0 if center.x >= 0.0 else -1.0
            if morph_name == "Body_Bust_Incr":
                return (out_dir * 0.016 + fwd * 0.026) * w
            if morph_name == "Body_Bust_Decr":
                return (out_dir * -0.012 + fwd * -0.020) * w
            if morph_name == "Body_BreastHeight_Up":
                return Vector((0.0, 0.0, 0.024)) * w
            if morph_name == "Body_BreastHeight_Down":
                return Vector((0.0, 0.0, -0.026)) * w
            if morph_name == "Body_BreastDist_Incr":
                return Vector((side_sign * 0.018, 0.0, 0.0)) * w
            if morph_name == "Body_BreastDist_Decr":
                return Vector((-side_sign * 0.016, 0.0, 0.0)) * w
            if morph_name == "Body_BreastPoint_Incr":
                return fwd * 0.024 * compute_gaussian_weight(dist, 0.055, 1.0) * bust_scale

        # --- Torse & taille (3) ---
        if morph_name in ("Body_Waist_Incr", "Body_Waist_Decr", "Body_TorsoDepth_Incr"):
            z_band = compute_gaussian_weight(abs(co.z - waist_z), 0.095, 1.0)
            if z_band <= 0.002:
                return Vector((0.0, 0.0, 0.0))
            if morph_name == "Body_Waist_Incr":
                return Vector((co.x * 0.22, (co.y - hips_p.y) * 0.14, 0.0)) * z_band
            if morph_name == "Body_Waist_Decr":
                return Vector((-co.x * 0.20, -(co.y - hips_p.y) * 0.12, 0.0)) * z_band
            return Vector((0.0, (co.y - hips_p.y) * 0.24, 0.0)) * z_band

        # --- Hanches (2) ---
        if morph_name in ("Body_Hips_Incr", "Body_Hips_Decr"):
            z_band = compute_gaussian_weight(abs(co.z - (hips_p.z - 0.02)), 0.115, 1.0)
            if z_band <= 0.002:
                return Vector((0.0, 0.0, 0.0))
            amt = 0.24 if morph_name == "Body_Hips_Incr" else -0.16
            return Vector((co.x * amt, (co.y - hips_p.y) * amt * 0.35, 0.0)) * z_band

        # --- Fessiers (2) ---
        if morph_name in ("Body_Buttocks_Incr", "Body_Buttocks_Decr"):
            if (co.y - hips_p.y) * (-forward_sign) <= 0.005:
                return Vector((0.0, 0.0, 0.0))
            dist = min((co - glute_l).length, (co - glute_r).length)
            w = compute_gaussian_weight(dist, 0.105, 1.0)
            if w <= 0.002:
                return Vector((0.0, 0.0, 0.0))
            sgn = 1.0 if morph_name == "Body_Buttocks_Incr" else -0.7
            return Vector((co.x * 0.08 * sgn, -forward_sign * 0.036 * sgn, -0.005 * sgn)) * w

        # --- Cuisses (2) ---
        if morph_name in ("Body_Thighs_Incr", "Body_Thighs_Decr"):
            thigh_z = hips_p.z - 0.19
            if co.z > hips_p.z - 0.01 or co.z < thigh_z - 0.24:
                return Vector((0.0, 0.0, 0.0))
            z_band = compute_gaussian_weight(abs(co.z - thigh_z), 0.14, 1.0)
            tx = thigh_l_x if (abs(co.x - thigh_l_x) <= abs(co.x - thigh_r_x)) else thigh_r_x
            radial = Vector((co.x - tx, co.y - hips_p.y, 0.0))
            amt = 0.22 if morph_name == "Body_Thighs_Incr" else -0.15
            return radial * amt * z_band

        # --- Ventre & bassin (2) ---
        if morph_name == "Body_Stomach_Incr":
            if (co.y - hips_p.y) * forward_sign <= 0.005:
                return Vector((0.0, 0.0, 0.0))
            w = compute_gaussian_weight((co - stomach_p).length, 0.11, 1.0)
            return Vector((0.0, forward_sign * 0.032, 0.0)) * w

        if morph_name == "Body_Pelvis_Curve_Incr":
            if (co.y - hips_p.y) * forward_sign <= 0.005:
                return Vector((0.0, 0.0, 0.0))
            w = compute_gaussian_weight((co - pelvis_p).length, 0.075, 1.0)
            return Vector((0.0, forward_sign * 0.018, -0.008)) * w

        return Vector((0.0, 0.0, 0.0))

    created: list[str] = []
    for morph_name in SCULPTED_BODY_MORPH_NAMES:
        if morph_name in sk_blocks:
            body_mesh.shape_key_remove(sk_blocks[morph_name])
        sk = body_mesh.shape_key_add(name=morph_name, from_mix=False)
        sk.value = 0.0
        max_disp = 0.0
        for vi in range(len(base_obj)):
            if vi in skin_verts:
                d_rig = _compute_delta(morph_name, base_rig[vi])
                if d_rig.length_squared > 1e-10:
                    d_len = d_rig.length
                    if d_len > max_disp:
                        max_disp = d_len
                    sk.data[vi].co = rig_to_obj @ (base_rig[vi] + d_rig)
                    continue
            sk.data[vi].co = base_obj[vi]
        if max_disp > 1e-4:
            created.append(morph_name)
        else:
            body_mesh.shape_key_remove(sk)

    print(f"[blender_vrm_worker] Added {len(created)} sculpted Body_* morphs on {body_mesh.name}", flush=True)
    return created


def clean_vroid_painted_underwear_rgba(arr: Any) -> tuple[Any, int]:
    """Supprime les sous-vêtements sombres peints sur une texture peau RGBA (H, W, 4) par diffusion lisse."""
    import numpy as np

    is_uint8 = arr.dtype == np.uint8
    work = arr.astype(np.float32) / (255.0 if is_uint8 else 1.0)
    h, w, _ = work.shape
    rgb = work[:, :, :3]
    alpha = work[:, :, 3]

    lum = rgb[:, :, 0] * 0.299 + rgb[:, :, 1] * 0.587 + rgb[:, :, 2] * 0.114
    max_c = rgb.max(axis=2)
    min_c = rgb.min(axis=2)
    sat = (max_c - min_c) / np.maximum(max_c, 1e-4)

    skin_sample_mask = (alpha > 0.5) & (lum > 0.62) & (rgb[:, :, 0] >= rgb[:, :, 2] - 0.04)
    if int(skin_sample_mask.sum()) < 64:
        return arr, 0

    med_rgb = np.median(rgb[skin_sample_mask], axis=0).astype(np.float32)
    med_lum = float(med_rgb[0] * 0.299 + med_rgb[1] * 0.587 + med_rgb[2] * 0.114)

    # Masque des sous-vêtements peints sombres / bords gris d'antialiasing
    mask = (alpha > 0.5) & ((lum < 0.48) | (((med_lum - lum) > 0.30) & (sat < 0.35)))
    raw_count = int(mask.sum())
    if raw_count == 0:
        return arr, 0

    # Dilatation 3x3 x 4 passes pour avaler les franges grises
    for _ in range(4):
        padded = np.pad(mask, 1, mode="edge")
        dil = padded[1:-1, 1:-1].copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                dil |= padded[1 + dy : h + 1 + dy, 1 + dx : w + 1 + dx]
        mask = dil & (alpha > 0.5)

    # Inpainting basse résolution (8x) puis relaxation Laplacienne haute résolution
    valid = ~mask & (alpha > 0.5)
    out_rgb = rgb.copy()
    out_rgb[mask] = med_rgb

    scale = 8 if min(h, w) >= 256 else 1
    sh = max(1, h // scale)
    sw = max(1, w // scale)
    if scale > 1:
        # Moyenne de blocs sur pixels valides
        bh = sh * scale
        bw = sw * scale
        v_sub = valid[:bh, :bw].reshape(sh, scale, sw, scale)
        c_sub = rgb[:bh, :bw].reshape(sh, scale, sw, scale, 3)
        v_cnt = v_sub.sum(axis=(1, 3))
        c_sum = (c_sub * v_sub[..., None]).sum(axis=(1, 3))
        low_valid = v_cnt > 0
        low_rgb = np.where(low_valid[..., None], c_sum / np.maximum(v_cnt[..., None], 1), med_rgb)
        low_mask = ~low_valid
        for _ in range(40):
            if not low_mask.any():
                break
            p_rgb = np.pad(low_rgb, ((1, 1), (1, 1), (0, 0)), mode="edge")
            avg = (
                p_rgb[:-2, 1:-1] + p_rgb[2:, 1:-1] + p_rgb[1:-1, :-2] + p_rgb[1:-1, 2:]
            ) * 0.25
            low_rgb[low_mask] = avg[low_mask]
        # Upsample bilinéaire simple via indices numpy
        yi = np.linspace(0, sh - 1, h)
        xi = np.linspace(0, sw - 1, w)
        y0 = np.floor(yi).astype(np.int32)
        x0 = np.floor(xi).astype(np.int32)
        y1 = np.minimum(y0 + 1, sh - 1)
        x1 = np.minimum(x0 + 1, sw - 1)
        wy = (yi - y0)[:, None, None]
        wx = (xi - x0)[None, :, None]
        up = (
            low_rgb[y0[:, None], x0[None, :]] * (1.0 - wy) * (1.0 - wx)
            + low_rgb[y0[:, None], x1[None, :]] * (1.0 - wy) * wx
            + low_rgb[y1[:, None], x0[None, :]] * wy * (1.0 - wx)
            + low_rgb[y1[:, None], x1[None, :]] * wy * wx
        )
        out_rgb[mask] = up[mask]

    # Relaxation Laplacienne fine sur le masque uniquement (garde la peau hors-masque 100% intacte)
    iters = 25 if min(h, w) >= 256 else 40
    for _ in range(iters):
        p_rgb = np.pad(out_rgb, ((1, 1), (1, 1), (0, 0)), mode="edge")
        avg = (
            p_rgb[:-2, 1:-1] + p_rgb[2:, 1:-1] + p_rgb[1:-1, :-2] + p_rgb[1:-1, 2:]
        ) * 0.25
        out_rgb[mask] = avg[mask]

    result = work.copy()
    result[:, :, :3] = np.clip(out_rgb, 0.0, 1.0)
    if is_uint8:
        return (result * 255.0 + 0.5).astype(np.uint8), int(mask.sum())
    return result.astype(np.float32), int(mask.sum())


def _repair_body_skin_alpha_holes(meshes: list[bpy.types.Object]) -> int:
    """Répare les pixels transparents (`alpha < 0.5`) des textures peau corps via repair_vrm_skin_alpha."""
    import numpy as np

    try:
        from repair_vrm_skin_alpha import is_body_skin_material_name, repair_skin_alpha_holes_rgba
    except Exception:
        return 0

    seen_imgs: set[int] = set()
    total_repaired_px = 0
    for obj in meshes:
        if obj is None or obj.type != "MESH":
            continue
        for mat in obj.data.materials:
            if mat is None or not is_body_skin_material_name(mat.name):
                continue
            nt = getattr(mat, "node_tree", None)
            if not nt:
                continue
            for node in nt.nodes:
                if node.type != "TEX_IMAGE" or node.image is None:
                    continue
                img = node.image
                if img.as_pointer() in seen_imgs:
                    continue
                seen_imgs.add(img.as_pointer())
                w, h = img.size[0], img.size[1]
                if w <= 0 or h <= 0:
                    continue
                buf = np.empty(w * h * 4, dtype=np.float32)
                img.pixels.foreach_get(buf)
                arr = buf.reshape((h, w, 4))
                if float((arr[:, :, 3] < 0.5).mean()) < 0.002:
                    continue
                repaired, px_count = repair_skin_alpha_holes_rgba(arr)
                if px_count > 0:
                    img.pixels.foreach_set(repaired.ravel())
                    img.update()
                    try:
                        img.pack()
                    except Exception:
                        pass
                    total_repaired_px += px_count
                    print(f"[blender_vrm_worker] Repaired {px_count} alpha hole px on {img.name} ({w}x{h})", flush=True)
    return total_repaired_px


def _apply_uniform_body_skin(all_meshes: list[bpy.types.Object], body_meshes: list[bpy.types.Object]) -> int:
    """Remplace les textures corps par une peau unie raccordée à Face_00_SKIN."""
    import numpy as np

    try:
        from repair_vrm_skin_alpha import (
            extract_face_skin_rgb,
            is_body_skin_material_name,
            is_face_skin_material_name,
            make_uniform_body_skin_rgba,
        )
    except Exception:
        return 0

    face_rgb = None
    for obj in all_meshes:
        if obj is None or obj.type != "MESH":
            continue
        for mat in obj.data.materials:
            if mat is None or not is_face_skin_material_name(mat.name) or not getattr(mat, "node_tree", None):
                continue
            for node in mat.node_tree.nodes:
                if node.type != "TEX_IMAGE" or node.image is None:
                    continue
                img = node.image
                w, h = img.size[0], img.size[1]
                if w <= 0 or h <= 0:
                    continue
                buf = np.empty(w * h * 4, dtype=np.float32)
                img.pixels.foreach_get(buf)
                face_rgb = extract_face_skin_rgb(buf.reshape((h, w, 4)))
                if face_rgb is not None:
                    break
            if face_rgb is not None:
                break
        if face_rgb is not None:
            break
    if face_rgb is None:
        face_rgb = np.array([0.96, 0.87, 0.83], dtype=np.float32)

    seen_imgs: set[int] = set()
    total_px = 0
    for obj in body_meshes:
        if obj is None or obj.type != "MESH":
            continue
        for mat in obj.data.materials:
            if mat is None or not is_body_skin_material_name(mat.name) or not getattr(mat, "node_tree", None):
                continue
            for node in mat.node_tree.nodes:
                if node.type != "TEX_IMAGE" or node.image is None:
                    continue
                img = node.image
                if img.as_pointer() in seen_imgs:
                    continue
                seen_imgs.add(img.as_pointer())
                w, h = img.size[0], img.size[1]
                if w <= 0 or h <= 0:
                    continue
                buf = np.empty(w * h * 4, dtype=np.float32)
                img.pixels.foreach_get(buf)
                uni, px_count = make_uniform_body_skin_rgba(buf.reshape((h, w, 4)), face_rgb)
                img.pixels.foreach_set(uni.ravel())
                img.update()
                try:
                    img.pack()
                except Exception:
                    pass
                total_px += px_count
                print(f"[blender_vrm_worker] Applied uniform body skin ({px_count} px) on {img.name}", flush=True)
    return total_px


def _clean_body_skin_painted_underwear(meshes: list[bpy.types.Object]) -> int:
    """Nettoie les textures images `Body_00_SKIN` des meshes cibles et les repack dans le .blend/.vrm."""
    import numpy as np

    seen_imgs: set[int] = set()
    total_cleaned_px = 0
    for obj in meshes:
        if obj is None or obj.type != "MESH":
            continue
        for mat in obj.data.materials:
            if mat is None or not getattr(mat, "node_tree", None):
                continue
            mlow = mat.name.lower()
            if "body_00_skin" not in mlow and ("skin" not in mlow or "face" in mlow or "hair" in mlow):
                continue
            for node in mat.node_tree.nodes:
                if node.type != "TEX_IMAGE" or node.image is None:
                    continue
                img = node.image
                if img.as_pointer() in seen_imgs:
                    continue
                seen_imgs.add(img.as_pointer())
                w, h = img.size[0], img.size[1]
                if w <= 0 or h <= 0:
                    continue
                buf = np.empty(w * h * 4, dtype=np.float32)
                img.pixels.foreach_get(buf)
                arr = buf.reshape((h, w, 4))
                cleaned, px_count = clean_vroid_painted_underwear_rgba(arr)
                if px_count > 0:
                    img.pixels.foreach_set(cleaned.ravel())
                    img.update()
                    try:
                        img.pack()
                    except Exception:
                        pass
                    total_cleaned_px += px_count
                    print(f"[blender_vrm_worker] Cleaned {px_count} painted underwear px on {img.name} ({w}x{h})", flush=True)
    return total_cleaned_px


def generate_subtle_skin_micro_normal_rgba(
    size: int = 256,
    seed: int = 42,
    strength: float = 0.14,
) -> Any:
    """Génère une normal map tangente tileable (size, size, 4) uint8 pour micro-pores peau."""
    import numpy as np

    s = max(16, int(size))
    rng = np.random.default_rng(int(seed))

    # Bruit multi-échelle lissé périodiquement (tileable via np.roll)
    fine = rng.standard_normal((s, s)).astype(np.float32)
    mid = rng.standard_normal((s, s)).astype(np.float32)
    for _ in range(1):
        fine = (
            fine * 4.0
            + np.roll(fine, 1, axis=0)
            + np.roll(fine, -1, axis=0)
            + np.roll(fine, 1, axis=1)
            + np.roll(fine, -1, axis=1)
        ) / 8.0
    for _ in range(4):
        mid = (
            mid * 4.0
            + np.roll(mid, 1, axis=0)
            + np.roll(mid, -1, axis=0)
            + np.roll(mid, 1, axis=1)
            + np.roll(mid, -1, axis=1)
        ) / 8.0

    # Normalisation RMS pour un comportement indépendant de size
    fine /= max(float(fine.std()), 1e-6)
    mid /= max(float(mid.std()), 1e-6)
    height = 0.65 * fine + 0.35 * mid

    # Différences finies centrées périodiques
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5

    st = float(strength)
    nx = -dx * st
    ny = -dy * st
    nz = np.ones_like(height, dtype=np.float32)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len

    rgba = np.empty((s, s, 4), dtype=np.uint8)
    rgba[:, :, 0] = np.clip((nx * 0.5 + 0.5) * 255.0, 0.0, 255.0).astype(np.uint8)
    rgba[:, :, 1] = np.clip((ny * 0.5 + 0.5) * 255.0, 0.0, 255.0).astype(np.uint8)
    rgba[:, :, 2] = np.clip((nz * 0.5 + 0.5) * 255.0, 0.0, 255.0).astype(np.uint8)
    rgba[:, :, 3] = 255
    return rgba


def _enhance_body_skin_pbr(
    meshes: list[bpy.types.Object],
    roughness: float = 0.44,
    normal_strength: float = 0.16,
) -> int:
    """Enrichit les matériaux peau Principled BSDF avec une micro-normal map tileable et roughness PBR."""
    import numpy as np

    excluded = ("outline", "cloth", "eye", "hair", "brow", "lash", "mouth", "teeth", "tongue")
    seen_mats: set[int] = set()
    micro_img = None
    enhanced = 0

    for obj in meshes:
        if obj is None or obj.type != "MESH":
            continue
        for mat in obj.data.materials:
            if mat is None or mat.as_pointer() in seen_mats:
                continue
            seen_mats.add(mat.as_pointer())
            mlow = mat.name.lower()
            if not ("skin" in mlow or "body_00" in mlow or "m_body" in mlow or "femalepbr" in mlow or "sukkub" in mlow):
                continue
            if any(tok in mlow for tok in excluded):
                continue
            if not getattr(mat, "use_nodes", False) or not getattr(mat, "node_tree", None):
                continue

            nt = mat.node_tree
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue

            changed = False
            rough_in = bsdf.inputs.get("Roughness")
            if rough_in is not None and not rough_in.is_linked:
                rough_in.default_value = float(roughness)
                changed = True

            norm_in = bsdf.inputs.get("Normal")
            if norm_in is not None and not norm_in.is_linked:
                if micro_img is None:
                    existing = bpy.data.images.get("LBG_SkinMicroNormal")
                    if existing is not None and existing.size[0] == 256 and existing.size[1] == 256:
                        micro_img = existing
                    else:
                        micro_img = bpy.data.images.new("LBG_SkinMicroNormal", width=256, height=256, alpha=True)
                        rgba_u8 = generate_subtle_skin_micro_normal_rgba(size=256, seed=42, strength=0.14)
                        micro_img.pixels.foreach_set((rgba_u8.astype(np.float32) / 255.0).ravel())
                        try:
                            micro_img.colorspace_settings.name = "Non-Color"
                        except Exception:
                            pass
                        micro_img.update()
                        try:
                            micro_img.pack()
                        except Exception:
                            pass

                tex_node = nt.nodes.get("LBG_SkinMicroNormalTex")
                if tex_node is None:
                    tex_node = nt.nodes.new(type="ShaderNodeTexImage")
                    tex_node.name = "LBG_SkinMicroNormalTex"
                    tex_node.image = micro_img
                nmap_node = nt.nodes.get("LBG_SkinMicroNormalMap")
                if nmap_node is None:
                    nmap_node = nt.nodes.new(type="ShaderNodeNormalMap")
                    nmap_node.name = "LBG_SkinMicroNormalMap"
                nmap_node.inputs["Strength"].default_value = float(normal_strength)
                nt.links.new(tex_node.outputs["Color"], nmap_node.inputs["Color"])
                nt.links.new(nmap_node.outputs["Normal"], norm_in)
                changed = True

            if changed:
                enhanced += 1
                print(f"[blender_vrm_worker] Enhanced skin PBR on material {mat.name}", flush=True)

    return enhanced


def _transfer_runtime_shapekeys_to_proxy(
    human: bpy.types.Object,
    proxy_obj: bpy.types.Object,
    bs_names: list[str],
) -> int:
    """Transfère les shape keys `Body_*` évalués via `HumanService.refit` vers un proxy corps."""
    from bl_ext.blender_org.mpfb.services.humanservice import HumanService

    sk_human = getattr(human.data, "shape_keys", None)
    if not sk_human or not sk_human.key_blocks:
        return 0
    valid_names = [n for n in bs_names if n in sk_human.key_blocks]
    if not valid_names:
        return 0

    for kb in sk_human.key_blocks:
        kb.value = 0.0
    HumanService.refit(human)
    basis_coords = [v.co.copy() for v in proxy_obj.data.vertices]

    target_coords: dict[str, list[Vector]] = {}
    for bs_name in valid_names:
        kb = sk_human.key_blocks[bs_name]
        kb.value = 1.0
        HumanService.refit(human)
        target_coords[bs_name] = [v.co.copy() for v in proxy_obj.data.vertices]
        kb.value = 0.0
    HumanService.refit(human)

    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = proxy_obj
    proxy_obj.select_set(True)
    if proxy_obj.data.shape_keys:
        try:
            bpy.ops.object.shape_key_remove(all=True)
        except Exception:
            pass

    for idx, co in enumerate(basis_coords):
        proxy_obj.data.vertices[idx].co = co
    proxy_obj.data.update()

    basis_sk = proxy_obj.shape_key_add(name="Basis", from_mix=False)
    for idx, co in enumerate(basis_coords):
        basis_sk.data[idx].co = co

    transferred = 0
    for bs_name in valid_names:
        coords = target_coords[bs_name]
        if len(coords) != len(proxy_obj.data.vertices):
            continue
        sk = proxy_obj.shape_key_add(name=bs_name, from_mix=False)
        sk.value = 0.0
        for idx, co in enumerate(coords):
            sk.data[idx].co = co
        transferred += 1
    return transferred


def _apply_armature_tpose_preserving_shapekeys(obj: bpy.types.Object, rig: bpy.types.Object) -> None:
    """Applique la déformation T-Pose de l'Armature en préservant les shape keys si présentes."""
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    arm_mod = next((m for m in obj.modifiers if m.type == "ARMATURE"), None)
    if not arm_mod:
        return
    arm_mod.show_viewport = True
    arm_mod.show_render = True

    sk_data = getattr(obj.data, "shape_keys", None)
    if not sk_data or len(sk_data.key_blocks) <= 1:
        try:
            bpy.ops.object.modifier_apply(modifier=arm_mod.name)
            new_mod = obj.modifiers.new(name="Armature", type="ARMATURE")
            new_mod.object = rig
        except Exception as exc:
            print(f"[blender_vrm_worker] Warn apply T-pose on {obj.name}: {exc}")
        return

    try:
        key_names = [kb.name for kb in sk_data.key_blocks]
        basis_name = key_names[0]
        other_names = key_names[1:]

        for kb in sk_data.key_blocks:
            kb.value = 0.0

        depsgraph = bpy.context.evaluated_depsgraph_get()
        depsgraph.update()
        eval_obj = obj.evaluated_get(depsgraph)
        eval_mesh = eval_obj.to_mesh()
        basis_coords = [v.co.copy() for v in eval_mesh.vertices]
        eval_obj.to_mesh_clear()

        key_coords: dict[str, list[Vector]] = {}
        for kb_name in other_names:
            kb = sk_data.key_blocks[kb_name]
            kb.value = 1.0
            depsgraph.update()
            eval_obj = obj.evaluated_get(depsgraph)
            eval_mesh = eval_obj.to_mesh()
            key_coords[kb_name] = [v.co.copy() for v in eval_mesh.vertices]
            eval_obj.to_mesh_clear()
            kb.value = 0.0

        if len(basis_coords) != len(obj.data.vertices):
            raise RuntimeError(
                f"Compte de sommets incompatible en T-Pose sur {obj.name} "
                f"({len(basis_coords)} vs {len(obj.data.vertices)})"
            )

        obj.modifiers.remove(arm_mod)
        bpy.ops.object.shape_key_remove(all=True)

        for idx, co in enumerate(basis_coords):
            obj.data.vertices[idx].co = co
        obj.data.update()

        basis_sk = obj.shape_key_add(name=basis_name, from_mix=False)
        for idx, co in enumerate(basis_coords):
            basis_sk.data[idx].co = co

        for kb_name in other_names:
            sk = obj.shape_key_add(name=kb_name, from_mix=False)
            sk.value = 0.0
            coords = key_coords[kb_name]
            for idx, co in enumerate(coords):
                sk.data[idx].co = co

        new_mod = obj.modifiers.new(name="Armature", type="ARMATURE")
        new_mod.object = rig
    except Exception as exc:
        print(f"[blender_vrm_worker] Warn apply T-pose with shapekeys on {obj.name}: {exc}")


# Presets de tenues complètes CC0 basés sur les vrais packs MakeHuman installés
OUTFIT_PRESETS: dict[str, dict[str, list[str]]] = {
    "casual_female": {
        "clothes": ["Female casualsuit01", "Toigo ankle boots female"],
    },
    "casual_male": {
        "clothes": ["Male casualsuit01", "Toigo ankle boots male"],
    },
    "sport_cyber": {
        "clothes": ["Female sportsuit01", "Shoes06"],
    },
    "elegant_female": {
        "clothes": ["Toigo female suit", "Toigo ankle boots female"],
    },
    "elegant_male": {
        "clothes": ["Toigo male suit tie and jacket", "Shoes02"],
    },
    "street_tech": {
        "clothes": ["Toigo basic tucked t-shirt", "Toigo wool pants", "Toigo ankle boots male"],
    },
    "anime_casual": {
        "clothes": ["Toigo turtleneck halter top", "Toigo wool pants", "Toigo ankle boots female"],
    },
    "tactical_suit": {
        "clothes": ["Male casualsuit01", "Shoes06"],
    },
}


def _mode_list_mpfb_assets() -> dict[str, Any]:
    from bl_ext.blender_org.mpfb.services.assetservice import AssetService
    from bl_ext.blender_org.mpfb.services.locationservice import LocationService

    AssetService.update_all_asset_lists()
    target_categories: dict[str, int] = {}
    try:
        targets_root = Path(LocationService.get_mpfb_data("targets"))
        if targets_root.is_dir():
            for entry in sorted(targets_root.iterdir()):
                if entry.is_dir() and not entry.name.startswith("_"):
                    target_categories[entry.name] = len(list(entry.rglob("*.target*")))
    except Exception as exc:
        print(f"[blender_vrm_worker] Warn scan target_categories: {exc}")

    skins_sorted = sorted(AssetService.get_asset_list("skins").keys())
    proxies_sorted = sorted(AssetService.get_asset_list("proxymeshes").keys())
    anatomy_proxies = [
        p for p in proxies_sorted if any(kw in p.lower() for kw in ANATOMY_PROXY_KEYWORDS)
    ]
    anatomy_skins = [s for s in skins_sorted if "genital" in s.lower()]

    return {
        "system_assets_installed": AssetService.system_assets_pack_is_installed(),
        "hair": sorted(AssetService.get_asset_list("hair").keys()),
        "clothes": sorted(AssetService.get_asset_list("clothes").keys()),
        "skins": skins_sorted,
        "eyebrows": sorted(AssetService.get_asset_list("eyebrows").keys()),
        "eyelashes": sorted(AssetService.get_asset_list("eyelashes").keys()),
        "proxymeshes": proxies_sorted,
        "anatomy_proxies": anatomy_proxies,
        "anatomy_skins": anatomy_skins,
        "local_anatomy_assets": list_local_anatomy_assets(),
        "outfit_presets": list(OUTFIT_PRESETS.keys()),
        "rigs_supported": ["game_engine", "game_engine_with_breast"],
        "export_profiles": list(EXPORT_PROFILES),
        "anatomy_runtime_morphs": sorted(STUDIO_HD_RUNTIME_TARGETS.keys()),
        "target_categories": target_categories,
    }


def _mode_create_mpfb(cfg: dict[str, Any]) -> dict[str, Any]:
    from bl_ext.blender_org.mpfb.services.assetservice import AssetService
    from bl_ext.blender_org.mpfb.services.humanservice import HumanService
    from bl_ext.blender_org.mpfb.services.locationservice import LocationService
    from bl_ext.blender_org.mpfb.services.targetservice import TargetService

    _clear_scene()
    AssetService.update_all_asset_lists()

    profile_opts = resolve_export_profile_options(cfg)
    rig_name = str(profile_opts["rig_name"])
    targets_root = Path(LocationService.get_mpfb_data("targets"))

    name = str(cfg.get("name") or "LBG_Character").strip()
    macro = TargetService.get_default_macro_info_dict()
    for key in ("gender", "age", "muscle", "weight", "proportions", "cupsize", "firmness"):
        if key in cfg and cfg[key] is not None:
            macro[key] = max(0.0, min(1.0, float(cfg[key])))
    # Maintenir height=0.5 pour un alignement rig/mesh au millimètre, puis appliquer la stature demandée uniformément
    desired_height_param = max(0.0, min(1.0, float(cfg.get("height", 0.5) if cfg.get("height") is not None else 0.5)))
    macro["height"] = 0.5

    is_male = macro.get("gender", 0.5) >= 0.5

    # 1. Créer le basemesh MPFB2 + rig game_engine (53 os) ou game_engine_with_breast (55 os)
    # CRITIQUE : feet_on_ground=False ici pour que le mesh et le rig partagent EXACTEMENT le même repère
    # (sinon MPFB2 décale le mesh de +0.82m sans décaler le rig !). On remontera rig+meshes ensemble à Z=0 après T-Pose.
    human = HumanService.create_human(
        mask_helpers=True,
        detailed_helpers=False,
        extra_vertex_groups=True,
        feet_on_ground=False,
        scale=0.1,
        macro_detail_dict=macro,
    )
    rig = HumanService.add_builtin_rig(human, rig_name, import_weights=True)
    # Appliquer les targets anatomiques statiques optionnels AVANT le bake des shape keys
    anatomy_targets = cfg.get("anatomy_targets")
    if isinstance(anatomy_targets, dict) and anatomy_targets:
        loaded_static = 0
        for t_ref, raw_weight in anatomy_targets.items():
            resolved = resolve_anatomy_target_path(str(t_ref), targets_root)
            if resolved is None:
                print(f"[blender_vrm_worker] Warn anatomy_target ignoré (invalide ou absent): {t_ref}")
                continue
            try:
                w = max(0.0, min(1.0, float(raw_weight)))
                TargetService.load_target(human, str(resolved), weight=w)
                loaded_static += 1
            except Exception as exc:
                print(f"[blender_vrm_worker] Warn load anatomy_target {t_ref}: {exc}")
        if loaded_static > 0:
            try:
                HumanService.refit(human)
            except Exception as exc:
                print(f"[blender_vrm_worker] Warn refit after anatomy_targets: {exc}")
    try:
        HumanService.refit(human)
    except Exception as exc:
        print(f"[blender_vrm_worker] Warn refit: {exc}")

    # 2. Appliquer une VRAIE peau haute résolution PBR CC0 (MAKESKIN = 100% compatible glTF/VRM)
    skins_dict = AssetService.get_asset_list("skins")
    skin_pref = str(cfg.get("skin_preset") or "").strip()
    age_val = macro.get("age", 0.5)
    age_tag = "old" if age_val > 0.72 else ("middleage" if age_val > 0.58 else "young")
    gen_tag = "male" if is_male else "female"
    auto_anat_skins = list(DEFAULT_ANATOMY_SKINS_MALE if is_male else DEFAULT_ANATOMY_SKINS_FEMALE) if (profile_opts["anatomy_skin_auto"] and not skin_pref) else []
    skin_candidates = [
        skin_pref,
        *auto_anat_skins,
        f"{age_tag} caucasian {gen_tag}",
        f"young caucasian {gen_tag}",
        "young caucasian female",
    ]
    skin_name, skin_path = _find_asset(skins_dict, skin_candidates)
    if skin_path:
        HumanService.set_character_skin(
            skin_path,
            human,
            skin_type="MAKESKIN",
            material_instances=False,
        )
    # Teinte de peau optionnelle (uniquement si explicitement différente de la valeur neutre par défaut)
    raw_skin_hex = cfg.get("skin_color")
    apply_skin_tint = raw_skin_hex if (raw_skin_hex and raw_skin_hex.lower() not in ("", "#ffffff", "#e6b89c")) else None
    _rename_and_tint_object_materials(human, "Body_00_SKIN", tint_hex=apply_skin_tint)

    equipped_parts: list[str] = [f"Skin:{skin_name or 'default'}"]

    # 2b. Charger un body_proxy optionnel (ex: 'auto', nom MPFB2, ou fichier local assets/anatomy/*.proxy)
    proxy_obj: bpy.types.Object | None = None
    active_proxy_name = ""
    proxy_req = str(profile_opts["body_proxy"] or "").strip()
    if proxy_req:
        proxies_dict = AssetService.get_asset_list("proxymeshes")
        proxy_path_str: str | None = None
        if proxy_req.lower() == "auto":
            cands = list(DEFAULT_ANATOMY_PROXIES_MALE if is_male else DEFAULT_ANATOMY_PROXIES_FEMALE)
            pname, ppath = _find_asset(proxies_dict, cands)
            if ppath:
                active_proxy_name = pname or ""
                proxy_path_str = ppath
        else:
            pname, ppath = _find_asset(proxies_dict, [proxy_req])
            if ppath:
                active_proxy_name = pname or proxy_req
                proxy_path_str = ppath
            else:
                local_px = resolve_local_anatomy_file(proxy_req)
                if local_px is not None and local_px.suffix.lower() == ".proxy":
                    active_proxy_name = local_px.stem
                    proxy_path_str = str(local_px)
        if proxy_path_str:
            try:
                proxy_obj = HumanService.add_mhclo_asset(
                    proxy_path_str,
                    human,
                    asset_type="Proxymeshes",
                    subdiv_levels=0,
                    material_type="NONE",
                    set_up_rigging=True,
                    interpolate_weights=True,
                    import_subrig=False,
                    import_weights=True,
                )
                if proxy_obj is not None:
                    proxy_obj.data.materials.clear()
                    for mat in human.data.materials:
                        proxy_obj.data.materials.append(mat)
                    equipped_parts.append(f"Proxy:{active_proxy_name}")
                    print(f"[blender_vrm_worker] Loaded body_proxy={active_proxy_name} verts={len(proxy_obj.data.vertices)}", flush=True)
            except Exception as exc:
                print(f"[blender_vrm_worker] Warn load body_proxy {proxy_req}: {exc}", flush=True)
                proxy_obj = None
                active_proxy_name = ""
        else:
            print(f"[blender_vrm_worker] Warn body_proxy introuvable: {proxy_req}", flush=True)

    # 2c. Bake des targets statiques sur human + transfert rapide des shape keys Body_* vers proxy_obj
    # (exécuté AVANT d'équiper vêtements/cheveux pour éviter 33 refits inutiles sur les vêtements !)
    if proxy_obj is not None:
        if human.data.shape_keys:
            try:
                TargetService.bake_targets(human)
            except Exception as exc:
                print(f"[blender_vrm_worker] Warn TargetService.bake_targets (pre-proxy): {exc}", flush=True)
            if human.data.shape_keys:
                try:
                    bpy.ops.object.select_all(action="DESELECT")
                    bpy.context.view_layer.objects.active = human
                    human.select_set(True)
                    bpy.ops.object.shape_key_remove(all=True, apply_mix=True)
                except Exception as exc:
                    print(f"[blender_vrm_worker] Warn shape_key_remove (pre-proxy): {exc}", flush=True)
        if profile_opts["export_body_shapekeys"]:
            loaded_rt_names: list[str] = []
            for bs_name in STUDIO_HD_RUNTIME_TARGETS:
                full_path = resolve_anatomy_target_path(bs_name, targets_root)
                if full_path is None:
                    continue
                try:
                    TargetService.load_target(human, str(full_path), weight=0.0, name=bs_name)
                    loaded_rt_names.append(bs_name)
                except Exception as exc:
                    print(f"[blender_vrm_worker] Warn load runtime target {bs_name}: {exc}", flush=True)
            transferred = _transfer_runtime_shapekeys_to_proxy(human, proxy_obj, loaded_rt_names)
            print(f"[blender_vrm_worker] Transferred {transferred}/{len(STUDIO_HD_RUNTIME_TARGETS)} Body_* shape keys to proxy {active_proxy_name}", flush=True)
            # Remettre human sans shape keys résiduelles pour équiper les vêtements sur la Basis propre
            try:
                bpy.ops.object.select_all(action="DESELECT")
                bpy.context.view_layer.objects.active = human
                human.select_set(True)
                bpy.ops.object.shape_key_remove(all=True, apply_mix=True)
            except Exception:
                pass

    def _equip(cat: str, asset_type: str, prefs: list[str], mat_prefix: str, tint: str | None = None, alpha: bool = False) -> None:
        adict = AssetService.get_asset_list(cat)
        aname, apath = _find_asset(adict, prefs)
        if not apath:
            return
        try:
            obj = HumanService.add_mhclo_asset(
                apath,
                human,
                asset_type=asset_type,
                subdiv_levels=0,
                material_type="MAKESKIN",
                set_up_rigging=True,
                interpolate_weights=True,
                import_subrig=False,
                import_weights=True,
            )
            if obj is not None:
                _rename_and_tint_object_materials(obj, mat_prefix, tint_hex=tint, alpha_mask=alpha)
                equipped_parts.append(f"{cat}:{aname}")
        except Exception as exc:
            print(f"[blender_vrm_worker] Warn equip {cat}/{aname}: {exc}")

    # 3. Équiper Yeux 3D (Low-poly = sphère unique iris net sans cornée laiteuse), Sourcils, Cils et Dents CC0
    _equip("eyes", "Eyes", ["Low-poly", "High-poly"], "EyeIris_00_EYE")
    _equip("eyebrows", "Eyebrows", [cfg.get("eyebrows") or ("Eyebrow008" if is_male else "Eyebrow004")], "FaceBrow_00_FACE", alpha=True)
    _equip("eyelashes", "Eyelashes", ["Eyelashes02", "Eyelashes01"], "FaceEyelash_00_FACE", alpha=True)
    _equip("teeth", "Teeth", ["Teeth base"], "FaceMouth_00_FACE")

    # 4. Équiper une VRAIE Coiffure 3D CC0
    if cfg.get("include_hair", True):
        hair_pref = str(cfg.get("hair_preset") or "").strip()
        default_hair = ["Short04", "Cortu short messy hair", "Short02"] if is_male else ["Toigo blunt bob with bangs", "Ponytail01", "Learning anime hair", "Long01"]
        hair_hex = cfg.get("hair_color")
        hair_tint = hair_hex if (hair_hex and hair_hex.lower() not in ("", "#ffffff", "#1e293b")) else None
        _equip("hair", "Hair", [hair_pref, *default_hair], "Hair_00_HAIR", tint=hair_tint, alpha=True)

    # 5. Équiper de VRAIS Vêtements & Chaussures 3D CC0
    outfit_style = str(cfg.get("outfit_style") or "").strip().lower()
    if outfit_style != "none":
        # Mapping rétrocompatible avec les anciens noms d'outfits
        compat_map = {
            "cyber_suit": "sport_cyber" if not is_male else "street_tech",
            "tactical_armor": "casual_male" if is_male else "casual_female",
            "tunic_mmo": "street_tech" if is_male else "anime_casual",
            "": "casual_male" if is_male else "casual_female",
        }
        preset_key = compat_map.get(outfit_style, outfit_style)
        clothes_list = list(cfg.get("clothes_list") or OUTFIT_PRESETS.get(preset_key, OUTFIT_PRESETS["casual_male" if is_male else "casual_female"])["clothes"])

        top_hex = cfg.get("top_color")
        top_tint = top_hex if (top_hex and top_hex.lower() not in ("", "#ffffff", "#1e3a5f")) else None
        bottom_hex = cfg.get("bottom_color")
        bottom_tint = bottom_hex if (bottom_hex and bottom_hex.lower() not in ("", "#ffffff", "#111827")) else None

        for idx_c, cname in enumerate(clothes_list):
            low = cname.lower()
            if "shoe" in low or "boot" in low or "flat" in low:
                prefix = f"Shoes_{idx_c:02d}_CLOTH"
                ctint = None
            elif "pant" in low or "skirt" in low or "jean" in low:
                prefix = f"Bottoms_{idx_c:02d}_CLOTH"
                ctint = bottom_tint
            else:
                prefix = f"Tops_{idx_c:02d}_CLOTH"
                ctint = top_tint
            _equip("clothes", "Clothes", [cname], prefix, tint=ctint)

    # 5b. Charger un attachment anatomique local optionnel (.mhclo / .glb) depuis assets/anatomy/
    active_attachment_name = ""
    attach_req = str(profile_opts["anatomy_attachment"] or "").strip()
    if attach_req:
        attach_path = resolve_local_anatomy_file(attach_req)
        if attach_path is None:
            print(f"[blender_vrm_worker] Warn anatomy_attachment introuvable: {attach_req}", flush=True)
        elif attach_path.suffix.lower() == ".mhclo":
            try:
                att_obj = HumanService.add_mhclo_asset(
                    str(attach_path),
                    human,
                    asset_type="Clothes",
                    subdiv_levels=0,
                    material_type="MAKESKIN",
                    set_up_rigging=True,
                    interpolate_weights=True,
                    import_subrig=False,
                    import_weights=True,
                )
                if att_obj is not None:
                    if not att_obj.data.materials and human.data.materials:
                        for mat in human.data.materials:
                            att_obj.data.materials.append(mat)
                    active_attachment_name = attach_path.name
                    equipped_parts.append(f"Anatomy:{active_attachment_name}")
            except Exception as exc:
                print(f"[blender_vrm_worker] Warn load anatomy_attachment .mhclo {attach_req}: {exc}", flush=True)
        elif attach_path.suffix.lower() in (".glb", ".gltf"):
            try:
                before_objs = set(bpy.data.objects)
                bpy.ops.import_scene.gltf(filepath=str(attach_path))
                new_meshes = [o for o in bpy.data.objects if o not in before_objs and o.type == "MESH"]
                pelvis_bone = next((b.name for b in rig.data.bones if "pelvis" in b.name.lower() or "hips" in b.name.lower()), None)
                for nm in new_meshes:
                    if pelvis_bone:
                        nm.parent = rig
                        nm.parent_type = "BONE"
                        nm.parent_bone = pelvis_bone
                    else:
                        nm.parent = rig
                    if not nm.data.materials and human.data.materials:
                        for mat in human.data.materials:
                            nm.data.materials.append(mat)
                if new_meshes:
                    active_attachment_name = attach_path.name
                    equipped_parts.append(f"Anatomy:{active_attachment_name}")
            except Exception as exc:
                print(f"[blender_vrm_worker] Warn load anatomy_attachment .glb {attach_req}: {exc}", flush=True)

    # 6. Figer les shape keys morpho et SUPPRIMER DÉFINITIVEMENT HelperGeometry & JointCubes !
    for obj in list(rig.children):
        if obj.type != "MESH":
            continue
        if proxy_obj is not None and obj == proxy_obj:
            for mod in list(obj.modifiers):
                if mod.type == "MASK":
                    if profile_opts["keep_intact_body_under_clothes"]:
                        obj.modifiers.remove(mod)
                    else:
                        try:
                            bpy.ops.object.select_all(action="DESELECT")
                            bpy.context.view_layer.objects.active = obj
                            obj.select_set(True)
                            bpy.ops.object.modifier_apply(modifier=mod.name)
                        except Exception:
                            obj.modifiers.remove(mod)
            continue
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        if obj.data.shape_keys:
            try:
                TargetService.bake_targets(obj)
            except Exception as exc:
                print(f"[blender_vrm_worker] Warn TargetService.bake_targets on {obj.name}: {exc}", flush=True)
            if obj.data.shape_keys:
                try:
                    bpy.ops.object.shape_key_remove(all=True, apply_mix=True)
                except Exception as exc:
                    print(f"[blender_vrm_worker] Warn shape_key_remove on {obj.name}: {exc}", flush=True)
        if obj == human and proxy_obj is None and profile_opts["export_body_shapekeys"]:
            # Charger les shape keys anatomiques runtime AVANT suppression des helpers (indexation MakeHuman 1:1)
            loaded_rt = 0
            for bs_name in STUDIO_HD_RUNTIME_TARGETS:
                full_path = resolve_anatomy_target_path(bs_name, targets_root)
                if full_path is None:
                    print(f"[blender_vrm_worker] Warn runtime target absent: {bs_name}", flush=True)
                    continue
                try:
                    TargetService.load_target(human, str(full_path), weight=0.0, name=bs_name)
                    loaded_rt += 1
                except Exception as exc:
                    print(f"[blender_vrm_worker] Warn load runtime target {bs_name}: {exc}", flush=True)
            print(f"[blender_vrm_worker] Loaded {loaded_rt}/{len(STUDIO_HD_RUNTIME_TARGETS)} Body_* runtime shape keys", flush=True)
        if obj == human:
            # Retirer le masque 'Hide helpers' puis supprimer HelperGeometry/JointCubes en Edit Mode
            # (préserve 100% la correspondance 1:1 des shape keys Body_* sur les 13380 sommets corps).
            for mod in list(obj.modifiers):
                if mod.type == "MASK" and "helper" in mod.name.lower():
                    obj.modifiers.remove(mod)
            try:
                bpy.ops.object.mode_set(mode="EDIT")
                bpy.ops.mesh.select_all(action="DESELECT")
                deleted_any = False
                for vg_name in ("HelperGeometry", "JointCubes"):
                    vg = obj.vertex_groups.get(vg_name)
                    if vg is not None:
                        obj.vertex_groups.active_index = vg.index
                        bpy.ops.object.vertex_group_select()
                        deleted_any = True
                if deleted_any:
                    bpy.ops.mesh.delete(type="VERT")
                bpy.ops.object.mode_set(mode="OBJECT")
            except Exception as exc:
                print(f"[blender_vrm_worker] Warn delete_helpers EditMode: {exc}", flush=True)
                try:
                    bpy.ops.object.mode_set(mode="OBJECT")
                except Exception:
                    pass
        # Modifiers MASK restants (masquage peau sous vêtements) :
        # en studio_hd, on retire sans appliquer pour garder le corps intact sous vêtements
        for mod in list(obj.modifiers):
            if mod.type == "MASK":
                if obj == human and profile_opts["keep_intact_body_under_clothes"]:
                    obj.modifiers.remove(mod)
                else:
                    try:
                        bpy.ops.object.modifier_apply(modifier=mod.name)
                    except Exception:
                        obj.modifiers.remove(mod)
        # Micro-offset (+2.5mm le long des normales) sur les vêtements pour zéro clipping sur leggings/jeans
        is_cloth = any(
            m and ("cloth" in m.name.lower() or "tops" in m.name.lower() or "bottoms" in m.name.lower() or "shoes" in m.name.lower())
            for m in obj.data.materials
        )
        if is_cloth:
            disp = obj.modifiers.new(name="AntiClipOffset", type="DISPLACE")
            disp.strength = 0.0028
            disp.mid_level = 0.0
            try:
                bpy.ops.object.modifier_apply(modifier=disp.name)
            except Exception:
                obj.modifiers.remove(disp)

    # Si un body_proxy est actif, supprimer le basemesh `human` pour éviter un double corps à l'export
    if proxy_obj is not None:
        bpy.data.objects.remove(human, do_unlink=True)
        body_mesh = proxy_obj
    else:
        body_mesh = human

    # 6b. Injection optionnelle du subrig secondaire anatomique (glute_l/r, genital_base/tip)
    added_secondary_bones: list[str] = []
    if profile_opts["add_anatomical_subrig"]:
        added_secondary_bones = _add_anatomical_secondary_bones(
            rig,
            [body_mesh],
            is_male=is_male,
            add_pelvic_chain=True,
            add_breast_if_missing=False,
        )

    # 7. Auto-mapping VRM 1.0 + VRAIE T-POSE (mesh + Rest Pose) + ancrage unifié pieds à Z=0
    _set_vrm1_metadata(rig, title=name, author=str(cfg.get("author") or "LBG Studios"))
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.vrm.assign_vrm1_humanoid_human_bones_automatically(armature_object_name=rig.name)

    # Passer le rig en POSE mode et lever les bras en T-Pose réelle
    bpy.ops.object.mode_set(mode="POSE")
    bpy.ops.vrm.make_estimated_humanoid_t_pose(armature_object_name=rig.name)
    rig.data.pose_position = "POSE"
    bpy.context.view_layer.update()

    # Appliquer la T-Pose évaluée sur chaque mesh (corps, yeux, sourcils, cheveux, vêtements, chaussures)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()
    for obj in list(rig.children):
        if obj.type != "MESH":
            continue
        _apply_armature_tpose_preserving_shapekeys(obj, rig)

    # Figer la T-Pose en Rest Pose sur l'armature
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="POSE")
    bpy.ops.pose.armature_apply(selected=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()

    # Remonter ENSEMBLE le rig et tous ses meshes pour que les pieds reposent exactement sur Z=0
    # + appliquer la stature demandée uniformément (0.0 -> 0.85x, 0.5 -> 1.00x, 1.0 -> 1.18x)
    stature_scale = 0.85 + desired_height_param * 0.33
    min_z = min((body_mesh.matrix_world @ Vector(c)).z for c in body_mesh.bound_box)
    for obj in rig.children:
        if obj.type == "MESH":
            min_z = min(min_z, *((obj.matrix_world @ Vector(c)).z for c in obj.bound_box))
    lift_z = -min_z
    if abs(lift_z) > 1e-4 or abs(stature_scale - 1.0) > 1e-3:
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = rig
        rig.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        for eb in rig.data.edit_bones:
            eb.head.x *= stature_scale
            eb.head.y *= stature_scale
            eb.head.z = (eb.head.z + lift_z) * stature_scale
            eb.tail.x *= stature_scale
            eb.tail.y *= stature_scale
            eb.tail.z = (eb.tail.z + lift_z) * stature_scale
        bpy.ops.object.mode_set(mode="OBJECT")
        for obj in rig.children:
            if obj.type == "MESH":
                for v in obj.data.vertices:
                    v.co.x *= stature_scale
                    v.co.y *= stature_scale
                    v.co.z = (v.co.z + lift_z) * stature_scale
                sk_data = getattr(obj.data, "shape_keys", None)
                if sk_data and sk_data.key_blocks:
                    for kb in sk_data.key_blocks:
                        for kd in kb.data:
                            kd.co.x *= stature_scale
                            kd.co.y *= stature_scale
                            kd.co.z = (kd.co.z + lift_z) * stature_scale
                obj.data.update()
        bpy.context.view_layer.update()

    out_vrm = Path(cfg["out_vrm"])
    out_glb = Path(cfg["out_glb"]) if cfg.get("out_glb") else None
    export_info = _export_vrm_and_godot_glb(rig, out_vrm, out_glb)
    export_info["parts"] = equipped_parts
    export_info["license"] = "CC0 (100% original MPFB2 + MakeHuman CC0 Assets — commercial OK)"
    export_info["macro"] = macro
    export_info["export_profile"] = profile_opts["export_profile"]
    export_info["rig_name"] = rig_name
    export_info["keep_intact_body_under_clothes"] = profile_opts["keep_intact_body_under_clothes"]
    export_info["body_proxy"] = active_proxy_name
    export_info["anatomy_attachment"] = active_attachment_name
    export_info["skin_name"] = skin_name or ""
    export_info["added_secondary_bones"] = added_secondary_bones
    return export_info


def _mode_upgrade_anatomy(cfg: dict[str, Any]) -> dict[str, Any]:
    """Upgrade non destructif d'un .vrm/.glb existant : injecte les os secondaires anatomiques manquants."""
    _clear_scene()
    src = Path(cfg["source_path"])
    if not src.is_file():
        raise FileNotFoundError(f"Modèle source introuvable : {src}")

    ext = src.suffix.lower()
    if ext == ".vrm":
        try:
            bpy.ops.import_scene.vrm(filepath=str(src))
        except Exception as exc:
            print(f"[blender_vrm_worker] Warn import_scene.vrm fallback gltf: {exc}", flush=True)
            _clear_scene()
            bpy.ops.import_scene.gltf(filepath=str(src))
        if not any(o.type == "ARMATURE" for o in bpy.data.objects):
            print(f"[blender_vrm_worker] Warn import_scene.vrm sans armature sur {src.name}, fallback glTF", flush=True)
            _clear_scene()
            bpy.ops.import_scene.gltf(filepath=str(src))
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(src))
    else:
        raise ValueError(f"Format non supporté pour upgrade_anatomy : {ext}")

    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not armatures:
        raise RuntimeError(f"Aucune armature trouvée dans {src.name}")
    rig = armatures[0]
    _remove_orphan_icospheres(rig)
    front_normalized = False
    if bool(cfg.get("normalize_front", True)):
        front_normalized = _normalize_vrm0_to_vrm1_front(rig)

    all_meshes = [o for o in rig.children_recursive if o.type == "MESH"]
    body_meshes = [
        o for o in all_meshes
        if any(k in o.name.lower() for k in ("body", "skin", "torso", "human"))
        or any(
            m and any(k in m.name.lower() for k in ("body", "skin", "m_body", "femalepbr", "sukkub"))
            and not any(x in m.name.lower() for x in ("hair", "cloth", "eye", "outline"))
            for m in o.data.materials
        )
    ]
    target_meshes = body_meshes or all_meshes
    is_male = bool(cfg.get("is_male", False))

    added = _add_anatomical_secondary_bones(
        rig,
        target_meshes,
        is_male=is_male,
        add_pelvic_chain=bool(cfg.get("add_pelvic_chain", False)),
        add_breast_if_missing=bool(cfg.get("add_breast_if_missing", True)),
    )

    added_body_morphs: list[str] = []
    if bool(cfg.get("add_body_morphs", False)) and target_meshes:
        if len(body_meshes) > 1 and not any("body" in o.name.lower() for o in body_meshes):
            seen_bm: set[str] = set()
            for bm_obj in body_meshes:
                for mn in _add_sculpted_body_morphs(rig, bm_obj, is_male=is_male):
                    if mn not in seen_bm:
                        seen_bm.add(mn)
                        added_body_morphs.append(mn)
        else:
            primary_body = next((o for o in target_meshes if "body" in o.name.lower()), target_meshes[0])
            added_body_morphs = _add_sculpted_body_morphs(rig, primary_body, is_male=is_male)

    repaired_alpha_px = 0
    if bool(cfg.get("repair_skin_alpha", True)) and target_meshes:
        repaired_alpha_px = _repair_body_skin_alpha_holes(target_meshes)

    cleaned_skin_px = 0
    if bool(cfg.get("uniform_body_skin", False)) and target_meshes:
        cleaned_skin_px = _apply_uniform_body_skin(all_meshes, target_meshes)
    elif bool(cfg.get("clean_underwear", False)) and target_meshes:
        cleaned_skin_px = _clean_body_skin_painted_underwear(target_meshes)

    enhanced_skin_mats = 0
    if bool(cfg.get("enhance_skin_pbr", False)) and target_meshes:
        enhanced_skin_mats = _enhance_body_skin_pbr(target_meshes)

    functional_anatomy_info: dict[str, Any] = {}
    if bool(cfg.get("functional_anatomy", False)) and target_meshes:
        _worker_dir = str(Path(__file__).resolve().parent)
        if _worker_dir not in sys.path:
            sys.path.insert(0, _worker_dir)
        from blender_anatomy_systems import _is_body_skin_mat_name, attach_functional_anatomy_system

        primary_anat_body = next((o for o in target_meshes if "body" in o.name.lower()), target_meshes[0])
        skin_body_meshes = [
            o for o in target_meshes
            if o.type == "MESH" and any(m is not None and _is_body_skin_mat_name(m.name) for m in o.data.materials)
        ] or [primary_anat_body]
        functional_anatomy_info = attach_functional_anatomy_system(
            rig, primary_anat_body, all_meshes, is_male=is_male, body_meshes=skin_body_meshes
        )
        print(f"[blender_vrm_worker] Functional anatomy attached: {functional_anatomy_info}", flush=True)

    name = str(cfg.get("name") or f"{src.stem}_hd").strip()
    _set_vrm1_metadata(rig, title=name, author=str(cfg.get("author") or "LBG Studios"))
    ext_vrm = rig.data.vrm_addon_extension
    hb_root = ext_vrm.vrm1.humanoid.human_bones
    hips_prop = getattr(hb_root, "hips", None)
    hips_mapped = bool(hips_prop and hips_prop.node and getattr(hips_prop.node, "bone_name", ""))
    if not hips_mapped:
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = rig
        rig.select_set(True)
        bpy.ops.vrm.assign_vrm1_humanoid_human_bones_automatically(armature_object_name=rig.name)
    # Corriger les rigs Mixamo / Reallusion avec os IK/Ctrl si auto-assign a mappé _rootJoint ou Ctrl_*
    hips_now = getattr(hips_prop.node, "bone_name", "") if (hips_prop and hips_prop.node) else ""
    if hips_now.lower().startswith(("_root", "ctrl_", "gltf_")) or _find_bone_name_ci(rig, ("mixamorig:hips", "b_pelvis")):
        _map_known_humanoid_bones(rig)

    out_vrm = Path(cfg["out_vrm"])
    out_glb = Path(cfg["out_glb"]) if cfg.get("out_glb") else None
    export_info = _export_vrm_and_godot_glb(rig, out_vrm, out_glb)
    export_info["source"] = str(src)
    export_info["front_normalized"] = front_normalized
    export_info["added_secondary_bones"] = added
    export_info["added_body_morphs"] = added_body_morphs
    export_info["repaired_alpha_px"] = repaired_alpha_px
    export_info["cleaned_skin_px"] = cleaned_skin_px
    export_info["enhanced_skin_mats"] = enhanced_skin_mats
    export_info["functional_anatomy"] = functional_anatomy_info
    return export_info


def _mode_convert_to_vrm(cfg: dict[str, Any]) -> dict[str, Any]:
    """Convertit un mesh/rig externe (.glb, .fbx — Tripo3D, Meshy, Mixamo) en VRM 1.0 + GLB Godot."""
    _clear_scene()
    src = Path(cfg["source_path"])
    if not src.is_file():
        raise FileNotFoundError(f"Fichier source introuvable : {src}")

    ext = src.suffix.lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(src))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(src))
    elif ext == ".vrm":
        bpy.ops.import_scene.vrm(filepath=str(src))
    else:
        raise ValueError(f"Format non supporté pour conversion VRM : {ext}")

    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("Aucun maillage 3D trouvé dans le fichier source")

    max_triangles = int(cfg.get("max_triangles") or 0)
    if max_triangles > 0:
        total_tris = sum(len(m.data.polygons) for m in meshes)
        if total_tris > max_triangles:
            ratio = max(0.03, min(0.95, float(max_triangles) / float(total_tris)))
            print(f"[blender_vrm_worker] Decimating {total_tris} -> ~{max_triangles} tris (ratio={ratio:.3f})", flush=True)
            for m in meshes:
                if m.data.shape_keys is not None:
                    m.shape_key_clear()
                bpy.ops.object.select_all(action="DESELECT")
                m.select_set(True)
                bpy.context.view_layer.objects.active = m
                mod = m.modifiers.new(name="LBG_Decimate", type="DECIMATE")
                mod.decimate_type = "COLLAPSE"
                mod.ratio = ratio
                mod.delimit = {"UV"}
                mod.use_collapse_triangulate = True
                try:
                    bpy.ops.object.modifier_apply(modifier=mod.name)
                except Exception as exc:
                    print(f"[blender_vrm_worker] Warn decimate on {m.name}: {exc}", flush=True)
            bpy.context.view_layer.update()

    target_height = float(cfg.get("target_height", 1.68))
    if armatures:
        rig = armatures[0]
        _remove_orphan_icospheres(rig)
        rig_meshes = [o for o in rig.children_recursive if o.type == "MESH"]
        # Détacher rig et meshes des Empty wrappers Sketchfab en conservant la matrice monde
        rig_mw = rig.matrix_world.copy()
        rig.parent = None
        rig.matrix_world = rig_mw
        rig_mw_inv = rig.matrix_world.inverted()
        for obj in rig_meshes:
            omw = obj.matrix_world.copy()
            obj.parent = rig
            obj.parent_type = "OBJECT"
            obj.matrix_parent_inverse = rig_mw_inv
            obj.matrix_world = omw
        for empty_obj in [o for o in list(bpy.data.objects) if o.type == "EMPTY"]:
            bpy.data.objects.remove(empty_obj, do_unlink=True)
        bpy.context.view_layer.update()

        # Si le mesh brut est couché sur Y mais que la pose évaluée est debout sur Z (ex. base_female.glb),
        # cuire cette pose debout dans la rest pose avant de réinitialiser les pose bones.
        if rig_meshes and rig.pose.bones:
            dg_eval = bpy.context.evaluated_depsgraph_get()
            raw_ys: list[float] = []
            raw_zs: list[float] = []
            eval_ys: list[float] = []
            eval_zs: list[float] = []
            for obj in rig_meshes:
                mw_o = obj.matrix_world
                rv = obj.data.vertices
                r_step = max(1, len(rv) // 200)
                for i in range(0, len(rv), r_step):
                    wc = mw_o @ rv[i].co
                    raw_ys.append(wc.y)
                    raw_zs.append(wc.z)
                oe = obj.evaluated_get(dg_eval)
                mw_e = oe.matrix_world
                ev = oe.data.vertices
                e_step = max(1, len(ev) // 200)
                for i in range(0, len(ev), e_step):
                    wc = mw_e @ ev[i].co
                    eval_ys.append(wc.y)
                    eval_zs.append(wc.z)
            if raw_ys and eval_ys:
                raw_y_span = max(raw_ys) - min(raw_ys)
                raw_z_span = max(raw_zs) - min(raw_zs)
                eval_y_span = max(eval_ys) - min(eval_ys)
                eval_z_span = max(eval_zs) - min(eval_zs)
                if raw_y_span > raw_z_span * 2.0 and eval_z_span > eval_y_span * 1.8 and eval_z_span > 0.8:
                    print(
                        f"[blender_vrm_worker] Baking upright evaluated pose "
                        f"(raw y={raw_y_span:.2f}/z={raw_z_span:.2f}, eval y={eval_y_span:.2f}/z={eval_z_span:.2f})",
                        flush=True,
                    )
                    for obj in rig_meshes:
                        arm_mods = [m for m in obj.modifiers if m.type == "ARMATURE" and m.object == rig]
                        if not arm_mods:
                            continue
                        bpy.ops.object.select_all(action="DESELECT")
                        obj.select_set(True)
                        bpy.context.view_layer.objects.active = obj
                        for am in arm_mods:
                            try:
                                bpy.ops.object.modifier_apply(modifier=am.name)
                            except Exception as exc:
                                print(f"[blender_vrm_worker] Warn apply armature on {obj.name}: {exc}", flush=True)
                        new_mod = obj.modifiers.new(name="Armature", type="ARMATURE")
                        new_mod.object = rig
                    bpy.ops.object.select_all(action="DESELECT")
                    rig.select_set(True)
                    bpy.context.view_layer.objects.active = rig
                    bpy.ops.object.mode_set(mode="POSE")
                    bpy.ops.pose.armature_apply(selected=False)
                    bpy.ops.object.mode_set(mode="OBJECT")
                    bpy.context.view_layer.update()

        # Nettoyer l'animation active pour conserver la rest pose symétrique (pieds droits)
        head_b = _find_bone_name_ci(rig, ("b_head", "mixamorig:head", "j_bip_c_head", "head"))
        foot_l_b = _find_bone_name_ci(rig, ("b_foot_l", "mixamorig:leftfoot", "j_bip_l_foot", "foot_l", "leftfoot"))
        foot_r_b = _find_bone_name_ci(rig, ("b_foot_r", "mixamorig:rightfoot", "j_bip_r_foot", "foot_r", "rightfoot"))
        if rig.animation_data is not None:
            rig.animation_data_clear()
        for pb in rig.pose.bones:
            pb.location = (0.0, 0.0, 0.0)
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
            pb.rotation_euler = (0.0, 0.0, 0.0)
            pb.scale = (1.0, 1.0, 1.0)
        bpy.context.view_layer.update()

        # Si la rest pose est couchée (Y-up au lieu de Z-up), pivoter le rig pour qu'elle soit debout en Z-up
        if head_b and foot_l_b:
            rh = rig.matrix_world @ rig.data.bones[head_b].head_local
            rf = rig.matrix_world @ rig.data.bones[foot_l_b].head_local
            if abs(rh.y - rf.y) > abs(rh.z - rf.z) and abs(rh.y - rf.y) > 0.2:
                rot_x = (math.pi * 0.5) if (rh.y > rf.y) else (-math.pi * 0.5)
                print(f"[blender_vrm_worker] Rotating Y-up rest pose by {math.degrees(rot_x):.0f}° X", flush=True)
                rig.rotation_mode = "XYZ"
                rig.rotation_euler.x += rot_x
                bpy.context.view_layer.update()

        # Appliquer rotation/échelle dans l'espace métrique Z-up
        bpy.ops.object.select_all(action="DESELECT")
        rig.select_set(True)
        for obj in rig_meshes:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
        bpy.context.view_layer.update()

        # Normaliser hauteur = target_height et pieds posés exactement sur Z=0 (ignorer la queue qui pend)
        meshes = [o for o in rig_meshes if o.name in bpy.data.objects]
        min_z = min((m.matrix_world @ Vector(c)).z for m in meshes for c in m.bound_box)
        max_z = max((m.matrix_world @ Vector(c)).z for m in meshes for c in m.bound_box)
        if foot_l_b and foot_r_b:
            fl_z = (rig.matrix_world @ rig.data.bones[foot_l_b].head_local).z
            fr_z = (rig.matrix_world @ rig.data.bones[foot_r_b].head_local).z
            foot_z = min(fl_z, fr_z) - 0.05
            if foot_z > min_z + 0.05 and foot_z < max_z - 0.5:
                min_z = foot_z
        cur_h = max(0.01, max_z - min_z)
        sc = target_height / cur_h if (cur_h < 0.8 or cur_h > 2.2 or cfg.get("force_normalize")) else 1.0
        if abs(sc - 1.0) > 0.01 or abs(min_z) > 0.005:
            bpy.ops.object.select_all(action="DESELECT")
            bpy.context.view_layer.objects.active = rig
            rig.select_set(True)
            bpy.ops.object.mode_set(mode="EDIT")
            for eb in rig.data.edit_bones:
                eb.head = Vector((eb.head.x * sc, eb.head.y * sc, (eb.head.z - min_z) * sc))
                eb.tail = Vector((eb.tail.x * sc, eb.tail.y * sc, (eb.tail.z - min_z) * sc))
            bpy.ops.object.mode_set(mode="OBJECT")
            for obj in meshes:
                for v in obj.data.vertices:
                    v.co = Vector((v.co.x * sc, v.co.y * sc, (v.co.z - min_z) * sc))
                obj.data.update()
            bpy.context.view_layer.update()
    else:
        target_height = float(cfg.get("target_height", 1.68))
        min_z, max_z = 1e9, -1e9
        for m in meshes:
            for corner in m.bound_box:
                wc = m.matrix_world @ Vector(corner)
                min_z = min(min_z, wc.z)
                max_z = max(max_z, wc.z)
        cur_h = max(0.01, max_z - min_z)
        scale_factor = target_height / cur_h if (cur_h < 0.8 or cur_h > 2.6 or cfg.get("force_normalize")) else 1.0
        roots = [o for o in bpy.data.objects if o.parent is None]
        for r in roots:
            if abs(scale_factor - 1.0) > 0.01:
                r.scale = (r.scale.x * scale_factor, r.scale.y * scale_factor, r.scale.z * scale_factor)
            r.location.z -= min_z * scale_factor
        bpy.context.view_layer.update()

        from bl_ext.blender_org.mpfb.services.humanservice import HumanService

        dummy = HumanService.create_human(mask_helpers=True, detailed_helpers=False, feet_on_ground=True, scale=0.1)
        rig = HumanService.add_builtin_rig(dummy, "mixamo", import_weights=False)
        bpy.data.objects.remove(dummy, do_unlink=True)

        bpy.ops.object.select_all(action="DESELECT")
        for m in meshes:
            m.select_set(True)
        rig.select_set(True)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.parent_set(type="ARMATURE_AUTO")

    name = str(cfg.get("name") or src.stem).strip()
    _set_vrm1_metadata(rig, title=name, author=str(cfg.get("author") or "LBG Studios"))
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    if _find_bone_name_ci(rig, ("mixamorig:hips", "b_pelvis")):
        _map_known_humanoid_bones(rig)
    else:
        bpy.ops.vrm.assign_vrm1_humanoid_human_bones_automatically(armature_object_name=rig.name)
    _normalize_vrm0_to_vrm1_front(rig)

    out_vrm = Path(cfg["out_vrm"])
    out_glb = Path(cfg["out_glb"]) if cfg.get("out_glb") else None
    export_info = _export_vrm_and_godot_glb(rig, out_vrm, out_glb)
    export_info["source"] = str(src)
    export_info["auto_rigged"] = not bool(armatures)
    return export_info


def _make_kitbash_mat(
    name: str,
    hex_color: str,
    roughness: float = 0.28,
    metallic: float = 0.75,
    emissive_hex: str | None = None,
    emissive_strength: float = 0.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf:
        bsdf.inputs["Base Color"].default_value = _hex_to_linear_rgba(hex_color, 1.0)
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = roughness
        if "Metallic" in bsdf.inputs:
            bsdf.inputs["Metallic"].default_value = metallic
        if emissive_hex and emissive_strength > 0.0 and "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = _hex_to_linear_rgba(emissive_hex, 1.0)
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = emissive_strength
    return mat


def _get_vrm_bone_map(rig: bpy.types.Object) -> dict[str, str]:
    """Retourne un mapping standardisé {'head': bone_name, 'chest': ..., 'hips': ..., 'leftUpperArm': ...} pour VRM 0.x et 1.0."""
    ext = rig.data.vrm_addon_extension
    out: dict[str, str] = {}
    if ext.spec_version == "1.0":
        hb = ext.vrm1.humanoid.human_bones
        pairs = [
            ("hips", "hips"),
            ("spine", "spine"),
            ("chest", "chest"),
            ("upperChest", "upper_chest"),
            ("neck", "neck"),
            ("head", "head"),
            ("leftUpperArm", "left_upper_arm"),
            ("rightUpperArm", "right_upper_arm"),
            ("leftHand", "left_hand"),
            ("rightHand", "right_hand"),
        ]
        for std_k, attr in pairs:
            prop = getattr(hb, attr, None)
            if prop and prop.node.bone_name:
                out[std_k] = prop.node.bone_name
    else:
        for b in ext.vrm0.humanoid.human_bones:
            if b.bone and b.node.bone_name:
                out[b.bone] = b.node.bone_name
    return out


def _attach_mesh_to_bone(obj: bpy.types.Object, rig: bpy.types.Object, bone_name: str) -> None:
    """Skinne un objet kitbash à 100% sur un bone cible du rig VRM existant."""
    for poly in obj.data.polygons:
        poly.use_smooth = True
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    try:
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    except Exception:
        pass
    obj.vertex_groups.clear()
    vg = obj.vertex_groups.new(name=bone_name)
    vg.add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
    for m in list(obj.modifiers):
        if m.type == "ARMATURE":
            obj.modifiers.remove(m)
    amod = obj.modifiers.new(name="Armature", type="ARMATURE")
    amod.object = rig
    obj.parent = rig


def _join_objects(objs: list[bpy.types.Object], name: str) -> bpy.types.Object:
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    res = bpy.context.active_object
    res.name = name
    return res


def _build_curved_tube_mesh(
    name: str,
    rings: list[tuple[Vector, float]],
    sides: int = 12,
    mat_body: bpy.types.Material | None = None,
    mat_tip: bpy.types.Material | None = None,
    tip_rings: int = 2,
) -> bpy.types.Object:
    """Construit un tube organique continu et lissé le long d'une courbe 3D (cornes, queue...)."""
    import bmesh

    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    if mat_body is not None:
        obj.data.materials.append(mat_body)
    if mat_tip is not None and mat_tip != mat_body:
        obj.data.materials.append(mat_tip)

    bm = bmesh.new()
    ring_verts: list[list[Any]] = []
    n_rings = len(rings)
    for i, (center, radius) in enumerate(rings):
        if i == 0:
            tangent = (rings[1][0] - center).normalized()
        elif i == n_rings - 1:
            tangent = (center - rings[i - 1][0]).normalized()
        else:
            tangent = (rings[i + 1][0] - rings[i - 1][0]).normalized()
        if tangent.length < 1e-6:
            tangent = Vector((0.0, 0.0, 1.0))
        ref = Vector((0.0, 1.0, 0.0)) if abs(tangent.y) < 0.9 else Vector((1.0, 0.0, 0.0))
        u = tangent.cross(ref).normalized()
        v = tangent.cross(u).normalized()

        verts_i = []
        for s in range(sides):
            ang = (2.0 * math.pi * s) / sides
            pt = center + (u * math.cos(ang) + v * math.sin(ang)) * radius
            verts_i.append(bm.verts.new(pt))
        ring_verts.append(verts_i)

    has_tip_mat = mat_tip is not None and mat_tip != mat_body
    for i in range(n_rings - 1):
        mat_idx = 1 if (has_tip_mat and i >= n_rings - 1 - tip_rings) else 0
        for s in range(sides):
            sn = (s + 1) % sides
            try:
                f = bm.faces.new((ring_verts[i][s], ring_verts[i][sn], ring_verts[i + 1][sn], ring_verts[i + 1][s]))
                f.material_index = mat_idx
                f.smooth = True
            except ValueError:
                pass

    # Cap base + cap pointe
    try:
        f0 = bm.faces.new(list(reversed(ring_verts[0])))
        f0.material_index = 0
        f0.smooth = True
    except ValueError:
        pass
    try:
        f1 = bm.faces.new(ring_verts[-1])
        f1.material_index = 1 if has_tip_mat else 0
        f1.smooth = True
    except ValueError:
        pass

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return obj


def _measure_avatar_landmarks(rig: bpy.types.Object, bmap: dict[str, str]) -> dict[str, float]:
    """Mesure les repères réels du maillage (crâne, yeux, devant du visage, dos, largeur tête) quel que soit le rig VRM 0.x/1.0/MPFB2."""
    def _bz(key: str, default: float) -> tuple[float, float]:
        bn = bmap.get(key)
        if bn and bn in rig.data.bones:
            b = rig.data.bones[bn]
            hp = rig.matrix_world @ b.head_local
            return hp.y, hp.z
        return 0.0, default

    neck_y, neck_z = _bz("neck", 1.35)
    head_y, head_z = _bz("head", 1.42)
    hips_y, hips_z = _bz("hips", 0.90)
    chest_y, chest_z = _bz("upperChest", 0.0)
    if chest_z <= 0.0:
        chest_y, chest_z = _bz("chest", 1.18)

    # Collecter les vertices monde des meshes déjà attachés au rig
    all_pts: list[tuple[float, float, float]] = []
    for o in bpy.data.objects:
        if o.type != "MESH" or o.name.startswith("Kitbash_"):
            continue
        mw = o.matrix_world
        verts = o.data.vertices
        step = max(1, len(verts) // 6000)
        for idx in range(0, len(verts), step):
            p = mw @ verts[idx].co
            all_pts.append((p.x, p.y, p.z))

    if not all_pts:
        return {
            "crown_z": head_z + 0.16,
            "crown_y": head_y,
            "eye_z": head_z + 0.06,
            "face_front_y": head_y - 0.10,
            "head_half_w": 0.085,
            "chest_back_y": chest_y + 0.11,
            "hips_back_y": hips_y + 0.11,
        }

    head_pts = [p for p in all_pts if p[2] >= neck_z + 0.015 and abs(p[0]) <= 0.22]
    if not head_pts:
        head_pts = sorted(all_pts, key=lambda p: p[2])[-200:]

    hz_sorted = sorted(p[2] for p in head_pts)
    crown_z = hz_sorted[int(len(hz_sorted) * 0.99)]
    head_h = max(0.16, crown_z - neck_z)

    # Utiliser leftEye/rightEye si présents dans le rig, sinon proportion anatomique mesurée depuis le crâne
    eye_z = None
    for ek in ("leftEye", "rightEye"):
        bn = bmap.get(ek)
        if bn and bn in rig.data.bones:
            ez = (rig.matrix_world @ rig.data.bones[bn].head_local).z
            if neck_z < ez < crown_z - 0.03:
                eye_z = ez
                break
    if eye_z is None:
        eye_z = crown_z - min(0.125, max(0.095, head_h * 0.46))

    # Centre Y du haut du crâne et largeur réelle de la tête au niveau des yeux
    upper_head = [p for p in head_pts if p[2] >= eye_z]
    crown_y = sum(p[1] for p in upper_head) / len(upper_head) if upper_head else head_y

    eye_band = [p for p in head_pts if abs(p[2] - eye_z) <= 0.035]
    if eye_band:
        xs = sorted(abs(p[0]) for p in eye_band)
        head_half_w = max(0.068, min(0.14, xs[int(len(xs) * 0.92)]))
        front_pts = [p[1] for p in eye_band if abs(p[0]) <= head_half_w * 0.7]
        face_front_y = sorted(front_pts)[max(0, int(len(front_pts) * 0.04))] if front_pts else crown_y - 0.095
    else:
        head_half_w = 0.085
        face_front_y = crown_y - 0.095

    # Profondeur réelle du dos (+Y) au torse et aux hanches
    chest_band = [p[1] for p in all_pts if abs(p[2] - chest_z) <= 0.08 and abs(p[0]) <= 0.14]
    chest_back_y = sorted(chest_band)[int(len(chest_band) * 0.96)] if chest_band else chest_y + 0.11

    hips_band = [p[1] for p in all_pts if abs(p[2] - hips_z) <= 0.08 and abs(p[0]) <= 0.12]
    hips_back_y = sorted(hips_band)[int(len(hips_band) * 0.96)] if hips_band else hips_y + 0.11

    return {
        "crown_z": crown_z,
        "crown_y": crown_y,
        "eye_z": eye_z,
        "face_front_y": face_front_y,
        "head_half_w": head_half_w,
        "chest_back_y": chest_back_y,
        "hips_back_y": hips_back_y,
    }


def _build_kitbash_attachment(
    att_type: str,
    rig: bpy.types.Object,
    bmap: dict[str, str],
    primary_hex: str,
    accent_hex: str,
    accessories_dir: Path,
    landmarks: dict[str, float] | None = None,
) -> list[str]:
    """Construit et attache proprement un accessoire 3D kitbash au rig VRM."""
    import bmesh

    lm = landmarks or _measure_avatar_landmarks(rig, bmap)

    def _bone_pos(key: str, fallback_keys: list[str] | None = None) -> tuple[str | None, Vector, Vector]:
        for k in [key, *(fallback_keys or [])]:
            bn = bmap.get(k)
            if bn and bn in rig.data.bones:
                b = rig.data.bones[bn]
                return (bn, rig.matrix_world @ b.head_local, rig.matrix_world @ b.tail_local)
        return (None, Vector((0, 0, 1.4)), Vector((0, 0, 1.5)))

    dark_mat = _make_kitbash_mat(f"Accessory_{att_type}_01_CLOTH", primary_hex, roughness=0.25, metallic=0.82)
    neon_mat = _make_kitbash_mat(
        f"Accessory_{att_type}_Neon_01_CLOTH",
        accent_hex,
        roughness=0.15,
        metallic=0.35,
        emissive_hex=accent_hex,
        emissive_strength=2.2,
    )

    created: list[str] = []
    crown_z = lm["crown_z"]
    crown_y = lm["crown_y"]
    eye_z = lm["eye_z"]
    face_front_y = lm["face_front_y"]
    hw = lm["head_half_w"]
    chest_back_y = lm["chest_back_y"]
    hips_back_y = lm["hips_back_y"]

    if att_type == "horns":
        bn, _, _ = _bone_pos("head")
        if not bn:
            return []
        parts = []
        base_z = crown_z - 0.028
        base_y = crown_y - 0.022
        for side in (-1, 1):
            rings: list[tuple[Vector, float]] = []
            # Courbe organique continue en 10 anneaux : ancrée dans le crâne -> sort latéralement -> remonte et recourbe en arrière
            for i in range(10):
                t = i / 9.0
                x = side * (hw * 0.56 + 0.072 * math.sin(t * math.pi * 0.65) + 0.012 * t)
                y = base_y - 0.015 * math.sin(t * math.pi * 0.6) + 0.055 * (t ** 1.7)
                z = base_z + 0.145 * (t ** 1.05)
                rad = 0.022 * ((1.0 - t) ** 0.85) + 0.002
                rings.append((Vector((x, y, z)), rad))
            horn = _build_curved_tube_mesh(
                f"Horn_{'L' if side > 0 else 'R'}",
                rings,
                sides=14,
                mat_body=dark_mat,
                mat_tip=neon_mat,
                tip_rings=2,
            )
            parts.append(horn)
        merged = _join_objects(parts, "Kitbash_Horns")
        _attach_mesh_to_bone(merged, rig, bn)
        created.append("horns")

    elif att_type == "halo":
        bn, _, _ = _bone_pos("head")
        if not bn:
            return []
        bpy.ops.mesh.primitive_torus_add(
            major_radius=max(0.11, hw * 1.38),
            minor_radius=0.0075,
            major_segments=40,
            minor_segments=14,
            location=(0.0, crown_y + 0.015, crown_z + 0.068),
            rotation=(0.20, 0.0, 0.0),
        )
        halo = bpy.context.active_object
        halo.name = "Kitbash_Halo"
        for p in halo.data.polygons:
            p.use_smooth = True
        halo.data.materials.append(neon_mat)
        _attach_mesh_to_bone(halo, rig, bn)
        created.append("halo")

    elif att_type == "cat_ears":
        bn, _, _ = _bone_pos("head")
        if not bn:
            return []
        base_z = crown_z - 0.016
        parts = []
        for side in (-1, 1):
            bpy.ops.mesh.primitive_cone_add(
                vertices=6,
                radius1=0.038,
                radius2=0.004,
                depth=0.088,
                location=(side * (hw * 0.68), crown_y - 0.005, base_z + 0.032),
                rotation=(0.14, side * -0.26, side * 0.16),
            )
            outer = bpy.context.active_object
            outer.scale = (0.95, 0.52, 1.0)
            for p in outer.data.polygons:
                p.use_smooth = True
            outer.data.materials.append(dark_mat)
            parts.append(outer)

            bpy.ops.mesh.primitive_cone_add(
                vertices=6,
                radius1=0.023,
                radius2=0.003,
                depth=0.062,
                location=(side * (hw * 0.68), crown_y - 0.016, base_z + 0.028),
                rotation=(0.14, side * -0.26, side * 0.16),
            )
            inner = bpy.context.active_object
            inner.scale = (0.82, 0.32, 1.0)
            for p in inner.data.polygons:
                p.use_smooth = True
            inner.data.materials.append(neon_mat)
            parts.append(inner)
        merged = _join_objects(parts, "Kitbash_CatEars")
        _attach_mesh_to_bone(merged, rig, bn)
        created.append("cat_ears")

    elif att_type == "visor":
        bn, _, _ = _bone_pos("head")
        if not bn:
            return []
        vis_radius = hw * 1.12
        # Placer le cylindre de sorte que sa face avant (-Y) effleure juste devant les yeux/nez
        cyl_center_y = face_front_y - 0.014 + vis_radius
        parts = []
        for kind, depth, r_off, mat in (
            ("glass", 0.032, 0.0, neon_mat),
            ("rim_top", 0.006, 0.002, dark_mat),
        ):
            z_off = 0.0 if kind == "glass" else 0.017
            bpy.ops.mesh.primitive_cylinder_add(
                vertices=32,
                radius=vis_radius + r_off,
                depth=depth,
                location=(0.0, cyl_center_y, eye_z + z_off),
            )
            vis = bpy.context.active_object
            bm = bmesh.new()
            bm.from_mesh(vis.data)
            del_faces = [
                f for f in bm.faces
                if f.calc_center_median().y > -vis_radius * 0.42 or abs(f.normal.z) > 0.7
            ]
            bmesh.ops.delete(bm, geom=del_faces, context="FACES")
            bm.to_mesh(vis.data)
            bm.free()
            solid = vis.modifiers.new("Thick", "SOLIDIFY")
            solid.thickness = 0.0055
            bpy.context.view_layer.objects.active = vis
            bpy.ops.object.modifier_apply(modifier=solid.name)
            for p in vis.data.polygons:
                p.use_smooth = True
            vis.data.materials.append(mat)
            parts.append(vis)
        merged = _join_objects(parts, "Kitbash_Visor")
        _attach_mesh_to_bone(merged, rig, bn)
        created.append("visor")

    elif att_type == "headset":
        bn, _, _ = _bone_pos("head")
        glb = accessories_dir / "neural_headset.glb"
        if not bn or not glb.is_file():
            return []
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(glb))
        added = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
        if added:
            merged = _join_objects(added, "Kitbash_Headset")
            merged.location = (0.0, crown_y, eye_z)
            _attach_mesh_to_bone(merged, rig, bn)
            created.append("headset")

    elif att_type == "wings":
        bn, c_pos, c_tail = _bone_pos("upperChest", ["chest", "spine"])
        if not bn:
            return []
        cz = (c_pos.z + c_tail.z) * 0.5 + 0.06
        back_y = chest_back_y + 0.015
        parts = []
        # 3 lames cyber déployées par côté (gauche & droite) + support dorsal
        blade_specs = [
            (0.08, 0.025, 0.56, 0.056, -0.34),
            (0.02, 0.045, 0.45, 0.048, -0.66),
            (-0.04, 0.060, 0.34, 0.042, -1.00),
        ]
        for side in (-1, 1):
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(side * 0.055, back_y, cz))
            mount = bpy.context.active_object
            mount.scale = (0.036, 0.026, 0.11)
            bpy.ops.object.transform_apply(scale=True)
            mount.data.materials.append(dark_mat)
            parts.append(mount)

            for dz, dy, length, width, angle in blade_specs:
                bpy.ops.mesh.primitive_cube_add(size=1.0)
                blade = bpy.context.active_object
                blade.scale = (length, 0.010, width)
                bpy.ops.object.transform_apply(scale=True)
                # Effiler la pointe externe de la lame
                for v in blade.data.vertices:
                    if v.co.x * side > 0:
                        v.co.z *= 0.25
                        v.co.y *= 0.5
                blade.data.update()
                blade.location = (
                    side * (0.065 + math.cos(angle) * length * 0.5),
                    back_y + dy + 0.045,
                    cz + dz - math.sin(angle) * length * 0.35,
                )
                blade.rotation_euler = (0.08, side * angle, side * -0.24)
                blade.data.materials.append(neon_mat)
                parts.append(blade)
        merged = _join_objects(parts, "Kitbash_Wings")
        _attach_mesh_to_bone(merged, rig, bn)
        created.append("wings")

    elif att_type == "pauldrons":
        for side, key in ((1, "leftUpperArm"), (-1, "rightUpperArm")):
            bn, a_pos, _ = _bone_pos(key)
            if not bn:
                continue
            p_parts = []
            # Plaque d'armure biseautée profilée épousant l'épaule
            bpy.ops.mesh.primitive_uv_sphere_add(
                segments=18,
                ring_count=12,
                radius=0.078,
                location=(a_pos.x + side * 0.028, a_pos.y, a_pos.z + 0.018),
            )
            pad = bpy.context.active_object
            pad.scale = (1.15, 1.05, 0.72)
            bpy.ops.object.transform_apply(scale=True)
            bm = bmesh.new()
            bm.from_mesh(pad.data)
            del_faces = [
                f for f in bm.faces
                if f.calc_center_median().z < -0.015 or f.calc_center_median().x * side < -0.032
            ]
            bmesh.ops.delete(bm, geom=del_faces, context="FACES")
            bm.to_mesh(pad.data)
            bm.free()
            solid = pad.modifiers.new("Thick", "SOLIDIFY")
            solid.thickness = 0.009
            bpy.context.view_layer.objects.active = pad
            bpy.ops.object.modifier_apply(modifier=solid.name)
            for p in pad.data.polygons:
                p.use_smooth = True
            pad.data.materials.append(dark_mat)
            p_parts.append(pad)

            # Liseré néon sur l'arête externe de l'épaulière
            bpy.ops.mesh.primitive_cube_add(
                size=1.0,
                location=(a_pos.x + side * 0.072, a_pos.y, a_pos.z + 0.034),
                rotation=(0.0, side * 0.42, 0.0),
            )
            trim = bpy.context.active_object
            trim.scale = (0.048, 0.068, 0.008)
            bpy.ops.object.transform_apply(scale=True)
            trim.data.materials.append(neon_mat)
            p_parts.append(trim)

            merged_pad = _join_objects(p_parts, f"Kitbash_Pauldron_{'L' if side > 0 else 'R'}")
            _attach_mesh_to_bone(merged_pad, rig, bn)
        created.append("pauldrons")

    elif att_type == "cape":
        bn, c_pos, c_tail = _bone_pos("upperChest", ["chest", "spine"])
        if not bn:
            return []
        top_z = c_tail.z + 0.06
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=10, y_subdivisions=12, size=1.0)
        cape = bpy.context.active_object
        cape.name = "Kitbash_Cape"
        for v in cape.data.vertices:
            t = 0.5 - v.co.y
            width_at_t = 0.34 + t * 0.42
            v.co.x = v.co.x * width_at_t
            v.co.z = top_z - t * 0.92
            wave = math.sin(v.co.x * 16.0) * 0.016 * t
            v.co.y = chest_back_y + 0.015 + t * 0.14 + wave
        cape.data.update()
        solid = cape.modifiers.new("Thick", "SOLIDIFY")
        solid.thickness = 0.007
        bpy.context.view_layer.objects.active = cape
        bpy.ops.object.modifier_apply(modifier=solid.name)
        for p in cape.data.polygons:
            p.use_smooth = True
        cape.data.materials.append(dark_mat)
        _attach_mesh_to_bone(cape, rig, bn)
        created.append("cape")

    elif att_type == "backpack":
        bn, c_pos, c_tail = _bone_pos("upperChest", ["chest", "spine"])
        if not bn:
            return []
        cz = (c_pos.z + c_tail.z) * 0.5 + 0.04
        back_y = chest_back_y + 0.065
        parts = []
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, back_y, cz))
        pack = bpy.context.active_object
        pack.scale = (0.24, 0.11, 0.28)
        bpy.ops.object.transform_apply(scale=True)
        bev = pack.modifiers.new("Bevel", "BEVEL")
        bev.width = 0.02
        bpy.context.view_layer.objects.active = pack
        bpy.ops.object.modifier_apply(modifier=bev.name)
        pack.data.materials.append(dark_mat)
        parts.append(pack)
        for side in (-1, 1):
            bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.038, depth=0.13, location=(side * 0.072, back_y + 0.02, cz - 0.13))
            thruster = bpy.context.active_object
            thruster.data.materials.append(neon_mat)
            parts.append(thruster)
        merged = _join_objects(parts, "Kitbash_Jetpack")
        _attach_mesh_to_bone(merged, rig, bn)
        created.append("backpack")

    elif att_type == "sword_back":
        bn, c_pos, c_tail = _bone_pos("upperChest", ["chest", "spine"])
        if not bn:
            return []
        cz = (c_pos.z + c_tail.z) * 0.5 + 0.02
        parts = []
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
        blade = bpy.context.active_object
        blade.scale = (0.030, 0.008, 0.88)
        blade.data.materials.append(neon_mat)
        parts.append(blade)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.45))
        guard = bpy.context.active_object
        guard.scale = (0.14, 0.024, 0.022)
        guard.data.materials.append(dark_mat)
        parts.append(guard)
        bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.014, depth=0.22, location=(0.0, 0.0, 0.57))
        hilt = bpy.context.active_object
        hilt.data.materials.append(dark_mat)
        parts.append(hilt)
        merged = _join_objects(parts, "Kitbash_CyberKatana")
        merged.location = (0.02, chest_back_y + 0.045, cz - 0.04)
        merged.rotation_euler = (0.05, -0.52, 0.0)
        _attach_mesh_to_bone(merged, rig, bn)
        created.append("sword_back")

    elif att_type == "tail":
        bn, hips_pos, _ = _bone_pos("hips")
        if not bn:
            return []
        rings: list[tuple[Vector, float]] = []
        base_y = hips_back_y - 0.015
        base_z = hips_pos.z - 0.02
        # Queue continue organique en 14 anneaux, courbée en S élégant vers l'arrière et le haut
        for i in range(14):
            t = i / 13.0
            x = math.sin(t * math.pi * 1.1) * 0.075
            y = base_y + 0.46 * (t ** 0.92)
            z = base_z - 0.16 * math.sin(t * math.pi * 0.85) + 0.28 * (t ** 2.1)
            rad = 0.026 * ((1.0 - t) ** 0.72) + 0.003
            rings.append((Vector((x, y, z)), rad))
        tail = _build_curved_tube_mesh(
            "Kitbash_Tail",
            rings,
            sides=14,
            mat_body=dark_mat,
            mat_tip=neon_mat,
            tip_rings=3,
        )
        _attach_mesh_to_bone(tail, rig, bn)
        created.append("tail")

    elif att_type == "crown":
        bn, _, _ = _bone_pos("head")
        if not bn:
            return []
        parts = []
        rad = hw * 0.98
        base_z = crown_z - 0.012
        bpy.ops.mesh.primitive_torus_add(
            major_radius=rad,
            minor_radius=0.009,
            major_segments=32,
            minor_segments=10,
            location=(0.0, crown_y - 0.006, base_z),
            rotation=(0.14, 0.0, 0.0),
        )
        band = bpy.context.active_object
        for p in band.data.polygons:
            p.use_smooth = True
        band.data.materials.append(dark_mat)
        parts.append(band)
        # 5 pointes frontales + cristal central néon
        for idx_p, ang_deg in enumerate((-62, -31, 0, 31, 62)):
            ang = math.radians(ang_deg)
            h_spike = 0.068 if idx_p == 2 else (0.048 if idx_p in (1, 3) else 0.034)
            px = math.sin(ang) * rad
            py = crown_y - 0.006 - math.cos(ang) * rad
            bpy.ops.mesh.primitive_cone_add(
                vertices=4,
                radius1=0.014 if idx_p == 2 else 0.010,
                radius2=0.001,
                depth=h_spike,
                location=(px, py, base_z + h_spike * 0.45),
                rotation=(0.12, 0.0, ang),
            )
            sp = bpy.context.active_object
            sp.data.materials.append(neon_mat if idx_p == 2 else dark_mat)
            parts.append(sp)
        # Cristal flottant au centre
        bpy.ops.mesh.primitive_ico_sphere_add(
            subdivisions=1,
            radius=0.014,
            location=(0.0, crown_y - 0.006 - rad - 0.006, base_z + 0.036),
        )
        gem = bpy.context.active_object
        gem.scale = (0.7, 0.5, 1.45)
        bpy.ops.object.transform_apply(scale=True)
        gem.data.materials.append(neon_mat)
        parts.append(gem)
        merged = _join_objects(parts, "Kitbash_Crown")
        _attach_mesh_to_bone(merged, rig, bn)
        created.append("crown")

    elif att_type == "drone":
        bn, c_pos, c_tail = _bone_pos("upperChest", ["chest", "spine"])
        if not bn:
            return []
        cz = max(c_tail.z + 0.16, crown_z - 0.08)
        loc = Vector((-0.28, crown_y + 0.04, cz))
        parts = []
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.052, location=loc)
        core = bpy.context.active_object
        for p in core.data.polygons:
            p.use_smooth = True
        core.data.materials.append(dark_mat)
        parts.append(core)
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.075,
            minor_radius=0.006,
            major_segments=28,
            minor_segments=10,
            location=loc,
            rotation=(0.45, 0.35, 0.0),
        )
        ring = bpy.context.active_object
        for p in ring.data.polygons:
            p.use_smooth = True
        ring.data.materials.append(neon_mat)
        parts.append(ring)
        # Œil optique face avant (-Y)
        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=14,
            ring_count=10,
            radius=0.019,
            location=(loc.x, loc.y - 0.045, loc.z),
        )
        lens = bpy.context.active_object
        lens.data.materials.append(neon_mat)
        parts.append(lens)
        merged = _join_objects(parts, "Kitbash_Drone")
        _attach_mesh_to_bone(merged, rig, bn)
        created.append("drone")

    elif att_type == "staff":
        bn, c_pos, c_tail = _bone_pos("upperChest", ["chest", "spine"])
        if not bn:
            return []
        cz = (c_pos.z + c_tail.z) * 0.5 + 0.02
        parts = []
        bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.013, depth=1.28, location=(0.0, 0.0, 0.0))
        shaft = bpy.context.active_object
        for p in shaft.data.polygons:
            p.use_smooth = True
        shaft.data.materials.append(dark_mat)
        parts.append(shaft)
        # Anneau de tête du bâton
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.075,
            minor_radius=0.009,
            major_segments=28,
            minor_segments=10,
            location=(0.0, 0.0, 0.69),
            rotation=(math.pi * 0.5, 0.0, 0.0),
        )
        head_ring = bpy.context.active_object
        head_ring.data.materials.append(dark_mat)
        parts.append(head_ring)
        # Cristal d'énergie au centre de l'anneau
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.038, location=(0.0, 0.0, 0.69))
        orb = bpy.context.active_object
        orb.scale = (0.75, 0.75, 1.35)
        bpy.ops.object.transform_apply(scale=True)
        orb.data.materials.append(neon_mat)
        parts.append(orb)
        merged = _join_objects(parts, "Kitbash_ArcaneStaff")
        merged.location = (-0.02, chest_back_y + 0.05, cz - 0.04)
        merged.rotation_euler = (0.04, 0.44, 0.0)
        _attach_mesh_to_bone(merged, rig, bn)
        created.append("staff")

    elif att_type == "scarf":
        bn, n_pos, _ = _bone_pos("neck", ["upperChest", "chest"])
        if not bn:
            return []
        parts = []
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.076,
            minor_radius=0.022,
            major_segments=28,
            minor_segments=12,
            location=(0.0, n_pos.y - 0.004, n_pos.z + 0.006),
            rotation=(0.12, 0.0, 0.0),
        )
        collar = bpy.context.active_object
        collar.scale = (1.05, 1.0, 1.25)
        bpy.ops.object.transform_apply(scale=True)
        for p in collar.data.polygons:
            p.use_smooth = True
        collar.data.materials.append(dark_mat)
        parts.append(collar)
        # Liseré néon frontal du col
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.095,
            minor_radius=0.005,
            major_segments=28,
            minor_segments=8,
            location=(0.0, n_pos.y - 0.006, n_pos.z + 0.018),
            rotation=(0.12, 0.0, 0.0),
        )
        trim = bpy.context.active_object
        trim.data.materials.append(neon_mat)
        parts.append(trim)
        # Pan flottant arrière
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=4, y_subdivisions=8, size=1.0)
        tail_sc = bpy.context.active_object
        for v in tail_sc.data.vertices:
            t = 0.5 - v.co.y
            v.co.x = v.co.x * (0.08 + t * 0.06) + 0.04 + math.sin(t * 3.5) * 0.03
            v.co.z = n_pos.z - t * 0.48
            v.co.y = chest_back_y + 0.025 + t * 0.14
        tail_sc.data.update()
        solid = tail_sc.modifiers.new("Thick", "SOLIDIFY")
        solid.thickness = 0.006
        bpy.context.view_layer.objects.active = tail_sc
        bpy.ops.object.modifier_apply(modifier=solid.name)
        for p in tail_sc.data.polygons:
            p.use_smooth = True
        tail_sc.data.materials.append(dark_mat)
        parts.append(tail_sc)
        merged = _join_objects(parts, "Kitbash_CyberScarf")
        _attach_mesh_to_bone(merged, rig, bn)
        created.append("scarf")

    return created


def _render_studio_thumbnail(
    rig: bpy.types.Object,
    bmap: dict[str, str],
    out_png: Path,
    accent_hex: str = "#00E5FF",
) -> bool:
    """Rend une miniature studio PNG 768x960 (Cycles CPU rapide) en A-Pose élégante avec socle néon."""
    try:
        # Passer doucement les bras en A-Pose naturelle uniquement pour le rendu miniature
        bpy.context.view_layer.objects.active = rig
        for key, angle_deg in (("leftUpperArm", -52.0), ("rightUpperArm", 52.0)):
            bn = bmap.get(key)
            if bn and bn in rig.pose.bones:
                pb = rig.pose.bones[bn]
                pb.rotation_mode = "XYZ"
                pb.rotation_euler.y += math.radians(angle_deg)
        for key, angle_deg in (("leftLowerArm", -8.0), ("rightLowerArm", 8.0)):
            bn = bmap.get(key)
            if bn and bn in rig.pose.bones:
                pb = rig.pose.bones[bn]
                pb.rotation_mode = "XYZ"
                pb.rotation_euler.y += math.radians(angle_deg)
        bpy.context.view_layer.update()

        # Mesurer la hauteur totale visible (incluant halo/cornes/ailes)
        max_z = 1.65
        for o in bpy.data.objects:
            if o.type == "MESH":
                for c in o.bound_box:
                    wz = (o.matrix_world @ Vector(c)).z
                    if wz > max_z:
                        max_z = wz

        # Socle studio sombre + anneau néon au sol
        bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.62, depth=0.02, location=(0.0, 0.0, -0.012))
        floor = bpy.context.active_object
        floor.data.materials.append(_make_kitbash_mat("Thumb_Floor", "#0B1120", roughness=0.35, metallic=0.5))

        bpy.ops.mesh.primitive_torus_add(major_radius=0.52, minor_radius=0.008, major_segments=48, minor_segments=10, location=(0.0, 0.0, 0.004))
        ring = bpy.context.active_object
        ring.data.materials.append(_make_kitbash_mat("Thumb_Ring", accent_hex, roughness=0.1, metallic=0.2, emissive_hex=accent_hex, emissive_strength=3.0))

        sc = bpy.context.scene
        sc.render.engine = "CYCLES"
        sc.cycles.device = "CPU"
        sc.cycles.samples = 14
        sc.cycles.max_bounces = 2
        sc.cycles.use_denoising = False
        sc.render.resolution_x = 768
        sc.render.resolution_y = 960
        sc.render.image_settings.file_format = "PNG"
        sc.render.film_transparent = False

        w = sc.world or bpy.data.worlds.new("ThumbWorld")
        sc.world = w
        if w.node_tree:
            bg = w.node_tree.nodes.get("Background")
            if bg:
                bg.inputs[0].default_value = (0.035, 0.052, 0.095, 1.0)
                bg.inputs[1].default_value = 0.85

        # Caméra portrait/corps entier cadrée sur [0 .. max_z + 0.1]
        center_z = max_z * 0.50
        dist = max(2.65, max_z * 1.65)
        cam_data = bpy.data.cameras.new("ThumbCam")
        cam_data.lens = 48.0
        cam = bpy.data.objects.new("ThumbCam", cam_data)
        bpy.context.collection.objects.link(cam)
        cam.location = (0.34, -dist, center_z + 0.06)
        look_dir = Vector((0.0, 0.0, center_z)) - cam.location
        cam.rotation_euler = look_dir.to_track_quat("-Z", "Y").to_euler()
        sc.camera = cam

        # Éclairage 3 points studio
        ar, ag, ab, _ = _hex_to_linear_rgba(accent_hex)
        for nm, loc, energy, col in [
            ("Thumb_Key", (1.6, -2.4, 2.4), 190.0, (1.0, 0.97, 0.94)),
            ("Thumb_Fill", (-1.9, -1.9, 1.5), 95.0, (0.70, 0.86, 1.0)),
            ("Thumb_Rim", (0.15, 2.0, 2.1), 185.0, (max(0.2, ar), max(0.2, ag), max(0.2, ab))),
        ]:
            ld = bpy.data.lights.new(nm, type="AREA")
            ld.energy = energy
            ld.color = col
            ld.size = 1.3
            lo = bpy.data.objects.new(nm, ld)
            bpy.context.collection.objects.link(lo)
            lo.location = loc
            lo.rotation_euler = (Vector((0.0, 0.0, center_z)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

        out_png.parent.mkdir(parents=True, exist_ok=True)
        sc.render.filepath = str(out_png)
        bpy.ops.render.render(write_still=True)
        return out_png.is_file()
    except Exception:
        return False


def _detect_front_yaw_rad(rig: bpy.types.Object, bmap: dict[str, str]) -> float:
    """Détermine la rotation Z (0 ou π) pour que l'avatar regarde vers -Y (caméra frontale).

    En coordonnées Blender (+X à droite de la caméra regardant +Y depuis -Y) :
    un personnage regardant vers -Y a son épaule/œil GAUCHE à +X et son épaule/œil DROIT à -X.
    """
    for left_key, right_key in (("leftEye", "rightEye"), ("leftUpperArm", "rightUpperArm"), ("leftShoulder", "rightShoulder")):
        l_bn = bmap.get(left_key)
        r_bn = bmap.get(right_key)
        if l_bn and r_bn and l_bn in rig.data.bones and r_bn in rig.data.bones:
            lx = (rig.matrix_world @ rig.data.bones[l_bn].head_local).x
            rx = (rig.matrix_world @ rig.data.bones[r_bn].head_local).x
            if abs(lx - rx) > 1e-4:
                return 0.0 if lx > rx else math.pi
    orig_spec = getattr(getattr(rig.data, "vrm_addon_extension", None), "spec_version", "1.0")
    return math.pi if str(orig_spec).startswith("0") else 0.0


def _mode_turntable_360(cfg: dict[str, Any]) -> dict[str, Any]:
    """Rend une séquence 360° dual-caméra (plein pied + gros plan visage) pour cohérence vidéo IA & fiches 4 vues."""
    _clear_scene()
    src = Path(cfg["source_vrm"])
    if not src.is_file():
        raise FileNotFoundError(f"Modèle VRM introuvable : {src}")

    ext = src.suffix.lower()
    if ext == ".vrm":
        bpy.ops.import_scene.vrm(filepath=str(src))
    elif ext in {".glb", ".gltf"}:
        bpy.ops.import_scene.gltf(filepath=str(src))
    else:
        raise ValueError(f"Format non supporté pour turntable_360 : {ext}")

    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not armatures:
        raise RuntimeError("Aucune armature trouvée dans le modèle")
    rig = armatures[0]
    bmap = _get_vrm_bone_map(rig)
    orig_spec = getattr(getattr(rig.data, "vrm_addon_extension", None), "spec_version", "1.0")

    # A-Pose naturelle identique à la miniature studio (bras détendus pour exposer le torse et les côtés)
    bpy.context.view_layer.objects.active = rig
    for key, angle_deg in (("leftUpperArm", -50.0), ("rightUpperArm", 50.0)):
        bn = bmap.get(key)
        if bn and bn in rig.pose.bones:
            pb = rig.pose.bones[bn]
            pb.rotation_mode = "XYZ"
            pb.rotation_euler.y += math.radians(angle_deg)
    for key, angle_deg in (("leftLowerArm", -8.0), ("rightLowerArm", 8.0)):
        bn = bmap.get(key)
        if bn and bn in rig.pose.bones:
            pb = rig.pose.bones[bn]
            pb.rotation_mode = "XYZ"
            pb.rotation_euler.y += math.radians(angle_deg)
    bpy.context.view_layer.update()

    base_yaw = _detect_front_yaw_rad(rig, bmap)
    rig.rotation_mode = "XYZ"
    rig.rotation_euler.z = base_yaw
    bpy.context.view_layer.update()

    # Mesure anatomique exacte (hauteur totale + hauteur tête)
    max_z = 1.65
    for o in bpy.data.objects:
        if o.type == "MESH":
            for c in o.bound_box:
                wz = (o.matrix_world @ Vector(c)).z
                if wz > max_z:
                    max_z = wz

    landmarks = _measure_avatar_landmarks(rig, bmap)
    head_z = float(landmarks.get("eye_z") or (max_z * 0.86))

    accent_hex = str(cfg.get("accent_color") or "#00E5FF")
    frames = max(4, min(72, int(cfg.get("frames") or 24)))
    samples = max(4, min(32, int(cfg.get("samples") or 8)))
    panel_w = int(cfg.get("panel_width") or 640)
    panel_h = int(cfg.get("panel_height") or 720)
    frames_dir = Path(cfg["frames_dir"])
    frames_dir.mkdir(parents=True, exist_ok=True)

    # Socle studio neutre + anneau néon discret
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.60, depth=0.02, location=(0.0, 0.0, -0.012))
    floor = bpy.context.active_object
    floor.data.materials.append(_make_kitbash_mat("TT_Floor", "#0F172A", roughness=0.4, metallic=0.35))

    bpy.ops.mesh.primitive_torus_add(
        major_radius=0.50, minor_radius=0.007, major_segments=48, minor_segments=10, location=(0.0, 0.0, 0.004)
    )
    ring = bpy.context.active_object
    ring.data.materials.append(
        _make_kitbash_mat("TT_Ring", accent_hex, roughness=0.12, metallic=0.2, emissive_hex=accent_hex, emissive_strength=2.4)
    )

    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.max_bounces = 2
    sc.cycles.use_denoising = False
    sc.render.resolution_x = panel_w
    sc.render.resolution_y = panel_h
    sc.render.image_settings.file_format = "PNG"
    sc.render.film_transparent = False

    w = sc.world or bpy.data.worlds.new("TTWorld")
    sc.world = w
    if w.node_tree:
        bg = w.node_tree.nodes.get("Background")
        if bg:
            bg.inputs[0].default_value = (0.06, 0.08, 0.13, 1.0)
            bg.inputs[1].default_value = 0.95

    # Éclairage studio 360° homogène (évite les ombres bouchées sur le dos ou les profils)
    center_z = max_z * 0.50
    ar, ag, ab, _ = _hex_to_linear_rgba(accent_hex)
    for nm, loc, energy, col in [
        ("TT_KeyFront", (1.5, -2.5, 2.3), 185.0, (1.0, 0.98, 0.96)),
        ("TT_FillLeft", (-2.1, -1.6, 1.6), 115.0, (0.85, 0.93, 1.0)),
        ("TT_BackRim", (0.2, 2.3, 2.1), 150.0, (0.85, 0.92, 1.0)),
        ("TT_AccentSide", (2.2, 1.0, 1.5), 90.0, (max(0.35, ar), max(0.35, ag), max(0.35, ab))),
    ]:
        ld = bpy.data.lights.new(nm, type="AREA")
        ld.energy = energy
        ld.color = col
        ld.size = 1.6
        lo = bpy.data.objects.new(nm, ld)
        bpy.context.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector((0.0, 0.0, center_z)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

    # Caméra 1 : Plein pied verrouillée (zéro mouvement caméra)
    full_dist = max(2.55, max_z * 1.62)
    cam_full_data = bpy.data.cameras.new("TT_CamFull")
    cam_full_data.lens = 50.0
    cam_full = bpy.data.objects.new("TT_CamFull", cam_full_data)
    bpy.context.collection.objects.link(cam_full)
    cam_full.location = (0.0, -full_dist, center_z + 0.04)
    cam_full.rotation_euler = (Vector((0.0, 0.0, center_z)) - cam_full.location).to_track_quat("-Z", "Y").to_euler()

    # Caméra 2 : Gros plan visage / buste verrouillée
    cam_head_data = bpy.data.cameras.new("TT_CamHead")
    cam_head_data.lens = 70.0
    cam_head = bpy.data.objects.new("TT_CamHead", cam_head_data)
    bpy.context.collection.objects.link(cam_head)
    cam_head.location = (0.0, -1.05, head_z + 0.01)
    cam_head.rotation_euler = (Vector((0.0, 0.0, head_z - 0.02)) - cam_head.location).to_track_quat("-Z", "Y").to_euler()

    full_files: list[str] = []
    head_files: list[str] = []
    for i in range(frames):
        # Rotation horaire vue de dessus : 0°=FRONT, 90°=RIGHT, 180°=BACK, 270°=LEFT
        angle_rad = base_yaw - (2.0 * math.pi * i / frames)
        rig.rotation_euler.z = angle_rad
        bpy.context.view_layer.update()

        f_full = frames_dir / f"full_{i:03d}.png"
        sc.camera = cam_full
        sc.render.filepath = str(f_full)
        bpy.ops.render.render(write_still=True)
        full_files.append(str(f_full))

        f_head = frames_dir / f"head_{i:03d}.png"
        sc.camera = cam_head
        sc.render.filepath = str(f_head)
        bpy.ops.render.render(write_still=True)
        head_files.append(str(f_head))

    return {
        "source_vrm": src.name,
        "spec_version": str(orig_spec),
        "base_yaw_deg": round(math.degrees(base_yaw), 1),
        "frames": frames,
        "samples": samples,
        "panel_size": [panel_w, panel_h],
        "max_z": round(max_z, 3),
        "head_z": round(head_z, 3),
        "full_files": full_files,
        "head_files": head_files,
    }


def _mode_remix_vrm(cfg: dict[str, Any]) -> dict[str, Any]:
    """Importe une base VRM propre (0.x ou 1.0), greffe des pièces 3D kitbash / swap coiffure, et ré-exporte en VRM + GLB Godot."""
    _clear_scene()
    src = Path(cfg["source_vrm"])
    if not src.is_file():
        raise FileNotFoundError(f"Base VRM introuvable : {src}")

    bpy.ops.import_scene.vrm(filepath=str(src))
    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not armatures:
        raise RuntimeError("Aucune armature VRM trouvée dans le modèle de base")
    rig = armatures[0]
    bmap = _get_vrm_bone_map(rig)
    orig_spec = rig.data.vrm_addon_extension.spec_version

    # Swap coiffure optionnel depuis un autre VRM
    swap_hair_path = cfg.get("swap_hair_vrm")
    swapped_hair = None
    if swap_hair_path and Path(swap_hair_path).is_file():
        head_bn = bmap.get("head")
        if head_bn and head_bn in rig.data.bones:
            base_head_z = (rig.matrix_world @ rig.data.bones[head_bn].head_local).z
            # Masquer/retirer l'ancienne coiffure de la base
            for o in list(rig.children):
                if o.type == "MESH" and "hair" in o.name.lower():
                    bpy.data.objects.remove(o, do_unlink=True)
            before_objs = set(bpy.data.objects)
            bpy.ops.import_scene.vrm(filepath=str(swap_hair_path))
            new_objs = [o for o in bpy.data.objects if o not in before_objs]
            donor_rig = next((o for o in new_objs if o.type == "ARMATURE"), None)
            donor_head_z = base_head_z
            if donor_rig:
                dbmap = _get_vrm_bone_map(donor_rig)
                dh = dbmap.get("head")
                if dh and dh in donor_rig.data.bones:
                    donor_head_z = (donor_rig.matrix_world @ donor_rig.data.bones[dh].head_local).z
            hair_meshes = [o for o in new_objs if o.type == "MESH" and ("hair" in o.name.lower() or any(m and "hair" in m.name.lower() for m in o.data.materials))]
            dz = base_head_z - donor_head_z
            for hm in hair_meshes:
                for v in hm.data.vertices:
                    v.co.z += dz
                hm.data.update()
                _attach_mesh_to_bone(hm, rig, head_bn)
                swapped_hair = Path(swap_hair_path).name
            # Nettoyer les autres objets du donneur
            for o in new_objs:
                if o not in hair_meshes and o.name in bpy.data.objects:
                    bpy.data.objects.remove(o, do_unlink=True)

    # Greffer les pièces kitbash demandées
    attachments = list(cfg.get("attachments") or [])
    primary_hex = str(cfg.get("primary_color") or "#1E293B")
    accent_hex = str(cfg.get("accent_color") or "#00E5FF")
    accessories_dir = Path(cfg.get("accessories_dir") or (Path(__file__).resolve().parent / "assets" / "accessories"))

    landmarks = _measure_avatar_landmarks(rig, bmap)
    added_parts: list[str] = []
    if swapped_hair:
        added_parts.append(f"hair_swap:{swapped_hair}")
    for att in attachments:
        res_parts = _build_kitbash_attachment(
            str(att).strip().lower(),
            rig,
            bmap,
            primary_hex,
            accent_hex,
            accessories_dir,
            landmarks=landmarks,
        )
        added_parts.extend(res_parts)

    # Mettre à jour métadonnées (en conservant la spec VRM d'origine pour préserver 100% des expressions & spring bones)
    name = str(cfg.get("name") or f"{src.stem}_Remix").strip()
    author = str(cfg.get("author") or "LBG Studios")
    if orig_spec == "1.0":
        _set_vrm1_metadata(rig, title=name, author=author)
    else:
        meta0 = rig.data.vrm_addon_extension.vrm0.meta
        meta0.title = name
        meta0.author = author

    out_vrm = Path(cfg["out_vrm"])
    out_glb = Path(cfg["out_glb"]) if cfg.get("out_glb") else None

    out_vrm.parent.mkdir(parents=True, exist_ok=True)
    _select_rig_and_meshes(rig)

    vrm_res = bpy.ops.export_scene.vrm(filepath=str(out_vrm))
    if "FINISHED" not in vrm_res or not out_vrm.is_file():
        raise RuntimeError(f"Échec export Remix VRM : {vrm_res}")

    glb_size = 0
    if out_glb is not None:
        out_glb.parent.mkdir(parents=True, exist_ok=True)
        _select_rig_and_meshes(rig)
        bpy.ops.export_scene.gltf(
            filepath=str(out_glb),
            export_format="GLB",
            use_selection=True,
            export_materials="EXPORT",
            export_skins=True,
            export_animations=True,
            export_yup=True,
        )
        if out_glb.is_file():
            glb_size = out_glb.stat().st_size

    tri_count = sum(
        sum(max(1, len(p.vertices) - 2) for p in obj.data.polygons)
        for obj in [rig, *rig.children]
        if obj.type == "MESH"
    )
    thumb_path = None
    if cfg.get("out_thumb"):
        tp = Path(cfg["out_thumb"])
        if _render_studio_thumbnail(rig, bmap, tp, accent_hex=accent_hex):
            thumb_path = str(tp)

    return {
        "vrm_path": str(out_vrm),
        "vrm_size_bytes": out_vrm.stat().st_size,
        "glb_path": str(out_glb) if out_glb else None,
        "glb_size_bytes": glb_size,
        "thumb_path": thumb_path,
        "triangles": tri_count,
        "bones": len(rig.data.bones),
        "base_vrm": src.name,
        "spec_version": orig_spec,
        "parts": added_parts or ["base_only"],
    }


def _mode_convert_anim(cfg: dict[str, Any]) -> dict[str, Any]:
    """Convertit une animation .fbx / .bvh en .vrma natif via VRM Add-on."""
    _clear_scene()
    src = Path(cfg["source_path"])
    if not src.is_file():
        raise FileNotFoundError(f"Animation source introuvable : {src}")

    ext = src.suffix.lower()
    if ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(src))
    elif ext == ".bvh":
        bpy.ops.import_anim.bvh(filepath=str(src))
    else:
        raise ValueError(f"Format d'animation non supporté : {ext}")

    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not armatures:
        raise RuntimeError("Aucune armature trouvée dans l'animation")
    rig = armatures[0]
    rig.data.vrm_addon_extension.spec_version = "1.0"
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)

    # Mapping direct exact 1:1 si les noms de bones correspondent déjà aux noms VRM 1.0
    # (évite les décalages d'un cran de l'auto-mapper structurel sur les BVH custom).
    hb_root = rig.data.vrm_addon_extension.vrm1.humanoid.human_bones
    bone_by_norm = {b.name.lower().replace("_", "").replace("-", ""): b.name for b in rig.data.bones}
    direct_matches: list[tuple[Any, str]] = []
    for attr in dir(hb_root):
        if attr.startswith("_"):
            continue
        prop = getattr(hb_root, attr, None)
        node = getattr(prop, "node", None) if prop is not None else None
        if node is None or not hasattr(node, "bone_name"):
            continue
        cand = bone_by_norm.get(attr.lower().replace("_", ""))
        if cand:
            direct_matches.append((node, cand))

    mapped_count = 0
    if len(direct_matches) >= 15:
        for node, bname in direct_matches:
            node.bone_name = bname
            mapped_count += 1
    else:
        bpy.ops.vrm.assign_vrm1_humanoid_human_bones_automatically(armature_object_name=rig.name)
        for attr in dir(hb_root):
            if attr.startswith("_"):
                continue
            prop = getattr(hb_root, attr, None)
            node = getattr(prop, "node", None) if prop is not None else None
            if node is not None and hasattr(node, "bone_name") and node.bone_name:
                mapped_count += 1

    out_vrma = Path(cfg["out_vrma"])
    out_vrma.parent.mkdir(parents=True, exist_ok=True)
    res = bpy.ops.export_scene.vrma(filepath=str(out_vrma), armature_object_name=rig.name)
    if "FINISHED" not in res or not out_vrma.is_file():
        raise RuntimeError(f"Échec export VRMA : {res}")

    return {
        "vrma_path": str(out_vrma),
        "vrma_size_bytes": out_vrma.stat().st_size,
        "bones": len(rig.data.bones),
        "vrm_human_bones_mapped": mapped_count,
    }


def main() -> None:
    if "--" not in sys.argv:
        raise SystemExit("Usage: blender --background --python blender_vrm_worker.py -- <job.json>")
    job_path = Path(sys.argv[sys.argv.index("--") + 1])
    cfg = json.loads(job_path.read_text(encoding="utf-8"))
    mode = cfg.get("mode", "create_mpfb")
    result_path = Path(cfg["result_json"])

    try:
        if mode == "create_mpfb":
            data = _mode_create_mpfb(cfg)
        elif mode == "list_mpfb_assets":
            data = _mode_list_mpfb_assets()
        elif mode == "convert_to_vrm":
            data = _mode_convert_to_vrm(cfg)
        elif mode == "remix_vrm":
            data = _mode_remix_vrm(cfg)
        elif mode == "convert_anim":
            data = _mode_convert_anim(cfg)
        elif mode == "turntable_360":
            data = _mode_turntable_360(cfg)
        elif mode == "upgrade_anatomy":
            data = _mode_upgrade_anatomy(cfg)
        else:
            raise ValueError(f"Mode inconnu : {mode}")
        payload = {"ok": True, "mode": mode, **data}
    except Exception as exc:
        import traceback
        payload = {
            "ok": False,
            "mode": mode,
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(),
        }

    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    if not payload["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
