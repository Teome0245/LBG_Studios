#!/usr/bin/env python3
"""cmu_bvh_to_vrma.py — Import & conversion en lot de danses libres CMU MoCap (.bvh) → .vrma VRM 1.0 pour Lia.

Source : CMU Graphics Lab Motion Capture Database (portage BVH cgspeed / Bruce Hahne,
miroir https://github.com/una-dinosauria/cmu-mocap) — gratuit et utilisable commercialement
(hors revente directe des données brutes).

Usage :
  # Importer le pack par défaut (10 danses variées) :
  packages/cortex/.venv/bin/python tools/studio_content_engine/cmu_bvh_to_vrma.py --pack default

  # Convertir un .bvh local spécifique :
  packages/cortex/.venv/bin/python tools/studio_content_engine/cmu_bvh_to_vrma.py \
      --bvh /chemin/danse.bvh --name ma_danse_cmu --label "Ma Danse (CMU)"
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import struct
import sys
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from mmd_vmd_to_vrma import (  # noqa: E402
    DESKTOP_ANIM_DIR,
    VRM_REST_NODES,
    WEB_ANIM_DIR,
    _mat_to_q,
    _q_conj,
    _q_from_axis_angle,
    _q_mul,
    _q_norm,
    _q_to_mat,
    _safe_stem,
    _update_manifest_json,
)

CMU_RAW_BASE = "https://raw.githubusercontent.com/una-dinosauria/cmu-mocap/master/data"
CMU_CACHE_DIR = CURRENT_DIR / "assets" / "cmu_bvh"
CMU_CATEGORY_MANIFEST = "Danses Libres CMU 💃"

# Pack par défaut : 10 danses libres CMU variées (moderne, ballet, salsa, lambada, charleston, breakdance)
DEFAULT_CMU_PACK: list[dict[str, str]] = [
    {"sub": "005", "file": "05_02.bvh", "name": "cmu_modern_pirouette", "label": "Moderne · Pirouette (CMU)"},
    {"sub": "005", "file": "05_03.bvh", "name": "cmu_arabesque_turn", "label": "Moderne · Arabesque (CMU)"},
    {"sub": "005", "file": "05_11.bvh", "name": "cmu_modern_steps", "label": "Moderne · Pas & Tour (CMU)"},
    {"sub": "055", "file": "55_01.bvh", "name": "cmu_whirl_dance", "label": "Danse · Tourbillon (CMU)"},
    {"sub": "055", "file": "55_02.bvh", "name": "cmu_lambada", "label": "Lambada (CMU)"},
    {"sub": "060", "file": "60_01.bvh", "name": "cmu_salsa_lead", "label": "Salsa · Solo 1 (CMU)"},
    {"sub": "061", "file": "61_01.bvh", "name": "cmu_salsa_follow", "label": "Salsa · Solo 2 (CMU)"},
    {"sub": "090", "file": "90_28.bvh", "name": "cmu_breakdance", "label": "Breakdance (CMU)"},
    {"sub": "093", "file": "93_04.bvh", "name": "cmu_charleston_female", "label": "Charleston (CMU)"},
    {"sub": "093", "file": "93_08.bvh", "name": "cmu_charleston_fancy", "label": "Charleston Fancy (CMU)"},
]


# ---------------------------------------------------------------------------
# 1. Téléchargement & cache BVH CMU
# ---------------------------------------------------------------------------

def download_cmu_bvh(sub_dir: str, filename: str, cache_dir: Path = CMU_CACHE_DIR) -> Path:
    """Télécharge un .bvh depuis una-dinosauria/cmu-mocap avec cache disque."""
    target_dir = cache_dir / sub_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    local_path = target_dir / filename
    if local_path.is_file() and local_path.stat().st_size > 200:
        return local_path

    url = f"{CMU_RAW_BASE}/{sub_dir}/{filename}"
    req = urllib.request.Request(url, headers={"User-Agent": "LBG-Studios-CMU-Importer/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()
    if len(data) < 200 or b"HIERARCHY" not in data[:256]:
        raise ValueError(f"Contenu BVH invalide reçu depuis {url}")
    local_path.write_bytes(data)
    return local_path


# ---------------------------------------------------------------------------
# 2. Parseur BVH complet (HIERARCHY + MOTION)
# ---------------------------------------------------------------------------

def _rot_x(deg: float) -> np.ndarray:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float64)


def _rot_y(deg: float) -> np.ndarray:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)


def _rot_z(deg: float) -> np.ndarray:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def _rot_between(v_from: np.ndarray, v_to: np.ndarray) -> np.ndarray:
    """Quaternion minimal alignant v_from sur v_to."""
    a = v_from / max(float(np.linalg.norm(v_from)), 1e-8)
    b = v_to / max(float(np.linalg.norm(v_to)), 1e-8)
    dot = float(np.clip(np.dot(a, b), -1.0, 1.0))
    if dot > 0.999999:
        return np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float64)
    if dot < -0.999999:
        ortho = np.array([1.0, 0.0, 0.0]) if abs(a[0]) < 0.9 else np.array([0.0, 0.0, 1.0])
        axis = np.cross(a, ortho)
        return _q_from_axis_angle(tuple(axis.tolist()), 180.0)
    axis = np.cross(a, b)
    s = float(np.linalg.norm(axis))
    if s < 1e-8:
        return np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float64)
    ang_deg = math.degrees(math.acos(dot))
    return _q_from_axis_angle(tuple((axis / s).tolist()), ang_deg)


def parse_bvh(bvh_path: Path) -> dict[str, Any]:
    """Parse un fichier .bvh et retourne joints (offsets/canaux), frame_time et frames."""
    text = bvh_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    joints: dict[str, dict[str, Any]] = {}
    stack: list[str] = []
    channel_cursor = 0
    motion_start = -1
    in_end_site = False

    for idx, raw_line in enumerate(lines):
        line = raw_line.strip()
        if not line:
            continue
        if line == "MOTION":
            motion_start = idx + 1
            break
        parts = line.split()
        head = parts[0]
        if head in ("ROOT", "JOINT"):
            jname = parts[1]
            parent = stack[-1] if stack else None
            joints[jname] = {
                "name": jname,
                "parent": parent,
                "offset": np.zeros(3, dtype=np.float64),
                "channels": [],
                "start_col": channel_cursor,
            }
            stack.append(jname)
            in_end_site = False
        elif head == "End" and len(parts) > 1 and parts[1] == "Site":
            in_end_site = True
            stack.append("__END_SITE__")
        elif head == "}":
            if stack:
                popped = stack.pop()
                if popped == "__END_SITE__":
                    in_end_site = False
        elif head == "OFFSET" and not in_end_site and stack:
            joints[stack[-1]]["offset"] = np.array(
                [float(parts[1]), float(parts[2]), float(parts[3])], dtype=np.float64
            )
        elif head == "CHANNELS" and not in_end_site and stack:
            cnt = int(parts[1])
            chans = parts[2 : 2 + cnt]
            joints[stack[-1]]["channels"] = chans
            joints[stack[-1]]["start_col"] = channel_cursor
            channel_cursor += cnt

    if motion_start < 0:
        raise ValueError(f"Section MOTION absente dans {bvh_path}")

    frame_time = 1.0 / 120.0
    data_start = motion_start
    for idx in range(motion_start, min(len(lines), motion_start + 10)):
        s = lines[idx].strip()
        if s.startswith("Frame Time:"):
            frame_time = float(s.split(":", 1)[1].strip())
            data_start = idx + 1
            break

    rows: list[list[float]] = []
    for raw_line in lines[data_start:]:
        s = raw_line.strip()
        if not s:
            continue
        vals = [float(x) for x in s.split()]
        if len(vals) >= channel_cursor:
            rows.append(vals[:channel_cursor])

    if not rows:
        raise ValueError(f"Aucune frame valide dans {bvh_path}")

    return {
        "joints": joints,
        "frame_time": frame_time,
        "src_fps": round(1.0 / max(frame_time, 1e-6), 3),
        "frames": np.asarray(rows, dtype=np.float64),
    }


def _joint_quats(parsed: dict[str, Any], jname: str, frame_indices: np.ndarray) -> np.ndarray:
    """Extrait la séquence de quaternions XYZW locaux pour un joint BVH donné."""
    n = len(frame_indices)
    out = np.tile(np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float64), (n, 1))
    jinfo = parsed["joints"].get(jname)
    if not jinfo:
        return out
    chans: list[str] = jinfo["channels"]
    col0: int = jinfo["start_col"]
    rot_cols = [(i, c) for i, c in enumerate(chans) if c.endswith("rotation")]
    if not rot_cols:
        return out

    data = parsed["frames"]
    for out_i, f_idx in enumerate(frame_indices):
        row = data[f_idx]
        mat = np.eye(3, dtype=np.float64)
        for offset_c, cname in rot_cols:
            ang = float(row[col0 + offset_c])
            if cname == "Xrotation":
                mat = mat @ _rot_x(ang)
            elif cname == "Yrotation":
                mat = mat @ _rot_y(ang)
            elif cname == "Zrotation":
                mat = mat @ _rot_z(ang)
        out[out_i] = _mat_to_q(mat)
    return out


def _root_positions(parsed: dict[str, Any], root_name: str, frame_indices: np.ndarray) -> np.ndarray:
    n = len(frame_indices)
    out = np.zeros((n, 3), dtype=np.float64)
    jinfo = parsed["joints"].get(root_name)
    if not jinfo:
        return out
    chans: list[str] = jinfo["channels"]
    col0: int = jinfo["start_col"]
    pos_map = {c: col0 + i for i, c in enumerate(chans) if c.endswith("position")}
    data = parsed["frames"]
    for out_i, f_idx in enumerate(frame_indices):
        row = data[f_idx]
        out[out_i, 0] = float(row[pos_map["Xposition"]]) if "Xposition" in pos_map else 0.0
        out[out_i, 1] = float(row[pos_map["Yposition"]]) if "Yposition" in pos_map else 0.0
        out[out_i, 2] = float(row[pos_map["Zposition"]]) if "Zposition" in pos_map else 0.0
    return out


# ---------------------------------------------------------------------------
# 3. Conversion BVH CMU -> .vrma VRM 1.0
# ---------------------------------------------------------------------------

def _ema_zero_phase(arr: np.ndarray, alpha: float = 0.35) -> np.ndarray:
    """Lissage EMA zéro-phase (passe avant + passe arrière)."""
    if len(arr) < 2:
        return arr.copy()
    fwd = arr.copy()
    for i in range(1, len(fwd)):
        fwd[i] = alpha * arr[i] + (1.0 - alpha) * fwd[i - 1]
    bwd = fwd.copy()
    for i in range(len(bwd) - 2, -1, -1):
        bwd[i] = alpha * fwd[i] + (1.0 - alpha) * bwd[i + 1]
    return bwd


def _compute_fk_floor_hips_y(bone_quats: dict[str, np.ndarray], frame_count: int) -> np.ndarray:
    """Calcule la hauteur de bassin Y ancrant le pied le plus bas au sol (Y=0) par FK."""
    l_hip_off = np.array([0.09, -0.04, 0.0], dtype=np.float64)
    r_hip_off = np.array([-0.09, -0.04, 0.0], dtype=np.float64)
    thigh_v = np.array([0.0, -0.40, 0.0], dtype=np.float64)
    shin_v = np.array([0.0, -0.40, 0.0], dtype=np.float64)
    sole_v = np.array([0.0, -0.06, 0.0], dtype=np.float64)
    toe_v = np.array([0.0, -0.06, 0.12], dtype=np.float64)

    lowest_rel_y = np.zeros(frame_count, dtype=np.float64)
    for f in range(frame_count):
        m_hips = _q_to_mat(bone_quats["hips"][f])

        # Jambe gauche
        m_lu = m_hips @ _q_to_mat(bone_quats["leftUpperLeg"][f])
        m_ll = m_lu @ _q_to_mat(bone_quats["leftLowerLeg"][f])
        m_lf = m_ll @ _q_to_mat(bone_quats["leftFoot"][f])
        p_l_ankle = m_hips @ l_hip_off + m_lu @ thigh_v + m_ll @ shin_v
        p_l_sole = p_l_ankle + m_lf @ sole_v
        p_l_toe = p_l_ankle + m_lf @ toe_v

        # Jambe droite
        m_ru = m_hips @ _q_to_mat(bone_quats["rightUpperLeg"][f])
        m_rl = m_ru @ _q_to_mat(bone_quats["rightLowerLeg"][f])
        m_rf = m_rl @ _q_to_mat(bone_quats["rightFoot"][f])
        p_r_ankle = m_hips @ r_hip_off + m_ru @ thigh_v + m_rl @ shin_v
        p_r_sole = p_r_ankle + m_rf @ sole_v
        p_r_toe = p_r_ankle + m_rf @ toe_v

        lowest_rel_y[f] = min(
            float(p_l_sole[1]),
            float(p_l_toe[1]),
            float(p_r_sole[1]),
            float(p_r_toe[1]),
        )

    return np.clip(-lowest_rel_y, 0.42, 0.94)


def bvh_to_vrma(
    bvh_path: Path,
    out_vrma_path: Path,
    name: str = "cmu_dance",
    target_fps: float = 30.0,
    max_seconds: float = 24.0,
    pos_scale: float = 0.056444,
) -> dict[str, Any]:
    """Convertit un .bvh MotionBuilder CMU en .vrma VRM 1.0 (VRMC_vrm_animation)."""
    parsed = parse_bvh(bvh_path)
    total_src = len(parsed["frames"])
    src_fps = 1.0 / max(parsed["frame_time"], 1e-6)
    step = max(1, round(src_fps / target_fps))
    eff_fps = src_fps / step
    max_out_frames = max(2, int(max_seconds * eff_fps))

    # Ignorer la frame 0 synthétique en T-pose si présente dans le BVH CMU
    start_src = 0
    if total_src > 5:
        probe_idx = np.array([0, 1], dtype=np.int64)
        qh_probe = _joint_quats(parsed, "Hips", probe_idx)
        ql_probe = _joint_quats(parsed, "LeftArm", probe_idx)
        ang_h0 = math.degrees(2.0 * math.acos(min(1.0, abs(float(qh_probe[0, 3])))))
        ang_h1 = math.degrees(2.0 * math.acos(min(1.0, abs(float(qh_probe[1, 3])))))
        ang_a0 = math.degrees(2.0 * math.acos(min(1.0, abs(float(ql_probe[0, 3])))))
        ang_a1 = math.degrees(2.0 * math.acos(min(1.0, abs(float(ql_probe[1, 3])))))
        if ang_h0 < 0.5 and (ang_h1 > 2.0 or abs(ang_a1 - ang_a0) > 2.0):
            start_src = 1

    frame_indices = np.arange(start_src, total_src, step, dtype=np.int64)[:max_out_frames]
    frame_count = len(frame_indices)
    joints = parsed["joints"]

    def _q(jname: str) -> np.ndarray:
        return _joint_quats(parsed, jname, frame_indices)

    def _mul_seq(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        return np.array([_q_mul(a[i], b[i]) for i in range(frame_count)], dtype=np.float64)

    def _conj_seq(q_arr: np.ndarray, q_rest: np.ndarray) -> np.ndarray:
        q_inv = _q_conj(q_rest)
        return np.array([_q_mul(q_inv, _q_mul(q_arr[i], q_rest)) for i in range(frame_count)], dtype=np.float64)

    # Pose de repos des jambes CMU (~20° d'ouverture) -> conjugaison vers VRM T-pose vertical (0, -1, 0)
    down = np.array([0.0, -1.0, 0.0], dtype=np.float64)
    l_leg_off = joints.get("LeftLeg", {}).get("offset", down)
    r_leg_off = joints.get("RightLeg", {}).get("offset", down)
    q_leg_rest_l = _rot_between(down, l_leg_off)
    q_leg_rest_r = _rot_between(down, r_leg_off)

    # Hips : alignement du yaw moyen (ou initial) vers +Z caméra
    raw_hips_pos = _root_positions(parsed, "Hips", frame_indices) * pos_scale
    q_hips_raw = _q("Hips")

    fwds = np.array([_q_to_mat(q_hips_raw[i]) @ np.array([0.0, 0.0, 1.0]) for i in range(frame_count)])
    mean_fx = float(np.mean(fwds[:, 0]))
    mean_fz = float(np.mean(fwds[:, 2]))
    if math.hypot(mean_fx, mean_fz) >= 0.15:
        yaw0_deg = math.degrees(math.atan2(mean_fx, mean_fz))
    else:
        yaw0_deg = math.degrees(math.atan2(float(fwds[0, 0]), float(fwds[0, 2])))
    q_yaw_fix = _q_from_axis_angle((0.0, 1.0, 0.0), -yaw0_deg)
    mat_yaw_fix = _q_to_mat(q_yaw_fix)

    p0_xz = np.array([raw_hips_pos[0, 0], 0.0, raw_hips_pos[0, 2]], dtype=np.float64)
    hips_translations = np.zeros((frame_count, 3), dtype=np.float64)
    q_hips = np.zeros((frame_count, 4), dtype=np.float64)
    for i in range(frame_count):
        delta = raw_hips_pos[i] - p0_xz
        rot_delta = mat_yaw_fix @ delta
        hips_translations[i] = np.array([rot_delta[0], raw_hips_pos[i, 1], rot_delta[2]], dtype=np.float64)
        q_hips[i] = _q_mul(q_yaw_fix, q_hips_raw[i])

    bone_quats: dict[str, np.ndarray] = {
        bname: np.tile(np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float64), (frame_count, 1))
        for bname, _, _ in VRM_REST_NODES
    }
    bone_quats["hips"] = q_hips
    bone_quats["spine"] = _mul_seq(_q("LowerBack"), _q("Spine"))
    bone_quats["chest"] = _q("Spine1")
    bone_quats["neck"] = _mul_seq(_q("Neck"), _q("Neck1"))
    bone_quats["head"] = _q("Head")

    bone_quats["leftShoulder"] = _q("LeftShoulder")
    bone_quats["leftUpperArm"] = _q("LeftArm")
    bone_quats["leftLowerArm"] = _q("LeftForeArm")
    bone_quats["leftHand"] = _q("LeftHand")

    bone_quats["rightShoulder"] = _q("RightShoulder")
    bone_quats["rightUpperArm"] = _q("RightArm")
    bone_quats["rightLowerArm"] = _q("RightForeArm")
    bone_quats["rightHand"] = _q("RightHand")

    # Jambes conjuguées depuis la pose A-écartée CMU vers VRM T-pose
    q_l_upleg_raw = _mul_seq(_q("LHipJoint"), _q("LeftUpLeg"))
    q_r_upleg_raw = _mul_seq(_q("RHipJoint"), _q("RightUpLeg"))
    bone_quats["leftUpperLeg"] = np.array([_q_mul(q_l_upleg_raw[i], q_leg_rest_l) for i in range(frame_count)])
    bone_quats["leftLowerLeg"] = _conj_seq(_q("LeftLeg"), q_leg_rest_l)
    bone_quats["leftFoot"] = _conj_seq(_q("LeftFoot"), q_leg_rest_l)
    bone_quats["leftToes"] = _conj_seq(_q("LeftToeBase"), q_leg_rest_l)

    bone_quats["rightUpperLeg"] = np.array([_q_mul(q_r_upleg_raw[i], q_leg_rest_r) for i in range(frame_count)])
    bone_quats["rightLowerLeg"] = _conj_seq(_q("RightLeg"), q_leg_rest_r)
    bone_quats["rightFoot"] = _conj_seq(_q("RightFoot"), q_leg_rest_r)
    bone_quats["rightToes"] = _conj_seq(_q("RightToeBase"), q_leg_rest_r)

    # Ancrage FK au sol : pied le plus bas posé à Y=0 + préservation des sauts/rebonds positifs
    fk_floor_y = _ema_zero_phase(_compute_fk_floor_hips_y(bone_quats, frame_count), alpha=0.35)
    raw_y = raw_hips_pos[:, 1]
    raw_y_med = float(np.median(raw_y))
    jump_lift = np.clip(raw_y - raw_y_med, 0.0, 0.18)
    hips_translations[:, 1] = np.maximum(fk_floor_y, fk_floor_y + jump_lift)

    # Continuité de signe pour éviter tout retournement SLERP
    for bname, q_arr in bone_quats.items():
        q_arr[0] = _q_norm(q_arr[0])
        for i in range(1, frame_count):
            q_arr[i] = _q_norm(q_arr[i])
            if float(np.dot(q_arr[i - 1], q_arr[i])) < 0.0:
                q_arr[i] = -q_arr[i]

    # Construction GLB VRMC_vrm_animation v1.0
    stem = _safe_stem(name, "cmu_dance")
    nodes: list[dict[str, Any]] = [
        {
            "name": stem,
            "translation": [0.0, 0.0, 0.0],
            "rotation": [0.0, 0.0, 0.0, 1.0],
            "scale": [1.0, 1.0, 1.0],
            "children": [],
        }
    ]
    node_idx_by_name: dict[str, int] = {}
    for bname, parent_name, rest_t in VRM_REST_NODES:
        idx = len(nodes)
        node_idx_by_name[bname] = idx
        nodes.append(
            {
                "name": bname,
                "translation": [float(rest_t[0]), float(rest_t[1]), float(rest_t[2])],
                "rotation": [0.0, 0.0, 0.0, 1.0],
            }
        )
        parent_idx = 0 if parent_name is None else node_idx_by_name[parent_name]
        nodes[parent_idx].setdefault("children", []).append(idx)

    human_bones = {bname: {"node": idx} for bname, idx in node_idx_by_name.items()}

    bin_payload = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []

    def _append_bin(raw_bytes: bytes, comp_type: int, count: int, acc_type: str, min_v=None, max_v=None) -> int:
        offset = len(bin_payload)
        bin_payload.extend(raw_bytes)
        while len(bin_payload) % 4 != 0:
            bin_payload.append(0)
        bv_idx = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(raw_bytes)})
        acc: dict[str, Any] = {
            "bufferView": bv_idx,
            "byteOffset": 0,
            "componentType": comp_type,
            "count": count,
            "type": acc_type,
        }
        if min_v is not None:
            acc["min"] = min_v
        if max_v is not None:
            acc["max"] = max_v
        acc_idx = len(accessors)
        accessors.append(acc)
        return acc_idx

    timestamps = np.arange(frame_count, dtype=np.float32) / np.float32(eff_fps)
    time_acc = _append_bin(
        timestamps.tobytes(),
        5126,
        frame_count,
        "SCALAR",
        min_v=[float(timestamps[0])],
        max_v=[float(timestamps[-1])],
    )

    samplers: list[dict[str, Any]] = []
    channels: list[dict[str, Any]] = []

    hips_trans_f32 = hips_translations.astype(np.float32)
    if not np.all(np.isfinite(hips_trans_f32)):
        raise ValueError("NaN/Inf détectés dans translation hips")
    trans_acc = _append_bin(hips_trans_f32.tobytes(), 5126, frame_count, "VEC3")
    samplers.append({"input": time_acc, "output": trans_acc, "interpolation": "LINEAR"})
    channels.append({"sampler": 0, "target": {"node": node_idx_by_name["hips"], "path": "translation"}})

    for bname, idx in node_idx_by_name.items():
        q_arr = bone_quats[bname].astype(np.float32)
        if not np.all(np.isfinite(q_arr)):
            raise ValueError(f"NaN/Inf détectés dans rotation de {bname}")
        q_acc = _append_bin(q_arr.tobytes(), 5126, frame_count, "VEC4")
        s_idx = len(samplers)
        samplers.append({"input": time_acc, "output": q_acc, "interpolation": "LINEAR"})
        channels.append({"sampler": s_idx, "target": {"node": idx, "path": "rotation"}})

    gltf: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "LBG Studios CMU BVH to VRMA 1.0"},
        "extensionsUsed": ["VRMC_vrm_animation"],
        "extensions": {
            "VRMC_vrm_animation": {
                "specVersion": "1.0",
                "humanoid": {"humanBones": human_bones},
            }
        },
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "animations": [{"name": stem, "channels": channels, "samplers": samplers}],
        "buffers": [{"byteLength": len(bin_payload)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }

    json_bytes = json.dumps(gltf, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_payload)
    out_vrma_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_vrma_path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, total_len))
        f.write(struct.pack("<I4s", len(json_bytes), b"JSON"))
        f.write(json_bytes)
        f.write(struct.pack("<I4s", len(bin_payload), b"BIN\x00"))
        f.write(bin_payload)

    return {
        "vrma_path": str(out_vrma_path),
        "vrma_size_kb": round(out_vrma_path.stat().st_size / 1024.0, 1),
        "bones": len(human_bones),
        "frames": frame_count,
        "fps": round(eff_fps, 2),
        "duration_s": round((frame_count - 1) / eff_fps, 3),
        "yaw0_deg": round(yaw0_deg, 1),
    }


def deploy_cmu_clip(
    bvh_path: Path,
    *,
    name: str,
    label: str,
    max_seconds: float = 24.0,
    register: bool = True,
) -> dict[str, Any]:
    """Convertit un .bvh CMU et l'installe dans desktop + web + manifestes de Lia."""
    stem = _safe_stem(name, "cmu_dance")
    vrma_filename = f"{stem}.vrma"
    DESKTOP_ANIM_DIR.mkdir(parents=True, exist_ok=True)
    WEB_ANIM_DIR.mkdir(parents=True, exist_ok=True)

    desktop_vrma = DESKTOP_ANIM_DIR / vrma_filename
    web_vrma = WEB_ANIM_DIR / vrma_filename

    conv = bvh_to_vrma(bvh_path, desktop_vrma, name=stem, max_seconds=max_seconds)
    shutil.copy2(desktop_vrma, web_vrma)

    manifests: list[str] = []
    if register:
        try:
            from video_to_vrma import register_clip_in_mixamo_pack

            duration_ms = max(4000, int(conv["duration_s"] * 1000))
            manifests.extend(register_clip_in_mixamo_pack(vrma_filename, stem, label, duration_ms=duration_ms))
        except Exception:
            pass
        manifests.extend(_update_manifest_json(vrma_filename, category=CMU_CATEGORY_MANIFEST))

    return {
        "ok": True,
        "name": stem,
        "label": label,
        "bvh_path": str(bvh_path),
        "vrma_desktop_path": str(desktop_vrma),
        "vrma_web_path": str(web_vrma),
        "manifests_updated": manifests,
        **conv,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Importe des danses libres CMU MoCap (.bvh) en .vrma pour Lia")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pack", choices=("default",), help="Importe le pack curé de 10 danses libres CMU")
    mode.add_argument("--bvh", help="Chemin local d'un fichier .bvh CMU")
    parser.add_argument("--name", default="", help="Identifiant du clip (requis avec --bvh)")
    parser.add_argument("--label", default="", help="Nom affiché dans Lia")
    parser.add_argument("--max-seconds", type=float, default=24.0, help="Durée max par clip (défaut 24s)")
    parser.add_argument("--no-register", action="store_true", help="Ne pas modifier les manifestes")
    args = parser.parse_args()

    if args.pack == "default":
        results: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        for item in DEFAULT_CMU_PACK:
            try:
                bvh_path = download_cmu_bvh(item["sub"], item["file"])
                res = deploy_cmu_clip(
                    bvh_path,
                    name=item["name"],
                    label=item["label"],
                    max_seconds=args.max_seconds,
                    register=not args.no_register,
                )
                results.append(res)
            except Exception as exc:
                errors.append({"name": item["name"], "file": f"{item['sub']}/{item['file']}", "error": str(exc)})
        summary = {
            "ok": len(results) > 0 and len(errors) <= 2,
            "license": "CMU MoCap + cgspeed BVH (libre, usage commercial autorisé hors revente brute)",
            "imported_count": len(results),
            "error_count": len(errors),
            "clips": [
                {
                    "name": r["name"],
                    "label": r["label"],
                    "duration_s": r["duration_s"],
                    "frames": r["frames"],
                    "size_kb": r["vrma_size_kb"],
                    "yaw0_deg": r["yaw0_deg"],
                }
                for r in results
            ],
            "errors": errors,
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0 if summary["ok"] else 1

    if not args.name:
        raise ValueError("--name est requis avec --bvh")
    bvh_path = Path(args.bvh).expanduser().resolve()
    res = deploy_cmu_clip(
        bvh_path,
        name=args.name,
        label=args.label or args.name.replace("_", " ").title(),
        max_seconds=args.max_seconds,
        register=not args.no_register,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
