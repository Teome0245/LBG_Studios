#!/usr/bin/env python3
"""blender_render_cinema_keyframes.py — Keyframes 9:16 (1080×1920) hors T-pose pour Wan 2.2 A14B.

Rend 3 cadrages cinématiques propres (Cycles CPU + denoising OIDN si dispo) depuis n'importe quel `.vrm` :
- kf01_natural_fullbody.png   : plein pied naturel (bras descendus, léger contrapposto)
- kf02_portrait_cinema.png    : portrait poitrine 85 mm (buste léger 3/4, regard caméra)
- kf03_threequarter_hero.png  : plan américain 3/4 héroïque 55 mm (main vers hanche, rim néon)

Utilise un alignement de bones en **espace monde** (quaternion entre le vecteur actuel `tail-head`
et la direction cible souhaitée) pour fonctionner proprement quel que soit le bone roll du VRM.

Usage :
    blender -b --python tools/studio_content_engine/blender_render_cinema_keyframes.py -- \
        --vrm tools/studio_content_engine/output/vrm_factory/Insp_Androide_Ceramique/Insp_Androide_Ceramique.vrm \
        --out-dir tools/studio_content_engine/output/cinema_keyframes/Insp_Androide_Ceramique
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Quaternion, Vector

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VRM = (
    REPO_ROOT
    / "tools"
    / "studio_content_engine"
    / "output"
    / "vrm_factory"
    / "Insp_Androide_Ceramique"
    / "Insp_Androide_Ceramique.vrm"
)
DEFAULT_OUT_DIR = REPO_ROOT / "tools" / "studio_content_engine" / "output" / "cinema_keyframes" / "Insp_Androide_Ceramique"

BONE_ALIASES: dict[str, list[str]] = {
    "hips": ["J_Bip_C_Hips", "Hips", "hips"],
    "spine": ["J_Bip_C_Spine", "Spine", "spine"],
    "chest": ["J_Bip_C_Chest", "Chest", "chest"],
    "upperChest": ["J_Bip_C_UpperChest", "UpperChest"],
    "neck": ["J_Bip_C_Neck", "Neck", "neck"],
    "head": ["J_Bip_C_Head", "Head", "head"],
    "leftEye": ["J_Adj_L_FaceEye", "LeftEye", "eye.L"],
    "rightEye": ["J_Adj_R_FaceEye", "RightEye", "eye.R"],
    "leftShoulder": ["J_Bip_L_Shoulder", "LeftShoulder", "shoulder.L"],
    "rightShoulder": ["J_Bip_R_Shoulder", "RightShoulder", "shoulder.R"],
    "leftUpperArm": ["J_Bip_L_UpperArm", "LeftUpperArm", "upper_arm.L"],
    "rightUpperArm": ["J_Bip_R_UpperArm", "RightUpperArm", "upper_arm.R"],
    "leftLowerArm": ["J_Bip_L_LowerArm", "LeftLowerArm", "forearm.L"],
    "rightLowerArm": ["J_Bip_R_LowerArm", "RightLowerArm", "forearm.R"],
    "leftHand": ["J_Bip_L_Hand", "LeftHand", "hand.L"],
    "rightHand": ["J_Bip_R_Hand", "RightHand", "hand.R"],
    "leftUpperLeg": ["J_Bip_L_UpperLeg", "LeftUpperLeg", "thigh.L"],
    "rightUpperLeg": ["J_Bip_R_UpperLeg", "RightUpperLeg", "thigh.R"],
    "leftLowerLeg": ["J_Bip_L_LowerLeg", "LeftLowerLeg", "shin.L"],
    "rightLowerLeg": ["J_Bip_R_LowerLeg", "RightLowerLeg", "shin.R"],
}


def _parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    parser = argparse.ArgumentParser(description="Render 3 cinema 9:16 keyframes from a VRM")
    parser.add_argument("--vrm", type=Path, default=DEFAULT_VRM)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--samples", type=int, default=32)
    parser.add_argument("--res-x", type=int, default=1080)
    parser.add_argument("--res-y", type=int, default=1920)
    return parser.parse_args(argv)


def _find_rig() -> bpy.types.Object:
    for obj in bpy.data.objects:
        if obj.type == "ARMATURE":
            return obj
    raise RuntimeError("Aucune armature trouvée après import du VRM/GLB.")


def _build_bone_map(rig: bpy.types.Object) -> dict[str, str]:
    existing = {b.name for b in rig.data.bones}
    bmap: dict[str, str] = {}
    for key, candidates in BONE_ALIASES.items():
        for cand in candidates:
            if cand in existing:
                bmap[key] = cand
                break
    return bmap


def _orient_rig_facing_minus_y(rig: bpy.types.Object, bmap: dict[str, str]) -> float:
    """Oriente le personnage pour regarder vers -Y (caméra à -Y regardant +Y).

    En espace monde Blender, un personnage regardant -Y a son côté gauche à +X et droit à -X.
    """
    bpy.context.view_layer.update()
    yaw = 0.0
    for lk, rk in (("leftEye", "rightEye"), ("leftUpperArm", "rightUpperArm"), ("leftShoulder", "rightShoulder")):
        lb, rb = bmap.get(lk), bmap.get(rk)
        if lb and rb and lb in rig.data.bones and rb in rig.data.bones:
            lx = (rig.matrix_world @ rig.data.bones[lb].head_local).x
            rx = (rig.matrix_world @ rig.data.bones[rb].head_local).x
            if abs(lx - rx) > 1e-4:
                yaw = 0.0 if lx > rx else math.pi
                break
    rig.rotation_mode = "XYZ"
    rig.rotation_euler = (0.0, 0.0, yaw)
    bpy.context.view_layer.update()
    return yaw


def _reset_pose(rig: bpy.types.Object) -> None:
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="POSE")
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
        pb.location = Vector((0.0, 0.0, 0.0))
    bpy.context.view_layer.update()


def _aim_bone_world(rig: bpy.types.Object, bone_name: str, child_bone_name: str | None, target_dir_world: Vector) -> None:
    """Aligne la direction réelle du membre (head -> child.head) vers target_dir_world en espace monde."""
    pb = rig.pose.bones.get(bone_name)
    if not pb:
        return
    bpy.context.view_layer.update()
    arm_mat = rig.matrix_world.to_3x3()
    arm_inv = arm_mat.inverted()

    pb_child = rig.pose.bones.get(child_bone_name) if child_bone_name else None
    if pb_child is not None:
        cur_vec_arm = pb_child.head - pb.head
    else:
        cur_vec_arm = pb.tail - pb.head
    if cur_vec_arm.length < 1e-6:
        return
    cur_dir_world = (arm_mat @ cur_vec_arm).normalized()
    tgt_dir = target_dir_world.normalized()

    delta_world = cur_dir_world.rotation_difference(tgt_dir)
    cur_rot_world = (arm_mat @ pb.matrix.to_3x3()).to_quaternion()
    new_rot_world = delta_world @ cur_rot_world
    new_rot_arm = arm_inv @ new_rot_world.to_matrix()

    new_mat = new_rot_arm.to_4x4()
    new_mat.translation = pb.matrix.translation
    pb.matrix = new_mat
    bpy.context.view_layer.update()


def _rotate_bone_world_axis(rig: bpy.types.Object, bone_name: str, axis_world: Vector, angle_deg: float) -> None:
    """Applique une rotation incrémentale autour d'un axe monde (ex: yaw Z, tilt Y, pitch X)."""
    pb = rig.pose.bones.get(bone_name)
    if not pb or abs(angle_deg) < 1e-4:
        return
    bpy.context.view_layer.update()
    arm_mat = rig.matrix_world.to_3x3()
    arm_inv = arm_mat.inverted()

    rot_delta = Quaternion(axis_world.normalized(), math.radians(angle_deg))
    cur_rot_world = (arm_mat @ pb.matrix.to_3x3()).to_quaternion()
    new_rot_world = rot_delta @ cur_rot_world
    new_rot_arm = arm_inv @ new_rot_world.to_matrix()

    new_mat = new_rot_arm.to_4x4()
    new_mat.translation = pb.matrix.translation
    pb.matrix = new_mat
    bpy.context.view_layer.update()


def _bone_world_head(rig: bpy.types.Object, bmap: dict[str, str], key: str, fallback: Vector) -> Vector:
    bn = bmap.get(key)
    if bn and bn in rig.pose.bones:
        return rig.matrix_world @ rig.pose.bones[bn].head
    return fallback


def _measure_mesh_bounds() -> tuple[float, float, float]:
    """Retourne (min_z, max_z, max_half_width) sur les meshes visibles."""
    min_z, max_z, max_hw = 1e9, -1e9, 0.25
    for obj in bpy.data.objects:
        if obj.type != "MESH" or obj.name.startswith("Studio_") or obj.name.lower() == "icosphere":
            continue
        for c in obj.bound_box:
            wc = obj.matrix_world @ Vector(c)
            min_z = min(min_z, wc.z)
            max_z = max(max_z, wc.z)
            max_hw = max(max_hw, abs(wc.x))
    if min_z > max_z:
        return 0.0, 1.60, 0.35
    return min_z, max_z, max_hw


def _make_mat(
    name: str,
    rgba: tuple[float, float, float, float],
    roughness: float = 0.35,
    metallic: float = 0.2,
    emissive_rgba: tuple[float, float, float, float] | None = None,
    emissive_strength: float = 0.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
        if emissive_rgba and emissive_strength > 0:
            bsdf.inputs["Emission Color"].default_value = emissive_rgba
            bsdf.inputs["Emission Strength"].default_value = emissive_strength
    return mat


def _build_studio_backdrop() -> list[bpy.types.Object]:
    created: list[bpy.types.Object] = []

    # Sol sombre réfléchissant
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=3.5, depth=0.04, location=(0.0, 0.0, -0.02))
    floor = bpy.context.active_object
    floor.name = "Studio_Floor"
    floor.data.materials.append(_make_mat("Studio_Floor_Mat", (0.015, 0.022, 0.04, 1.0), roughness=0.22, metallic=0.55))
    created.append(floor)

    # Socle discret + anneau cyan subtil
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=0.62, depth=0.018, location=(0.0, 0.0, 0.005))
    plinth = bpy.context.active_object
    plinth.name = "Studio_Plinth"
    plinth.data.materials.append(_make_mat("Studio_Plinth_Mat", (0.025, 0.032, 0.055, 1.0), roughness=0.28, metallic=0.65))
    created.append(plinth)

    bpy.ops.mesh.primitive_torus_add(
        major_radius=0.56, minor_radius=0.006, major_segments=64, minor_segments=12, location=(0.0, 0.0, 0.016)
    )
    ring = bpy.context.active_object
    ring.name = "Studio_Ring"
    ring.data.materials.append(
        _make_mat(
            "Studio_Ring_Mat",
            (0.0, 0.85, 1.0, 1.0),
            roughness=0.1,
            metallic=0.1,
            emissive_rgba=(0.0, 0.82, 1.0, 1.0),
            emissive_strength=2.8,
        )
    )
    created.append(ring)

    # Cyclorama / toile de fond courbée sombre (évite un noir plat)
    bpy.ops.mesh.primitive_plane_add(size=10.0, location=(0.0, 2.8, 2.2), rotation=(math.radians(90), 0.0, 0.0))
    bg_plane = bpy.context.active_object
    bg_plane.name = "Studio_Backdrop"
    bg_mat = bpy.data.materials.new("Studio_Backdrop_Mat")
    bg_mat.use_nodes = True
    nt = bg_mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.85
    bsdf.inputs["Metallic"].default_value = 0.0
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.05
    ramp.color_ramp.elements[0].color = (0.012, 0.018, 0.036, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.055, 0.088, 0.145, 1.0)
    nt.links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Y"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    bg_plane.data.materials.append(bg_mat)
    created.append(bg_plane)

    # World sombre doux
    sc = bpy.context.scene
    w = sc.world or bpy.data.worlds.new("CinemaWorld")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.018, 0.025, 0.048, 1.0)
        bg.inputs[1].default_value = 0.55

    return created


def _setup_lights(target_z: float, rim_accent: tuple[float, float, float] = (0.0, 0.85, 1.0), rim_boost: float = 1.0) -> list[bpy.types.Object]:
    created: list[bpy.types.Object] = []
    # 3-point + kicker ambre subtil pour relief cinéma
    specs = [
        ("Studio_Key", (1.35, -2.35, target_z + 0.85), 180.0, (1.0, 0.94, 0.88), 1.35),
        ("Studio_Fill", (-1.85, -1.95, target_z + 0.35), 75.0, (0.68, 0.82, 1.0), 1.8),
        ("Studio_RimCyan", (1.05, 1.75, target_z + 0.70), 210.0 * rim_boost, rim_accent, 0.95),
        ("Studio_RimAmber", (-1.15, 1.65, target_z + 0.50), 140.0 * rim_boost, (1.0, 0.62, 0.28), 1.0),
        ("Studio_BgGlow", (0.0, 2.25, target_z + 0.35), 90.0, (0.12, 0.45, 0.85), 2.2),
    ]
    look_target = Vector((0.0, 0.0, target_z))
    for nm, loc, energy, col, size in specs:
        ld = bpy.data.lights.new(nm, type="AREA")
        ld.energy = energy
        ld.color = col
        ld.size = size
        lo = bpy.data.objects.new(nm, ld)
        bpy.context.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (look_target - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        created.append(lo)
    return created


def _make_camera(name: str, loc: tuple[float, float, float], target: tuple[float, float, float], lens: float) -> bpy.types.Object:
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    co = bpy.data.objects.new(name, cd)
    bpy.context.collection.objects.link(co)
    co.location = loc
    co.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return co


def _apply_pose_fullbody(rig: bpy.types.Object, bmap: dict[str, str]) -> None:
    """Pose plein pied naturelle : bras abaissés le long du corps, coudes souples, léger contrapposto."""
    _reset_pose(rig)
    if "hips" in bmap:
        _rotate_bone_world_axis(rig, bmap["hips"], Vector((0, 0, 1)), 6.0)
        _rotate_bone_world_axis(rig, bmap["hips"], Vector((0, 1, 0)), 2.0)
    if "spine" in bmap:
        _rotate_bone_world_axis(rig, bmap["spine"], Vector((0, 0, 1)), -3.0)
    if "upperChest" in bmap:
        _rotate_bone_world_axis(rig, bmap["upperChest"], Vector((1, 0, 0)), -2.0)
    if "head" in bmap:
        _rotate_bone_world_axis(rig, bmap["head"], Vector((0, 0, 1)), -3.0)
        _rotate_bone_world_axis(rig, bmap["head"], Vector((0, 1, 0)), 3.0)

    # Bras abaissés naturellement (~16° écartés du corps, léger angle avant)
    # Rappel: côté gauche = +X, côté droit = -X, face = -Y, bas = -Z
    if "leftUpperArm" in bmap and "leftLowerArm" in bmap:
        _aim_bone_world(rig, bmap["leftUpperArm"], bmap["leftLowerArm"], Vector((0.28, -0.05, -0.96)))
    if "rightUpperArm" in bmap and "rightLowerArm" in bmap:
        _aim_bone_world(rig, bmap["rightUpperArm"], bmap["rightLowerArm"], Vector((-0.28, -0.05, -0.96)))
    if "leftLowerArm" in bmap and "leftHand" in bmap:
        _aim_bone_world(rig, bmap["leftLowerArm"], bmap["leftHand"], Vector((0.22, -0.28, -0.93)))
    if "rightLowerArm" in bmap and "rightHand" in bmap:
        _aim_bone_world(rig, bmap["rightLowerArm"], bmap["rightHand"], Vector((-0.22, -0.28, -0.93)))
    # Légère ouverture naturelle des jambes (en gardant la direction réelle parent->enfant)
    if "leftUpperLeg" in bmap and "leftLowerLeg" in bmap:
        _aim_bone_world(rig, bmap["leftUpperLeg"], bmap["leftLowerLeg"], Vector((0.05, -0.02, -1.0)))
    if "rightUpperLeg" in bmap and "rightLowerLeg" in bmap:
        _aim_bone_world(rig, bmap["rightUpperLeg"], bmap["rightLowerLeg"], Vector((-0.05, 0.02, -1.0)))
    bpy.context.view_layer.update()


def _apply_pose_portrait(rig: bpy.types.Object, bmap: dict[str, str]) -> None:
    """Portrait cinéma : buste légèrement 3/4 (~14°), bras détendus hors cadre, tête droite confiante."""
    _reset_pose(rig)
    if "hips" in bmap:
        _rotate_bone_world_axis(rig, bmap["hips"], Vector((0, 0, 1)), 12.0)
    if "spine" in bmap:
        _rotate_bone_world_axis(rig, bmap["spine"], Vector((0, 0, 1)), 4.0)
    if "head" in bmap:
        # Ramener le visage face caméra avec légère inclinaison vivante
        _rotate_bone_world_axis(rig, bmap["head"], Vector((0, 0, 1)), -13.0)
        _rotate_bone_world_axis(rig, bmap["head"], Vector((0, 1, 0)), 3.5)
        _rotate_bone_world_axis(rig, bmap["head"], Vector((1, 0, 0)), -2.0)
    if "leftUpperArm" in bmap and "leftLowerArm" in bmap:
        _aim_bone_world(rig, bmap["leftUpperArm"], bmap["leftLowerArm"], Vector((0.30, -0.06, -0.95)))
    if "rightUpperArm" in bmap and "rightLowerArm" in bmap:
        _aim_bone_world(rig, bmap["rightUpperArm"], bmap["rightLowerArm"], Vector((-0.30, -0.06, -0.95)))
    if "leftLowerArm" in bmap and "leftHand" in bmap:
        _aim_bone_world(rig, bmap["leftLowerArm"], bmap["leftHand"], Vector((0.20, -0.25, -0.95)))
    if "rightLowerArm" in bmap and "rightHand" in bmap:
        _aim_bone_world(rig, bmap["rightLowerArm"], bmap["rightHand"], Vector((-0.20, -0.25, -0.95)))
    bpy.context.view_layer.update()


def _apply_pose_threequarter_hero(rig: bpy.types.Object, bmap: dict[str, str]) -> None:
    """Plan américain 3/4 héroïque : buste ~20°, main gauche vers la hanche, bras droit relâché."""
    _reset_pose(rig)
    if "hips" in bmap:
        _rotate_bone_world_axis(rig, bmap["hips"], Vector((0, 0, 1)), 18.0)
        _rotate_bone_world_axis(rig, bmap["hips"], Vector((0, 1, 0)), 2.5)
    if "spine" in bmap:
        _rotate_bone_world_axis(rig, bmap["spine"], Vector((0, 0, 1)), 3.0)
    if "head" in bmap:
        _rotate_bone_world_axis(rig, bmap["head"], Vector((0, 0, 1)), -19.0)
        _rotate_bone_world_axis(rig, bmap["head"], Vector((0, 1, 0)), -3.0)
        _rotate_bone_world_axis(rig, bmap["head"], Vector((1, 0, 0)), -2.5)
    # Bras droit détendu le long du corps
    if "rightUpperArm" in bmap and "rightLowerArm" in bmap:
        _aim_bone_world(rig, bmap["rightUpperArm"], bmap["rightLowerArm"], Vector((-0.28, -0.08, -0.95)))
    if "rightLowerArm" in bmap and "rightHand" in bmap:
        _aim_bone_world(rig, bmap["rightLowerArm"], bmap["rightHand"], Vector((-0.22, -0.32, -0.92)))
    # Bras gauche plié main vers la hanche (pose confiante sans clipping)
    if "leftUpperArm" in bmap and "leftLowerArm" in bmap:
        _aim_bone_world(rig, bmap["leftUpperArm"], bmap["leftLowerArm"], Vector((0.68, 0.08, -0.73)))
    if "leftLowerArm" in bmap and "leftHand" in bmap:
        _aim_bone_world(rig, bmap["leftLowerArm"], bmap["leftHand"], Vector((-0.62, -0.42, -0.66)))
    # Legs stance
    if "leftUpperLeg" in bmap and "leftLowerLeg" in bmap:
        _aim_bone_world(rig, bmap["leftUpperLeg"], bmap["leftLowerLeg"], Vector((0.07, -0.04, -0.99)))
    if "rightUpperLeg" in bmap and "rightLowerLeg" in bmap:
        _aim_bone_world(rig, bmap["rightUpperLeg"], bmap["rightLowerLeg"], Vector((-0.06, 0.03, -0.99)))
    bpy.context.view_layer.update()


def _configure_render(samples: int, res_x: int, res_y: int) -> None:
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.max_bounces = 4
    sc.cycles.diffuse_bounces = 2
    sc.cycles.glossy_bounces = 2
    sc.render.resolution_x = res_x
    sc.render.resolution_y = res_y
    sc.render.image_settings.file_format = "PNG"
    sc.render.film_transparent = False
    try:
        sc.cycles.use_denoising = True
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        sc.cycles.use_denoising = False
        sc.cycles.samples = max(samples, 48)
    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        try:
            sc.view_settings.view_transform = "Filmic"
        except Exception:
            pass
    sc.view_settings.exposure = -0.15


def main() -> int:
    args = _parse_args()
    if not args.vrm.is_file():
        print(f"ERR: VRM introuvable : {args.vrm}", file=sys.stderr)
        return 2
    args.out_dir.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(args.vrm))

    # Retirer les meshes parasites type Icosphere générés par certains exports VRM
    for obj in list(bpy.data.objects):
        if obj.type == "MESH" and obj.name.lower().startswith("icosphere"):
            bpy.data.objects.remove(obj, do_unlink=True)

    rig = _find_rig()
    bmap = _build_bone_map(rig)
    yaw = _orient_rig_facing_minus_y(rig, bmap)

    _build_studio_backdrop()
    _configure_render(args.samples, args.res_x, args.res_y)

    min_z, max_z, _ = _measure_mesh_bounds()
    # Ajuster légèrement la hauteur du sol si les pieds sont décalés
    floor_offset = min_z
    if abs(floor_offset) > 0.01:
        rig.location.z -= floor_offset
        bpy.context.view_layer.update()
        min_z, max_z, _ = _measure_mesh_bounds()

    head_pos = _bone_world_head(rig, bmap, "head", Vector((0.0, 0.0, max_z * 0.85)))
    chest_pos = _bone_world_head(rig, bmap, "chest", Vector((0.0, 0.0, max_z * 0.68)))
    height = max(1.2, max_z - min_z)

    print(f"[INFO] VRM={args.vrm.name} yaw={math.degrees(yaw):.0f}deg height={height:.2f}m head_z={head_pos.z:.2f}m")

    shots = [
        {
            "filename": "kf01_natural_fullbody.png",
            "pose_fn": _apply_pose_fullbody,
            "cam_loc": (0.14, -3.55, height * 0.50),
            "cam_target": (0.0, 0.0, height * 0.50),
            "lens": 52.0,
            "light_z": height * 0.62,
            "rim_boost": 1.0,
        },
        {
            "filename": "kf02_portrait_cinema.png",
            "pose_fn": _apply_pose_portrait,
            "cam_loc": (0.08, -1.78, head_pos.z - 0.05),
            "cam_target": (0.0, 0.0, head_pos.z - 0.04),
            "lens": 85.0,
            "light_z": head_pos.z - 0.02,
            "rim_boost": 1.25,
        },
        {
            "filename": "kf03_threequarter_hero.png",
            "pose_fn": _apply_pose_threequarter_hero,
            "cam_loc": (-0.22, -2.55, chest_pos.z + 0.06),
            "cam_target": (0.0, 0.0, chest_pos.z - 0.05),
            "lens": 58.0,
            "light_z": chest_pos.z + 0.10,
            "rim_boost": 1.45,
        },
    ]

    manifest = {"vrm": str(args.vrm), "height_m": round(height, 3), "yaw_deg": round(math.degrees(yaw), 1), "shots": []}
    for shot in shots:
        shot["pose_fn"](rig, bmap)
        lights = _setup_lights(target_z=shot["light_z"], rim_boost=shot["rim_boost"])
        cam = _make_camera(f"Cam_{shot['filename']}", shot["cam_loc"], shot["cam_target"], shot["lens"])
        bpy.context.scene.camera = cam

        out_path = args.out_dir / shot["filename"]
        bpy.context.scene.render.filepath = str(out_path)
        bpy.ops.render.render(write_still=True)

        manifest["shots"].append(
            {
                "filename": shot["filename"],
                "path": str(out_path),
                "size_bytes": out_path.stat().st_size if out_path.is_file() else 0,
                "lens_mm": shot["lens"],
            }
        )
        print(f"[OK] Rendered {out_path} ({out_path.stat().st_size} bytes)")

        bpy.data.objects.remove(cam, do_unlink=True)
        for lo in lights:
            bpy.data.objects.remove(lo, do_unlink=True)

    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
