#!/usr/bin/env python3
"""mmd_vmd_to_vrma.py — Téléchargement Mega public, extraction et conversion MMD (.vmd) → VRM 1.0 (.vrma) pour Lia.

100 % autonome (stdlib + numpy + cryptography). Supporte :
  - Téléchargement direct de liens Mega publics (#file_id#key) avec déchiffrement AES-128-CTR en streaming.
  - Extraction d'archives (.zip avec mot de passe via unzip / bsdtar / zipfile) ou lecture directe d'un .vmd.
  - Parseur binaire VMD complet (keyframes os + morphs) et détection automatique IK vs FK des jambes.
  - Retargeting MMD (LH) → VRM 1.0 (RH) avec solveur IK analytique 2-bones pour les jambes (`左足ＩＫ`/`右足ＩＫ`)
    et export GLB binaire `VRMC_vrm_animation` v1.0 prêt pour Three-VRM (`vrm_pet.js`).
  - Déploiement automatique dans `compagnon-desktop` + `compagnon_ui` + `mixamo_pack.json` + `manifest.json`.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import re
import shutil
import struct
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

CURRENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = CURRENT_DIR.parent.parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

DESKTOP_ANIM_DIR = REPO_ROOT / "packages" / "compagnon-desktop" / "overlay" / "vrm" / "animations"
WEB_ANIM_DIR = REPO_ROOT / "packages" / "cortex" / "compagnon_ui" / "public" / "vrm" / "animations"
DEFAULT_VMD_ASSETS_DIR = CURRENT_DIR / "assets" / "vmd"

# Hiérarchie canonique VRM 1.0 (rest pose en T-pose Y-up RH : +X gauche, +Y haut, +Z avant)
VRM_REST_NODES: list[tuple[str, str | None, tuple[float, float, float]]] = [
    ("hips", None, (0.0, 0.90, 0.0)),
    ("spine", "hips", (0.0, 0.10, 0.0)),
    ("chest", "spine", (0.0, 0.14, 0.0)),
    ("upperChest", "chest", (0.0, 0.14, 0.0)),
    ("neck", "upperChest", (0.0, 0.12, 0.0)),
    ("head", "neck", (0.0, 0.08, 0.0)),
    ("leftShoulder", "upperChest", (0.04, 0.08, 0.0)),
    ("leftUpperArm", "leftShoulder", (0.10, 0.0, 0.0)),
    ("leftLowerArm", "leftUpperArm", (0.24, 0.0, 0.0)),
    ("leftHand", "leftLowerArm", (0.22, 0.0, 0.0)),
    ("rightShoulder", "upperChest", (-0.04, 0.08, 0.0)),
    ("rightUpperArm", "rightShoulder", (-0.10, 0.0, 0.0)),
    ("rightLowerArm", "rightUpperArm", (-0.24, 0.0, 0.0)),
    ("rightHand", "rightLowerArm", (-0.22, 0.0, 0.0)),
    ("leftUpperLeg", "hips", (0.09, -0.04, 0.0)),
    ("leftLowerLeg", "leftUpperLeg", (0.0, -0.40, 0.0)),
    ("leftFoot", "leftLowerLeg", (0.0, -0.40, 0.0)),
    ("leftToes", "leftFoot", (0.0, -0.06, 0.12)),
    ("rightUpperLeg", "hips", (-0.09, -0.04, 0.0)),
    ("rightLowerLeg", "rightUpperLeg", (0.0, -0.40, 0.0)),
    ("rightFoot", "rightLowerLeg", (0.0, -0.40, 0.0)),
    ("rightToes", "rightFoot", (0.0, -0.06, 0.12)),
]

# Doigts optionnels (ajoutés uniquement si présents dans le VMD)
FINGER_DEFS: list[tuple[str, str, str, tuple[float, float, float]]] = [
    ("leftThumbMetacarpal", "leftHand", "左親指０", (0.02, -0.01, 0.02)),
    ("leftThumbProximal", "leftThumbMetacarpal", "左親指１", (0.02, 0.0, 0.01)),
    ("leftThumbDistal", "leftThumbProximal", "左親指２", (0.02, 0.0, 0.01)),
    ("leftIndexProximal", "leftHand", "左人指１", (0.07, 0.0, 0.02)),
    ("leftIndexIntermediate", "leftIndexProximal", "左人指２", (0.03, 0.0, 0.0)),
    ("leftIndexDistal", "leftIndexIntermediate", "左人指３", (0.02, 0.0, 0.0)),
    ("leftMiddleProximal", "leftHand", "左中指１", (0.075, 0.0, 0.0)),
    ("leftMiddleIntermediate", "leftMiddleProximal", "左中指２", (0.035, 0.0, 0.0)),
    ("leftMiddleDistal", "leftMiddleIntermediate", "左中指３", (0.02, 0.0, 0.0)),
    ("leftRingProximal", "leftHand", "左薬指１", (0.07, 0.0, -0.015)),
    ("leftRingIntermediate", "leftRingProximal", "左薬指２", (0.03, 0.0, 0.0)),
    ("leftRingDistal", "leftRingIntermediate", "左薬指３", (0.02, 0.0, 0.0)),
    ("leftLittleProximal", "leftHand", "左小指１", (0.065, 0.0, -0.03)),
    ("leftLittleIntermediate", "leftLittleProximal", "左小指２", (0.025, 0.0, 0.0)),
    ("leftLittleDistal", "leftLittleIntermediate", "左小指３", (0.02, 0.0, 0.0)),
    ("rightThumbMetacarpal", "rightHand", "右親指０", (-0.02, -0.01, 0.02)),
    ("rightThumbProximal", "rightThumbMetacarpal", "右親指１", (-0.02, 0.0, 0.01)),
    ("rightThumbDistal", "rightThumbProximal", "右親指２", (-0.02, 0.0, 0.01)),
    ("rightIndexProximal", "rightHand", "右人指１", (-0.07, 0.0, 0.02)),
    ("rightIndexIntermediate", "rightIndexProximal", "右人指２", (-0.03, 0.0, 0.0)),
    ("rightIndexDistal", "rightIndexIntermediate", "右人指３", (-0.02, 0.0, 0.0)),
    ("rightMiddleProximal", "rightHand", "右中指１", (-0.075, 0.0, 0.0)),
    ("rightMiddleIntermediate", "rightMiddleProximal", "右中指２", (-0.035, 0.0, 0.0)),
    ("rightMiddleDistal", "rightMiddleIntermediate", "右中指３", (-0.02, 0.0, 0.0)),
    ("rightRingProximal", "rightHand", "右薬指１", (-0.07, 0.0, -0.015)),
    ("rightRingIntermediate", "rightRingProximal", "右薬指２", (-0.03, 0.0, 0.0)),
    ("rightRingDistal", "rightRingIntermediate", "右薬指３", (-0.02, 0.0, 0.0)),
    ("rightLittleProximal", "rightHand", "右小指１", (-0.065, 0.0, -0.03)),
    ("rightLittleIntermediate", "rightLittleProximal", "右小指２", (-0.025, 0.0, 0.0)),
    ("rightLittleDistal", "rightLittleIntermediate", "右小指３", (-0.02, 0.0, 0.0)),
]


# ---------------------------------------------------------------------------
# Utilitaires mathématiques (quaternions XYZW et matrices 3x3)
# ---------------------------------------------------------------------------

def _b64url_decode(s: str) -> bytes:
    pad = "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode(s + pad)


def _safe_stem(text: str, default: str = "clip") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", (text or "").strip()).strip("_")
    return cleaned or default


def _q_norm(q: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(q))
    if n < 1e-8 or not math.isfinite(n):
        return np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float64)
    return q / n


def _q_mul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    x1, y1, z1, w1 = a
    x2, y2, z2, w2 = b
    return np.array(
        [
            w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
            w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
            w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        ],
        dtype=np.float64,
    )


def _q_conj(q: np.ndarray) -> np.ndarray:
    return np.array([-q[0], -q[1], -q[2], q[3]], dtype=np.float64)


def _q_slerp(q0: np.ndarray, q1: np.ndarray, t: float) -> np.ndarray:
    a = _q_norm(q0)
    b = _q_norm(q1)
    dot = float(np.dot(a, b))
    if dot < 0.0:
        b = -b
        dot = -dot
    if dot > 0.9995:
        return _q_norm(a + t * (b - a))
    theta0 = math.acos(max(-1.0, min(1.0, dot)))
    theta = theta0 * t
    sin0 = math.sin(theta0)
    s0 = math.cos(theta) - dot * math.sin(theta) / sin0
    s1 = math.sin(theta) / sin0
    return _q_norm(s0 * a + s1 * b)


def _q_from_axis_angle(axis: tuple[float, float, float], deg: float) -> np.ndarray:
    rad = math.radians(deg) * 0.5
    s = math.sin(rad)
    c = math.cos(rad)
    ax = np.array(axis, dtype=np.float64)
    n = float(np.linalg.norm(ax))
    if n < 1e-8:
        return np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float64)
    ax /= n
    return np.array([ax[0] * s, ax[1] * s, ax[2] * s, c], dtype=np.float64)


def _q_to_mat(q: np.ndarray) -> np.ndarray:
    x, y, z, w = _q_norm(q)
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return np.array(
        [
            [1.0 - 2.0 * (yy + zz), 2.0 * (xy - wz), 2.0 * (xz + wy)],
            [2.0 * (xy + wz), 1.0 - 2.0 * (xx + zz), 2.0 * (yz - wx)],
            [2.0 * (xz - wy), 2.0 * (yz + wx), 1.0 - 2.0 * (xx + yy)],
        ],
        dtype=np.float64,
    )


def _mat_to_q(m: np.ndarray) -> np.ndarray:
    t = float(m[0, 0] + m[1, 1] + m[2, 2])
    if t > 0.0:
        s = math.sqrt(t + 1.0) * 2.0
        qw = 0.25 * s
        qx = (m[2, 1] - m[1, 2]) / s
        qy = (m[0, 2] - m[2, 0]) / s
        qz = (m[1, 0] - m[0, 1]) / s
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2.0
        qw = (m[2, 1] - m[1, 2]) / s
        qx = 0.25 * s
        qy = (m[0, 1] + m[1, 0]) / s
        qz = (m[0, 2] + m[2, 0]) / s
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2.0
        qw = (m[0, 2] - m[2, 0]) / s
        qx = (m[0, 1] + m[1, 0]) / s
        qy = 0.25 * s
        qz = (m[1, 2] + m[2, 1]) / s
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2.0
        qw = (m[1, 0] - m[0, 1]) / s
        qx = (m[0, 2] + m[2, 0]) / s
        qy = (m[1, 2] + m[2, 1]) / s
        qz = 0.25 * s
    return _q_norm(np.array([qx, qy, qz, qw], dtype=np.float64))


def _mmd_pos_to_vrm(pos: tuple[float, float, float], scale: float = 0.08) -> np.ndarray:
    return np.array([pos[0] * scale, pos[1] * scale, -pos[2] * scale], dtype=np.float64)


def _mmd_quat_to_vrm(q: tuple[float, float, float, float]) -> np.ndarray:
    # MMD (LH: +X left, +Y up, -Z forward) -> VRM 1.0 (RH: +X left, +Y up, +Z forward)
    return _q_norm(np.array([-q[0], -q[1], q[2], q[3]], dtype=np.float64))


# ---------------------------------------------------------------------------
# 1. Téléchargement Mega public + déchiffrement AES-128-CTR
# ---------------------------------------------------------------------------

def _parse_mega_url(url: str) -> tuple[str, str]:
    m = re.search(r"mega\.nz/file/([A-Za-z0-9_-]+)#([A-Za-z0-9_-]+)", url)
    if not m:
        m = re.search(r"mega\.nz/#!([A-Za-z0-9_-]+)!([A-Za-z0-9_-]+)", url)
    if not m:
        raise ValueError(f"URL Mega publique invalide : {url}")
    return m.group(1), m.group(2)


def _decode_mega_attrs(at_b64: str, aes_key: bytes) -> str:
    try:
        enc = _b64url_decode(at_b64)
        cipher = Cipher(algorithms.AES(aes_key), modes.CBC(b"\x00" * 16))
        dec = cipher.decryptor()
        raw = dec.update(enc) + dec.finalize()
        txt = raw.rstrip(b"\x00").decode("utf-8", errors="replace")
        if txt.startswith("MEGA"):
            meta = json.loads(txt[4:])
            name = Path(str(meta.get("n") or "")).name
            if name:
                return name
    except Exception:
        pass
    return "download.zip"


def download_mega_public(url: str, out_dir: Path) -> Path:
    """Télécharge et déchiffre un fichier public Mega sans dépendance externe."""
    file_id, key_b64 = _parse_mega_url(url)
    key_raw = _b64url_decode(key_b64)
    if len(key_raw) < 32:
        raise ValueError(f"Clé Mega trop courte ({len(key_raw)} octets)")
    aes_key = bytes(a ^ b for a, b in zip(key_raw[:16], key_raw[16:32]))
    iv = key_raw[16:24] + b"\x00" * 8

    req = urllib.request.Request(
        "https://g.api.mega.co.nz/cs?id=0",
        data=json.dumps([{"a": "g", "g": 1, "p": file_id}]).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        raise RuntimeError(f"Réponse API Mega inattendue : {payload}")
    info = payload[0]
    if "g" not in info:
        raise RuntimeError(f"API Mega erreur : {info}")

    dl_url = str(info["g"])
    filename = _decode_mega_attrs(str(info.get("at") or ""), aes_key)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / filename

    cipher = Cipher(algorithms.AES(aes_key), modes.CTR(iv))
    decryptor = cipher.decryptor()
    dl_req = urllib.request.Request(dl_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(dl_req, timeout=120) as src, open(out_path, "wb") as dst:
        while True:
            chunk = src.read(65536)
            if not chunk:
                break
            dst.write(decryptor.update(chunk))
        dst.write(decryptor.finalize())

    if not out_path.is_file() or out_path.stat().st_size == 0:
        raise RuntimeError(f"Téléchargement vide : {out_path}")
    return out_path


# ---------------------------------------------------------------------------
# 2. Extraction d'archive (.zip / .vmd direct)
# ---------------------------------------------------------------------------

def extract_archive(archive_path: Path, out_dir: Path, password: str = "") -> list[Path]:
    """Extrait une archive (mot de passe supporté) et retourne la liste des fichiers .vmd trouvés."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if archive_path.suffix.lower() == ".vmd":
        return [archive_path]

    extracted = False
    if zipfile.is_zipfile(archive_path) or archive_path.suffix.lower() == ".zip":
        if shutil.which("unzip"):
            cmd = ["unzip", "-o"]
            if password:
                cmd.extend(["-P", password])
            cmd.extend([str(archive_path), "-d", str(out_dir)])
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode in (0, 1):
                extracted = True
        if not extracted:
            try:
                with zipfile.ZipFile(archive_path, "r") as zf:
                    pwd_bytes = password.encode("utf-8") if password else None
                    zf.extractall(out_dir, pwd=pwd_bytes)
                extracted = True
            except Exception:
                extracted = False

    if not extracted and shutil.which("bsdtar"):
        cmd = ["bsdtar", "-xf", str(archive_path), "-C", str(out_dir)]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            extracted = True

    if not extracted:
        raise RuntimeError(f"Impossible d'extraire {archive_path} (format non supporté ou mot de passe invalide)")

    vmd_files = sorted(p for p in out_dir.rglob("*") if p.is_file() and p.suffix.lower() == ".vmd")
    if not vmd_files:
        raise FileNotFoundError(f"Aucun fichier .vmd trouvé après extraction dans {out_dir}")
    return vmd_files


def pick_main_vmd(vmd_files: list[Path]) -> Path:
    """Choisit le .vmd principal (le plus de keyframes d'os, hors pistes caméra/lip)."""
    scored: list[tuple[int, int, Path]] = []
    for p in vmd_files:
        low = p.name.lower()
        penalty = -1 if any(k in low for k in ("camera", "cam", "lip", "face", "eye", "readme")) else 0
        try:
            with open(p, "rb") as f:
                f.seek(50)
                bone_count = struct.unpack("<I", f.read(4))[0]
        except Exception:
            bone_count = 0
        scored.append((penalty, int(bone_count), p))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return scored[0][2]


# ---------------------------------------------------------------------------
# 3. Parseur binaire VMD
# ---------------------------------------------------------------------------

def parse_vmd(vmd_path: Path) -> dict[str, Any]:
    """Lit un fichier VMD binaire et retourne les pistes d'os triées par frame."""
    data = vmd_path.read_bytes()
    if len(data) < 54:
        raise ValueError(f"Fichier VMD tronqué : {vmd_path}")
    magic = data[:30].split(b"\x00", 1)[0].decode("ascii", errors="replace")
    if not magic.startswith("Vocaloid Motion Data"):
        raise ValueError(f"Signature VMD invalide ({magic!r}) : {vmd_path}")
    model_name = data[30:50].split(b"\x00", 1)[0].decode("shift_jis", errors="replace")
    offset = 50
    bone_count = struct.unpack_from("<I", data, offset)[0]
    offset += 4

    tracks: dict[str, list[tuple[int, tuple[float, float, float], tuple[float, float, float, float]]]] = {}
    max_frame = 0
    for _ in range(bone_count):
        if offset + 111 > len(data):
            break
        raw_name, frame, px, py, pz, qx, qy, qz, qw, _interp = struct.unpack_from(
            "<15sI3f4f64s", data, offset
        )
        offset += 111
        bname = raw_name.split(b"\x00", 1)[0].decode("shift_jis", errors="replace").strip()
        if not bname:
            continue
        tracks.setdefault(bname, []).append((int(frame), (px, py, pz), (qx, qy, qz, qw)))
        if frame > max_frame:
            max_frame = int(frame)

    # Dédupliquer/trier chaque piste par numéro de frame
    clean_tracks: dict[str, list[tuple[int, np.ndarray, np.ndarray]]] = {}
    for bname, kfs in tracks.items():
        kfs.sort(key=lambda k: k[0])
        dedup: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        for frame, pos, quat in kfs:
            dedup[frame] = (_mmd_pos_to_vrm(pos), _mmd_quat_to_vrm(quat))
        clean_tracks[bname] = [(f, p, q) for f, (p, q) in sorted(dedup.items())]

    # Détecter si les jambes ont des pistes FK actives (prioritaires si déjà cuites dans le VMD)
    def _has_active_track(bname: str, angle_thresh_deg: float = 5.0, check_pos: bool = False) -> bool:
        kfs = clean_tracks.get(bname, [])
        if len(kfs) <= 2:
            return False
        cos_thresh = math.cos(math.radians(angle_thresh_deg) * 0.5)
        for _, p, q in kfs:
            if check_pos and float(np.linalg.norm(p)) > 1e-3:
                return True
            if abs(float(q[3])) < cos_thresh:
                return True
        return False

    has_fk_legs = (
        _has_active_track("左ひざ")
        or _has_active_track("右ひざ")
        or _has_active_track("左足")
        or _has_active_track("右足")
    )
    has_ik_legs = _has_active_track("左足ＩＫ", angle_thresh_deg=2.0, check_pos=True) or _has_active_track(
        "右足ＩＫ", angle_thresh_deg=2.0, check_pos=True
    )
    leg_mode = "FK" if has_fk_legs else ("IK" if has_ik_legs else "FK")

    return {
        "magic": magic,
        "model_name": model_name,
        "bone_keyframe_count": bone_count,
        "bone_names": sorted(clean_tracks.keys()),
        "tracks": clean_tracks,
        "max_frame": max_frame,
        "duration_s": round(max_frame / 30.0, 3),
        "leg_mode": leg_mode,
    }


def _sample_track(
    kfs: list[tuple[int, np.ndarray, np.ndarray]] | None,
    frame_count: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Échantillonne une piste (pos, quat) sur frames 0..frame_count-1."""
    pos_out = np.zeros((frame_count, 3), dtype=np.float64)
    quat_out = np.zeros((frame_count, 4), dtype=np.float64)
    quat_out[:, 3] = 1.0
    if not kfs:
        return pos_out, quat_out

    idx = 0
    n = len(kfs)
    for f in range(frame_count):
        while idx + 1 < n and kfs[idx + 1][0] <= f:
            idx += 1
        f0, p0, q0 = kfs[idx]
        if f <= f0 or idx + 1 >= n:
            pos_out[f] = p0
            quat_out[f] = q0
        else:
            f1, p1, q1 = kfs[idx + 1]
            span = max(1, f1 - f0)
            t = (f - f0) / span
            pos_out[f] = (1.0 - t) * p0 + t * p1
            quat_out[f] = _q_slerp(q0, q1, t)
    return pos_out, quat_out


# ---------------------------------------------------------------------------
# 4. Solveur IK analytique 2-bones pour jambes MMD -> VRM 1.0
# ---------------------------------------------------------------------------

def _basis_from_y_and_pole(y_dir: np.ndarray, pole_dir: np.ndarray) -> np.ndarray:
    """Construit une matrice 3x3 orthonormée RH dont l'axe +Y est y_dir et +Z approche pole_dir."""
    yn = float(np.linalg.norm(y_dir))
    y = y_dir / yn if yn > 1e-8 else np.array([0.0, 1.0, 0.0], dtype=np.float64)
    z_proj = pole_dir - np.dot(pole_dir, y) * y
    zn = float(np.linalg.norm(z_proj))
    if zn < 1e-6:
        fallback = np.array([0.0, 0.0, 1.0]) if abs(y[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        z_proj = fallback - np.dot(fallback, y) * y
        zn = float(np.linalg.norm(z_proj))
    z = z_proj / max(zn, 1e-8)
    x = np.cross(y, z)
    xn = float(np.linalg.norm(x))
    x = x / max(xn, 1e-8)
    z = np.cross(x, y)
    return np.column_stack((x, y, z))


def _solve_leg_ik_frame(
    hips_world_pos: np.ndarray,
    hips_world_mat: np.ndarray,
    hip_local_offset: np.ndarray,
    foot_rest_world: np.ndarray,
    ik_offset: np.ndarray,
    ik_rot_world: np.ndarray,
    fk_foot_q: np.ndarray,
    l1: float = 0.40,
    l2: float = 0.40,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Retourne (q_upper_leg, q_lower_leg, q_foot) locaux en VRM 1.0 (sans re-cumuler de FK cuisse/tibia)."""
    hip_world = hips_world_pos + hips_world_mat @ hip_local_offset
    target_world = foot_rest_world + ik_offset

    to_target = target_world - hip_world
    dist = float(np.linalg.norm(to_target))
    max_reach = (l1 + l2) * 0.996
    min_reach = 0.06
    if dist < 1e-6:
        dir_ht = np.array([0.0, -1.0, 0.0], dtype=np.float64)
        dist = min_reach
    else:
        dir_ht = to_target / dist
        dist = max(min_reach, min(max_reach, dist))

    # Pôle du genou vers l'avant (+Z du bassin, légèrement influencé par l'orientation IK du pied)
    pole = hips_world_mat @ np.array([0.0, 0.0, 1.0], dtype=np.float64)
    pole = pole - np.dot(pole, dir_ht) * dir_ht
    pn = float(np.linalg.norm(pole))
    if pn < 1e-5:
        pole = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    else:
        pole /= pn

    # Loi des cosinus pour trouver le genou
    cos_a = max(-1.0, min(1.0, (l1 * l1 + dist * dist - l2 * l2) / (2.0 * l1 * dist)))
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
    knee_world = hip_world + l1 * (cos_a * dir_ht + sin_a * pole)

    thigh_dir = knee_world - hip_world
    shin_dir = (hip_world + dist * dir_ht) - knee_world

    # Dans VRM T-pose, le vecteur de l'os jambe pointe vers -Y -> axe +Y = -dir
    mat_thigh_world = _basis_from_y_and_pole(-thigh_dir, pole)
    mat_shin_world = _basis_from_y_and_pole(-shin_dir, pole)

    q_thigh_local = _mat_to_q(hips_world_mat.T @ mat_thigh_world)
    q_shin_local = _mat_to_q(mat_thigh_world.T @ mat_shin_world)

    # Pied : orientation monde IK combinée à l'éventuelle rotation FK cheville
    mat_foot_world = _q_to_mat(ik_rot_world)
    q_foot_local = _q_mul(_mat_to_q(mat_shin_world.T @ mat_foot_world), fk_foot_q)
    return q_thigh_local, q_shin_local, q_foot_local


# ---------------------------------------------------------------------------
# 5. Conversion VMD -> GLB (.vrma 1.0)
# ---------------------------------------------------------------------------

def vmd_to_vrma(
    vmd_path: Path,
    out_vrma_path: Path,
    name: str = "mmd_dance",
    arm_apose_deg: float = 35.0,
    leg_mode_override: str = "auto",
) -> dict[str, Any]:
    """Convertit un fichier .vmd en .vrma 1.0 standard (VRMC_vrm_animation)."""
    parsed = parse_vmd(vmd_path)
    tracks = parsed["tracks"]
    max_frame = max(1, int(parsed["max_frame"]))
    frame_count = max_frame + 1
    fps = 30.0
    leg_mode = leg_mode_override.upper() if leg_mode_override in ("fk", "ik") else parsed["leg_mode"]

    # Échantillonnage des pistes utiles
    def _samp(bname: str) -> tuple[np.ndarray, np.ndarray]:
        return _sample_track(tracks.get(bname), frame_count)

    p_root_all, q_root_all = _samp("全ての親")
    p_center, q_center = _samp("センター")
    p_groove, q_groove = _samp("グルーブ")
    _, q_lower_body = _samp("下半身")
    _, q_upper_body = _samp("上半身")
    _, q_upper_body2 = _samp("上半身2")
    _, q_neck = _samp("首")
    _, q_head = _samp("頭")

    _, q_l_sh = _samp("左肩")
    _, q_l_arm = _samp("左腕")
    _, q_l_elbow = _samp("左ひじ")
    _, q_l_wrist = _samp("左手首")

    _, q_r_sh = _samp("右肩")
    _, q_r_arm = _samp("右腕")
    _, q_r_elbow = _samp("右ひじ")
    _, q_r_wrist = _samp("右手首")

    _, q_l_thigh_fk = _samp("左足")
    _, q_l_knee_fk = _samp("左ひざ")
    _, q_l_foot_fk = _samp("左足首")
    _, q_l_toe_fk = _samp("左つま先")

    _, q_r_thigh_fk = _samp("右足")
    _, q_r_knee_fk = _samp("右ひざ")
    _, q_r_foot_fk = _samp("右足首")
    _, q_r_toe_fk = _samp("右つま先")

    p_l_ik, q_l_ik = _samp("左足ＩＫ")
    p_r_ik, q_r_ik = _samp("右足ＩＫ")

    # Compensation A-pose MMD -> T-pose VRM 1.0 pour les bras (axes MMD alignés monde -> conjugaison)
    q_apose_l = _q_from_axis_angle((0.0, 0.0, 1.0), -abs(arm_apose_deg))
    q_apose_r = _q_from_axis_angle((0.0, 0.0, 1.0), abs(arm_apose_deg))
    q_apose_l_inv = _q_conj(q_apose_l)
    q_apose_r_inv = _q_conj(q_apose_r)

    hips_rest = np.array([0.0, 0.90, 0.0], dtype=np.float64)
    l_hip_off = np.array([0.09, -0.04, 0.0], dtype=np.float64)
    r_hip_off = np.array([-0.09, -0.04, 0.0], dtype=np.float64)
    l_foot_rest = np.array([0.09, 0.06, 0.0], dtype=np.float64)
    r_foot_rest = np.array([-0.09, 0.06, 0.0], dtype=np.float64)

    bone_quats: dict[str, np.ndarray] = {
        bname: np.tile(np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float64), (frame_count, 1))
        for bname, _, _ in VRM_REST_NODES
    }
    hips_translations = np.zeros((frame_count, 3), dtype=np.float64)

    for f in range(frame_count):
        # Bassin global (全ての親 -> センター -> グルーブ -> 下半身)
        q_c = _q_mul(q_root_all[f], _q_mul(q_center[f], q_groove[f]))
        q_hips = _q_mul(q_c, q_lower_body[f])
        p_hips = hips_rest + p_root_all[f] + p_center[f] + p_groove[f]

        hips_translations[f] = p_hips
        bone_quats["hips"][f] = q_hips

        # Colonne : MMD 上半身 est enfant de センター/グルーブ (pas 下半身) -> annuler 下半身
        bone_quats["spine"][f] = _q_mul(_q_conj(q_lower_body[f]), q_upper_body[f])
        bone_quats["chest"][f] = q_upper_body2[f]
        bone_quats["neck"][f] = q_neck[f]
        bone_quats["head"][f] = q_head[f]

        # Bras (conjugaison exacte depuis l'A-pose MMD vers la T-pose VRM 1.0)
        bone_quats["leftShoulder"][f] = q_l_sh[f]
        bone_quats["leftUpperArm"][f] = _q_mul(q_l_arm[f], q_apose_l)
        bone_quats["leftLowerArm"][f] = _q_mul(q_apose_l_inv, _q_mul(q_l_elbow[f], q_apose_l))
        bone_quats["leftHand"][f] = _q_mul(q_apose_l_inv, _q_mul(q_l_wrist[f], q_apose_l))

        bone_quats["rightShoulder"][f] = q_r_sh[f]
        bone_quats["rightUpperArm"][f] = _q_mul(q_r_arm[f], q_apose_r)
        bone_quats["rightLowerArm"][f] = _q_mul(q_apose_r_inv, _q_mul(q_r_elbow[f], q_apose_r))
        bone_quats["rightHand"][f] = _q_mul(q_apose_r_inv, _q_mul(q_r_wrist[f], q_apose_r))

        # Jambes (IK analytique pur ou FK direct)
        if leg_mode == "IK":
            m_hips = _q_to_mat(q_hips)
            ql_u, ql_l, ql_f = _solve_leg_ik_frame(
                p_hips,
                m_hips,
                l_hip_off,
                l_foot_rest,
                p_l_ik[f],
                q_l_ik[f],
                q_l_foot_fk[f],
            )
            qr_u, qr_l, qr_f = _solve_leg_ik_frame(
                p_hips,
                m_hips,
                r_hip_off,
                r_foot_rest,
                p_r_ik[f],
                q_r_ik[f],
                q_r_foot_fk[f],
            )
            bone_quats["leftUpperLeg"][f] = ql_u
            bone_quats["leftLowerLeg"][f] = ql_l
            bone_quats["leftFoot"][f] = ql_f
            bone_quats["rightUpperLeg"][f] = qr_u
            bone_quats["rightLowerLeg"][f] = qr_l
            bone_quats["rightFoot"][f] = qr_f
        else:
            bone_quats["leftUpperLeg"][f] = q_l_thigh_fk[f]
            bone_quats["leftLowerLeg"][f] = q_l_knee_fk[f]
            bone_quats["leftFoot"][f] = q_l_foot_fk[f]
            bone_quats["rightUpperLeg"][f] = q_r_thigh_fk[f]
            bone_quats["rightLowerLeg"][f] = q_r_knee_fk[f]
            bone_quats["rightFoot"][f] = q_r_foot_fk[f]

        bone_quats["leftToes"][f] = q_l_toe_fk[f]
        bone_quats["rightToes"][f] = q_r_toe_fk[f]

    # Ajouter les doigts uniquement s'ils existent dans le VMD (conjugués depuis l'A-pose)
    active_nodes: list[tuple[str, str | None, tuple[float, float, float]]] = list(VRM_REST_NODES)
    for vrm_f, parent_f, mmd_f, rest_t in FINGER_DEFS:
        if mmd_f in tracks:
            active_nodes.append((vrm_f, parent_f, rest_t))
            _, fq = _samp(mmd_f)
            q_ap = q_apose_l if vrm_f.startswith("left") else q_apose_r
            q_ap_inv = q_apose_l_inv if vrm_f.startswith("left") else q_apose_r_inv
            bone_quats[vrm_f] = np.array([_q_mul(q_ap_inv, _q_mul(q_f, q_ap)) for q_f in fq], dtype=np.float64)

    # Continuité de signe des quaternions (évite les flips 360° en SLERP)
    for bname, q_arr in bone_quats.items():
        for f in range(1, frame_count):
            if float(np.dot(q_arr[f - 1], q_arr[f])) < 0.0:
                q_arr[f] = -q_arr[f]

    # Construire les nœuds glTF 2.0 (0 = RootNode, 1..N = os VRM)
    nodes: list[dict[str, Any]] = [
        {
            "name": _safe_stem(name, "mmd_dance"),
            "translation": [0.0, 0.0, 0.0],
            "rotation": [0.0, 0.0, 0.0, 1.0],
            "scale": [1.0, 1.0, 1.0],
            "children": [],
        }
    ]
    node_idx_by_name: dict[str, int] = {}
    for bname, parent_name, rest_t in active_nodes:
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

    # Empaqueter le chunk BIN (timestamps + translation hips + quaternions)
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

    timestamps = np.arange(frame_count, dtype=np.float32) / np.float32(fps)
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

    # Channel translation sur hips
    hips_trans_f32 = hips_translations.astype(np.float32)
    if not np.all(np.isfinite(hips_trans_f32)):
        raise ValueError("Valeurs NaN/Inf détectées dans la translation hips")
    trans_acc = _append_bin(hips_trans_f32.tobytes(), 5126, frame_count, "VEC3")
    samplers.append({"input": time_acc, "output": trans_acc, "interpolation": "LINEAR"})
    channels.append({"sampler": 0, "target": {"node": node_idx_by_name["hips"], "path": "translation"}})

    # Channels rotation sur chaque os
    for bname, idx in node_idx_by_name.items():
        q_arr = bone_quats[bname].astype(np.float32)
        if not np.all(np.isfinite(q_arr)):
            raise ValueError(f"Valeurs NaN/Inf détectées dans la rotation de {bname}")
        q_acc = _append_bin(q_arr.tobytes(), 5126, frame_count, "VEC4")
        s_idx = len(samplers)
        samplers.append({"input": time_acc, "output": q_acc, "interpolation": "LINEAR"})
        channels.append({"sampler": s_idx, "target": {"node": idx, "path": "rotation"}})

    gltf: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "LBG Studios MMD VMD to VRMA 1.0"},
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
        "animations": [{"name": _safe_stem(name, "mmd_dance"), "channels": channels, "samplers": samplers}],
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
        "fps": fps,
        "duration_s": round((frame_count - 1) / fps, 3),
        "leg_mode": leg_mode,
        "vmd_bone_keyframes": parsed["bone_keyframe_count"],
        "vmd_model_name": parsed["model_name"],
    }


# ---------------------------------------------------------------------------
# 6. Déploiement Lia (desktop + web + manifestes)
# ---------------------------------------------------------------------------

def _update_manifest_json(vrma_filename: str, category: str = "Danses & Grooves") -> list[str]:
    updated: list[str] = []
    for anim_dir in (DESKTOP_ANIM_DIR, WEB_ANIM_DIR):
        mpath = anim_dir / "manifest.json"
        if not mpath.is_file():
            continue
        data = json.loads(mpath.read_text(encoding="utf-8"))
        cats = data.setdefault("categories", {})
        items = cats.setdefault(category, [])
        if vrma_filename not in items:
            items.append(vrma_filename)
            items.sort(key=str.lower)
        all_files = {f for lst in cats.values() if isinstance(lst, list) for f in lst}
        data["total"] = len(all_files)
        mpath.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        updated.append(str(mpath))
    return updated


def deploy_vrma_for_lia(
    vmd_path: Path,
    *,
    name: str,
    label: str | None = None,
    arm_apose_deg: float = 35.0,
    leg_mode: str = "auto",
    register: bool = True,
) -> dict[str, Any]:
    """Convertit un .vmd et l'installe dans les catalogues desktop + web de Lia."""
    stem = _safe_stem(name, "mmd_dance")
    display_label = (label or stem.replace("_", " ").title()).strip()
    vrma_filename = f"{stem}.vrma"

    DESKTOP_ANIM_DIR.mkdir(parents=True, exist_ok=True)
    WEB_ANIM_DIR.mkdir(parents=True, exist_ok=True)
    desktop_vrma = DESKTOP_ANIM_DIR / vrma_filename
    web_vrma = WEB_ANIM_DIR / vrma_filename

    conv = vmd_to_vrma(
        vmd_path,
        desktop_vrma,
        name=stem,
        arm_apose_deg=arm_apose_deg,
        leg_mode_override=leg_mode,
    )
    shutil.copy2(desktop_vrma, web_vrma)

    manifests: list[str] = []
    if register:
        try:
            from video_to_vrma import register_clip_in_mixamo_pack

            duration_ms = max(4000, int(conv["duration_s"] * 1000))
            manifests.extend(register_clip_in_mixamo_pack(vrma_filename, stem, display_label, duration_ms=duration_ms))
        except Exception:
            pass
        manifests.extend(_update_manifest_json(vrma_filename))

    return {
        "ok": True,
        "name": stem,
        "label": display_label,
        "vmd_path": str(vmd_path),
        "vrma_desktop_path": str(desktop_vrma),
        "vrma_web_path": str(web_vrma),
        "manifests_updated": manifests,
        **conv,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Télécharge/convertit un .vmd MMD en .vrma VRM 1.0 pour Lia")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--mega-url", help="Lien public Mega contenant le .vmd ou une archive")
    src.add_argument("--vmd", help="Chemin local d'un fichier .vmd existant")
    parser.add_argument("--password", default="", help="Mot de passe de l'archive si chiffrée")
    parser.add_argument("--name", required=True, help="Identifiant du clip (ex: roll_n_rock)")
    parser.add_argument("--label", default="", help="Nom affiché dans Lia")
    parser.add_argument("--arm-apose-deg", type=float, default=35.0, help="Angle A-pose MMD des bras (défaut 35°)")
    parser.add_argument("--leg-mode", choices=("auto", "fk", "ik"), default="auto", help="Mode jambes (auto/fk/ik)")
    parser.add_argument("--no-register", action="store_true", help="Ne pas mettre à jour mixamo_pack.json/manifest.json")
    args = parser.parse_args()

    stem = _safe_stem(args.name, "mmd_dance")
    asset_dir = DEFAULT_VMD_ASSETS_DIR / stem
    vmd_files: list[Path] = []
    if args.mega_url:
        downloaded = download_mega_public(args.mega_url, asset_dir)
        vmd_files = extract_archive(downloaded, asset_dir / "extracted", password=args.password)
        vmd_path = pick_main_vmd(vmd_files)
    else:
        vmd_path = Path(args.vmd).expanduser().resolve()
        if not vmd_path.is_file():
            raise FileNotFoundError(f"Fichier VMD introuvable : {vmd_path}")
        vmd_files = [vmd_path]

    res = deploy_vrma_for_lia(
        vmd_path,
        name=stem,
        label=args.label or None,
        arm_apose_deg=args.arm_apose_deg,
        leg_mode=args.leg_mode,
        register=not args.no_register,
    )
    res["vmd_files"] = [str(p) for p in vmd_files]
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
