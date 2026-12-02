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
) -> dict[str, Any]:
    """Crée un avatar 3D VRM 1.0 + GLB Godot 100 % original (CC0) via Blender + MPFB2."""
    stem = _safe_stem(name, "LBG_Character")
    pack_dir = FACTORY_OUT_DIR / stem
    pack_dir.mkdir(parents=True, exist_ok=True)

    out_vrm = AVATARS_DIR / f"{stem}.vrm"
    out_glb = pack_dir / f"{stem}_godot.glb"

    job = {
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
        "download_url": f"/api/vrm/download/{out_vrm.name}",
    }


def convert_external_3d_to_vrm(
    source_path: str,
    name: str | None = None,
    target_height: float = 1.68,
    force_normalize: bool = False,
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

    p_conv = sub.add_parser("convert", help="Convertir un .glb/.fbx (Tripo3D, Mixamo) en VRM 1.0")
    p_conv.add_argument("--source", required=True)
    p_conv.add_argument("--name", default=None)
    p_conv.add_argument("--height", type=float, default=1.68)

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

    args = parser.parse_args()
    if args.cmd == "create":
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
        )
    elif args.cmd == "convert":
        res = convert_external_3d_to_vrm(source_path=args.source, name=args.name, target_height=args.height)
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
    else:
        res = convert_animation_to_vrma(source_path=args.source, name=args.name)

    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
