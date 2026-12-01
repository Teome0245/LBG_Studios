"""video_to_vrma.py — Pipeline local Vidéo (libre/perso) → Squelette 3D (.bvh) → Animation Lia (.vrma).

Étapes :
  1. Extraction de la pose humaine via OpenCV + RTMPose ONNX (`rtmlib`, CPU, 0 €).
  2. Solveur cinématique hiérarchique 19 bones VRM 1.0 → fichier `.bvh` (Euler ZXY, lissé EMA).
  3. Conversion `.bvh` → `.vrma` via Blender 5.2 LTS + VRM Add-on (`blender_vrm_factory.py`).
  4. Copie automatique vers `compagnon-desktop` + `compagnon_ui` et inscription dans `mixamo_pack.json`
     (catégorie « Clips Vidéo (Perso) ») pour lecture immédiate sur Lia.

Exemples CLI :
  packages/cortex/.venv/bin/python tools/studio_content_engine/video_to_vrma.py \
      --video /chemin/ma_video.mp4 --name ma_danse_perso --label "Ma Danse Perso"

  # Test rapide end-to-end sans vidéo externe (génère un clip synthétique 2s → .bvh → .vrma) :
  packages/cortex/.venv/bin/python tools/studio_content_engine/video_to_vrma.py \
      --demo --name demo_lia_mocap --label "Démo Mocap"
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

# Indices MediaPipe Pose (33 landmarks)
LM_NOSE = 0
LM_L_SHOULDER = 11
LM_R_SHOULDER = 12
LM_L_ELBOW = 13
LM_R_ELBOW = 14
LM_L_WRIST = 15
LM_R_WRIST = 16
LM_L_HIP = 23
LM_R_HIP = 24
LM_L_KNEE = 25
LM_R_KNEE = 26
LM_L_ANKLE = 27
LM_R_ANKLE = 28
LM_L_FOOT = 31
LM_R_FOOT = 32


# ---------------------------------------------------------------------------
# Utilitaires vectoriels / matrices de rotation (ZXY standard BVH)
# ---------------------------------------------------------------------------

def _norm(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n < 1e-8:
        return np.array([0.0, 1.0, 0.0], dtype=np.float64)
    return v / n


def _rot_between(v_from: np.ndarray, v_to: np.ndarray) -> np.ndarray:
    """Matrice 3x3 de rotation minimale alignant v_from sur v_to."""
    a = _norm(v_from)
    b = _norm(v_to)
    dot = float(np.clip(np.dot(a, b), -1.0, 1.0))
    if dot > 0.999999:
        return np.eye(3, dtype=np.float64)
    if dot < -0.999999:
        # 180° autour d'un axe orthogonal arbitraire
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


def _mat_to_euler_zxy_deg(R: np.ndarray) -> tuple[float, float, float]:
    """Décompose une matrice 3x3 en angles d'Euler (Z, X, Y) en degrés pour BVH (R = Rz @ Rx @ Ry)."""
    # R[2, 1] = sin(x)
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


# ---------------------------------------------------------------------------
# Hiérarchie BVH humanoïde standard VRM 1.0 (18 bones, T-Pose, +Y haut, +Z avant)
# ---------------------------------------------------------------------------

# (nom, parent, offset_tpose_cm, vecteur_repos_direction)
SKELETON_SPEC: list[tuple[str, str | None, tuple[float, float, float], tuple[float, float, float]]] = [
    ("Hips", None, (0.0, 95.0, 0.0), (0.0, 1.0, 0.0)),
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

END_SITE_OFFSETS: dict[str, tuple[float, float, float]] = {
    "Head": (0.0, 14.0, 0.0),
    "LeftHand": (12.0, 0.0, 0.0),
    "RightHand": (-12.0, 0.0, 0.0),
    "LeftFoot": (0.0, -6.0, 14.0),
    "RightFoot": (0.0, -6.0, 14.0),
}


def _build_bvh_hierarchy() -> tuple[str, list[str]]:
    """Construit l'en-tête HIERARCHY du fichier BVH et renvoie l'ordre des joints."""
    children: dict[str | None, list[tuple[str, tuple[float, float, float]]]] = {}
    for name, parent, offset, _ in SKELETON_SPEC:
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
            eo = END_SITE_OFFSETS.get(name, (0.0, 8.0, 0.0))
            lines.append(f"{ind}  End Site")
            lines.append(f"{ind}  {{")
            lines.append(f"{ind}    OFFSET {eo[0]:.4f} {eo[1]:.4f} {eo[2]:.4f}")
            lines.append(f"{ind}  }}")
        lines.append(f"{ind}}}")

    root_name, root_off = children[None][0]
    emit(root_name, root_off, 0, True)
    return "\n".join(lines), order


def _solve_frame_bvh_channels(lm: np.ndarray, joint_order: list[str]) -> list[float]:
    """Calcule les canaux BVH d'une frame à partir des 33 points 3D en repère BVH (+Y haut, +Z avant, +X gauche)."""
    l_hip, r_hip = lm[LM_L_HIP], lm[LM_R_HIP]
    l_sh, r_sh = lm[LM_L_SHOULDER], lm[LM_R_SHOULDER]
    hips_c = 0.5 * (l_hip + r_hip)
    chest_c = 0.5 * (l_sh + r_sh)
    spine_c = 0.5 * (hips_c + chest_c)
    neck_c = chest_c + 0.25 * (lm[LM_NOSE] - chest_c)

    # Base globale du bassin (Hips) : +X vers la hanche gauche, +Y vers la poitrine, +Z avant
    x_hips = _norm(l_hip - r_hip)
    y_hips = _norm(chest_c - hips_c)
    z_hips = _norm(np.cross(x_hips, y_hips))
    x_hips = _norm(np.cross(y_hips, z_hips))
    R_hips = np.column_stack([x_hips, y_hips, z_hips])

    # Directions mondiales cibles pour chaque os
    target_dirs: dict[str, np.ndarray] = {
        "Spine": _norm(chest_c - spine_c),
        "Chest": _norm(chest_c - hips_c),
        "Neck": _norm(lm[LM_NOSE] - neck_c),
        "Head": _norm(lm[LM_NOSE] - neck_c),
        "LeftShoulder": _norm(l_sh - chest_c),
        "LeftUpperArm": _norm(lm[LM_L_ELBOW] - l_sh),
        "LeftLowerArm": _norm(lm[LM_L_WRIST] - lm[LM_L_ELBOW]),
        "LeftHand": _norm(lm[LM_L_WRIST] - lm[LM_L_ELBOW]),
        "RightShoulder": _norm(r_sh - chest_c),
        "RightUpperArm": _norm(lm[LM_R_ELBOW] - r_sh),
        "RightLowerArm": _norm(lm[LM_R_WRIST] - lm[LM_R_ELBOW]),
        "RightHand": _norm(lm[LM_R_WRIST] - lm[LM_R_ELBOW]),
        "LeftUpperLeg": _norm(lm[LM_L_KNEE] - l_hip),
        "LeftLowerLeg": _norm(lm[LM_L_ANKLE] - lm[LM_L_KNEE]),
        "LeftFoot": _norm(lm[LM_L_FOOT] - lm[LM_L_ANKLE]),
        "RightUpperLeg": _norm(lm[LM_R_KNEE] - r_hip),
        "RightLowerLeg": _norm(lm[LM_R_ANKLE] - lm[LM_R_KNEE]),
        "RightFoot": _norm(lm[LM_R_FOOT] - lm[LM_R_ANKLE]),
    }

    rest_dirs = {name: np.array(rdir, dtype=np.float64) for name, _, _, rdir in SKELETON_SPEC}
    parents = {name: parent for name, parent, _, _ in SKELETON_SPEC}

    R_global: dict[str, np.ndarray] = {"Hips": R_hips}
    R_local: dict[str, np.ndarray] = {"Hips": R_hips}

    for name in joint_order:
        if name == "Hips":
            continue
        p = parents[name]
        R_parent = R_global[p] if p else np.eye(3, dtype=np.float64)
        # On ramène la direction cible dans le repère du parent
        local_target = R_parent.T @ target_dirs[name]
        # Amortissement doux pour Spine / Neck / Shoulders afin d'éviter la torsion excessive
        R_loc = _rot_between(rest_dirs[name], local_target)
        R_local[name] = R_loc
        R_global[name] = R_parent @ R_loc

    # Position racine légère (centrée à Y=95cm avec balancement naturel limité)
    root_x = float(np.clip(hips_c[0] * 100.0, -40.0, 40.0))
    root_y = float(np.clip(95.0 + hips_c[1] * 60.0, 60.0, 125.0))
    root_z = float(np.clip(hips_c[2] * 100.0, -40.0, 40.0))

    vals: list[float] = [root_x, root_y, root_z]
    for name in joint_order:
        rz, rx, ry = _mat_to_euler_zxy_deg(R_local[name])
        vals.extend([rz, rx, ry])
    return vals


def write_bvh_from_landmarks(
    frames_lm: list[np.ndarray],
    out_bvh: Path,
    fps: float = 30.0,
    smooth_alpha: float = 0.35,
) -> Path:
    """Écrit un fichier `.bvh` lissé à partir d'une séquence de landmarks 3D `(N, 33, 3)`."""
    if not frames_lm:
        raise ValueError("Aucune frame de pose détectée dans la vidéo.")

    # Lissage EMA temporel des landmarks 3D pour éliminer le tremblement
    smoothed: list[np.ndarray] = []
    alpha = float(np.clip(smooth_alpha, 0.05, 1.0))
    prev = frames_lm[0].copy()
    for lm in frames_lm:
        cur = alpha * lm + (1.0 - alpha) * prev
        smoothed.append(cur)
        prev = cur

    header, joint_order = _build_bvh_hierarchy()
    frame_time = 1.0 / max(1.0, float(fps))
    motion_lines = [
        "MOTION",
        f"Frames: {len(smoothed)}",
        f"Frame Time: {frame_time:.6f}",
    ]
    for lm in smoothed:
        ch = _solve_frame_bvh_channels(lm, joint_order)
        motion_lines.append(" ".join(f"{v:.4f}" for v in ch))

    out_bvh.parent.mkdir(parents=True, exist_ok=True)
    out_bvh.write_text(header + "\n" + "\n".join(motion_lines) + "\n", encoding="utf-8")
    return out_bvh


# ---------------------------------------------------------------------------
# Extraction RTMPose ONNX (rtmlib + OpenCV) depuis une vidéo
# ---------------------------------------------------------------------------

# Mapping COCO-17 (rtmlib Body) → indices internes du solveur (compatibles MediaPipe 33)
_COCO17_TO_LM = (
    (0, LM_NOSE),
    (5, LM_L_SHOULDER),
    (6, LM_R_SHOULDER),
    (7, LM_L_ELBOW),
    (8, LM_R_ELBOW),
    (9, LM_L_WRIST),
    (10, LM_R_WRIST),
    (11, LM_L_HIP),
    (12, LM_R_HIP),
    (13, LM_L_KNEE),
    (14, LM_R_KNEE),
    (15, LM_L_ANKLE),
    (16, LM_R_ANKLE),
)


def _coco17_to_world_lm(kpt2d: np.ndarray) -> np.ndarray:
    """Convertit 17 keypoints COCO 2D (pixels) en 33 points 3D métriques en repère BVH (+Y haut, +Z avant)."""
    arr = np.zeros((33, 3), dtype=np.float64)
    l_hip = kpt2d[11]
    r_hip = kpt2d[12]
    l_sh = kpt2d[5]
    r_sh = kpt2d[6]
    hips_2d = 0.5 * (l_hip + r_hip)
    chest_2d = 0.5 * (l_sh + r_sh)
    torso_px = max(20.0, float(np.linalg.norm(chest_2d - hips_2d)))
    # Hauteur torse humanoïde standard ≈ 0.48 m
    scale = 0.48 / torso_px

    for coco_i, lm_i in _COCO17_TO_LM:
        px, py = float(kpt2d[coco_i, 0]), float(kpt2d[coco_i, 1])
        # Dans l'image : +X va à droite (sujet face caméra → côté droit du sujet = -X en BVH)
        # +Y va vers le bas → -Y en BVH
        x = -(px - float(hips_2d[0])) * scale
        y = -(py - float(hips_2d[1])) * scale
        # Légère profondeur Z naturelle pour éviter des articulations colinéaires plates
        z = 0.0
        if lm_i == LM_NOSE:
            z = 0.08
        elif lm_i in (LM_L_WRIST, LM_R_WRIST):
            z = 0.06
        elif lm_i in (LM_L_ELBOW, LM_R_ELBOW):
            z = 0.02
        elif lm_i in (LM_L_KNEE, LM_R_KNEE):
            z = 0.03
        arr[lm_i] = np.array([x, y, z], dtype=np.float64)

    # Pieds projetés légèrement vers l'avant depuis les chevilles
    arr[LM_L_FOOT] = arr[LM_L_ANKLE] + np.array([0.0, -0.04, 0.14])
    arr[LM_R_FOOT] = arr[LM_R_ANKLE] + np.array([0.0, -0.04, 0.14])
    return arr


def extract_pose_landmarks_from_video(
    video_path: Path,
    target_fps: float = 30.0,
    max_seconds: float = 20.0,
) -> tuple[list[np.ndarray], float]:
    """Extrait les landmarks 3D (repère BVH) depuis une vidéo via OpenCV + RTMPose ONNX (CPU)."""
    import cv2
    from rtmlib import Body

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

    body = Body(mode="lightweight", backend="onnxruntime", device="cpu")

    frames_lm: list[np.ndarray] = []
    last_good: np.ndarray | None = None
    frame_idx = 0

    while frame_idx < max_frames:
        ok, bgr = cap.read()
        if not ok:
            break
        if frame_idx % step == 0:
            kpts, scores = body(bgr)
            if kpts is not None and len(kpts) > 0:
                # Prendre la personne la plus confiante (score moyen max)
                best_i = int(np.argmax([float(np.mean(s)) for s in scores])) if len(scores) > 1 else 0
                mean_score = float(np.mean(scores[best_i])) if len(scores) > 0 else 0.0
                if mean_score >= 0.25:
                    arr = _coco17_to_world_lm(kpts[best_i])
                    last_good = arr
                    frames_lm.append(arr)
                elif last_good is not None:
                    frames_lm.append(last_good.copy())
            elif last_good is not None:
                frames_lm.append(last_good.copy())
        frame_idx += 1

    cap.release()
    if not frames_lm:
        raise RuntimeError(f"Aucun corps humain détecté dans {video_path.name}.")
    return frames_lm, eff_fps


def generate_demo_landmarks(num_frames: int = 60, fps: float = 30.0) -> tuple[list[np.ndarray], float]:
    """Génère une séquence 3D synthétique réaliste (balancement + salut bras droit) pour tests E2E."""
    frames: list[np.ndarray] = []
    for i in range(num_frames):
        t = (i / max(1, num_frames - 1)) * 2.0 * math.pi
        sway = 0.04 * math.sin(t)
        lm = np.zeros((33, 3), dtype=np.float64)
        # Bassin & torse
        lm[LM_L_HIP] = np.array([0.10 + sway, 0.0, 0.0])
        lm[LM_R_HIP] = np.array([-0.10 + sway, 0.0, 0.0])
        lm[LM_L_SHOULDER] = np.array([0.16 + sway * 1.2, 0.45, 0.0])
        lm[LM_R_SHOULDER] = np.array([-0.16 + sway * 1.2, 0.45, 0.0])
        lm[LM_NOSE] = np.array([sway * 1.3, 0.65, 0.08])
        # Bras gauche relax le long du corps
        lm[LM_L_ELBOW] = np.array([0.24 + sway, 0.22, 0.02])
        lm[LM_L_WRIST] = np.array([0.26 + sway, 0.02, 0.06])
        # Bras droit levé qui fait coucou
        wave = 0.14 * math.sin(2.0 * t)
        lm[LM_R_ELBOW] = np.array([-0.34 + sway, 0.50, 0.06])
        lm[LM_R_WRIST] = np.array([-0.38 + wave + sway, 0.74, 0.10])
        # Jambes ancrées au sol
        lm[LM_L_KNEE] = np.array([0.10 + sway * 0.4, -0.42, 0.02])
        lm[LM_L_ANKLE] = np.array([0.10, -0.82, 0.0])
        lm[LM_L_FOOT] = np.array([0.10, -0.86, 0.14])
        lm[LM_R_KNEE] = np.array([-0.10 + sway * 0.4, -0.42, 0.02])
        lm[LM_R_ANKLE] = np.array([-0.10, -0.82, 0.0])
        lm[LM_R_FOOT] = np.array([-0.10, -0.86, 0.14])
        frames.append(lm)
    return frames, fps


# ---------------------------------------------------------------------------
# Enregistrement dans mixamo_pack.json (catégorie "perso")
# ---------------------------------------------------------------------------

def register_clip_in_mixamo_pack(
    vrma_filename: str,
    clip_id: str,
    label: str,
    duration_ms: int = 12000,
) -> list[str]:
    """Inscrit (ou met à jour) un clip `.vrma` dans la catégorie `perso` des manifestes Lia."""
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
        existing_idx = next((i for i, c in enumerate(clips) if c.get("id") == clip_id or c.get("file") == vrma_filename), None)
        if existing_idx is not None:
            clips[existing_idx] = entry
        else:
            clips.append(entry)
        manifest.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        updated.append(str(manifest))
    return updated


# ---------------------------------------------------------------------------
# Pipeline complet : vidéo / bvh / demo → .bvh → .vrma → Lia
# ---------------------------------------------------------------------------

def convert_video_to_vrma(
    *,
    video_path: str | None = None,
    bvh_path: str | None = None,
    name: str = "clip_perso",
    label: str | None = None,
    target_fps: float = 30.0,
    max_seconds: float = 20.0,
    smooth_alpha: float = 0.35,
    demo: bool = False,
    register_in_pack: bool = True,
) -> dict[str, Any]:
    """Pipeline complet vidéo (ou .bvh ou --demo) → .bvh → .vrma prêt pour Lia."""
    import blender_vrm_factory as bvf

    stem = bvf._safe_stem(name, "clip_perso")
    display_label = (label or stem.replace("_", " ").title()).strip()
    MOCAP_OUT_DIR.mkdir(parents=True, exist_ok=True)

    frames_count = 0
    eff_fps = target_fps

    if bvh_path:
        bvh_file = Path(bvh_path).expanduser().resolve()
        if not bvh_file.is_file():
            raise FileNotFoundError(f"Fichier BVH introuvable : {bvh_file}")
    elif demo:
        lms, eff_fps = generate_demo_landmarks(num_frames=60, fps=target_fps)
        frames_count = len(lms)
        bvh_file = write_bvh_from_landmarks(lms, MOCAP_OUT_DIR / f"{stem}.bvh", fps=eff_fps, smooth_alpha=smooth_alpha)
    elif video_path:
        vpath = Path(video_path).expanduser().resolve()
        lms, eff_fps = extract_pose_landmarks_from_video(vpath, target_fps=target_fps, max_seconds=max_seconds)
        frames_count = len(lms)
        bvh_file = write_bvh_from_landmarks(lms, MOCAP_OUT_DIR / f"{stem}.bvh", fps=eff_fps, smooth_alpha=smooth_alpha)
    else:
        raise ValueError("Spécifie --video <fichier>, --bvh <fichier> ou --demo.")

    # Conversion .bvh → .vrma via Blender 5.2 + VRM Add-on
    vrma_info = bvf.convert_animation_to_vrma(str(bvh_file), name=stem)
    desktop_vrma = Path(vrma_info["vrma_path"])

    # Copie aussi vers le frontend compagnon_ui/public/vrm/animations/
    WEB_ANIM_DIR.mkdir(parents=True, exist_ok=True)
    web_vrma = WEB_ANIM_DIR / desktop_vrma.name
    if desktop_vrma.resolve() != web_vrma.resolve():
        shutil.copy2(desktop_vrma, web_vrma)

    duration_ms = max(4000, int((frames_count / max(1.0, eff_fps)) * 1000)) if frames_count else 12000
    manifests = (
        register_clip_in_mixamo_pack(desktop_vrma.name, stem, display_label, duration_ms=duration_ms)
        if register_in_pack
        else []
    )

    return {
        "ok": True,
        "name": stem,
        "label": display_label,
        "bvh_path": str(bvh_file),
        "vrma_desktop_path": str(desktop_vrma),
        "vrma_web_path": str(web_vrma),
        "vrma_size_kb": vrma_info.get("vrma_size_kb"),
        "bones": vrma_info.get("bones"),
        "frames": frames_count,
        "fps": round(eff_fps, 2),
        "manifests_updated": manifests,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Pipeline local Vidéo → .bvh → .vrma pour Lia (LBG Studios)")
    src_grp = parser.add_mutually_exclusive_group(required=True)
    src_grp.add_argument("--video", help="Chemin d'une vidéo libre/perso (.mp4, .mov, .webm)")
    src_grp.add_argument("--bvh", help="Chemin d'un fichier .bvh existant à convertir en .vrma")
    src_grp.add_argument("--demo", action="store_true", help="Génère un clip synthétique de démonstration (2s)")
    parser.add_argument("--name", required=True, help="Identifiant du clip (ex: ma_danse_perso)")
    parser.add_argument("--label", default="", help="Nom lisible affiché dans Lia")
    parser.add_argument("--fps", type=float, default=30.0, help="Fréquence cible (défaut: 30)")
    parser.add_argument("--max-seconds", type=float, default=20.0, help="Durée max analysée en secondes (défaut: 20)")
    parser.add_argument("--smooth", type=float, default=0.35, help="Facteur de lissage EMA 0.05..1.0 (défaut: 0.35)")
    parser.add_argument("--no-register", action="store_true", help="Ne pas inscrire dans mixamo_pack.json")
    args = parser.parse_args()

    res = convert_video_to_vrma(
        video_path=args.video,
        bvh_path=args.bvh,
        name=args.name,
        label=args.label or None,
        target_fps=args.fps,
        max_seconds=args.max_seconds,
        smooth_alpha=args.smooth,
        demo=args.demo,
        register_in_pack=not args.no_register,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
