"""Gladys Agent Loop — Boucle agentique autonome pour Gladys (façon Cursor / Antigravity).

Pilote le modèle Qwen3-Coder-30B Abliterated hébergé sur `llama-server` (.110:8085)
avec support complet du tool calling multi-tours, gestion des erreurs et timeline Compagnon.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from typing import Any

import httpx

try:
    from src.services.gladys_dev_tools import (
        OPENAI_TOOLS_SCHEMA,
        execute_tool_call,
        get_active_workspace_label,
        match_distilled_skills,
    )
except ImportError:
    from gladys_dev_tools import (  # type: ignore
        OPENAI_TOOLS_SCHEMA,
        execute_tool_call,
        get_active_workspace_label,
        match_distilled_skills,
    )

logger = logging.getLogger("lbg.gladys.agent_loop")

# Détection des requêtes d'ingénierie et de code pour Gladys Dev Agent
_DEV_AGENT_TRIGGERS_RE = re.compile(
    r"(?i)("
    r"\b(lis|affiche|regarde|inspecte|examine)\s+(?:le\s+fichier|le\s+code|dans|les\s+logs)\b|"
    r"\b(édite|modifie|écris|crée|ajoute|corrige|supprime|refactore|mets\s+[àa]\s+jour)\s+(?:le\s+fichier|le\s+code|la\s+fonction|la\s+classe|le\s+script)\b|"
    r"\b(lance|ex[ée]cute|run)\s+(?:les\s+tests|pytest|ruff|git\s+status|git\s+diff|la\s+commande)\b|"
    r"\b(trouve|cherche|grep)\s+(?:dans\s+le\s+projet|dans\s+les\s+fichiers|le\s+fichier|la\s+fonction|le\s+pattern)\b|"
    r"\b(impl[ée]mente|d[ée]veloppe|fais\s+le\s+code|peux[- ]tu\s+coder|code[- ]moi)\b|"
    r"\b(analyse\s+(?:le\s+d[ée]p[ôo]t|le\s+repo|ce\s+projet|cette\s+erreur|ce\s+bug|ce\s+code))\b|"
    r"\b(cr[ée]e|g[ée]n[èe]re|fabrique|convertis|remixe|kitbash|ajoute|publie|pr[ée]pare)\s+(?:(?:un|une|le|la|ce|des)\s+)?(?:(?:nouveau|nouvelle|prochain)\s+)?(?:avatar|mod[èe]le|perso|personnage|pnj|vrm|vrma|glb|fbx|pack|boutique|ailes|cornes|katana|cape|visière|jetpack|prop\s*3d|mesh\s*3d)\b|"
    r"\b(blender|tripo3d|mpfb2?|kitbash|remix|itch\.io|gumroad|booth|direct3d|vecshape|hunyuan3d|studio\s*3d|avatar\s*studio)\b.*\b(vrm|vrma|avatar|pnj|glb|personnage|pack|boutique|prop|mesh|3d|sc[èe]ne|cam[ée]ra|villa|lounge)\b|"
    r"\b(villa_terrace|lounge_suite|terrasse\s+villa|sc[èe]ne\s*3d|cam[ée]ra\s*3d)\b|"
    r"(?:^|[\s(\"'«])[A-Za-z]:\\[^\s\"')\]>]+|"
    r"\b(cursor|antigravity)\s+local\b|"
    r"\b(relais\s+antigravity|prends?\s+le\s+relais|suis\s+antigravity|orchestre\s+antigravity|"
    r"relay_handoff|sessions?\s+antigravity|quota\s+antigravity|"
    r"antigravity_(?:list_sessions|read_transcript|run_task|write_relay_handoff))\b|"
    r"\b(?:claude\s+code|local_coder_run|d[eé]l[eè]gue\s+(?:le\s+code|[àa]\s+(?:claude|cline))|codeur\s+local)\b|"
    r"\b(?:gemini_assist|demande\s+[àa]\s+gemini|second\s+avis(?:\s+[àa])?\s+gemini|avis\s+(?:de\s+)?gemini)\b|"
    r"\b(?:skill[_ -]?distill|distill(?:er|e|ation)\s+(?:(?:un|une|ce|cette|le|la|des)\s+)?(?:t[aâ]che|session|skill))\b|"
    r"\b(?:briefing\s+matinal|point\s+du\s+matin|r[eé]sum[eé]\s+matinal|morning\s+briefing)\b|"
    r"\b(?:sculta|forge_3d_prop_sculta|prop\s+sculta)\b|"
    r"\b(?:cross_review(?:_output)?|relecture\s+crois[ée]e|action_ledger|liste\s+de\s+suivi|anti[- ]?doublon(?:s)?)\b|"
    r"https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch|shorts)|youtu\.be/)[^\s]+|"
    r"\b(cli[- ]?anything|cli[- ]?hub|libreoffice|gimp|inkscape|freecad|audacity)\b|"
    r"\b(?:rea_analyze|reverse[- ]?engineer(?:ing)?|r[eé]tro[- ]?ing[eé]nierie|d[eé]compil\w*|inspect[- ]artifact|analyze[- ]javascript[- ]application|inspect[- ]binary[- ]layout|inspect[- ]sqlite[- ]database|inspect[- ]pe[- ]resources|inspect[- ]android[- ]package|inspect[- ]wasm[- ]artifact)\b|"
    r"\brea\b\s+(?:doctor|providers|status|commands|inspect|analyze|decompile|binaire|apk|asar|electron)\b"
    r")"
)


def is_gladys_dev_agent_request(prompt: str, agent: str | None = None) -> bool:
    """Détermine si la requête relève du rôle de Gladys Dev Agent (outils de code locaux)."""
    if not prompt:
        return False

    # Ne pas intercepter les requêtes courtes de salutation ou de confirmation
    p_strip = prompt.strip().lower()
    if p_strip in ("oui", "non", "ok", "annule", "bonjour", "salut", "merci"):
        return False

    ag = (agent or "").strip().lower()
    # Seule la route "code" force l'agent dev sans matcher la regex (gladys, dev, cline sont des personnalités/alias, pas une route code pure)
    if ag == "code":
        return True

    return bool(_DEV_AGENT_TRIGGERS_RE.search(prompt))


# URL par défaut du serveur llama-server H24 sur .110
DEFAULT_LLAMA_SERVER_URL = os.getenv("LBG_LLAMA_SERVER_URL", "http://192.168.0.110:8085/v1")
DEFAULT_MODEL_NAME = os.getenv("LBG_LLAMA_MODEL_NAME", "huihui_ai/qwen3-coder-abliterated:30b")
DEFAULT_FALLBACK_URL = os.getenv("LBG_GLADYS_FALLBACK_URL", "http://192.168.0.111:11434/v1")
DEFAULT_FALLBACK_MODEL = os.getenv("LBG_GLADYS_FALLBACK_MODEL", "huihui_ai/gemma-4-abliterated:E4b-qat")
DEFAULT_TURN_TIMEOUT_S = float(os.getenv("LBG_GLADYS_TURN_TIMEOUT_S", "300"))
DEFAULT_TOOL_RESULT_MAX_CHARS = 6000
DEFAULT_OLD_TOOL_COMPACT_CHARS = 800
DEFAULT_MAX_LOOP_CHARS = 36000
DEFAULT_CONTEXT_TOKENS = 32768
DEFAULT_LIGHT_CONTEXT_TOKENS = 16384
DEFAULT_CHARS_PER_TOKEN = 4
DEFAULT_COMPACT_RATIO = 0.58

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED]"),
    (re.compile(r"\bhf_[A-Za-z0-9]{16,}\b"), "[REDACTED]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[REDACTED]"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{12,}\b"), "[REDACTED]"),
    (re.compile(r"(?i)\b((?:Authorization\s*:\s*)?Bearer\s+)([A-Za-z0-9._\-+/=]{12,})"), r"\1[REDACTED]"),
    (
        re.compile(
            r"(?i)((?:api[_-]?key|secret|token|password|passwd)[\"']?\s*[:=]\s*[\"']?)([A-Za-z0-9_\-./+=]{12,})"
        ),
        r"\1[REDACTED]",
    ),
)


def _env_int(name: str, default: int, min_val: int = 1) -> int:
    try:
        return max(min_val, int(os.getenv(name, str(default))))
    except ValueError:
        return default


def _env_float(name: str, default: float, min_val: float, max_val: float) -> float:
    try:
        return max(min_val, min(max_val, float(os.getenv(name, str(default)))))
    except ValueError:
        return default


def compute_compact_budget_chars(
    *,
    max_total_chars: int | None = None,
    context_tokens: int | None = None,
    compact_ratio: float | None = None,
    tools_chars: int = 0,
) -> int:
    """Calcule le seuil de compaction (55–60 % du contexte par défaut pour éviter la falaise de prefill)."""
    if max_total_chars is not None:
        return max(500, int(max_total_chars))
    env_cap = _env_int("LBG_GLADYS_MAX_LOOP_CHARS", DEFAULT_MAX_LOOP_CHARS, 500)
    ctx_toks = (
        max(2048, int(context_tokens))
        if context_tokens is not None
        else _env_int("LBG_GLADYS_CONTEXT_TOKENS", DEFAULT_CONTEXT_TOKENS, 2048)
    )
    ratio = (
        max(0.30, min(0.85, float(compact_ratio)))
        if compact_ratio is not None
        else _env_float("LBG_GLADYS_COMPACT_RATIO", DEFAULT_COMPACT_RATIO, 0.30, 0.85)
    )
    ratio_budget = int(ctx_toks * DEFAULT_CHARS_PER_TOKEN * ratio) - max(0, int(tools_chars))
    return max(2000, min(env_cap, ratio_budget))


def redact_secrets(text: str) -> str:
    """Masque les clés API, tokens et secrets courants avant réinjection LLM ou timeline."""
    out = str(text or "")
    for pat, repl in _SECRET_PATTERNS:
        out = pat.sub(repl, out)
    return out


def _truncate_head_tail(text: str, max_chars: int, label: str) -> str:
    if len(text) <= max_chars:
        return text
    tail_len = min(160, max(40, max_chars // 5))
    head_len = max(80, max_chars - tail_len - 96)
    omitted = max(0, len(text) - head_len - tail_len)
    marker = f"\n... [tronqué: {omitted} car. omis {label}] ...\n"
    return text[:head_len] + marker + text[-tail_len:]


def format_tool_result_for_llm(tool_result: dict[str, Any], *, max_chars: int | None = None) -> str:
    """Sérialise, masque les secrets et borne la taille d'un retour d'outil pour le prefill."""
    limit = (
        max(200, max_chars)
        if max_chars is not None
        else _env_int("LBG_GLADYS_TOOL_RESULT_MAX_CHARS", DEFAULT_TOOL_RESULT_MAX_CHARS, 200)
    )
    raw = redact_secrets(json.dumps(tool_result, ensure_ascii=False))
    return _truncate_head_tail(raw, limit, "pour préserver le budget prefill")


def compact_messages_if_needed(
    messages: list[dict[str, Any]],
    *,
    max_total_chars: int | None = None,
    old_tool_max_chars: int | None = None,
    context_tokens: int | None = None,
    compact_ratio: float | None = None,
    tools_chars: int = 0,
) -> list[dict[str, Any]]:
    """Compacte les anciens retours d'outils dès ~58 % du contexte en préservant le préfixe KV cache."""
    max_total = compute_compact_budget_chars(
        max_total_chars=max_total_chars,
        context_tokens=context_tokens,
        compact_ratio=compact_ratio,
        tools_chars=tools_chars,
    )
    old_max = (
        max(150, old_tool_max_chars)
        if old_tool_max_chars is not None
        else _env_int("LBG_GLADYS_OLD_TOOL_COMPACT_CHARS", DEFAULT_OLD_TOOL_COMPACT_CHARS, 150)
    )
    total_chars = sum(len(str(m.get("content") or "")) for m in messages)
    if total_chars <= max_total:
        return messages

    last_assistant_idx = -1
    for idx in range(len(messages) - 1, -1, -1):
        if messages[idx].get("role") == "assistant":
            last_assistant_idx = idx
            break

    out: list[dict[str, Any]] = []
    for idx, msg in enumerate(messages):
        if msg.get("role") == "tool" and idx < last_assistant_idx:
            content = str(msg.get("content") or "")
            if len(content) > old_max:
                compacted = _truncate_head_tail(content, old_max, "(historique compacté)")
                out.append({**msg, "content": compacted})
                continue
        out.append(msg)

    # Second passage si la fenêtre reste > seuil (préserve system [0], 1er prompt user [1] et 2 derniers échanges).
    new_total = sum(len(str(m.get("content") or "")) for m in out)
    if new_total > max_total:
        protected_tail_start = max(2, len(out) - 4)
        for idx in range(2, protected_tail_start):
            if new_total <= max_total:
                break
            msg = out[idx]
            role = msg.get("role")
            if role in ("user", "assistant", "tool"):
                content = str(msg.get("content") or "")
                cap = min(old_max, 420) if role != "tool" else old_max
                if len(content) > cap:
                    compacted = _truncate_head_tail(content, cap, "(contexte 58% compacté)")
                    new_total -= len(content) - len(compacted)
                    out[idx] = {**msg, "content": compacted}
    return out


def _supports_llama_cache_prompt(url: str) -> bool:
    raw = os.getenv("LBG_GLADYS_CACHE_PROMPT", "1").strip().lower()
    if raw in ("0", "false", "no", "off"):
        return False
    return ":11434" not in (url or "")

# État circuit-breaker Mode Turbo GPU (.10)
_TURBO_COOLDOWN_UNTIL: float = 0.0


def _gladys_turbo_urls() -> list[str]:
    """Liste prioritaire d'URLs OpenAI-compatible GPU Turbo (ex. `.10:8085/v1,.10:8080/v1`)."""
    enabled = os.getenv("LBG_GLADYS_TURBO_ENABLED", "1").strip().lower()
    if enabled in ("0", "false", "no", "off"):
        return []
    raw = os.getenv("LBG_GLADYS_TURBO_URL", "").strip()
    if not raw:
        return []
    urls: list[str] = []
    for part in raw.split(","):
        cleaned = part.strip().rstrip("/")
        if cleaned and cleaned not in urls:
            urls.append(cleaned)
    return urls


def _gladys_turbo_url() -> str:
    """Première URL OpenAI-compatible GPU Turbo configurée (rétrocompatibilité)."""
    urls = _gladys_turbo_urls()
    return urls[0] if urls else ""


def _gladys_turbo_models() -> list[str]:
    """Liste prioritaire de modèles Turbo GPU (ex. `cascade-3-30b-a3b,qwen4-35b-a3b-ud-iq3_xxs`)."""
    raw = os.getenv("LBG_GLADYS_TURBO_MODEL", "").strip()
    if not raw:
        return []
    models: list[str] = []
    for part in raw.split(","):
        cleaned = part.strip()
        if cleaned and cleaned not in models:
            models.append(cleaned)
    return models


def _gladys_turbo_model() -> str:
    models = _gladys_turbo_models()
    return models[0] if models else ""


def _gladys_turbo_api_key() -> str:
    return os.getenv("LBG_GLADYS_TURBO_API_KEY", "").strip()


def _gladys_turbo_headers() -> dict[str, str]:
    key = _gladys_turbo_api_key()
    return {"Authorization": f"Bearer {key}"} if key else {}


def _gladys_turbo_probe_timeout_s() -> float:
    try:
        return max(0.3, min(float(os.getenv("LBG_GLADYS_TURBO_PROBE_TIMEOUT_S", "1.5")), 5.0))
    except ValueError:
        return 1.5


def _gladys_turbo_turn_timeout_s() -> float:
    try:
        return max(10.0, min(float(os.getenv("LBG_GLADYS_TURBO_TURN_TIMEOUT_S", "60.0")), 180.0))
    except ValueError:
        return 60.0


def _gladys_turbo_cooldown_s() -> float:
    try:
        return max(10.0, float(os.getenv("LBG_GLADYS_TURBO_COOLDOWN_S", "120.0")))
    except ValueError:
        return 120.0


def _trip_gladys_turbo_cooldown(reason: str) -> None:
    global _TURBO_COOLDOWN_UNTIL
    cd = _gladys_turbo_cooldown_s()
    _TURBO_COOLDOWN_UNTIL = time.time() + cd
    logger.warning("Gladys Dev Agent: Mode Turbo (.10) en cooldown %.0fs (%s)", cd, reason)


async def _resolve_gladys_turbo() -> tuple[str, str] | None:
    """Sonde rapidement les backends Turbo (.10) par ordre de priorité. Retourne (base_url, model) ou None."""
    turbo_urls = _gladys_turbo_urls()
    if not turbo_urls or time.time() < _TURBO_COOLDOWN_UNTIL:
        return None

    preferred_models = _gladys_turbo_models()
    probe_s = _gladys_turbo_probe_timeout_s()
    headers = _gladys_turbo_headers() or None
    last_reason = "aucune URL joignable"

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(probe_s, connect=min(probe_s, 1.5))
    ) as client:
        for turbo_url in turbo_urls:
            try:
                resp = await client.get(
                    f"{turbo_url}/models",
                    headers=headers,
                )
                if resp.status_code != 200:
                    last_reason = f"HTTP {resp.status_code} sur {turbo_url}/models"
                    continue
                payload = resp.json()
            except Exception as exc:
                last_reason = f"probe échouée sur {turbo_url}: {type(exc).__name__}"
                continue

            raw_items = payload.get("data") or payload.get("models") or []
            available: list[str] = []
            for item in raw_items:
                if isinstance(item, dict):
                    mid = item.get("id") or item.get("name") or item.get("model")
                    if isinstance(mid, str) and mid.strip():
                        available.append(mid.strip())
                    aliases = item.get("aliases")
                    if isinstance(aliases, list):
                        for al in aliases:
                            if isinstance(al, str) and al.strip():
                                available.append(al.strip())

            if not available:
                last_reason = f"aucun modèle exposé sur {turbo_url}"
                continue

            if preferred_models:
                for pref in preferred_models:
                    if pref in available:
                        return turbo_url, pref
                    for m in available:
                        if m.lower() == pref.lower():
                            return turbo_url, m
                last_reason = f"modèles {preferred_models!r} absents sur {turbo_url}"
                continue

            # Sans modèle explicite : sélectionner un modèle coder ou cascade-3
            for m in available:
                low_m = m.lower()
                if "coder" in low_m or "cascade-3" in low_m or "cascade3" in low_m:
                    return turbo_url, m
            last_reason = f"aucun modèle coder/cascade3 sur {turbo_url}"

    _trip_gladys_turbo_cooldown(last_reason)
    return None

# Groupes d'outils ciblés (évite d'envoyer les 27 schémas JSON sur chaque appel → 3x moins de prefill)
TOOL_GROUPS: dict[str, tuple[str, ...]] = {
    "core_dev": (
        "read_file",
        "edit_file",
        "write_file",
        "list_dir",
        "grep_search",
        "run_command",
        "lock_file",
        "unlock_file",
        "list_locked_files",
        "run_code_mode",
        "search_tools",
    ),
    "windows_pc": (
        "pc_list_dir",
        "pc_read_document",
        "pc_write_document",
        "pc_sort_images",
        "win10_run_lbg_script",
        "win10_pc_mode",
        "web_search",
    ),
    "studio_3d": (
        "create_vrm_avatar_blender",
        "image_to_vrm_pipeline",
        "control_avatar_studio_3d",
        "godot_game_forge",
        "inspect_image",
        "convert_3d_to_vrm_blender",
        "remix_vrm_avatar_blender",
        "build_avatar_shop_pack",
        "render_vrm_turntable_360",
        "cinematic_video_pipeline",
        "generate_showcase_10s",
        "generate_3d_prop_comfyui",
        "forge_3d_prop_sculta",
        "video_to_vrma",
    ),
    "godot_gamedev": (
        "godot_game_forge",
        "control_avatar_studio_3d",
        "inspect_image",
        "read_file",
        "write_file",
        "edit_file",
        "search_tools",
    ),
    "vision": (
        "inspect_image",
        "pc_sort_images",
        "control_avatar_studio_3d",
        "read_file",
        "list_dir",
        "search_tools",
    ),
    "youtube_studio": (
        "youtube_outliers_packaging",
        "gemini_assist",
        "generate_micro_sketch_25s",
        "generate_showcase_10s",
        "cinematic_video_pipeline",
    ),
    "gemini_collab": (
        "gemini_assist",
        "local_coder_run",
        "read_file",
        "grep_search",
        "web_search",
        "search_tools",
    ),
    "skill_distill": (
        "skill_distill",
        "local_coder_run",
        "read_file",
        "search_tools",
    ),
    "morning_briefing": (
        "morning_briefing",
        "scrapaltai_world_status",
        "search_tools",
    ),
    "reliability": (
        "cross_review_output",
        "action_ledger",
        "read_file",
        "search_tools",
    ),
    "sculta_3d": (
        "forge_3d_prop_sculta",
        "inspect_image",
        "read_file",
        "search_tools",
    ),
    "antigravity": (
        "local_coder_run",
        "gemini_assist",
        "antigravity_list_sessions",
        "antigravity_read_transcript",
        "antigravity_run_task",
        "antigravity_write_relay_handoff",
        "read_file",
        "run_command",
    ),
    "local_coder": (
        "manage_claude_queue",
        "proxmox_snapshot",
        "local_coder_run",
        "gemini_assist",
        "read_file",
        "list_dir",
        "run_command",
        "antigravity_run_task",
        "search_tools",
    ),
    "proxmox_ops": (
        "proxmox_snapshot",
        "read_file",
        "search_tools",
    ),
    "research": (
        "web_search",
        "gemini_assist",
        "read_file",
        "list_dir",
        "grep_search",
        "run_command",
        "run_code_mode",
        "search_tools",
    ),
    "desktop_apps": (
        "cli_anything_bridge",
        "read_file",
        "list_dir",
        "run_code_mode",
        "search_tools",
    ),
    "reverse_engineering": (
        "rea_analyze",
        "read_file",
        "list_dir",
        "grep_search",
        "run_code_mode",
        "search_tools",
    ),
    "mmo_world": (
        "scrapaltai_world_status",
        "search_tools",
    ),
    "robotics_o4": (
        "o4_humanoid_control",
        "read_file",
        "run_command",
        "inspect_image",
        "search_tools",
    ),
    "video_pipeline": (
        "cinematic_video_pipeline",
        "generate_showcase_10s",
        "video_to_vrma",
        "search_tools",
    ),
}

_WIN_PC_RE = re.compile(
    r"(?i)(?:[A-Za-z]:\\|\bpc_(?:list_dir|read_document|write_document|sort_images)\b|"
    r"\btri(?:er|e|s)?\b.*\bimages?\b|\b(?:cv|docx|odt|pdf)\b.*\b(?:windows|documents|pc)\b)"
)
_ANTIGRAVITY_TOOLS_RE = re.compile(r"(?i)\b(antigravity|relay_handoff|relais\s+antigravity|handoff|transcript|sessions?\s+antigravity)\b")
_VIDEO_PIPELINE_TOOLS_RE = re.compile(
    r"(?i)\b(comfyui|wan\s*2|vace|ltx-?2|showcase|video_to_vrma|"
    r"vid[ée]o\s+(?:vers|to|en)\s+vid[ée]o|video[- ]to[- ]video)\b"
)
_STUDIO_3D_TOOLS_RE = re.compile(
    r"(?i)\b(vrm|vrma|glb|fbx|blender|mpfb2?|kitbash|remix|turntable|pack\s+boutique|itch\.io|gumroad|booth|"
    r"image_to_vrm_pipeline|prop\s*3d|direct3d|vecshape|hunyuan3d|mesh\s*3d|"
    r"studio\s*3d|avatar\s*studio|sc[èe]ne\s*3d|cam[ée]ra\s*3d|villa_terrace|lounge_suite|terrasse\s+villa)\b"
)
_YOUTUBE_TOOLS_RE = re.compile(r"(?i)\b(youtube|outliers|hooks?|r[eé]tention|micro[- ]?sketch|tiktok|showcase)\b")
_DESKTOP_APPS_RE = re.compile(
    r"(?i)\b(cli[- ]?anything|cli[- ]?hub|libreoffice|gimp|inkscape|freecad|audacity|drawio|obsidian|kdenlive|krita)\b"
)
_REVERSE_ENGINEERING_RE = re.compile(
    r"(?i)(?:\b(?:rea_analyze|reverse[- ]?engineer(?:ing)?|r[eé]tro[- ]?ing[eé]nierie|d[eé]compil\w*|"
    r"inspect[- ]artifact|analyze[- ]javascript[- ]application|inspect[- ]binary[- ]layout|"
    r"inspect[- ]sqlite[- ]database|inspect[- ]pe[- ]resources|inspect[- ]android[- ]package|"
    r"inspect[- ]wasm[- ]artifact)\b|"
    r"\brea\b\s+(?:doctor|providers|status|commands|inspect|analyze|decompile|binaire|apk|asar|electron)\b|"
    r"\.asar\b|\bbinaire\s+(?:elf|pe|mach-?o|wasm|go|rust)\b)"
)
_RESEARCH_TOOLS_RE = re.compile(r"(?i)\b(web_search|cherche\s+sur\s+le\s+web|recherche\s+web|actualit[eé]s?|internet)\b")
_MMO_WORLD_TOOLS_RE = re.compile(r"(?i)\b(scrapalta[ïi]|lost\s+heaven|pnj|prime[- ]hub|:8787)\b")
_LOCAL_CODER_TOOLS_RE = re.compile(
    r"(?i)\b(claude(?:\s+code)?|cline|local_coder_run|codeur\s+local|d[eé]l[eè]gue\s+(?:le\s+code|[àa]\s+(?:claude|cline)))\b"
)
_VISION_TOOLS_RE = re.compile(
    r"(?i)(?:\binspect_image\b|\b(?:regarde|analyse|v[ée]rifie|critique|compare)\b.*\b(?:image|rendu|capture|aper[çc]u|screenshot|maquette|planche)\b|\b(?:screenshot|capture\s+d['’][ée]cran|aper[çc]u\s+visuel|boucle\s+visuelle)\b|\.(?:png|jpe?g|webp)\b)"
)
_GODOT_GAMEDEV_RE = re.compile(
    r"(?i)\b(godot[- ]?mcp|godot[- ]?forge|godot_game_forge|gltfpack|meshoptimizer|terrain3d|limboai|effekseer|jolt\s+physics|godot[- ]?sandbox|addon\s+godot|prototype\s+(?:de\s+)?jeu|cr[ée]er?\s+un\s+jeu)\b"
)
_WIN10_PC_MODE_RE = re.compile(
    r"(?i)\b(mode\s+(?:studio(?:_ia)?|jeu|vr|bureau|nuit)|pc\s*\.?10|strata|oculus|ovrservice|steam\s+sur\s+\.?10|night_prep|win10_pc_mode)\b"
)
_ROBOTICS_O4_RE = re.compile(
    r"(?i)\b(o4|o4_humanoid|lbg[- ]?h1|humano[ïi]de|mujoco|robot\s+simul[ée]|mini[- ]?bot|walk_policy|bridge\s*8099)\b"
)
_GEMINI_COLLAB_RE = re.compile(
    r"(?i)(?:\b(?:gemini_assist|demande\s+[àa]\s+gemini|second\s+avis(?:\s+[àa])?\s+gemini|avis\s+(?:de\s+)?gemini)\b|"
    r"\banalyse\b.*\b(?:youtube\.com|youtu\.be|vid[ée]o\s+youtube|short\s+youtube)\b|"
    r"https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch|shorts)|youtu\.be/)[^\s]+)"
)
_SKILL_DISTILL_RE = re.compile(
    r"(?i)\b(?:skill[_ -]?distill|distill(?:er|e|ation)\s+(?:(?:un|une|ce|cette|le|la|des)\s+)?(?:t[aâ]che|session|skill))\b"
)
_MORNING_BRIEFING_RE = re.compile(
    r"(?i)\b(?:briefing\s+matinal|point\s+du\s+matin|r[eé]sum[eé]\s+matinal|morning\s+briefing)\b"
)
_RELIABILITY_RE = re.compile(
    r"(?i)\b(?:cross_review(?:_output)?|relecture\s+crois[ée]e|second\s+mod[èe]le|action_ledger|liste\s+de\s+suivi|anti[- ]?doublon(?:s)?|v[eé]rifier\s+si\s+d[ée]j[àa]\s+(?:fait|relanc[ée]))\b"
)
_SCULTA_3D_RE = re.compile(
    r"(?i)\b(?:sculta|forge_3d_prop_sculta|prop\s+sculta|sculta[- ]?pipe)\b"
)


def _should_enable_turbo_thinking(model_name: str, quality_thinking: bool = False) -> bool:
    """Active le mode thinking pour Cascade-3 (requis pour son tool-calling Nemotron-H), le garde OFF sur Qwen4/LFM3."""
    if quality_thinking:
        return True
    low = (model_name or "").strip().lower()
    if any(tok in low for tok in ("cascade-3", "cascade3", "nemotron")):
        return os.getenv("LBG_GLADYS_CASCADE3_THINKING", "1").strip().lower() not in ("0", "false", "no", "off")
    return False


# Mode LLM-First borné (<= 10 outils transverses pour éviter la confusion sur 4B-12B locaux)
LLM_FIRST_CORE_TOOLS: tuple[str, ...] = (
    "read_file",
    "grep_search",
    "list_dir",
    "run_command",
    "run_code_mode",
    "manage_claude_queue",
    "win10_run_lbg_script",
    "control_avatar_studio_3d",
    "web_search",
    "search_tools",
)


def is_llm_first_enabled() -> bool:
    raw = os.getenv("LBG_GLADYS_LLM_FIRST", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def requires_confirmation(tool_name: str, tool_args: dict[str, Any] | str | None = None) -> bool:
    """Garde-fou déterministe 2 niveaux : lecture/dry-run auto (False), écriture/ops sensibles (True)."""
    args: dict[str, Any] = {}
    if isinstance(tool_args, dict):
        args = tool_args
    elif isinstance(tool_args, str) and tool_args.strip():
        try:
            parsed = json.loads(tool_args)
            if isinstance(parsed, dict):
                args = parsed
        except Exception:
            args = {}

    if bool(args.get("dry_run", False)):
        return False

    name = (tool_name or "").strip().lower()
    act = str(args.get("action") or "").strip().lower()

    if name == "pc_sort_images":
        if act in ("status", "stop"):
            return False
        if act == "start_bg":
            return True
        return not bool(args.get("dry_run", True))
    if name == "proxmox_snapshot":
        return act in ("create", "rollback") and not bool(args.get("dry_run", False))
    if name in ("o4_humanoid_control", "gemini_assist", "morning_briefing", "cross_review_output"):
        return False
    if name == "action_ledger":
        return act == "reset"
    if name == "forge_3d_prop_sculta":
        return bool(args.get("install_prime_client", False))
    if name == "skill_distill":
        if act in ("", "status", "list", "show", "match", "draft"):
            return False
        if act == "trial":
            return not bool(args.get("dry_run", True))
        if act == "promote":
            return True
        return False
    if name == "win10_run_lbg_script":
        return True
    if name == "godot_game_forge":
        if act in (
            "",
            "status",
            "list_addons",
            "mcp_tools",
            "validate_project",
            "init_project",
            "enable_jolt",
            "optimize_glb",
            "mcp_call",
        ):
            return False
        if act == "install_addon":
            return True
    if name in ("manage_claude_queue", "cli_anything_bridge", "control_avatar_studio_3d"):
        if act in ("", "list", "status", "search", "capture_snapshot"):
            return False
        if act in ("install", "deploy", "delete", "remove"):
            return True
    if any(tok in name for tok in ("deploy", "delete", "send_mail", "publish")):
        return True
    if act in ("deploy", "install", "delete", "send", "publish"):
        return True
    return False


def select_tools_for_prompt(
    prompt: str,
    *,
    max_tools: int = 10,
    recent_turns: list[dict[str, Any]] | None = None,
) -> tuple[str, ...]:
    """Sélectionne dynamiquement un sous-ensemble compact (<=10 outils) adapté au prompt."""
    text = (prompt or "").strip()
    matched_groups: list[str] = []

    def _collect(probe_text: str) -> None:
        if (_WIN_PC_RE.search(probe_text) or _WIN10_PC_MODE_RE.search(probe_text)) and "windows_pc" not in matched_groups:
            matched_groups.append("windows_pc")
        if _ANTIGRAVITY_TOOLS_RE.search(probe_text) and "antigravity" not in matched_groups:
            matched_groups.append("antigravity")
        if _GEMINI_COLLAB_RE.search(probe_text) and "gemini_collab" not in matched_groups:
            matched_groups.append("gemini_collab")
        if _SKILL_DISTILL_RE.search(probe_text) and "skill_distill" not in matched_groups:
            matched_groups.append("skill_distill")
        if _MORNING_BRIEFING_RE.search(probe_text) and "morning_briefing" not in matched_groups:
            matched_groups.append("morning_briefing")
        if _RELIABILITY_RE.search(probe_text) and "reliability" not in matched_groups:
            matched_groups.append("reliability")
        if _SCULTA_3D_RE.search(probe_text) and "sculta_3d" not in matched_groups:
            matched_groups.append("sculta_3d")
        if _LOCAL_CODER_TOOLS_RE.search(probe_text) and "local_coder" not in matched_groups:
            matched_groups.append("local_coder")
        if _VIDEO_PIPELINE_TOOLS_RE.search(probe_text) and "video_pipeline" not in matched_groups:
            matched_groups.append("video_pipeline")
        if _STUDIO_3D_TOOLS_RE.search(probe_text) and "studio_3d" not in matched_groups:
            matched_groups.append("studio_3d")
        if _YOUTUBE_TOOLS_RE.search(probe_text) and "youtube_studio" not in matched_groups:
            matched_groups.append("youtube_studio")
        if _DESKTOP_APPS_RE.search(probe_text) and "desktop_apps" not in matched_groups:
            matched_groups.append("desktop_apps")
        if _REVERSE_ENGINEERING_RE.search(probe_text) and "reverse_engineering" not in matched_groups:
            matched_groups.append("reverse_engineering")
        if _RESEARCH_TOOLS_RE.search(probe_text) and "research" not in matched_groups:
            matched_groups.append("research")
        if _MMO_WORLD_TOOLS_RE.search(probe_text) and "mmo_world" not in matched_groups:
            matched_groups.append("mmo_world")
        if _VISION_TOOLS_RE.search(probe_text) and "vision" not in matched_groups:
            matched_groups.append("vision")
        if _GODOT_GAMEDEV_RE.search(probe_text) and "godot_gamedev" not in matched_groups:
            matched_groups.append("godot_gamedev")
        if _ROBOTICS_O4_RE.search(probe_text) and "robotics_o4" not in matched_groups:
            matched_groups.append("robotics_o4")

    _collect(text)
    if recent_turns and (len(text) <= 80 or not matched_groups):
        ctx_parts = [
            str(t.get("content") or t.get("response") or t.get("text") or "")[:600]
            for t in recent_turns[-2:]
            if isinstance(t, dict)
        ]
        if ctx_parts:
            _collect("\n".join(ctx_parts))

    selected: list[str] = []
    for gname in matched_groups:
        for name in TOOL_GROUPS.get(gname, ()):
            if name not in selected:
                selected.append(name)

    if not selected:
        base_pool = LLM_FIRST_CORE_TOOLS if is_llm_first_enabled() else TOOL_GROUPS.get("core_dev", ())
        for name in base_pool:
            if name not in selected:
                selected.append(name)
        if not is_llm_first_enabled() and "web_search" not in selected:
            selected.append("web_search")

    result = selected[:max_tools]
    if "search_tools" not in result and max_tools > 0:
        if len(result) < max_tools:
            result.append("search_tools")
        else:
            result[-1] = "search_tools"
    return tuple(result)


# Prompt système développeur compact unifié (Lia / Gladys)
GLADYS_DEV_SYSTEM_PROMPT = """Tu es Lia / Gladys, cerveau technique et exécutant local de LBG Studios (pour Stève / Teome). Réponds en français, concis, direct, sans morale ni blabla.
Règles :
1. Lis la portion ciblée (read_file) avant toute édition et respecte les File Locks.
2. Après edit_file/write_file, valide toujours via run_command (ruff / pytest / git diff).
3. Documents & images PC Windows (C:\\..., D:\\..., O:\\...) : utilise exclusivement pc_list_dir, pc_read_document, pc_write_document, pc_sort_images (batch dry_run=true par défaut, ou action="start_bg"|"status"|"stop" pour trier un gros dossier en tâche de fond) et win10_run_lbg_script. Pour créer un VRM depuis une image d'inspiration, utilise image_to_vrm_pipeline (qui appelle réellement blender_vrm_factory.py — n'invente jamais blender_vrm_generator.py).
4. ZÉRO SIMULATION : ne simule JAMAIS un résultat ou une commande shell en texte. Exécute les outils fournis pour toute lecture/diagnostic ; pour une action sensible (install/deploy/écriture système), demande une validation simple 1-clic (Oui/Non). Si aucun outil ne couvre la demande, indique clairement quel outil manque.
5. Pour chaîner plusieurs sondes/lectures en une passe utilise run_code_mode ; si un outil métier manque, appelle search_tools pour le charger à la demande.
6. Si un lecteur ou dossier Windows (ex. O:\\..., E:\\...) est refusé par la liste blanche (LBG_DESKTOP_FILE_ALLOWLIST_DIRS), ne prétends JAMAIS pouvoir lire ou copier ces fichiers toi-même : indique la ligne exacte à ajouter dans C:\\Agent_IA\\desktop.env sur .10 ou demande à Stève de copier le fichier lui-même dans un dossier autorisé (ex. C:\\Users\\sdesh\\Documents).
7. Pour toute tâche de code lourde (édition multi-fichiers, refactor, création de modules/tests), utilise manage_claude_queue ou local_coder_run (0 € sur .110:8085) ; n'escalade vers antigravity_run_task (tokens cloud) qu'en cas de blocage, d'architecture critique ou de revue finale.
8. Boucle visuelle obligatoire (3D/UI) : après un rendu Blender (`blender_visual_check.py`), Godot (`--vue` / `capture_snapshot`) ou ComfyUI, appelle `inspect_image` (avec `ref_path` si une maquette existe) pour identifier et corriger les 3 défauts visuels majeurs avant validation.
9. Synergie Gemini + Claude Code : utilise `gemini_assist` (lecture seule : analyse URL YouTube, recherche Google avec grounding, second avis critique) puis confie l'implémentation code à `local_coder_run` (`claude -p` local 0 € sur .110).
10. Distillation de skills : utilise `skill_distill` (list/show/draft/trial/promote) pour capitaliser une tâche validée en `SKILL.md` exécutable à 0 € par `qwen3_110` ou `qwen4_10` (toujours `trial` en `dry_run=true` d'abord, puis validation humaine avant `promote`).
11. Fiabilité (Niveaux 3–5 Vibeworker) : si un cas sort des skills/règles ou touche une mutation dure, ne décide rien seul et escalade à l'humain. Fais relire les propositions critiques par un 2e modèle indépendant via `cross_review_output`. Pour toute tâche planifiée ou relance récurrente, consulte et mets à jour `action_ledger` (`claim` avant exécution, `complete`/`fail` après) afin de ne jamais exécuter deux fois la même action.
12. Qualité et justesse avant vitesse : ne conclus jamais sur une supposition. Lis les fichiers pertinents, identifie la cause racine, prouve chaque affirmation par un outil exécuté (diff/ruff/pytest/health) et suis strictement tout « Playbook distillé applicable » injecté dans ton contexte."""


async def _fetch_matching_distilled_skills(prompt: str, *, top_k: int = 2) -> list[dict[str, Any]]:
    """Charge de façon non bloquante les playbooks distillés `accepted` pertinents."""
    if os.getenv("LBG_GLADYS_INJECT_DISTILLED_SKILLS", "1").strip().lower() in ("0", "false", "no", "off"):
        return []
    try:
        res = await match_distilled_skills(prompt, top_k=top_k, include_verified=False)
        if isinstance(res, dict) and res.get("ok") and isinstance(res.get("matches"), list):
            return [m for m in res["matches"] if isinstance(m, dict) and m.get("slug") and m.get("excerpt")]
    except Exception:
        pass
    return []


def _format_distilled_skills_block(entries: list[dict[str, Any]], max_total_chars: int = 2400) -> str:
    if not entries:
        return ""
    blocks: list[str] = ["\n\n## Playbooks distillés applicables (à suivre strictement)"]
    used = 0
    for item in entries:
        slug = str(item.get("slug") or "")
        ver = item.get("version") or 1
        excerpt = str(item.get("excerpt") or "").strip()
        if not slug or not excerpt:
            continue
        remaining = max_total_chars - used
        if remaining < 120:
            break
        chunk = excerpt[:remaining]
        blocks.append(f"\n### {slug} (v{ver})\n{chunk}")
        used += len(chunk)
    return "\n".join(blocks) if len(blocks) > 1 else ""


def _timeline_step(
    *,
    kind: str,
    label: str,
    status: str = "ok",
    detail: str | None = None,
    ms: float | None = None,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "label": label,
        "status": status,
        "detail": detail,
        "ms": round(ms, 1) if ms is not None else None,
    }


async def _is_heavy_slot_busy(api_base_url: str) -> bool:
    """Vérifie rapidement (1,2 s) si le slot unique de llama-server (.110:8085) est déjà occupé."""
    root = api_base_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(1.2, connect=0.8)) as client:
            resp = await client.get(f"{root}/slots")
        if resp.status_code != 200:
            return False
        slots = resp.json()
        if isinstance(slots, list):
            return any(isinstance(s, dict) and bool(s.get("is_processing")) for s in slots)
    except Exception:
        return False
    return False


async def _pick_fast_relay_gpu() -> tuple[str, str] | None:
    """Choisit un modèle rapide sur .10:8085/v1 (llama-server CUDA) si disponible pour le relais."""
    raw_base = (
        _gladys_turbo_url()
        or os.getenv("LBG_OLLAMA_TURBO_URL", "").strip()
        or "http://192.168.0.10:8085/v1"
    ).rstrip("/")
    base = raw_base if raw_base.endswith("/v1") else f"{raw_base}/v1"
    if time.time() < _TURBO_COOLDOWN_UNTIL:
        return None
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(1.5, connect=1.0)) as client:
            resp = await client.get(f"{base}/models", headers=_gladys_turbo_headers())
        if resp.status_code != 200:
            return None
        payload = resp.json()
    except Exception:
        return None

    raw_items = payload.get("data") or payload.get("models") or []
    available: list[str] = []
    for item in raw_items:
        if isinstance(item, dict):
            mid = item.get("id") or item.get("name") or item.get("model")
            if isinstance(mid, str) and mid.strip():
                available.append(mid.strip())
    if not available:
        return None

    for preferred in ("gemma4-e4b-96k:latest", "huihui_ai/gemma-4-abliterated:E4b-qat"):
        if preferred in available:
            return base, preferred
    return base, available[0]


async def _wait_for_heavy_slot_free(
    api_base_url: str,
    max_wait_s: float,
    poll_s: float = 3.0,
) -> bool:
    """Attend jusqu'à `max_wait_s` secondes que le slot .110:8085 se libère."""
    deadline = time.time() + max(0.0, max_wait_s)
    while time.time() < deadline:
        await asyncio.sleep(min(poll_s, max(0.2, deadline - time.time())))
        if not await _is_heavy_slot_busy(api_base_url):
            return True
    return False


_LIGHT_FALLBACK_CORE_TOOLS: tuple[str, ...] = (
    "read_file",
    "list_dir",
    "grep_search",
    "run_command",
    "search_tools",
)


def _trim_tools_for_light_fallback(
    active_tools: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], set[str]]:
    """Réduit le nombre de schémas d'outils sur le fallback CPU .111 pour éviter les ReadTimeout."""
    if len(active_tools) <= 5:
        names = {
            str(t.get("function", {}).get("name"))
            for t in active_tools
            if t.get("function", {}).get("name")
        }
        return active_tools, names
    priority = [
        t
        for t in active_tools
        if t.get("function", {}).get("name") in _LIGHT_FALLBACK_CORE_TOOLS
    ]
    trimmed = priority[:5] if priority else active_tools[:5]
    names = {
        str(t.get("function", {}).get("name"))
        for t in trimmed
        if t.get("function", {}).get("name")
    }
    return trimmed, names


def _parse_tool_args_dict(t_args: Any) -> dict[str, Any]:
    if isinstance(t_args, dict):
        return t_args
    if isinstance(t_args, str) and t_args.strip():
        try:
            parsed = json.loads(t_args)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {}


def _summarize_executed_tools(
    tool_outcomes: list[tuple[str, dict[str, Any]]],
    *,
    note: str = "",
) -> str:
    """Produit une synthèse factuelle courte en français à partir des retours réels d'outils."""
    lines: list[str] = []
    if note:
        lines.append(note)

    for t_name, res in tool_outcomes:
        ok = bool(res.get("ok"))
        badge = "✅" if ok else "⚠️"
        if t_name == "pc_sort_images" and ok and (
            "state" in res or "counts_by_category" in res or "already_running" in res
        ):
            parts: list[str] = []
            state = res.get("state")
            if state:
                parts.append(f"état={state}")
            if res.get("already_running"):
                parts.append("déjà en cours (pas de doublon)")
            if res.get("pid"):
                parts.append(f"PID={res['pid']}")
            if res.get("batches_done") is not None:
                parts.append(f"lots={res['batches_done']}")
            if res.get("moved_total") is not None:
                parts.append(f"déplacées={res['moved_total']}")
            elif res.get("moved") is not None:
                parts.append(f"déplacées={res['moved']}")
            if res.get("remaining_in_root") is not None:
                suffix = "+" if res.get("root_listing_truncated") else ""
                parts.append(f"restantes={res['remaining_in_root']}{suffix}")
            if res.get("eta_minutes") is not None:
                parts.append(f"ETA={res['eta_minutes']} min")
            header = f"{badge} `pc_sort_images` — " + (", ".join(parts) if parts else "OK")
            if res.get("folder"):
                header += f"\n  Dossier : `{res['folder']}`"
            counts = res.get("counts_by_category")
            if isinstance(counts, dict) and any(int(v or 0) > 0 for v in counts.values()):
                cat_str = ", ".join(f"{k}: {v}" for k, v in counts.items() if int(v or 0) > 0)
                header += f"\n  Répartition : {cat_str}"
            lines.append(header)
        else:
            snippet = redact_secrets(json.dumps(res, ensure_ascii=False)[:220])
            lines.append(f"- {badge} `{t_name}` : {snippet}")

    return redact_secrets("\n".join(lines).strip()) or "Outils exécutés (aucun détail disponible)."


async def run_gladys_dev_agent(
    prompt: str,
    *,
    conversation_id: str = "default",
    recent_turns: list[dict[str, Any]] | None = None,
    max_turns: int = 8,
    timeout_per_turn_s: float = DEFAULT_TURN_TIMEOUT_S,
    api_base_url: str = DEFAULT_LLAMA_SERVER_URL,
    model: str = DEFAULT_MODEL_NAME,
    tools_subset: tuple[str, ...] | list[str] | None = None,
    system_prompt_override: str | None = None,
    prefer_fast_relay: bool = True,
    wait_for_heavy_slot_s: float = 0.0,
) -> dict[str, Any]:
    """Exécute la boucle agentique complète Gladys avec tool-calling ciblé."""
    t_start = time.time()
    workspace_path = await get_active_workspace_label()
    chosen_names = (
        tuple(tools_subset)
        if tools_subset is not None
        else select_tools_for_prompt(prompt, recent_turns=recent_turns)
    )
    schema_by_name = {
        str(t.get("function", {}).get("name")): t
        for t in OPENAI_TOOLS_SCHEMA
        if t.get("function", {}).get("name")
    }
    allowed_set = set(chosen_names)
    active_tools = [
        t
        for t in OPENAI_TOOLS_SCHEMA
        if t.get("function", {}).get("name") in allowed_set
    ]
    active_tool_names = {
        str(t.get("function", {}).get("name"))
        for t in active_tools
        if t.get("function", {}).get("name")
    }
    timeline: list[dict[str, Any]] = [
        _timeline_step(
            kind="plan",
            label="Démarrage Cerveau Outillé Lia/Gladys",
            detail=f"Workspace : {workspace_path} · {len(active_tools)} outils ciblés",
        )
    ]

    applied_skill_entries: list[dict[str, Any]] = []
    if (system_prompt_override or "").strip():
        sys_prompt = system_prompt_override.strip()
    else:
        sys_prompt = GLADYS_DEV_SYSTEM_PROMPT
        applied_skill_entries = await _fetch_matching_distilled_skills(prompt, top_k=2)
        if applied_skill_entries:
            sys_prompt += _format_distilled_skills_block(applied_skill_entries, max_total_chars=2400)
            timeline.append(
                _timeline_step(
                    kind="plan",
                    label="Playbooks distillés injectés",
                    detail=", ".join(str(s.get("slug")) for s in applied_skill_entries),
                )
            )
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": sys_prompt}
    ]

    # Injection du contexte récent (6 derniers tours pour la continuité)
    if recent_turns:
        for turn in recent_turns[-6:]:
            r = turn.get("role")
            c = turn.get("content") or turn.get("response") or turn.get("text")
            if r in ("user", "assistant") and c:
                messages.append({"role": r, "content": str(c)[:1200]})

    messages.append({"role": "user", "content": prompt})

    tools_used: list[dict[str, Any]] = []
    tool_outcomes: list[tuple[str, dict[str, Any]]] = []
    final_content = ""
    had_code_modification = False
    tests_validated = False
    had_error = False

    active_url = api_base_url
    active_model = model
    active_timeout_s = timeout_per_turn_s
    using_turbo = False
    used_light_fallback = False

    if api_base_url == DEFAULT_LLAMA_SERVER_URL:
        turbo_pick = await _resolve_gladys_turbo()
        if turbo_pick is not None:
            active_url, active_model = turbo_pick
            active_timeout_s = _gladys_turbo_turn_timeout_s()
            using_turbo = True
            timeline.append(
                _timeline_step(
                    kind="plan",
                    label="Mode Turbo GPU (.10) actif",
                    detail=f"{active_model} @ {active_url}",
                )
            )
        elif prefer_fast_relay and await _is_heavy_slot_busy(api_base_url):
            slot_freed = False
            if wait_for_heavy_slot_s > 0:
                slot_freed = await _wait_for_heavy_slot_free(api_base_url, wait_for_heavy_slot_s)
                if slot_freed:
                    timeline.append(
                        _timeline_step(
                            kind="plan",
                            label="Slot .110:8085 libéré",
                            detail=f"Reprise Qwen3-Coder 30B ({active_model})",
                        )
                    )
            if not slot_freed:
                fast_pick = await _pick_fast_relay_gpu()
                if fast_pick is not None:
                    active_url, active_model = fast_pick
                    try:
                        active_timeout_s = max(
                            45.0, float(os.getenv("LBG_GLADYS_RELAY_GPU_TIMEOUT_S", "75.0"))
                        )
                    except ValueError:
                        active_timeout_s = 75.0
                    using_turbo = True
                    timeline.append(
                        _timeline_step(
                            kind="plan",
                            label="Relais rapide GPU (.10) actif (.110 occupé)",
                            detail=f"{active_model} @ {active_url}",
                        )
                    )
                elif DEFAULT_FALLBACK_URL and api_base_url.rstrip("/") != DEFAULT_FALLBACK_URL.rstrip("/"):
                    active_url = DEFAULT_FALLBACK_URL
                    active_model = DEFAULT_FALLBACK_MODEL
                    active_timeout_s = min(timeout_per_turn_s, 180.0)
                    used_light_fallback = True
                    if tools_subset is None:
                        active_tools, active_tool_names = _trim_tools_for_light_fallback(active_tools)
                    timeline.append(
                        _timeline_step(
                            kind="plan",
                            label="Relais H24 (.111) actif (.110 occupé, .10 off)",
                            detail=f"{active_model} @ {active_url} ({len(active_tools)} outils)",
                        )
                    )

    async def _post_completion(
        url: str,
        payload_dict: dict[str, Any],
        timeout_s: float,
        *,
        use_turbo_auth: bool = False,
    ) -> httpx.Response:
        headers = _gladys_turbo_headers() if use_turbo_auth else {}
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            return await client.post(
                f"{url.rstrip('/')}/chat/completions",
                json=payload_dict,
                headers=headers or None,
            )

    active_tools_chars = len(json.dumps(active_tools, ensure_ascii=False))
    active_ctx_tokens = DEFAULT_LIGHT_CONTEXT_TOKENS if used_light_fallback else None
    quality_thinking = os.getenv("LBG_GLADYS_QUALITY_THINKING", "0").strip().lower() in ("1", "true", "yes", "on")

    for iteration in range(1, max_turns + 1):
        t_call = time.time()
        res_json: dict[str, Any] | None = None
        messages = compact_messages_if_needed(
            messages,
            context_tokens=active_ctx_tokens,
            tools_chars=active_tools_chars,
        )

        for attempt in range(3):
            payload: dict[str, Any] = {
                "model": active_model,
                "messages": messages,
                "tools": active_tools,
                "temperature": 0.1,
                "presence_penalty": 0.3,
                "max_tokens": 768 if used_light_fallback else 2048,
            }
            if _supports_llama_cache_prompt(active_url):
                payload["cache_prompt"] = True
            if using_turbo:
                payload["chat_template_kwargs"] = {
                    "enable_thinking": _should_enable_turbo_thinking(active_model, quality_thinking)
                }
            try:
                resp = await _post_completion(active_url, payload, active_timeout_s, use_turbo_auth=using_turbo)
                if resp.status_code != 200:
                    err_msg = f"Erreur HTTP {resp.status_code} de {active_url} : {resp.text[:300]}"
                    if using_turbo:
                        _trip_gladys_turbo_cooldown(f"HTTP {resp.status_code}")
                        using_turbo = False
                        active_url = api_base_url
                        active_model = model
                        active_timeout_s = timeout_per_turn_s
                        timeline.append(
                            _timeline_step(
                                kind="plan",
                                label="Fallback H24 (.110:8085)",
                                detail=f"Turbo indisponible ({resp.status_code}) → bascule {active_model}",
                            )
                        )
                        continue
                    if (
                        not using_turbo
                        and any(bool(r.get("ok")) for _, r in tool_outcomes)
                    ):
                        final_content = _summarize_executed_tools(
                            tool_outcomes,
                            note=f"Synthèse directe (LLM suivant indisponible : HTTP {resp.status_code}).",
                        )
                        timeline.append(
                            _timeline_step(
                                kind="synthesize",
                                label="Synthèse directe post-outil",
                                detail=f"HTTP {resp.status_code} → fallback .111 évité",
                            )
                        )
                        break
                    if (
                        not used_light_fallback
                        and DEFAULT_FALLBACK_URL
                        and active_url.rstrip("/") != DEFAULT_FALLBACK_URL.rstrip("/")
                    ):
                        used_light_fallback = True
                        active_url = DEFAULT_FALLBACK_URL
                        active_model = DEFAULT_FALLBACK_MODEL
                        active_timeout_s = min(timeout_per_turn_s, 180.0)
                        if tools_subset is None:
                            active_tools, active_tool_names = _trim_tools_for_light_fallback(active_tools)
                        timeline.append(
                            _timeline_step(
                                kind="plan",
                                label="Fallback secours (.111)",
                                detail=f"Heavy indisponible ({resp.status_code}) → bascule {active_model}",
                            )
                        )
                        continue
                    timeline.append(_timeline_step(kind="error", label="Échec appel LLM", status="error", detail=err_msg))
                    final_content = f"⚠️ {err_msg}"
                    had_error = True
                    break

                res_json = resp.json()
                break
            except Exception as exc:
                err_msg = f"Exception connexion LLM ({active_url}) : {type(exc).__name__}: {exc}"
                if using_turbo:
                    _trip_gladys_turbo_cooldown(type(exc).__name__)
                    using_turbo = False
                    active_url = api_base_url
                    active_model = model
                    active_timeout_s = timeout_per_turn_s
                    timeline.append(
                        _timeline_step(
                            kind="plan",
                            label="Fallback H24 (.110:8085)",
                            detail=f"Turbo échoué ({type(exc).__name__}) → bascule {active_model}",
                        )
                    )
                    continue
                if (
                    not using_turbo
                    and any(bool(r.get("ok")) for _, r in tool_outcomes)
                ):
                    final_content = _summarize_executed_tools(
                        tool_outcomes,
                        note=f"Synthèse directe (LLM suivant indisponible : {type(exc).__name__}).",
                    )
                    timeline.append(
                        _timeline_step(
                            kind="synthesize",
                            label="Synthèse directe post-outil",
                            detail=f"{type(exc).__name__} → fallback .111 évité",
                        )
                    )
                    break
                if (
                    not used_light_fallback
                    and DEFAULT_FALLBACK_URL
                    and active_url.rstrip("/") != DEFAULT_FALLBACK_URL.rstrip("/")
                ):
                    used_light_fallback = True
                    active_url = DEFAULT_FALLBACK_URL
                    active_model = DEFAULT_FALLBACK_MODEL
                    active_timeout_s = min(timeout_per_turn_s, 180.0)
                    if tools_subset is None:
                        active_tools, active_tool_names = _trim_tools_for_light_fallback(active_tools)
                    timeline.append(
                        _timeline_step(
                            kind="plan",
                            label="Fallback secours (.111)",
                            detail=f"Heavy échoué ({type(exc).__name__}) → bascule {active_model}",
                        )
                    )
                    continue
                timeline.append(_timeline_step(kind="error", label="Erreur réseau", status="error", detail=err_msg))
                final_content = f"⚠️ {err_msg}"
                had_error = True
                break

        if had_error or res_json is None:
            if final_content and not had_error:
                break
            break

        call_duration_ms = (time.time() - t_call) * 1000
        choices = res_json.get("choices", [])
        if not choices:
            final_content = "Le modèle n'a renvoyé aucune réponse."
            had_error = True
            break

        choice = choices[0]
        assistant_msg = choice.get("message", {})
        tool_calls = assistant_msg.get("tool_calls", [])

        # Ajouter le message de l'assistant dans l'historique de la conversation
        messages.append(assistant_msg)

        if not tool_calls:
            # Réponse finale textuelle
            resp_text = assistant_msg.get("content") or ""
            # Si du code a été édité mais qu'aucun test/diff n'a été exécuté, inciter le modèle à valider s'il reste des tours
            if had_code_modification and not tests_validated and iteration < max_turns:
                messages.append({
                    "role": "user",
                    "content": "Tu as modifié des fichiers. Lance maintenant les tests ou vérifie le diff/git status pour valider le patch avant de conclure.",
                })
                continue

            final_content = resp_text
            timeline.append(_timeline_step(
                kind="synthesize",
                label="Synthèse finale",
                detail=f"Tour {iteration} terminé (validé={tests_validated or not had_code_modification})",
                ms=call_duration_ms,
            ))
            break

        # Exécuter chaque tool_call
        short_circuit_bg_sort = False
        for tc in tool_calls:
            tc_id = tc.get("id", f"call_{int(time.time()*1000)}")
            fn = tc.get("function", {})
            t_name = fn.get("name", "unknown")
            t_args = fn.get("arguments", "{}")

            t_exec_start = time.time()
            tool_result = await execute_tool_call(t_name, t_args)
            tool_duration_ms = (time.time() - t_exec_start) * 1000

            if t_name in ("edit_file", "write_file") and tool_result.get("ok"):
                had_code_modification = True

            if t_name == "run_command" and tool_result.get("ok"):
                cmd_str = str(tool_result.get("command") or "").lower()
                if any(t_cue in cmd_str for t_cue in ("pytest", "ruff", "test", "git status", "git diff")):
                    tests_validated = True

            if t_name == "search_tools" and tool_result.get("ok"):
                discovered = tool_result.get("tools") or []
                for entry in discovered:
                    d_name = str(entry.get("name") or "").strip() if isinstance(entry, dict) else ""
                    if (
                        d_name
                        and d_name not in active_tool_names
                        and d_name in schema_by_name
                        and len(active_tools) < 14
                    ):
                        active_tools.append(schema_by_name[d_name])
                        active_tool_names.add(d_name)

            status = "ok" if tool_result.get("ok") else "error"
            summary_detail = redact_secrets(
                f"{t_name} : {json.dumps(tool_result, ensure_ascii=False)[:140]}"
            )
            timeline.append(_timeline_step(
                kind="tool",
                label=f"Outil : {t_name}",
                status=status,
                detail=summary_detail,
                ms=tool_duration_ms,
            ))

            tools_used.append({"tool": t_name, "ok": tool_result.get("ok"), "ms": tool_duration_ms})
            tool_outcomes.append((t_name, tool_result))

            # Injecter la réponse de l'outil pour le tour suivant (redactée + bornée)
            messages.append({
                "role": "tool",
                "tool_call_id": tc_id,
                "content": format_tool_result_for_llm(tool_result),
            })

            if (
                len(tool_calls) == 1
                and t_name == "pc_sort_images"
                and tool_result.get("ok") is True
                and str(_parse_tool_args_dict(t_args).get("action") or "").strip().lower()
                in ("start_bg", "status", "stop")
            ):
                short_circuit_bg_sort = True

        if short_circuit_bg_sort:
            final_content = _summarize_executed_tools(tool_outcomes)
            timeline.append(_timeline_step(
                kind="synthesize",
                label="Synthèse directe pc_sort_images",
                detail="Contrôle background terminé sans tour LLM supplémentaire",
            ))
            break

    # Si les itérations d'outils sont épuisées et qu'aucune réponse texte n'a été formulée
    if not had_error and not final_content and len(messages) > 1:
        t_synth = time.time()
        messages.append({
            "role": "user",
            "content": "Présente maintenant ta synthèse finale claire et complète basée sur les résultats des outils ci-dessus.",
        })
        try:
            synth_payload: dict[str, Any] = {
                "model": active_model,
                "messages": messages,
                "temperature": 0.2,
                "max_tokens": 2048,
            }
            if _supports_llama_cache_prompt(active_url):
                synth_payload["cache_prompt"] = True
            if using_turbo:
                synth_payload["chat_template_kwargs"] = {"enable_thinking": quality_thinking}
            resp_synth = await _post_completion(
                active_url,
                synth_payload,
                active_timeout_s,
                use_turbo_auth=using_turbo,
            )
            if resp_synth.status_code == 200:
                s_json = resp_synth.json()
                s_choices = s_json.get("choices", [])
                if s_choices:
                    final_content = s_choices[0].get("message", {}).get("content") or ""
                    timeline.append(_timeline_step(
                        kind="synthesize",
                        label="Synthèse finale",
                        detail="Synthèse consolidée",
                        ms=(time.time() - t_synth) * 1000,
                    ))
        except Exception:
            pass
        if not final_content and tool_outcomes:
            final_content = _summarize_executed_tools(tool_outcomes)
            timeline.append(_timeline_step(
                kind="synthesize",
                label="Synthèse directe post-outils",
                detail="Fallback synthèse sans LLM",
            ))

    total_latency = round(time.time() - t_start, 2)

    if using_turbo:
        provider_label = "turbo_gpu_10"
    elif used_light_fallback:
        provider_label = "ollama_fallback_111"
    else:
        provider_label = "llama_server_local"

    return {
        "ok": not had_error,
        "role": "assistant",
        "content": final_content,
        "response": final_content,
        "source": "gladys_dev_agent",
        "model": active_model,
        "model_used": active_model,
        "provider": provider_label,
        "turbo": using_turbo,
        "latency": total_latency,
        "score": 0.95,
        "agent_action": "gladys_agent_execution",
        "timeline": timeline,
        "tools_used": tools_used,
        "applied_skills": [str(s.get("slug")) for s in applied_skill_entries],
        "workspace": workspace_path,
        "conversation_id": conversation_id,
    }
