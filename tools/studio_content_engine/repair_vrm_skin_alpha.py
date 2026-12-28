"""Réparation non destructive des trous alpha (`alpha=0`, `MASK`) sur les textures peau `*_hd.vrm`."""

from __future__ import annotations

import argparse
import io
import json
import os
import struct
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

DEFAULT_AVATARS_DIR = Path(__file__).resolve().parent / "assets" / "avatars"

_EXCLUDED_MAT_TOKENS = (
    "face",
    "eye",
    "hair",
    "brow",
    "lash",
    "mouth",
    "lip",
    "teeth",
    "tongue",
    "outline",
    "cloth",
    "suit",
    "armor",
    "top",
    "bottom",
    "shoe",
    "boot",
    "dress",
    "skirt",
    "pants",
    "shirt",
    "jacket",
    "coat",
    "glove",
    "sock",
    "hat",
    "cape",
)


def is_body_skin_material_name(name: str) -> bool:
    """Identifie un matériau peau corps (hors visage, yeux, cheveux, vêtements, outline)."""
    low = (name or "").lower()
    if any(tok in low for tok in _EXCLUDED_MAT_TOKENS):
        return False
    return "body_00_skin" in low or "skin" in low


def _dilate_3x3(mask: np.ndarray) -> np.ndarray:
    out = mask.copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx == 0 and dy == 0:
                continue
            shifted = np.roll(np.roll(mask, dy, axis=0), dx, axis=1)
            # Eviter le rebouclage aux bords image
            if dy == -1:
                shifted[-1, :] = False
            elif dy == 1:
                shifted[0, :] = False
            if dx == -1:
                shifted[:, -1] = False
            elif dx == 1:
                shifted[:, 0] = False
            out |= shifted
    return out


_SKIP_CYBER_BODYSUIT_PREFIXES = (
    "compagnon",
    "lia_",
    "insp_aegis",
    "insp_rusty",
    "insp_androide",
    "aurora",
    "greeny",
)


def is_face_skin_material_name(name: str) -> bool:
    """Identifie un matériau peau visage (hors yeux, sourcils, cils, bouche, outline)."""
    low = (name or "").lower()
    if any(tok in low for tok in ("outline", "eye", "brow", "lash", "mouth", "lip", "teeth", "tongue", "hair", "cloth")):
        return False
    return "face_00_skin" in low or ("face" in low and "skin" in low)


def extract_face_skin_rgb(face_rgba: np.ndarray) -> np.ndarray | None:
    """Extrait la teinte médiane peau visage [R, G, B] dans [0..1] depuis une texture Face_00_SKIN."""
    if face_rgba.ndim != 3 or face_rgba.shape[2] < 3:
        return None
    work = (face_rgba.astype(np.float32) / 255.0) if face_rgba.dtype == np.uint8 else face_rgba.astype(np.float32)
    if work.shape[2] >= 4:
        opaque = work[:, :, 3] >= 0.8
    else:
        opaque = np.ones(work.shape[:2], dtype=bool)
    if int(opaque.sum()) < 16:
        return None
    rgb_op = work[opaque, :3]
    lum = 0.299 * rgb_op[:, 0] + 0.587 * rgb_op[:, 1] + 0.114 * rgb_op[:, 2]
    thresh = float(np.percentile(lum, 50))
    bright = rgb_op[lum >= thresh]
    if bright.shape[0] < 8:
        bright = rgb_op
    return np.median(bright, axis=0).astype(np.float32)


def _multiscale_inpaint_rgb(rgb: np.ndarray, mask: np.ndarray, fallback_override: np.ndarray | None = None) -> np.ndarray:
    """Remplit les pixels `mask=True` par diffusion multi-échelle + relaxation Laplacienne."""
    known = ~mask

    # Calcul d'une couleur de repli globale (référence visage si fournie, sinon médiane peau connue)
    if fallback_override is not None:
        fallback = np.clip(fallback_override.astype(np.float32), 0.0, 1.0)
    elif known.any():
        fallback = np.median(rgb[known], axis=0).astype(np.float32)
    else:
        fallback = np.array([0.92, 0.82, 0.76], dtype=np.float32)

    def _downsample(img: np.ndarray, m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        sh, sw = img.shape[:2]
        nh, nw = max(1, sh // 2), max(1, sw // 2)
        im_crop = img[: nh * 2, : nw * 2]
        m_crop = m[: nh * 2, : nw * 2].astype(np.float32)
        wt = (1.0 - m_crop)[:, :, None]
        wsum = wt[0::2, 0::2] + wt[0::2, 1::2] + wt[1::2, 0::2] + wt[1::2, 1::2]
        csum = (
            im_crop[0::2, 0::2] * wt[0::2, 0::2]
            + im_crop[0::2, 1::2] * wt[0::2, 1::2]
            + im_crop[1::2, 0::2] * wt[1::2, 0::2]
            + im_crop[1::2, 1::2] * wt[1::2, 1::2]
        )
        new_m = wsum[:, :, 0] < 1e-4
        new_img = np.where(new_m[:, :, None], 0.0, csum / np.maximum(wsum, 1e-6))
        return new_img.astype(np.float32), new_m

    # Pyramide 1/16 -> 1/8 -> 1/4 -> 1/2 -> 1
    levels: list[tuple[np.ndarray, np.ndarray]] = [(rgb.astype(np.float32), mask.copy())]
    cur_img, cur_m = levels[0]
    for _ in range(4):
        if min(cur_img.shape[0], cur_img.shape[1]) < 4:
            break
        cur_img, cur_m = _downsample(cur_img, cur_m)
        levels.append((cur_img, cur_m))

    # Remplir le niveau le plus grossier avec la couleur de repli
    coarse_img, coarse_m = levels[-1]
    filled = np.where(coarse_m[:, :, None], fallback[None, None, :], coarse_img).astype(np.float32)

    # Remonter en initialisant les zones masquées depuis le niveau inférieur
    for lvl_idx in range(len(levels) - 2, -1, -1):
        lvl_img, lvl_m = levels[lvl_idx]
        th, tw = lvl_img.shape[:2]
        up = np.repeat(np.repeat(filled, 2, axis=0), 2, axis=1)
        if up.shape[0] < th:
            up = np.pad(up, ((0, th - up.shape[0]), (0, 0), (0, 0)), mode="edge")
        if up.shape[1] < tw:
            up = np.pad(up, ((0, 0), (0, tw - up.shape[1]), (0, 0)), mode="edge")
        up = up[:th, :tw]
        filled = np.where(lvl_m[:, :, None], up, lvl_img).astype(np.float32)

        iters = 36 if lvl_idx == 0 else 14
        for _ in range(iters):
            padded = np.pad(filled, ((1, 1), (1, 1), (0, 0)), mode="edge")
            avg = (padded[:-2, 1:-1] + padded[2:, 1:-1] + padded[1:-1, :-2] + padded[1:-1, 2:]) * 0.25
            filled = np.where(lvl_m[:, :, None], avg, lvl_img)

    return np.clip(filled, 0.0, 1.0)


def repair_skin_alpha_holes_rgba(arr: np.ndarray) -> tuple[np.ndarray, int]:
    """Répare les pixels transparents (`alpha < 0.5`) d'une texture peau par inpainting multi-échelle.

    Accepte un tableau `(H, W, 4)` en `uint8` (`0..255`) ou `float32` (`0..1`).
    Retourne `(tableau_réparé, nb_pixels_modifiés)` dans le même dtype.
    """
    is_u8 = arr.dtype == np.uint8
    work = (arr.astype(np.float32) / 255.0) if is_u8 else arr.astype(np.float32).copy()
    if work.ndim != 3 or work.shape[2] != 4:
        return arr.copy(), 0

    alpha = work[:, :, 3]
    holes = alpha < 0.5
    holes_count = int(holes.sum())
    if holes_count == 0 or int((~holes).sum()) == 0:
        return arr.copy(), 0

    # Étendre de 1 px sur la bordure semi-transparente pour éviter un liseré noir pré-multiplié
    border = _dilate_3x3(holes) & (~holes)
    lum = 0.299 * work[:, :, 0] + 0.587 * work[:, :, 1] + 0.114 * work[:, :, 2]
    opaque_lum = lum[~holes]
    median_lum = float(np.median(opaque_lum)) if opaque_lum.size else 0.5
    dark_border = border & ((alpha < 0.96) | (lum < max(0.08, median_lum * 0.45)))
    mask = holes | dark_border

    if int((~mask).sum()) == 0:
        mask = holes

    repaired_rgb = _multiscale_inpaint_rgb(work[:, :, :3], mask)
    out = work.copy()
    out[:, :, :3] = np.where(mask[:, :, None], repaired_rgb, work[:, :, :3])
    out[:, :, 3] = 1.0

    repaired_px = int(mask.sum())
    if is_u8:
        return np.clip(out * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8), repaired_px
    return out.astype(np.float32), repaired_px


def make_uniform_body_skin_rgba(body_rgba: np.ndarray, face_rgb: np.ndarray) -> tuple[np.ndarray, int]:
    """Remplace toute la texture corps par une peau unie raccordée à `face_rgb` (+ micro-grain ±1.5/255)."""
    is_u8 = body_rgba.dtype == np.uint8
    h, w = body_rgba.shape[:2]
    ref = np.clip(face_rgb.astype(np.float32).reshape(3), 0.0, 1.0)
    rng = np.random.default_rng(1337)
    grain = (rng.integers(-1, 3, size=(h, w, 1)).astype(np.float32)) / 255.0
    rgb = np.clip(ref[None, None, :] + grain, 0.0, 1.0)
    out = np.empty((h, w, 4), dtype=np.float32)
    out[:, :, :3] = rgb
    out[:, :, 3] = 1.0
    total_px = int(h * w)
    if is_u8:
        return np.clip(out * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8), total_px
    return out, total_px


def clean_painted_garments_with_face_ref(body_rgba: np.ndarray, face_rgb: np.ndarray) -> tuple[np.ndarray, int]:
    """Supprime les sous-vêtements/collants/hauts sombres peints sur `Body_00_SKIN` guidé par la peau visage.

    Ne modifie pas si le ratio détecté est `< 1,2 %` (déjà propre) ou `> 85 %` (corps cyber/non-peau).
    """
    is_u8 = body_rgba.dtype == np.uint8
    work = (body_rgba.astype(np.float32) / 255.0) if is_u8 else body_rgba.astype(np.float32).copy()
    if work.ndim != 3 or work.shape[2] != 4:
        return body_rgba.copy(), 0

    ref = np.clip(face_rgb.astype(np.float32).reshape(3), 0.0, 1.0)
    rgb = work[:, :, :3]
    alpha = work[:, :, 3]
    lum_b = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    lum_f = float(0.299 * ref[0] + 0.587 * ref[1] + 0.114 * ref[2])
    dist = np.linalg.norm(rgb - ref[None, None, :], axis=2)

    garment = (alpha < 0.5) | ((dist > 0.22) & (lum_b < lum_f * 0.82)) | (dist > 0.36)
    ratio = float(garment.mean())
    if ratio < 0.012 or ratio > 0.85:
        return body_rgba.copy(), 0

    # Dilater de 2 px pour éliminer les liserés de bretelles et coutures de collants
    mask = _dilate_3x3(_dilate_3x3(garment))
    if int((~mask).sum()) == 0:
        mask = garment

    repaired_rgb = _multiscale_inpaint_rgb(rgb, mask, fallback_override=ref)
    out = work.copy()
    out[:, :, :3] = np.where(mask[:, :, None], repaired_rgb, rgb)
    out[:, :, 3] = 1.0

    repaired_px = int(mask.sum())
    if is_u8:
        return np.clip(out * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8), repaired_px
    return out.astype(np.float32), repaired_px


def _collect_skin_image_indices(gltf: dict[str, Any]) -> tuple[set[int], list[dict[str, Any]]]:
    mats = gltf.get("materials", [])
    texs = gltf.get("textures", [])
    skin_mats: list[dict[str, Any]] = []
    img_indices: set[int] = set()

    for mat in mats:
        if not is_body_skin_material_name(mat.get("name", "")):
            continue
        skin_mats.append(mat)
        pbr = mat.get("pbrMetallicRoughness", {})
        bct = pbr.get("baseColorTexture")
        if isinstance(bct, dict) and isinstance(bct.get("index"), int):
            ti = bct["index"]
            if 0 <= ti < len(texs) and isinstance(texs[ti].get("source"), int):
                img_indices.add(texs[ti]["source"])
        mtoon = mat.get("extensions", {}).get("VRMC_materials_mtoon", {})
        if isinstance(mtoon, dict):
            smt = mtoon.get("shadeMultiplyTexture")
            if isinstance(smt, dict) and isinstance(smt.get("index"), int):
                ti = smt["index"]
                if 0 <= ti < len(texs) and isinstance(texs[ti].get("source"), int):
                    img_indices.add(texs[ti]["source"])

    return img_indices, skin_mats


def _rebuild_glb_with_replaced_bufferviews(
    gltf: dict[str, Any],
    orig_bin: bytes,
    replacements: dict[int, bytes],
) -> bytes:
    """Reconstruit le chunk BIN avec alignement 4 octets garanti pour chaque bufferView."""
    bvs = gltf.get("bufferViews", [])
    new_bin = bytearray()
    for idx, bv in enumerate(bvs):
        pad = (-len(new_bin)) % 4
        if pad:
            new_bin.extend(b"\x00" * pad)
        if idx in replacements:
            payload = replacements[idx]
        else:
            off = int(bv.get("byteOffset", 0))
            ln = int(bv["byteLength"])
            payload = orig_bin[off : off + ln]
        bv["byteOffset"] = len(new_bin)
        bv["byteLength"] = len(payload)
        new_bin.extend(payload)

    bin_pad = (-len(new_bin)) % 4
    if bin_pad:
        new_bin.extend(b"\x00" * bin_pad)

    if gltf.get("buffers"):
        gltf["buffers"][0]["byteLength"] = len(new_bin)

    json_bytes = json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    json_pad = (-len(json_bytes)) % 4
    if json_pad:
        json_bytes += b" " * json_pad

    total_len = 12 + 8 + len(json_bytes) + 8 + len(new_bin)
    out = bytearray()
    out.extend(struct.pack("<III", 0x46546C67, 2, total_len))
    out.extend(struct.pack("<II", len(json_bytes), 0x4E4F534A))
    out.extend(json_bytes)
    out.extend(struct.pack("<II", len(new_bin), 0x004E4942))
    out.extend(new_bin)
    return bytes(out)


def _collect_face_image_indices(gltf: dict[str, Any]) -> set[int]:
    mats = gltf.get("materials", [])
    texs = gltf.get("textures", [])
    img_indices: set[int] = set()
    for mat in mats:
        if not is_face_skin_material_name(mat.get("name", "")):
            continue
        pbr = mat.get("pbrMetallicRoughness", {})
        bct = pbr.get("baseColorTexture")
        if isinstance(bct, dict) and isinstance(bct.get("index"), int):
            ti = bct["index"]
            if 0 <= ti < len(texs) and isinstance(texs[ti].get("source"), int):
                img_indices.add(texs[ti]["source"])
    return img_indices


def repair_vrm_file_skin_alpha(
    vrm_path: Path,
    *,
    dry_run: bool = False,
    clean_garments: bool = False,
    uniform_skin: bool = False,
) -> dict[str, Any]:
    """Répare les textures peau à trous alpha (et optionnellement sous-vêtements peints / peau unie) et force `OPAQUE`."""
    data = vrm_path.read_bytes()
    if len(data) < 28 or data[:4] != b"glTF":
        return {"ok": False, "file": vrm_path.name, "error": "invalid_glb"}

    jlen, jtype = struct.unpack_from("<II", data, 12)
    if jtype != 0x4E4F534A:
        return {"ok": False, "file": vrm_path.name, "error": "missing_json_chunk"}
    gltf = json.loads(data[20 : 20 + jlen].decode("utf-8"))

    bin_hdr_off = 20 + jlen
    if bin_hdr_off + 8 > len(data):
        return {"ok": False, "file": vrm_path.name, "error": "missing_bin_chunk"}
    blen, btype = struct.unpack_from("<II", data, bin_hdr_off)
    if btype != 0x004E4942:
        return {"ok": False, "file": vrm_path.name, "error": "bad_bin_chunk_type"}
    orig_bin = data[bin_hdr_off + 8 : bin_hdr_off + 8 + blen]

    img_indices, skin_mats = _collect_skin_image_indices(gltf)
    if not skin_mats:
        return {"ok": True, "file": vrm_path.name, "changed": False, "repaired_px": 0, "images_repaired": 0}

    imgs = gltf.get("images", [])
    bvs = gltf.get("bufferViews", [])
    skip_cyber = vrm_path.name.lower().startswith(_SKIP_CYBER_BODYSUIT_PREFIXES)
    face_rgb: np.ndarray | None = None
    if (clean_garments or uniform_skin) and (uniform_skin or not skip_cyber):
        for fi in sorted(_collect_face_image_indices(gltf)):
            if not (0 <= fi < len(imgs)):
                continue
            bvi_f = imgs[fi].get("bufferView")
            if not isinstance(bvi_f, int) or not (0 <= bvi_f < len(bvs)):
                continue
            bv_f = bvs[bvi_f]
            off_f = int(bv_f.get("byteOffset", 0))
            ln_f = int(bv_f["byteLength"])
            try:
                f_arr = np.asarray(Image.open(io.BytesIO(orig_bin[off_f : off_f + ln_f])).convert("RGBA"))
            except Exception:
                continue
            face_rgb = extract_face_skin_rgb(f_arr)
            if face_rgb is not None:
                break

    replacements: dict[int, bytes] = {}
    repaired_px_total = 0
    garment_px_total = 0
    images_repaired = 0
    alpha_modes_fixed = 0
    skipped_all_transparent = 0

    for img_idx in sorted(img_indices):
        if not (0 <= img_idx < len(imgs)):
            continue
        im_def = imgs[img_idx]
        bvi = im_def.get("bufferView")
        if not isinstance(bvi, int) or bvi in replacements or not (0 <= bvi < len(bvs)):
            continue
        bv = bvs[bvi]
        off = int(bv.get("byteOffset", 0))
        ln = int(bv["byteLength"])
        raw = orig_bin[off : off + ln]
        try:
            pil_im = Image.open(io.BytesIO(raw)).convert("RGBA")
        except Exception:
            continue
        arr = np.asarray(pil_im)
        trans_ratio = float((arr[:, :, 3] < 128).mean())
        if trans_ratio >= 0.999:
            skipped_all_transparent += 1
            continue

        cur_arr = arr
        px_changed = 0
        if uniform_skin:
            ref_rgb = face_rgb if face_rgb is not None else np.array([0.96, 0.87, 0.83], dtype=np.float32)
            cur_arr, px_u = make_uniform_body_skin_rgba(cur_arr, ref_rgb)
            garment_px_total += px_u
            px_changed += px_u
        else:
            if trans_ratio >= 0.002:
                cur_arr, px_a = repair_skin_alpha_holes_rgba(cur_arr)
                px_changed += px_a

            if clean_garments and not skip_cyber and face_rgb is not None:
                cur_arr, px_g = clean_painted_garments_with_face_ref(cur_arr, face_rgb)
                garment_px_total += px_g
                px_changed += px_g

        if px_changed <= 0:
            continue
        buf_io = io.BytesIO()
        Image.fromarray(cur_arr, mode="RGBA").save(buf_io, format="PNG", compress_level=4)
        replacements[bvi] = buf_io.getvalue()
        im_def["mimeType"] = "image/png"
        repaired_px_total += px_changed
        images_repaired += 1

    for mat in skin_mats:
        if mat.get("alphaMode", "OPAQUE") != "OPAQUE":
            mat["alphaMode"] = "OPAQUE"
            alpha_modes_fixed += 1
        if "alphaCutoff" in mat:
            del mat["alphaCutoff"]
            alpha_modes_fixed += 1

    changed = bool(replacements or alpha_modes_fixed)
    if changed and not dry_run:
        new_glb = _rebuild_glb_with_replaced_bufferviews(gltf, orig_bin, replacements)
        tmp_path = vrm_path.with_suffix(vrm_path.suffix + ".tmp")
        tmp_path.write_bytes(new_glb)
        os.replace(tmp_path, vrm_path)

    return {
        "ok": True,
        "file": vrm_path.name,
        "changed": changed,
        "dry_run": dry_run,
        "repaired_px": repaired_px_total,
        "garment_px": garment_px_total,
        "images_repaired": images_repaired,
        "alpha_modes_fixed": alpha_modes_fixed,
        "skipped_all_transparent": skipped_all_transparent,
        "skipped_cyber_bodysuit": skip_cyber and clean_garments,
    }


def batch_repair_hd_vrms(
    avatars_dir: Path = DEFAULT_AVATARS_DIR,
    *,
    apply: bool = False,
    clean_garments: bool = False,
    uniform_skin: bool = False,
) -> dict[str, Any]:
    """Répare en lot uniquement les modèles `*_hd.vrm` (jamais les originaux)."""
    targets = sorted(p for p in avatars_dir.glob("*_hd.vrm") if p.is_file())
    results: list[dict[str, Any]] = []
    changed_files: list[str] = []
    total_px = 0

    for p in targets:
        r = repair_vrm_file_skin_alpha(p, dry_run=not apply, clean_garments=clean_garments, uniform_skin=uniform_skin)
        results.append(r)
        if r.get("changed"):
            changed_files.append(p.name)
            total_px += int(r.get("repaired_px", 0))

    return {
        "ok": all(r.get("ok") for r in results),
        "apply": apply,
        "clean_garments": clean_garments,
        "total_scanned": len(targets),
        "changed_count": len(changed_files),
        "changed_files": changed_files,
        "total_repaired_px": total_px,
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Répare les trous alpha (et sous-vêtements peints) sur textures peau *_hd.vrm")
    parser.add_argument("--apply", action="store_true", help="Écrit réellement les fichiers (défaut: dry-run)")
    parser.add_argument("--clean-garments", action="store_true", help="Retire les sous-vêtements/collants sombres peints (guidé par Face_00_SKIN)")
    parser.add_argument("--uniform-skin", action="store_true", help="Remplace Body_00_SKIN par une peau unie raccordée au visage")
    parser.add_argument("--file", type=Path, default=None, help="Répare un seul fichier .vrm ciblé")
    parser.add_argument("--avatars-dir", type=Path, default=DEFAULT_AVATARS_DIR)
    args = parser.parse_args()

    if args.file is not None:
        res = repair_vrm_file_skin_alpha(args.file, dry_run=not args.apply, clean_garments=args.clean_garments, uniform_skin=args.uniform_skin)
    else:
        res = batch_repair_hd_vrms(args.avatars_dir, apply=args.apply, clean_garments=args.clean_garments, uniform_skin=args.uniform_skin)
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
