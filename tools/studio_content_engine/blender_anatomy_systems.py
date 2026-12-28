"""Système anatomique génital, périnéal et digestif procédural (100% interne CC0) pour avatars VRM 1.0.

v6 — Géométrie organique continue conformée sur la surface exacte de `body_mesh` (BVHTree),
transfert de poids de skinning (KDTree), textures dégradées 256×256 et shader assorti au corps
(unlit `KHR_materials_unlit` sur bases VRoid pour éviter toute décoloration lumineuse en Web CAS).
"""

from __future__ import annotations

import math
import tempfile
from pathlib import Path
from typing import Any

ANAT_BODY_MORPH_NAMES: tuple[str, ...] = (
    "Anat_Throat_Swallow",
    "Anat_Breathing_Chest",
    "Anat_Breathing_Belly",
    "Anat_Stomach_Full",
    "Anat_Belly_Distend",
    "Anat_Pelvic_Relax",
    "Anat_Anal_Open",
    "Anat_Anal_Body_Dilate",
    "Anat_Pelvic_Depth_Bulge",
)

ANAT_GENITAL_MORPH_NAMES_F: tuple[str, ...] = (
    "Anat_Vulva_Open",
    "Anat_Vulva_Swelling",
    "Anat_Clit_Expose",
    "Anat_Anal_Sphincter_Open",
    "Anat_Vaginal_Dilate",
    "Anat_Anal_Dilate",
    "Anat_Canal_Depth",
)

ANAT_GENITAL_MORPH_NAMES_M: tuple[str, ...] = (
    "Anat_Phallus_Erect",
    "Anat_Phallus_Length",
    "Anat_Phallus_Girth",
    "Anat_Scrotum_Hang",
    "Anat_Anal_Sphincter_Open",
    "Anat_Anal_Dilate",
    "Anat_Phallus_Angle_Up",
    "Anat_Phallus_Angle_Down",
)


def srgb_to_linear(c: float) -> float:
    """Convertit un canal couleur sRGB [0..1] en linéaire pour Principled BSDF Blender."""
    val = max(0.0, min(1.0, float(c)))
    if val <= 0.04045:
        return val / 12.92
    return ((val + 0.055) / 1.055) ** 2.4


def _gauss(dist: float, radius: float) -> float:
    if radius <= 1e-6 or dist >= radius:
        return 0.0
    t = dist / radius
    return math.exp(-t * t * 3.0) * (1.0 - t * t)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if abs(edge1 - edge0) < 1e-8:
        return 0.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _lerp3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    w = max(0.0, min(1.0, float(t)))
    return (
        a[0] + (b[0] - a[0]) * w,
        a[1] + (b[1] - a[1]) * w,
        a[2] + (b[2] - a[2]) * w,
    )


def compute_pelvic_landmarks(
    hips_pos: tuple[float, float, float],
    thigh_l_pos: tuple[float, float, float],
    thigh_r_pos: tuple[float, float, float],
    crotch_z: float,
    front_y: float,
    back_y: float,
    forward_sign: float = -1.0,
) -> dict[str, tuple[float, float, float] | float]:
    """Calcule les ancres pelviennes anatomiques sur la ligne médiane réelle (espace local rig Z-up)."""
    hx, _hy, hz = hips_pos
    hip_width = max(0.055, min(0.16, abs(thigh_l_pos[0] - thigh_r_pos[0]) * 0.5))
    fs = -1.0 if forward_sign < 0.0 else 1.0

    y_min = min(front_y, back_y)
    y_max = max(front_y, back_y)
    f_edge = y_min if fs < 0.0 else y_max
    b_edge = y_max if fs < 0.0 else y_min

    # crotch_z est désormais mesuré sur la ligne médiane exacte (plus le bas des cuisses)
    mid_y = (f_edge + b_edge) * 0.5
    crotch_center = (hx, mid_y, crotch_z)
    vulva_y = f_edge - fs * 0.044
    vulva_pos = (hx, vulva_y, crotch_z + 0.008)

    phallus_root = (hx, f_edge - fs * 0.016, crotch_z + 0.022)
    scrotum_pos = (hx, f_edge - fs * 0.040, crotch_z - 0.002)

    anus_y = mid_y - fs * 0.028
    anus_pos = (hx, anus_y, crotch_z + 0.012)

    return {
        "hip_width": float(hip_width),
        "forward_sign": float(fs),
        "crotch_center": crotch_center,
        "vulva_pos": vulva_pos,
        "phallus_root": phallus_root,
        "scrotum_pos": scrotum_pos,
        "anus_pos": anus_pos,
        "pelvis_z": float(hz),
        "front_y": float(f_edge),
        "back_y": float(b_edge),
    }


def _find_bone(rig: Any, candidates: tuple[str, ...]) -> str | None:
    import re

    ignored = ("scalecompensation", "targeting", "_ik_", "ctrl_", "ik_", "twist")
    bones_low = {b.name.lower(): b.name for b in rig.data.bones if not any(t in b.name.lower() for t in ignored)}
    bones_norm = {re.sub(r"(?:_\d+)+$", "", k): v for k, v in bones_low.items()}
    for c in candidates:
        if c in bones_low:
            return bones_low[c]
    for c in candidates:
        if c in bones_norm:
            return bones_norm[c]
    for c in candidates:
        for bn, orig in bones_norm.items():
            if bn.endswith(c):
                return orig
    return None


def _is_body_skin_mat_name(name: str) -> bool:
    ml = (name or "").lower()
    if any(x in ml for x in ("hair", "cloth", "shoe", "eye", "brow", "lash", "mucosa", "anatomy", "outline", "face")):
        return False
    return any(k in ml for k in ("body_00", "skin", "m_body", "femalepbr", "sukkub"))


def _is_any_skin_mat_name(name: str) -> bool:
    ml = (name or "").lower()
    if any(x in ml for x in ("hair", "cloth", "shoe", "eye", "brow", "lash", "mucosa", "anatomy", "outline")):
        return False
    return any(k in ml for k in ("skin", "body_00", "m_body", "femalepbr", "sukkub"))


def _find_body_mtoon1_source(body_mesh: Any) -> Any | None:
    """Retourne le bloc mtoon1 du matériau peau principal s'il est activé."""
    if body_mesh is None or body_mesh.type != "MESH":
        return None
    for mat in body_mesh.data.materials:
        if mat is None or not _is_body_skin_mat_name(mat.name):
            continue
        ext = getattr(mat, "vrm_addon_extension", None)
        mtoon1 = getattr(ext, "mtoon1", None) if ext else None
        if mtoon1 is not None and getattr(mtoon1, "enabled", False):
            return mtoon1
    return None


def _is_body_skin_unlit(body_mesh: Any) -> bool:
    """Détecte si la peau du corps utilise un shader unlit / Emission ou MToon."""
    if body_mesh is None or body_mesh.type != "MESH":
        return False
    for mat in body_mesh.data.materials:
        if mat is None or not _is_body_skin_mat_name(mat.name):
            continue
        ext = getattr(mat, "vrm_addon_extension", None)
        mtoon1 = getattr(ext, "mtoon1", None) if ext else None
        if mtoon1 is not None and getattr(mtoon1, "enabled", False):
            return True
        nt = getattr(mat, "node_tree", None)
        if nt is None:
            continue
        has_emis = any(n.type == "EMISSION" for n in nt.nodes)
        has_bsdf = any(n.type == "BSDF_PRINCIPLED" for n in nt.nodes)
        if has_emis and not has_bsdf:
            return True
    return False


def _sample_image_skin_srgb(img: Any) -> tuple[float, float, float] | None:
    import numpy as np

    if img is None:
        return None
    w, h = img.size[0], img.size[1]
    if w <= 0 or h <= 0:
        return None
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    arr = buf.reshape((h, w, 4))
    rgb = arr[:, :, :3]
    alpha = arr[:, :, 3]
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    mask = (alpha > 0.90) & (luma > 0.35) & (luma < 0.995)
    warm = mask & (rgb[:, :, 0] >= rgb[:, :, 1] * 0.95) & (rgb[:, :, 1] >= rgb[:, :, 2] * 0.92)
    sel = rgb[warm] if int(warm.sum()) >= 64 else rgb[mask]
    if len(sel) >= 64:
        med = np.median(sel, axis=0)
        return (float(med[0]), float(med[1]), float(med[2]))
    return None


def _sample_body_skin_srgb(body_mesh: Any) -> tuple[float, float, float] | None:
    """Échantillonne la teinte sRGB médiane exacte de Body_00_SKIN (priorité base_color_texture MToon1)."""
    if body_mesh is None or body_mesh.type != "MESH":
        return None
    for mat in body_mesh.data.materials:
        if mat is None or not _is_body_skin_mat_name(mat.name):
            continue
        ext = getattr(mat, "vrm_addon_extension", None)
        mtoon1 = getattr(ext, "mtoon1", None) if ext else None
        if mtoon1 is not None and getattr(mtoon1, "enabled", False):
            try:
                src_img = mtoon1.pbr_metallic_roughness.base_color_texture.index.source
                rgb = _sample_image_skin_srgb(src_img)
                if rgb is not None:
                    return rgb
            except Exception:
                pass
        if not getattr(mat, "node_tree", None):
            continue
        for node in mat.node_tree.nodes:
            if node.type != "TEX_IMAGE" or node.image is None:
                continue
            rgb = _sample_image_skin_srgb(node.image)
            if rgb is not None:
                return rgb
    return None


def _extract_skin_srgb(all_meshes: list[Any], body_mesh: Any = None) -> tuple[float, float, float]:
    import numpy as np

    body_rgb = _sample_body_skin_srgb(body_mesh)
    if body_rgb is not None:
        return body_rgb

    try:
        from repair_vrm_skin_alpha import extract_face_skin_rgb, is_face_skin_material_name
    except Exception:
        return (0.96, 0.85, 0.79)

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
                rgb = extract_face_skin_rgb(buf.reshape((h, w, 4)))
                if rgb is not None:
                    return (float(rgb[0]), float(rgb[1]), float(rgb[2]))
    return (0.96, 0.85, 0.79)


def _make_packed_gradient_image(
    name: str,
    width: int,
    height: int,
    stops: list[tuple[float, tuple[float, float, float]]],
) -> Any:
    """Génère une texture RGBA sRGB dégradée verticalement (v=0 bas -> v=1 haut) et l'empaquette en PNG."""
    import bpy
    import numpy as np

    old = bpy.data.images.get(name)
    if old is not None:
        bpy.data.images.remove(old, do_unlink=True)

    arr = np.ones((height, width, 4), dtype=np.float32)
    stops_sorted = sorted(stops, key=lambda x: x[0])
    for row in range(height):
        v = row / max(1, height - 1)
        if v <= stops_sorted[0][0]:
            col = stops_sorted[0][1]
        elif v >= stops_sorted[-1][0]:
            col = stops_sorted[-1][1]
        else:
            col = stops_sorted[-1][1]
            for i in range(len(stops_sorted) - 1):
                v0, c0 = stops_sorted[i]
                v1, c1 = stops_sorted[i + 1]
                if v0 <= v <= v1:
                    t = (v - v0) / max(1e-6, v1 - v0)
                    t = t * t * (3.0 - 2.0 * t)
                    col = _lerp3(c0, c1, t)
                    break
        arr[row, :, 0] = col[0]
        arr[row, :, 1] = col[1]
        arr[row, :, 2] = col[2]
        arr[row, :, 3] = 1.0

    img = bpy.data.images.new(name=name, width=width, height=height, alpha=True, float_buffer=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(arr.ravel())

    # Sauvegarde PNG temporaire + pack() pour garantie d'export glTF/VRM propre
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        img.filepath_raw = str(tmp_path)
        img.file_format = "PNG"
        img.save()
        img.pack()
    finally:
        tmp_path.unlink(missing_ok=True)
    return img


def _build_textured_material(
    name: str,
    image: Any,
    *,
    is_unlit: bool,
    mtoon1_src: Any | None = None,
    rough: float = 0.68,
    spec: float = 0.20,
) -> Any:
    import bpy

    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    mat.use_backface_culling = False

    if mtoon1_src is not None:
        # Clone les paramètres MToon1 de Body_00_SKIN pour réagir à l'identique sous toutes lumières Web CAS
        try:
            mt = mat.vrm_addon_extension.mtoon1
            mt.enabled = True
            mt.pbr_metallic_roughness.base_color_factor = (1.0, 1.0, 1.0, 1.0)
            mt.pbr_metallic_roughness.base_color_texture.index.source = image
            mt.pbr_metallic_roughness.base_color_texture.index.sampler.wrap_s = "CLAMP_TO_EDGE"
            mt.pbr_metallic_roughness.base_color_texture.index.sampler.wrap_t = "CLAMP_TO_EDGE"
            src_ext = mtoon1_src.extensions.vrmc_materials_mtoon
            dst_ext = mt.extensions.vrmc_materials_mtoon
            dst_ext.shade_color_factor = tuple(src_ext.shade_color_factor)
            dst_ext.shade_multiply_texture.index.source = image
            dst_ext.shading_toony_factor = float(src_ext.shading_toony_factor)
            dst_ext.shading_shift_factor = float(src_ext.shading_shift_factor)
            dst_ext.gi_equalization_factor = float(src_ext.gi_equalization_factor)
            dst_ext.parametric_rim_color_factor = tuple(src_ext.parametric_rim_color_factor)
            dst_ext.parametric_rim_fresnel_power_factor = float(src_ext.parametric_rim_fresnel_power_factor)
            dst_ext.parametric_rim_lift_factor = float(src_ext.parametric_rim_lift_factor)
            dst_ext.rim_lighting_mix_factor = float(src_ext.rim_lighting_mix_factor)
            return mat
        except Exception as exc:
            print(f"[blender_anatomy_systems] Warn MToon1 clone on {name}: {exc}", flush=True)

    nt = mat.node_tree
    nt.nodes.clear()

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.extension = "EXTEND"
    out = nt.nodes.new("ShaderNodeOutputMaterial")

    if is_unlit:
        # Graphe KHR_materials_unlit exact identique à Body_00_SKIN VRoid :
        # immunisé contre les lumières colorées du décor (cyan au sol Web CAS) et zéro grain Cycles.
        emis = nt.nodes.new("ShaderNodeEmission")
        lp = nt.nodes.new("ShaderNodeLightPath")
        transp = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(tex.outputs["Color"], emis.inputs["Color"])
        nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
        nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
        nt.links.new(emis.outputs["Emission"], mix.inputs[2])
        nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    else:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = rough
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = spec
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _create_anatomy_materials(
    skin_srgb: tuple[float, float, float],
    *,
    is_unlit: bool,
    mtoon1_src: Any | None = None,
) -> tuple[Any, Any]:
    r, g, b = skin_srgb
    base = (max(0.0, min(1.0, r)), max(0.0, min(1.0, g)), max(0.0, min(1.0, b)))
    warm_shadow = (base[0] * 0.95, base[1] * 0.91, base[2] * 0.90)
    soft_rose = _lerp3(base, (0.86, 0.58, 0.56), 0.42)
    deep_mucosa = _lerp3(base, (0.74, 0.42, 0.43), 0.65)

    tex_skin = _make_packed_gradient_image(
        "Anatomy_Skin_Pelvic_Tex",
        256,
        256,
        [
            (0.00, base),
            (0.18, base),
            (0.45, warm_shadow),
            (0.78, soft_rose),
            (1.00, deep_mucosa),
        ],
    )
    tex_muc = _make_packed_gradient_image(
        "Anatomy_Mucosa_Inner_Tex",
        32,
        32,
        [(0.00, deep_mucosa), (1.00, deep_mucosa)],
    )

    mat_skin = _build_textured_material("Anatomy_Skin_Pelvic", tex_skin, is_unlit=is_unlit, mtoon1_src=mtoon1_src, rough=0.68, spec=0.20)
    mat_muc = _build_textured_material("Anatomy_Mucosa_Inner", tex_muc, is_unlit=is_unlit, mtoon1_src=mtoon1_src, rough=0.42, spec=0.35)
    return mat_skin, mat_muc


def _build_skin_bvh_and_kdtree(rig: Any, body_mesh: Any) -> tuple[Any, Any, list[int]]:
    """Construit un BVHTree (surfaces peau) et un KDTree (sommets peau) en espace local rig."""
    from mathutils.bvhtree import BVHTree
    from mathutils.kdtree import KDTree

def _build_skin_bvh_and_kdtree(rig: Any, body_meshes: Any) -> tuple[Any, Any, list[tuple[Any, int]]]:
    """Construit un BVHTree et un KDTree fusionnés en espace local rig sur 1 ou plusieurs sous-meshes corps."""
    from mathutils.bvhtree import BVHTree
    from mathutils.kdtree import KDTree

    meshes = body_meshes if isinstance(body_meshes, (list, tuple)) else [body_meshes]
    rig_inv = rig.matrix_world.inverted()

    verts_rig: list[Any] = []
    skin_polys: list[tuple[int, ...]] = []
    skin_sources: list[tuple[Any, int]] = []
    vert_map_global: list[tuple[Any, int]] = []

    for mobj in meshes:
        if mobj is None or mobj.type != "MESH":
            continue
        obj_to_rig = rig_inv @ mobj.matrix_world
        mats = mobj.data.materials
        base_idx = len(verts_rig)
        verts_rig.extend(obj_to_rig @ v.co for v in mobj.data.vertices)
        for vi in range(len(mobj.data.vertices)):
            vert_map_global.append((mobj, vi))

        local_skin_polys: list[tuple[int, ...]] = []
        local_vset: set[int] = set()
        for poly in mobj.data.polygons:
            mat = mats[poly.material_index] if poly.material_index < len(mats) else None
            if (mat is None or _is_any_skin_mat_name(mat.name)) and len(poly.vertices) >= 3:
                local_skin_polys.append(tuple(base_idx + vi for vi in poly.vertices))
                local_vset.update(base_idx + vi for vi in poly.vertices)
        if not local_skin_polys:
            for poly in mobj.data.polygons:
                if len(poly.vertices) >= 3:
                    local_skin_polys.append(tuple(base_idx + vi for vi in poly.vertices))
                    local_vset.update(base_idx + vi for vi in poly.vertices)
        skin_polys.extend(local_skin_polys)
        for gvi in sorted(local_vset):
            skin_sources.append(vert_map_global[gvi])

    bvh = BVHTree.FromPolygons(verts_rig, skin_polys, all_triangles=False)

    kd = KDTree(len(skin_sources))
    rig_inv_map: dict[Any, Any] = {}
    for i, (mobj, vi) in enumerate(skin_sources):
        mat_o2r = rig_inv_map.get(mobj)
        if mat_o2r is None:
            mat_o2r = rig_inv @ mobj.matrix_world
            rig_inv_map[mobj] = mat_o2r
        kd.insert(mat_o2r @ mobj.data.vertices[vi].co, i)
    kd.balance()
    return bvh, kd, skin_sources


def _snap_surface(bvh: Any, pt: Any, fallback_n: Any) -> tuple[Any, Any]:
    loc, normal, _idx, _dist = bvh.find_nearest(pt)
    if loc is None:
        return pt.copy(), fallback_n.normalized()
    n = normal.copy()
    if n.length < 1e-6:
        n = fallback_n.copy()
    n.normalize()
    if n.dot(fallback_n) < 0.0:
        n = -n
    return loc.copy(), n


def _add_functional_bones(
    rig: Any,
    hips_name: str,
    neck_name: str | None,
    spine_name: str | None,
    landmarks: dict[str, Any],
    *,
    is_male: bool,
) -> list[str]:
    import bpy
    from mathutils import Vector

    fs = float(landmarks["forward_sign"])
    vulva = Vector(landmarks["vulva_pos"])
    phallus = Vector(landmarks["phallus_root"])
    scrotum = Vector(landmarks["scrotum_pos"])
    anus = Vector(landmarks["anus_pos"])
    crotch = Vector(landmarks["crotch_center"])
    spine_p = rig.data.bones[spine_name].head_local.copy() if spine_name else Vector((0.0, 0.0, crotch.z + 0.16))
    neck_p = rig.data.bones[neck_name].head_local.copy() if neck_name else Vector((0.0, 0.0, crotch.z + 0.54))

    specs: list[tuple[str, str, Vector, Vector]] = [
        ("pelvic_floor", hips_name, crotch + Vector((0.0, 0.0, 0.015)), crotch + Vector((0.0, 0.0, -0.025))),
        ("anal_sphincter", "pelvic_floor", anus + Vector((0.0, 0.0, 0.006)), anus + Vector((0.0, fs * 0.022, 0.045))),
        ("stomach_viscera", spine_name or hips_name, spine_p + Vector((0.0, fs * 0.045, 0.02)), spine_p + Vector((0.0, fs * 0.095, 0.02))),
        ("throat_bolus", neck_name or spine_name or hips_name, neck_p + Vector((0.0, fs * 0.032, -0.015)), neck_p + Vector((0.0, fs * 0.058, -0.035))),
    ]
    if is_male:
        b0 = phallus
        b1 = b0 + Vector((0.0, fs * 0.036, -0.022))
        b2 = b1 + Vector((0.0, fs * 0.032, -0.018))
        b3 = b2 + Vector((0.0, fs * 0.022, -0.010))
        specs.extend([
            ("genital_base", hips_name, b0, b1),
            ("genital_mid", "genital_base", b1, b2),
            ("genital_tip", "genital_mid", b2, b3),
            ("scrotum_l", hips_name, scrotum + Vector((0.010, 0.0, 0.0)), scrotum + Vector((0.012, fs * 0.004, -0.030))),
            ("scrotum_r", hips_name, scrotum + Vector((-0.010, 0.0, 0.0)), scrotum + Vector((-0.012, fs * 0.004, -0.030))),
        ])
    else:
        specs.extend([
            ("genital_base", "pelvic_floor", vulva + Vector((0.0, 0.0, 0.008)), vulva + Vector((0.0, fs * 0.016, -0.010))),
            ("labia_l", "genital_base", vulva + Vector((0.009, 0.0, 0.004)), vulva + Vector((0.011, fs * 0.010, -0.012))),
            ("labia_r", "genital_base", vulva + Vector((-0.009, 0.0, 0.004)), vulva + Vector((-0.011, fs * 0.010, -0.012))),
            ("vaginal_canal", "pelvic_floor", vulva + Vector((0.0, 0.0, 0.005)), vulva + Vector((0.0, -fs * 0.015, 0.065))),
        ])

    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    ebones = rig.data.edit_bones
    created: list[str] = []
    for bname, pname, head, tail in specs:
        if bname in ebones:
            continue
        eb = ebones.new(bname)
        eb.head = head
        eb.tail = tail
        eb.use_deform = True
        if pname in ebones:
            eb.parent = ebones[pname]
        created.append(bname)
    bpy.ops.object.mode_set(mode="OBJECT")
    return created


def _add_closed_tube(
    bm: Any,
    uv_layer: Any,
    centers: list[Any],
    radii: list[tuple[float, float]],
    segs: int,
    mat_idx: int,
    up_hint: Any,
    *,
    uv_v_vals: list[float] | None = None,
    cap_start: bool = False,
    cap_end: bool = True,
) -> list[Any]:
    """Construit un tube organique lisse avec UV propres, retourne les BMVerts."""
    from mathutils import Vector

    rings: list[list[Any]] = []
    n = len(centers)
    for i, c in enumerate(centers):
        if i == 0:
            tangent = (centers[1] - centers[0]).normalized()
        elif i == n - 1:
            tangent = (centers[-1] - centers[-2]).normalized()
        else:
            tangent = (centers[i + 1] - centers[i - 1]).normalized()
        side = tangent.cross(up_hint)
        if side.length < 1e-4:
            side = tangent.cross(Vector((1.0, 0.0, 0.0)))
        side.normalize()
        up = side.cross(tangent).normalized()
        rx, ry = radii[i]
        ring = []
        for s in range(segs):
            ang = (2.0 * math.pi * s) / segs
            p = c + side * (math.cos(ang) * rx) + up * (math.sin(ang) * ry)
            ring.append(bm.verts.new(p))
        rings.append(ring)

    v_list = uv_v_vals if uv_v_vals is not None and len(uv_v_vals) == n else [0.92] * n
    for i in range(n - 1):
        r0, r1 = rings[i], rings[i + 1]
        vv0, vv1 = v_list[i], v_list[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            u0, u1 = s / segs, (s + 1) / segs
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = mat_idx
            f.smooth = True
            for loop, uv in zip(f.loops, ((u0, vv0), (u1, vv0), (u1, vv1), (u0, vv1))):
                loop[uv_layer].uv = uv

    verts_out: list[Any] = []
    if cap_start and len(rings[0]) >= 3:
        c0 = bm.verts.new(centers[0])
        verts_out.append(c0)
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((c0, rings[0][sn], rings[0][s]))
            f.material_index = mat_idx
            f.smooth = True
            for loop in f.loops:
                loop[uv_layer].uv = (0.5, v_list[0])
    if cap_end and len(rings[-1]) >= 3:
        ce = bm.verts.new(centers[-1])
        verts_out.append(ce)
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((ce, rings[-1][s], rings[-1][sn]))
            f.material_index = mat_idx
            f.smooth = True
            for loop in f.loops:
                loop[uv_layer].uv = (0.5, v_list[-1])

    for ring in rings:
        verts_out.extend(ring)
    return verts_out


def _indent_body_anal_dimple(
    rig: Any,
    body_meshes: Any,
    anus_hint: Any,
    fs: float,
    radius: float = 0.018,
    depth: float = 0.0035,
) -> tuple[Any, Any]:
    """Creuse une légère fossette réelle dans la peau de `body_meshes` au pli périnéal."""
    from mathutils import Vector

    meshes = body_meshes if isinstance(body_meshes, (list, tuple)) else [body_meshes]
    bvh0, _kd0, _sv0 = _build_skin_bvh_and_kdtree(rig, meshes)
    fallback_n = Vector((0.0, -fs * 0.30, -0.95)).normalized()
    mid_hint = Vector((0.0, anus_hint.y, anus_hint.z))
    anus_hit, hit_n = _snap_surface(bvh0, mid_hint, fallback_n)
    anus_hit.x = 0.0
    center_n = hit_n.lerp(fallback_n, 0.45)
    center_n.x = 0.0
    if center_n.length < 1e-6:
        center_n = fallback_n.copy()
    center_n.normalize()

    rig_inv = rig.matrix_world.inverted()
    for mobj in meshes:
        if mobj is None or mobj.type != "MESH":
            continue
        obj_to_rig = rig_inv @ mobj.matrix_world
        rig_to_obj = obj_to_rig.inverted()
        skin_verts: set[int] = set()
        mats = mobj.data.materials
        for poly in mobj.data.polygons:
            mat = mats[poly.material_index] if poly.material_index < len(mats) else None
            if mat is None or _is_any_skin_mat_name(mat.name):
                skin_verts.update(poly.vertices)
        if not skin_verts:
            skin_verts = set(range(len(mobj.data.vertices)))

        deltas_obj: dict[int, Any] = {}
        for vi in skin_verts:
            p_rig = obj_to_rig @ mobj.data.vertices[vi].co
            d = (p_rig - anus_hit).length
            if d < radius:
                w = _gauss(d, radius)
                if w > 1e-4:
                    p_new = p_rig - center_n * (depth * w)
                    deltas_obj[vi] = rig_to_obj @ p_new - mobj.data.vertices[vi].co

        if deltas_obj:
            for vi, dv in deltas_obj.items():
                mobj.data.vertices[vi].co += dv
            if mobj.data.shape_keys is not None:
                for kb in mobj.data.shape_keys.key_blocks:
                    for vi, dv in deltas_obj.items():
                        kb.data[vi].co += dv
            mobj.data.update()

    return anus_hit, center_n


def _build_anal_patch_and_canal(
    bm: Any,
    uv_layer: Any,
    bvh: Any,
    anus_hint: Any,
    center_n_hint: Any,
    fs: float,
    tag_fn: Any,
) -> tuple[Any, list[Any]]:
    """Construit un anneau anal strictement affleurant dans la fossette concave + canal interne fermé."""
    from mathutils import Vector

    fallback_n = center_n_hint.normalized() if center_n_hint is not None else Vector((0.0, -fs * 0.30, -0.95)).normalized()
    mid_hint = Vector((0.0, anus_hint.y, anus_hint.z))
    center_hit, raw_n = _snap_surface(bvh, mid_hint, fallback_n)
    center_hit.x = 0.0
    center_n = raw_n.lerp(fallback_n, 0.35)
    center_n.x = 0.0
    if center_n.length < 1e-6:
        center_n = fallback_n.copy()
    center_n.normalize()

    # Repère tangent local strictement aligné dans le pli périnéal inférieur (symétrie miroir X=0)
    side = Vector((1.0, 0.0, 0.0))
    up_t = center_n.cross(side).normalized()

    segs = 16
    # (rayon, décalage micro-affleurant le long de la normale concave, UV v, mobilité)
    ring_specs = [
        (0.0110, 0.00025, 0.00, 0.00),
        (0.0075, 0.00020, 0.22, 0.30),
        (0.0048, 0.00010, 0.52, 0.65),
        (0.0028, -0.00080, 0.85, 0.90),
    ]
    rings: list[list[Any]] = []
    ring_mobs: list[float] = []
    for rad, n_off, _uv_v, mob in ring_specs:
        ring = []
        for s in range(segs):
            ang = (2.0 * math.pi * s) / segs
            dx = math.cos(ang) * rad
            du = math.sin(ang) * rad * 1.08
            sample_abs = center_hit + side * abs(dx) + up_t * du
            hit, hn = _snap_surface(bvh, sample_abs, center_n)
            if dx < 0.0:
                hit.x = -hit.x
                hn.x = -hn.x
            elif abs(dx) < 1e-6:
                hit.x = 0.0
                hn.x = 0.0
            n_blend = hn.lerp(center_n, 0.35)
            if abs(dx) < 1e-6:
                n_blend.x = 0.0
            n_blend.normalize()
            v = bm.verts.new(hit + n_blend * n_off)
            ring.append(v)
        rings.append(ring)
        ring_mobs.append(mob)

    patch_verts: list[Any] = []
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        v0, v1 = ring_specs[i][2], ring_specs[i + 1][2]
        for s in range(segs):
            sn = (s + 1) % segs
            u0, u1 = s / segs, (s + 1) / segs
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = 0
            f.smooth = True
            for loop, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                loop[uv_layer].uv = uv
    for i, ring in enumerate(rings):
        tag_fn(ring, "anal", ring_mobs[i])
        patch_verts.extend(ring)

    # Canal interne strictement vers l'intérieur du bassin (+Z et vers l'avant fs)
    inward = (-center_n * 0.45 + Vector((0.0, fs * 0.40, 0.80))).normalized()
    anal_start = center_hit - center_n * 0.004
    anal_centers = [
        anal_start,
        anal_start + inward * 0.014,
        anal_start + inward * 0.032,
        anal_start + inward * 0.052,
        anal_start + inward * 0.070,
    ]
    anal_radii = [(0.0032, 0.0032), (0.0052, 0.0052), (0.0072, 0.0072), (0.0085, 0.0085), (0.004, 0.004)]
    canal_vs = _add_closed_tube(
        bm,
        uv_layer,
        anal_centers,
        anal_radii,
        14,
        1,
        Vector((1.0, 0.0, 0.0)),
        cap_start=False,
        cap_end=True,
    )
    tag_fn(canal_vs, "anal", 1.0)
    return center_hit, patch_verts + canal_vs


def _build_pelvic_mesh(
    rig: Any,
    body_meshes: Any,
    hips_name: str,
    landmarks: dict[str, Any],
    mat_skin: Any,
    mat_muc: Any,
    *,
    is_male: bool,
) -> tuple[Any, list[str]]:
    import bmesh
    import bpy
    from mathutils import Vector

    meshes = body_meshes if isinstance(body_meshes, (list, tuple)) else [body_meshes]
    fs = float(landmarks["forward_sign"])
    crotch = Vector(landmarks["crotch_center"])
    vulva = Vector(landmarks["vulva_pos"])
    phallus = Vector(landmarks["phallus_root"])
    scrotum = Vector(landmarks["scrotum_pos"])
    anus = Vector(landmarks["anus_pos"])
    f_edge = float(landmarks["front_y"])

    # Creuser une fossette anale concave réelle dans tous les sous-meshes corps avant de bâtir le BVHTree final
    anus_hit_body, anus_n_body = _indent_body_anal_dimple(rig, meshes, anus, fs)

    bvh, kd, skin_sources = _build_skin_bvh_and_kdtree(rig, meshes)

    mesh_name = "Anatomy_Pelvic_M" if is_male else "Anatomy_Pelvic_F"
    old_obj = bpy.data.objects.get(mesh_name)
    if old_obj is not None:
        bpy.data.objects.remove(old_obj, do_unlink=True)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    vert_zone_bm: dict[Any, str] = {}
    vert_mob_bm: dict[Any, float] = {}
    phallus_axis_t_bm: dict[Any, float] = {}
    vulva_uv_bm: dict[Any, tuple[float, float]] = {}

    def _tag(verts: list[Any], zone: str, mobility: float = 1.0) -> None:
        for v in verts:
            vert_zone_bm[v] = zone
            vert_mob_bm[v] = max(0.0, min(1.0, float(mobility)))

    # 1. Anneau anal affleurant dans la fossette concave + canal anal interne fermé (commun F & M)
    anus_hit, _ = _build_anal_patch_and_canal(bm, uv_layer, bvh, anus_hit_body, anus_n_body, fs, _tag)

    phallus_origin = phallus.copy()
    vag_hit = crotch.copy()
    if is_male:
        # 2. Collerette pubienne conformée + phallus organique continu (matériau unique dégradé)
        pub_n_hint = Vector((0.0, fs * 0.90, -0.44)).normalized()
        root_hit, root_n = _snap_surface(bvh, phallus, pub_n_hint)
        phallus_origin = root_hit.copy()

        # Repère tangent local pour souder l'anneau 0 flush à la peau pubienne
        side_p = Vector((1.0, 0.0, 0.0))
        up_p = root_n.cross(side_p)
        if up_p.length < 1e-4:
            up_p = Vector((0.0, 0.0, 1.0))
        up_p.normalize()
        side_p = up_p.cross(root_n).normalized()

        # (t, offset forward/up depuis root_hit, (rx, ry), uv_v)
        shaft_specs = [
            (0.00, (0.0, 0.0), (0.030, 0.028), 0.00),
            (0.08, (0.008, -0.004), (0.021, 0.021), 0.08),
            (0.22, (0.022, -0.013), (0.0175, 0.0185), 0.18),
            (0.42, (0.041, -0.025), (0.0165, 0.0175), 0.30),
            (0.64, (0.060, -0.036), (0.0158, 0.0168), 0.42),
            (0.76, (0.070, -0.042), (0.0148, 0.0156), 0.56),
            (0.84, (0.076, -0.045), (0.0172, 0.0178), 0.68),
            (0.93, (0.083, -0.049), (0.0132, 0.0138), 0.78),
            (1.00, (0.088, -0.052), (0.0055, 0.0062), 0.82),
        ]
        segs = 20
        rings: list[tuple[list[Any], float, float]] = []
        centers = [root_hit + Vector((0.0, fs * fwd, upz)) for _, (fwd, upz), _, _ in shaft_specs]
        for i, (tval, _off, (rx, ry), uv_v) in enumerate(shaft_specs):
            ring = []
            if i == 0:
                # Collerette soudée flush sur la peau pubienne (-0.0004 m)
                for s in range(segs):
                    ang = (2.0 * math.pi * s) / segs
                    sample = root_hit + side_p * (math.cos(ang) * rx) + up_p * (math.sin(ang) * ry)
                    hit, hn = _snap_surface(bvh, sample, root_n)
                    v = bm.verts.new(hit - hn * 0.0004)
                    ring.append(v)
                    vert_zone_bm[v] = "phallus"
                    vert_mob_bm[v] = 0.0
                    phallus_axis_t_bm[v] = 0.0
            else:
                tangent = (centers[min(len(centers) - 1, i + 1)] - centers[max(0, i - 1)]).normalized()
                side = tangent.cross(Vector((0.0, 0.0, 1.0)))
                if side.length < 1e-4:
                    side = Vector((1.0, 0.0, 0.0))
                side.normalize()
                up_r = side.cross(tangent).normalized()
                mob = _smoothstep(0.0, 0.24, tval)
                for s in range(segs):
                    ang = (2.0 * math.pi * s) / segs
                    p = centers[i] + side * (math.cos(ang) * rx) + up_r * (math.sin(ang) * ry)
                    v = bm.verts.new(p)
                    ring.append(v)
                    vert_zone_bm[v] = "phallus"
                    vert_mob_bm[v] = mob
                    phallus_axis_t_bm[v] = float(tval)
            rings.append((ring, tval, uv_v))

        for i in range(len(rings) - 1):
            r0, _, vv0 = rings[i]
            r1, _, vv1 = rings[i + 1]
            for s in range(segs):
                sn = (s + 1) % segs
                u0, u1 = s / segs, (s + 1) / segs
                f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
                f.material_index = 0
                f.smooth = True
                for loop, uv in zip(f.loops, ((u0, vv0), (u1, vv0), (u1, vv1), (u0, vv1))):
                    loop[uv_layer].uv = uv
        tip_v = bm.verts.new(centers[-1] + Vector((0.0, fs * 0.003, -0.001)))
        vert_zone_bm[tip_v] = "phallus"
        vert_mob_bm[tip_v] = 1.0
        phallus_axis_t_bm[tip_v] = 1.0
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((tip_v, rings[-1][0][s], rings[-1][0][sn]))
            f.material_index = 0
            f.smooth = True
            for loop in f.loops:
                loop[uv_layer].uv = (0.5, 0.84)

        # 3. Sac scrotal continu bilobé unique (profil goutte arrondi doux, collerette périnéale soudée flush)
        scrot_hit, scrot_n = _snap_surface(bvh, scrotum, Vector((0.0, fs * 0.15, -0.98)).normalized())
        s_rings = 10
        s_segs = 20
        scrot_rows: list[list[Any]] = []
        scrot_uvs: list[float] = []
        for ir in range(s_rings):
            t_r = ir / (s_rings - 1)  # 0 = collerette collée au périnée, 1 = fond arrondi du sac
            ang_lat = math.pi * (0.18 + 0.74 * t_r)
            rad_base = 0.020 * (max(0.0, math.sin(ang_lat)) ** 0.72) * (0.90 + 0.18 * t_r)
            drop_z = -0.042 * (0.5 - 0.5 * math.cos(math.pi * t_r))
            row = []
            mob = _smoothstep(0.0, 0.30, t_r)
            uv_v = 0.36 * _smoothstep(0.0, 0.95, t_r)
            for s in range(s_segs):
                theta = (2.0 * math.pi * s) / s_segs
                cx = math.cos(theta)
                sy = math.sin(theta)
                # Bilobation douce + raphé médian dans la moitié inférieure
                raphe = 1.0 - 0.12 * math.exp(-((cx) / 0.32) ** 2) * _smoothstep(0.25, 0.85, t_r)
                lobe_x = 1.0 + 0.12 * (cx * cx) * _smoothstep(0.2, 0.75, t_r)
                if ir == 0:
                    sample = scrot_hit + Vector((cx * 0.020, sy * 0.022, 0.0))
                    hit, hn = _snap_surface(bvh, sample, scrot_n)
                    v = bm.verts.new(hit - hn * 0.0004)
                else:
                    p = scrot_hit + Vector((
                        cx * rad_base * lobe_x,
                        sy * rad_base * 0.95 * raphe + fs * 0.004 * t_r,
                        drop_z,
                    ))
                    v = bm.verts.new(p)
                row.append(v)
                ztag = "scrotum_l" if cx >= 0.0 else "scrotum_r"
                vert_zone_bm[v] = ztag
                vert_mob_bm[v] = mob
            scrot_rows.append(row)
            scrot_uvs.append(uv_v)

        for ir in range(s_rings - 1):
            r0, r1 = scrot_rows[ir], scrot_rows[ir + 1]
            vv0, vv1 = scrot_uvs[ir], scrot_uvs[ir + 1]
            for s in range(s_segs):
                sn = (s + 1) % s_segs
                u0, u1 = s / s_segs, (s + 1) / s_segs
                f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
                f.material_index = 0
                f.smooth = True
                for loop, uv in zip(f.loops, ((u0, vv0), (u1, vv0), (u1, vv1), (u0, vv1))):
                    loop[uv_layer].uv = uv
        bot_v = bm.verts.new(scrot_hit + Vector((0.0, fs * 0.004, -0.044)))
        vert_zone_bm[bot_v] = "scrotum_l"
        vert_mob_bm[bot_v] = 1.0
        for s in range(s_segs):
            sn = (s + 1) % s_segs
            f = bm.faces.new((bot_v, scrot_rows[-1][s], scrot_rows[-1][sn]))
            f.material_index = 0
            f.smooth = True
            for loop in f.loops:
                loop[uv_layer].uv = (0.5, 0.36)
    else:
        # 2. Relief vulvaire continu en amande conformé sur la peau (ZÉRO UV-sphère flottante)
        nu = 17
        ns = 21
        y_front = f_edge - fs * 0.014
        y_back = crotch.y - fs * 0.014

        grid: list[list[Any]] = []
        grid_uvs: list[list[tuple[float, float]]] = []
        for is_idx in range(ns):
            s = -1.0 + 2.0 * is_idx / (ns - 1)  # -1 = pubis avant, +1 = périnée arrière
            t_s = (s + 1.0) * 0.5
            ys = y_front + (y_back - y_front) * t_s
            # Courbe médiane réelle relevée aux extrémités
            zs = crotch.z + 0.034 * (1.0 - t_s) ** 2.1 + 0.012 * (t_s ** 2.0)
            mid_hint = Vector((0.0, ys, zs))
            # Normale sortante orientée avant-bas devant, bas-arrière derrière
            n_hint = Vector((0.0, fs * (0.72 * (1.0 - t_s) - 0.35 * t_s), -0.86)).normalized()
            half_w = 0.026 * (0.06 + 0.94 * (max(0.0, math.cos(s * math.pi * 0.5)) ** 0.85))

            env_s = max(0.0, math.cos(s * math.pi * 0.5)) ** 2.0
            row = []
            uv_row = []
            for iu in range(nu):
                u = -1.0 + 2.0 * iu / (nu - 1)
                sample_abs = mid_hint + Vector((abs(u) * half_w, 0.0, 0.0))
                hit, hn = _snap_surface(bvh, sample_abs, n_hint)
                if u < 0.0:
                    hit.x = -hit.x
                    hn.x = -hn.x
                elif abs(u) < 1e-6:
                    hit.x = 0.0
                    hn.x = 0.0
                    if hn.length > 1e-6:
                        hn.normalize()

                edge_fade = _smoothstep(0.0, 0.28, 1.0 - abs(u)) * _smoothstep(0.0, 0.28, 1.0 - abs(s))
                # Coussinets doux recentrés vers l'avant (+2.0 mm max, s'efface vers l'arrière)
                labia = 0.0020 * math.exp(-(((abs(u) - 0.42) / 0.22) ** 2)) * env_s * (1.0 - 0.45 * t_s)
                cleft = -0.0048 * math.exp(-((u / 0.14) ** 2)) * env_s
                clit = 0.0022 * math.exp(-(((s + 0.55) / 0.16) ** 2)) * math.exp(-((u / 0.12) ** 2))
                n_off = -0.0001 + (labia + cleft + clit) * edge_fade

                v = bm.verts.new(hit + hn * n_off)
                row.append(v)

                # UV v: 0.0 bordure peau exacte -> 0.28 grandes lèvres -> 0.55..0.82 sillon/clitoris rosé doux
                u_norm = (u + 1.0) * 0.5
                cleft_w = math.exp(-((u / 0.18) ** 2)) * env_s
                labia_w = math.exp(-(((abs(u) - 0.42) / 0.24) ** 2)) * env_s
                clit_w = math.exp(-(((s + 0.55) / 0.16) ** 2)) * math.exp(-((u / 0.12) ** 2))
                uv_v = max(0.0, min(0.84, (0.34 * labia_w + 0.78 * cleft_w + 0.76 * clit_w) * edge_fade))
                uv_row.append((u_norm, uv_v))

                if clit_w > 0.45:
                    ztag = "clit"
                elif u >= 0.0:
                    ztag = "labia_l"
                else:
                    ztag = "labia_r"
                vert_zone_bm[v] = ztag
                vert_mob_bm[v] = edge_fade
                vulva_uv_bm[v] = (u, s)
            grid.append(row)
            grid_uvs.append(uv_row)

        for is_idx in range(ns - 1):
            for iu in range(nu - 1):
                v00 = grid[is_idx][iu]
                v10 = grid[is_idx][iu + 1]
                v11 = grid[is_idx + 1][iu + 1]
                v01 = grid[is_idx + 1][iu]
                uv00 = grid_uvs[is_idx][iu]
                uv10 = grid_uvs[is_idx][iu + 1]
                uv11 = grid_uvs[is_idx + 1][iu + 1]
                uv01 = grid_uvs[is_idx + 1][iu]
                f = bm.faces.new((v00, v10, v11, v01))
                f.material_index = 0
                f.smooth = True
                for loop, uv in zip(f.loops, (uv00, uv10, uv11, uv01)):
                    loop[uv_layer].uv = uv

        # 3. Canal vaginal interne fermé (démarre rentré à -0.008 m dans le sillon, symétrie X=0)
        vag_hit, vag_n = _snap_surface(bvh, Vector((0.0, (y_front + y_back) * 0.5, crotch.z)), Vector((0.0, 0.0, -1.0)))
        vag_hit.x = 0.0
        vag_n.x = 0.0
        if vag_n.length < 1e-6:
            vag_n = Vector((0.0, 0.0, -1.0))
        vag_n.normalize()
        vag_start = vag_hit - vag_n * 0.008
        vag_centers = [
            vag_start,
            vag_start + Vector((0.0, -fs * 0.002, 0.018)),
            vag_start + Vector((0.0, -fs * 0.004, 0.038)),
            vag_start + Vector((0.0, -fs * 0.005, 0.058)),
            vag_start + Vector((0.0, -fs * 0.006, 0.075)),
        ]
        vag_radii = [(0.006, 0.009), (0.009, 0.012), (0.011, 0.014), (0.012, 0.015), (0.005, 0.007)]
        vag_vs = _add_closed_tube(
            bm,
            uv_layer,
            vag_centers,
            vag_radii,
            16,
            1,
            Vector((1.0, 0.0, 0.0)),
            cap_start=False,
            cap_end=True,
        )
        _tag(vag_vs, "vaginal", 1.0)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.verts.index_update()
    vert_zone: dict[int, str] = {v.index: z for v, z in vert_zone_bm.items()}
    vert_mob: dict[int, float] = {v.index: m for v, m in vert_mob_bm.items()}
    phallus_axis_t: dict[int, float] = {v.index: t for v, t in phallus_axis_t_bm.items()}
    vulva_uv: dict[int, tuple[float, float]] = {v.index: uv for v, uv in vulva_uv_bm.items()}

    mesh_data = bpy.data.meshes.new(mesh_name)
    bm.to_mesh(mesh_data)
    bm.free()
    mesh_data.materials.append(mat_skin)
    mesh_data.materials.append(mat_muc)
    for poly in mesh_data.polygons:
        poly.use_smooth = True

    obj = bpy.data.objects.new(mesh_name, mesh_data)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = rig
    mod = obj.modifiers.new(name="Armature", type="ARMATURE")
    mod.object = rig

    # Transfert exact des poids de skinning depuis tous les sous-meshes corps (KDTree) + blend os fonctionnels
    valid_bones = {b.name for b in rig.data.bones}

    def _ensure_vg(name: str) -> Any:
        vg = obj.vertex_groups.get(name)
        return vg if vg is not None else obj.vertex_groups.new(name=name)

    def _sample_body_weights(co_rig: Any) -> dict[str, float]:
        _co, idx_kd, _dist = kd.find(co_rig)
        if idx_kd is None:
            return {hips_name: 1.0}
        src_mesh, b_vi = skin_sources[idx_kd]
        src_vgs = src_mesh.vertex_groups
        bw: dict[str, float] = {}
        for g in src_mesh.data.vertices[b_vi].groups:
            if g.weight <= 1e-4 or g.group >= len(src_vgs):
                continue
            gn = src_vgs[g.group].name
            if gn in valid_bones:
                bw[gn] = bw.get(gn, 0.0) + float(g.weight)
        tot = sum(bw.values())
        if tot <= 1e-6:
            return {hips_name: 1.0}
        return {k: w / tot for k, w in bw.items()}
    for v in mesh_data.vertices:
        z = vert_zone.get(v.index, "hips")
        mob = vert_mob.get(v.index, 0.0)
        bw = _sample_body_weights(v.co)
        fw: dict[str, float] = {}

        if z == "anal":
            fw = {"anal_sphincter": 0.78, "pelvic_floor": 0.22}
        elif is_male:
            if z == "phallus":
                t = phallus_axis_t.get(v.index, 0.0)
                if t < 0.30:
                    fw = {"genital_base": 1.0}
                elif t < 0.65:
                    w1 = (t - 0.30) / 0.35
                    fw = {"genital_base": 1.0 - w1, "genital_mid": w1}
                else:
                    w2 = (t - 0.65) / 0.35
                    fw = {"genital_mid": 1.0 - w2, "genital_tip": w2}
            elif z == "scrotum_l":
                fw = {"scrotum_l": 0.85, "pelvic_floor": 0.15}
            elif z == "scrotum_r":
                fw = {"scrotum_r": 0.85, "pelvic_floor": 0.15}
            else:
                fw = {hips_name: 1.0}
        else:
            if z == "labia_l":
                fw = {"labia_l": 0.80, "pelvic_floor": 0.20}
            elif z == "labia_r":
                fw = {"labia_r": 0.80, "pelvic_floor": 0.20}
            elif z == "clit":
                fw = {"genital_base": 0.85, "pelvic_floor": 0.15}
            elif z == "vaginal":
                fw = {"vaginal_canal": 0.85, "pelvic_floor": 0.15}
            else:
                fw = {hips_name: 1.0}

        # Sur le bord (mob == 0.0), 100 % poids body_mesh -> zéro dérive en pose penchée / danse !
        blended: dict[str, float] = {}
        for gn, w in bw.items():
            blended[gn] = blended.get(gn, 0.0) + w * (1.0 - mob)
        for gn, w in fw.items():
            if gn in valid_bones:
                blended[gn] = blended.get(gn, 0.0) + w * mob
        tot = sum(blended.values())
        if tot <= 1e-6:
            _ensure_vg(hips_name).add([v.index], 1.0, "REPLACE")
        else:
            for gn, w in blended.items():
                wn = w / tot
                if wn > 1e-4:
                    _ensure_vg(gn).add([v.index], wn, "REPLACE")

    # Shape keys génitaux fonctionnels (bords externes figés à 0 via mob)
    obj.shape_key_add(name="Basis", from_mix=False)
    base_cos = [v.co.copy() for v in mesh_data.vertices]
    created_sk: list[str] = []

    morph_names = ANAT_GENITAL_MORPH_NAMES_M if is_male else ANAT_GENITAL_MORPH_NAMES_F
    for mn in morph_names:
        kb = obj.shape_key_add(name=mn, from_mix=False)
        kb.value = 0.0
        for i, co in enumerate(base_cos):
            z = vert_zone.get(i, "")
            mob = vert_mob.get(i, 0.0)
            d = Vector((0.0, 0.0, 0.0))
            if mn == "Anat_Anal_Sphincter_Open" and z == "anal" and mob > 0.0:
                dx = co.x - anus_hit.x
                dy = co.y - anus_hit.y
                rad = math.hypot(dx, dy)
                if rad > 1e-4:
                    d = Vector((dx / rad * 0.012, dy / rad * 0.008, -0.0015)) * mob
            elif mn == "Anat_Anal_Dilate" and z == "anal" and mob > 0.0:
                dx = co.x - anus_hit.x
                dy = co.y - anus_hit.y
                rad = math.hypot(dx, dy)
                funnel_z = 0.005 * _smoothstep(0.20, 0.85, mob)
                if co.z > anus_hit.z + 0.003:
                    funnel_z = max(funnel_z, 0.005)
                if rad > 1e-4:
                    d = Vector((dx / rad * 0.016, dy / rad * 0.013, funnel_z)) * mob
                else:
                    d = Vector((0.0, 0.0, funnel_z)) * mob
            elif is_male:
                t = phallus_axis_t.get(i, 0.0)
                if mn == "Anat_Phallus_Erect" and z == "phallus":
                    rel = co - phallus_origin
                    lift_ang = 1.02
                    forward = rel.y * fs
                    up = rel.z
                    n_fwd = forward * math.cos(lift_ang) - up * math.sin(lift_ang)
                    n_up = forward * math.sin(lift_ang) + up * math.cos(lift_ang)
                    d = Vector((rel.x * 0.15, (n_fwd * 1.12 - forward) * fs, n_up * 1.12 - up)) * mob
                elif mn == "Anat_Phallus_Angle_Up" and z == "phallus":
                    rel = co - phallus_origin
                    ang = 0.48
                    forward = rel.y * fs
                    up = rel.z
                    n_fwd = forward * math.cos(ang) - up * math.sin(ang)
                    n_up = forward * math.sin(ang) + up * math.cos(ang)
                    d = Vector((0.0, (n_fwd - forward) * fs, n_up - up)) * mob
                elif mn == "Anat_Phallus_Angle_Down" and z == "phallus":
                    rel = co - phallus_origin
                    ang = -0.48
                    forward = rel.y * fs
                    up = rel.z
                    n_fwd = forward * math.cos(ang) - up * math.sin(ang)
                    n_up = forward * math.sin(ang) + up * math.cos(ang)
                    d = Vector((0.0, (n_fwd - forward) * fs, n_up - up)) * mob
                elif mn == "Anat_Phallus_Length" and z == "phallus":
                    d = Vector((0.0, fs * 0.044 * t, -0.020 * t)) * mob
                elif mn == "Anat_Phallus_Girth" and z == "phallus":
                    d = Vector(((co.x - phallus_origin.x) * 0.32, 0.0, 0.0)) * mob
                elif mn == "Anat_Scrotum_Hang" and z in ("scrotum_l", "scrotum_r"):
                    d = Vector((0.0, 0.0, -0.020)) * mob
            else:
                if mn == "Anat_Vulva_Open" and z in ("labia_l", "labia_r", "clit", "vaginal"):
                    if z == "vaginal":
                        sgn = 1.0 if co.x >= 0.0 else -1.0
                        d = Vector((sgn * 0.005, 0.0, 0.0))
                    else:
                        u_v, _s_v = vulva_uv.get(i, (0.0, 0.0))
                        sgn = 1.0 if u_v >= 0.0 else -1.0
                        spread = 0.0075 * math.exp(-((abs(u_v) - 0.25) / 0.35) ** 2)
                        d = Vector((sgn * spread, 0.0, 0.0)) * mob
                elif mn == "Anat_Vaginal_Dilate" and z in ("labia_l", "labia_r", "clit", "vaginal"):
                    if z == "vaginal":
                        dx = co.x - vag_hit.x
                        dy = co.y - vag_hit.y
                        rad = math.hypot(dx, dy)
                        depth_t = max(0.0, min(1.0, (co.z - vag_hit.z) / 0.075))
                        taper = 1.0 - 0.55 * (depth_t ** 2)
                        if rad > 1e-4:
                            d = Vector((dx / rad * 0.014 * taper, dy / rad * 0.012 * taper, 0.0)) * mob
                    else:
                        u_v, _s_v = vulva_uv.get(i, (0.0, 0.0))
                        sgn = 1.0 if u_v >= 0.0 else -1.0
                        spread = 0.016 * math.exp(-((abs(u_v) - 0.22) / 0.38) ** 2)
                        tuck = 0.006 * _smoothstep(0.24, 0.0, abs(u_v))
                        d = Vector((sgn * spread, 0.0, tuck)) * mob
                elif mn == "Anat_Canal_Depth":
                    if z == "vaginal":
                        dx = co.x - vag_hit.x
                        dy = co.y - vag_hit.y
                        rad = math.hypot(dx, dy)
                        depth_t = max(0.0, min(1.0, (co.z - vag_hit.z) / 0.075))
                        rx = (dx / rad * 0.004 * depth_t) if rad > 1e-4 else 0.0
                        ry = (dy / rad * 0.004 * depth_t) if rad > 1e-4 else 0.0
                        d = Vector((rx, ry - fs * 0.006 * depth_t, 0.025 * depth_t)) * mob
                    elif z == "anal" and co.z > anus_hit.z + 0.005:
                        depth_t = max(0.0, min(1.0, (co.z - anus_hit.z) / 0.070))
                        d = Vector((0.0, fs * 0.008 * depth_t, 0.022 * depth_t)) * mob
                elif mn == "Anat_Vulva_Swelling" and z in ("labia_l", "labia_r", "clit"):
                    d = Vector((0.0, fs * 0.003, -0.0045)) * mob
                elif mn == "Anat_Clit_Expose" and z == "clit":
                    d = Vector((0.0, fs * 0.004, -0.004)) * mob
            kb.data[i].co = co + d
        created_sk.append(mn)

    mesh_data.update()
    return obj, created_sk


def _add_digestive_body_morphs(
    rig: Any,
    body_meshes: Any,
    hips_name: str,
    spine_name: str | None,
    chest_name: str | None,
    neck_name: str | None,
    landmarks: dict[str, Any],
) -> list[str]:
    from mathutils import Vector

    meshes = body_meshes if isinstance(body_meshes, (list, tuple)) else [body_meshes]
    fs = float(landmarks["forward_sign"])
    hip_w = float(landmarks["hip_width"])
    hips_p = rig.data.bones[hips_name].head_local.copy()
    spine_p = rig.data.bones[spine_name].head_local.copy() if spine_name else hips_p + Vector((0.0, 0.0, 0.14))
    chest_p = rig.data.bones[chest_name].head_local.copy() if chest_name else hips_p + Vector((0.0, 0.0, 0.28))
    neck_p = rig.data.bones[neck_name].head_local.copy() if neck_name else hips_p + Vector((0.0, 0.0, 0.44))
    anus_p = Vector(landmarks["anus_pos"])
    crotch_p = Vector(landmarks["crotch_center"])
    torso_max_x = hip_w * 2.15

    throat_center = Vector((neck_p.x, neck_p.y + fs * 0.045, neck_p.z - 0.028))
    stomach_center = Vector((hips_p.x, hips_p.y + fs * 0.088, spine_p.z * 0.45 + chest_p.z * 0.55))
    belly_center = Vector((hips_p.x, hips_p.y + fs * 0.090, hips_p.z * 0.55 + spine_p.z * 0.45))
    pelvic_bulge_center = Vector((hips_p.x, hips_p.y + fs * 0.085, hips_p.z + 0.04))

    rig_inv = rig.matrix_world.inverted()
    created_set: set[str] = set()

    for mobj in meshes:
        if mobj is None or mobj.type != "MESH":
            continue
        skin_verts: set[int] = set()
        mats = mobj.data.materials
        for poly in mobj.data.polygons:
            mat = mats[poly.material_index] if poly.material_index < len(mats) else None
            if mat is not None and _is_any_skin_mat_name(mat.name):
                skin_verts.update(poly.vertices)
        if not skin_verts:
            skin_verts = set(range(len(mobj.data.vertices)))

        if mobj.data.shape_keys is None:
            mobj.shape_key_add(name="Basis", from_mix=False)
        sk_blocks = mobj.data.shape_keys.key_blocks

        obj_to_rig = rig_inv @ mobj.matrix_world
        rig_to_obj = obj_to_rig.inverted()
        base_obj = [v.co.copy() for v in mobj.data.vertices]
        base_rig = [obj_to_rig @ c for c in base_obj]

        for mn in ANAT_BODY_MORPH_NAMES:
            kb = sk_blocks.get(mn) or mobj.shape_key_add(name=mn, from_mix=False)
            kb.value = 0.0
            moved = 0
            for vi in skin_verts:
                co = base_rig[vi]
                if abs(co.x) > torso_max_x:
                    kb.data[vi].co = base_obj[vi]
                    continue
                d = Vector((0.0, 0.0, 0.0))
                if mn == "Anat_Throat_Swallow":
                    if (co.y - neck_p.y) * fs > 0.005:
                        w = _gauss((co - throat_center).length, 0.045)
                        d = Vector((0.0, fs * 0.018, -0.004)) * w
                elif mn == "Anat_Breathing_Chest":
                    if (co.y - chest_p.y) * fs > -0.02:
                        zb = _gauss(abs(co.z - (chest_p.z + 0.06)), 0.11)
                        d = Vector((co.x * 0.055, fs * 0.018, 0.005)) * zb
                elif mn == "Anat_Breathing_Belly":
                    if (co.y - hips_p.y) * fs > 0.005:
                        w = _gauss((co - belly_center).length, 0.13)
                        d = Vector((0.0, fs * 0.022, 0.0)) * w
                elif mn == "Anat_Stomach_Full":
                    if (co.y - hips_p.y) * fs > 0.005:
                        w = _gauss((co - stomach_center).length, 0.165)
                        d = Vector((co.x * 0.07, fs * 0.036, -0.003)) * w
                elif mn == "Anat_Belly_Distend":
                    if (co.y - hips_p.y) * fs > 0.005:
                        w = _gauss((co - belly_center).length, 0.165)
                        d = Vector((co.x * 0.08, fs * 0.034, -0.006)) * w
                elif mn == "Anat_Pelvic_Relax":
                    w = _gauss((co - crotch_p).length, 0.095)
                    d = Vector((0.0, 0.0, -0.012)) * w
                elif mn == "Anat_Anal_Open":
                    w = _gauss((co - anus_p).length, 0.065)
                    if w > 0.002:
                        sgn = 1.0 if co.x >= anus_p.x else -1.0
                        d = Vector((sgn * 0.016, -fs * 0.004, 0.0)) * w
                elif mn == "Anat_Anal_Body_Dilate":
                    w = _gauss((co - anus_p).length, 0.055)
                    if w > 0.002:
                        sgn = 1.0 if co.x >= anus_p.x else -1.0
                        d = Vector((sgn * 0.018, -fs * 0.004, 0.006)) * w
                elif mn == "Anat_Pelvic_Depth_Bulge":
                    if (co.y - hips_p.y) * fs > 0.005:
                        w = _gauss((co - pelvic_bulge_center).length, 0.095)
                        d = Vector((0.0, fs * 0.014, 0.002)) * w
                if d.length_squared > 1e-10:
                    kb.data[vi].co = rig_to_obj @ (co + d)
                    moved += 1
                else:
                    kb.data[vi].co = base_obj[vi]
            if moved > 0:
                created_set.add(mn)
        mobj.data.update()
    return [mn for mn in ANAT_BODY_MORPH_NAMES if mn in created_set]


def attach_functional_anatomy_system(
    rig: Any,
    body_mesh: Any,
    all_meshes: list[Any],
    *,
    is_male: bool = False,
    body_meshes: list[Any] | None = None,
) -> dict[str, Any]:
    """Attache géométrie pelvienne continue conformée + cavités internes, os fonctionnels et morphs."""
    from mathutils import Vector

    hips_name = _find_bone(rig, ("j_bip_c_hips", "pelvis", "b_pelvis", "hips", "mixamorig:hips"))
    spine_name = _find_bone(rig, ("j_bip_c_spine", "spine_01", "b_spine1", "spine1", "spine", "mixamorig:spine"))
    chest_name = _find_bone(rig, ("j_bip_c_chest", "spine_02", "b_spine3", "b_spine2", "chest", "spine2", "mixamorig:spine2"))
    neck_name = _find_bone(rig, ("j_bip_c_neck", "neck", "b_neck", "mixamorig:neck"))
    thigh_l_name = _find_bone(rig, ("j_bip_l_upperleg", "thigh_l", "b_thigh_l", "leftupperleg", "upleg.l", "mixamorig:leftupleg"))
    thigh_r_name = _find_bone(rig, ("j_bip_r_upperleg", "thigh_r", "b_thigh_r", "rightupperleg", "upleg.r", "mixamorig:rightupleg"))
    foot_l_name = _find_bone(rig, ("j_bip_l_foot", "foot_l", "b_foot_l", "leftfoot", "foot.l", "mixamorig:leftfoot"))
    toe_l_name = _find_bone(rig, ("j_bip_l_toebase", "ball_l", "toes_l", "b_toe_l", "lefttoebase", "mixamorig:lefttoebase"))

    skin_body_meshes = [o for o in (body_meshes or []) if o is not None and o.type == "MESH"]
    if not skin_body_meshes and body_mesh is not None:
        skin_body_meshes = [body_mesh]

    if not hips_name or not skin_body_meshes:
        return {"ok": False, "error": "hips or body_mesh missing"}

    primary_body = skin_body_meshes[0]

    forward_sign = -1.0
    if foot_l_name and toe_l_name:
        dy = rig.data.bones[toe_l_name].head_local.y - rig.data.bones[foot_l_name].head_local.y
        if abs(dy) > 0.01:
            forward_sign = -1.0 if dy < 0.0 else 1.0

    hips_p = rig.data.bones[hips_name].head_local.copy()
    thigh_l_p = rig.data.bones[thigh_l_name].head_local.copy() if thigh_l_name else hips_p + Vector((0.08, 0.0, -0.02))
    thigh_r_p = rig.data.bones[thigh_r_name].head_local.copy() if thigh_r_name else hips_p + Vector((-0.08, 0.0, -0.02))
    hip_w = max(0.055, min(0.16, abs(thigh_l_p.x - thigh_r_p.x) * 0.5))

    # Mesure exacte sur la vraie ligne médiane pelvienne sur tous les sous-meshes corps
    rig_inv = rig.matrix_world.inverted()
    mid_half_x = max(0.016, hip_w * 0.22)
    mid_pts: list[Any] = []
    for mobj in skin_body_meshes:
        obj_to_rig = rig_inv @ mobj.matrix_world
        for v in mobj.data.vertices:
            p = obj_to_rig @ v.co
            if abs(p.x - hips_p.x) < mid_half_x and abs(p.y - hips_p.y) < 0.14 and hips_p.z - 0.14 < p.z < hips_p.z + 0.01:
                mid_pts.append(p)
    if mid_pts:
        zs = sorted(p.z for p in mid_pts)
        # Minimum médian (quantile ~12 %) pour ignorer tout vertex isolé bas de cuisse
        crotch_z = zs[max(0, min(len(zs) - 1, len(zs) // 8))]
        ys = [p.y for p in mid_pts]
        front_y = min(ys) if forward_sign < 0.0 else max(ys)
        back_y = max(ys) if forward_sign < 0.0 else min(ys)
    else:
        crotch_z = hips_p.z - 0.09
        front_y = hips_p.y + forward_sign * 0.075
        back_y = hips_p.y - forward_sign * 0.070

    landmarks = compute_pelvic_landmarks(
        tuple(hips_p),
        tuple(thigh_l_p),
        tuple(thigh_r_p),
        crotch_z,
        front_y,
        back_y,
        forward_sign=forward_sign,
    )

    mtoon1_src = _find_body_mtoon1_source(primary_body)
    is_unlit = _is_body_skin_unlit(primary_body)
    skin_srgb = _extract_skin_srgb(all_meshes, body_mesh=primary_body)
    mat_skin, mat_muc = _create_anatomy_materials(skin_srgb, is_unlit=is_unlit, mtoon1_src=mtoon1_src)
    added_bones = _add_functional_bones(rig, hips_name, neck_name, spine_name, landmarks, is_male=is_male)
    pelvic_obj, genital_morphs = _build_pelvic_mesh(
        rig,
        skin_body_meshes,
        hips_name,
        landmarks,
        mat_skin,
        mat_muc,
        is_male=is_male,
    )
    body_morphs = _add_digestive_body_morphs(rig, skin_body_meshes, hips_name, spine_name, chest_name, neck_name, landmarks)

    return {
        "ok": True,
        "is_male": is_male,
        "is_unlit": is_unlit,
        "pelvic_mesh": pelvic_obj.name,
        "body_meshes_count": len(skin_body_meshes),
        "skin_srgb": [round(x, 3) for x in skin_srgb],
        "added_bones": added_bones,
        "genital_morphs": genital_morphs,
        "digestive_morphs": body_morphs,
        "landmarks": {k: (round(v, 4) if isinstance(v, float) else [round(x, 4) for x in v]) for k, v in landmarks.items()},
    }
