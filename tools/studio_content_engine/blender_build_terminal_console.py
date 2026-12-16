#!/usr/bin/env python3
"""Générateur Blender headless pour l'asset MMO `terminal_console.glb` (Scrapaltaï).

Style : science-fiction désertique années 70 (crème/sable, sarcelle, orange brûlé, acier sombre).
Repère Blender : +Y = avant, +Z = haut, base au sol z = 0.0 (export glTF -> -Z avant, +Y haut).
Toutes les échelles sont appliquées (`unapplied_scales == []`) et les arêtes sont biseautées.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bpy  # type: ignore


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    raw = list(sys.argv[1:] if argv is None else argv)
    if "--" in raw:
        raw = raw[raw.index("--") + 1 :]
    p = argparse.ArgumentParser(description="Construit terminal_console.glb dans Blender")
    p.add_argument(
        "--out",
        default="packages/prime-client/assets/models/terminal_console.glb",
        help="Chemin de sortie du fichier .glb",
    )
    return p.parse_args(raw)


def _make_mat(
    name: str,
    color: tuple[float, float, float],
    *,
    metallic: float = 0.25,
    roughness: float = 0.45,
    emission: tuple[float, float, float] = (0.0, 0.0, 0.0),
    emission_strength: float = 0.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.node_tree else None
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
            bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def _apply_scale(obj: bpy.types.Object) -> None:
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.select_set(False)


def _bevel(obj: bpy.types.Object, width: float = 0.014, segments: int = 2) -> None:
    mod = obj.modifiers.new(name="Bevel", type="BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)


def _add_box(
    name: str,
    loc: tuple[float, float, float],
    dims: tuple[float, float, float],
    mat: bpy.types.Material,
    *,
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel_w: float = 0.012,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = dims
    obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    _apply_scale(obj)
    if bevel_w > 0.0:
        _bevel(obj, width=bevel_w, segments=2)
    obj.data.materials.append(mat)
    return obj


def _add_cyl(
    name: str,
    loc: tuple[float, float, float],
    radius: float,
    depth: float,
    mat: bpy.types.Material,
    *,
    vertices: int = 14,
    rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel_w: float = 0.0,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    if bevel_w > 0.0:
        _bevel(obj, width=bevel_w, segments=1)
    obj.data.materials.append(mat)
    return obj


def build_terminal_console(out_path: Path) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)

    mat_sand = _make_mat("SandChassis", (0.85, 0.80, 0.68), metallic=0.18, roughness=0.45)
    mat_teal = _make_mat("TealPanel", (0.08, 0.39, 0.44), metallic=0.35, roughness=0.38)
    mat_orange = _make_mat("SafetyOrange", (0.90, 0.35, 0.08), metallic=0.22, roughness=0.34)
    mat_dark = _make_mat("DarkSteel", (0.12, 0.14, 0.17), metallic=0.75, roughness=0.35)
    mat_screen = _make_mat(
        "HoloScreen",
        (0.05, 0.25, 0.32),
        metallic=0.10,
        roughness=0.12,
        emission=(0.12, 0.88, 1.0),
        emission_strength=2.8,
    )
    mat_led_green = _make_mat(
        "LedGreen",
        (0.10, 0.70, 0.25),
        roughness=0.2,
        emission=(0.15, 0.95, 0.35),
        emission_strength=3.2,
    )
    mat_led_amber = _make_mat(
        "LedAmber",
        (0.95, 0.55, 0.08),
        roughness=0.2,
        emission=(1.0, 0.55, 0.08),
        emission_strength=3.0,
    )

    # 1. Socle lesté + 4 patins au sol (z = 0.0)
    _add_box("BasePlinth", (0.0, 0.0, 0.07), (0.76, 0.56, 0.14), mat_dark, bevel_w=0.018)
    for idx, (px, py) in enumerate(((-0.32, 0.22), (0.32, 0.22), (-0.32, -0.22), (0.32, -0.22)), 1):
        _add_box(f"BaseFoot_{idx}", (px, py, 0.025), (0.12, 0.10, 0.05), mat_teal, bevel_w=0.008)

    # 2. Colonne centrale + bandes latérales sarcelle + grilles d'aération arrière
    _add_box("ColumnBody", (0.0, -0.02, 0.45), (0.58, 0.40, 0.64), mat_sand, bevel_w=0.016)
    _add_box("SideTrim_L", (-0.30, -0.02, 0.44), (0.05, 0.34, 0.56), mat_teal, bevel_w=0.008)
    _add_box("SideTrim_R", (0.30, -0.02, 0.44), (0.05, 0.34, 0.56), mat_teal, bevel_w=0.008)
    _add_box("FrontAccessHatch", (0.0, 0.185, 0.38), (0.42, 0.03, 0.40), mat_teal, bevel_w=0.006)
    _add_box("SafetyStripe", (0.0, 0.195, 0.62), (0.48, 0.025, 0.045), mat_orange, bevel_w=0.004)

    for idx, vz in enumerate((0.28, 0.35, 0.42, 0.49), 1):
        _add_box(f"RearVent_{idx}", (0.0, -0.225, vz), (0.38, 0.025, 0.035), mat_dark, bevel_w=0.004)

    # 3. Pupitre clavier incliné vers l'avant (+Y)
    _add_box("DeskDeck", (0.0, 0.12, 0.78), (0.72, 0.42, 0.10), mat_sand, rot_deg=(18.0, 0.0, 0.0), bevel_w=0.015)
    _add_box("DeskWristRest", (0.0, 0.28, 0.735), (0.68, 0.06, 0.045), mat_orange, rot_deg=(18.0, 0.0, 0.0), bevel_w=0.008)
    _add_box("KeyboardBay", (-0.06, 0.14, 0.825), (0.42, 0.18, 0.025), mat_dark, rot_deg=(18.0, 0.0, 0.0), bevel_w=0.004)
    # 3 rangées de touches stylisées (lisibles de loin)
    for r_idx, ry in enumerate((0.09, 0.14, 0.19), 1):
        _add_box(
            f"KeyRow_{r_idx}",
            (-0.06, ry, 0.838 - (ry - 0.14) * 0.31),
            (0.36, 0.032, 0.016),
            mat_sand,
            rot_deg=(18.0, 0.0, 0.0),
            bevel_w=0.002,
        )
    # Pad de lecture / joystick à droite du pupitre
    _add_box("CardReaderPad", (0.24, 0.15, 0.825), (0.12, 0.16, 0.028), mat_teal, rot_deg=(18.0, 0.0, 0.0), bevel_w=0.004)
    _add_cyl("NavStick", (0.24, 0.12, 0.86), 0.018, 0.06, mat_orange, vertices=10, rot_deg=(18.0, 0.0, 0.0))

    # 4. Col de jonction solide + bloc écran supérieur rehaussé (dégage le pupitre et les LEDs)
    _add_box("MonitorNeck", (0.0, -0.04, 0.89), (0.44, 0.24, 0.16), mat_dark, bevel_w=0.012)
    _add_box("MonitorHousing", (0.0, -0.03, 1.13), (0.68, 0.28, 0.40), mat_sand, rot_deg=(-10.0, 0.0, 0.0), bevel_w=0.018)
    _add_box("MonitorSunHood", (0.0, 0.04, 1.335), (0.70, 0.32, 0.045), mat_teal, rot_deg=(-10.0, 0.0, 0.0), bevel_w=0.008)
    _add_box("ScreenBezel", (0.0, 0.095, 1.14), (0.58, 0.04, 0.31), mat_dark, rot_deg=(-10.0, 0.0, 0.0), bevel_w=0.006)
    _add_box("ScreenDisplay", (0.0, 0.112, 1.14), (0.51, 0.02, 0.25), mat_screen, rot_deg=(-10.0, 0.0, 0.0), bevel_w=0.0)
    # Barre d'en-tête HUD & indicateur de données sur l'écran
    _add_box("ScreenHudHeader", (0.0, 0.116, 1.235), (0.47, 0.012, 0.028), mat_teal, rot_deg=(-10.0, 0.0, 0.0), bevel_w=0.0)
    _add_box("ScreenHudBar", (-0.11, 0.116, 1.145), (0.20, 0.012, 0.022), mat_orange, rot_deg=(-10.0, 0.0, 0.0), bevel_w=0.0)
    _add_box("StatusLed_1", (-0.21, 0.112, 0.975), (0.045, 0.02, 0.02), mat_led_green, rot_deg=(-10.0, 0.0, 0.0), bevel_w=0.0)
    _add_box("StatusLed_2", (-0.14, 0.112, 0.975), (0.045, 0.02, 0.02), mat_led_amber, rot_deg=(-10.0, 0.0, 0.0), bevel_w=0.0)

    # Module technique + radiateur + gaine câble au dos de l'écran (finit l'aplat arrière)
    _add_box("RearMonitorModule", (0.0, -0.175, 1.13), (0.46, 0.05, 0.24), mat_teal, rot_deg=(-10.0, 0.0, 0.0), bevel_w=0.008)
    for idx, rz in enumerate((1.07, 1.13, 1.19), 1):
        _add_box(f"RearMonitorFin_{idx}", (0.0, -0.202, rz), (0.34, 0.02, 0.025), mat_dark, rot_deg=(-10.0, 0.0, 0.0), bevel_w=0.003)
    _add_cyl("PowerConduit", (-0.14, -0.17, 0.88), 0.026, 0.34, mat_dark, vertices=10)

    # 5. Antenne télémétrie solidement ancrée dans l'épaisseur du capot arrière droit
    _add_box("AntennaMount", (0.24, -0.04, 1.335), (0.11, 0.11, 0.07), mat_dark, bevel_w=0.008)
    _add_cyl("AntennaMast", (0.24, -0.04, 1.48), 0.013, 0.26, mat_orange, vertices=10)
    _add_cyl("AntennaTip", (0.24, -0.04, 1.62), 0.024, 0.04, mat_led_green, vertices=10)

    # Parentage sous un nœud racine nommé `TerminalConsole` (compatible `optimize_prime_glbs.py -kn`)
    root = bpy.data.objects.new("TerminalConsole", None)
    bpy.context.scene.collection.objects.link(root)
    for obj in list(bpy.context.scene.collection.objects):
        if obj != root and obj.parent is None:
            obj.parent = root

    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(out_path), export_format="GLB")
    print(f"TERMINAL_CONSOLE_BUILT: {out_path}")


if __name__ == "__main__":
    args = _parse_args()
    build_terminal_console(Path(args.out).resolve())
