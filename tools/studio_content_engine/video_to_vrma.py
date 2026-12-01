"""video_to_vrma.py — Pipeline local Mocap 3D Anatomique v2 : Vidéo → .bvh (49 bones VRM 1.0) → .vrma Lia.

Moteurs supportés (100 % local, ONNXRuntime CPU, 0 €) :
  - `3d` (défaut) : **RTMPose3D / Wholebody3d (`RTMW3D-x`)** — 133 keypoints 3D natifs
    (corps 17 + pieds 6 + visage 68 + mains/doigts 42), profondeur Z métrique.
  - `2d` (rapide) : **RTMPose-s (`Body`)** — 17 keypoints corps.

Solveur cinématique anatomique v2 :
  - Lissage temporel zéro-phase (passe EMA avant + arrière) pour fluidité sans retard.
  - Bassin (`Hips`) stabilisé + torsion `Chest` bornée (`±40°`) sans retournement brutal.
  - Tête orientée avec bornes anatomiques (`yaw ±55°`, `pitch ±35°`, `roll ±25°`).
  - Genoux en charnière 1 axe anatomique (flexion arrière uniquement `0..125°`, jamais en crabe).
  - Ancrage automatique au sol par cinématique directe (FK) : le pied le plus bas reste posé à Y=0.
  - Sauvegarde automatique du cache `<name>_raw3d.npz` pour ré-exporter `.bvh`/`.vrma` en 2 s (`--npz`).

Exemples CLI :
  packages/cortex/.venv/bin/python tools/studio_content_engine/video_to_vrma.py \
      --video /chemin/ma_video.mp4 --name ma_danse_3d --label "Ma Danse 3D"

  # Re-régler le lissage/solveur en 2 secondes depuis le cache .npz sans relancer ONNX :
  packages/cortex/.venv/bin/python tools/studio_content_engine/video_to_vrma.py \
      --npz tools/studio_content_engine/output/mocap_bvh/aeysa_mocap_3d_raw3d.npz \
      --name aeysa_mocap_3d --label "Aeysa 3D Mocap" --smooth 0.25
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
from pathlib import Path
from typing import Any

import numpy as np

CURRENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = CURRENT_DIR.parent.parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

DESKTOP_ANIM_DIR = REPO_ROOT / "packages" / "compagnon-desktop" / "overlay" / "vrm" / "animations"
WEB_ANIM_DIR = REPO_ROOT / "packages" / "cortex" / "compagnon_ui" / "public" / "vrm" / "animations"
MOCAP_OUT_DIR = CURRENT_DIR / "output" / "mocap_bvh"

# Indices COCO-WholeBody 133 keypoints (RTMW3D-x / Wholebody3d)
WB_NOSE = 0
WB_L_EYE = 1
WB_R_EYE = 2
WB_L_EAR = 3
WB_R_EAR = 4
WB_L_SHOULDER = 5
WB_R_SHOULDER = 6
WB_L_ELBOW = 7
WB_R_ELBOW = 8
WB_L_WRIST = 9
WB_R_WRIST = 10
WB_L_HIP = 11
WB_R_HIP = 12
WB_L_KNEE = 13
WB_R_KNEE = 14
WB_L_ANKLE = 15
WB_R_ANKLE = 16
WB_L_BIG_TOE = 17
WB_L_HEEL = 19
WB_R_BIG_TOE = 20
WB_R_HEEL = 22
WB_L_HAND = 91
WB_R_HAND = 112


# ---------------------------------------------------------------------------
# Utilitaires vectoriels / rotations 3D (ZXY standard BVH)
# ---------------------------------------------------------------------------

def _norm(v: np.ndarray, fallback: tuple[float, float, float] = (0.0, 1.0, 0.0)) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n < 1e-7:
        return np.array(fallback, dtype=np.float64)
    return v / n


def _rot_x(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float64)


def _rot_y(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)


def _rot_z(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def _euler_zxy_deg_to_mat(rz_deg: float, rx_deg: float, ry_deg: float) -> np.ndarray:
    return _rot_z(math.radians(rz_deg)) @ _rot_x(math.radians(rx_deg)) @ _rot_y(math.radians(ry_deg))


def _rot_between(v_from: np.ndarray, v_to: np.ndarray) -> np.ndarray:
    """Matrice 3x3 de rotation minimale alignant v_from sur v_to."""
    a = _norm(v_from)
    b = _norm(v_to)
    dot = float(np.clip(np.dot(a, b), -1.0, 1.0))
    if dot > 0.999999:
        return np.eye(3, dtype=np.float64)
    if dot < -0.999999:
        ortho = np.array([1.0, 0.0, 0.0]) if abs(a[0]) < 0.9 else np.array([0.0, 0.0, 1.0])
        axis = _norm(np.cross(a, ortho))
        K = np.array(
            [[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]],
            dtype=np.float64,
        )
        return np.eye(3, dtype=np.float64) + 2.0 * (K @ K)
    axis = np.cross(a, b)
    s = float(np.linalg.norm(axis))
    axis = axis / s
    K = np.array(
        [[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]],
        dtype=np.float64,
    )
    return np.eye(3, dtype=np.float64) + K * s + (K @ K) * (1.0 - dot)


def _slerp_identity(R: np.ndarray, weight: float) -> np.ndarray:
    w = float(np.clip(weight, 0.0, 1.0))
    if w >= 0.999:
        return R
    if w <= 0.001:
        return np.eye(3, dtype=np.float64)
    tr = float(np.clip((np.trace(R) - 1.0) * 0.5, -1.0, 1.0))
    angle = math.acos(tr)
    if angle < 1e-6:
        return np.eye(3, dtype=np.float64)
    s = 2.0 * math.sin(angle)
    axis = _norm(np.array([(R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s]))
    a2 = angle * w
    K = np.array(
        [[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]],
        dtype=np.float64,
    )
    return np.eye(3, dtype=np.float64) + math.sin(a2) * K + (1.0 - math.cos(a2)) * (K @ K)


def _mat_to_euler_zxy_deg(R: np.ndarray) -> tuple[float, float, float]:
    """Décompose R = Rz @ Rx @ Ry en angles d'Euler (Z, X, Y) en degrés."""
    sx = float(np.clip(R[2, 1], -1.0, 1.0))
    rx = math.asin(sx)
    cx = math.cos(rx)
    if abs(cx) > 1e-6:
        rz = math.atan2(-R[0, 1], R[1, 1])
        ry = math.atan2(-R[2, 0], R[2, 2])
    else:
        rz = math.atan2(R[1, 0], R[0, 0])
        ry = 0.0
    return (math.degrees(rz), math.degrees(rx), math.degrees(ry))


def _clamp_euler_mat(
    R: np.ndarray,
    z_lim: tuple[float, float],
    x_lim: tuple[float, float],
    y_lim: tuple[float, float],
) -> np.ndarray:
    """Borne anatomiquement une rotation locale sur (Z, X, Y) en degrés."""
    rz, rx, ry = _mat_to_euler_zxy_deg(R)
    rz = float(np.clip(rz, z_lim[0], z_lim[1]))
    rx = float(np.clip(rx, x_lim[0], x_lim[1]))
    ry = float(np.clip(ry, y_lim[0], y_lim[1]))
    return _euler_zxy_deg_to_mat(rz, rx, ry)


# ---------------------------------------------------------------------------
# Hiérarchie BVH VRM 1.0 (19 bones corps + 30 bones doigts optionnels)
# ---------------------------------------------------------------------------

BODY_SKELETON_SPEC: list[tuple[str, str | None, tuple[float, float, float], tuple[float, float, float]]] = [
    ("Hips", None, (0.0, 92.0, 0.0), (0.0, 1.0, 0.0)),
    ("Spine", "Hips", (0.0, 12.0, 0.0), (0.0, 1.0, 0.0)),
    ("Chest", "Spine", (0.0, 18.0, 0.0), (0.0, 1.0, 0.0)),
    ("Neck", "Chest", (0.0, 18.0, 0.0), (0.0, 1.0, 0.0)),
    ("Head", "Neck", (0.0, 10.0, 0.0), (0.0, 1.0, 0.0)),
    ("LeftShoulder", "Chest", (6.0, 14.0, 0.0), (1.0, 0.0, 0.0)),
    ("LeftUpperArm", "LeftShoulder", (10.0, 0.0, 0.0), (1.0, 0.0, 0.0)),
    ("LeftLowerArm", "LeftUpperArm", (26.0, 0.0, 0.0), (1.0, 0.0, 0.0)),
    ("LeftHand", "LeftLowerArm", (24.0, 0.0, 0.0), (1.0, 0.0, 0.0)),
    ("RightShoulder", "Chest", (-6.0, 14.0, 0.0), (-1.0, 0.0, 0.0)),
    ("RightUpperArm", "RightShoulder", (-10.0, 0.0, 0.0), (-1.0, 0.0, 0.0)),
    ("RightLowerArm", "RightUpperArm", (-26.0, 0.0, 0.0), (-1.0, 0.0, 0.0)),
    ("RightHand", "RightLowerArm", (-24.0, 0.0, 0.0), (-1.0, 0.0, 0.0)),
    ("LeftUpperLeg", "Hips", (10.0, -4.0, 0.0), (0.0, -1.0, 0.0)),
    ("LeftLowerLeg", "LeftUpperLeg", (0.0, -42.0, 0.0), (0.0, -1.0, 0.0)),
    ("LeftFoot", "LeftLowerLeg", (0.0, -40.0, 0.0), (0.0, 0.0, 1.0)),
    ("RightUpperLeg", "Hips", (-10.0, -4.0, 0.0), (0.0, -1.0, 0.0)),
    ("RightLowerLeg", "RightUpperLeg", (0.0, -42.0, 0.0), (0.0, -1.0, 0.0)),
    ("RightFoot", "RightLowerLeg", (0.0, -40.0, 0.0), (0.0, 0.0, 1.0)),
]

_FINGER_CHAINS = [
    ("Thumb", ("Metacarpal", "Proximal", "Distal"), 1, 2.5, 3.0, 2.6, 2.2),
    ("Index", ("Proximal", "Intermediate", "Distal"), 5, 2.0, 3.2, 2.2, 1.8),
    ("Middle", ("Proximal", "Intermediate", "Distal"), 9, 0.5, 3.5, 2.4, 1.9),
    ("Ring", ("Proximal", "Intermediate", "Distal"), 13, -1.0, 3.2, 2.2, 1.8),
    ("Little", ("Proximal", "Intermediate", "Distal"), 17, -2.5, 2.6, 1.8, 1.5),
]


def _build_skeleton_spec(include_hands: bool) -> tuple[
    list[tuple[str, str | None, tuple[float, float, float], tuple[float, float, float]]],
    dict[str, tuple[float, float, float]],
    dict[str, tuple[int, int]],
]:
    spec = list(BODY_SKELETON_SPEC)
    end_sites: dict[str, tuple[float, float, float]] = {
        "Head": (0.0, 14.0, 0.0),
        "LeftHand": (10.0, 0.0, 0.0),
        "RightHand": (-10.0, 0.0, 0.0),
        "LeftFoot": (0.0, -6.0, 14.0),
        "RightFoot": (0.0, -6.0, 14.0),
    }
    finger_pairs: dict[str, tuple[int, int]] = {}

    if include_hands:
        for side, sign, hand_base in (("Left", 1.0, WB_L_HAND), ("Right", -1.0, WB_R_HAND)):
            hand_name = f"{side}Hand"
            for fname, segs, start_off, z_off, l1, l2, l3 in _FINGER_CHAINS:
                base_x = (3.5 if fname == "Thumb" else 8.0) * sign
                rdir_u = tuple(_norm(np.array((sign, 0.0, 0.35 if fname == "Thumb" else 0.0))))
                b0 = f"{side}{fname}{segs[0]}"
                b1 = f"{side}{fname}{segs[1]}"
                b2 = f"{side}{fname}{segs[2]}"
                spec.append((b0, hand_name, (base_x, 0.0, z_off), rdir_u))
                spec.append((b1, b0, (l1 * sign, 0.0, 0.0), (sign, 0.0, 0.0)))
                spec.append((b2, b1, (l2 * sign, 0.0, 0.0), (sign, 0.0, 0.0)))
                end_sites[b2] = (l3 * sign, 0.0, 0.0)
                k0 = hand_base + start_off
                finger_pairs[b0] = (k0, k0 + 1)
                finger_pairs[b1] = (k0 + 1, k0 + 2)
                finger_pairs[b2] = (k0 + 2, k0 + 3)

    return spec, end_sites, finger_pairs


def _build_bvh_hierarchy(
    spec: list[tuple[str, str | None, tuple[float, float, float], tuple[float, float, float]]],
    end_sites: dict[str, tuple[float, float, float]],
) -> tuple[str, list[str]]:
    children: dict[str | None, list[tuple[str, tuple[float, float, float]]]] = {}
    for name, parent, offset, _ in spec:
        children.setdefault(parent, []).append((name, offset))

    lines: list[str] = ["HIERARCHY"]
    order: list[str] = []

    def emit(name: str, offset: tuple[float, float, float], depth: int, is_root: bool) -> None:
        ind = "  " * depth
        order.append(name)
        lines.append(f"{ind}{'ROOT' if is_root else 'JOINT'} {name}")
        lines.append(f"{ind}{{")
        lines.append(f"{ind}  OFFSET {offset[0]:.4f} {offset[1]:.4f} {offset[2]:.4f}")
        if is_root:
            lines.append(f"{ind}  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation")
        else:
            lines.append(f"{ind}  CHANNELS 3 Zrotation Xrotation Yrotation")
        kids = children.get(name, [])
        if kids:
            for kname, koff in kids:
                emit(kname, koff, depth + 1, False)
        else:
            eo = end_sites.get(name, (0.0, 6.0, 0.0))
            lines.append(f"{ind}  End Site")
            lines.append(f"{ind}  {{")
            lines.append(f"{ind}    OFFSET {eo[0]:.4f} {eo[1]:.4f} {eo[2]:.4f}")
            lines.append(f"{ind}  }}")
        lines.append(f"{ind}}}")

    root_name, root_off = children[None][0]
    emit(root_name, root_off, 0, True)
    return "\n".join(lines), order


def _zero_phase_ema(seq: list[np.ndarray], alpha: float) -> list[np.ndarray]:
    """Filtre EMA bidirectionnel (aller + retour) : lisse le bruit sans retard de phase."""
    a = float(np.clip(alpha, 0.08, 1.0))
    fwd: list[np.ndarray] = []
    prev = seq[0].copy()
    for arr in seq:
        cur = a * arr + (1.0 - a) * prev
        fwd.append(cur)
        prev = cur
    bwd: list[np.ndarray] = [np.empty_like(seq[0]) for _ in seq]
    nxt = fwd[-1].copy()
    for i in range(len(fwd) - 1, -1, -1):
        cur = a * fwd[i] + (1.0 - a) * nxt
        bwd[i] = cur
        nxt = cur
    return bwd


def _solve_frame_bvh_channels(
    lm: np.ndarray,
    scores: np.ndarray | None,
    spec: list[tuple[str, str | None, tuple[float, float, float], tuple[float, float, float]]],
    joint_order: list[str],
    finger_pairs: dict[str, tuple[int, int]],
    prev_hips_z: np.ndarray | None,
) -> tuple[list[float], np.ndarray]:
    """Solveur anatomique v2 : bassin stabilisé, tête bornée, genoux 1-axe, ancrage sol FK."""
    l_hip, r_hip = lm[WB_L_HIP], lm[WB_R_HIP]
    l_sh, r_sh = lm[WB_L_SHOULDER], lm[WB_R_SHOULDER]
    hips_c = 0.5 * (l_hip + r_hip)
    chest_c = 0.5 * (l_sh + r_sh)

    # 1) Repère Hips stabilisé (combinaison hanches + épaules pondérée pour éviter le bruit Z monoculaire)
    hip_line = l_hip - r_hip
    sh_line = l_sh - r_sh
    x_raw = _norm(0.65 * hip_line + 0.35 * sh_line, (1.0, 0.0, 0.0))
    y_hips = _norm(chest_c - hips_c, (0.0, 1.0, 0.0))
    # Assurer que le buste reste orienté vers le haut
    if y_hips[1] < 0.2:
        y_hips = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    z_hips = _norm(np.cross(x_raw, y_hips), (0.0, 0.0, 1.0))
    # Anti-retournement instantané (un vrai tour 360° tourne progressivement frame par frame, jamais de 180° en 1 frame)
    if prev_hips_z is not None and float(np.dot(z_hips, prev_hips_z)) < -0.35:
        z_hips = _norm(0.75 * prev_hips_z + 0.25 * z_hips, prev_hips_z)
    x_hips = _norm(np.cross(y_hips, z_hips), (1.0, 0.0, 0.0))
    z_hips = _norm(np.cross(x_hips, y_hips), (0.0, 0.0, 1.0))
    R_hips = np.column_stack([x_hips, y_hips, z_hips])
    # Limiter le pitch/roll extrême du bassin (garde le buste droit & naturel)
    R_hips = _clamp_euler_mat(R_hips, (-22.0, 22.0), (-25.0, 25.0), (-180.0, 180.0))

    # 2) Buste (Chest) : capture la torsion naturelle des épaules par rapport au bassin (bornée ±38°)
    x_chest = _norm(sh_line, x_hips)
    y_chest = _norm(chest_c - hips_c, y_hips)
    z_chest = _norm(np.cross(x_chest, y_chest), z_hips)
    if float(np.dot(z_chest, z_hips)) < 0.0:
        z_chest = -z_chest
    x_chest = _norm(np.cross(y_chest, z_chest), x_hips)
    R_chest_world = np.column_stack([x_chest, y_chest, z_chest])

    # 3) Tête : direction nez + ligne des oreilles, toujours +Y vers le haut, bornée anatomiquement
    l_ear, r_ear = lm[WB_L_EAR], lm[WB_R_EAR]
    ear_mid = 0.5 * (l_ear + r_ear)
    head_look_local = R_chest_world.T @ _norm(lm[WB_NOSE] - ear_mid, z_chest)
    head_yaw = float(np.clip(math.degrees(math.atan2(head_look_local[0], max(0.25, abs(head_look_local[2])))), -45.0, 45.0))
    head_pitch = float(np.clip(math.degrees(math.atan2(-head_look_local[1], max(0.25, abs(head_look_local[2])))), -25.0, 30.0))
    ear_local = R_chest_world.T @ _norm(l_ear - r_ear, x_chest)
    head_roll = float(np.clip(math.degrees(math.atan2(ear_local[1], max(0.3, abs(ear_local[0])))), -22.0, 22.0))
    R_head_local_target = _euler_zxy_deg_to_mat(head_roll, head_pitch, head_yaw)

    # 4) Mains 3D (si confiance suffisante)
    l_hand_ok = (
        lm.shape[0] > WB_L_HAND + 20
        and (scores is None or float(scores[WB_L_HAND + 9]) >= 0.35)
        and float(np.linalg.norm(lm[WB_L_HAND + 9] - lm[WB_L_HAND])) > 0.02
    )
    r_hand_ok = (
        lm.shape[0] > WB_R_HAND + 20
        and (scores is None or float(scores[WB_R_HAND + 9]) >= 0.35)
        and float(np.linalg.norm(lm[WB_R_HAND + 9] - lm[WB_R_HAND])) > 0.02
    )
    l_hand_dir = _norm(lm[WB_L_HAND + 9] - lm[WB_L_HAND]) if l_hand_ok else _norm(lm[WB_L_WRIST] - lm[WB_L_ELBOW])
    r_hand_dir = _norm(lm[WB_R_HAND + 9] - lm[WB_R_HAND]) if r_hand_ok else _norm(lm[WB_R_WRIST] - lm[WB_R_ELBOW])

    # Directions mondiales des segments membres
    l_thigh_dir = _norm(lm[WB_L_KNEE] - l_hip, (0.0, -1.0, 0.0))
    l_shin_dir = _norm(lm[WB_L_ANKLE] - lm[WB_L_KNEE], (0.0, -1.0, 0.0))
    r_thigh_dir = _norm(lm[WB_R_KNEE] - r_hip, (0.0, -1.0, 0.0))
    r_shin_dir = _norm(lm[WB_R_ANKLE] - lm[WB_R_KNEE], (0.0, -1.0, 0.0))

    target_dirs: dict[str, np.ndarray] = {
        "LeftShoulder": _norm(l_sh - chest_c, (1.0, 0.0, 0.0)),
        "LeftUpperArm": _norm(lm[WB_L_ELBOW] - l_sh, (1.0, 0.0, 0.0)),
        "LeftLowerArm": _norm(lm[WB_L_WRIST] - lm[WB_L_ELBOW], (1.0, 0.0, 0.0)),
        "LeftHand": l_hand_dir,
        "RightShoulder": _norm(r_sh - chest_c, (-1.0, 0.0, 0.0)),
        "RightUpperArm": _norm(lm[WB_R_ELBOW] - r_sh, (-1.0, 0.0, 0.0)),
        "RightLowerArm": _norm(lm[WB_R_WRIST] - lm[WB_R_ELBOW], (-1.0, 0.0, 0.0)),
        "RightHand": r_hand_dir,
        "LeftUpperLeg": l_thigh_dir,
        "RightUpperLeg": r_thigh_dir,
    }

    rest_dirs = {name: np.array(rdir, dtype=np.float64) for name, _, _, rdir in spec}
    parents = {name: parent for name, parent, _, _ in spec}
    offsets = {name: np.array(off, dtype=np.float64) for name, _, off, _ in spec}

    R_global: dict[str, np.ndarray] = {"Hips": R_hips}
    R_local: dict[str, np.ndarray] = {"Hips": R_hips}

    # Calcul de l'angle de flexion des genoux (1 seul degré de liberté anatomique : flexion arrière +X)
    # Z pondéré à 0.7 pour éviter une fausse flexion au repos due au bruit monoculaire sur les chevilles
    l_th_s = _norm(np.array([l_thigh_dir[0], l_thigh_dir[1], l_thigh_dir[2] * 0.7]))
    l_sh_s = _norm(np.array([l_shin_dir[0], l_shin_dir[1], l_shin_dir[2] * 0.7]))
    r_th_s = _norm(np.array([r_thigh_dir[0], r_thigh_dir[1], r_thigh_dir[2] * 0.7]))
    r_sh_s = _norm(np.array([r_shin_dir[0], r_shin_dir[1], r_shin_dir[2] * 0.7]))
    l_knee_bend = float(np.clip(math.degrees(math.acos(float(np.clip(np.dot(l_th_s, l_sh_s), -1.0, 1.0)))) - 8.0, 0.0, 115.0))
    r_knee_bend = float(np.clip(math.degrees(math.acos(float(np.clip(np.dot(r_th_s, r_sh_s), -1.0, 1.0)))) - 8.0, 0.0, 115.0))
    direct_euler: dict[str, tuple[float, float, float]] = {
        "LeftLowerLeg": (0.0, l_knee_bend, 0.0),
        "RightLowerLeg": (0.0, r_knee_bend, 0.0),
    }

    # Répartition douce Spine (40%) + Chest (60%) de la torsion buste
    R_torso_rel = _clamp_euler_mat(R_hips.T @ R_chest_world, (-18.0, 18.0), (-20.0, 25.0), (-38.0, 38.0))

    for name in joint_order:
        if name == "Hips":
            continue
        p = parents[name]
        R_parent = R_global[p] if p else np.eye(3, dtype=np.float64)

        if name == "Spine":
            R_loc = _slerp_identity(R_torso_rel, 0.45)
        elif name == "Chest":
            R_loc = _slerp_identity(R_torso_rel, 0.55)
        elif name == "Neck":
            R_loc = _slerp_identity(R_head_local_target, 0.35)
        elif name == "Head":
            R_loc = _slerp_identity(R_head_local_target, 0.65)
        elif name in ("LeftShoulder", "RightShoulder"):
            local_target = R_parent.T @ target_dirs[name]
            R_loc = _clamp_euler_mat(_slerp_identity(_rot_between(rest_dirs[name], local_target), 0.30), (-15.0, 15.0), (-10.0, 10.0), (-15.0, 15.0))
        elif name in ("LeftUpperLeg", "RightUpperLeg"):
            # Cuisse : limiter l'abduction/croisement extrême (évite les jambes croisées artificielles)
            local_target = R_parent.T @ target_dirs[name]
            # Atténuer la composante Z bruitée sur les jambes pour garder la stabilité
            local_target = _norm(np.array([local_target[0], min(-0.25, local_target[1]), local_target[2] * 0.75]))
            R_raw = _rot_between(rest_dirs[name], local_target)
            if name == "LeftUpperLeg":
                R_loc = _clamp_euler_mat(R_raw, (-12.0, 42.0), (-75.0, 35.0), (-20.0, 20.0))
            else:
                R_loc = _clamp_euler_mat(R_raw, (-42.0, 12.0), (-75.0, 35.0), (-20.0, 20.0))
        elif name == "LeftLowerLeg":
            # Genou gauche : pure charnière 1 axe vers l'arrière (+X en BVH = pied recule vers -Z)
            R_loc = _rot_x(math.radians(l_knee_bend))
        elif name == "RightLowerLeg":
            R_loc = _rot_x(math.radians(r_knee_bend))
        elif name in ("LeftFoot", "RightFoot"):
            # Pied maintenu naturellement proche de l'horizontale (compense la pente du tibia)
            R_foot_target = R_parent.T @ _rot_y(math.radians(_mat_to_euler_zxy_deg(R_hips)[2]))
            R_loc = _clamp_euler_mat(_slerp_identity(R_foot_target, 0.65), (-15.0, 15.0), (-35.0, 25.0), (-15.0, 15.0))
        elif name in ("LeftLowerArm", "RightLowerArm"):
            local_target = R_parent.T @ target_dirs[name]
            R_loc = _clamp_euler_mat(_rot_between(rest_dirs[name], local_target), (-135.0, 135.0), (-45.0, 45.0), (-135.0, 135.0))
        elif name in ("LeftHand", "RightHand"):
            local_target = R_parent.T @ target_dirs[name]
            R_loc = _clamp_euler_mat(_slerp_identity(_rot_between(rest_dirs[name], local_target), 0.70), (-45.0, 45.0), (-35.0, 35.0), (-45.0, 45.0))
        elif name in finger_pairs:
            k_a, k_b = finger_pairs[name]
            conf_ok = scores is None or (float(scores[k_a]) >= 0.40 and float(scores[k_b]) >= 0.40)
            seg_vec = lm[k_b] - lm[k_a]
            if conf_ok and float(np.linalg.norm(seg_vec)) > 0.008:
                local_target = R_parent.T @ _norm(seg_vec)
                R_loc = _clamp_euler_mat(_slerp_identity(_rot_between(rest_dirs[name], local_target), 0.60), (-65.0, 65.0), (-30.0, 30.0), (-45.0, 45.0))
            else:
                R_loc = np.eye(3, dtype=np.float64)
        else:
            local_target = R_parent.T @ target_dirs[name]
            R_loc = _rot_between(rest_dirs[name], local_target)

        R_local[name] = R_loc
        R_global[name] = R_parent @ R_loc

    # 5) Ancrage au sol par cinématique directe (FK) : pose le pied le plus bas à Y = 0 !
    pos: dict[str, np.ndarray] = {"Hips": np.zeros(3, dtype=np.float64)}
    for leg_chain in (
        ("LeftUpperLeg", "LeftLowerLeg", "LeftFoot"),
        ("RightUpperLeg", "RightLowerLeg", "RightFoot"),
    ):
        for j in leg_chain:
            par = parents[j]
            pos[j] = pos[par] + R_global[par] @ offsets[j]
    # Hauteur plante du pied ≈ 6 cm sous la cheville
    min_foot_y = min(float(pos["LeftFoot"][1]) - 6.0, float(pos["RightFoot"][1]) - 6.0)
    root_y = float(np.clip(-min_foot_y, 55.0, 102.0))

    # Légère oscillation latérale naturelle du bassin (centrée)
    root_x = float(np.clip(hips_c[0] * 35.0, -25.0, 25.0))
    root_z = float(np.clip(hips_c[2] * 35.0, -25.0, 25.0))

    vals: list[float] = [root_x, root_y, root_z]
    for name in joint_order:
        if name in direct_euler:
            rz, rx, ry = direct_euler[name]
        else:
            rz, rx, ry = _mat_to_euler_zxy_deg(R_local[name])
        vals.extend([rz, rx, ry])
    return vals, z_hips


def write_bvh_from_landmarks(
    frames_lm: list[np.ndarray],
    out_bvh: Path,
    fps: float = 24.0,
    smooth_alpha: float = 0.28,
    frames_scores: list[np.ndarray] | None = None,
    include_hands: bool = True,
) -> tuple[Path, int]:
    """Écrit un fichier `.bvh` anatomique lissé zéro-phase (19 ou 49 bones) et renvoie `(path, bone_count)`."""
    if not frames_lm:
        raise ValueError("Aucune frame de pose détectée dans la vidéo.")

    smoothed = _zero_phase_ema(frames_lm, alpha=smooth_alpha)
    spec, end_sites, finger_pairs = _build_skeleton_spec(include_hands=include_hands)
    header, joint_order = _build_bvh_hierarchy(spec, end_sites)
    frame_time = 1.0 / max(1.0, float(fps))

    motion_lines = [
        "MOTION",
        f"Frames: {len(smoothed)}",
        f"Frame Time: {frame_time:.6f}",
    ]
    prev_hips_z: np.ndarray | None = None
    for idx, lm in enumerate(smoothed):
        sc = frames_scores[idx] if frames_scores and idx < len(frames_scores) else None
        ch, prev_hips_z = _solve_frame_bvh_channels(lm, sc, spec, joint_order, finger_pairs, prev_hips_z)
        motion_lines.append(" ".join(f"{v:.4f}" for v in ch))

    out_bvh.parent.mkdir(parents=True, exist_ok=True)
    out_bvh.write_text(header + "\n" + "\n".join(motion_lines) + "\n", encoding="utf-8")
    return out_bvh, len(joint_order)


# ---------------------------------------------------------------------------
# Extraction 3D native (Wholebody3d / RTMW3D-x) & 2D fallback (Body)
# ---------------------------------------------------------------------------

def _rtmw3d_to_bvh_world(kpt3d: np.ndarray, prev_scale: float | None = None) -> tuple[np.ndarray, float]:
    """Convertit les 133 keypoints de RTMPose3d en mètres dans le repère BVH (+X gauche, +Y haut, +Z avant)."""
    hips_xy = 0.5 * (kpt3d[WB_L_HIP, :2] + kpt3d[WB_R_HIP, :2])
    chest_xy = 0.5 * (kpt3d[WB_L_SHOULDER, :2] + kpt3d[WB_R_SHOULDER, :2])
    hips_z = 0.5 * (float(kpt3d[WB_L_HIP, 2]) + float(kpt3d[WB_R_HIP, 2]))

    torso_px = max(25.0, float(np.linalg.norm(chest_xy - hips_xy)))
    raw_scale = 0.48 / torso_px
    scale_xy = raw_scale if prev_scale is None else (0.2 * raw_scale + 0.8 * prev_scale)

    out = np.zeros((133, 3), dtype=np.float64)
    out[:, 0] = (kpt3d[:, 0] - hips_xy[0]) * scale_xy
    out[:, 1] = -(kpt3d[:, 1] - hips_xy[1]) * scale_xy
    out[:, 2] = -(kpt3d[:, 2] - hips_z)
    return out, scale_xy


def _coco17_to_bvh_world(kpt2d: np.ndarray) -> np.ndarray:
    out = np.zeros((133, 3), dtype=np.float64)
    hips_2d = 0.5 * (kpt2d[WB_L_HIP] + kpt2d[WB_R_HIP])
    chest_2d = 0.5 * (kpt2d[WB_L_SHOULDER] + kpt2d[WB_R_SHOULDER])
    torso_px = max(20.0, float(np.linalg.norm(chest_2d - hips_2d)))
    scale = 0.48 / torso_px
    for i in range(17):
        out[i, 0] = (float(kpt2d[i, 0]) - float(hips_2d[0])) * scale
        out[i, 1] = -(float(kpt2d[i, 1]) - float(hips_2d[1])) * scale
        if i == WB_NOSE:
            out[i, 2] = 0.08
        elif i in (WB_L_WRIST, WB_R_WRIST):
            out[i, 2] = 0.06
        elif i in (WB_L_ELBOW, WB_R_ELBOW):
            out[i, 2] = 0.02
        elif i in (WB_L_KNEE, WB_R_KNEE):
            out[i, 2] = 0.03
    out[WB_L_HEEL] = out[WB_L_ANKLE] + np.array([0.0, -0.04, -0.04])
    out[WB_L_BIG_TOE] = out[WB_L_ANKLE] + np.array([0.0, -0.04, 0.14])
    out[WB_R_HEEL] = out[WB_R_ANKLE] + np.array([0.0, -0.04, -0.04])
    out[WB_R_BIG_TOE] = out[WB_R_ANKLE] + np.array([0.0, -0.04, 0.14])
    return out


def extract_pose_landmarks_from_video(
    video_path: Path,
    *,
    mode: str = "3d",
    target_fps: float = 24.0,
    max_seconds: float = 20.0,
    det_frequency: int = 5,
) -> tuple[list[np.ndarray], list[np.ndarray], float]:
    """Extrait les landmarks 3D (repère BVH) depuis une vidéo via OpenCV + RTMW3D-x / RTMPose ONNX."""
    import cv2
    from rtmlib import Body, PoseTracker, Wholebody3d

    if not video_path.is_file():
        raise FileNotFoundError(f"Vidéo introuvable : {video_path}")

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Impossible d'ouvrir la vidéo : {video_path}")

    src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    if src_fps <= 1.0 or src_fps > 120.0:
        src_fps = 30.0
    step = max(1, int(round(src_fps / max(1.0, target_fps))))
    eff_fps = src_fps / step
    max_frames = int(max_seconds * src_fps)

    use_3d = (mode or "3d").strip().lower() == "3d"
    if use_3d:
        estimator = PoseTracker(
            Wholebody3d,
            det_frequency=max(1, int(det_frequency)),
            tracking=False,
            backend="onnxruntime",
            device="cpu",
        )
    else:
        estimator = Body(mode="lightweight", backend="onnxruntime", device="cpu")

    frames_lm: list[np.ndarray] = []
    frames_sc: list[np.ndarray] = []
    last_good_lm: np.ndarray | None = None
    last_good_sc: np.ndarray | None = None
    prev_scale: float | None = None
    frame_idx = 0

    while frame_idx < max_frames:
        ok, bgr = cap.read()
        if not ok:
            break
        if frame_idx % step == 0:
            if use_3d:
                kpts3d, scores, _, _ = estimator(bgr)
                if kpts3d is not None and len(kpts3d) > 0:
                    best_i = int(np.argmax([float(np.mean(s[:17])) for s in scores])) if len(scores) > 1 else 0
                    if float(np.mean(scores[best_i][:17])) >= 0.25:
                        arr, prev_scale = _rtmw3d_to_bvh_world(kpts3d[best_i], prev_scale=prev_scale)
                        sc = np.asarray(scores[best_i], dtype=np.float64)
                        last_good_lm, last_good_sc = arr, sc
                        frames_lm.append(arr)
                        frames_sc.append(sc)
                    elif last_good_lm is not None and last_good_sc is not None:
                        frames_lm.append(last_good_lm.copy())
                        frames_sc.append(last_good_sc.copy())
                elif last_good_lm is not None and last_good_sc is not None:
                    frames_lm.append(last_good_lm.copy())
                    frames_sc.append(last_good_sc.copy())
            else:
                kpts2d, scores = estimator(bgr)
                if kpts2d is not None and len(kpts2d) > 0:
                    best_i = int(np.argmax([float(np.mean(s)) for s in scores])) if len(scores) > 1 else 0
                    if float(np.mean(scores[best_i])) >= 0.25:
                        arr = _coco17_to_bvh_world(kpts2d[best_i])
                        sc = np.zeros(133, dtype=np.float64)
                        sc[:17] = scores[best_i][:17]
                        last_good_lm, last_good_sc = arr, sc
                        frames_lm.append(arr)
                        frames_sc.append(sc)
                    elif last_good_lm is not None and last_good_sc is not None:
                        frames_lm.append(last_good_lm.copy())
                        frames_sc.append(last_good_sc.copy())
                elif last_good_lm is not None and last_good_sc is not None:
                    frames_lm.append(last_good_lm.copy())
                    frames_sc.append(last_good_sc.copy())
        frame_idx += 1

    cap.release()
    if not frames_lm:
        raise RuntimeError(f"Aucun corps humain détecté dans {video_path.name}.")
    return frames_lm, frames_sc, eff_fps


def generate_demo_landmarks(num_frames: int = 60, fps: float = 30.0) -> tuple[list[np.ndarray], list[np.ndarray], float]:
    frames: list[np.ndarray] = []
    scores_list: list[np.ndarray] = []
    for i in range(num_frames):
        t = (i / max(1, num_frames - 1)) * 2.0 * math.pi
        sway = 0.04 * math.sin(t)
        twist = 0.22 * math.sin(t)
        lm = np.zeros((133, 3), dtype=np.float64)
        sc = np.ones(133, dtype=np.float64)
        lm[WB_L_HIP] = np.array([0.10 + sway, 0.0, 0.0])
        lm[WB_R_HIP] = np.array([-0.10 + sway, 0.0, 0.0])
        lm[WB_L_SHOULDER] = np.array([0.16 * math.cos(twist) + sway * 1.2, 0.45, 0.16 * math.sin(twist)])
        lm[WB_R_SHOULDER] = np.array([-0.16 * math.cos(twist) + sway * 1.2, 0.45, -0.16 * math.sin(twist)])
        lm[WB_L_EAR] = np.array([0.07 + sway * 1.3, 0.65, 0.0])
        lm[WB_R_EAR] = np.array([-0.07 + sway * 1.3, 0.65, 0.0])
        lm[WB_NOSE] = np.array([sway * 1.3, 0.64, 0.10])
        lm[WB_L_ELBOW] = np.array([0.24 + sway, 0.22, 0.03])
        lm[WB_L_WRIST] = np.array([0.26 + sway, 0.02, 0.07])
        wave = 0.14 * math.sin(2.0 * t)
        lm[WB_R_ELBOW] = np.array([-0.34 + sway, 0.50, 0.08])
        lm[WB_R_WRIST] = np.array([-0.38 + wave + sway, 0.74, 0.14])
        lm[WB_L_KNEE] = np.array([0.10 + sway * 0.4, -0.42, 0.02])
        lm[WB_L_ANKLE] = np.array([0.10, -0.82, 0.0])
        lm[WB_L_HEEL] = np.array([0.10, -0.86, -0.04])
        lm[WB_L_BIG_TOE] = np.array([0.10, -0.86, 0.14])
        lm[WB_R_KNEE] = np.array([-0.10 + sway * 0.4, -0.42, 0.02])
        lm[WB_R_ANKLE] = np.array([-0.10, -0.82, 0.0])
        lm[WB_R_HEEL] = np.array([-0.10, -0.86, -0.04])
        lm[WB_R_BIG_TOE] = np.array([-0.10, -0.86, 0.14])
        sc[WB_L_HAND:] = 0.1
        frames.append(lm)
        scores_list.append(sc)
    return frames, scores_list, fps


def register_clip_in_mixamo_pack(
    vrma_filename: str,
    clip_id: str,
    label: str,
    duration_ms: int = 12000,
) -> list[str]:
    updated: list[str] = []
    for manifest_dir in (WEB_ANIM_DIR, DESKTOP_ANIM_DIR):
        manifest = manifest_dir / "mixamo_pack.json"
        if not manifest.is_file():
            continue
        data = json.loads(manifest.read_text(encoding="utf-8"))
        cats = data.get("categories") or []
        perso = next((c for c in cats if c.get("id") == "perso"), None)
        if perso is None:
            perso = {"id": "perso", "label": "Clips Vidéo (Perso)", "icon": "🎬", "clips": []}
            cats.append(perso)
        clips = perso.setdefault("clips", [])
        entry = {"id": clip_id, "label": label, "file": vrma_filename, "ms": int(duration_ms)}
        existing_idx = next(
            (i for i, c in enumerate(clips) if c.get("id") == clip_id or c.get("file") == vrma_filename),
            None,
        )
        if existing_idx is not None:
            clips[existing_idx] = entry
        else:
            clips.append(entry)
        manifest.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        updated.append(str(manifest))
    return updated


def convert_video_to_vrma(
    *,
    video_path: str | None = None,
    bvh_path: str | None = None,
    npz_path: str | None = None,
    name: str = "clip_perso",
    label: str | None = None,
    mode: str = "3d",
    include_hands: bool = True,
    target_fps: float = 24.0,
    max_seconds: float = 20.0,
    smooth_alpha: float = 0.28,
    demo: bool = False,
    register_in_pack: bool = True,
) -> dict[str, Any]:
    """Pipeline complet vidéo / .npz / .bvh / --demo → .bvh 3D anatomique → .vrma prêt pour Lia."""
    import blender_vrm_factory as bvf

    stem = bvf._safe_stem(name, "clip_perso")
    display_label = (label or stem.replace("_", " ").title()).strip()
    MOCAP_OUT_DIR.mkdir(parents=True, exist_ok=True)

    frames_count = 0
    eff_fps = target_fps
    bvh_bones = 0
    raw_npz_file: Path | None = None
    use_hands = include_hands and (mode == "3d" or demo or bool(npz_path))

    if bvh_path:
        bvh_file = Path(bvh_path).expanduser().resolve()
        if not bvh_file.is_file():
            raise FileNotFoundError(f"Fichier BVH introuvable : {bvh_file}")
    elif npz_path:
        raw_npz_file = Path(npz_path).expanduser().resolve()
        if not raw_npz_file.is_file():
            raise FileNotFoundError(f"Cache NPZ introuvable : {raw_npz_file}")
        npz = np.load(str(raw_npz_file))
        lms = [arr for arr in npz["landmarks"]]
        scs = [arr for arr in npz["scores"]]
        eff_fps = float(npz["fps"]) if "fps" in npz else target_fps
        frames_count = len(lms)
        bvh_file, bvh_bones = write_bvh_from_landmarks(
            lms,
            MOCAP_OUT_DIR / f"{stem}.bvh",
            fps=eff_fps,
            smooth_alpha=smooth_alpha,
            frames_scores=scs,
            include_hands=use_hands,
        )
    elif demo:
        lms, scs, eff_fps = generate_demo_landmarks(num_frames=60, fps=target_fps)
        frames_count = len(lms)
        bvh_file, bvh_bones = write_bvh_from_landmarks(
            lms,
            MOCAP_OUT_DIR / f"{stem}.bvh",
            fps=eff_fps,
            smooth_alpha=smooth_alpha,
            frames_scores=scs,
            include_hands=use_hands,
        )
    elif video_path:
        vpath = Path(video_path).expanduser().resolve()
        lms, scs, eff_fps = extract_pose_landmarks_from_video(
            vpath,
            mode=mode,
            target_fps=target_fps,
            max_seconds=max_seconds,
        )
        frames_count = len(lms)
        raw_npz_file = MOCAP_OUT_DIR / f"{stem}_raw3d.npz"
        np.savez_compressed(
            str(raw_npz_file),
            landmarks=np.asarray(lms, dtype=np.float32),
            scores=np.asarray(scs, dtype=np.float32),
            fps=np.float32(eff_fps),
        )
        bvh_file, bvh_bones = write_bvh_from_landmarks(
            lms,
            MOCAP_OUT_DIR / f"{stem}.bvh",
            fps=eff_fps,
            smooth_alpha=smooth_alpha,
            frames_scores=scs,
            include_hands=use_hands,
        )
    else:
        raise ValueError("Spécifie --video <fichier>, --npz <cache>, --bvh <fichier> ou --demo.")

    vrma_info = bvf.convert_animation_to_vrma(str(bvh_file), name=stem)
    desktop_vrma = Path(vrma_info["vrma_path"])

    WEB_ANIM_DIR.mkdir(parents=True, exist_ok=True)
    web_vrma = WEB_ANIM_DIR / desktop_vrma.name
    if desktop_vrma.resolve() != web_vrma.resolve():
        shutil.copy2(desktop_vrma, web_vrma)

    duration_ms = max(4000, int((frames_count / max(1.0, eff_fps)) * 1000)) if frames_count else 14000
    manifests = (
        register_clip_in_mixamo_pack(desktop_vrma.name, stem, display_label, duration_ms=duration_ms)
        if register_in_pack
        else []
    )

    return {
        "ok": True,
        "name": stem,
        "label": display_label,
        "mode": mode,
        "hands_enabled": use_hands,
        "npz_path": str(raw_npz_file) if raw_npz_file else None,
        "bvh_path": str(bvh_file),
        "bvh_bones": bvh_bones,
        "vrma_desktop_path": str(desktop_vrma),
        "vrma_web_path": str(web_vrma),
        "vrma_size_kb": vrma_info.get("vrma_size_kb"),
        "bones": vrma_info.get("bones"),
        "frames": frames_count,
        "fps": round(eff_fps, 2),
        "duration_ms": duration_ms,
        "manifests_updated": manifests,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Pipeline local Mocap 3D Anatomique v2 : Vidéo → .bvh → .vrma")
    src_grp = parser.add_mutually_exclusive_group(required=True)
    src_grp.add_argument("--video", help="Chemin d'une vidéo libre/perso (.mp4, .mov, .webm)")
    src_grp.add_argument("--npz", help="Cache landmarks 3D *_raw3d.npz pour re-régler en 2s")
    src_grp.add_argument("--bvh", help="Chemin d'un fichier .bvh existant à convertir en .vrma")
    src_grp.add_argument("--demo", action="store_true", help="Génère un clip synthétique 3D de démonstration")
    parser.add_argument("--name", required=True, help="Identifiant du clip")
    parser.add_argument("--label", default="", help="Nom lisible affiché dans Lia")
    parser.add_argument("--mode", choices=("3d", "2d"), default="3d")
    parser.add_argument("--no-hands", action="store_true")
    parser.add_argument("--fps", type=float, default=24.0)
    parser.add_argument("--max-seconds", type=float, default=20.0)
    parser.add_argument("--smooth", type=float, default=0.28)
    parser.add_argument("--no-register", action="store_true")
    args = parser.parse_args()

    res = convert_video_to_vrma(
        video_path=args.video,
        npz_path=args.npz,
        bvh_path=args.bvh,
        name=args.name,
        label=args.label or None,
        mode=args.mode,
        include_hands=not args.no_hands,
        target_fps=args.fps,
        max_seconds=args.max_seconds,
        smooth_alpha=args.smooth,
        demo=args.demo,
        register_in_pack=not args.no_register,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
