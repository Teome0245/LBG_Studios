"""Audit Ollama dual-host — heavy 110 + light 111 vs config LBG."""

from __future__ import annotations

import os
from typing import Any

import httpx

# Rôles REASON dont le modèle doit être présent sur le nœud light (111).
_LIGHT_ROLES = frozenset({"reason_router", "reason_json", "reason_fast"})

# Rôles legacy / advisory — n'échouent pas l'audit ops (warning seulement).
_ADVISORY_ROLES = frozenset({"companion", "dialogue_local_uncensored", "reason_uncensored"})
_LEGACY_MODEL_PREFIXES = ("phi4-mini", "gemma3:4b")


def ollama_base_url() -> str:
    """Endpoint heavy (110), qui peut être Ollama ou llama-server OpenAI-compatible."""
    for key in (
        "PROBE_OLLAMA_HEAVY_URL",
        "LBG_REASON_HEAVY_BASE_URL",
        "LBG_REASON_LOCAL_BASE_URL",
        "LBG_TEAM_OPS_OLLAMA_URL",
    ):
        raw = os.environ.get(key, "").strip()
        if raw:
            return raw.rstrip("/")
    base = os.environ.get("OLLAMA_BASE_URL", "").strip().rstrip("/")
    if base and "192.168.0.111" not in base.lower():
        return base
    return "http://192.168.0.110:8085/v1"


def light_ollama_base_url() -> str:
    return (
        os.environ.get("LBG_REASON_LIGHT_BASE_URL", "").strip()
        or os.environ.get("LBG_REASON_ROUTER_BASE_URL", "").strip()
        or os.environ.get("LBG_REASON_JSON_BASE_URL", "").strip()
        or "http://192.168.0.111:11434"
    ).rstrip("/")


def _ollama_host_hint() -> str:
    base = ollama_base_url().lower()
    if "11434" in base or "ollama" in base:
        return base
    return "192.168.0.110:11434"


def _base_url_for_role(role: str) -> str:
    """URL associée au rôle (light 111 pour router/json, sinon heavy 110)."""
    light = light_ollama_base_url()
    if role in _LIGHT_ROLES and light:
        return light
    mapping = {
        "dialogue_local": "LBG_DIALOGUE_LLM_BASE_URL",
        "dialogue_local_uncensored": "LBG_DIALOGUE_LLM_BASE_URL",
        "dialogue_fast": "LBG_DIALOGUE_FAST_BASE_URL",
        "reason_default": "LBG_REASON_HEAVY_BASE_URL",
        "reason_forge": "LBG_REASON_HEAVY_BASE_URL",
        "reason_router": "LBG_REASON_LIGHT_BASE_URL",
        "reason_json": "LBG_REASON_LIGHT_BASE_URL",
        "reason_fast": "LBG_REASON_LIGHT_BASE_URL",
        "reason_code": "LBG_REASON_HEAVY_BASE_URL",
        "reason_pm": "LBG_REASON_HEAVY_BASE_URL",
        "reason_uncensored": "LBG_REASON_HEAVY_BASE_URL",
        "jobs_planner": "LBG_JOBS_PLANNER_LLM_BASE_URL",
        "companion": "LBG_COMPANION_LLM_BASE_URL",
    }
    key = mapping.get(role, "")
    if not key:
        return ollama_base_url()
    raw = os.environ.get(key, "").strip()
    if role in _LIGHT_ROLES:
        return (raw or light or ollama_base_url()).rstrip("/")
    return (raw or ollama_base_url()).rstrip("/")


def _is_local_ollama_base(url: str) -> bool:
    u = (url or "").strip().lower()
    if not u:
        return True
    if ":11434" in u:
        return True
    return any(h in u for h in ("192.168.0.110", "192.168.0.111", "127.0.0.1", "localhost"))


def _configured_models() -> dict[str, str]:
    """Modèles effectivement utilisés (env ou défauts `reason_route_matrix`)."""
    from team.reason_llm import reason_local_model

    return {
        "dialogue_local": os.environ.get("LBG_DIALOGUE_LLM_MODEL", "").strip(),
        "dialogue_local_uncensored": os.environ.get("LBG_DIALOGUE_LLM_MODEL_UNCENSORED", "").strip()
        or os.environ.get("LBG_REASON_MODEL_UNCENSORED", "").strip(),
        "dialogue_fast": os.environ.get("LBG_DIALOGUE_FAST_MODEL", "").strip(),
        "reason_default": reason_local_model(profile="default"),
        "reason_forge": reason_local_model(profile="forge"),
        "reason_router": reason_local_model(profile="router"),
        "reason_json": reason_local_model(profile="json"),
        "reason_code": reason_local_model(profile="code"),
        "reason_pm": reason_local_model(profile="pm"),
        "reason_fast": reason_local_model(profile="fast"),
        "reason_uncensored": reason_local_model(profile="uncensored")
        if (
            os.environ.get("LBG_REASON_MODEL_UNCENSORED", "").strip()
            or os.environ.get("LBG_DIALOGUE_LLM_MODEL_UNCENSORED", "").strip()
        )
        else "",
        "jobs_planner": os.environ.get("LBG_JOBS_PLANNER_LLM_MODEL", "").strip(),
        "companion": os.environ.get("LBG_COMPANION_LLM_MODEL", "").strip(),
    }


def _fetch_tags(base: str, *, timeout: float = 10.0) -> dict[str, Any]:
    normalized_base = base.rstrip("/")
    endpoint = (
        f"{normalized_base}/models"
        if normalized_base.endswith("/v1")
        else f"{normalized_base}/api/tags"
    )
    with httpx.Client(timeout=httpx.Timeout(timeout)) as client:
        r = client.get(endpoint)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict):
            raise RuntimeError("réponse d’inventaire modèles invalide")
        models_raw = data.get("data") or data.get("models") or []
        installed: list[dict[str, Any]] = []
        names: set[str] = set()
        for m in models_raw:
            if not isinstance(m, dict):
                continue
            name = str(m.get("name") or m.get("id") or m.get("model") or "")
            if name:
                names.add(name)
                details = m.get("details") if isinstance(m.get("details"), dict) else {}
                meta = m.get("meta") if isinstance(m.get("meta"), dict) else {}
                installed.append(
                    {
                        "name": name,
                        "size_gb": round(int(m.get("size") or meta.get("size") or 0) / 1e9, 2),
                        "params": details.get("parameter_size") or meta.get("n_params"),
                        "quant": details.get("quantization_level") or meta.get("ftype"),
                        "family": details.get("family") or meta.get("family"),
                    }
                )
        return {"installed": installed, "names": names}


def _model_available(name: str, installed: set[str]) -> bool:
    if not name:
        return True
    if name in installed:
        return True
    base = name.split(":")[0]
    return any(n.startswith(base + ":") or n == base for n in installed)


def _recommendations(
    *,
    heavy_installed: list[dict[str, Any]],
    light_installed: list[dict[str, Any]],
    config: dict[str, str],
    gaps: list[str],
    light_url: str,
    heavy_url: str,
) -> list[str]:
    heavy_names = {m["name"] for m in heavy_installed}
    light_names = {m["name"] for m in light_installed}
    recs: list[str] = []

    has_e2b = any("e2b" in n for n in heavy_names)
    has_26b = any("26b" in n for n in heavy_names)
    heavy_names_l = {n.lower() for n in heavy_names}
    has_light = len(light_names) > 0

    if gaps:
        recs.append("Corriger les modèles manquants sur les endpoints heavy `.110` ou light `.111`.")

    if has_light:
        recs.append(
            f"Routage/JSON sur light {light_url} — modèles : {', '.join(sorted(light_names)[:6])}."
        )
    else:
        recs.append(
            "Light 111 vide/injoignable — LBG_REASON_LIGHT_BASE_URL + pull "
            "qwen3.5-abliterated:2B (Clean) et qwen3.5-abliterated:0.8B (Fast) sur le NUC. "
            "Ne pas réintroduire gemma3:4b (écarté). Voir docs/local_llm_route_matrix.md."
        )

    has_e4b = any("e4b-qat" in n.lower() for n in heavy_names)
    if has_e4b:
        recs.append(
            "Forge/Iris : LBG_REASON_MODEL_FORGE=huihui_ai/gemma-4-abliterated:E4b-qat (heavy 110)."
        )
    has_ablit_12 = any(
        "gemma-4-abliterated" in n and "12b" in n for n in heavy_names_l
    ) or any(
        n.endswith(":12b") and "abliterated" in n and "gemma" in n for n in heavy_names_l
    )
    has_ablit_9 = any(
        "qwen3.5-abliterated" in n and ("9b" in n or ":9b" in n) for n in heavy_names_l
    )
    has_ablit_27 = any(
        "qwen3.8-abliterated" in n and "27b" in n for n in heavy_names_l
    )
    has_qwen38_plain = any(
        "qwen3.8" in n and "abliterated" not in n for n in heavy_names_l
    )
    has_qwen_coder = any("qwen2.5-coder" in n or "qwen3-coder" in n for n in heavy_names_l)
    if has_qwen_coder:
        recs.append(
            "Heavy `.110` expose Qwen Coder ; profils lourds unifiés via LBG_REASON_HEAVY_SINGLE_MODEL."
        )
    if has_ablit_12:
        recs.append(
            "PM/dialogue : huihui_ai/gemma-4-abliterated:12b-qat sur heavy 110 "
            "(≤12B uncensored — garde-fous maturité A/B/C ; pas d'alias :12b)."
        )
    elif has_ablit_9:
        recs.append(
            "qwen3.5-abliterated:9b encore présent — migrer code/PM/dialogue vers "
            "huihui_ai/gemma-4-abliterated:12b (qualité code)."
        )
    elif has_ablit_27:
        recs.append(
            "Legacy 27b encore présent — migrer code/PM/dialogue vers "
            "huihui_ai/gemma-4-abliterated:12b (matrice ≤12B)."
        )
    elif has_qwen38_plain:
        recs.append(
            "Code/PM/dialogue : qwen3.8:27b encore routé — migrer vers "
            "huihui_ai/gemma-4-abliterated:12b."
        )
    elif has_26b:
        recs.append(
            "Code/PM : gemma4:26b encore présent — migrer vers "
            "huihui_ai/gemma-4-abliterated:12b si matrice à jour."
        )

    unc = (config.get("dialogue_local_uncensored") or config.get("reason_uncensored") or "").strip()
    if unc:
        if _model_available(unc, heavy_names):
            recs.append(
                f"Uncensored / Prométhée : {unc} présent sur 110 "
                "(maturity C + rôle contrarian)."
            )
        else:
            recs.append(f"Modèle uncensored absent sur heavy `.110` : {unc}.")

    if not os.environ.get("LBG_REASON_LIGHT_BASE_URL", "").strip():
        recs.append("Poser LBG_REASON_LIGHT_BASE_URL=http://192.168.0.111:11434 sur 140.")

    if heavy_url.rstrip("/").endswith("/v1"):
        recs.append("Heavy `.110` = llama-server OpenAI-compatible :8085/v1 ; Ollama :11434 reste OFF.")
    else:
        recs.append("Heavy `.110` = endpoint Ollama ; vérifier son URL et ses modèles exposés.")
        recs.append("CT heavy : OLLAMA_MAX_LOADED_MODELS=1 pour éviter le swap.")
    recs.append(
        "CT light 111 : même contrainte (OLLAMA_MAX_LOADED_MODELS=1) ; "
        "swap saturé avec RAM libre → restart ollama (watchdog mémoire couvre light)."
    )

    return recs


def _audit_one_host(base: str, *, tier: str) -> dict[str, Any]:
    try:
        tags = _fetch_tags(base)
        return {
            "ok": True,
            "tier": tier,
            "base_url": base,
            "model_count": len(tags["installed"]),
            "installed": tags["installed"],
            "names": sorted(tags["names"]),
            "error": None,
        }
    except Exception as exc:
        return {
            "ok": False,
            "tier": tier,
            "base_url": base,
            "model_count": 0,
            "installed": [],
            "names": [],
            "error": str(exc),
        }


def audit_ollama_lan(*, base_url: str | None = None) -> dict[str, Any]:
    """Audit dual : modèles heavy (110) + light (111) vs rôles LBG."""
    heavy_url = (base_url or ollama_base_url()).rstrip("/")
    light_url = light_ollama_base_url()
    config = _configured_models()
    missing: list[dict[str, str]] = []

    heavy = _audit_one_host(heavy_url, tier="heavy")
    light = _audit_one_host(light_url, tier="light")

    heavy_names: set[str] = set(heavy.get("names") or [])
    light_names: set[str] = set(light.get("names") or [])

    warnings: list[str] = []
    blocking_gaps: list[str] = []

    if heavy.get("error"):
        blocking_gaps.append(f"heavy injoignable ({heavy_url}): {heavy['error']}")
    if light.get("error"):
        blocking_gaps.append(f"light injoignable ({light_url}): {light['error']}")

    for role, model in config.items():
        if not model:
            continue
        role_url = _base_url_for_role(role)
        if not _is_local_ollama_base(role_url):
            continue
        norm_role_url = role_url.rstrip("/").removesuffix("/v1")
        norm_light_url = light_url.rstrip("/").removesuffix("/v1")
        if role in _LIGHT_ROLES or (norm_light_url and norm_role_url == norm_light_url):
            pool, label = light_names, "111-light"
        else:
            pool, label = heavy_names, "110-heavy"
        if _model_available(model, pool):
            continue
        entry = f"{role}: {model} absent sur {label}"
        missing.append({"role": role, "model": model, "base_url": role_url, "host": label})
        is_legacy = any(model.startswith(p) or p in model for p in _LEGACY_MODEL_PREFIXES)
        if role in _ADVISORY_ROLES or is_legacy:
            warnings.append(f"{entry} (advisory)")
            continue
        blocking_gaps.append(entry)

    gaps = blocking_gaps + warnings

    failover = os.environ.get("LBG_REASON_LIGHT_FAILOVER_HEAVY", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    ok = bool(heavy.get("ok")) and len(heavy_names) > 0
    heavy_blocking = [g for g in blocking_gaps if "110-heavy" in g or g.startswith("heavy injoignable")]
    if heavy_blocking:
        ok = False
    # Light KO ou modèle light manquant : OK soft si failover heavy (gemma4:e2b sur 110).
    light_blocking = [
        g for g in blocking_gaps if "111-light" in g or g.startswith("light injoignable")
    ]
    if light_blocking:
        if failover and heavy.get("ok") and len(heavy_names) > 0 and not heavy_blocking:
            for g in light_blocking:
                warnings.append(f"{g} (failover heavy actif)")
            blocking_gaps = [g for g in blocking_gaps if g not in light_blocking]
            gaps = blocking_gaps + warnings
            ok = True
        else:
            ok = False

    recs = _recommendations(
        heavy_installed=list(heavy.get("installed") or []),
        light_installed=list(light.get("installed") or []),
        config=config,
        gaps=gaps,
        light_url=light_url,
        heavy_url=heavy_url,
    )

    return {
        "ok": ok,
        "track": "local_llm_audit_dual_110_111",
        "base_url": heavy_url,
        "light_base_url": light_url,
        "model_count": int(heavy.get("model_count") or 0) + int(light.get("model_count") or 0),
        "installed": list(heavy.get("installed") or []),
        "heavy": {k: v for k, v in heavy.items() if k != "installed"} | {"installed": heavy.get("installed")},
        "light": {k: v for k, v in light.items() if k != "installed"} | {"installed": light.get("installed")},
        "configured": config,
        "gaps": gaps,
        "blocking_gaps": blocking_gaps,
        "warnings": warnings,
        "missing_models": missing,
        "recommendations": recs,
        "host_role": "dual_llm_110_heavy_111_light",
        "gpu": False,
        "topology": {
            "heavy": heavy_url,
            "light": light_url,
        },
    }
