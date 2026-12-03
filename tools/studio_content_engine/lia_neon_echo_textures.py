#!/usr/bin/env python3
"""
Générateur de textures Haute Définition « Lia · Neon Echo » V2 (style androïde idol cyber blanc nacré,
châssis sombre chromé sculpté, liserés néon magenta/cyan et chevelure holographique rose/bleu/cyan).

Projette les coordonnées 3D (X, Y, Z) et normales (NX, NY, NZ) exactes de `Compagnon.vrm`
dans l'espace UV 2048×2048 pour un découpage anatomique et mécanique au millimètre, sans couture.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import struct
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont


def _smoothstep(edge0: float | np.ndarray, edge1: float | np.ndarray, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / np.maximum(edge1 - edge0, 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _read_vrm_gltf(vrm_path: Path) -> tuple[dict[str, Any], bytes]:
    with vrm_path.open("rb") as f:
        magic, _ver, _length = struct.unpack("<4sII", f.read(12))
        if magic != b"glTF":
            raise ValueError(f"Fichier VRM/GLB invalide : {vrm_path}")
        json_len, _ = struct.unpack("<II", f.read(8))
        gltf = json.loads(f.read(json_len).decode("utf-8"))
        bin_len, _ = struct.unpack("<II", f.read(8))
        bin_data = f.read(bin_len)
    return gltf, bin_data


def _read_accessor(gltf: dict[str, Any], bin_data: bytes, acc_id: int) -> np.ndarray:
    acc = gltf["accessors"][acc_id]
    bv = gltf["bufferViews"][acc["bufferView"]]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    cnt = acc["count"]
    tmap = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    clen = tmap[acc["type"]]
    fmap = {5126: "f", 5123: "H", 5121: "B", 5125: "I"}
    fmt = f"<{cnt * clen}{fmap[acc['componentType']]}"
    data = struct.unpack_from(fmt, bin_data, off)
    return np.array(data, dtype=np.float32).reshape((cnt, clen))


def _extract_embedded_image(gltf: dict[str, Any], bin_data: bytes, img_idx: int) -> Image.Image:
    img_info = gltf["images"][img_idx]
    bv = gltf["bufferViews"][img_info["bufferView"]]
    off = bv.get("byteOffset", 0)
    raw = bin_data[off : off + bv["byteLength"]]
    return Image.open(io.BytesIO(raw)).convert("RGBA")


def _rasterize_body_3d_maps(
    gltf: dict[str, Any], bin_data: bytes, size: int = 2048
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Rasterise POS (3), NORMAL (3), BONE_CAT (1), VALID (bool) du mesh Body en UV `size×size`."""
    prim = gltf["meshes"][1]["primitives"][0]
    indices = _read_accessor(gltf, bin_data, prim["indices"]).flatten().astype(np.int32)
    pos = _read_accessor(gltf, bin_data, prim["attributes"]["POSITION"])
    nrm = _read_accessor(gltf, bin_data, prim["attributes"]["NORMAL"])
    uvs = _read_accessor(gltf, bin_data, prim["attributes"]["TEXCOORD_0"])
    joints = _read_accessor(gltf, bin_data, prim["attributes"]["JOINTS_0"]).astype(np.int32)
    weights = _read_accessor(gltf, bin_data, prim["attributes"]["WEIGHTS_0"])

    vrm_ext = gltf["extensions"]["VRMC_vrm"]
    humanoid = vrm_ext["humanoid"]["humanBones"]
    node_to_bone = {info["node"]: name for name, info in humanoid.items()}
    skin_id = next(n["skin"] for n in gltf["nodes"] if n.get("mesh") == 1 and "skin" in n)
    skin_joints = gltf["skins"][skin_id]["joints"]
    jnames = [node_to_bone.get(nid, gltf["nodes"][nid].get("name", f"n{nid}")) for nid in skin_joints]

    def _cat(bn: str) -> int:
        b = bn.lower()
        if "neck" in b:
            return 1
        if "bust" in b or "chest" in b or "shoulder" in b:
            return 2
        if "spine" in b:
            return 3
        if "hip" in b:
            return 4
        if "arm" in b:
            return 5
        if any(k in b for k in ("hand", "thumb", "index", "middle", "ring", "little")):
            return 6
        if "leg" in b:
            return 7
        if "foot" in b or "toe" in b:
            return 8
        return 0

    vert_cat = np.array([_cat(jnames[joints[i, np.argmax(weights[i])]]) for i in range(len(pos))], dtype=np.int16)

    pos_map = np.zeros((size, size, 3), dtype=np.float32)
    nrm_map = np.zeros((size, size, 3), dtype=np.float32)
    cat_map = np.zeros((size, size), dtype=np.int16)
    valid = np.zeros((size, size), dtype=bool)

    px = np.clip(uvs[:, 0], 0.0, 1.0) * (size - 1)
    py = np.clip(uvs[:, 1], 0.0, 1.0) * (size - 1)

    num_tris = len(indices) // 3
    for t in range(num_tris):
        i0, i1, i2 = indices[t * 3], indices[t * 3 + 1], indices[t * 3 + 2]
        x0, y0 = px[i0], py[i0]
        x1, y1 = px[i1], py[i1]
        x2, y2 = px[i2], py[i2]

        min_x = max(0, int(math.floor(min(x0, x1, x2))))
        max_x = min(size - 1, int(math.ceil(max(x0, x1, x2))))
        min_y = max(0, int(math.floor(min(y0, y1, y2))))
        max_y = min(size - 1, int(math.ceil(max(y0, y1, y2))))
        if max_x < min_x or max_y < min_y:
            continue

        denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(denom) < 1e-6:
            continue

        xs = np.arange(min_x, max_x + 1, dtype=np.float32) + 0.5
        ys = np.arange(min_y, max_y + 1, dtype=np.float32) + 0.5
        gx, gy = np.meshgrid(xs, ys)

        w0 = ((y1 - y2) * (gx - x2) + (x2 - x1) * (gy - y2)) / denom
        w1 = ((y2 - y0) * (gx - x2) + (x0 - x2) * (gy - y2)) / denom
        w2 = 1.0 - w0 - w1

        inside = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        if not np.any(inside):
            continue

        sub_valid = valid[min_y : max_y + 1, min_x : max_x + 1]
        sub_valid |= inside

        ww0 = w0[inside][:, None]
        ww1 = w1[inside][:, None]
        ww2 = w2[inside][:, None]

        pos_map[min_y : max_y + 1, min_x : max_x + 1][inside] = ww0 * pos[i0] + ww1 * pos[i1] + ww2 * pos[i2]
        nrm_map[min_y : max_y + 1, min_x : max_x + 1][inside] = ww0 * nrm[i0] + ww1 * nrm[i1] + ww2 * nrm[i2]

        c_arr = np.where(
            (w0 >= w1) & (w0 >= w2),
            vert_cat[i0],
            np.where(w1 >= w2, vert_cat[i1], vert_cat[i2]),
        )
        cat_map[min_y : max_y + 1, min_x : max_x + 1][inside] = c_arr[inside]

    nlen = np.linalg.norm(nrm_map, axis=2, keepdims=True)
    nrm_map = np.where(nlen > 1e-6, nrm_map / np.maximum(nlen, 1e-6), nrm_map)
    return pos_map, nrm_map, cat_map, valid


def _dilate_uv_seams(rgb: np.ndarray, valid: np.ndarray, radius: int = 10) -> np.ndarray:
    out = rgb.copy()
    mask = valid.copy()
    for _ in range(radius):
        up = np.roll(mask, -1, axis=0)
        dn = np.roll(mask, 1, axis=0)
        lt = np.roll(mask, -1, axis=1)
        rt = np.roll(mask, 1, axis=1)
        grow = (~mask) & (up | dn | lt | rt)
        if not np.any(grow):
            break
        acc = np.zeros_like(out, dtype=np.float32)
        cnt = np.zeros(mask.shape, dtype=np.float32)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            m_sh = np.roll(np.roll(mask, dy, axis=0), dx, axis=1)
            v_sh = np.roll(np.roll(out, dy, axis=0), dx, axis=1)
            acc += np.where(m_sh[:, :, None], v_sh, 0.0)
            cnt += m_sh.astype(np.float32)
        fill = grow & (cnt > 0)
        out[fill] = (acc[fill] / cnt[fill, None]).astype(out.dtype)
        mask |= fill
    return out


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
    ]
    for p in candidates:
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def generate_body_textures(
    gltf: dict[str, Any], bin_data: bytes, out_dir: Path, size: int = 2048
) -> tuple[Path, Path]:
    """Génère body_neon_echo_albedo.png et body_neon_echo_emissive.png V2 (2048×2048)."""
    pos, nrm, cat, valid = _rasterize_body_3d_maps(gltf, bin_data, size=size)

    x = pos[:, :, 0]
    y = pos[:, :, 1]
    z = pos[:, :, 2]
    ax = np.abs(x)
    nx = nrm[:, :, 0]
    ny = nrm[:, :, 1]
    nz = nrm[:, :, 2]

    # Palette céramique blanche nacrée légèrement plus sculptée (contraste doux lavande)
    pearl_hi = np.array([245.0, 242.0, 252.0], dtype=np.float32)
    pearl_mid = np.array([224.0, 219.0, 238.0], dtype=np.float32)
    pearl_sh = np.array([178.0, 174.0, 206.0], dtype=np.float32)

    # Châssis mécanique sombre chromé (contraste acier brillant façon ARIA-07)
    chassis_dark = np.array([14.0, 16.0, 26.0], dtype=np.float32)
    chassis_mid = np.array([38.0, 44.0, 64.0], dtype=np.float32)
    chassis_spec = np.array([156.0, 170.0, 208.0], dtype=np.float32)

    seam_col = np.array([84.0, 88.0, 118.0], dtype=np.float32)
    neon_magenta = np.array([255.0, 42.0, 205.0], dtype=np.float32)
    neon_magenta_core = np.array([255.0, 195.0, 244.0], dtype=np.float32)
    neon_cyan = np.array([28.0, 240.0, 255.0], dtype=np.float32)
    neon_cyan_core = np.array([205.0, 252.0, 255.0], dtype=np.float32)

    light_dir = np.array([0.25, 0.55, 0.79], dtype=np.float32)
    light_dir /= np.linalg.norm(light_dir)
    ndotl = np.clip(nx * light_dir[0] + ny * light_dir[1] + nz * light_dir[2], -1.0, 1.0)
    ceramic_t = 0.5 + 0.5 * ndotl
    ceramic = (
        pearl_sh[None, None, :] * (1.0 - ceramic_t[:, :, None]) ** 1.25
        + pearl_mid[None, None, :] * (2.0 * ceramic_t[:, :, None] * (1.0 - ceramic_t[:, :, None]))
        + pearl_hi[None, None, :] * (ceramic_t[:, :, None] ** 1.15)
    )
    ceramic = np.clip(ceramic, 0.0, 255.0)

    # Rendu chrome sombre avec reflet métallique net
    spec = np.power(np.clip(ndotl, 0.0, 1.0), 7.5)
    spec_side = np.power(np.clip(1.0 - np.abs(nz), 0.0, 1.0), 3.0) * 0.42
    chassis = (
        chassis_dark[None, None, :] * (1.0 - 0.52 * ceramic_t[:, :, None])
        + chassis_mid[None, None, :] * (0.52 * ceramic_t[:, :, None] + spec_side[:, :, None])
        + chassis_spec[None, None, :] * (spec[:, :, None] * 0.95)
    )
    chassis = np.clip(chassis, 0.0, 255.0)

    is_torso = (cat == 1) | (cat == 2) | (cat == 3) | (cat == 4)
    is_arm = cat == 5
    is_hand = cat == 6
    is_leg = cat == 7
    is_foot = cat == 8
    is_scalp = cat == 0

    mech = np.zeros((size, size), dtype=np.float32)
    mech = np.where(is_scalp, 1.0, mech)

    # 1) Cou mécanique sombre (avec collerette élégante)
    neck_cut = 1.192 - 0.018 * np.exp(-((x / 0.042) ** 2)) * (nz > 0)
    mech_neck = _smoothstep(neck_cut - 0.004, neck_cut + 0.004, y) * is_torso.astype(np.float32)
    mech = np.maximum(mech, mech_neck)

    # 2) Corset mécanique taille/abdomen en V sculpté (ARIA-07)
    front_w = _smoothstep(-0.15, 0.15, nz)
    waist_top_front = 1.012 - 0.038 * np.exp(-((ax / 0.052) ** 2)) + 0.022 * _smoothstep(0.065, 0.115, ax)
    waist_top_back = 1.030 - 0.028 * np.exp(-((ax / 0.060) ** 2))
    waist_top = waist_top_front * front_w + waist_top_back * (1.0 - front_w)

    waist_bot_front = 0.858 - 0.026 * np.exp(-((ax / 0.058) ** 2)) + 0.026 * _smoothstep(0.070, 0.125, ax)
    waist_bot_back = 0.880 - 0.016 * np.exp(-((ax / 0.065) ** 2))
    waist_bot = waist_bot_front * front_w + waist_bot_back * (1.0 - front_w)

    waist_mask = (
        _smoothstep(waist_bot - 0.004, waist_bot + 0.004, y)
        * (1.0 - _smoothstep(waist_top - 0.004, waist_top + 0.004, y))
        * is_torso.astype(np.float32)
    )
    mech = np.maximum(mech, waist_mask)

    # 3) Articulation hanches (courbe diagonale fine de l'aine vers le haut externe de cuisse —
    #    garde la plaque bassin en V propre devant et le galbe blanc complet derrière !)
    hip_joint_y_front = 0.720 + 0.072 * _smoothstep(0.018, 0.120, ax)
    hip_joint_y_back = 0.728 + 0.065 * _smoothstep(0.022, 0.125, ax)
    hip_joint_y = hip_joint_y_front * front_w + hip_joint_y_back * (1.0 - front_w)
    hip_band = np.exp(-(((y - hip_joint_y) / 0.019) ** 2))
    # Uniquement sur les hanches latérales / pli de l'aine (ne fait pas de tache carrée au pubis/fesses)
    hip_joint = _smoothstep(0.38, 0.68, hip_band) * _smoothstep(0.018, 0.036, ax) * ((cat == 4) | (cat == 7)).astype(np.float32)
    # Fin dessous d'entrejambe (y < 0.735 uniquement, invisible en vue face/dos)
    under_crotch = (1.0 - _smoothstep(0.025, 0.042, ax)) * (1.0 - _smoothstep(0.728, 0.742, y)) * (cat == 4).astype(np.float32)
    mech = np.maximum(mech, np.maximum(hip_joint, under_crotch))

    # 4) Articulations bras : épaule (sans mordre sur la poitrine!), coude, poignet
    sh_joint = (
        _smoothstep(0.104, 0.114, ax)
        * (1.0 - _smoothstep(0.144, 0.154, ax))
        * (is_arm | (cat == 2)).astype(np.float32)
        * _smoothstep(1.105, 1.125, y)
    )
    elbow_joint = _smoothstep(0.276, 0.284, ax) * (1.0 - _smoothstep(0.318, 0.326, ax)) * is_arm.astype(np.float32)
    wrist_joint = _smoothstep(0.478, 0.485, ax) * (1.0 - _smoothstep(0.508, 0.515, ax)) * (is_arm | is_hand).astype(np.float32)
    mech = np.maximum(mech, np.maximum.reduce([sh_joint, elbow_joint, wrist_joint]))

    # 5) Articulations jambes : genou, cheville, semelle
    knee_joint = _smoothstep(0.432, 0.440, y) * (1.0 - _smoothstep(0.486, 0.494, y)) * is_leg.astype(np.float32)
    ankle_joint = _smoothstep(0.060, 0.067, y) * (1.0 - _smoothstep(0.090, 0.097, y)) * (is_leg | is_foot).astype(np.float32)
    sole_mech = (1.0 - _smoothstep(0.010, 0.016, y)) * is_foot.astype(np.float32)
    mech = np.maximum(mech, np.maximum.reduce([knee_joint, ankle_joint, sole_mech]))

    # ── Détails mécaniques sculptés sur le châssis sombre (pistons, segments chromés) ──
    chassis_detail = chassis.copy()
    # Cou : 4 anneaux cylindriques chromés propres
    neck_rings = (np.sin(y * 340.0) > 0.65) & (mech_neck > 0.5)
    chassis_detail[neck_rings] = np.clip(chassis_detail[neck_rings] * 1.45 + 18.0, 0, 255)

    # Taille / Corset : colonne centrale verticale chromée + 2 pistons obliques latéraux + segments fins
    center_spine = (waist_mask > 0.5) & (ax < 0.022)
    piston_lat = (waist_mask > 0.5) & (np.abs(ax - (0.044 + 0.14 * (y - 0.92))) < 0.008)
    waist_seg = (waist_mask > 0.5) & (np.abs(np.sin(y * 190.0)) > 0.92)
    chassis_detail[center_spine] = np.clip(chassis_detail[center_spine] * 1.38 + 22.0, 0, 255)
    chassis_detail[piston_lat] = np.clip(chassis_detail[piston_lat] * 1.65 + 32.0, 0, 255)
    chassis_detail[waist_seg] = np.clip(chassis_detail[waist_seg] * 0.55, 0, 255)

    # Genoux / Coudes / Chevilles : disques chromés de pivot + trait métallique central
    joint_rings = ((knee_joint > 0.5) | (elbow_joint > 0.5) | (ankle_joint > 0.5)) & (
        (np.abs(y - 0.463) < 0.0035) | (np.abs(ax - 0.301) < 0.0035) | (np.abs(y - 0.078) < 0.0028)
    )
    chassis_detail[joint_rings] = np.clip(chassis_detail[joint_rings] * 1.9 + 42.0, 0, 255)

    rgb = ceramic * (1.0 - mech[:, :, None]) + chassis_detail * mech[:, :, None]
    emissive = np.zeros((size, size, 3), dtype=np.float32)

    # ── Fines lignes de séparation de panneaux sur la céramique blanche ──
    seam_mask = np.zeros((size, size), dtype=np.float32)
    border_mech = (mech > 0.08) & (mech < 0.92)
    seam_mask = np.where(border_mech, 0.85, seam_mask)
    center_seam = np.exp(-((ax / 0.0018) ** 2)) * is_torso * (1.0 - mech)
    seam_mask = np.maximum(seam_mask, center_seam * 0.6)
    clav_y = 1.158 - 0.014 * np.exp(-((ax / 0.048) ** 2))
    clav_seam = np.exp(-(((y - clav_y) / 0.0018) ** 2)) * is_torso * (1.0 - mech)
    seam_mask = np.maximum(seam_mask, clav_seam * 0.5)

    leg_cx = np.where(x >= 0, 0.072, -0.072)
    leg_dx = np.abs(x - leg_cx)
    thigh_panel = np.exp(-(((leg_dx - 0.030) / 0.0018) ** 2)) * is_leg * (1.0 - mech) * (nz > -0.2)
    seam_mask = np.maximum(seam_mask, thigh_panel * 0.48)
    finger_rings = (np.abs(np.sin(ax * 220.0)) > 0.93) * is_hand * (1.0 - mech)
    seam_mask = np.maximum(seam_mask, finger_rings * 0.55)

    rgb = rgb * (1.0 - 0.52 * seam_mask[:, :, None]) + seam_col[None, None, :] * (0.52 * seam_mask[:, :, None])

    def _add_neon(mask_line: np.ndarray, col: np.ndarray, core: np.ndarray, strength: float = 1.0) -> None:
        m = np.clip(mask_line, 0.0, 1.0) * strength
        c_core = np.power(m, 2.2)
        neon_rgb = col[None, None, :] * (1.0 - 0.55 * c_core[:, :, None]) + core[None, None, :] * (0.55 * c_core[:, :, None])
        a = np.clip(m * 1.15, 0.0, 1.0)[:, :, None]
        rgb[:] = rgb * (1.0 - a) + neon_rgb * a
        emissive[:] = np.clip(emissive + neon_rgb * m[:, :, None], 0.0, 255.0)

    # ── Liserés Néon MAGENTA ──
    mag = np.zeros((size, size), dtype=np.float32)
    mag = np.maximum(mag, np.exp(-(((y - (waist_top + 0.0045)) / 0.0028) ** 2)) * is_torso)
    mag = np.maximum(mag, np.exp(-(((y - (waist_bot - 0.0045)) / 0.0028) ** 2)) * is_torso)
    mag = np.maximum(mag, np.exp(-(((y - (hip_joint_y - 0.020)) / 0.0028) ** 2)) * ((cat == 4) | (cat == 7)) * (ax > 0.034))

    # Courbe néon magenta fluide sur le côté/devant des cuisses (dégageant le côté externe haut pour le texte LIA 01)
    thigh_mag = (
        np.exp(-(((leg_dx - 0.032) / 0.0028) ** 2))
        * (nz > 0.18)
        * (y > 0.502)
        * (y < 0.720)
        * is_leg
        * (1.0 - mech)
    )
    mag = np.maximum(mag, thigh_mag)
    shin_mag = (
        np.exp(-(((leg_dx - 0.026) / 0.0028) ** 2))
        * (nz > 0.12)
        * (y > 0.105)
        * (y < 0.425)
        * is_leg
        * (1.0 - mech)
    )
    mag = np.maximum(mag, shin_mag)
    arm_mag_upper = np.exp(-(((ax - 0.158) / 0.0028) ** 2)) * is_arm
    arm_mag_fore = (
        np.exp(-(((y - 1.168) / 0.0026) ** 2))
        * (ax > 0.335)
        * (ax < 0.470)
        * (nz > -0.1)
        * is_arm
        * (1.0 - mech)
    )
    mag = np.maximum(mag, np.maximum(arm_mag_upper, arm_mag_fore))
    back_spine_mag = (
        np.exp(-((ax / 0.0030) ** 2))
        * (nz < -0.45)
        * (y > 1.045)
        * (y < 1.125)
        * is_torso
        * (1.0 - mech)
    )
    mag = np.maximum(mag, back_spine_mag)
    heel_mag = (
        (nz < -0.25)
        * (y > 0.014)
        * (y < 0.056)
        * (np.abs(leg_dx) < 0.015)
        * is_foot
        * (1.0 - mech)
    ).astype(np.float32)
    mag = np.maximum(mag, heel_mag * 0.9)

    # Triangle cyber 100 % centré en 3D sur la colonne vertébrale au haut du dos (x = 0, y in [1.132, 1.174]) !
    # Dessiné directement dans l'espace 3D (x, y) pour traverser le seam UV sans AUCUN décalage !
    back_tri_zone = is_torso & (nz < -0.50) & (1.0 - mech > 0.5)
    ty = (y - 1.152) / 0.022  # [-1, +1]
    tx = ax / 0.022
    # Côtés d'un triangle équilatéral centré en (x=0, y=1.152) : base en bas ty=-0.75, pointe en haut ty=+0.95
    # Distance aux 3 bords du triangle
    d_base = np.abs(ty + 0.75)
    d_side = np.abs(tx - 0.58 * (0.95 - ty))
    in_tri_y = (ty >= -0.82) & (ty <= 1.02)
    in_tri_x = tx <= 0.58 * (0.95 - ty) + 0.14
    tri_edge = np.minimum(np.where(tx <= 1.0, d_base, 9.0), np.where(in_tri_y, d_side, 9.0))
    tri_outer = np.exp(-((tri_edge / 0.11) ** 2)) * in_tri_y * in_tri_x * back_tri_zone.astype(np.float32)
    mag = np.maximum(mag, tri_outer * 0.95)

    _add_neon(mag, neon_magenta, neon_magenta_core, strength=1.0)

    # ── Liserés Néon CYAN ──
    cya = np.zeros((size, size), dtype=np.float32)
    cya = np.maximum(cya, np.exp(-(((y - (neck_cut - 0.0055)) / 0.0025) ** 2)) * is_torso)
    sternum_cya = (
        np.exp(-((ax / 0.0025) ** 2))
        * (nz > 0.35)
        * (y > 1.115)
        * (y < 1.175)
        * is_torso
        * (1.0 - mech)
    )
    cya = np.maximum(cya, sternum_cya)
    # Petit triangle intérieur cyan centré 3D au dos
    ty2 = (y - 1.149) / 0.011
    tx2 = ax / 0.011
    in_t2y = (ty2 >= -0.82) & (ty2 <= 1.02)
    in_t2x = tx2 <= 0.58 * (0.95 - ty2) + 0.18
    t2_edge = np.minimum(np.where(tx2 <= 1.0, np.abs(ty2 + 0.75), 9.0), np.where(in_t2y, np.abs(tx2 - 0.58 * (0.95 - ty2)), 9.0))
    tri_inner = np.exp(-((t2_edge / 0.16) ** 2)) * in_t2y * in_t2x * back_tri_zone.astype(np.float32)
    cya = np.maximum(cya, tri_inner * 0.9)

    thigh_cya = (
        np.exp(-(((nz + 0.12) / 0.045) ** 2))
        * (np.abs(nx) > 0.60)
        * (y > 0.525)
        * (y < 0.625)
        * is_leg
        * (1.0 - mech)
    )
    shin_cya = (
        np.exp(-(((nz + 0.08) / 0.045) ** 2))
        * (np.abs(nx) > 0.58)
        * (y > 0.140)
        * (y < 0.365)
        * is_leg
        * (1.0 - mech)
    )
    cya = np.maximum(cya, np.maximum(thigh_cya, shin_cya))
    knee_dot = np.exp(-(((y - 0.463) / 0.005) ** 2 + (nz / 0.018) ** 2)) * (np.abs(nx) > 0.65) * is_leg
    ankle_dot = np.exp(-(((y - 0.078) / 0.0045) ** 2 + (nz / 0.014) ** 2)) * (np.abs(nx) > 0.60) * (is_leg | is_foot)
    cya = np.maximum(cya, np.maximum(knee_dot, ankle_dot))
    foot_cya = np.exp(-(((y - 0.042) / 0.0024) ** 2)) * (nz > 0.15) * is_foot * (1.0 - mech)
    cya = np.maximum(cya, foot_cya)
    arm_cya = (
        np.exp(-(((y - 1.158) / 0.0024) ** 2))
        * (ax > 0.355)
        * (ax < 0.455)
        * (nz < -0.20)
        * is_arm
        * (1.0 - mech)
    )
    cya = np.maximum(cya, arm_cya)

    _add_neon(cya, neon_cyan, neon_cyan_core, strength=0.95)

    # ── Marquages graphiques propres (poitrine, épaules, cuisses dégagées des néons) ──
    img_rgb = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB")
    img_emi = Image.fromarray(np.clip(emissive, 0, 255).astype(np.uint8), mode="RGB")
    draw_rgb = ImageDraw.Draw(img_rgb)
    draw_emi = ImageDraw.Draw(img_emi)

    def _uv_center(mask_zone: np.ndarray) -> tuple[int, int] | None:
        ys_z, xs_z = np.where(mask_zone & valid)
        if len(xs_z) < 20:
            return None
        return int(np.median(xs_z)), int(np.median(ys_z))

    # Poitrine gauche : badge "01"
    chest_pt = _uv_center(is_torso & (nz > 0.55) & (x > 0.036) & (x < 0.070) & (y > 1.118) & (y < 1.148))
    if chest_pt:
        cx, cy = chest_pt
        font_chest = _load_font(24, bold=True)
        draw_rgb.text((cx - 15, cy - 12), "01", fill=(58, 70, 110), font=font_chest)
        draw_rgb.rectangle([cx - 15, cy + 14, cx + 16, cy + 17], fill=(255, 55, 205))
        draw_emi.rectangle([cx - 15, cy + 14, cx + 16, cy + 17], fill=(210, 40, 185))

    # Épaules : "01"
    for side in (-1, 1):
        sh_pt = _uv_center(is_arm & (x * side > 0.168) & (x * side < 0.212) & (ny > 0.45))
        if sh_pt:
            cx, cy = sh_pt
            font_sh = _load_font(22, bold=True)
            draw_rgb.text((cx - 13, cy - 11), "01", fill=(220, 50, 190), font=font_sh)

    # Cuisses : "01 / LIA" bien dégagé sur le haut externe (au-dessus de la bande cyan, loin du magenta avant)
    for side in (-1, 1):
        th_pt = _uv_center(is_leg & (x * side > 0.095) & (nx * side > 0.72) & (y > 0.655) & (y < 0.705) & (np.abs(nz) < 0.35))
        if th_pt:
            cx, cy = th_pt
            font_th = _load_font(22, bold=True)
            draw_rgb.text((cx - 14, cy - 16), "01", fill=(62, 74, 116), font=font_th)
            draw_rgb.text((cx - 18, cy + 10), "LIA", fill=(225, 48, 192), font=font_th)

    rgb_final = _dilate_uv_seams(np.array(img_rgb, dtype=np.float32), valid, radius=10)
    emi_final = _dilate_uv_seams(np.array(img_emi, dtype=np.float32), valid, radius=6)

    emi_img = Image.fromarray(np.clip(emi_final, 0, 255).astype(np.uint8), mode="RGB")
    emi_glow = emi_img.filter(ImageFilter.GaussianBlur(radius=2.8))
    emi_blended = np.clip(np.array(emi_img, dtype=np.float32) + np.array(emi_glow, dtype=np.float32) * 0.50, 0, 255)
    emi_img = Image.fromarray(emi_blended.astype(np.uint8), mode="RGB")

    albedo_path = out_dir / "body_neon_echo_albedo.png"
    emissive_path = out_dir / "body_neon_echo_emissive.png"
    Image.fromarray(np.clip(rgb_final, 0, 255).astype(np.uint8), mode="RGB").save(albedo_path)
    emi_img.save(emissive_path)
    return albedo_path, emissive_path


def generate_face_texture(gltf: dict[str, Any], bin_data: bytes, out_dir: Path) -> Path:
    """Visage porcelaine synthétique doux lavande-rosé + lèvres naturelles + cou mécanique."""
    orig = _extract_embedded_image(gltf, bin_data, 5)
    W, H = orig.size
    arr = np.array(orig, dtype=np.float32)

    base_skin = np.array([239.0, 234.0, 247.0], dtype=np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    orig_lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    med_lum = float(np.median(orig_lum[300:700, 300:700]))
    rel_shade = np.clip((orig_lum - med_lum) / 85.0, -0.20, 0.12)

    out = np.broadcast_to(base_skin, (H, W, 3)).copy()
    out += rel_shade[:, :, None] * np.array([50.0, 46.0, 34.0], dtype=np.float32)

    for cx in (340.0, 684.0):
        d2 = ((xx - cx) / 86.0) ** 2 + ((yy - 635.0) / 50.0) ** 2
        blush = np.exp(-d2 * 1.45) * 0.25
        out = out * (1.0 - blush[:, :, None]) + np.array([255.0, 174.0, 212.0]) * blush[:, :, None]

    for cx in (350.0, 674.0):
        d2 = ((xx - cx) / 72.0) ** 2 + ((yy - 505.0) / 30.0) ** 2
        sh = np.exp(-d2 * 1.6) * 0.18
        out = out * (1.0 - sh[:, :, None]) + np.array([196.0, 186.0, 226.0]) * sh[:, :, None]

    lip_d = ((xx - 512.0) / 42.0) ** 2 + ((yy - 775.0) / 11.0) ** 2
    lip_mask = np.exp(-np.power(lip_d, 1.35) * 1.8)
    out = out * (1.0 - 0.68 * lip_mask[:, :, None]) + np.array([228.0, 142.0, 174.0]) * (0.68 * lip_mask[:, :, None])
    gloss = np.exp(-(((xx - 512.0) / 15.0) ** 2 + ((yy - 778.0) / 3.8) ** 2)) * 0.48
    out = out * (1.0 - gloss[:, :, None]) + 255.0 * gloss[:, :, None]

    neck_mask = _smoothstep(892.0, 902.0, yy) * _smoothstep(325.0, 345.0, xx) * (1.0 - _smoothstep(679.0, 699.0, xx))
    rings = 0.5 + 0.5 * np.sin(yy * 0.55)
    neck_col = np.array([18.0, 22.0, 34.0], dtype=np.float32) + rings[:, :, None] * np.array([26.0, 32.0, 50.0], dtype=np.float32)
    neck_spec = np.exp(-(((xx - 512.0) / 26.0) ** 2)) * 0.45
    neck_col += neck_spec[:, :, None] * np.array([98.0, 114.0, 152.0], dtype=np.float32)
    out = out * (1.0 - neck_mask[:, :, None]) + neck_col * neck_mask[:, :, None]

    collar_line = np.exp(-(((yy - 903.0) / 2.2) ** 2)) * (xx > 350) * (xx < 674)
    out = out * (1.0 - collar_line[:, :, None]) + np.array([32.0, 240.0, 255.0]) * collar_line[:, :, None]

    rgba = np.dstack([np.clip(out, 0, 255).astype(np.uint8), arr[:, :, 3].astype(np.uint8)])
    face_path = out_dir / "face_neon_echo.png"
    Image.fromarray(rgba, mode="RGBA").save(face_path)
    return face_path


def generate_eye_textures(gltf: dict[str, Any], bin_data: bytes, out_dir: Path) -> tuple[Path, Path, Path]:
    """Iris anime cyber richement contrasté (indigo nuit -> bleu saphir -> cyan néon + sparkles)."""
    orig_iris = _extract_embedded_image(gltf, bin_data, 3)
    W, H = orig_iris.size
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    albedo = np.zeros((H, W, 4), dtype=np.float32)
    emissive = np.zeros((H, W, 3), dtype=np.float32)

    centers = [(257.5, 260.0), (765.5, 260.0)]
    rx, ry = 114.0, 128.0

    for cx, cy in centers:
        nx = (xx - cx) / rx
        ny = (yy - cy) / ry
        r = np.sqrt(nx * nx + ny * ny)
        ang = np.arctan2(ny, nx)

        inside = 1.0 - _smoothstep(0.95, 1.01, r)

        # Contraste plus profond en haut pour un regard magnétique derrière la visière !
        vy = np.clip((ny + 1.0) * 0.5, 0.0, 1.0)
        c_top = np.array([16.0, 12.0, 68.0], dtype=np.float32)
        c_mid = np.array([32.0, 88.0, 238.0], dtype=np.float32)
        c_bot = np.array([38.0, 238.0, 255.0], dtype=np.float32)

        t1 = _smoothstep(0.14, 0.56, vy)
        t2 = _smoothstep(0.50, 0.90, vy)
        iris_col = c_top * (1.0 - t1[:, :, None]) + c_mid * t1[:, :, None]
        iris_col = iris_col * (1.0 - t2[:, :, None]) + c_bot * t2[:, :, None]

        rays = 0.5 + 0.5 * np.sin(ang * 28.0 + np.sin(r * 11.0) * 1.2)
        iris_col += rays[:, :, None] * np.array([18.0, 40.0, 58.0]) * (1.0 - _smoothstep(0.75, 0.94, r))[:, :, None] * _smoothstep(0.28, 0.45, r)[:, :, None]

        crescent = np.exp(-(((ny - 0.50) / 0.25) ** 2 + (nx / 0.56) ** 2)) * (1.0 - _smoothstep(0.66, 0.92, r))
        iris_col = iris_col * (1.0 - 0.72 * crescent[:, :, None]) + np.array([135.0, 250.0, 255.0]) * (0.72 * crescent[:, :, None])

        pink_glow = np.exp(-(((ny + 0.18) / 0.32) ** 2 + ((nx - 0.30) / 0.32) ** 2)) * 0.52
        iris_col = iris_col * (1.0 - pink_glow[:, :, None]) + np.array([248.0, 72.0, 218.0]) * pink_glow[:, :, None]

        limbal = _smoothstep(0.78, 0.94, r)
        iris_col = iris_col * (1.0 - 0.85 * limbal[:, :, None]) + np.array([10.0, 8.0, 36.0]) * (0.85 * limbal[:, :, None])

        pupil = 1.0 - _smoothstep(0.26, 0.32, r)
        iris_col = iris_col * (1.0 - 0.96 * pupil[:, :, None]) + np.array([8.0, 6.0, 28.0]) * (0.96 * pupil[:, :, None])

        hud_ring = np.exp(-(((r - 0.47) / 0.022) ** 2)) * 0.42
        iris_col = np.clip(iris_col + np.array([80.0, 240.0, 255.0]) * hud_ring[:, :, None], 0, 255)

        sp1 = np.exp(-(((nx + 0.34) / 0.15) ** 2 + ((ny + 0.35) / 0.14) ** 2))
        sp2 = np.exp(-(((nx - 0.36) / 0.09) ** 2 + ((ny - 0.30) / 0.08) ** 2))
        sp3 = np.exp(-(((nx + 0.12) / 0.055) ** 2 + ((ny + 0.48) / 0.05) ** 2))
        spark = np.clip(sp1 + sp2 * 0.85 + sp3 * 0.7, 0.0, 1.0)
        iris_col = iris_col * (1.0 - spark[:, :, None]) + 255.0 * spark[:, :, None]

        emi_val = (
            np.array([35.0, 200.0, 245.0]) * (crescent * 0.75 + hud_ring * 0.65)[:, :, None]
            + np.array([195.0, 48.0, 175.0]) * (pink_glow * 0.40)[:, :, None]
        ) * inside[:, :, None]

        albedo[:, :, :3] += iris_col * inside[:, :, None]
        albedo[:, :, 3] = np.maximum(albedo[:, :, 3], inside * 255.0)
        emissive += emi_val

    iris_path = out_dir / "iris_neon_echo.png"
    iris_emi_path = out_dir / "iris_neon_echo_emissive.png"
    Image.fromarray(np.clip(albedo, 0, 255).astype(np.uint8), mode="RGBA").save(iris_path)
    Image.fromarray(np.clip(emissive, 0, 255).astype(np.uint8), mode="RGB").save(iris_emi_path)

    orig_ew = _extract_embedded_image(gltf, bin_data, 7)
    ew_arr = np.array(orig_ew, dtype=np.float32)
    eh, ew_w = ew_arr.shape[:2]
    ey = np.linspace(0.0, 1.0, eh, dtype=np.float32)[:, None]
    ew_top = np.array([208.0, 210.0, 236.0], dtype=np.float32)
    ew_bot = np.array([248.0, 248.0, 255.0], dtype=np.float32)
    t_ew = _smoothstep(0.15, 0.55, ey)
    ew_rgb = ew_top[None, None, :] * (1.0 - t_ew[:, :, None]) + ew_bot[None, None, :] * t_ew[:, :, None]
    ew_rgb = np.broadcast_to(ew_rgb, (eh, ew_w, 3))
    ew_rgba = np.dstack([ew_rgb.astype(np.uint8), ew_arr[:, :, 3].astype(np.uint8)])
    ew_path = out_dir / "eyewhite_neon_echo.png"
    Image.fromarray(ew_rgba, mode="RGBA").save(ew_path)

    return iris_path, iris_emi_path, ew_path


def generate_hair_textures(out_dir: Path, w: int = 1024, h: int = 1024) -> tuple[Path, Path]:
    """Chevelure holographique V2 : rose-magenta plus présent sur le haut & les mèches,
    cœur violet/bleu électrique + pointes cyan holographique + grille cyber fine !
    """
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u = xx / float(w)
    v = yy / float(h)

    c0 = np.array([255.0, 42.0, 172.0], dtype=np.float32)   # V=0.00 : Rose-magenta néon vif
    c1 = np.array([232.0, 52.0, 224.0], dtype=np.float32)   # V=0.40 : Magenta-orchid lumineux
    c2 = np.array([66.0, 96.0, 255.0], dtype=np.float32)    # V=0.72 : Bleu électrique
    c3 = np.array([26.0, 234.0, 255.0], dtype=np.float32)   # V=1.00 : Cyan holographique

    # Ondulation naturelle entre mèches roses et bleues (comme sur ARIA-07)
    v_wavy = np.clip(v + 0.08 * np.sin(u * 2.0 * math.pi * 5.0) + 0.03 * np.cos(u * 2.0 * math.pi * 11.0), 0.0, 1.0)

    s0 = _smoothstep(0.00, 0.42, v_wavy)
    s1 = _smoothstep(0.36, 0.74, v_wavy)
    s2 = _smoothstep(0.68, 0.98, v_wavy)

    col = c0 * (1.0 - s0[:, :, None]) + c1 * s0[:, :, None]
    col = col * (1.0 - s1[:, :, None]) + c2 * s1[:, :, None]
    col = col * (1.0 - s2[:, :, None]) + c3 * s2[:, :, None]

    # Reflet rose néon qui revient subtilement sur quelques pointes latérales (très ARIA-07)
    pink_tips = np.power(np.clip(np.sin(u * 2.0 * math.pi * 4.0), 0.0, 1.0), 2.0) * _smoothstep(0.76, 0.96, v) * 0.45
    col = col * (1.0 - pink_tips[:, :, None]) + np.array([255.0, 72.0, 212.0]) * pink_tips[:, :, None]

    strands = (
        0.50 * np.sin(u * 2.0 * math.pi * 48.0)
        + 0.30 * np.sin(u * 2.0 * math.pi * 110.0 + 1.1)
        + 0.20 * np.cos(u * 2.0 * math.pi * 210.0)
    )
    col *= (1.0 + 0.14 * strands[:, :, None])

    ring_v = 0.26 + 0.025 * np.sin(u * 2.0 * math.pi * 8.0)
    angel_ring = np.exp(-(((v - ring_v) / 0.042) ** 2)) * (0.55 + 0.45 * np.maximum(0.0, strands))
    col = col * (1.0 - 0.42 * angel_ring[:, :, None]) + np.array([255.0, 218.0, 255.0]) * (0.42 * angel_ring[:, :, None])

    # Grille holographique cybernétique fine
    grid_env = _smoothstep(0.14, 0.32, v) * (1.0 - _smoothstep(0.90, 0.99, v) * 0.35)
    gx = np.abs(np.sin(u * math.pi * 22.0))
    gy = np.abs(np.sin(v * math.pi * 26.0))
    line_x = np.power(1.0 - gx, 30.0)
    line_y = np.power(1.0 - gy, 30.0)
    grid_lines = np.clip(np.maximum(line_x, line_y), 0.0, 1.0) * grid_env
    grid_nodes = np.clip(line_x * line_y * 2.2, 0.0, 1.0) * grid_env

    grid_col = (
        np.array([255.0, 180.0, 248.0]) * (1.0 - s1[:, :, None])
        + np.array([145.0, 250.0, 255.0]) * s1[:, :, None]
    )
    col = col * (1.0 - 0.52 * grid_lines[:, :, None]) + grid_col * (0.52 * grid_lines[:, :, None])
    col = np.clip(col + 255.0 * (0.40 * grid_nodes[:, :, None]), 0, 255)

    tip_glow = _smoothstep(0.60, 0.98, v) * 0.42
    top_glow = (1.0 - _smoothstep(0.0, 0.38, v)) * 0.25
    emi = (
        col * (0.14 + tip_glow[:, :, None] + top_glow[:, :, None])
        + grid_col * (0.58 * grid_lines[:, :, None])
        + 255.0 * (0.40 * grid_nodes[:, :, None])
    )
    emi = np.clip(emi, 0.0, 255.0)

    albedo_path = out_dir / "hair_neon_echo_albedo.png"
    emissive_path = out_dir / "hair_neon_echo_emissive.png"
    Image.fromarray(np.clip(col, 0, 255).astype(np.uint8), mode="RGB").save(albedo_path)
    Image.fromarray(emi.astype(np.uint8), mode="RGB").save(emissive_path)
    return albedo_path, emissive_path


def build_all_textures(vrm_path: Path, out_dir: Path) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    gltf, bin_data = _read_vrm_gltf(vrm_path)
    body_albedo, body_emissive = generate_body_textures(gltf, bin_data, out_dir)
    face_albedo = generate_face_texture(gltf, bin_data, out_dir)
    iris_albedo, iris_emissive, eyewhite_albedo = generate_eye_textures(gltf, bin_data, out_dir)
    hair_albedo, hair_emissive = generate_hair_textures(out_dir)

    return {
        "body_albedo": str(body_albedo),
        "body_emissive": str(body_emissive),
        "face_albedo": str(face_albedo),
        "iris_albedo": str(iris_albedo),
        "iris_emissive": str(iris_emissive),
        "eyewhite_albedo": str(eyewhite_albedo),
        "hair_albedo": str(hair_albedo),
        "hair_emissive": str(hair_emissive),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Génère les textures HD Lia Neon Echo V2")
    parser.add_argument("--vrm", default="tools/studio_content_engine/assets/avatars/Compagnon.vrm")
    parser.add_argument("--out-dir", default="tools/studio_content_engine/output/vrm_factory/Lia_NeonEcho/textures")
    args = parser.parse_args()
    res = build_all_textures(Path(args.vrm), Path(args.out_dir))
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
