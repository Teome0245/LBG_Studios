#!/usr/bin/env python3
"""
Générateur Blender 5.2 LTS pour la garde-robe modulaire V2 de Lia :
  - 6 accessoires techwear multi-pièces biseautés (GLB optimisables via gltfpack -noq)
  - Modèle Lia_Compagnon_v2.vrm (Compagnon.vrm + 6 sous-meshes Lia_Techwear_* riggés
    sans toucher aux shape keys faciales, expressions VRM ni SpringBones)
  - Planche preview visuelle (Face + 3/4) pour vérification immédiate.

Usage :
  blender --background --python tools/studio_content_engine/blender_build_lia_wardrobe_v2.py -- \
    --source packages/compagnon-desktop/overlay/vrm/Compagnon.vrm \
    --out-dir transfert_temp/lia_wardrobe_v2 \
    --build-accessories --build-vrm --render-preview
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import bmesh
import bpy
from mathutils import Matrix, Vector


def _clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for col in (
        bpy.data.meshes,
        bpy.data.armatures,
        bpy.data.materials,
        bpy.data.cameras,
        bpy.data.lights,
        bpy.data.curves,
    ):
        for item in list(col):
            if item.users == 0:
                col.remove(item)


def _make_pbr_mat(
    name: str,
    base_rgba: tuple[float, float, float, float],
    metallic: float = 0.0,
    roughness: float = 0.5,
    emissive_rgb: tuple[float, float, float] | None = None,
    emissive_strength: float = 0.0,
    alpha_mode: str = "OPAQUE",
) -> bpy.types.Material:
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = base_rgba
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
        if emissive_rgb is not None and emissive_strength > 0.0:
            bsdf.inputs["Emission Color"].default_value = (
                emissive_rgb[0],
                emissive_rgb[1],
                emissive_rgb[2],
                1.0,
            )
            bsdf.inputs["Emission Strength"].default_value = emissive_strength
    if alpha_mode == "BLEND":
        mat.blend_method = "BLEND" if hasattr(mat, "blend_method") else "OPAQUE"
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
        if bsdf is not None and "Alpha" in bsdf.inputs:
            bsdf.inputs["Alpha"].default_value = base_rgba[3]
    return mat


def _make_palette(prefix: str = "LiaTech") -> dict[str, bpy.types.Material]:
    return {
        "carbon": _make_pbr_mat(
            f"{prefix}_Carbon",
            (0.078, 0.090, 0.122, 1.0),
            metallic=0.32,
            roughness=0.44,
        ),
        "titanium": _make_pbr_mat(
            f"{prefix}_Titanium",
            (0.172, 0.200, 0.251, 1.0),
            metallic=0.82,
            roughness=0.28,
        ),
        "neon": _make_pbr_mat(
            f"{prefix}_CyanLED",
            (0.051, 0.902, 1.0, 1.0),
            metallic=0.10,
            roughness=0.18,
            emissive_rgb=(0.051, 0.902, 1.0),
            emissive_strength=3.2,
        ),
        "glass": _make_pbr_mat(
            f"{prefix}_HoloGlass",
            (0.18, 0.92, 1.0, 0.11),
            metallic=0.02,
            roughness=0.04,
            emissive_rgb=(0.04, 0.45, 0.65),
            emissive_strength=0.22,
            alpha_mode="BLEND",
        ),
    }


def _apply_bevel(obj: bpy.types.Object, width: float = 0.0025, segments: int = 2) -> None:
    if obj.type != "MESH":
        return
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(32.0)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)
    for p in obj.data.polygons:
        p.use_smooth = True


def _add_box(
    name: str,
    size: tuple[float, float, float],
    loc: tuple[float, float, float],
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    mat: bpy.types.Material | None = None,
    bevel: float = 0.002,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = size
    obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel > 0.0:
        _apply_bevel(obj, width=min(bevel, min(size) * 0.28), segments=2)
    else:
        for p in obj.data.polygons:
            p.use_smooth = True
    if mat is not None:
        obj.data.materials.append(mat)
    return obj


def _add_cyl(
    name: str,
    radius: float,
    depth: float,
    loc: tuple[float, float, float],
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    mat: bpy.types.Material | None = None,
    verts: int = 24,
    bevel: float = 0.0015,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=radius, depth=depth, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    if bevel > 0.0:
        _apply_bevel(obj, width=min(bevel, min(radius, depth) * 0.22), segments=2)
    else:
        for p in obj.data.polygons:
            p.use_smooth = True
    if mat is not None:
        obj.data.materials.append(mat)
    return obj


def _add_arc_band(
    name: str,
    radius: float,
    height: float,
    thickness: float,
    arc_deg: float,
    center: tuple[float, float, float],
    mat: bpy.types.Material,
    segs: int = 28,
    start_deg: float | None = None,
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    nose_lift: float = 0.0,
) -> bpy.types.Object:
    """Crée un bandeau cylindrique courbé orienté vers -Y (avant avatar Blender)."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    half_arc = math.radians(arc_deg * 0.5)
    a0 = math.radians(start_deg) if start_deg is not None else -half_arc
    a1 = a0 + math.radians(arc_deg)

    top_v: list[bmesh.types.BMVert] = []
    bot_v: list[bmesh.types.BMVert] = []
    for i in range(segs + 1):
        u = i / segs
        ang = a0 + (a1 - a0) * u
        t = -1.0 + 2.0 * u
        vx = radius * math.sin(ang)
        vy = -radius * math.cos(ang)
        taper = 1.0 - 0.16 * (t * t)
        lift = nose_lift * math.exp(-((t / 0.22) ** 2))
        top_v.append(bm.verts.new((vx, vy, height * 0.5 * taper)))
        bot_v.append(bm.verts.new((vx, vy, -height * 0.5 * taper + lift)))
    for i in range(segs):
        bm.faces.new((bot_v[i], bot_v[i + 1], top_v[i + 1], top_v[i]))
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = center
    obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    solid = obj.modifiers.new("Solid", "SOLIDIFY")
    solid.thickness = thickness
    solid.offset = 0.0
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=solid.name)
    for p in obj.data.polygons:
        p.use_smooth = True
    obj.data.materials.append(mat)
    return obj


def _add_rim_curve(
    pts: list[Vector],
    radius: float,
    mat: bpy.types.Material,
    name: str,
) -> bpy.types.Object:
    curve_data = bpy.data.curves.new(name, type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.bevel_depth = radius
    curve_data.bevel_resolution = 2
    spl = curve_data.splines.new("POLY")
    spl.points.add(len(pts) - 1)
    for i, pt in enumerate(pts):
        spl.points[i].co = (pt.x, pt.y, pt.z, 1.0)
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


def _join_and_normalize(objs: list[bpy.types.Object], name: str) -> bpy.types.Object:
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    joined = bpy.context.active_object
    joined.name = name
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return joined


def _build_cyber_visor(mats: dict[str, bpy.types.Material], radius: float = 0.088) -> bpy.types.Object:
    parts: list[bpy.types.Object] = []
    # Visière HUD courbée translucide (centrée autour de l'origine locale œil)
    glass = _add_arc_band(
        "Visor_Glass",
        radius=radius,
        height=0.036,
        thickness=0.0022,
        arc_deg=118.0,
        center=(0.0, 0.0, 0.0),
        mat=mats["glass"],
        segs=28,
        nose_lift=0.009,
    )
    parts.append(glass)
    # Monture supérieure carbone biseautée
    frame = _add_arc_band(
        "Visor_Frame",
        radius=radius + 0.0025,
        height=0.0095,
        thickness=0.008,
        arc_deg=124.0,
        center=(0.0, 0.001, 0.019),
        mat=mats["carbon"],
        segs=24,
    )
    parts.append(frame)
    # Liseré LED cyan inférieur + supérieur
    top_pts: list[Vector] = []
    bot_pts: list[Vector] = []
    for i in range(25):
        u = i / 24.0
        t = -1.0 + 2.0 * u
        ang = t * math.radians(59.0)
        vx = (radius + 0.002) * math.sin(ang)
        vy = -(radius + 0.002) * math.cos(ang)
        taper = 1.0 - 0.16 * (t * t)
        lift = 0.009 * math.exp(-((t / 0.22) ** 2))
        top_pts.append(Vector((vx, vy, 0.018 * taper)))
        bot_pts.append(Vector((vx, vy, -0.018 * taper + lift)))
    parts.append(_add_rim_curve(top_pts, 0.0014, mats["neon"], "Visor_LED_Top"))
    parts.append(_add_rim_curve(bot_pts, 0.0012, mats["neon"], "Visor_LED_Bot"))
    # Branches temporales & modules latéraux
    for s in (-1.0, 1.0):
        px = s * radius * math.sin(math.radians(60.0))
        py = -radius * math.cos(math.radians(60.0))
        parts.append(
            _add_box(f"Visor_Temple_{s}", (0.009, 0.095, 0.013), (px, py + 0.048, 0.007), mat=mats["carbon"], bevel=0.002)
        )
        parts.append(
            _add_cyl(f"Visor_Pod_{s}", 0.010, 0.014, (px + s * 0.004, py + 0.092, 0.006), (0.0, 90.0, 0.0), mats["titanium"], verts=16)
        )
        parts.append(
            _add_cyl(f"Visor_PodLED_{s}", 0.0045, 0.016, (px + s * 0.004, py + 0.092, 0.006), (0.0, 90.0, 0.0), mats["neon"], verts=14, bevel=0.0)
        )
    return _join_and_normalize(parts, "Lia_Techwear_Visor")


def _build_tech_collar(mats: dict[str, bpy.types.Material], radius: float = 0.068) -> bpy.types.Object:
    parts: list[bpy.types.Object] = []
    # Col haut asymétrique ouvert devant (arc 275° centré vers l'arrière)
    collar = _add_arc_band(
        "Collar_Shell",
        radius=radius,
        height=0.056,
        thickness=0.010,
        arc_deg=275.0,
        start_deg=42.5,
        center=(0.0, 0.0, 0.014),
        mat=mats["carbon"],
        segs=30,
    )
    parts.append(collar)
    # Anneau LED cyan sur la bordure supérieure
    led = _add_arc_band(
        "Collar_LED",
        radius=radius + 0.0045,
        height=0.0055,
        thickness=0.0035,
        arc_deg=270.0,
        start_deg=45.0,
        center=(0.0, 0.0, 0.041),
        mat=mats["neon"],
        segs=28,
    )
    parts.append(led)
    # Charnières avant titane (laissent voir la peau cyan au centre)
    for s in (-1.0, 1.0):
        ang = s * math.radians(42.5)
        cx = (radius + 0.002) * math.sin(ang)
        cy = -(radius + 0.002) * math.cos(ang)
        parts.append(
            _add_box(f"Collar_Clasp_{s}", (0.014, 0.018, 0.028), (cx, cy, 0.016), (0.0, 0.0, -s * 35.0), mats["titanium"], bevel=0.002)
        )
        parts.append(
            _add_box(f"Collar_ClaspLED_{s}", (0.005, 0.006, 0.020), (cx + s * 0.003, cy - 0.007, 0.016), (0.0, 0.0, -s * 35.0), mats["neon"], bevel=0.0)
        )
    return _join_and_normalize(parts, "Lia_Techwear_Collar")


def _build_shoulder_rig(mats: dict[str, bpy.types.Material], span_x: float = 0.138) -> bpy.types.Object:
    parts: list[bpy.types.Object] = []
    # Épaulettes biseautées + harnais dorsal ouvert (préserve la visibilité complète du buste cyan)
    for s in (-1.0, 1.0):
        parts.append(
            _add_box(
                f"Rig_Pauldron_{s}",
                (0.072, 0.092, 0.018),
                (s * span_x, 0.0, 0.116),
                (0.0, -s * 20.0, 0.0),
                mats["carbon"],
                bevel=0.004,
            )
        )
        parts.append(
            _add_box(
                f"Rig_PauldronTrim_{s}",
                (0.058, 0.008, 0.007),
                (s * (span_x + 0.005), -0.044, 0.114),
                (0.0, -s * 20.0, 0.0),
                mats["neon"],
                bevel=0.001,
            )
        )
        parts.append(
            _add_box(
                f"Rig_TopStrap_{s}",
                (0.018, 0.088, 0.010),
                (s * (span_x * 0.68), 0.008, 0.116),
                (0.0, -s * 18.0, 0.0),
                mats["carbon"],
                bevel=0.002,
            )
        )
        parts.append(
            _add_box(
                f"Rig_BackStrap_{s}",
                (0.020, 0.012, 0.145),
                (s * (span_x * 0.50), 0.072, 0.036),
                (-10.0, -s * 10.0, 0.0),
                mats["carbon"],
                bevel=0.002,
            )
        )
    # Module dorsal cybernétique + colonne vertébrale LED cyan
    parts.append(
        _add_box("Rig_Core", (0.084, 0.030, 0.152), (0.0, 0.082, 0.042), mat=mats["carbon"], bevel=0.005)
    )
    parts.append(
        _add_box("Rig_CoreFrame", (0.048, 0.010, 0.118), (0.0, 0.098, 0.042), mat=mats["titanium"], bevel=0.002)
    )
    parts.append(
        _add_box("Rig_CoreLED", (0.014, 0.008, 0.100), (0.0, 0.104, 0.042), mat=mats["neon"], bevel=0.001)
    )
    for z_off in (-0.028, 0.028):
        parts.append(
            _add_cyl(f"Rig_Vent_{z_off}", 0.011, 0.012, (0.028, 0.096, 0.042 + z_off), (90.0, 0.0, 0.0), mats["titanium"], verts=16)
        )
    return _join_and_normalize(parts, "Lia_Techwear_ShoulderRig")


def _build_holo_wrist(mats: dict[str, bpy.types.Material]) -> bpy.types.Object:
    parts: list[bpy.types.Object] = []
    # Bracelet / manchette carbone ergonomique
    parts.append(_add_cyl("Wrist_Cuff", 0.037, 0.058, (0.0, 0.0, 0.0), mat=mats["carbon"], verts=24, bevel=0.003))
    parts.append(_add_cyl("Wrist_TrimTop", 0.039, 0.006, (0.0, 0.0, 0.025), mat=mats["titanium"], verts=24, bevel=0.001))
    parts.append(_add_cyl("Wrist_TrimBot", 0.039, 0.006, (0.0, 0.0, -0.025), mat=mats["titanium"], verts=24, bevel=0.001))
    # Écran holo cyan flottant incliné
    parts.append(_add_box("Wrist_Base", (0.044, 0.010, 0.028), (0.0, -0.040, 0.0), mat=mats["titanium"], bevel=0.002))
    parts.append(_add_box("Wrist_HoloFrame", (0.072, 0.004, 0.044), (0.0, -0.058, 0.012), (24.0, 0.0, 0.0), mats["neon"], bevel=0.001))
    parts.append(_add_box("Wrist_HoloGlass", (0.066, 0.002, 0.038), (0.0, -0.060, 0.012), (24.0, 0.0, 0.0), mats["glass"], bevel=0.0))
    return _join_and_normalize(parts, "Lia_Techwear_HoloWrist")


def _build_utility_belt(mats: dict[str, bpy.types.Material], rx: float = 0.126, ry: float = 0.088) -> bpy.types.Object:
    parts: list[bpy.types.Object] = []
    # Anneau ceinture ovalisé (épouse finement les hanches)
    belt = _add_cyl("Belt_Band", 1.0, 0.034, (0.0, 0.0, 0.0), mat=mats["carbon"], verts=32, bevel=0.003)
    belt.scale = (rx, ry, 1.0)
    bpy.ops.object.select_all(action="DESELECT")
    belt.select_set(True)
    bpy.context.view_layer.objects.active = belt
    bpy.ops.object.transform_apply(scale=True)
    parts.append(belt)
    # Boucle avant titane + LED cyan
    parts.append(_add_box("Belt_Buckle", (0.056, 0.016, 0.040), (0.0, -(ry + 0.003), 0.0), mat=mats["titanium"], bevel=0.0025))
    parts.append(_add_box("Belt_BuckleLED", (0.036, 0.006, 0.012), (0.0, -(ry + 0.011), 0.0), mat=mats["neon"], bevel=0.001))
    # Poches techwear latérales fines + attaches titane
    for s in (-1.0, 1.0):
        parts.append(
            _add_box(f"Belt_Pouch_{s}", (0.022, 0.056, 0.050), (s * (rx + 0.006), 0.006, -0.008), (0.0, s * 10.0, 0.0), mats["carbon"], bevel=0.003)
        )
        parts.append(
            _add_box(f"Belt_PouchLED_{s}", (0.006, 0.036, 0.005), (s * (rx + 0.017), 0.006, 0.008), mat=mats["neon"], bevel=0.0)
        )
        parts.append(
            _add_box(f"Belt_Clasp_{s}", (0.018, 0.018, 0.038), (s * (rx * 0.65), -(ry * 0.80), 0.0), (0.0, 0.0, -s * 34.0), mats["titanium"], bevel=0.002)
        )
    return _join_and_normalize(parts, "Lia_Techwear_Belt")


def _build_studio_headset(mats: dict[str, bpy.types.Material], ear_x: float = 0.098) -> bpy.types.Object:
    parts: list[bpy.types.Object] = []
    # Arceau fin studio élargi pour contourner la coupe carré
    arc_x = ear_x * 1.18
    arc_z = ear_x * 1.38
    band_pts: list[Vector] = []
    for i in range(25):
        ang = math.radians(-92.0 + 184.0 * (i / 24.0))
        band_pts.append(Vector((arc_x * math.sin(ang), 0.0, 0.01 + arc_z * math.cos(ang))))
    parts.append(_add_rim_curve(band_pts, 0.0055, mats["carbon"], "Headset_Band"))
    # Écouteurs chanfreinés + anneaux LED cyan
    for s in (-1.0, 1.0):
        parts.append(
            _add_cyl(f"Headset_Cup_{s}", 0.028, 0.020, (s * (arc_x + 0.002), 0.0, 0.002), (0.0, 90.0, 0.0), mats["carbon"], verts=24, bevel=0.003)
        )
        parts.append(
            _add_cyl(f"Headset_Rim_{s}", 0.029, 0.005, (s * (arc_x + 0.010), 0.0, 0.002), (0.0, 90.0, 0.0), mats["titanium"], verts=24, bevel=0.001)
        )
        parts.append(
            _add_cyl(f"Headset_LED_{s}", 0.017, 0.004, (s * (arc_x + 0.013), 0.0, 0.002), (0.0, 90.0, 0.0), mats["neon"], verts=20, bevel=0.0)
        )
    # Perche micro + capsule LED cyan
    boom_pts = [
        Vector((-(arc_x + 0.006), -0.012, -0.010)),
        Vector((-(arc_x * 0.90), -0.072, -0.032)),
        Vector((-0.038, -0.112, -0.044)),
    ]
    parts.append(_add_rim_curve(boom_pts, 0.0028, mats["titanium"], "Headset_Boom"))
    parts.append(_add_box("Headset_MicTip", (0.014, 0.014, 0.010), (-0.036, -0.114, -0.044), mat=mats["neon"], bevel=0.002))
    return _join_and_normalize(parts, "Lia_Techwear_Headset")


def _export_single_glb(obj: bpy.types.Object, out_path: Path) -> dict[str, Any]:
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
    )
    tris = sum(max(0, len(p.vertices) - 2) for p in obj.data.polygons)
    return {"file": out_path.name, "bytes": out_path.stat().st_size, "triangles": tris}


def _get_vrm_bone_map(rig: bpy.types.Object) -> dict[str, str]:
    bmap: dict[str, str] = {}
    ext = getattr(rig.data, "vrm_addon_extension", None)
    if ext is None:
        return bmap
    if ext.spec_version == "1.0":
        hb = ext.vrm1.humanoid.human_bones
        for key in dir(hb):
            if key.startswith("_"):
                continue
            item = getattr(hb, key, None)
            node = getattr(item, "node", None)
            if node and getattr(node, "bone_name", ""):
                bmap[key] = node.bone_name
    else:
        for hb in ext.vrm0.humanoid.human_bones:
            if hb.bone and hb.node and hb.node.bone_name:
                bmap[hb.bone] = hb.node.bone_name
    return bmap


def _bone_world_head(rig: bpy.types.Object, bn: str) -> Vector:
    return rig.matrix_world @ rig.data.bones[bn].head_local


def _bone_world_mid(rig: bpy.types.Object, bn: str) -> Vector:
    b = rig.data.bones[bn]
    return rig.matrix_world @ ((b.head_local + b.tail_local) * 0.5)


def _measure_landmarks(rig: bpy.types.Object, bmap: dict[str, str]) -> dict[str, float]:
    face_obj = next((o for o in bpy.data.objects if o.type == "MESH" and "face" in o.name.lower()), None)
    if not face_obj:
        return {"eye_z": 1.38, "face_front_y": -0.09, "ear_x": 0.088, "ear_y": -0.01}
    mw = face_obj.matrix_world
    eye_zs: list[float] = []
    iris_idx = {i for i, m in enumerate(face_obj.data.materials) if m and "iris" in m.name.lower()}
    if iris_idx:
        for p in face_obj.data.polygons:
            if p.material_index in iris_idx:
                eye_zs.append((mw @ p.center).z)
    all_ys = [(mw @ v.co).y for v in face_obj.data.vertices]
    face_front_y = min(all_ys) if all_ys else -0.09
    eye_z = (sum(eye_zs) / len(eye_zs)) if eye_zs else 1.38
    ear_xs = [
        abs((mw @ v.co).x)
        for v in face_obj.data.vertices
        if abs((mw @ v.co).z - (eye_z - 0.008)) < 0.025 and (mw @ v.co).y > face_front_y + 0.03
    ]
    ear_x = max(ear_xs) if ear_xs else 0.086
    return {
        "eye_z": float(eye_z),
        "face_front_y": float(face_front_y),
        "ear_x": float(ear_x),
        "ear_y": float(face_front_y + 0.072),
    }


def _attach_mesh_to_bone(mesh_obj: bpy.types.Object, rig: bpy.types.Object, bone_name: str) -> None:
    mesh_obj.parent = rig
    vg = mesh_obj.vertex_groups.get(bone_name) or mesh_obj.vertex_groups.new(name=bone_name)
    vg.add([v.index for v in mesh_obj.data.vertices], 1.0, "REPLACE")
    mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
    mod.object = rig


def _render_preview(rig: bpy.types.Object, bmap: dict[str, str], out_dir: Path) -> str:
    # Relâcher les bras pour un cadrage propre sans affecter l'export VRM (déjà fait avant)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="POSE")
    for key, ang_deg in (("leftUpperArm", -70.0), ("rightUpperArm", 70.0)):
        bn = bmap.get(key)
        if bn and bn in rig.pose.bones:
            pb = rig.pose.bones[bn]
            bone_mat_w = rig.matrix_world @ pb.bone.matrix_local
            rot_w = Matrix.Rotation(math.radians(ang_deg), 4, "Y")
            rot_l = bone_mat_w.to_3x3().inverted() @ rot_w.to_3x3() @ bone_mat_w.to_3x3()
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = rot_l.to_quaternion()
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()

    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 16
    sc.cycles.max_bounces = 4
    sc.cycles.use_denoising = False
    sc.render.resolution_x = 512
    sc.render.resolution_y = 768
    sc.render.image_settings.file_format = "PNG"

    world = sc.world or bpy.data.worlds.new("WardrobePreviewWorld")
    sc.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.04, 0.05, 0.08, 1.0)
        bg.inputs[1].default_value = 1.0

    for nm, loc, energy, col in [
        ("Key", (1.2, -2.2, 2.0), 180.0, (1.0, 0.98, 1.0)),
        ("Fill", (-1.8, -1.5, 1.4), 100.0, (0.65, 0.92, 1.0)),
        ("Rim", (0.0, 2.0, 2.1), 160.0, (0.30, 0.90, 1.0)),
    ]:
        ld = bpy.data.lights.new(nm, type="AREA")
        ld.energy = energy
        ld.color = col
        ld.size = 1.5
        lo = bpy.data.objects.new(nm, ld)
        bpy.context.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector((0.0, 0.0, 1.05)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

    cam_d = bpy.data.cameras.new("PrevCam")
    cam_o = bpy.data.objects.new("PrevCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    sc.camera = cam_o

    def _shoot(loc: tuple[float, float, float], tgt: tuple[float, float, float], fp: Path) -> None:
        cam_d.lens = 52.0
        cam_o.location = loc
        cam_o.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)

    p_front = out_dir / "preview_face.png"
    p_qtr = out_dir / "preview_34.png"
    _shoot((0.0, -2.05, 1.18), (0.0, 0.0, 1.08), p_front)
    _shoot((-1.25, -1.65, 1.24), (0.0, 0.0, 1.08), p_qtr)
    return str(p_front)


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--build-accessories", action="store_true")
    ap.add_argument("--build-vrm", action="store_true")
    ap.add_argument("--render-preview", action="store_true")
    args = ap.parse_args(argv)

    src = Path(args.source).resolve()
    out_dir = Path(args.out_dir).resolve()
    acc_dir = out_dir / "accessories"
    acc_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {"ok": True, "accessories": [], "vrm": None, "preview": None}

    if args.build_accessories:
        builders = [
            ("cyber_visor_v2.glb", _build_cyber_visor),
            ("tech_collar.glb", _build_tech_collar),
            ("shoulder_rig.glb", _build_shoulder_rig),
            ("holo_wrist.glb", _build_holo_wrist),
            ("utility_belt.glb", _build_utility_belt),
            ("studio_headset.glb", _build_studio_headset),
        ]
        for fname, fn in builders:
            _clear_scene()
            mats = _make_palette("AccPBR")
            obj = fn(mats)
            info = _export_single_glb(obj, acc_dir / fname)
            summary["accessories"].append(info)

    if args.build_vrm or args.render_preview:
        _clear_scene()
        bpy.ops.import_scene.vrm(filepath=str(src))
        armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
        if not armatures:
            raise RuntimeError("Aucune armature trouvée dans " + str(src))
        rig = armatures[0]
        bmap = _get_vrm_bone_map(rig)
        lm = _measure_landmarks(rig, bmap)
        mats = _make_palette("LiaV2")

        attached: list[str] = []
        head_bn = bmap.get("head", "")
        neck_bn = bmap.get("neck", "")
        chest_bn = bmap.get("chest", "") or bmap.get("upperChest", "") or bmap.get("upper_chest", "") or bmap.get("spine", "")
        lhand_bn = bmap.get("leftHand", "") or bmap.get("left_hand", "")
        hips_bn = bmap.get("hips", "")

        if head_bn:
            vis = _build_cyber_visor(mats, radius=max(0.080, lm["ear_x"] * 1.04))
            vis.location = (0.0, lm["ear_y"], lm["eye_z"])
            bpy.ops.object.select_all(action="DESELECT")
            vis.select_set(True)
            bpy.context.view_layer.objects.active = vis
            bpy.ops.object.transform_apply(location=True)
            _attach_mesh_to_bone(vis, rig, head_bn)
            attached.append(vis.name)

            hs = _build_studio_headset(mats, ear_x=max(0.086, lm["ear_x"] * 1.04))
            hs.location = (0.0, lm["ear_y"], lm["eye_z"] + 0.008)
            bpy.ops.object.select_all(action="DESELECT")
            hs.select_set(True)
            bpy.context.view_layer.objects.active = hs
            bpy.ops.object.transform_apply(location=True)
            _attach_mesh_to_bone(hs, rig, head_bn)
            attached.append(hs.name)

        if neck_bn:
            col = _build_tech_collar(mats, radius=0.068)
            np_pos = _bone_world_head(rig, neck_bn)
            col.location = (np_pos.x, np_pos.y + 0.004, np_pos.z + 0.006)
            bpy.ops.object.select_all(action="DESELECT")
            col.select_set(True)
            bpy.context.view_layer.objects.active = col
            bpy.ops.object.transform_apply(location=True)
            _attach_mesh_to_bone(col, rig, neck_bn)
            attached.append(col.name)

        if chest_bn:
            sh = _build_shoulder_rig(mats, span_x=0.138)
            cp = _bone_world_mid(rig, chest_bn)
            sh.location = (cp.x, cp.y, cp.z + 0.024)
            bpy.ops.object.select_all(action="DESELECT")
            sh.select_set(True)
            bpy.context.view_layer.objects.active = sh
            bpy.ops.object.transform_apply(location=True)
            _attach_mesh_to_bone(sh, rig, chest_bn)
            attached.append(sh.name)

        if lhand_bn:
            hw = _build_holo_wrist(mats)
            hp = _bone_world_head(rig, lhand_bn)
            hw.location = (hp.x, hp.y, hp.z)
            hw.rotation_euler = (0.0, math.radians(90.0), 0.0)
            bpy.ops.object.select_all(action="DESELECT")
            hw.select_set(True)
            bpy.context.view_layer.objects.active = hw
            bpy.ops.object.transform_apply(location=True, rotation=True)
            _attach_mesh_to_bone(hw, rig, lhand_bn)
            attached.append(hw.name)

        if hips_bn:
            bt = _build_utility_belt(mats, rx=0.126, ry=0.088)
            hip_p = _bone_world_head(rig, hips_bn)
            bt.location = (hip_p.x, hip_p.y, hip_p.z + 0.028)
            bpy.ops.object.select_all(action="DESELECT")
            bt.select_set(True)
            bpy.context.view_layer.objects.active = bt
            bpy.ops.object.transform_apply(location=True)
            _attach_mesh_to_bone(bt, rig, hips_bn)
            attached.append(bt.name)

        ext = rig.data.vrm_addon_extension
        if ext.spec_version == "1.0":
            ext.vrm1.meta.vrm_name = "Lia Compagnon v2"
            ext.vrm1.meta.version = "2.0"
        else:
            ext.vrm0.meta.title = "Lia Compagnon v2"
            ext.vrm0.meta.version = "2.0"

        if args.build_vrm:
            vrm_out = out_dir / "Lia_Compagnon_v2.vrm"
            bpy.ops.export_scene.vrm(filepath=str(vrm_out))
            summary["vrm"] = {
                "path": str(vrm_out),
                "spec_version": ext.spec_version,
                "size_mb": round(vrm_out.stat().st_size / (1024 * 1024), 2),
                "attached_meshes": attached,
            }

        if args.render_preview:
            summary["preview"] = _render_preview(rig, bmap, out_dir)

    print("LIA_WARDROBE_V2_RESULT=" + json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
