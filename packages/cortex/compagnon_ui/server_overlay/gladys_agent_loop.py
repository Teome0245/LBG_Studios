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
    )
except ImportError:
    from gladys_dev_tools import (  # type: ignore
        OPENAI_TOOLS_SCHEMA,
        execute_tool_call,
        get_active_workspace_label,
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
    r"\b(cr[ée]e|g[ée]n[èe]re|fabrique|convertis|remixe|kitbash|ajoute|publie|pr[ée]pare)\s+(?:(?:un|une|le|la|ce|des)\s+)?(?:(?:nouveau|nouvelle|prochain)\s+)?(?:avatar|mod[èe]le|perso|personnage|pnj|vrm|vrma|glb|fbx|pack|boutique|ailes|cornes|katana|cape|visière|jetpack)\b|"
    r"\b(blender|tripo3d|mpfb2?|kitbash|remix|itch\.io|gumroad|booth)\b.*\b(vrm|vrma|avatar|pnj|glb|personnage|pack|boutique)\b|"
    r"(?:^|[\s(\"'«])[A-Za-z]:\\[^\s\"')\]>]+|"
    r"\b(cursor|antigravity)\s+local\b"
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
DEFAULT_TURN_TIMEOUT_S = float(os.getenv("LBG_GLADYS_TURN_TIMEOUT_S", "300"))

# État circuit-breaker Mode Turbo GPU (.10)
_TURBO_COOLDOWN_UNTIL: float = 0.0


def _gladys_turbo_url() -> str:
    """URL OpenAI-compatible GPU Turbo opportuniste (ex. .10:11434/v1 ou .10:8085/v1)."""
    enabled = os.getenv("LBG_GLADYS_TURBO_ENABLED", "1").strip().lower()
    if enabled in ("0", "false", "no", "off"):
        return ""
    return os.getenv("LBG_GLADYS_TURBO_URL", "").strip().rstrip("/")


def _gladys_turbo_model() -> str:
    return os.getenv("LBG_GLADYS_TURBO_MODEL", "").strip()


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
    """Sonde rapidement le backend Turbo (.10). Retourne (base_url, model) ou None."""
    turbo_url = _gladys_turbo_url()
    if not turbo_url or time.time() < _TURBO_COOLDOWN_UNTIL:
        return None

    preferred = _gladys_turbo_model()
    probe_s = _gladys_turbo_probe_timeout_s()
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(probe_s, connect=min(probe_s, 1.5))
        ) as client:
            resp = await client.get(f"{turbo_url}/models")
            if resp.status_code != 200:
                _trip_gladys_turbo_cooldown(f"HTTP {resp.status_code} sur /models")
                return None
            payload = resp.json()
    except Exception as exc:
        _trip_gladys_turbo_cooldown(f"probe échouée: {type(exc).__name__}")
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

    if preferred:
        if preferred in available:
            return turbo_url, preferred
        # Autoriser un match par suffixe/préfixe exact sans casser le choix utilisateur
        for m in available:
            if m.lower() == preferred.lower():
                return turbo_url, m
        return None

    # Sans modèle explicite : ne sélectionner automatiquement qu'un modèle explicitement "coder"
    for m in available:
        if "coder" in m.lower():
            return turbo_url, m
    return None

# Prompt système développeur compact (économie de tokens prefill sur 30B local)
GLADYS_DEV_SYSTEM_PROMPT = """Tu es Gladys, exécutant dev & studio 3D local LBG Studios. Réponds en français, concis, sans morale.
Règles :
1. Lis la portion ciblée (read_file) avant d'éditer.
2. Après edit_file/write_file, lance toujours le test ou diff (run_command : pytest/ruff/git diff).
3. Studio 3D/Vidéo/YouTube : create_vrm_avatar_blender (CC0), remix_vrm_avatar_blender (kitbash), build_avatar_shop_pack (pack boutique complet), render_vrm_turntable_360 (turntable 360° split-screen + sheet 4 vues), convert_3d_to_vrm_blender, cinematic_video_pipeline (Wan VACE / LTX-2 sur .10:8188), youtube_outliers_packaging (outliers/bending/audit/21 hooks/retention/plan), generate_micro_sketch_25s (micro-sketch 25s 0 dialogue + 8 plans ComfyUI).
4. Respecte les File Locks (lock_file/unlock_file/list_locked_files) : ne contourne jamais un fichier verrouillé. Ne conclus qu'après un test vert ou un échec explicite. Pas de blabla.
5. Documents PC Windows (chemins C:\\..., D:\\...) : utilise exclusivement pc_list_dir, pc_read_document et pc_write_document (qui gèrent .txt, .md, .docx, .odt, .rtf, .pdf via l'agent Windows .10:5005), jamais read_file/list_dir Linux ni pytest/git diff."""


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


async def run_gladys_dev_agent(
    prompt: str,
    *,
    conversation_id: str = "default",
    recent_turns: list[dict[str, Any]] | None = None,
    max_turns: int = 6,
    timeout_per_turn_s: float = DEFAULT_TURN_TIMEOUT_S,
    api_base_url: str = DEFAULT_LLAMA_SERVER_URL,
    model: str = DEFAULT_MODEL_NAME,
) -> dict[str, Any]:
    """Exécute la boucle agentique complète Gladys avec tool-calling."""
    t_start = time.time()
    workspace_path = await get_active_workspace_label()
    timeline: list[dict[str, Any]] = [
        _timeline_step(
            kind="plan",
            label="Démarrage Gladys Dev Agent",
            detail=f"Workspace actif : {workspace_path}",
        )
    ]

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": GLADYS_DEV_SYSTEM_PROMPT}
    ]

    # Injection du contexte récent (2 derniers tours pour la continuité)
    if recent_turns:
        for turn in recent_turns[-2:]:
            r = turn.get("role")
            c = turn.get("content") or turn.get("response") or turn.get("text")
            if r in ("user", "assistant") and c:
                messages.append({"role": r, "content": str(c)[:1500]})

    messages.append({"role": "user", "content": prompt})

    tools_used: list[dict[str, Any]] = []
    final_content = ""
    had_code_modification = False
    tests_validated = False
    had_error = False

    active_url = api_base_url
    active_model = model
    active_timeout_s = timeout_per_turn_s
    using_turbo = False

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

    async def _post_completion(
        url: str,
        payload_dict: dict[str, Any],
        timeout_s: float,
    ) -> httpx.Response:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            return await client.post(f"{url.rstrip('/')}/chat/completions", json=payload_dict)

    for iteration in range(1, max_turns + 1):
        t_call = time.time()
        res_json: dict[str, Any] | None = None

        for attempt in range(2):
            payload = {
                "model": active_model,
                "messages": messages,
                "tools": OPENAI_TOOLS_SCHEMA,
                "temperature": 0.1,
                "max_tokens": 1536,
            }
            try:
                resp = await _post_completion(active_url, payload, active_timeout_s)
                if resp.status_code != 200:
                    err_msg = f"Erreur HTTP {resp.status_code} de {active_url} : {resp.text[:300]}"
                    if using_turbo and attempt == 0:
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
                    timeline.append(_timeline_step(kind="error", label="Échec appel LLM", status="error", detail=err_msg))
                    final_content = f"⚠️ {err_msg}"
                    had_error = True
                    break

                res_json = resp.json()
                break
            except Exception as exc:
                err_msg = f"Exception connexion LLM ({active_url}) : {type(exc).__name__}: {exc}"
                if using_turbo and attempt == 0:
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
                timeline.append(_timeline_step(kind="error", label="Erreur réseau", status="error", detail=err_msg))
                final_content = f"⚠️ {err_msg}"
                had_error = True
                break

        if had_error or res_json is None:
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

            status = "ok" if tool_result.get("ok") else "error"
            summary_detail = f"{t_name} : {json.dumps(tool_result, ensure_ascii=False)[:140]}"
            timeline.append(_timeline_step(
                kind="tool",
                label=f"Outil : {t_name}",
                status=status,
                detail=summary_detail,
                ms=tool_duration_ms,
            ))

            tools_used.append({"tool": t_name, "ok": tool_result.get("ok"), "ms": tool_duration_ms})

            # Injecter la réponse de l'outil pour le tour suivant
            messages.append({
                "role": "tool",
                "tool_call_id": tc_id,
                "content": json.dumps(tool_result, ensure_ascii=False),
            })

    # Si les itérations d'outils sont épuisées et qu'aucune réponse texte n'a été formulée
    if not had_error and not final_content and len(messages) > 1:
        t_synth = time.time()
        messages.append({
            "role": "user",
            "content": "Présente maintenant ta synthèse finale claire et complète basée sur les résultats des outils ci-dessus.",
        })
        try:
            synth_payload = {
                "model": active_model,
                "messages": messages,
                "temperature": 0.2,
                "max_tokens": 1536,
            }
            resp_synth = await _post_completion(active_url, synth_payload, active_timeout_s)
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

    total_latency = round(time.time() - t_start, 2)

    return {
        "ok": not had_error,
        "role": "assistant",
        "content": final_content,
        "response": final_content,
        "source": "gladys_dev_agent",
        "model": active_model,
        "model_used": active_model,
        "provider": "turbo_gpu_10" if using_turbo else "llama_server_local",
        "turbo": using_turbo,
        "latency": total_latency,
        "score": 0.95,
        "agent_action": "gladys_agent_execution",
        "timeline": timeline,
        "tools_used": tools_used,
        "workspace": workspace_path,
        "conversation_id": conversation_id,
    }
