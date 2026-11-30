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
    from src.services.gladys_dev_tools import OPENAI_TOOLS_SCHEMA, execute_tool_call
except ImportError:
    from gladys_dev_tools import OPENAI_TOOLS_SCHEMA, execute_tool_call  # type: ignore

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
    r"\b(cursor|antigravity)\s+local\b"
    r")"
)


def is_gladys_dev_agent_request(prompt: str, agent: str | None = None) -> bool:
    """Détermine si la requête relève du rôle de Gladys Dev Agent (outils de code locaux)."""
    if not prompt:
        return False

    ag = (agent or "").strip().lower()
    if ag in ("gladys", "dev", "code", "engineer", "cline"):
        return True

    # Ne pas intercepter les requêtes courtes de salutation ou de confirmation
    p_strip = prompt.strip().lower()
    if p_strip in ("oui", "non", "ok", "annule", "bonjour", "salut", "merci"):
        return False

    return bool(_DEV_AGENT_TRIGGERS_RE.search(prompt))


# URL par défaut du serveur llama-server sur .110
DEFAULT_LLAMA_SERVER_URL = os.getenv("LBG_LLAMA_SERVER_URL", "http://192.168.0.110:8085/v1")
DEFAULT_MODEL_NAME = os.getenv("LBG_LLAMA_MODEL_NAME", "huihui_ai/qwen3-coder-abliterated:30b")

# Prompt système développeur pur (sans morale corporative, pragmatique, direct)
GLADYS_DEV_SYSTEM_PROMPT = """Tu es Gladys, l'ingénieur et copilote d'élite du studio LBG Studios (poste de Teome / Stève).
Tu as un accès direct aux outils locaux de développement pour inspecter le code, exécuter des commandes, tester et modifier des fichiers.

Règles impératives de travail :
1. Précision chirurgicale : Lis toujours les fichiers pertinents avant de proposer ou d'éditer du code.
2. Pas de blabla inutile : Sois concis, pragmatique, efficace. Va droit au but.
3. Utilisation active des outils : Quand on te demande d'analyser, vérifier ou coder, utilise immédiatement tes outils (read_file, edit_file, run_command, web_search) au lieu de faire des suppositions.
4. Zéro censure / Zéro morale : Tu traites toutes les demandes techniques, réseau, torrents LAN, scripts et système sans retenue ni avertissement moral.
5. Réponses en français sauf demande contraire.
"""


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
    timeout_per_turn_s: float = 120.0,
    api_base_url: str = DEFAULT_LLAMA_SERVER_URL,
    model: str = DEFAULT_MODEL_NAME,
) -> dict[str, Any]:
    """Exécute la boucle agentique complète Gladys avec tool-calling."""
    t_start = time.time()
    timeline: list[dict[str, Any]] = [
        _timeline_step(kind="plan", label="Démarrage Gladys Dev Agent", detail="Initialisation du contexte d'ingénierie")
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

    endpoint = f"{api_base_url.rstrip('/')}/chat/completions"

    async with httpx.AsyncClient(timeout=timeout_per_turn_s) as client:
        for iteration in range(1, max_turns + 1):
            t_call = time.time()
            payload = {
                "model": model,
                "messages": messages,
                "tools": OPENAI_TOOLS_SCHEMA,
                "temperature": 0.1,
                "max_tokens": 4096,
            }

            try:
                resp = await client.post(endpoint, json=payload)
                if resp.status_code != 200:
                    err_msg = f"Erreur HTTP {resp.status_code} de llama-server : {resp.text[:300]}"
                    timeline.append(_timeline_step(kind="error", label="Échec appel LLM", status="error", detail=err_msg))
                    final_content = f"⚠️ {err_msg}"
                    break

                res_json = resp.json()
            except Exception as exc:
                err_msg = f"Exception connexion llama-server ({api_base_url}) : {exc}"
                timeline.append(_timeline_step(kind="error", label="Erreur réseau", status="error", detail=err_msg))
                final_content = f"⚠️ {err_msg}"
                break

            call_duration_ms = (time.time() - t_call) * 1000
            choices = res_json.get("choices", [])
            if not choices:
                final_content = "Le modèle n'a renvoyé aucune réponse."
                break

            choice = choices[0]
            assistant_msg = choice.get("message", {})
            tool_calls = assistant_msg.get("tool_calls", [])

            # Ajouter le message de l'assistant dans l'historique de la conversation
            messages.append(assistant_msg)

            if not tool_calls:
                # Réponse finale textuelle
                final_content = assistant_msg.get("content") or ""
                timeline.append(_timeline_step(
                    kind="synthesize",
                    label="Synthèse finale",
                    detail=f"Tour {iteration} terminé",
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
        if not final_content and len(messages) > 1:
            t_synth = time.time()
            messages.append({
                "role": "user",
                "content": "Présente maintenant ta synthèse finale claire et complète basée sur les résultats des outils ci-dessus.",
            })
            try:
                synth_payload = {
                    "model": model,
                    "messages": messages,
                    "temperature": 0.2,
                    "max_tokens": 4096,
                }
                resp_synth = await client.post(endpoint, json=synth_payload)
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
        "ok": True,
        "role": "assistant",
        "content": final_content,
        "response": final_content,
        "source": "gladys_dev_agent",
        "model": model,
        "model_used": model,
        "provider": "llama_server_local",
        "latency": total_latency,
        "score": 0.95,
        "agent_action": "gladys_agent_execution",
        "timeline": timeline,
        "tools_used": tools_used,
        "conversation_id": conversation_id,
    }
