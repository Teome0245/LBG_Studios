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


def _export_vrm_and_godot_glb(
    rig_obj: bpy.types.Object,
    out_vrm: Path,
    out_glb: Path | None = None,
) -> dict[str, Any]:
    out_vrm.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    rig_obj.select_set(True)
    for child in rig_obj.children:
        if child.type == "MESH":
            child.select_set(True)
    bpy.context.view_layer.objects.active = rig_obj

    vrm_res = bpy.ops.export_scene.vrm(filepath=str(out_vrm))
    if "FINISHED" not in vrm_res or not out_vrm.is_file():
        raise RuntimeError(f"Échec export VRM 1.0 : {vrm_res}")
    _fix_glb_material_alpha_modes(out_vrm)

    glb_size = 0
    if out_glb is not None:
        out_glb.parent.mkdir(parents=True, exist_ok=True)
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
            _fix_glb_material_alpha_modes(out_glb)
            glb_size = out_glb.stat().st_size

    tri_count = 0
    for obj in [rig_obj, *rig_obj.children]:
        if obj.type == "MESH":
            tri_count += sum(max(1, len(p.vertices) - 2) for p in obj.data.polygons)

    return {
        "vrm_path": str(out_vrm),
        "vrm_size_bytes": out_vrm.stat().st_size,
        "glb_path": str(out_glb) if out_glb else None,
        "glb_size_bytes": glb_size,
        "triangles": tri_count,
        "bones": len(rig_obj.data.bones),
    }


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

    AssetService.update_all_asset_lists()
    return {
        "system_assets_installed": AssetService.system_assets_pack_is_installed(),
        "hair": sorted(AssetService.get_asset_list("hair").keys()),
        "clothes": sorted(AssetService.get_asset_list("clothes").keys()),
        "skins": sorted(AssetService.get_asset_list("skins").keys()),
        "eyebrows": sorted(AssetService.get_asset_list("eyebrows").keys()),
        "eyelashes": sorted(AssetService.get_asset_list("eyelashes").keys()),
        "outfit_presets": list(OUTFIT_PRESETS.keys()),
    }


def _mode_create_mpfb(cfg: dict[str, Any]) -> dict[str, Any]:
    from bl_ext.blender_org.mpfb.services.assetservice import AssetService
    from bl_ext.blender_org.mpfb.services.humanservice import HumanService
    from bl_ext.blender_org.mpfb.services.targetservice import TargetService

    _clear_scene()
    AssetService.update_all_asset_lists()

    name = str(cfg.get("name") or "LBG_Character").strip()
    macro = TargetService.get_default_macro_info_dict()
    for key in ("gender", "age", "muscle", "weight", "proportions", "cupsize", "firmness"):
        if key in cfg and cfg[key] is not None:
            macro[key] = max(0.0, min(1.0, float(cfg[key])))
    # Maintenir height=0.5 pour un alignement rig/mesh au millimètre, puis appliquer la stature demandée uniformément
    desired_height_param = max(0.0, min(1.0, float(cfg.get("height", 0.5) if cfg.get("height") is not None else 0.5)))
    macro["height"] = 0.5

    is_male = macro.get("gender", 0.5) >= 0.5

    # 1. Créer le basemesh MPFB2 + rig game_engine 53 bones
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
    rig = HumanService.add_builtin_rig(human, "game_engine", import_weights=True)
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
    skin_candidates = [
        skin_pref,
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

    # 6. Figer les shape keys morpho et SUPPRIMER DÉFINITIVEMENT HelperGeometry & JointCubes !
    for obj in list(rig.children):
        if obj.type != "MESH":
            continue
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        if obj.data.shape_keys:
            try:
                bpy.ops.mpfb.bake_shapekeys()
            except Exception:
                # Fallback natif Blender pour supprimer les shape keys en gardant la forme actuelle
                try:
                    bpy.ops.object.shape_key_remove(all=True, apply_mix=True)
                except Exception:
                    pass
        if obj == human:
            try:
                bpy.ops.mpfb.delete_helpers()
            except Exception as exc:
                print(f"[blender_vrm_worker] Warn delete_helpers: {exc}")
        # Appliquer les modifiers MASK (ex: masquage peau sous vêtements généré par MPFB2)
        # pour supprimer définitivement la peau cachée et éviter tout clipping !
        for mod in list(obj.modifiers):
            if mod.type == "MASK":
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
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        arm_mod = next((m for m in obj.modifiers if m.type == "ARMATURE"), None)
        if arm_mod:
            arm_mod.show_viewport = True
            arm_mod.show_render = True
            try:
                bpy.ops.object.modifier_apply(modifier=arm_mod.name)
                new_mod = obj.modifiers.new(name="Armature", type="ARMATURE")
                new_mod.object = rig
            except Exception as exc:
                print(f"[blender_vrm_worker] Warn apply T-pose on {obj.name}: {exc}")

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
    min_z = min((human.matrix_world @ Vector(c)).z for c in human.bound_box)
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
                obj.data.update()
        bpy.context.view_layer.update()

    out_vrm = Path(cfg["out_vrm"])
    out_glb = Path(cfg["out_glb"]) if cfg.get("out_glb") else None
    export_info = _export_vrm_and_godot_glb(rig, out_vrm, out_glb)
    export_info["parts"] = equipped_parts
    export_info["license"] = "CC0 (100% original MPFB2 + MakeHuman CC0 Assets — commercial OK)"
    export_info["macro"] = macro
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

    if armatures:
        rig = armatures[0]
    else:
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
    bpy.ops.vrm.assign_vrm1_humanoid_human_bones_automatically(armature_object_name=rig.name)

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
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    for child in rig.children:
        if child.type == "MESH":
            child.select_set(True)
    bpy.context.view_layer.objects.active = rig

    vrm_res = bpy.ops.export_scene.vrm(filepath=str(out_vrm))
    if "FINISHED" not in vrm_res or not out_vrm.is_file():
        raise RuntimeError(f"Échec export Remix VRM : {vrm_res}")

    glb_size = 0
    if out_glb is not None:
        out_glb.parent.mkdir(parents=True, exist_ok=True)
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
