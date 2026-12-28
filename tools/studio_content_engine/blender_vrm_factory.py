"""blender_vrm_factory.py — Usine de génération & conversion d'avatars VRM 1.0 + GLB Godot.

Pilote Blender 5.2 LTS headless + MPFB2 (MakeHuman CC0) + VRM Add-on for Blender.
Utilisable en CLI, via l'API du Studio CAS (:8090) et par Gladys (gladys_dev_tools.py).

Exemples CLI :
  python blender_vrm_factory.py create --name Kora_Mercenaire --gender 0.2 --muscle 0.7 \
      --outfit tactical_armor --top-color "#7F1D1D" --skin-color "#D49B7A" --visor
  python blender_vrm_factory.py convert --source /chemin/modele_tripo.glb --name MonPersoTripo
  python blender_vrm_factory.py anim --source /chemin/danse.fbx --name ma_danse
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

CURRENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = CURRENT_DIR.parent.parent
WORKER_SCRIPT = CURRENT_DIR / "blender_vrm_worker.py"
AVATARS_DIR = CURRENT_DIR / "assets" / "avatars"
ANIMATIONS_DIR = REPO_ROOT / "packages" / "compagnon-desktop" / "overlay" / "vrm" / "animations"
FACTORY_OUT_DIR = CURRENT_DIR / "output" / "vrm_factory"

logger = logging.getLogger("blender_vrm_factory")


def _safe_stem(name: str, fallback: str = "LBG_Avatar") -> str:
    stem = re.sub(r"[^a-zA-Z0-9_\-]+", "_", (name or "").strip()).strip("_")
    if stem.lower().endswith(".vrm"):
        stem = stem[:-4]
    return stem or fallback


def _find_blender_bin() -> str:
    found = shutil.which("blender")
    if found:
        return found
    for cand in ("/usr/bin/blender", "/usr/local/bin/blender"):
        if Path(cand).is_file():
            return cand
    raise FileNotFoundError("Binaire Blender introuvable sur cette machine")


def _write_shop_listing(
    out_dir: Path,
    name: str,
    info: dict[str, Any],
    style_label: str,
    license_label: str,
) -> Path:
    """Génère une fiche produit prête à copier-coller sur BOOTH / Gumroad / itch.io."""
    vrm_mb = round(info.get("vrm_size_bytes", 0) / (1024 * 1024), 2)
    glb_mb = round(info.get("glb_size_bytes", 0) / (1024 * 1024), 2)
    tris = info.get("triangles", 0)
    bones = info.get("bones", 52)
    parts = ", ".join(info.get("parts") or ["Complet"])

    md = f"""# {name} — Avatar 3D VRM 1.0 + GLB (VTuber / VRChat / Godot)

**Créateur** : LBG Studios  
**Style** : {style_label}  
**Licence** : {license_label}  

---

## Contenu du pack téléchargeable
- `{name}.vrm` (**{vrm_mb} Mo**) — Format **VRM 1.0** prêt à l'emploi (VSeeFace, Warudo, VRChat, Three-VRM, VMagicMirror, Animaze).
- `{name}_godot.glb` (**{glb_mb} Mo**) — Format **glTF 2.0 / GLB** optimisé pour **Godot 4**, Unity et Unreal Engine (PNJ / personnage jouable).

## Spécifications techniques
- **Squelette** : Humanoïde standard **{bones} bones** (compatible Mixamo, VRMA & animations VRM 1.0).
- **Maillage** : ~**{tris:,}** triangles (topologie propre, pieds ancrés au sol `Y=0`, T-Pose).
- **Éléments / Matériaux** : {parts}.
- **Personnalisation facile** : matériaux séparés (`SKIN`, `HAIR`, `Tops`, `Bottoms`, `Shoes`) recolorables librement.

## Description courte (BOOTH / Gumroad / itch.io — FR)
> **{name}** est un personnage 3D original riggé au format **VRM 1.0 + GLB**, conçu pour les créateurs VTubers, le streaming et les développeurs de jeux indépendants (Godot 4 / Unity). Prêt pour les animations mocap (Mixamo / VRMA) dès l'import !

## Short Description (English — International Storefront)
> **{name}** is an original, game-ready rigged **VRM 1.0 + GLB** 3D humanoid avatar ({bones} bones, ~{tris:,} tris). Ready out of the box for VTubing (VSeeFace, Warudo, Three-VRM) and indie game engines (Godot 4, Unity, Unreal). Commercial usage included under {license_label}.
"""
    md_path = out_dir / "FICHE_BOUTIQUE.md"
    md_path.write_text(md, encoding="utf-8")
    return md_path


def _run_blender_job(job_cfg: dict[str, Any], timeout_sec: int = 180) -> dict[str, Any]:
    blender_bin = _find_blender_bin()
    with tempfile.TemporaryDirectory(prefix="lbg_vrm_job_") as tmp:
        tmp_dir = Path(tmp)
        job_json = tmp_dir / "job.json"
        res_json = tmp_dir / "result.json"
        job_cfg["result_json"] = str(res_json)
        job_json.write_text(json.dumps(job_cfg, indent=2, ensure_ascii=False), encoding="utf-8")

        cmd = [
            blender_bin,
            "--background",
            "--python",
            str(WORKER_SCRIPT),
            "--",
            str(job_json),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)

        if res_json.is_file():
            data = json.loads(res_json.read_text(encoding="utf-8"))
            if not data.get("ok"):
                raise RuntimeError(data.get("error") or "Erreur inconnue du worker Blender")
            return data

        raise RuntimeError(
            f"Blender a terminé (code={proc.returncode}) sans fichier résultat.\n"
            f"STDERR: {proc.stderr[-600:]}\nSTDOUT: {proc.stdout[-400:]}"
        )


def list_mpfb_assets() -> dict[str, Any]:
    """Liste les coiffures, peaux, vêtements et presets CC0 installés dans Blender 5.2."""
    return _run_blender_job({"mode": "list_mpfb_assets"}, timeout_sec=60)


def create_mpfb_vrm_character(
    name: str,
    gender: float = 0.5,
    age: float = 0.5,
    muscle: float = 0.55,
    weight: float = 0.45,
    height: float = 0.55,
    proportions: float = 0.5,
    skin_preset: str = "",
    skin_color: str = "",
    hair_preset: str = "",
    hair_color: str = "",
    lips_color: str = "#C96A7B",
    outfit_style: str = "casual_female",
    clothes_list: list[str] | None = None,
    top_color: str = "",
    bottom_color: str = "",
    shoes_color: str = "",
    accent_color: str = "#00E5FF",
    include_hair: bool = True,
    include_visor: bool = False,
    author: str = "LBG Studios",
    export_profile: str = "companion",
    cupsize: float | None = None,
    firmness: float | None = None,
    anatomy_targets: dict[str, float] | None = None,
    export_body_shapekeys: bool | None = None,
    use_secondary_rig: bool | None = None,
    keep_intact_body_under_clothes: bool | None = None,
    body_proxy: str = "",
    anatomy_attachment: str = "",
    anatomy_skin_auto: bool | None = None,
    add_anatomical_subrig: bool | None = None,
) -> dict[str, Any]:
    """Crée un avatar 3D VRM 1.0 + GLB Godot 100 % original (CC0) via Blender + MPFB2."""
    stem = _safe_stem(name, "LBG_Character")
    pack_dir = FACTORY_OUT_DIR / stem
    pack_dir.mkdir(parents=True, exist_ok=True)

    out_vrm = AVATARS_DIR / f"{stem}.vrm"
    out_glb = pack_dir / f"{stem}_godot.glb"

    job: dict[str, Any] = {
        "mode": "create_mpfb",
        "name": stem,
        "author": author,
        "gender": gender,
        "age": age,
        "muscle": muscle,
        "weight": weight,
        "height": height,
        "proportions": proportions,
        "skin_preset": skin_preset,
        "skin_color": skin_color,
        "hair_preset": hair_preset,
        "hair_color": hair_color,
        "lips_color": lips_color,
        "outfit_style": outfit_style,
        "clothes_list": clothes_list or [],
        "top_color": top_color,
        "bottom_color": bottom_color,
        "shoes_color": shoes_color,
        "accent_color": accent_color,
        "include_hair": include_hair,
        "include_visor": include_visor,
        "export_profile": export_profile,
        "cupsize": cupsize,
        "firmness": firmness,
        "anatomy_targets": anatomy_targets or {},
        "export_body_shapekeys": export_body_shapekeys,
        "use_secondary_rig": use_secondary_rig,
        "keep_intact_body_under_clothes": keep_intact_body_under_clothes,
        "body_proxy": body_proxy,
        "anatomy_attachment": anatomy_attachment,
        "anatomy_skin_auto": anatomy_skin_auto,
        "add_anatomical_subrig": add_anatomical_subrig,
        "out_vrm": str(out_vrm),
        "out_glb": str(out_glb),
    }

    info = _run_blender_job(job)
    # Copier aussi le .vrm dans le pack boutique
    pack_vrm = pack_dir / f"{stem}.vrm"
    shutil.copy2(out_vrm, pack_vrm)

    fiche = _write_shop_listing(
        pack_dir,
        stem,
        info,
        style_label=f"Réaliste / Semi-réaliste ({outfit_style})",
        license_label="CC0 / Utilisation Commerciale Autorisée (100% original MPFB2)",
    )

    return {
        "ok": True,
        "name": stem,
        "vrm_filename": out_vrm.name,
        "vrm_path": str(out_vrm),
        "pack_dir": str(pack_dir),
        "godot_glb_path": str(out_glb),
        "shop_listing_path": str(fiche),
        "vrm_size_mb": round(info.get("vrm_size_bytes", 0) / (1024 * 1024), 2),
        "triangles": info.get("triangles", 0),
        "bones": info.get("bones", 0),
        "parts": info.get("parts", []),
        "export_profile": info.get("export_profile", export_profile),
        "rig_name": info.get("rig_name", "game_engine"),
        "shapekeys_count": info.get("shapekeys_count", 0),
        "shapekey_names": info.get("shapekey_names", []),
        "body_proxy": info.get("body_proxy", ""),
        "anatomy_attachment": info.get("anatomy_attachment", ""),
        "skin_name": info.get("skin_name", ""),
        "added_secondary_bones": info.get("added_secondary_bones", []),
        "download_url": f"/api/vrm/download/{out_vrm.name}",
    }


def upgrade_vrm_anatomy(
    source_vrm: str,
    name: str | None = None,
    is_male: bool = False,
    add_pelvic_chain: bool = False,
    add_breast_if_missing: bool = True,
    add_body_morphs: bool = False,
    normalize_front: bool = True,
    clean_underwear: bool = False,
    uniform_body_skin: bool = False,
    enhance_skin_pbr: bool = False,
    functional_anatomy: bool = False,
    author: str = "LBG Studios",
) -> dict[str, Any]:
    """Upgrade non destructif d'un .vrm existant (`<stem>_hd.vrm`) avec os secondaires & morphs corps."""
    cand = Path(source_vrm).expanduser()
    if not cand.is_file():
        cand = AVATARS_DIR / Path(source_vrm).name
    src = cand.resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Modèle VRM source introuvable : {source_vrm}")

    stem = _safe_stem(name or f"{src.stem}_hd", f"{src.stem}_hd")
    pack_dir = FACTORY_OUT_DIR / stem
    pack_dir.mkdir(parents=True, exist_ok=True)
    out_vrm = AVATARS_DIR / f"{stem}.vrm"
    out_glb = pack_dir / f"{stem}_godot.glb"

    job = {
        "mode": "upgrade_anatomy",
        "source_path": str(src),
        "name": stem,
        "author": author,
        "is_male": is_male,
        "add_pelvic_chain": add_pelvic_chain,
        "add_breast_if_missing": add_breast_if_missing,
        "add_body_morphs": add_body_morphs,
        "normalize_front": normalize_front,
        "clean_underwear": clean_underwear,
        "uniform_body_skin": uniform_body_skin,
        "enhance_skin_pbr": enhance_skin_pbr,
        "functional_anatomy": functional_anatomy,
        "out_vrm": str(out_vrm),
        "out_glb": str(out_glb),
    }
    info = _run_blender_job(job)
    shutil.copy2(out_vrm, pack_dir / f"{stem}.vrm")
    return {
        "ok": True,
        "name": stem,
        "source_vrm": str(src),
        "vrm_filename": out_vrm.name,
        "vrm_path": str(out_vrm),
        "godot_glb_path": str(out_glb),
        "bones": info.get("bones", 0),
        "front_normalized": info.get("front_normalized", False),
        "added_secondary_bones": info.get("added_secondary_bones", []),
        "added_body_morphs": info.get("added_body_morphs", []),
        "cleaned_skin_px": info.get("cleaned_skin_px", 0),
        "enhanced_skin_mats": info.get("enhanced_skin_mats", 0),
        "functional_anatomy": info.get("functional_anatomy", {}),
        "shapekeys_count": info.get("shapekeys_count", 0),
        "shapekey_names": info.get("shapekey_names", []),
        "download_url": f"/api/vrm/download/{out_vrm.name}",
    }


def convert_external_3d_to_vrm(
    source_path: str,
    name: str | None = None,
    target_height: float = 1.68,
    force_normalize: bool = False,
    max_triangles: int = 0,
    author: str = "LBG Studios",
) -> dict[str, Any]:
    """Convertit un modèle .glb / .fbx (ex: Tripo3D, Meshy, Mixamo) en VRM 1.0 + GLB Godot."""
    src = Path(source_path).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Fichier source introuvable : {src}")

    stem = _safe_stem(name or src.stem, "Tripo_Avatar")
    pack_dir = FACTORY_OUT_DIR / stem
    pack_dir.mkdir(parents=True, exist_ok=True)

    out_vrm = AVATARS_DIR / f"{stem}.vrm"
    out_glb = pack_dir / f"{stem}_godot.glb"

    job = {
        "mode": "convert_to_vrm",
        "source_path": str(src),
        "name": stem,
        "author": author,
        "target_height": target_height,
        "force_normalize": force_normalize,
        "max_triangles": int(max_triangles or 0),
        "out_vrm": str(out_vrm),
        "out_glb": str(out_glb),
    }

    info = _run_blender_job(job)
    shutil.copy2(out_vrm, pack_dir / f"{stem}.vrm")
    fiche = _write_shop_listing(
        pack_dir,
        stem,
        info,
        style_label="3D Import / Pipeline Tripo3D → VRM 1.0",
        license_label="Vérifier licence du mesh source (Commercial OK si généré sur plan commercial)",
    )

    return {
        "ok": True,
        "name": stem,
        "vrm_filename": out_vrm.name,
        "vrm_path": str(out_vrm),
        "pack_dir": str(pack_dir),
        "godot_glb_path": str(out_glb),
        "shop_listing_path": str(fiche),
        "auto_rigged": info.get("auto_rigged", False),
        "vrm_size_mb": round(info.get("vrm_size_bytes", 0) / (1024 * 1024), 2),
        "triangles": info.get("triangles", 0),
        "bones": info.get("bones", 0),
        "download_url": f"/api/vrm/download/{out_vrm.name}",
    }


KITBASH_ATTACHMENTS = [
    "horns",
    "halo",
    "cat_ears",
    "visor",
    "headset",
    "wings",
    "pauldrons",
    "cape",
    "backpack",
    "sword_back",
    "tail",
    "crown",
    "drone",
    "staff",
    "scarf",
]


def _build_booth_zip(pack_dir: Path, stem: str, license_text: str) -> Path:
    """Empaquette .vrm + _godot.glb + thumbnail.png + FICHE_BOUTIQUE.md + LICENCE.txt dans un .zip prêt BOOTH/Gumroad/itch.io."""
    import zipfile

    lic_path = pack_dir / "LICENCE.txt"
    lic_path.write_text(license_text, encoding="utf-8")

    zip_path = pack_dir / f"{stem}_BOOTH_PACK.zip"
    candidates = [
        pack_dir / f"{stem}.vrm",
        pack_dir / f"{stem}_godot.glb",
        pack_dir / "thumbnail.png",
        pack_dir / "reference_sheet_4views.png",
        pack_dir / "turntable_360_split.mp4",
        pack_dir / "FICHE_BOUTIQUE.md",
        lic_path,
    ]
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for f in candidates:
            if f.is_file():
                zf.write(f, arcname=f"{stem}/{f.name}")
    return zip_path


def remix_vrm_character(
    base_model: str,
    name: str,
    attachments: list[str] | None = None,
    primary_color: str = "#1E293B",
    accent_color: str = "#00E5FF",
    swap_hair_model: str | None = None,
    author: str = "LBG Studios",
    render_thumb: bool = True,
) -> dict[str, Any]:
    """Prend un modèle .vrm propre comme base, greffe des pièces 3D kitbash (et/ou swap coiffure) dans Blender, et exporte .vrm + .glb Godot + miniature PNG + pack ZIP boutique."""
    safe_base = Path(base_model).name
    src_vrm = AVATARS_DIR / safe_base
    if not src_vrm.is_file():
        raise FileNotFoundError(f"Base VRM introuvable : {safe_base}")

    swap_path = None
    if swap_hair_model:
        cand = AVATARS_DIR / Path(swap_hair_model).name
        if cand.is_file():
            swap_path = str(cand)

    stem = _safe_stem(name, f"{src_vrm.stem}_Remix")
    pack_dir = FACTORY_OUT_DIR / stem
    pack_dir.mkdir(parents=True, exist_ok=True)
    out_vrm = AVATARS_DIR / f"{stem}.vrm"
    out_glb = pack_dir / f"{stem}_godot.glb"
    out_thumb = pack_dir / "thumbnail.png"

    job = {
        "mode": "remix_vrm",
        "source_vrm": str(src_vrm),
        "name": stem,
        "author": author,
        "attachments": [a for a in (attachments or []) if a],
        "primary_color": primary_color,
        "accent_color": accent_color,
        "swap_hair_vrm": swap_path,
        "accessories_dir": str(CURRENT_DIR / "assets" / "accessories"),
        "out_vrm": str(out_vrm),
        "out_glb": str(out_glb),
        "out_thumb": str(out_thumb) if render_thumb else None,
    }
    info = _run_blender_job(job)
    shutil.copy2(out_vrm, pack_dir / f"{stem}.vrm")

    is_cc0 = "cc0" in src_vrm.name.lower()
    lic_short = (
        "CC0 1.0 Public Domain (100% usage commercial, revente, jeux, streaming & VTubing autorisés)"
        if is_cc0
        else "Hérite de la licence du modèle de base (vérifier VRoid / base commerciale)"
    )
    fiche = _write_shop_listing(
        pack_dir,
        stem,
        info,
        style_label=f"Remix / Kitbash 3D sur base {src_vrm.name} ({', '.join(info.get('parts', []))})",
        license_label=lic_short,
    )
    lic_txt = (
        f"LBG Studios — Avatar Pack : {stem}\n"
        f"Base : {src_vrm.name}\n"
        f"Licence : {lic_short}\n\n"
        f"Contenu du pack :\n"
        f"- {stem}.vrm : Avatar prêt pour VTubing (VSeeFace, Warudo, VRChat/UniVRM, Three-VRM).\n"
        f"- {stem}_godot.glb : Export glTF 2.0 binaire prêt pour Godot 4.x / Unity / Blender.\n"
        f"- thumbnail.png : Aperçu studio haute définition.\n"
        f"- FICHE_BOUTIQUE.md : Description FR/EN prête pour BOOTH, Gumroad et itch.io.\n"
    )
    zip_path = _build_booth_zip(pack_dir, stem, lic_txt)

    return {
        "ok": True,
        "name": stem,
        "base_model": src_vrm.name,
        "vrm_filename": out_vrm.name,
        "vrm_path": str(out_vrm),
        "pack_dir": str(pack_dir),
        "godot_glb_path": str(out_glb),
        "shop_listing_path": str(fiche),
        "thumb_path": str(out_thumb) if out_thumb.is_file() else None,
        "zip_path": str(zip_path),
        "zip_size_mb": round(zip_path.stat().st_size / (1024 * 1024), 2),
        "vrm_size_mb": round(info.get("vrm_size_bytes", 0) / (1024 * 1024), 2),
        "triangles": info.get("triangles", 0),
        "bones": info.get("bones", 0),
        "spec_version": info.get("spec_version", "1.0"),
        "parts": info.get("parts", []),
        "download_url": f"/api/vrm/download/{out_vrm.name}",
        "thumb_url": f"/api/blender/pack/{stem}/thumb" if out_thumb.is_file() else None,
        "zip_url": f"/api/blender/pack/{stem}/zip",
    }


def convert_animation_to_vrma(source_path: str, name: str | None = None) -> dict[str, Any]:
    """Convertit une animation .fbx / .bvh (ex: Mixamo) en .vrma natif pour Three-VRM."""
    src = Path(source_path).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Animation source introuvable : {src}")
    stem = _safe_stem(name or src.stem, "custom_anim")
    out_vrma = ANIMATIONS_DIR / f"{stem}.vrma"
    job = {
        "mode": "convert_anim",
        "source_path": str(src),
        "out_vrma": str(out_vrma),
    }
    info = _run_blender_job(job)
    return {
        "ok": True,
        "name": stem,
        "vrma_path": str(out_vrma),
        "vrma_size_kb": round(info.get("vrma_size_bytes", 0) / 1024, 1),
        "bones": info.get("bones", 0),
    }


def _hex_to_rgb(hex_color: str, fallback: tuple[int, int, int] = (0, 229, 255)) -> tuple[int, int, int]:
    s = (hex_color or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return fallback


def _compose_turntable_assets(
    full_files: list[Path],
    head_files: list[Path],
    out_mp4: Path,
    out_sheet: Path,
    title: str,
    accent_color: str = "#00E5FF",
    fps: int = 8,
) -> dict[str, Any]:
    """Assemble les rendus Blender en split-screen 1280x720 MP4 + Character Sheet 4 vues (FRONT/RIGHT/BACK/LEFT)."""
    from PIL import Image, ImageDraw, ImageFont

    if not full_files or len(full_files) != len(head_files):
        raise RuntimeError("Nombre de frames plein pied / visage incohérent")

    n = len(full_files)
    accent_rgb = _hex_to_rgb(accent_color)
    font_candidates = [
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/Adwaita/AdwaitaSans-Bold.ttf",
    ]
    font_path = next((fp for fp in font_candidates if Path(fp).is_file()), None)
    if font_path:
        font_lg = ImageFont.truetype(font_path, 22)
        font_sm = ImageFont.truetype(font_path, 15)
    else:
        font_lg = ImageFont.load_default()
        font_sm = ImageFont.load_default()

    # 1. Composer les frames Split-Screen 1280x720 (plein pied gauche + gros plan visage droite)
    split_dir = out_mp4.parent / "_split_tmp"
    split_dir.mkdir(parents=True, exist_ok=True)
    split_frames: list[Path] = []

    def _angle_label(deg: int) -> str:
        d = deg % 360
        if d < 23 or d >= 338:
            return f"{d:03d}° FRONT"
        if 68 <= d <= 112:
            return f"{d:03d}° RIGHT"
        if 158 <= d <= 202:
            return f"{d:03d}° BACK"
        if 248 <= d <= 292:
            return f"{d:03d}° LEFT"
        return f"{d:03d}°"

    try:
        for idx, (fp, hp) in enumerate(zip(full_files, head_files, strict=True)):
            with Image.open(fp) as im_f, Image.open(hp) as im_h:
                f_img = im_f.convert("RGB").resize((640, 720), Image.Resampling.LANCZOS)
                h_img = im_h.convert("RGB").resize((640, 720), Image.Resampling.LANCZOS)
            canvas = Image.new("RGB", (1280, 720), (12, 16, 26))
            canvas.paste(f_img, (0, 0))
            canvas.paste(h_img, (640, 0))
            draw = ImageDraw.Draw(canvas)
            # Ligne séparatrice néon centrale
            draw.rectangle([638, 0, 641, 720], fill=accent_rgb)
            # Badges discrets pour verrouiller gauche/droite (utile pour Wan VACE / Seedance / Kling)
            deg = int(round(idx * 360.0 / n)) % 360
            draw.rectangle([12, 12, 165, 40], fill=(10, 15, 28))
            draw.text((22, 18), "FULL BODY", fill=(220, 235, 255), font=font_sm)
            draw.rectangle([652, 12, 815, 40], fill=(10, 15, 28))
            draw.text((662, 18), "FACE CLOSE-UP", fill=(220, 235, 255), font=font_sm)
            draw.rectangle([1115, 12, 1268, 40], fill=(10, 15, 28))
            draw.text((1125, 18), _angle_label(deg), fill=accent_rgb, font=font_sm)
            sp = split_dir / f"split_{idx:03d}.png"
            canvas.save(sp, format="PNG")
            split_frames.append(sp)

        # 2. Composer la Character Reference Sheet 4 vues (0°, 90°, 180°, 270°)
        cardinal_indices = [
            ("FRONT (0°)", 0),
            ("RIGHT (90°)", n // 4),
            ("BACK (180°)", n // 2),
            ("LEFT (270°)", (3 * n) // 4),
        ]
        sheet_w, sheet_h = 2560, 800
        sheet = Image.new("RGB", (sheet_w, sheet_h), (11, 16, 28))
        sdraw = ImageDraw.Draw(sheet)
        sdraw.rectangle([0, 0, sheet_w, 64], fill=(16, 23, 42))
        sdraw.rectangle([0, 62, sheet_w, 65], fill=accent_rgb)
        sdraw.text((28, 20), f"{title} | 4-VIEW CHARACTER REFERENCE SHEET (LBG STUDIOS)", fill=(240, 246, 255), font=font_lg)
        sdraw.text((sheet_w - 430, 22), "360° AI VIDEO CONSISTENCY READY", fill=accent_rgb, font=font_sm)

        for slot, (label, fidx) in enumerate(cardinal_indices):
            fidx_safe = min(n - 1, max(0, fidx))
            with Image.open(full_files[fidx_safe]) as im_c:
                panel = im_c.convert("RGB").resize((620, 690), Image.Resampling.LANCZOS)
            x0 = 16 + slot * 636
            sheet.paste(panel, (x0, 74))
            sdraw.rectangle([x0, 74, x0 + 620, 764], outline=(45, 62, 92), width=2)
            sdraw.rectangle([x0 + 12, 86, x0 + 160, 114], fill=(10, 15, 28))
            sdraw.text((x0 + 22, 92), label, fill=accent_rgb, font=font_sm)

        out_sheet.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(out_sheet, format="PNG")

        # 3. Encodage MP4 H.264 24 fps compatible web + modèles vidéo IA
        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            raise RuntimeError("ffmpeg introuvable pour encoder turntable_360_split.mp4")

        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            ffmpeg_bin,
            "-y",
            "-framerate",
            str(max(4, min(30, fps))),
            "-i",
            str(split_dir / "split_%03d.png"),
            "-vf",
            "fps=24",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if proc.returncode != 0 or not out_mp4.is_file():
            raise RuntimeError(f"Échec encodage FFmpeg turntable : {proc.stderr[-400:]}")
    finally:
        shutil.rmtree(split_dir, ignore_errors=True)

    return {
        "mp4_path": str(out_mp4),
        "mp4_size_mb": round(out_mp4.stat().st_size / (1024 * 1024), 2),
        "sheet_path": str(out_sheet),
        "sheet_size_kb": round(out_sheet.stat().st_size / 1024, 1),
        "duration_sec": round(n / float(max(4, min(30, fps))), 2),
    }


def render_turntable_360(
    vrm_model: str,
    name: str | None = None,
    accent_color: str = "#00E5FF",
    frames: int = 24,
    samples: int = 8,
    fps: int = 8,
    update_zip: bool = True,
) -> dict[str, Any]:
    """Génère un turntable 360° split-screen (plein pied + gros plan visage) + sheet 4 vues à 0 € via Blender."""
    cand_path = Path(vrm_model)
    if cand_path.is_file():
        src_vrm = cand_path.resolve()
    else:
        src_vrm = AVATARS_DIR / Path(vrm_model).name
    if not src_vrm.is_file():
        raise FileNotFoundError(f"Modèle VRM introuvable : {vrm_model}")

    stem = _safe_stem(name or src_vrm.stem, src_vrm.stem)
    pack_dir = FACTORY_OUT_DIR / stem
    pack_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = pack_dir / "turntable_360_split.mp4"
    out_sheet = pack_dir / "reference_sheet_4views.png"

    with tempfile.TemporaryDirectory(prefix="lbg_tt360_") as tmp_dir:
        job = {
            "mode": "turntable_360",
            "source_vrm": str(src_vrm),
            "frames_dir": tmp_dir,
            "accent_color": accent_color,
            "frames": max(4, min(72, int(frames))),
            "samples": max(4, min(32, int(samples))),
            "panel_width": 640,
            "panel_height": 720,
        }
        info = _run_blender_job(job, timeout_sec=420)
        full_files = [Path(p) for p in info.get("full_files", [])]
        head_files = [Path(p) for p in info.get("head_files", [])]
        media = _compose_turntable_assets(
            full_files=full_files,
            head_files=head_files,
            out_mp4=out_mp4,
            out_sheet=out_sheet,
            title=stem,
            accent_color=accent_color,
            fps=fps,
        )

    # Met à jour le ZIP boutique s'il existe déjà pour y inclure le bonus 360° AI Consistency
    zip_updated = False
    existing_zip = pack_dir / f"{stem}_BOOTH_PACK.zip"
    lic_path = pack_dir / "LICENCE.txt"
    if update_zip and existing_zip.is_file() and lic_path.is_file():
        _build_booth_zip(pack_dir, stem, lic_path.read_text(encoding="utf-8"))
        zip_updated = True

    return {
        "ok": True,
        "name": stem,
        "source_vrm": src_vrm.name,
        "spec_version": info.get("spec_version", "1.0"),
        "base_yaw_deg": info.get("base_yaw_deg", 0.0),
        "frames": info.get("frames", frames),
        "samples": info.get("samples", samples),
        "turntable_mp4_path": media["mp4_path"],
        "turntable_mp4_size_mb": media["mp4_size_mb"],
        "duration_sec": media["duration_sec"],
        "sheet_4views_path": media["sheet_path"],
        "sheet_4views_size_kb": media["sheet_size_kb"],
        "turntable_url": f"/api/blender/pack/{stem}/turntable",
        "sheet_url": f"/api/blender/pack/{stem}/sheet",
        "zip_updated": zip_updated,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Usine Blender VRM 1.0 + GLB Godot (LBG Studios)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_create = sub.add_parser("create", help="Créer un avatar 100%% original CC0 via MPFB2")
    p_create.add_argument("--name", required=True)
    p_create.add_argument("--gender", type=float, default=0.5, help="0.0=féminin -> 1.0=masculin")
    p_create.add_argument("--age", type=float, default=0.5, help="0.0=jeune -> 1.0=senior")
    p_create.add_argument("--muscle", type=float, default=0.55)
    p_create.add_argument("--weight", type=float, default=0.45)
    p_create.add_argument("--height", type=float, default=0.55)
    p_create.add_argument("--skin-preset", default="")
    p_create.add_argument("--skin-color", default="")
    p_create.add_argument("--hair-preset", default="")
    p_create.add_argument("--hair-color", default="")
    p_create.add_argument("--outfit", default="casual_female")
    p_create.add_argument("--top-color", default="")
    p_create.add_argument("--bottom-color", default="")
    p_create.add_argument("--shoes-color", default="")
    p_create.add_argument("--accent-color", default="#00E5FF")
    p_create.add_argument("--visor", action="store_true")
    p_create.add_argument("--profile", choices=["studio_hd", "companion", "mmo_lod"], default="companion")
    p_create.add_argument("--cupsize", type=float, default=None)
    p_create.add_argument("--firmness", type=float, default=None)
    p_create.add_argument("--anatomy-json", default="", help="Chemin fichier JSON ou JSON inline de targets anatomiques")
    p_create.add_argument("--body-proxy", default="", help="'auto', nom proxy MPFB2, ou fichier assets/anatomy/*.proxy")
    p_create.add_argument("--anatomy-attachment", default="", help="Fichier local assets/anatomy/*.mhclo ou *.glb")
    p_create.add_argument("--anatomy-skin-auto", dest="anatomy_skin_auto", action="store_true", default=None)
    p_create.add_argument("--no-anatomy-skin-auto", dest="anatomy_skin_auto", action="store_false")
    p_create.add_argument("--subrig", dest="add_anatomical_subrig", action="store_true", default=None)
    p_create.add_argument("--no-subrig", dest="add_anatomical_subrig", action="store_false")

    p_up = sub.add_parser("upgrade", help="Upgrade non destructif d'un .vrm existant (os secondaires anatomiques)")
    p_up.add_argument("--vrm", required=True, help="Chemin ou nom du .vrm source dans assets/avatars/")
    p_up.add_argument("--name", default=None)
    p_up.add_argument("--male", action="store_true")
    p_up.add_argument("--pelvic-chain", action="store_true")
    p_up.add_argument("--no-breast", action="store_true")
    p_up.add_argument("--body-morphs", action="store_true", help="Sculpte 18 shape keys Body_* sur le mesh peau")
    p_up.add_argument("--no-normalize-front", dest="normalize_front", action="store_false", default=True)
    p_up.add_argument("--clean-underwear", action="store_true", help="Nettoie les sous-vêtements sombres peints sur Body_00_SKIN")
    p_up.add_argument("--uniform-body-skin", action="store_true", help="Remplace Body_00_SKIN par une peau unie raccordée au visage")
    p_up.add_argument("--enhance-skin-pbr", action="store_true", help="Ajoute micro-normal map tileable et roughness PBR sur les matériaux peau Principled BSDF")
    p_up.add_argument("--functional-anatomy", action="store_true", help="Ajoute géométrie pelvienne/cavités internes fermées, os articulés et morphs digestifs/génitaux Anat_*")

    p_conv = sub.add_parser("convert", help="Convertir un .glb/.fbx (Tripo3D, Mixamo) en VRM 1.0")
    p_conv.add_argument("--source", required=True)
    p_conv.add_argument("--name", default=None)
    p_conv.add_argument("--height", type=float, default=1.68)
    p_conv.add_argument("--max-triangles", type=int, default=0, help="Décimation COLLAPSE proportionnelle si polycount supérieur")

    p_remix = sub.add_parser("remix", help="Remix / Kitbash 3D sur une base .vrm propre")
    p_remix.add_argument("--base", required=True, help="Fichier .vrm de base (ex: Kora_CC0.vrm, Aurora.vrm)")
    p_remix.add_argument("--name", required=True, help="Nom du nouveau modèle")
    p_remix.add_argument("--attachments", default="", help="Liste séparée par virgules : horns,halo,cat_ears,visor,headset,wings,pauldrons,cape,backpack,sword_back,tail")
    p_remix.add_argument("--primary-color", default="#1E293B")
    p_remix.add_argument("--accent-color", default="#00E5FF")
    p_remix.add_argument("--swap-hair", default=None, help="Nom d'un autre .vrm dont emprunter la coiffure")

    p_anim = sub.add_parser("anim", help="Convertir une animation .fbx/.bvh en .vrma")
    p_anim.add_argument("--source", required=True)
    p_anim.add_argument("--name", default=None)

    p_tt = sub.add_parser("turntable", help="Générer un turntable 360° split-screen + sheet 4 vues (AI Video Consistency)")
    p_tt.add_argument("--vrm", required=True, help="Fichier .vrm (ex: Compagnon.vrm, LBG_Nova_Valkyrie.vrm)")
    p_tt.add_argument("--name", default=None, help="Nom du dossier de sortie")
    p_tt.add_argument("--accent-color", default="#00E5FF")
    p_tt.add_argument("--frames", type=int, default=24, help="Nombre d'angles sur 360° (défaut: 24)")
    p_tt.add_argument("--samples", type=int, default=8, help="Samples Cycles CPU (défaut: 8)")
    p_tt.add_argument("--fps", type=int, default=8, help="Vitesse de rotation en images/sec (défaut: 8 -> 3s)")

    args = parser.parse_args()
    if args.cmd == "create":
        anatomy_targets: dict[str, float] = {}
        raw_anat = (args.anatomy_json or "").strip()
        if raw_anat:
            anat_path = Path(raw_anat)
            parsed = json.loads(anat_path.read_text(encoding="utf-8") if anat_path.is_file() else raw_anat)
            if isinstance(parsed, dict):
                anatomy_targets = {str(k): float(v) for k, v in parsed.items()}
        res = create_mpfb_vrm_character(
            name=args.name,
            gender=args.gender,
            age=args.age,
            muscle=args.muscle,
            weight=args.weight,
            height=args.height,
            skin_preset=args.skin_preset,
            skin_color=args.skin_color,
            hair_preset=args.hair_preset,
            hair_color=args.hair_color,
            outfit_style=args.outfit,
            top_color=args.top_color,
            bottom_color=args.bottom_color,
            shoes_color=args.shoes_color,
            accent_color=args.accent_color,
            include_visor=args.visor,
            export_profile=args.profile,
            cupsize=args.cupsize,
            firmness=args.firmness,
            anatomy_targets=anatomy_targets,
            body_proxy=args.body_proxy,
            anatomy_attachment=args.anatomy_attachment,
            anatomy_skin_auto=args.anatomy_skin_auto,
            add_anatomical_subrig=args.add_anatomical_subrig,
        )
    elif args.cmd == "upgrade":
        res = upgrade_vrm_anatomy(
            source_vrm=args.vrm,
            name=args.name,
            is_male=args.male,
            add_pelvic_chain=args.pelvic_chain,
            add_breast_if_missing=not args.no_breast,
            add_body_morphs=args.body_morphs,
            normalize_front=args.normalize_front,
            clean_underwear=args.clean_underwear,
            uniform_body_skin=args.uniform_body_skin,
            enhance_skin_pbr=args.enhance_skin_pbr,
            functional_anatomy=args.functional_anatomy,
        )
    elif args.cmd == "convert":
        res = convert_external_3d_to_vrm(source_path=args.source, name=args.name, target_height=args.height, max_triangles=args.max_triangles)
    elif args.cmd == "remix":
        atts = [x.strip() for x in args.attachments.split(",") if x.strip()]
        res = remix_vrm_character(
            base_model=args.base,
            name=args.name,
            attachments=atts,
            primary_color=args.primary_color,
            accent_color=args.accent_color,
            swap_hair_model=args.swap_hair,
        )
    elif args.cmd == "turntable":
        res = render_turntable_360(
            vrm_model=args.vrm,
            name=args.name,
            accent_color=args.accent_color,
            frames=args.frames,
            samples=args.samples,
            fps=args.fps,
        )
    else:
        res = convert_animation_to_vrma(source_path=args.source, name=args.name)

    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
