"""win10_image_sorter.py — Tri visuel par lots d'images (Windows .10 ou Linux local) via VLM local.

Catégories déterministes :
  - 01_personnages_vrm
  - 02_creatures_monstres
  - 03_equipements_armes
  - 04_decors_architecture
  - 05_ui_concepts_divers

Exemples CLI :
  python win10_image_sorter.py --path "O:\\OneDrive\\Photos\\0 - A trier\\Pictures\\Inspiration pour MMORPG" --limit 25
  python win10_image_sorter.py --path "O:\\OneDrive\\Photos\\0 - A trier\\Pictures\\Inspiration pour MMORPG" --limit 25 --apply
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from blender_vrm_factory import KITBASH_ATTACHMENTS  # noqa: E402

SORT_CATEGORIES: tuple[str, ...] = (
    "01_personnages_vrm",
    "02_creatures_monstres",
    "03_equipements_armes",
    "04_decors_architecture",
    "05_ui_concepts_divers",
)

IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
)

VALID_STYLES: frozenset[str] = frozenset(
    {"cyber_scifi", "fantasy", "tactical", "casual", "dark_gothic"}
)

VALID_GENDERS: frozenset[str] = frozenset({"female", "male", "neutral"})

DEFAULT_REPORT_DIR = CURRENT_DIR / "output" / "image_sort_reports"
DEFAULT_OLLAMA_URL = "http://192.168.0.111:11434"
DEFAULT_OLLAMA_MODELS: tuple[str, ...] = (
    "huihui_ai/qwen3.5-abliterated:2B",
    "huihui_ai/gemma-4-abliterated:E4b-qat",
)
DEFAULT_STRATA_URL = "http://192.168.0.10:8080/v1"
WIN10_UPDATE_CMD = r"A:\LBG_Studios\packages\cortex\windows_agent\Agent_IA\MAJ_AGENT_IA.cmd"

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_WIN_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]")
_KITBASH_SET = frozenset(KITBASH_ATTACHMENTS)

_SORT_SYSTEM_PROMPT = (
    "Tu es un classificateur strict d'images d'inspiration MMORPG/3D.\n"
    "Réponds UNIQUEMENT par un objet JSON valide, sans texte autour.\n"
    "Catégories autorisées :\n"
    "- 01_personnages_vrm : personnage humanoïde (corps entier, buste, armure portée, portrait avatar/VRM)\n"
    "- 02_creatures_monstres : créature, bête, monstre, alien non humanoïde\n"
    "- 03_equipements_armes : arme, armure isolée, objet, prop, véhicule\n"
    "- 04_decors_architecture : paysage, ville, bâtiment, intérieur, biome, décor\n"
    "- 05_ui_concepts_divers : UI, logo, carte, texte, schéma, photo sans rapport\n"
    "Format JSON attendu :\n"
    '{"category":"01_personnages_vrm","confidence":0.85,"vrm_suitability":0.80,'
    '"subject_fr":"courte description <=120 car",'
    '"vrm_hints":{"gender":"female|male|neutral",'
    '"style":"cyber_scifi|fantasy|tactical|casual|dark_gothic",'
    '"primary_color":"#1E293B","accent_color":"#00E5FF","hair_color":"#1E293B",'
    '"attachments":["visor","pauldrons"]}}'
)


def is_windows_path(path_str: str) -> bool:
    return bool(_WIN_PATH_RE.match((path_str or "").strip()))


def _join_win_path(base: str, *parts: str) -> str:
    clean = base.rstrip("\\/")
    joined = "\\".join([clean, *(p.strip("\\/") for p in parts if p.strip("\\/"))])
    return joined


def _windows_agent_url() -> str:
    for key in ("LBG_AGENT_DESKTOP_URL", "CORTEX_AGENT_DESKTOP_URL", "AGENT_WINDOWS_URL"):
        cand = (os.getenv(key) or "").strip()
        if cand and not cand.endswith(":1") and "127.0.0.1:1" not in cand:
            return cand.rstrip("/")
    return "http://192.168.0.10:5005"


def _windows_approval_token() -> str:
    return (
        (os.getenv("LBG_DESKTOP_APPROVAL_TOKEN") or "").strip()
        or (os.getenv("LBG_DEVOPS_APPROVAL_TOKEN") or "").strip()
        or "confirmed"
    )


def invoke_win10_desktop(
    desktop_action: dict[str, Any],
    *,
    text: str = "",
    dry_run: bool = False,
    timeout_s: float = 25.0,
) -> dict[str, Any]:
    url = f"{_windows_agent_url()}/invoke"
    payload = {
        "actor_id": "gladys:image_sorter",
        "text": text or str(desktop_action.get("kind") or "image_sorter"),
        "context": {
            "desktop_dry_run": dry_run,
            "desktop_approval": _windows_approval_token(),
            "desktop_action": desktop_action,
        },
    }
    with httpx.Client(timeout=timeout_s) as client:
        resp = client.post(url, json=payload)
    if resp.status_code != 200:
        return {"ok": False, "outcome": f"http_{resp.status_code}", "error": resp.text[:300]}
    data = resp.json()
    return data if isinstance(data, dict) else {"ok": False, "outcome": "bad_response", "error": "Réponse invalide"}


def _is_outdated_agent_error(res: dict[str, Any]) -> bool:
    if res.get("ok"):
        return False
    outcome = str(res.get("outcome") or "").lower()
    err = str(res.get("error") or "").lower()
    if "unknown" in err or "inconnue" in err or "non support" in err or "unsupported" in err:
        return True
    if outcome in ("unsupported_action", "unknown_action", "unknown_kind", "bad_request") and (
        "read_image_b64" in err or "move_file" in err or "action" in err or "kind" in err
    ):
        return True
    return False


def _clamp_float(val: Any, default: float = 0.0) -> float:
    try:
        return max(0.0, min(1.0, float(val)))
    except (TypeError, ValueError):
        return default


def _sanitize_hex(val: Any, default: str) -> str:
    s = str(val or "").strip()
    if _HEX_COLOR_RE.match(s):
        return s.upper()
    return default


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        return {}
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def sanitize_classification(raw: dict[str, Any]) -> dict[str, Any]:
    cat = str(raw.get("category") or "").strip()
    if cat not in SORT_CATEGORIES:
        cat = "05_ui_concepts_divers"

    confidence = _clamp_float(raw.get("confidence"), 0.5)
    vrm_suitability = _clamp_float(
        raw.get("vrm_suitability"),
        0.7 if cat == "01_personnages_vrm" else 0.0,
    )
    if cat != "01_personnages_vrm" and vrm_suitability > 0.35:
        vrm_suitability = min(vrm_suitability, 0.35)

    subject_fr = re.sub(r"\s+", " ", str(raw.get("subject_fr") or "")).strip()[:120]

    hints_raw = raw.get("vrm_hints") if isinstance(raw.get("vrm_hints"), dict) else {}
    gender = str(hints_raw.get("gender") or "neutral").strip().lower()
    if gender not in VALID_GENDERS:
        gender = "neutral"
    style = str(hints_raw.get("style") or "cyber_scifi").strip().lower()
    if style not in VALID_STYLES:
        style = "cyber_scifi"

    atts_clean: list[str] = []
    raw_atts = hints_raw.get("attachments")
    if isinstance(raw_atts, list):
        for item in raw_atts:
            key = str(item or "").strip().lower()
            if key in _KITBASH_SET and key not in atts_clean:
                atts_clean.append(key)
            if len(atts_clean) >= 4:
                break

    return {
        "category": cat,
        "confidence": round(confidence, 3),
        "vrm_suitability": round(vrm_suitability, 3),
        "subject_fr": subject_fr,
        "vrm_hints": {
            "gender": gender,
            "style": style,
            "primary_color": _sanitize_hex(hints_raw.get("primary_color"), "#1E293B"),
            "accent_color": _sanitize_hex(hints_raw.get("accent_color"), "#00E5FF"),
            "hair_color": _sanitize_hex(hints_raw.get("hair_color"), "#1E293B"),
            "attachments": atts_clean,
        },
    }


def _strata_headers() -> dict[str, str]:
    tok = (os.getenv("LBG_GLADYS_TURBO_API_KEY") or os.getenv("LBG_GLADYS_VISION_API_KEY") or "").strip()
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def _probe_strata_model(base_url: str) -> str | None:
    try:
        with httpx.Client(timeout=httpx.Timeout(1.0, connect=0.8)) as client:
            resp = client.get(f"{base_url.rstrip('/')}/models", headers=_strata_headers() or None)
        if resp.status_code != 200:
            return None
        data = resp.json()
        items = data.get("data") or data.get("models") or []
        if items and isinstance(items[0], dict):
            return str(items[0].get("id") or items[0].get("name") or "") or None
    except Exception:
        return None
    return None


def _call_openai_vlm(
    base_url: str,
    model: str,
    image_b64: str,
    mime: str,
    system_prompt: str,
    user_prompt: str,
    *,
    max_tokens: int = 320,
    timeout_s: float = 60.0,
) -> tuple[str, str]:
    payload: dict[str, Any] = {
        "model": model,
        "temperature": 0.1,
        "max_tokens": max_tokens,
        "chat_template_kwargs": {"enable_thinking": False},
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_b64}"}},
                ],
            },
        ],
    }
    with httpx.Client(timeout=httpx.Timeout(timeout_s, connect=2.5)) as client:
        resp = client.post(
            f"{base_url.rstrip('/')}/chat/completions",
            json=payload,
            headers=_strata_headers() or None,
        )
    resp.raise_for_status()
    data = resp.json()
    content = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    return content, model


def _call_ollama_vlm(
    base_url: str,
    model: str,
    image_b64: str,
    system_prompt: str,
    user_prompt: str,
    *,
    num_predict: int = 320,
    timeout_s: float = 90.0,
) -> tuple[str, str]:
    payload: dict[str, Any] = {
        "model": model,
        "stream": False,
        "think": False,
        "format": "json",
        "options": {"temperature": 0.1, "num_predict": num_predict},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt, "images": [image_b64]},
        ],
    }
    with httpx.Client(timeout=httpx.Timeout(timeout_s, connect=3.0)) as client:
        resp = client.post(f"{base_url.rstrip('/')}/api/chat", json=payload)
    resp.raise_for_status()
    data = resp.json()
    content = str((data.get("message") or {}).get("content") or "")
    return content, model


def call_local_vlm_json(
    image_b64: str,
    *,
    mime: str = "image/jpeg",
    system_prompt: str,
    user_prompt: str,
    vlm_model: str = "",
    endpoint_url: str = "",
    ollama_models: tuple[str, ...] = DEFAULT_OLLAMA_MODELS,
    max_tokens: int = 320,
    timeout_s: float = 90.0,
) -> tuple[dict[str, Any], str, str]:
    """Appelle un VLM local (endpoint explicite -> Strata .10:8080 si actif -> Ollama .111:11434) et retourne (json, endpoint, model)."""
    errors: list[str] = []
    explicit = (endpoint_url or "").strip().rstrip("/")
    if explicit:
        is_ollama = ":11434" in explicit
        if is_ollama:
            models = (vlm_model.strip(),) if vlm_model.strip() else ollama_models
            for m in models:
                try:
                    raw, used = _call_ollama_vlm(
                        explicit, m, image_b64, system_prompt, user_prompt,
                        num_predict=max_tokens, timeout_s=timeout_s,
                    )
                    return _extract_json_object(raw), explicit, used
                except Exception as exc:
                    errors.append(f"{explicit}/{m}: {type(exc).__name__}: {exc}")
        else:
            model = vlm_model.strip() or _probe_strata_model(explicit) or "local-vision"
            try:
                raw, used = _call_openai_vlm(
                    explicit, model, image_b64, mime, system_prompt, user_prompt,
                    max_tokens=max_tokens, timeout_s=timeout_s,
                )
                return _extract_json_object(raw), explicit, used
            except Exception as exc:
                errors.append(f"{explicit}/{model}: {type(exc).__name__}: {exc}")
        raise RuntimeError(f"Échec VLM explicite : {' ; '.join(errors)}")

    # 1) Strata .10:8080 opportuniste (uniquement si actif et pas de modèle Ollama forcé)
    strata_url = (os.getenv("LBG_GLADYS_TURBO_URL") or DEFAULT_STRATA_URL).strip().rstrip("/")
    if not vlm_model.strip() and strata_url and ":8080" in strata_url:
        strata_model = _probe_strata_model(strata_url)
        if strata_model:
            try:
                raw, used = _call_openai_vlm(
                    strata_url, strata_model, image_b64, mime, system_prompt, user_prompt,
                    max_tokens=max_tokens, timeout_s=min(timeout_s, 60.0),
                )
                parsed = _extract_json_object(raw)
                if parsed:
                    return parsed, strata_url, used
            except Exception as exc:
                errors.append(f"strata({strata_url}): {type(exc).__name__}: {exc}")

    # 2) Défaut H24 fiable 0 € : Ollama .111:11434 (think=false obligatoire)
    ollama_url = (os.getenv("LBG_OLLAMA_LIGHT_URL") or DEFAULT_OLLAMA_URL).strip().rstrip("/")
    if ollama_url.endswith("/v1"):
        ollama_url = ollama_url[:-3].rstrip("/")
    models = (vlm_model.strip(),) if vlm_model.strip() else ollama_models
    for m in models:
        try:
            raw, used = _call_ollama_vlm(
                ollama_url, m, image_b64, system_prompt, user_prompt,
                num_predict=max_tokens, timeout_s=timeout_s,
            )
            parsed = _extract_json_object(raw)
            if parsed:
                return parsed, ollama_url, used
            errors.append(f"ollama({m}): JSON vide ou invalide")
        except Exception as exc:
            errors.append(f"ollama({m}): {type(exc).__name__}: {exc}")

    raise RuntimeError(f"Aucun VLM local disponible : {' ; '.join(errors)}")


def classify_image_b64(
    image_b64: str,
    *,
    mime: str = "image/jpeg",
    filename: str = "",
    vlm_model: str = "",
    endpoint_url: str = "",
) -> dict[str, Any]:
    user_prompt = (
        f"Classe cette image (nom de fichier : {filename or 'inconnu'}) "
        "et évalue si elle convient comme référence de personnage VRM 3D."
    )
    parsed, used_ep, used_model = call_local_vlm_json(
        image_b64,
        mime=mime,
        system_prompt=_SORT_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        vlm_model=vlm_model,
        endpoint_url=endpoint_url,
        ollama_models=DEFAULT_OLLAMA_MODELS,
        max_tokens=320,
        timeout_s=90.0,
    )
    result = sanitize_classification(parsed)
    result["vlm_endpoint"] = used_ep
    result["vlm_model"] = used_model
    return result


def encode_local_image_thumbnail(path: Path, *, max_dim: int = 512, jpeg_quality: int = 80) -> tuple[str, str]:
    from PIL import Image, ImageOps  # type: ignore[import-not-found]

    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode != "RGB":
            img = img.convert("RGB")
        img.thumbnail((max_dim, max_dim))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii"), "image/jpeg"


def _slugify(text: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", text or "").strip("_")
    return slug[-48:] if slug else "folder"


def _safe_move_local(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    final_dst = dst
    if final_dst.exists():
        for idx in range(1, 1000):
            cand = dst.with_name(f"{dst.stem}_{idx}{dst.suffix}")
            if not cand.exists():
                final_dst = cand
                break
    shutil.move(str(src), str(final_dst))
    return final_dst


def sort_images_folder(
    folder_path: str,
    *,
    limit: int = 25,
    dry_run: bool = True,
    vlm_model: str = "",
    endpoint_url: str = "",
    report_dir: Path | None = None,
) -> dict[str, Any]:
    """Trie par lots les images racine d'un dossier (Windows .10 ou Linux local) dans les 5 catégories."""
    clean_path = (folder_path or "").strip()
    if not clean_path:
        return {"ok": False, "error": "Chemin de dossier requis."}

    eff_limit = max(1, min(int(limit or 25), 200))
    win_mode = is_windows_path(clean_path)
    started = time.time()

    # 1. Listing racine
    image_items: list[dict[str, Any]] = []
    if win_mode:
        ls_res = invoke_win10_desktop(
            {"kind": "list_dir", "path": clean_path, "max_depth": 1, "max_entries": 500},
            text=f"sort_list_dir {clean_path}",
            dry_run=False,
        )
        if not ls_res.get("ok"):
            return {
                "ok": False,
                "error": ls_res.get("error") or "Impossible de lister le dossier Windows.",
                "outcome": ls_res.get("outcome"),
                "path": clean_path,
            }
        for entry in ls_res.get("entries") or []:
            if not isinstance(entry, dict) or entry.get("is_dir"):
                continue
            ext = str(entry.get("ext") or Path(str(entry.get("name") or "")).suffix).lower()
            if ext in IMAGE_EXTENSIONS:
                image_items.append({"name": str(entry["name"]), "path": str(entry["path"]), "ext": ext})
        truncated_root = bool(ls_res.get("truncated", False))
    else:
        root = Path(clean_path).expanduser().resolve()
        if not root.is_dir():
            return {"ok": False, "error": f"Dossier local introuvable : {root}", "path": str(root)}
        for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if child.is_file() and child.suffix.lower() in IMAGE_EXTENSIONS:
                image_items.append({"name": child.name, "path": str(child), "ext": child.suffix.lower()})
        truncated_root = False
        clean_path = str(root)

    batch = image_items[:eff_limit]
    counts: dict[str, int] = {cat: 0 for cat in SORT_CATEGORIES}
    results: list[dict[str, Any]] = []
    vrm_candidates: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    moved_count = 0

    for idx, item in enumerate(batch):
        name = item["name"]
        src_path = item["path"]
        try:
            if win_mode:
                img_res = invoke_win10_desktop(
                    {"kind": "read_image_b64", "path": src_path, "max_dim": 512, "jpeg_quality": 80},
                    text=f"read_image_b64 {name}",
                    dry_run=False,
                    timeout_s=30.0,
                )
                if not img_res.get("ok"):
                    if idx == 0 and _is_outdated_agent_error(img_res):
                        return {
                            "ok": False,
                            "needs_win10_agent_update": True,
                            "error": (
                                "Agent_IA sur Windows .10 ne supporte pas encore `read_image_b64`. "
                                f"Exécuter : {WIN10_UPDATE_CMD}"
                            ),
                            "update_cmd": WIN10_UPDATE_CMD,
                            "agent_response": img_res,
                        }
                    errors.append({"file": name, "step": "read_image_b64", "error": img_res.get("error")})
                    continue
                img_b64 = str(img_res.get("b64") or "")
                mime = str(img_res.get("mime") or "image/jpeg")
            else:
                img_b64, mime = encode_local_image_thumbnail(Path(src_path), max_dim=512, jpeg_quality=80)

            cls = classify_image_b64(
                img_b64,
                mime=mime,
                filename=name,
                vlm_model=vlm_model,
                endpoint_url=endpoint_url,
            )
        except Exception as exc:
            errors.append({"file": name, "step": "classify", "error": f"{type(exc).__name__}: {exc}"})
            continue

        cat = cls["category"]
        counts[cat] = counts.get(cat, 0) + 1
        dst_path = _join_win_path(clean_path, cat, name) if win_mode else str(Path(clean_path) / cat / name)

        move_status = "dry_run"
        final_dst = dst_path
        if not dry_run:
            if win_mode:
                mv_res = invoke_win10_desktop(
                    {"kind": "move_file", "path": src_path, "dst": dst_path, "overwrite": False, "deduplicate": True},
                    text=f"move_file {name} -> {cat}",
                    dry_run=False,
                    timeout_s=20.0,
                )
                if not mv_res.get("ok"):
                    if _is_outdated_agent_error(mv_res):
                        return {
                            "ok": False,
                            "needs_win10_agent_update": True,
                            "error": (
                                "Agent_IA sur Windows .10 ne supporte pas encore `move_file`. "
                                f"Exécuter : {WIN10_UPDATE_CMD}"
                            ),
                            "update_cmd": WIN10_UPDATE_CMD,
                            "agent_response": mv_res,
                        }
                    move_status = "error"
                    errors.append({"file": name, "step": "move_file", "error": mv_res.get("error")})
                else:
                    move_status = "moved"
                    final_dst = str(mv_res.get("dst") or dst_path)
                    moved_count += 1
            else:
                try:
                    moved_p = _safe_move_local(Path(src_path), Path(dst_path))
                    move_status = "moved"
                    final_dst = str(moved_p)
                    moved_count += 1
                except Exception as exc:
                    move_status = "error"
                    errors.append({"file": name, "step": "move_file", "error": f"{type(exc).__name__}: {exc}"})

        record = {
            "file": name,
            "src": src_path,
            "dst": final_dst,
            "status": move_status,
            **cls,
        }
        results.append(record)
        if cat == "01_personnages_vrm":
            vrm_candidates.append(record)

    vrm_candidates.sort(key=lambda r: float(r.get("vrm_suitability") or 0.0), reverse=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    remaining = max(0, len(image_items) - (moved_count if not dry_run else 0))

    report: dict[str, Any] = {
        "ok": True,
        "timestamp": ts,
        "folder": clean_path,
        "mode": "windows_agent" if win_mode else "local",
        "dry_run": bool(dry_run),
        "total_images_found_root": len(image_items),
        "root_listing_truncated": truncated_root,
        "processed": len(results),
        "moved": moved_count,
        "errors_count": len(errors),
        "remaining_in_root": remaining,
        "elapsed_s": round(time.time() - started, 2),
        "counts_by_category": counts,
        "vrm_candidates": vrm_candidates,
        "results": results,
        "errors": errors,
    }

    out_dir = report_dir or DEFAULT_REPORT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / f"sort_{_slugify(clean_path)}_{ts}.json"
    manifest_path = out_dir / "latest_manifest.json"
    payload_str = json.dumps(report, indent=2, ensure_ascii=False)
    report_path.write_text(payload_str, encoding="utf-8")
    manifest_path.write_text(payload_str, encoding="utf-8")
    report["report_path"] = str(report_path)
    report["manifest_path"] = str(manifest_path)

    # Manifeste miroir best-effort sur Windows lorsque apply réel
    if win_mode and not dry_run:
        try:
            manifest_win = _join_win_path(clean_path, "_tri_manifest.json")
            invoke_win10_desktop(
                {"kind": "write_document", "path": manifest_win, "content": payload_str, "overwrite": True},
                text="write _tri_manifest.json",
                dry_run=False,
                timeout_s=15.0,
            )
            report["windows_manifest"] = manifest_win
        except Exception:
            pass

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tri visuel par lots d'images (.10 ou local) via VLM local.")
    parser.add_argument("--path", required=True, help="Chemin du dossier (Windows O:\\... ou Linux local).")
    parser.add_argument("--limit", type=int, default=25, help="Nombre max d'images à traiter (1..200).")
    parser.add_argument("--apply", action="store_true", help="Déplace réellement les fichiers (sinon dry-run).")
    parser.add_argument("--vlm-model", default="", help="Forcer un modèle VLM spécifique.")
    parser.add_argument("--endpoint-url", default="", help="Forcer un endpoint VLM (Ollama ou OpenAI-compat).")
    args = parser.parse_args(argv)

    res = sort_images_folder(
        args.path,
        limit=args.limit,
        dry_run=not args.apply,
        vlm_model=args.vlm_model,
        endpoint_url=args.endpoint_url,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
