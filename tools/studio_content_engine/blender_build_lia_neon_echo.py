#!/usr/bin/env python3
"""
Assembleur Blender 5.2 LTS V2 pour « Lia · Neon Echo »
(VRM 1.0 + GLB Godot + Proportions Idol élancées + Visière cristalline & Ear-Pods noirs chromés + Planche 4 vues Cycles).
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
from pathlib import Path
from typing import Any

import bmesh
import bpy
from mathutils import Matrix, Vector


def _clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for col in (bpy.data.meshes, bpy.data.armatures, bpy.data.materials, bpy.data.cameras, bpy.data.lights, bpy.data.images):
        for item in list(col):
            if item.users == 0:
                col.remove(item)


def _load_image_packed(path: Path, colorspace: str = "sRGB") -> bpy.types.Image:
    img = bpy.data.images.load(str(path), check_existing=False)
    try:
        img.colorspace_settings.name = colorspace
    except Exception:
        pass
    try:
        img.pack()
    except Exception:
        pass
    return img


def _set_mtoon1_image(tex_info: Any, img: bpy.types.Image) -> None:
    if hasattr(tex_info, "index") and hasattr(tex_info.index, "source"):
        tex_info.index.source = img
    elif hasattr(tex_info, "source"):
        tex_info.source = img


def _get_vrm_bone_map(rig: bpy.types.Object) -> dict[str, str]:
    bmap: dict[str, str] = {}
    ext = getattr(rig.data, "vrm_addon_extension", None)
    if ext and ext.spec_version == "1.0":
        hb = ext.vrm1.humanoid.human_bones
        for key in dir(hb):
            if key.startswith("_"):
                continue
            item = getattr(hb, key, None)
            node = getattr(item, "node", None)
            if node and getattr(node, "bone_name", ""):
                bmap[key] = node.bone_name
    return bmap


def _refine_head_proportion(rig: bpy.types.Object, bmap: dict[str, str], head_scale: float = 0.85) -> dict[str, Any]:
    """Affinage uniforme de la tête autour du pivot `head` pour une silhouette élancée façon ARIA-07,
    en préservant 100 % des Shape Keys faciales, expressions VRM et SpringBones cheveux.
    """
    head_bn = bmap.get("head")
    if not head_bn or head_bn not in rig.data.bones or abs(head_scale - 1.0) < 1e-4:
        return {"applied": False}

    # Pivot monde : base du bone head (jonction cou -> crâne)
    pivot_w = rig.matrix_world @ rig.data.bones[head_bn].head_local

    # 1) Identifier tous les bones descendants de `head` (yeux, springBones cheveux, etc.)
    head_descendants: set[str] = set()
    def _collect(b: bpy.types.Bone) -> None:
        for ch in b.children:
            head_descendants.add(ch.name)
            _collect(ch)
    _collect(rig.data.bones[head_bn])
    head_all = {head_bn} | head_descendants

    # 2) Ajuster les EditBones descendants autour de `pivot_w` (en rest pose)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    inv_rig = rig.matrix_world.inverted()
    pivot_rig = inv_rig @ pivot_w
    for eb in rig.data.edit_bones:
        if eb.name == head_bn:
            eb.tail = pivot_rig + (eb.tail - pivot_rig) * head_scale
        elif eb.name in head_descendants:
            eb.head = pivot_rig + (eb.head - pivot_rig) * head_scale
            eb.tail = pivot_rig + (eb.tail - pivot_rig) * head_scale
    bpy.ops.object.mode_set(mode="OBJECT")

    # 3) Ajuster les meshes enfants selon le poids d'influence des bones de la tête
    adjusted_meshes: list[str] = []
    for obj in list(rig.children):
        if obj.type != "MESH":
            continue
        inv_m = obj.matrix_world.inverted()
        pivot_local = inv_m @ pivot_w

        # Poids combiné des vertex groups appartenant à la tête (head + enfants)
        vg_indices = {vg.index for vg in obj.vertex_groups if vg.name in head_all}
        n_verts = len(obj.data.vertices)
        weights = [0.0] * n_verts
        is_full_head_mesh = ("face" in obj.name.lower()) or ("hair" in obj.name.lower())
        if is_full_head_mesh:
            weights = [1.0] * n_verts
        elif vg_indices:
            for v in obj.data.vertices:
                w = sum(g.weight for g in v.groups if g.group in vg_indices)
                weights[v.index] = min(1.0, max(0.0, w))

        if max(weights, default=0.0) <= 0.0:
            continue

        # Si le mesh a des Shape Keys (ex: Face), transformer TOUTES les shape keys identiquement
        if obj.data.shape_keys and obj.data.shape_keys.key_blocks:
            for kb in obj.data.shape_keys.key_blocks:
                for i, w in enumerate(weights):
                    if w > 1e-4:
                        s = 1.0 + (head_scale - 1.0) * w
                        co = kb.data[i].co
                        kb.data[i].co = pivot_local + (co - pivot_local) * s
        # Et toujours mettre à jour la géométrie de base
        for i, w in enumerate(weights):
            if w > 1e-4:
                s = 1.0 + (head_scale - 1.0) * w
                co = obj.data.vertices[i].co
                obj.data.vertices[i].co = pivot_local + (co - pivot_local) * s
        obj.data.update()
        adjusted_meshes.append(obj.name)

    bpy.context.view_layer.update()
    return {"applied": True, "head_scale": head_scale, "meshes": adjusted_meshes, "descendants": len(head_descendants)}


def _apply_neon_echo_materials(textures_dir: Path) -> list[str]:
    img_body = _load_image_packed(textures_dir / "body_neon_echo_albedo.png")
    img_body_emi = _load_image_packed(textures_dir / "body_neon_echo_emissive.png")
    img_face = _load_image_packed(textures_dir / "face_neon_echo.png")
    img_iris = _load_image_packed(textures_dir / "iris_neon_echo.png")
    img_iris_emi = _load_image_packed(textures_dir / "iris_neon_echo_emissive.png")
    img_ew = _load_image_packed(textures_dir / "eyewhite_neon_echo.png")
    img_hair = _load_image_packed(textures_dir / "hair_neon_echo_albedo.png")
    img_hair_emi = _load_image_packed(textures_dir / "hair_neon_echo_emissive.png")

    updated: list[str] = []

    for mat in bpy.data.materials:
        lname = mat.name.lower()
        if "outline" in lname:
            continue
        m1 = getattr(getattr(mat, "vrm_addon_extension", None), "mtoon1", None)
        if not m1 or not m1.enabled:
            continue
        ext = m1.extensions.vrmc_materials_mtoon
        pbr = m1.pbr_metallic_roughness

        if "body" in lname:
            _set_mtoon1_image(pbr.base_color_texture, img_body)
            _set_mtoon1_image(ext.shade_multiply_texture, img_body)
            _set_mtoon1_image(m1.emissive_texture, img_body_emi)
            pbr.base_color_factor = (1.0, 1.0, 1.0, 1.0)
            ext.shade_color_factor = (0.72, 0.70, 0.85)
            m1.emissive_factor = (1.35, 1.35, 1.35)
            ext.parametric_rim_color_factor = (0.24, 0.82, 1.0)
            ext.parametric_rim_fresnel_power_factor = 3.5
            ext.rim_lighting_mix_factor = 0.55
            ext.shading_shift_factor = -0.06
            ext.outline_width_mode = "none"
            updated.append(mat.name)

        elif "face_00_skin" in lname or ("face" in lname and "skin" in lname):
            _set_mtoon1_image(pbr.base_color_texture, img_face)
            _set_mtoon1_image(ext.shade_multiply_texture, img_face)
            pbr.base_color_factor = (1.0, 1.0, 1.0, 1.0)
            ext.shade_color_factor = (0.85, 0.81, 0.93)
            m1.emissive_factor = (0.0, 0.0, 0.0)
            ext.parametric_rim_color_factor = (0.90, 0.65, 0.95)
            ext.parametric_rim_fresnel_power_factor = 4.0
            ext.rim_lighting_mix_factor = 0.60
            ext.outline_width_mode = "none"
            updated.append(mat.name)

        elif "eyeiris" in lname or "iris" in lname:
            _set_mtoon1_image(pbr.base_color_texture, img_iris)
            _set_mtoon1_image(ext.shade_multiply_texture, img_iris)
            _set_mtoon1_image(m1.emissive_texture, img_iris_emi)
            pbr.base_color_factor = (1.0, 1.0, 1.0, 1.0)
            ext.shade_color_factor = (0.88, 0.92, 1.0)
            m1.emissive_factor = (0.85, 0.92, 1.0)
            updated.append(mat.name)

        elif "eyewhite" in lname:
            _set_mtoon1_image(pbr.base_color_texture, img_ew)
            _set_mtoon1_image(ext.shade_multiply_texture, img_ew)
            pbr.base_color_factor = (1.0, 1.0, 1.0, 1.0)
            ext.shade_color_factor = (0.84, 0.84, 0.94)
            m1.emissive_factor = (0.02, 0.02, 0.04)
            updated.append(mat.name)

        elif "eyehighlight" in lname:
            pbr.base_color_factor = (1.0, 1.0, 1.0, 1.0)
            m1.emissive_factor = (0.70, 0.88, 1.0)
            updated.append(mat.name)

        elif "eyelash" in lname or "eyeline" in lname:
            pbr.base_color_factor = (0.05, 0.03, 0.12, 1.0)
            ext.shade_color_factor = (0.02, 0.01, 0.06)
            m1.emissive_factor = (0.0, 0.0, 0.0)
            updated.append(mat.name)

        elif "brow" in lname:
            pbr.base_color_factor = (0.78, 0.24, 0.64, 1.0)
            ext.shade_color_factor = (0.48, 0.14, 0.42)
            m1.emissive_factor = (0.04, 0.01, 0.04)
            updated.append(mat.name)

        elif "mouth" in lname:
            pbr.base_color_factor = (0.92, 0.52, 0.68, 1.0)
            ext.shade_color_factor = (0.72, 0.36, 0.52)
            m1.emissive_factor = (0.0, 0.0, 0.0)
            updated.append(mat.name)

        elif "hair" in lname:
            _set_mtoon1_image(pbr.base_color_texture, img_hair)
            _set_mtoon1_image(ext.shade_multiply_texture, img_hair)
            _set_mtoon1_image(m1.emissive_texture, img_hair_emi)
            pbr.base_color_factor = (1.0, 1.0, 1.0, 1.0)
            ext.shade_color_factor = (0.56, 0.44, 0.84)
            m1.emissive_factor = (0.45, 0.48, 0.60)
            ext.parametric_rim_color_factor = (0.28, 0.94, 1.0)
            ext.parametric_rim_fresnel_power_factor = 2.4
            ext.rim_lighting_mix_factor = 0.25
            ext.outline_width_mode = "none"
            updated.append(mat.name)

    return updated


def _make_mtoon1_mat(
    name: str,
    base_rgba: tuple[float, float, float, float],
    shade_rgb: tuple[float, float, float] | None = None,
    emissive_rgb: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rim_rgb: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rim_power: float = 2.8,
    rim_mix: float = 0.4,
    alpha_mode: str = "OPAQUE",
    double_sided: bool = True,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    m1 = mat.vrm_addon_extension.mtoon1
    m1.enabled = True
    m1.alpha_mode = alpha_mode
    m1.double_sided = double_sided
    m1.pbr_metallic_roughness.base_color_factor = base_rgba
    m1.emissive_factor = emissive_rgb
    ext = m1.extensions.vrmc_materials_mtoon
    ext.shade_color_factor = shade_rgb if shade_rgb else (base_rgba[0] * 0.72, base_rgba[1] * 0.72, base_rgba[2] * 0.78)
    ext.parametric_rim_color_factor = rim_rgb
    ext.parametric_rim_fresnel_power_factor = rim_power
    ext.rim_lighting_mix_factor = rim_mix
    ext.outline_width_mode = "none"
    if alpha_mode == "BLEND":
        mat.blend_method = "BLEND"
    return mat


def _measure_head_landmarks(rig: bpy.types.Object, bmap: dict[str, str]) -> dict[str, float]:
    face_obj = next((o for o in bpy.data.objects if o.type == "MESH" and "face" in o.name.lower()), None)
    if not face_obj:
        return {"eye_z": 1.34, "face_front_y": -0.075, "head_hw": 0.078, "ear_x": 0.074, "ear_y": -0.012, "ear_z": 1.33}

    eye_zs: list[float] = []
    eye_ys: list[float] = []
    xs: list[float] = []
    mat_w = face_obj.matrix_world
    iris_mat_idx = {i for i, m in enumerate(face_obj.data.materials) if m and "iris" in m.name.lower()}
    if iris_mat_idx:
        for poly in face_obj.data.polygons:
            if poly.material_index in iris_mat_idx:
                c = mat_w @ poly.center
                eye_zs.append(c.z)
                eye_ys.append(c.y)

    all_ys = [(mat_w @ v.co).y for v in face_obj.data.vertices]
    for v in face_obj.data.vertices:
        xs.append(abs((mat_w @ v.co).x))

    face_front_y = min(all_ys)
    eye_z = sum(eye_zs) / len(eye_zs) if eye_zs else 1.34
    eye_y = min(eye_ys) if eye_ys else (face_front_y + 0.012)

    ear_xs = [
        abs((mat_w @ v.co).x)
        for v in face_obj.data.vertices
        if abs((mat_w @ v.co).z - (eye_z - 0.008)) < 0.022 and (mat_w @ v.co).y > face_front_y + 0.030
    ]
    ear_x = max(ear_xs) if ear_xs else 0.074
    head_hw = max(xs) if xs else 0.078

    return {
        "eye_z": float(eye_z),
        "eye_y": float(eye_y),
        "face_front_y": float(face_front_y),
        "head_hw": float(head_hw),
        "ear_x": float(ear_x),
        "ear_y": float(face_front_y + 0.060),
        "ear_z": float(eye_z - 0.006),
    }


def _attach_mesh_to_bone(mesh_obj: bpy.types.Object, rig: bpy.types.Object, bone_name: str) -> None:
    mesh_obj.parent = rig
    vg = mesh_obj.vertex_groups.get(bone_name) or mesh_obj.vertex_groups.new(name=bone_name)
    vg.add([v.index for v in mesh_obj.data.vertices], 1.0, "REPLACE")
    mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
    mod.object = rig


def _join_objects(objs: list[bpy.types.Object], name: str) -> bpy.types.Object:
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    joined = bpy.context.active_object
    joined.name = name
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return joined


def _build_tube_between(p0: Vector, p1: Vector, radius: float, mat: bpy.types.Material, segs: int = 12) -> bpy.types.Object:
    d = p1 - p0
    length = d.length
    mid = (p0 + p1) * 0.5
    bpy.ops.mesh.primitive_cylinder_add(vertices=segs, radius=radius, depth=max(length, 1e-4), location=mid)
    obj = bpy.context.active_object
    obj.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    for p in obj.data.polygons:
        p.use_smooth = True
    obj.data.materials.append(mat)
    return obj


def _build_aria_accessories(rig: bpy.types.Object, bmap: dict[str, str]) -> list[str]:
    """Accessoires V2 ultra-propres calibrés sur la tête affinée :
    1) Visière holographique cristalline transparente (sans cacher les yeux + raccord propre aux ear-pods)
    2) Ear-pods noirs chromés profonds + fin anneau cyan & point magenta
    3) Boucles d'oreilles prismatiques losanges fines
    """
    head_bn = bmap.get("head")
    if not head_bn:
        return []

    lm = _measure_head_landmarks(rig, bmap)
    eye_z = lm["eye_z"]
    face_front_y = lm["face_front_y"]
    ear_x = lm["ear_x"]
    ear_y = lm["ear_y"]
    ear_z = lm["ear_z"]

    # Verre ultra-cristallin (alpha 0.13) -> yeux & cils 100 % nets derrière !
    mat_glass = _make_mtoon1_mat(
        "Lia_HoloVisor_Glass",
        base_rgba=(0.35, 0.94, 1.0, 0.13),
        shade_rgb=(0.18, 0.78, 0.96),
        emissive_rgb=(0.04, 0.22, 0.30),
        rim_rgb=(0.45, 0.96, 1.0),
        rim_power=3.5,
        rim_mix=0.35,
        alpha_mode="BLEND",
        double_sided=True,
    )
    mat_visor_rim = _make_mtoon1_mat(
        "Lia_HoloVisor_NeonRim",
        base_rgba=(0.42, 0.96, 1.0, 1.0),
        shade_rgb=(0.18, 0.80, 0.98),
        emissive_rgb=(0.32, 1.20, 1.40),
        alpha_mode="OPAQUE",
        double_sided=True,
    )
    # Noir chromé profond (contraste fort sur les cheveux holographiques !)
    mat_chrome_dark = _make_mtoon1_mat(
        "Lia_CyberChrome_Dark",
        base_rgba=(0.045, 0.050, 0.082, 1.0),
        shade_rgb=(0.020, 0.022, 0.040),
        emissive_rgb=(0.0, 0.0, 0.0),
        rim_rgb=(0.24, 0.34, 0.52),
        rim_power=4.0,
        rim_mix=0.65,
        alpha_mode="OPAQUE",
        double_sided=True,
    )
    mat_neon_mag = _make_mtoon1_mat(
        "Lia_Neon_Magenta",
        base_rgba=(1.0, 0.20, 0.80, 1.0),
        shade_rgb=(0.82, 0.10, 0.64),
        emissive_rgb=(1.40, 0.20, 1.10),
        alpha_mode="OPAQUE",
        double_sided=True,
    )

    created: list[str] = []

    # ── 1) Visière holographique cristalline V2 ──
    vis_r = max(0.072, ear_x * 1.02)
    cyl_cy = face_front_y - 0.011 + vis_r
    segs = 36
    ang_max = math.radians(60.0)

    def _visor_profile(t: float) -> tuple[float, float, float, float]:
        ang = t * ang_max
        vx = vis_r * math.sin(ang)
        vy = cyl_cy - vis_r * math.cos(ang)
        taper = 1.0 - 0.22 * (t * t)
        nose_lift = 0.0075 * math.exp(-((t / 0.16) ** 2))
        zt = eye_z + 0.0155 * taper
        zb = eye_z - 0.0165 * taper + nose_lift
        return vx, vy, zt, zb

    vis_parts: list[bpy.types.Object] = []

    # Verre incurvé ultra-fin
    mesh_glass = bpy.data.meshes.new("VisorGlass")
    bm = bmesh.new()
    top_v, bot_v = [], []
    top_pts, bot_pts = [], []
    for i in range(segs + 1):
        t = -1.0 + 2.0 * (i / segs)
        vx, vy, zt, zb = _visor_profile(t)
        top_pts.append(Vector((vx, vy, zt)))
        bot_pts.append(Vector((vx, vy, zb)))
        top_v.append(bm.verts.new((vx, vy, zt)))
        bot_v.append(bm.verts.new((vx, vy, zb)))
    for i in range(segs):
        bm.faces.new((bot_v[i], bot_v[i + 1], top_v[i + 1], top_v[i]))
    bm.to_mesh(mesh_glass)
    bm.free()
    glass_obj = bpy.data.objects.new("VisorGlass", mesh_glass)
    bpy.context.collection.objects.link(glass_obj)
    solid = glass_obj.modifiers.new("Solid", "SOLIDIFY")
    solid.thickness = 0.0014
    bpy.context.view_layer.objects.active = glass_obj
    bpy.ops.object.modifier_apply(modifier=solid.name)
    for p in glass_obj.data.polygons:
        p.use_smooth = True
    glass_obj.data.materials.append(mat_glass)
    vis_parts.append(glass_obj)

    # Fin contour néon cyan (tube continu le long du bord haut et du bord bas échancré -> zéro bande pleine !)
    def _build_rim_curve(pts: list[Vector], radius: float, mat: bpy.types.Material, name: str) -> bpy.types.Object:
        curve_data = bpy.data.curves.new(name, type="CURVE")
        curve_data.dimensions = "3D"
        curve_data.bevel_depth = radius
        curve_data.bevel_resolution = 3
        spl = curve_data.splines.new("POLY")
        spl.points.add(len(pts) - 1)
        for idx, pt in enumerate(pts):
            spl.points[idx].co = (pt.x, pt.y, pt.z, 1.0)
        cobj = bpy.data.objects.new(name, curve_data)
        bpy.context.collection.objects.link(cobj)
        bpy.ops.object.select_all(action="DESELECT")
        cobj.select_set(True)
        bpy.context.view_layer.objects.active = cobj
        bpy.ops.object.convert(target="MESH")
        mobj = bpy.context.active_object
        for p in mobj.data.polygons:
            p.use_smooth = True
        mobj.data.materials.append(mat)
        return mobj

    vis_parts.append(_build_rim_curve(top_pts, 0.0014, mat_visor_rim, "VisorRimTop"))
    vis_parts.append(_build_rim_curve(bot_pts, 0.0011, mat_visor_rim, "VisorRimBot"))

    # Branches latérales connectées EXACTEMENT des bords externes du verre vers le centre de chaque ear-pod !
    for side, edge_idx in ((-1.0, 0), (1.0, segs)):
        p_visor = (top_pts[edge_idx] + bot_pts[edge_idx]) * 0.5
        p_ear = Vector((side * (ear_x + 0.006), ear_y, ear_z + 0.002))
        vis_parts.append(_build_tube_between(p_visor, p_ear, 0.0018, mat_chrome_dark))

    visor_obj = _join_objects(vis_parts, "Lia_HoloVisor")
    _attach_mesh_to_bone(visor_obj, rig, head_bn)
    created.append("Lia_HoloVisor")

    # ── 2) Ear-Pods noirs chromés + 3) Boucles prismatiques fines ──
    ear_parts: list[bpy.types.Object] = []
    for side in (-1.0, 1.0):
        ex = side * (ear_x + 0.006)
        # Boîtier principal noir chromé compact
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=28,
            radius=0.0155,
            depth=0.0105,
            location=(ex, ear_y, ear_z),
            rotation=(0.0, math.pi * 0.5, 0.0),
        )
        pod = bpy.context.active_object
        for p in pod.data.polygons:
            p.use_smooth = True
        pod.data.materials.append(mat_chrome_dark)
        ear_parts.append(pod)

        # Fin rebord extérieur argent/cyan
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.0120,
            minor_radius=0.0014,
            major_segments=28,
            minor_segments=10,
            location=(ex + side * 0.0052, ear_y, ear_z),
            rotation=(0.0, math.pi * 0.5, 0.0),
        )
        ring_c = bpy.context.active_object
        for p in ring_c.data.polygons:
            p.use_smooth = True
        ring_c.data.materials.append(mat_visor_rim)
        ear_parts.append(ring_c)

        # Micro-cœur magenta central
        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=16,
            ring_count=10,
            radius=0.0038,
            location=(ex + side * 0.0055, ear_y, ear_z),
        )
        core_m = bpy.context.active_object
        core_m.scale = (0.40, 1.0, 1.0)
        bpy.ops.object.transform_apply(scale=True)
        core_m.data.materials.append(mat_neon_mag)
        ear_parts.append(core_m)

        # Tige fine chromée + boucle losange holographique élégante
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=10,
            radius=0.0010,
            depth=0.011,
            location=(ex + side * 0.003, ear_y - 0.002, ear_z - 0.019),
        )
        stem = bpy.context.active_object
        stem.data.materials.append(mat_chrome_dark)
        ear_parts.append(stem)

        # Cadre losange filaire fin (4 arêtes sombres/cyan) + cœur cristal magenta
        top_g = Vector((ex + side * 0.0035, ear_y - 0.002, ear_z - 0.024))
        bot_g = Vector((ex + side * 0.0035, ear_y - 0.002, ear_z - 0.044))
        fwd_g = Vector((ex + side * 0.0035, ear_y - 0.0085, ear_z - 0.034))
        bck_g = Vector((ex + side * 0.0035, ear_y + 0.0045, ear_z - 0.034))
        for a, b in ((top_g, fwd_g), (fwd_g, bot_g), (bot_g, bck_g), (bck_g, top_g)):
            ear_parts.append(_build_tube_between(a, b, 0.0009, mat_visor_rim, segs=8))

        bpy.ops.mesh.primitive_ico_sphere_add(
            subdivisions=1,
            radius=0.0038,
            location=(ex + side * 0.0035, ear_y - 0.002, ear_z - 0.034),
        )
        gem_in = bpy.context.active_object
        gem_in.scale = (0.50, 0.65, 1.45)
        bpy.ops.object.transform_apply(scale=True)
        gem_in.data.materials.append(mat_neon_mag)
        ear_parts.append(gem_in)

    ear_obj = _join_objects(ear_parts, "Lia_EarPods_And_Earrings")
    _attach_mesh_to_bone(ear_obj, rig, head_bn)
    created.append("Lia_EarPods_And_Earrings")
    return created


def _pose_arms_relaxed(rig: bpy.types.Object, bmap: dict[str, str], down_deg: float = 74.0) -> None:
    """Abaisse proprement les deux bras en pose naturelle détendue quel que soit l'axe local du bone."""
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="POSE")
    for side_key, sign in (("leftUpperArm", 1.0), ("rightUpperArm", -1.0)):
        bn = bmap.get(side_key)
        if not bn or bn not in rig.pose.bones:
            continue
        pb = rig.pose.bones[bn]
        # Rotation monde autour de l'axe avant/arrière (Y monde) pour abaisser le bras (+/-X vers -Z)
        # Pour le bras +X (left ou right), abaisser vers -Z = rotation autour de +Y monde de +down_deg !
        bone_head_w = rig.matrix_world @ pb.bone.head_local
        bone_tail_w = rig.matrix_world @ pb.bone.tail_local
        arm_dir_x = (bone_tail_w - bone_head_w).x
        rot_angle = math.radians(down_deg) * (1.0 if arm_dir_x > 0 else -1.0)
        rot_world = Matrix.Rotation(rot_angle, 4, "Y")
        # Convertir la rotation monde en espace local du bone
        bone_mat_w = rig.matrix_world @ pb.bone.matrix_local
        rot_local = bone_mat_w.to_3x3().inverted() @ rot_world.to_3x3() @ bone_mat_w.to_3x3()
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = rot_local.to_quaternion()

    # Légère flexion naturelle des coudes vers l'avant
    for side_key in ("leftLowerArm", "rightLowerArm"):
        bn = bmap.get(side_key)
        if not bn or bn not in rig.pose.bones:
            continue
        pb = rig.pose.bones[bn]
        bone_mat_w = rig.matrix_world @ pb.bone.matrix_local
        rot_world = Matrix.Rotation(math.radians(-8.0), 4, "X")
        rot_local = bone_mat_w.to_3x3().inverted() @ rot_world.to_3x3() @ bone_mat_w.to_3x3()
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = rot_local.to_quaternion()

    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()


def _render_4views_sheet(rig: bpy.types.Object, bmap: dict[str, str], out_dir: Path, samples: int = 12) -> Path:
    _pose_arms_relaxed(rig, bmap, down_deg=74.0)

    lm = _measure_head_landmarks(rig, bmap)
    eye_z = lm["eye_z"]

    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.85, depth=0.02, location=(0.0, 0.0, -0.012))
    floor = bpy.context.active_object
    fmat = bpy.data.materials.new("Stage_Floor")
    bsdf = fmat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.015, 0.018, 0.048, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.25
        bsdf.inputs["Metallic"].default_value = 0.55
    floor.data.materials.append(fmat)

    for r, col in ((0.44, (1.0, 0.15, 0.80, 1.0)), (0.56, (0.10, 0.90, 1.0, 1.0))):
        bpy.ops.mesh.primitive_torus_add(
            major_radius=r, minor_radius=0.005, major_segments=64, minor_segments=10, location=(0.0, 0.0, 0.003)
        )
        t_obj = bpy.context.active_object
        tmat = bpy.data.materials.new(f"Ring_{r}")
        bs = tmat.node_tree.nodes.get("Principled BSDF")
        if bs:
            bs.inputs["Base Color"].default_value = col
            bs.inputs["Emission Color"].default_value = col
            bs.inputs["Emission Strength"].default_value = 3.8
        t_obj.data.materials.append(tmat)

    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.max_bounces = 4
    sc.cycles.transparent_max_bounces = 8
    sc.cycles.use_denoising = False
    sc.render.resolution_x = 560
    sc.render.resolution_y = 920
    sc.render.image_settings.file_format = "PNG"

    world = sc.world or bpy.data.worlds.new("NeonEchoWorld")
    sc.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.015, 0.016, 0.042, 1.0)
        bg.inputs[1].default_value = 0.75

    # Éclairage studio équilibré (sans surexposer la céramique blanche ni le visage)
    for nm, loc, energy, col in [
        ("KeyFront", (1.3, -2.5, 2.0), 145.0, (1.0, 0.98, 1.0)),
        ("FillLeftMag", (-2.1, -1.2, 1.5), 95.0, (1.0, 0.58, 0.92)),
        ("FillRightCya", (2.1, -1.0, 1.4), 95.0, (0.58, 0.94, 1.0)),
        ("BackRim", (0.0, 2.3, 2.1), 135.0, (0.85, 0.90, 1.0)),
    ]:
        ld = bpy.data.lights.new(nm, type="AREA")
        ld.energy = energy
        ld.color = col
        ld.size = 1.6
        lo = bpy.data.objects.new(nm, ld)
        bpy.context.collection.objects.link(lo)
        lo.location = loc
        direction = Vector((0.0, 0.0, 0.90)) - Vector(loc)
        lo.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    cam_data = bpy.data.cameras.new("SheetCam")
    cam_obj = bpy.data.objects.new("SheetCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    sc.camera = cam_obj

    def _aim_cam(loc: tuple[float, float, float], target: tuple[float, float, float], lens: float = 58.0) -> None:
        cam_data.lens = lens
        cam_obj.location = loc
        d = Vector(target) - Vector(loc)
        cam_obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()

    views_dir = out_dir / "_sheet_views"
    views_dir.mkdir(parents=True, exist_ok=True)
    rendered_files: list[tuple[str, Path]] = []

    dist = 2.55
    center_z = 0.74
    for label, deg in [("FACE", 0.0), ("PROFIL", 90.0), ("DOS", 180.0), ("3/4", -32.0)]:
        rad = math.radians(deg)
        _aim_cam((dist * math.sin(rad), -dist * math.cos(rad), center_z + 0.08), (0.0, 0.0, center_z), lens=56.0)
        fp = views_dir / f"view_{label.replace('/', '_')}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        rendered_files.append((label, fp))

    _aim_cam((0.15, -0.72, eye_z + 0.005), (0.0, -0.02, eye_z - 0.03), lens=72.0)
    fp_close = views_dir / "view_CLOSEUP.png"
    sc.render.filepath = str(fp_close)
    bpy.ops.render.render(write_still=True)
    rendered_files.append(("VISAGE", fp_close))

    meta_path = views_dir / "views.json"
    meta_path.write_text(json.dumps([(lbl, str(p)) for lbl, p in rendered_files], indent=2), encoding="utf-8")
    return meta_path


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Build Lia_NeonEcho.vrm V2 dans Blender 5.2")
    parser.add_argument("--source", required=True)
    parser.add_argument("--textures-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--head-scale", type=float, default=0.85)
    parser.add_argument("--render-sheet", action="store_true")
    parser.add_argument("--samples", type=int, default=12)
    args = parser.parse_args(argv)

    src = Path(args.source).resolve()
    tex_dir = Path(args.textures_dir).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    _clear_scene()
    bpy.ops.import_scene.vrm(filepath=str(src))

    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not armatures:
        raise RuntimeError("Aucune armature VRM trouvée")
    rig = armatures[0]
    bmap = _get_vrm_bone_map(rig)

    # 1. Affiner les proportions tête/corps (élancée façon ARIA-07)
    prop_info = _refine_head_proportion(rig, bmap, head_scale=args.head_scale)

    # 2. Appliquer matériaux & textures Neon Echo V2
    updated_mats = _apply_neon_echo_materials(tex_dir)

    # 3. Ajouter les accessoires 3D calibrés sur la tête affinée
    added_acc = _build_aria_accessories(rig, bmap)

    # 4. Métadonnées VRM 1.0
    ext = rig.data.vrm_addon_extension
    if ext.spec_version == "1.0":
        ext.vrm1.meta.vrm_name = "Lia Neon Echo"
        ext.vrm1.meta.version = "2.1"

    # 5. Exporter VRM 1.0 (en T-pose propre !)
    vrm_out = out_dir / "Lia_NeonEcho.vrm"
    bpy.ops.export_scene.vrm(filepath=str(vrm_out))

    # 6. Exporter GLB Godot
    glb_out = out_dir / "Lia_NeonEcho_godot.glb"
    bpy.ops.export_scene.gltf(filepath=str(glb_out), export_format="GLB", export_apply=False)

    # 7. Copier dans assets/avatars pour Avatar Studio CAS (.143:8090)
    avatar_copy = src.parent / "Lia_NeonEcho.vrm"
    shutil.copy2(vrm_out, avatar_copy)

    sheet_meta = None
    if args.render_sheet:
        sheet_meta = str(_render_4views_sheet(rig, bmap, out_dir, samples=args.samples))

    summary = {
        "ok": True,
        "vrm_path": str(vrm_out),
        "glb_path": str(glb_out),
        "avatar_studio_path": str(avatar_copy),
        "vrm_size_mb": round(vrm_out.stat().st_size / (1024 * 1024), 2),
        "proportions": prop_info,
        "updated_materials": updated_mats,
        "added_accessories": added_acc,
        "sheet_meta": sheet_meta,
    }
    print("LIA_NEON_ECHO_RESULT=" + json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
