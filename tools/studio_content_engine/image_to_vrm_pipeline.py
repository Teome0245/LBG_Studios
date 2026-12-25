"""image_to_vrm_pipeline.py — Pipeline Image d'inspiration → Avatar VRM 1.0 + GLB Godot.

Analyse une ou plusieurs images (Windows O:\\... via Agent_IA .10:5005 ou locales Linux)
via un VLM local (.10:8080 Strata si actif, sinon .111:11434 Gemma 4 E4B / Qwen3.5 2B
avec think=false) pour extraire un brief structuré validé, puis génère de vrais avatars
VRM 1.0 + _godot.glb + miniature PNG via l'usine Blender 5.2 (`blender_vrm_factory.py`).

Exemples CLI :
  python image_to_vrm_pipeline.py --source /chemin/hero.png --name Kora_Insp --mode remix --dry-run
  python image_to_vrm_pipeline.py --source "O:\\OneDrive\\Photos\\0 - A trier\\Pictures\\Inspiration pour MMORPG\\01_personnages_vrm" --batch-limit 3
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

import blender_vrm_factory as bvf  # noqa: E402
from win10_image_sorter import (  # noqa: E402
    DEFAULT_REPORT_DIR,
    IMAGE_EXTENSIONS,
    VALID_GENDERS,
    VALID_STYLES,
    call_local_vlm_json,
    encode_local_image_thumbnail,
    invoke_win10_desktop,
    is_windows_path,
)

# Clés exactes de OUTFIT_PRESETS dans blender_vrm_worker.py
VALID_OUTFIT_STYLES: tuple[str, ...] = (
    "casual_female",
    "casual_male",
    "sport_cyber",
    "elegant_female",
    "elegant_male",
    "street_tech",
    "anime_casual",
    "tactical_suit",
)

# Priorité aux modèles Ollama plus riches pour le brief artistique VRM
VRM_BRIEF_OLLAMA_MODELS: tuple[str, ...] = (
    "huihui_ai/gemma-4-abliterated:E4b-qat",
    "huihui_ai/qwen3.5-abliterated:2B",
)

PREFERRED_BASES: tuple[str, ...] = (
    "Base_Vita_CC0.vrm",
    "Base_Victoria_CC0.vrm",
    "Base_Shibu_CC0.vrm",
    "Base_DarkShibu_CC0.vrm",
    "Base_FemNeutre_VRoid.vrm",
    "Base_MascNeutre_VRoid.vrm",
    "Compagnon.vrm",
)

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_KITBASH_SET = frozenset(bvf.KITBASH_ATTACHMENTS)

_BRIEF_SYSTEM_PROMPT = (
    "Tu es directeur artistique 3D pour un studio d'avatars VRM 1.0 (MMORPG / VTuber).\n"
    "Analyse l'image et retourne UNIQUEMENT un objet JSON valide, sans texte autour.\n"
    f"attachments autorisés (max 4) : {', '.join(bvf.KITBASH_ATTACHMENTS)}\n"
    f"outfit_style autorisés : {', '.join(VALID_OUTFIT_STYLES)}\n"
    "Format JSON attendu :\n"
    '{"suggested_name":"Kora_Cyber","description_fr":"Guerrière cyber en armure sombre et liseré cyan",'
    '"gender_label":"female","style":"cyber_scifi",'
    '"gender":0.2,"muscle":0.55,"height":0.55,'
    '"primary_color":"#1E293B","accent_color":"#00E5FF",'
    '"hair_color":"#1E293B","skin_color":"#E6B89C",'
    '"top_color":"#1E3A5F","bottom_color":"#111827","shoes_color":"#0F172A",'
    '"outfit_style":"sport_cyber","include_visor":false,'
    '"attachments":["visor","pauldrons"]}'
)


def _clamp01(val: Any, default: float = 0.5) -> float:
    try:
        return round(max(0.0, min(1.0, float(val))), 3)
    except (TypeError, ValueError):
        return default


def _sanitize_hex(val: Any, default: str) -> str:
    s = str(val or "").strip()
    if _HEX_COLOR_RE.match(s):
        return s.upper()
    return default


def list_available_vrm_bases(avatars_dir: Path | None = None) -> list[str]:
    root = avatars_dir or bvf.AVATARS_DIR
    if not root.is_dir():
        return []
    found = {p.name for p in root.glob("*.vrm") if p.is_file()}
    ordered = [name for name in PREFERRED_BASES if name in found]
    for name in sorted(found):
        if name not in ordered:
            ordered.append(name)
    return ordered


def select_base_model(
    gender_label: str,
    style: str,
    *,
    override: str = "",
    avatars_dir: Path | None = None,
) -> str:
    root = avatars_dir or bvf.AVATARS_DIR
    if override:
        cand = Path(override).name
        if (root / cand).is_file():
            return cand

    available = list_available_vrm_bases(root)
    if not available:
        return PREFERRED_BASES[0]

    g = (gender_label or "neutral").strip().lower()
    st = (style or "cyber_scifi").strip().lower()

    if g == "male":
        mapping = {
            "dark_gothic": ("Base_DarkShibu_CC0.vrm", "Base_Shibu_CC0.vrm", "Base_MascNeutre_VRoid.vrm"),
            "fantasy": ("Base_Shibu_CC0.vrm", "Base_MascNeutre_VRoid.vrm", "Base_DarkShibu_CC0.vrm"),
            "cyber_scifi": ("Base_Shibu_CC0.vrm", "Base_MascNeutre_VRoid.vrm", "Base_DarkShibu_CC0.vrm"),
            "tactical": ("Base_DarkShibu_CC0.vrm", "Base_Shibu_CC0.vrm", "Base_MascNeutre_VRoid.vrm"),
            "casual": ("Base_MascNeutre_VRoid.vrm", "Base_Shibu_CC0.vrm"),
        }
    elif g == "female":
        mapping = {
            "dark_gothic": ("Base_DarkShibu_CC0.vrm", "Base_Vita_CC0.vrm", "Base_Victoria_CC0.vrm"),
            "fantasy": ("Base_Victoria_CC0.vrm", "Base_FemNeutre_VRoid.vrm", "Base_Vita_CC0.vrm"),
            "cyber_scifi": ("Base_Vita_CC0.vrm", "Compagnon.vrm", "Base_FemNeutre_VRoid.vrm"),
            "tactical": ("Base_Vita_CC0.vrm", "Base_Victoria_CC0.vrm", "Base_FemNeutre_VRoid.vrm"),
            "casual": ("Base_FemNeutre_VRoid.vrm", "Compagnon.vrm", "Base_Vita_CC0.vrm"),
        }
    else:
        mapping = {
            "dark_gothic": ("Base_DarkShibu_CC0.vrm", "Base_Vita_CC0.vrm"),
            "fantasy": ("Base_Victoria_CC0.vrm", "Base_Shibu_CC0.vrm"),
            "cyber_scifi": ("Base_Vita_CC0.vrm", "Compagnon.vrm", "Base_Shibu_CC0.vrm"),
            "tactical": ("Base_Shibu_CC0.vrm", "Base_Vita_CC0.vrm"),
            "casual": ("Base_FemNeutre_VRoid.vrm", "Base_MascNeutre_VRoid.vrm"),
        }

    for cand in mapping.get(st, PREFERRED_BASES):
        if cand in available:
            return cand
    return available[0]


def sanitize_vrm_brief(
    raw: dict[str, Any],
    *,
    source_name: str = "",
    name_override: str = "",
    base_model_override: str = "",
    avatars_dir: Path | None = None,
) -> dict[str, Any]:
    gender_label = str(raw.get("gender_label") or "").strip().lower()
    if gender_label not in VALID_GENDERS:
        raw_g = raw.get("gender")
        try:
            g_val = float(raw_g) if raw_g is not None else 0.5
            gender_label = "female" if g_val < 0.4 else ("male" if g_val > 0.6 else "neutral")
        except (TypeError, ValueError):
            gender_label = "neutral"

    style = str(raw.get("style") or "cyber_scifi").strip().lower()
    if style not in VALID_STYLES:
        style = "cyber_scifi"

    raw_name = name_override.strip() or str(raw.get("suggested_name") or "").strip()
    if not raw_name:
        stem = Path(source_name).stem if source_name else "Avatar"
        raw_name = f"Insp_{stem[:24]}"
    elif not name_override.strip() and not raw_name.lower().startswith("insp_"):
        raw_name = f"Insp_{raw_name}"
    suggested_name = bvf._safe_stem(raw_name, "Insp_Avatar")

    atts: list[str] = []
    if isinstance(raw.get("attachments"), list):
        for item in raw["attachments"]:
            key = str(item or "").strip().lower()
            if key in _KITBASH_SET and key not in atts:
                atts.append(key)
            if len(atts) >= 4:
                break

    outfit = str(raw.get("outfit_style") or "").strip().lower()
    if outfit not in VALID_OUTFIT_STYLES:
        if style in ("tactical",):
            outfit = "tactical_suit"
        elif style == "cyber_scifi":
            outfit = "sport_cyber" if gender_label != "male" else "street_tech"
        elif style == "fantasy":
            outfit = "elegant_female" if gender_label == "female" else "elegant_male"
        else:
            outfit = "casual_male" if gender_label == "male" else "casual_female"

    default_gender_num = 0.2 if gender_label == "female" else (0.85 if gender_label == "male" else 0.5)
    base_model = select_base_model(
        gender_label,
        style,
        override=base_model_override,
        avatars_dir=avatars_dir,
    )

    primary = _sanitize_hex(raw.get("primary_color"), "#1E293B")
    accent = _sanitize_hex(raw.get("accent_color"), "#00E5FF")
    include_visor = bool(raw.get("include_visor", "visor" in atts))

    return {
        "suggested_name": suggested_name,
        "description_fr": re.sub(r"\s+", " ", str(raw.get("description_fr") or "")).strip()[:200],
        "gender_label": gender_label,
        "style": style,
        "base_model": base_model,
        "gender": _clamp01(raw.get("gender"), default_gender_num),
        "muscle": _clamp01(raw.get("muscle"), 0.55),
        "height": _clamp01(raw.get("height"), 0.55),
        "primary_color": primary,
        "accent_color": accent,
        "hair_color": _sanitize_hex(raw.get("hair_color"), "#1E293B"),
        "skin_color": _sanitize_hex(raw.get("skin_color"), "#E6B89C"),
        "top_color": _sanitize_hex(raw.get("top_color"), primary),
        "bottom_color": _sanitize_hex(raw.get("bottom_color"), "#111827"),
        "shoes_color": _sanitize_hex(raw.get("shoes_color"), "#0F172A"),
        "outfit_style": outfit,
        "include_visor": include_visor,
        "attachments": atts,
    }


def _load_image_b64_any(source_path: str, *, max_dim: int = 768) -> tuple[str, str, str]:
    """Charge (image_b64, mime, filename) depuis un fichier local Linux ou Windows .10:5005."""
    clean = (source_path or "").strip()
    if is_windows_path(clean):
        res = invoke_win10_desktop(
            {"kind": "read_image_b64", "path": clean, "max_dim": max_dim, "jpeg_quality": 85},
            text=f"vrm_brief_read {clean}",
            dry_run=False,
            timeout_s=30.0,
        )
        if not res.get("ok"):
            raise RuntimeError(f"Lecture image Windows impossible ({clean}) : {res.get('error')}")
        return str(res.get("b64") or ""), str(res.get("mime") or "image/jpeg"), Path(clean.replace("\\", "/")).name

    p = Path(clean).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Image source introuvable : {p}")
    b64, mime = encode_local_image_thumbnail(p, max_dim=max_dim, jpeg_quality=85)
    return b64, mime, p.name


def extract_vrm_brief_from_image(
    source_path: str,
    *,
    name_override: str = "",
    base_model_override: str = "",
    vlm_model: str = "",
    endpoint_url: str = "",
    avatars_dir: Path | None = None,
) -> tuple[dict[str, Any], str]:
    """Retourne (brief_sanitizé, image_b64) à partir d'une image locale ou Windows."""
    img_b64, mime, fname = _load_image_b64_any(source_path, max_dim=768)
    user_prompt = (
        f"Analyse cette image de personnage ({fname}) pour créer un avatar 3D VRM 1.0 "
        "fidèle aux couleurs, à l'ambiance et aux accessoires visibles."
    )
    raw, used_ep, used_model = call_local_vlm_json(
        img_b64,
        mime=mime,
        system_prompt=_BRIEF_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        vlm_model=vlm_model,
        endpoint_url=endpoint_url,
        ollama_models=VRM_BRIEF_OLLAMA_MODELS,
        max_tokens=450,
        timeout_s=120.0,
    )
    brief = sanitize_vrm_brief(
        raw,
        source_name=fname,
        name_override=name_override,
        base_model_override=base_model_override,
        avatars_dir=avatars_dir,
    )
    brief["source_path"] = source_path
    brief["vlm_endpoint"] = used_ep
    brief["vlm_model"] = used_model
    return brief, img_b64


def _save_traceability_files(pack_dir: Path, img_b64: str, brief: dict[str, Any]) -> None:
    try:
        pack_dir.mkdir(parents=True, exist_ok=True)
        (pack_dir / "source_ref.jpg").write_bytes(base64.b64decode(img_b64))
        (pack_dir / "vlm_brief.json").write_text(
            json.dumps(brief, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        pass


def generate_vrm_from_image(
    source_path: str,
    *,
    name: str = "",
    mode: str = "remix",
    dry_run: bool = False,
    vlm_model: str = "",
    endpoint_url: str = "",
    base_model_override: str = "",
    render_thumb: bool = True,
) -> dict[str, Any]:
    """Analyse une image via VLM puis génère réellement un avatar VRM 1.0 via Blender 5.2."""
    safe_mode = (mode or "remix").strip().lower()
    if safe_mode not in ("remix", "mpfb"):
        return {"ok": False, "error": f"Mode invalide '{mode}' (attendu: remix | mpfb)."}

    started = time.time()
    try:
        brief, img_b64 = extract_vrm_brief_from_image(
            source_path,
            name_override=name,
            base_model_override=base_model_override,
            vlm_model=vlm_model,
            endpoint_url=endpoint_url,
        )
    except Exception as exc:
        return {
            "ok": False,
            "source_path": source_path,
            "error": f"Échec extraction brief VLM : {type(exc).__name__}: {exc}",
        }

    if safe_mode == "remix":
        blender_params: dict[str, Any] = {
            "base_model": brief["base_model"],
            "name": brief["suggested_name"],
            "attachments": brief["attachments"],
            "primary_color": brief["primary_color"],
            "accent_color": brief["accent_color"],
            "render_thumb": render_thumb,
        }
    else:
        blender_params = {
            "name": brief["suggested_name"],
            "gender": brief["gender"],
            "muscle": brief["muscle"],
            "height": brief["height"],
            "skin_color": brief["skin_color"],
            "hair_color": brief["hair_color"],
            "outfit_style": brief["outfit_style"],
            "top_color": brief["top_color"],
            "bottom_color": brief["bottom_color"],
            "shoes_color": brief["shoes_color"],
            "accent_color": brief["accent_color"],
            "include_visor": brief["include_visor"],
        }

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "mode": safe_mode,
            "brief": brief,
            "blender_params": blender_params,
            "elapsed_s": round(time.time() - started, 2),
        }

    try:
        if safe_mode == "remix":
            result = bvf.remix_vrm_character(**blender_params)
        else:
            result = bvf.create_mpfb_vrm_character(**blender_params)
    except Exception as exc:
        return {
            "ok": False,
            "mode": safe_mode,
            "brief": brief,
            "blender_params": blender_params,
            "error": f"Échec génération Blender : {type(exc).__name__}: {exc}",
        }

    pack_dir_raw = result.get("pack_dir") or ""
    if pack_dir_raw:
        _save_traceability_files(Path(pack_dir_raw), img_b64, brief)

    return {
        "ok": True,
        "dry_run": False,
        "mode": safe_mode,
        "brief": brief,
        "blender_params": blender_params,
        "factory_result": result,
        "elapsed_s": round(time.time() - started, 2),
    }


def _load_already_generated_sources(factory_out_dir: Path | None = None) -> set[str]:
    """Collecte les noms de fichiers (minuscules) déjà convertis via `*/vlm_brief.json`."""
    root = factory_out_dir or bvf.FACTORY_OUT_DIR
    seen: set[str] = set()
    if not root.is_dir():
        return seen
    for brief_file in root.glob("*/vlm_brief.json"):
        try:
            data = json.loads(brief_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        src = str(data.get("source_path") or "").strip()
        if not src:
            continue
        name = Path(src.replace("\\", "/")).name.strip().lower()
        if name:
            seen.add(name)
    return seen


def _collect_folder_images(
    folder_path: str,
    limit: int,
    *,
    skip_generated: bool = True,
    factory_out_dir: Path | None = None,
) -> tuple[list[str], int]:
    """Liste jusqu'à `limit` images d'un dossier, en priorisant `latest_manifest.json` si disponible.

    Retourne `(chemins_sélectionnés, nb_images_ignorées_car_déjà_générées)`.
    """
    win_mode = is_windows_path(folder_path)
    candidates: list[str] = []

    if win_mode:
        ls_res = invoke_win10_desktop(
            {"kind": "list_dir", "path": folder_path, "max_depth": 1, "max_entries": 500},
            text=f"vrm_batch_list {folder_path}",
            dry_run=False,
        )
        if not ls_res.get("ok"):
            raise RuntimeError(f"Impossible de lister {folder_path} : {ls_res.get('error')}")
        for entry in ls_res.get("entries") or []:
            if not isinstance(entry, dict) or entry.get("is_dir"):
                continue
            ext = str(entry.get("ext") or Path(str(entry.get("name") or "")).suffix).lower()
            if ext in IMAGE_EXTENSIONS:
                candidates.append(str(entry["path"]))
    else:
        p = Path(folder_path).expanduser().resolve()
        if p.is_file():
            return [str(p)], 0
        if not p.is_dir():
            raise FileNotFoundError(f"Source introuvable : {p}")
        for child in sorted(p.iterdir(), key=lambda x: x.name.lower()):
            if child.is_file() and child.suffix.lower() in IMAGE_EXTENSIONS:
                candidates.append(str(child))

    skipped_count = 0
    if skip_generated and candidates:
        already = _load_already_generated_sources(factory_out_dir)
        if already:
            filtered: list[str] = []
            for cp in candidates:
                cname = Path(cp.replace("\\", "/")).name.strip().lower()
                if cname in already:
                    skipped_count += 1
                else:
                    filtered.append(cp)
            candidates = filtered

    # Priorisation par vrm_suitability depuis latest_manifest.json si présent
    manifest_file = DEFAULT_REPORT_DIR / "latest_manifest.json"
    if manifest_file.is_file() and len(candidates) > 1:
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            score_by_name = {
                str(r.get("file") or ""): float(r.get("vrm_suitability") or 0.0)
                for r in (manifest.get("vrm_candidates") or [])
                if isinstance(r, dict)
            }
            if score_by_name:
                candidates.sort(
                    key=lambda cp: score_by_name.get(Path(cp.replace("\\", "/")).name, 0.0),
                    reverse=True,
                )
        except Exception:
            pass

    return candidates[:limit], skipped_count


def _looks_like_folder(source_path: str) -> bool:
    clean = (source_path or "").strip()
    if not clean:
        return False
    if is_windows_path(clean):
        ext = Path(clean.replace("\\", "/")).suffix.lower()
        return ext not in IMAGE_EXTENSIONS
    return Path(clean).expanduser().is_dir()


def generate_vrm_batch(
    source_path: str,
    *,
    name: str = "",
    mode: str = "remix",
    batch_limit: int = 3,
    dry_run: bool = False,
    vlm_model: str = "",
    endpoint_url: str = "",
    base_model_override: str = "",
    skip_generated: bool = True,
    factory_out_dir: Path | None = None,
) -> dict[str, Any]:
    """Point d'entrée unique : traite une image seule ou un lot borné (1..10) depuis un dossier."""
    clean = (source_path or "").strip()
    if not clean:
        return {"ok": False, "error": "source_path requis."}

    if not _looks_like_folder(clean):
        return generate_vrm_from_image(
            clean,
            name=name,
            mode=mode,
            dry_run=dry_run,
            vlm_model=vlm_model,
            endpoint_url=endpoint_url,
            base_model_override=base_model_override,
        )

    eff_limit = max(1, min(int(batch_limit or 3), 10))
    try:
        targets, skipped_already = _collect_folder_images(
            clean,
            eff_limit,
            skip_generated=skip_generated,
            factory_out_dir=factory_out_dir,
        )
    except Exception as exc:
        return {"ok": False, "source_path": clean, "error": f"{type(exc).__name__}: {exc}"}

    if not targets:
        msg = (
            f"Toutes les images trouvées dans ce dossier ont déjà été converties en VRM ({skipped_already} ignorées). "
            "Ajoute de nouvelles images ou passe --include-generated."
            if skipped_already > 0
            else "Aucune image trouvée dans ce dossier."
        )
        return {
            "ok": False,
            "source_path": clean,
            "skipped_already_generated": skipped_already,
            "error": msg,
        }

    items: list[dict[str, Any]] = []
    ok_count = 0
    for idx, img_path in enumerate(targets, start=1):
        item_name = f"{name}_{idx}" if name.strip() else ""
        res = generate_vrm_from_image(
            img_path,
            name=item_name,
            mode=mode,
            dry_run=dry_run,
            vlm_model=vlm_model,
            endpoint_url=endpoint_url,
            base_model_override=base_model_override,
        )
        if res.get("ok"):
            ok_count += 1
        items.append(res)

    return {
        "ok": ok_count > 0,
        "batch": True,
        "dry_run": bool(dry_run),
        "mode": mode,
        "source_path": clean,
        "skipped_already_generated": skipped_already,
        "requested": len(targets),
        "succeeded": ok_count,
        "failed": len(targets) - ok_count,
        "items": items,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pipeline Image d'inspiration -> Avatar VRM 1.0 + GLB Godot.")
    parser.add_argument("--source", required=True, help="Image ou dossier (Windows O:\\... ou Linux local).")
    parser.add_argument("--name", default="", help="Nom d'avatar souhaité (optionnel).")
    parser.add_argument("--mode", choices=["remix", "mpfb"], default="remix", help="Mode Blender (défaut: remix).")
    parser.add_argument("--batch-limit", type=int, default=3, help="Max images si --source est un dossier (1..10).")
    parser.add_argument("--dry-run", action="store_true", help="Analyse VLM + brief sans lancer Blender.")
    parser.add_argument("--include-generated", action="store_true", help="Ne pas ignorer les images déjà converties en VRM.")
    parser.add_argument("--vlm-model", default="", help="Forcer un modèle VLM spécifique.")
    parser.add_argument("--endpoint-url", default="", help="Forcer un endpoint VLM.")
    parser.add_argument("--base-model", default="", help="Forcer une base VRM (ex: Base_Vita_CC0.vrm).")
    args = parser.parse_args(argv)

    res = generate_vrm_batch(
        args.source,
        name=args.name,
        mode=args.mode,
        batch_limit=args.batch_limit,
        dry_run=args.dry_run,
        vlm_model=args.vlm_model,
        endpoint_url=args.endpoint_url,
        base_model_override=args.base_model,
        skip_generated=not args.include_generated,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
