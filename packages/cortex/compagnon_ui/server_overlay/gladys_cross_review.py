"""Gladys Cross-Review — Niveau 4 Vibeworker : relecture croisée par un 2e modèle indépendant.

Combine :
1. Une passe déterministe 0 € (secrets exposés, mutations dures interdites au LLM libre,
   SQL destructif, chemins legacy, fichiers critiques).
2. Une passe facultative par un 2e modèle local **distinct** du modèle producteur
   (matrice locale `.10:8085`/`.10:8080`, `.110:8085`, `.111:11434`), avec
   `enable_thinking: false` / `think: false` et dégradation propre si indisponible.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Awaitable, Callable

import httpx

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openai_or_anthropic_key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("huggingface_token", re.compile(r"\bhf_[A-Za-z0-9]{16,}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{12,}\b")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+([A-Za-z0-9._\-+/=]{16,})")),
    (
        "hardcoded_secret",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret|token|password|passwd)[\"']?\s*[:=]\s*[\"']([A-Za-z0-9_\-./+=]{12,})[\"']"
        ),
    ),
)

_DESTRUCTIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("rm_rf", re.compile(r"(?i)\brm\s+-[a-z]*r[a-z]*f\b")),
    ("sql_drop", re.compile(r"(?i)\bDROP\s+(?:TABLE|VIEW|SCHEMA|DATABASE)\b")),
    ("sql_truncate", re.compile(r"(?i)\bTRUNCATE\s+TABLE\b")),
    ("sql_delete_broad", re.compile(r"(?i)\bDELETE\s+FROM\s+[A-Za-z0-9_.`\"]+\s*(?:;|$|\n|\bWHERE\s+1\s*=\s*1\b)")),
)

_LEGACY_PATH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("legacy_lbg_ia_mmorpg", re.compile(r"\bLBG_IA_MMORPG\b")),
    ("legacy_new_mmo", re.compile(r"\bnew_mmo\b")),
    ("legacy_mmo_server", re.compile(r"\bmmmorpg_server\b|\bmmo_server\b")),
)

_HARD_MUTATION_KEYWORDS: tuple[str, ...] = (
    "combat",
    "economy",
    "economie",
    "économie",
    "craft",
    "quest",
    "quete",
    "quête",
    "reputation",
    "réputation",
)

_CRITICAL_PATH_MARKERS: tuple[str, ...] = (
    "packages/prime-hub/",
    "packages/cortex/backend/main.py",
    "packages/cortex/backend/config.py",
    "overlay.map",
    "OBJECTIVES.md",
    "docs/OBJECTIVES.md",
)

_REVIEW_SYSTEM_PROMPT = (
    "Tu es un relecteur technique indépendant (Niveau 4 fiabilité LBG Studios). "
    "Cherche uniquement ce qui cloche : bugs, hallucinations, données inventées, "
    "risques sécurité/secrets, violations des règles LBG O1/O2/O3 ou mutations dures "
    "(combat/économie/craft/quête/réputation par LLM libre). "
    "Réponds UNIQUEMENT en JSON valide : "
    '{"verdict":"ok"|"issues_found"|"blocked","issues":[{"severity":"high"|"medium"|"low","detail":"..."}]}'
)


def _redact_secrets(text: str) -> str:
    out = str(text or "")
    for _, pat in _SECRET_PATTERNS:
        out = pat.sub("[REDACTED]", out)
    return out


def _normalize_id(value: str) -> str:
    return re.sub(r"[^a-z0-9:._/-]+", "", (value or "").strip().lower())


def run_deterministic_checks(
    content: str,
    *,
    context: str = "",
    affected_files: list[str] | None = None,
) -> dict[str, Any]:
    """Passe 1 déterministe 0 € sur le contenu proposé et les fichiers ciblés."""
    text = str(content or "")
    combined = f"{context}\n{text}"
    flags: list[dict[str, str]] = []
    blocked = False
    requires_hitl = False

    # 1. Secrets / clés exposées
    for name, pat in _SECRET_PATTERNS:
        if pat.search(text):
            flags.append(
                {
                    "severity": "high",
                    "code": f"secret:{name}",
                    "detail": f"Motif sensible détecté ({name}) — ne jamais exposer ni commiter de secret.",
                }
            )
            blocked = True
            requires_hitl = True

    # 2. Commandes / SQL destructifs
    for name, pat in _DESTRUCTIVE_PATTERNS:
        if pat.search(text):
            flags.append(
                {
                    "severity": "high",
                    "code": f"destructive:{name}",
                    "detail": f"Opération potentiellement destructive détectée ({name}) — validation humaine requise.",
                }
            )
            blocked = True
            requires_hitl = True

    # 3. Références legacy interdites pour nouvelles features
    for name, pat in _LEGACY_PATH_PATTERNS:
        if pat.search(text):
            flags.append(
                {
                    "severity": "medium",
                    "code": f"legacy:{name}",
                    "detail": f"Référence legacy détectée ({name}) — les nouvelles features visent cortex / prime-hub / prime-client.",
                }
            )

    # 4. Mutations dures métier (règle canon OBJECTIVES.md)
    low = combined.lower()
    matched_hard = [kw for kw in _HARD_MUTATION_KEYWORDS if re.search(rf"\b{re.escape(kw)}\b", low)]
    if matched_hard:
        flags.append(
            {
                "severity": "medium",
                "code": "hard_mutation_domain",
                "detail": (
                    f"Domaine sensible détecté ({', '.join(sorted(set(matched_hard)))}) : "
                    "vérifier qu'aucun LLM libre ne mute directement ces états."
                ),
            }
        )
        requires_hitl = True

    # 5. Fichiers critiques
    crit_hits: list[str] = []
    for path in affected_files or []:
        norm = str(path or "").replace("\\", "/")
        if any(marker in norm for marker in _CRITICAL_PATH_MARKERS):
            crit_hits.append(norm)
    if crit_hits:
        flags.append(
            {
                "severity": "medium",
                "code": "critical_files",
                "detail": f"Fichiers critiques impactés ({len(crit_hits)}) : {', '.join(crit_hits[:4])}.",
            }
        )
        requires_hitl = True

    return {
        "flags": flags,
        "blocked": blocked,
        "requires_human_validation": requires_hitl,
    }


def build_reviewer_candidates() -> list[dict[str, Any]]:
    """Construit la liste ordonnée des candidats LLM locaux de relecture."""
    candidates: list[dict[str, Any]] = []
    turbo_raw = os.getenv(
        "LBG_GLADYS_TURBO_URL",
        "http://192.168.0.10:8085/v1,http://192.168.0.10:8080/v1",
    )
    turbo_models_raw = os.getenv(
        "LBG_GLADYS_TURBO_MODEL",
        "cascade-3-30b-a3b,qwen4-35b-a3b-ud-iq3_xxs",
    )
    turbo_models = [m.strip() for m in turbo_models_raw.split(",") if m.strip()] or ["cascade-3-30b-a3b"]
    turbo_key = os.getenv("LBG_GLADYS_TURBO_API_KEY", "").strip()
    for url in (u.strip().rstrip("/") for u in turbo_raw.split(",") if u.strip()):
        if ":8080" in url and len(turbo_models) >= 2:
            model_for_url = turbo_models[1]
        else:
            model_for_url = turbo_models[0]
        candidates.append(
            {
                "name": f"turbo:{url}",
                "url": url,
                "model": model_for_url,
                "api_key": turbo_key if ":8080" in url else "",
                "is_ollama": False,
            }
        )

    heavy_url = os.getenv("LBG_LLAMA_SERVER_URL", "http://192.168.0.110:8085/v1").rstrip("/")
    heavy_model = os.getenv("LBG_LLAMA_MODEL_NAME", "huihui_ai/qwen3-coder-abliterated:30b")
    candidates.append(
        {
            "name": "heavy_110",
            "url": heavy_url,
            "model": heavy_model,
            "api_key": "",
            "is_ollama": False,
        }
    )

    light_url = os.getenv("LBG_GLADYS_FALLBACK_URL", "http://192.168.0.111:11434/v1").rstrip("/")
    light_model = os.getenv("LBG_GLADYS_FALLBACK_MODEL", "huihui_ai/gemma-4-abliterated:E4b-qat")
    candidates.append(
        {
            "name": "light_111",
            "url": light_url,
            "model": light_model,
            "api_key": "",
            "is_ollama": True,
        }
    )
    return candidates


def select_independent_reviewer(
    producer_model: str = "",
    *,
    candidates: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Choisit un relecteur **distinct** du modèle producteur (jamais auto-relecture si alternative)."""
    pool = candidates if candidates is not None else build_reviewer_candidates()
    prod = _normalize_id(producer_model)
    for cand in pool:
        cand_model = _normalize_id(str(cand.get("model") or ""))
        cand_url = _normalize_id(str(cand.get("url") or ""))
        if not prod:
            return cand
        if prod != cand_model and prod not in cand_model and cand_model not in prod and prod not in cand_url:
            return cand
    return None


def _parse_reviewer_json(raw_text: str) -> dict[str, Any] | None:
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return None
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 2:
            cleaned = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:]).strip()
    match = re.search(r"\{[\s\S]*\}", cleaned)
    if match:
        cleaned = match.group(0)
    try:
        parsed = json.loads(cleaned)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(parsed, dict):
        return None
    verdict = str(parsed.get("verdict") or "").strip().lower()
    if verdict not in ("ok", "issues_found", "blocked"):
        verdict = "issues_found" if parsed.get("issues") else "ok"
    issues_raw = parsed.get("issues") if isinstance(parsed.get("issues"), list) else []
    issues: list[dict[str, str]] = []
    for item in issues_raw[:12]:
        if isinstance(item, dict):
            sev = str(item.get("severity") or "medium").strip().lower()
            if sev not in ("high", "medium", "low"):
                sev = "medium"
            detail = str(item.get("detail") or "").strip()[:400]
            if detail:
                issues.append({"severity": sev, "detail": detail})
        elif isinstance(item, str) and item.strip():
            issues.append({"severity": "medium", "detail": item.strip()[:400]})
    return {"verdict": verdict, "issues": issues}


async def _default_http_post(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_s: float,
) -> tuple[int, dict[str, Any]]:
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        resp = await client.post(url, headers=headers, json=payload)
        try:
            body = resp.json()
        except Exception:
            body = {}
        return resp.status_code, body if isinstance(body, dict) else {}


async def cross_review_output(
    content: str,
    *,
    context: str = "",
    producer_model: str = "",
    affected_files: list[str] | None = None,
    mode: str = "auto",
    timeout_s: float = 45.0,
    http_post_fn: Callable[[str, dict[str, str], dict[str, Any], float], Awaitable[tuple[int, dict[str, Any]]]] | None = None,
) -> dict[str, Any]:
    """Relecture croisée complète : garde-fous déterministes + 2e modèle local indépendant."""
    review_mode = (mode or "auto").strip().lower()
    if review_mode not in ("auto", "static", "strict"):
        return {"ok": False, "error": f"Mode invalide '{mode}' (attendu: auto|static|strict)."}

    det = run_deterministic_checks(content, context=context, affected_files=affected_files)
    det_flags = det["flags"]
    blocked = bool(det["blocked"])
    requires_hitl = bool(det["requires_human_validation"])

    llm_reviewed = False
    llm_skip_reason = ""
    reviewer_model = ""
    reviewer_url = ""
    llm_verdict = "skipped"
    llm_issues: list[dict[str, str]] = []

    if review_mode == "static":
        llm_skip_reason = "static_mode"
    else:
        pool = build_reviewer_candidates()
        # Ordonner en mettant d'abord le premier indépendant trouvé puis les autres indépendants
        primary = select_independent_reviewer(producer_model, candidates=pool)
        ordered_candidates: list[dict[str, Any]] = []
        if primary is not None:
            ordered_candidates.append(primary)
            for cand in pool:
                if cand is primary:
                    continue
                if select_independent_reviewer(producer_model, candidates=[cand]) is not None:
                    ordered_candidates.append(cand)
        if not ordered_candidates:
            llm_skip_reason = "no_independent_reviewer"
        else:
            poster = http_post_fn or _default_http_post
            safe_content = _redact_secrets(content)[:6000]
            safe_context = _redact_secrets(context)[:1200]
            user_prompt = (
                f"Contexte : {safe_context or '(non précisé)'}\n"
                f"Fichiers : {', '.join(affected_files or []) or '(aucun)'}\n\n"
                f"Proposition à relire :\n{safe_content}\n\n"
                "Cherche uniquement ce qui cloche et réponds uniquement en JSON."
            )
            last_err = ""
            for cand in ordered_candidates:
                endpoint = f"{str(cand['url']).rstrip('/')}/chat/completions"
                headers = {"Content-Type": "application/json"}
                if cand.get("api_key"):
                    headers["Authorization"] = f"Bearer {cand['api_key']}"
                payload: dict[str, Any] = {
                    "model": cand["model"],
                    "messages": [
                        {"role": "system", "content": _REVIEW_SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.1,
                    "max_tokens": 500,
                    "chat_template_kwargs": {"enable_thinking": False},
                }
                if cand.get("is_ollama"):
                    payload["think"] = False
                try:
                    status_code, body = await poster(endpoint, headers, payload, float(timeout_s))
                except Exception as exc:
                    last_err = f"{cand['name']}: {type(exc).__name__}"
                    continue
                if status_code != 200:
                    last_err = f"{cand['name']}: HTTP {status_code}"
                    continue
                choices = body.get("choices") or []
                raw_msg = ""
                if choices and isinstance(choices[0], dict):
                    msg_obj = choices[0].get("message") or {}
                    raw_msg = str(msg_obj.get("content") or "")
                parsed = _parse_reviewer_json(raw_msg)
                if parsed is None:
                    last_err = f"{cand['name']}: JSON invalide"
                    continue
                llm_reviewed = True
                reviewer_model = str(cand["model"])
                reviewer_url = str(cand["url"])
                llm_verdict = parsed["verdict"]
                llm_issues = parsed["issues"]
                break
            if not llm_reviewed:
                llm_skip_reason = last_err or "reviewers_unreachable"

    if blocked or llm_verdict == "blocked":
        verdict = "blocked"
        requires_hitl = True
    elif llm_verdict == "issues_found" or det_flags:
        verdict = "issues_found"
        if any(i.get("severity") == "high" for i in llm_issues):
            requires_hitl = True
    else:
        verdict = "ok"

    return {
        "ok": True,
        "verdict": verdict,
        "requires_human_validation": requires_hitl,
        "producer_model": producer_model or "unknown",
        "reviewer_model": reviewer_model or None,
        "reviewer_url": reviewer_url or None,
        "llm_reviewed": llm_reviewed,
        "llm_skip_reason": llm_skip_reason or None,
        "deterministic_flags": det_flags,
        "llm_issues": llm_issues,
    }
