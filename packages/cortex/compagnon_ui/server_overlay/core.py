"""
Routes racine historiquement inline dans `app/factory.py` : /history, /models, /ask, /brain.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse

from src.deps import get_brain_controller, get_router_ia
from src.schemas.orchestration import (
    AskJSONEnvelope,
    AskRequest,
    BrainJSONEnvelope,
    BrainRequest,
    ensure_dispatch_dict,
)
from src.services.brain_controller import BrainController
from src.services.history import get_history
from src.services.model_checker import list_models
from src.services.router import RouterIA
from src.services.sse_ask import stream_ask

router = APIRouter(tags=["Core"])

_STREAM_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    # nginx : pas de buffering sur le SSE (le flux part octet par octet)
    "X-Accel-Buffering": "no",
}


@router.get("/history")
async def history(limit: int = 20):
    return await get_history(limit)


@router.get("/chat/conversations")
async def chat_conversations(
    limit: int = 40,
    include_archived: bool = True,
    llm_router: RouterIA = Depends(get_router_ia),
):
    from src.services.conversation_memory import list_conversations_for_ui

    return await list_conversations_for_ui(
        llm_router, limit=limit, include_archived=include_archived
    )


@router.post("/chat/conversations/{conversation_id}/archive")
async def chat_archive(
    conversation_id: str,
    llm_router: RouterIA = Depends(get_router_ia),
):
    from src.services.conversation_memory import archive_conversation_for_ui

    return await archive_conversation_for_ui(llm_router, conversation_id, archived=True)


@router.post("/chat/conversations/{conversation_id}/unarchive")
async def chat_unarchive(
    conversation_id: str,
    llm_router: RouterIA = Depends(get_router_ia),
):
    from src.services.conversation_memory import archive_conversation_for_ui

    return await archive_conversation_for_ui(llm_router, conversation_id, archived=False)


@router.delete("/chat/conversations/{conversation_id}")
async def chat_delete(
    conversation_id: str,
    llm_router: RouterIA = Depends(get_router_ia),
):
    from src.services.conversation_memory import delete_conversation_for_ui

    return await delete_conversation_for_ui(llm_router, conversation_id)


@router.get("/chat/context/{conversation_id}")
async def chat_context(conversation_id: str, llm_router: RouterIA = Depends(get_router_ia)):
    from src.services.conversation_memory import load_conversation_for_ui

    return await load_conversation_for_ui(llm_router, conversation_id)


@router.get("/models")
async def get_models(llm_router: RouterIA = Depends(get_router_ia)):
    return {
        "fast": llm_router.model_fast,
        "balanced": llm_router.model_balanced,
        "smart": llm_router.model_smart,
    }


@router.get("/models/{provider}")
async def get_models_dynamic(provider: str):
    return await list_models(provider)


def _resolve_ask_args(body: AskRequest) -> tuple[str, str | None, str | None, str]:
    """(prompt, agent, model, mode) — raccourcis UI Agent + tier modèle (mutualisé /ask et /ask/stream)."""
    from src.services.team_routing import has_team_mention, strip_team_prefix

    try:
        from src.services.chat_intent import is_companion_chat
    except ImportError:  # pragma: no cover
        def is_companion_chat(_p: str) -> bool:  # type: ignore
            return False

    prompt = body.prompt or ""
    agent = (body.agent or "").strip() or None
    model = (body.model or "").strip() or None

    # Raccourcis UI Agent (sans boutons preset) — préfixes déterministes
    from src.services.desktop_dispatch import wants_desktop_open

    route = (agent or "auto").lower()
    # Desktop (ouvre/lance app) prime sur Team/Diagnostic — même si le sélecteur UI = Team
    if wants_desktop_open(prompt):
        agent = None
    else:
        # @iris / @themis / … → Team Campus même en agent=auto
        if route in ("auto", "") and has_team_mention(prompt):
            route = "team"
        # Sélecteur Agent=Team collé + chat identité → NE PAS préfixer team:
        # (sinon reflection→team_route → agent.fallback « compétences »)
        stripped, already_team = strip_team_prefix(prompt)
        chatty = is_companion_chat(stripped if already_team else prompt)
        if route == "team" and chatty and not has_team_mention(prompt):
            prompt = stripped if already_team else prompt
            agent = None
        elif route == "team" and not prompt.lstrip().lower().startswith("team:"):
            prompt = f"team: {prompt}"
            agent = None
        elif route == "cursor" and not prompt.lstrip().lower().startswith("cursor"):
            prompt = f"cursor: {prompt}"
            agent = None
        elif route == "tools" and "diagnostic" not in prompt.lower():
            prompt = f"fais un diagnostic : {prompt}"
            agent = None
        elif route in ("auto", ""):
            agent = None

    # Mode modèle UI → tier routeur
    mode = body.mode or "auto"
    if model in ("fast", "balanced", "smart"):
        mode = model
        model = None
    elif model == "auto":
        model = None

    return prompt, agent, model, mode


async def _ask_payload(body: AskRequest, llm_router: RouterIA) -> dict:
    prompt, agent, model, mode = _resolve_ask_args(body)
    cid = (body.conversation_id or "default").strip() or "default"

    # Routeur d'intention unifié (Phase 1, 2, 3)
    try:
        from src.services.route_turn import route_turn
    except ImportError:
        try:
            from route_turn import route_turn  # type: ignore
        except ImportError:
            route_turn = None  # type: ignore

    # Vérification d'une PendingAction en cours pour cette conversation
    try:
        from src.services.pending_actions import (
            clear_pending_action,
            execute_pending_action,
            get_pending_action,
            store_pending_action,
        )
    except ImportError:
        try:
            from pending_actions import (  # type: ignore
                clear_pending_action,
                execute_pending_action,
                get_pending_action,
                store_pending_action,
            )
        except ImportError:
            get_pending_action = None  # type: ignore

    active_pending = get_pending_action(cid) if get_pending_action else None

    # Chargement unique du contexte conversationnel pour la continuité (sticky dev_agent + historique)
    recent_turns: list[dict[str, Any]] = []
    last_assistant_text: str | None = None
    last_source: str | None = None
    try:
        from src.services.conversation_memory import load_conversation_for_ui

        stored_conv = await load_conversation_for_ui(llm_router, cid)
        if isinstance(stored_conv, dict):
            raw_turns = stored_conv.get("turns") or []
            if isinstance(raw_turns, list):
                recent_turns = raw_turns
            for turn in reversed(recent_turns):
                if isinstance(turn, dict) and turn.get("role") == "assistant":
                    last_assistant_text = str(
                        turn.get("content") or turn.get("response") or ""
                    ).strip() or None
                    meta = turn.get("meta")
                    if isinstance(meta, dict) and meta.get("source"):
                        last_source = str(meta.get("source")).strip() or None
                    break
            if not last_source:
                mem = stored_conv.get("memory") or {}
                raw_last_act = mem.get("last_action") if isinstance(mem, dict) else None
                if isinstance(raw_last_act, str) and raw_last_act.strip():
                    try:
                        parsed_act = json.loads(raw_last_act)
                        if isinstance(parsed_act, dict) and parsed_act.get("source"):
                            last_source = str(parsed_act.get("source")).strip() or None
                    except Exception:
                        pass
                elif isinstance(raw_last_act, dict) and raw_last_act.get("source"):
                    last_source = str(raw_last_act.get("source")).strip() or None
    except Exception:
        pass

    # Résolution de la route unique
    selected_route = "talk"
    if route_turn:
        selected_route = route_turn(
            prompt,
            agent=agent,
            has_pending=bool(active_pending),
            last_assistant=last_assistant_text,
            last_source=last_source,
        )

    # Si une carte était active mais que la route est un nouvel ordre (code, média, action directe),
    # la carte précédente est annulée (Phase 2 règle 1)
    if active_pending and selected_route in ("media_search", "direct_action", "dev_agent", "cancel"):
        if clear_pending_action:
            clear_pending_action(cid)
        active_pending = None

    if selected_route == "cancel":
        return {
            "ok": True,
            "content": "Entendu, action annulée. Je reste à votre écoute pour toute autre demande.",
            "response": "Entendu, action annulée. Je reste à votre écoute pour toute autre demande.",
            "source": "pending_action_cancelled",
        }

    if selected_route == "confirm" and active_pending:
        if clear_pending_action:
            clear_pending_action(cid)
        return await execute_pending_action(active_pending)

    # Route media_search : recherche et résolution de liens torrents via SearXNG
    if selected_route == "media_search":
        try:
            from src.services.media_search import resolve_media_torrent_search
        except ImportError:
            try:
                from media_search import resolve_media_torrent_search  # type: ignore
            except ImportError:
                resolve_media_torrent_search = None  # type: ignore

        if resolve_media_torrent_search:
            recent_turns = None
            try:
                from src.services.conversation_memory import load_conversation_for_ui
                stored_conv = await load_conversation_for_ui(llm_router, cid)
                recent_turns = stored_conv.get("turns", []) if isinstance(stored_conv, dict) else []
            except Exception:
                pass

            media_res = resolve_media_torrent_search(prompt, cid, recent_turns=recent_turns)
            if media_res:
                p_act = media_res.get("pending_action")
                if p_act and hasattr(p_act, "to_card_dict"):
                    if store_pending_action:
                        store_pending_action(cid, p_act)
                    media_res["pending_action"] = p_act.to_card_dict()
                return media_res

    # Route direct_action : Effet maison / LAN / hub -> armement carte HITL, pas d'exécution immédiate dans le même tour
    if selected_route == "direct_action":
        try:
            from src.services.pending_actions import detect_direct_action_intent
        except ImportError:
            try:
                from pending_actions import detect_direct_action_intent  # type: ignore
            except ImportError:
                detect_direct_action_intent = None  # type: ignore

        if detect_direct_action_intent and store_pending_action:
            direct_action = detect_direct_action_intent(prompt, cid)
            if direct_action:
                store_pending_action(cid, direct_action)
                resp_text = (
                    f"J'ai préparé l'action canonique **{direct_action.label}** ({direct_action.summary}). "
                    "Souhaitez-vous que je l'exécute ?"
                )
                return {
                    "ok": True,
                    "content": resp_text,
                    "response": resp_text,
                    "source": "direct_action_prepared",
                    "pending_action": direct_action.to_card_dict(),
                }

    # Route dev_agent : Boucle agentique Cerveau Outillé (Qwen3-Coder 30B .110:8085 / Turbo .10 / H24 .111)
    if selected_route == "dev_agent" or (
        (agent or "").strip().lower() == "brain" and len(prompt.strip()) > 3
    ):
        try:
            from src.services.gladys_agent_loop import run_gladys_dev_agent
        except ImportError:
            try:
                from gladys_agent_loop import run_gladys_dev_agent  # type: ignore
            except ImportError:
                run_gladys_dev_agent = None  # type: ignore

        if run_gladys_dev_agent:
            dev_res = await run_gladys_dev_agent(
                prompt,
                conversation_id=cid,
                recent_turns=recent_turns or None,
            )
            try:
                from src.services.conversation_memory import persist_exchange

                await persist_exchange(
                    llm_router,
                    conversation_id=cid,
                    prompt=prompt,
                    result=dev_res,
                )
            except Exception:
                pass
            return dev_res

    # Route learned_intent : vérification intention apprise L2
    try:
        from src.services.intent_forge import match_learned_intent
    except ImportError:
        try:
            from intent_forge import match_learned_intent  # type: ignore
        except ImportError:
            match_learned_intent = None  # type: ignore

    matched_learned = match_learned_intent(prompt) if match_learned_intent else None
    if matched_learned and get_pending_action:
        action_name = str(matched_learned.get("action") or "action")
        label = str(matched_learned.get("label") or action_name)
        target_cap = str(matched_learned.get("target_capability") or "capability")
        from pending_actions import PendingAction  # type: ignore

        learned_action = PendingAction(
            action_id=f"act_learned_{action_name}_{int(time.time())}",
            conversation_id=cid,
            action_type="learned_capability",
            label=label,
            summary=f"Exécution de l'action apprise `{label}` (capacité : `{target_cap}`).",
            command=["capability_exec", target_cap],
            context={"action_key": action_name, "target_capability": target_cap},
            button_text=f"Exécuter {label}",
            cancel_text="Annuler",
        )
        store_pending_action(cid, learned_action)
        resp_text = (
            f"J'ai reconnu votre intention **{label}** (action apprise validée L2 ciblant `{target_cap}`). "
            "Souhaitez-vous que je l'exécute ?"
        )
        return {
            "ok": True,
            "content": resp_text,
            "response": resp_text,
            "source": "learned_intent_matched",
            "pending_action": learned_action.to_card_dict(),
        }

    # Route talk (Parole par défaut) : llm_router.dispatch
    result = await llm_router.dispatch(
        prompt,
        mode=mode,
        profile=body.profile,
        conversation_id=body.conversation_id,
        agent=agent,
        model=model,
    )
    out = ensure_dispatch_dict(result)

    # Enregistrement discret des misses d'intentions si la réponse est un fallback ou conversation standard
    try:
        from src.services.intent_forge import record_intent_miss
    except ImportError:
        try:
            from intent_forge import record_intent_miss  # type: ignore
        except ImportError:
            record_intent_miss = None  # type: ignore

    if record_intent_miss and not matched_learned:
        from chat_intent import is_greeting_chat
        if not is_greeting_chat(prompt) and len(prompt.strip()) > 5:
            record_intent_miss(prompt, conversation_id=cid)

    try:
        from src.services.team_actions import maybe_attach_session_l2_nudge

        attached = await maybe_attach_session_l2_nudge(
            out, conversation_id=body.conversation_id
        )
        if isinstance(attached, dict):
            return attached
    except Exception:
        pass
    return out


@router.post("/chat/pending-action/execute")
async def execute_pending_action_endpoint(body: dict[str, Any]):
    """Exécution directe 1-clic d'une PendingAction en attente."""
    cid = str(body.get("conversation_id") or "default").strip()
    try:
        from src.services.pending_actions import (
            clear_pending_action,
            execute_pending_action,
            get_pending_action,
        )
    except ImportError:
        try:
            from pending_actions import (  # type: ignore
                clear_pending_action,
                execute_pending_action,
                get_pending_action,
            )
        except ImportError:
            return {"ok": False, "error": "Module pending_actions indisponible"}
    pending = get_pending_action(cid)
    if not pending:
        return {"ok": False, "error": "Aucune action en attente pour cette conversation"}
    clear_pending_action(cid)
    return await execute_pending_action(pending)


@router.post("/ask", response_model=AskJSONEnvelope)
@router.post("/ask/", response_model=AskJSONEnvelope)
async def ask(body: AskRequest, llm_router: RouterIA = Depends(get_router_ia)):
    return AskJSONEnvelope(response=await _ask_payload(body, llm_router))


@router.post("/ask/stream")
@router.post("/ask/stream/")
async def ask_stream(body: AskRequest, llm_router: RouterIA = Depends(get_router_ia)):
    """SSE minimal (plan 1.2) — start immédiat, delta* du contenu, done avec la réponse complète."""

    async def _dispatch() -> dict:
        return await _ask_payload(body, llm_router)

    return StreamingResponse(
        stream_ask(_dispatch),
        media_type="text/event-stream",
        headers=_STREAM_HEADERS,
    )


@router.post("/brain", response_model=BrainJSONEnvelope)
async def brain_entry(
    body: BrainRequest,
    bc: BrainController = Depends(get_brain_controller),
):
    result = await bc.brain.handle(body.message)
    return BrainJSONEnvelope.model_validate(ensure_dispatch_dict(result))


@router.get("/world/stream")
@router.get("/world/stream/")
async def world_stream_route(since: int = 0, limit: int = 20):
    """Plan 3.1 — Proxy/cache du Live World Stream Lost Heaven (prime-hub :8787)."""
    try:
        from src.services.world_stream import fetch_world_stream
    except ImportError:
        try:
            from world_stream import fetch_world_stream  # type: ignore
        except ImportError:
            return {"ok": False, "error": "world_stream_unavailable", "events": []}
    data = fetch_world_stream(since=since, limit=limit)
    try:
        from src.services.world_notif_prefs import filter_events
    except ImportError:
        try:
            from world_notif_prefs import filter_events  # type: ignore
        except ImportError:
            filter_events = None  # type: ignore
    if filter_events and isinstance(data, dict) and isinstance(data.get("events"), list):
        data = {**data, "events": filter_events(data["events"])}
    return data


@router.get("/world/notif-prefs")
@router.get("/world/notif-prefs/")
async def world_notif_prefs_get():
    """B1 — préférences rapports monde (greeting / stream)."""
    try:
        from src.services.world_notif_prefs import load_prefs
    except ImportError:
        try:
            from world_notif_prefs import load_prefs  # type: ignore
        except ImportError:
            return {"ok": False, "error": "world_notif_prefs_unavailable"}
    return {"ok": True, "prefs": load_prefs()}


@router.post("/world/notif-prefs")
@router.post("/world/notif-prefs/")
async def world_notif_prefs_post(body: dict[str, Any]):
    """B1 — sync prefs client → serveur (short_social / world_stream)."""
    try:
        from src.services.world_notif_prefs import save_prefs
    except ImportError:
        try:
            from world_notif_prefs import save_prefs  # type: ignore
        except ImportError:
            return {"ok": False, "error": "world_notif_prefs_unavailable"}
    return {"ok": True, "prefs": save_prefs(body if isinstance(body, dict) else {})}


@router.get("/relation-memory")
@router.get("/relation-memory/")
async def relation_memory_route(player: str = "Teome", npc_id: str = ""):
    """Plan 3.2 — Proxy/cache de la mémoire relationnelle MMO (prime-hub :8787)."""
    try:
        from src.services.relation_memory import fetch_relation_memory
    except ImportError:
        try:
            from relation_memory import fetch_relation_memory  # type: ignore
        except ImportError:
            return {"ok": False, "error": "relation_memory_unavailable", "entries": []}
    return fetch_relation_memory(player=player, npc_id=npc_id)


@router.post("/relation-memory/append")
@router.post("/relation-memory/append/")
async def relation_memory_append_route(body: dict[str, Any]):
    """Plan 3.2 — Synchronisation bilatérale d'une note relationnelle vers prime-hub :8787."""
    try:
        from src.services.relation_memory import append_relation_memory
    except ImportError:
        try:
            from relation_memory import append_relation_memory  # type: ignore
        except ImportError:
            return {"ok": False, "error": "relation_memory_unavailable"}
    return append_relation_memory(
        player=str(body.get("player", "Teome")),
        npc_id=str(body.get("npc_id", "")),
        kind=str(body.get("kind", "chat")),
        note=str(body.get("note", "")),
        detail=body.get("detail") if isinstance(body.get("detail"), dict) else None,
    )


@router.post("/prompt/improve")
@router.post("/prompt/improve/")
async def improve_prompt_route(body: dict[str, Any]):
    """Améliore un prompt utilisateur en 1 clic (façon Kiro v4) via le LLM Turbo local (.10) ou fallback propre."""
    import os
    import httpx

    raw = str(body.get("prompt") or "").strip()
    if len(raw) < 4:
        return {"ok": False, "error": "Prompt trop court à améliorer.", "improved": raw}

    agent = str(body.get("agent") or "auto").strip()
    sys_msg = (
        "Tu es un expert en prompt engineering pour l'assistant local Gladys/Lia (LBG Studios). "
        "Réécris le prompt utilisateur en français pour qu'il soit plus clair, structuré, précis et directement actionnable "
        "(objectif, contraintes, format attendu). Ne réponds PAS à la demande : renvoie UNIQUEMENT le prompt amélioré, "
        "sans guillemets ni préambule, en 2 à 6 lignes max."
    )
    user_msg = f"Agent cible : {agent}\nPrompt brut à améliorer :\n{raw}"

    turbo_url = (os.getenv("LBG_OLLAMA_TURBO_URL") or "http://192.168.0.10:8085/v1").rstrip("/")
    turbo_model = (os.getenv("LBG_OLLAMA_TURBO_MODEL") or "huihui_ai/gemma-4-abliterated:E4b-qat").strip()
    fallback_url = (os.getenv("LBG_OLLAMA_LIGHT_URL") or "http://192.168.0.111:11434").rstrip("/")
    fallback_model = (os.getenv("LBG_OLLAMA_LIGHT_MODEL") or "huihui_ai/gemma-4-abliterated:E4b-qat").strip()

    for url, mdl, src_label in (
        (turbo_url, turbo_model, f"turbo:{turbo_model}"),
        (fallback_url, fallback_model, f"local:{fallback_model}"),
    ):
        is_oai = url.endswith("/v1") or ":8085" in url
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                if is_oai:
                    v1_url = url if url.endswith("/v1") else f"{url}/v1"
                    resp = await client.post(
                        f"{v1_url}/chat/completions",
                        json={
                            "model": mdl,
                            "messages": [
                                {"role": "system", "content": sys_msg},
                                {"role": "user", "content": user_msg},
                            ],
                            "stream": False,
                            "max_tokens": 300,
                            "temperature": 0.35,
                            "chat_template_kwargs": {"enable_thinking": False},
                        },
                    )
                else:
                    resp = await client.post(
                        f"{url}/api/chat",
                        json={
                            "model": mdl,
                            "messages": [
                                {"role": "system", "content": sys_msg},
                                {"role": "user", "content": user_msg},
                            ],
                            "stream": False,
                            "keep_alive": "5m",
                            "options": {"temperature": 0.35},
                        },
                    )
            if resp.status_code == 200:
                payload = resp.json()
                if is_oai:
                    choices = payload.get("choices") or []
                    improved = str(
                        (choices[0].get("message") or {}).get("content")
                        if choices and isinstance(choices[0], dict)
                        else ""
                    ).strip()
                else:
                    improved = str(payload.get("message", {}).get("content") or "").strip()
                improved = improved.strip('"\'` \n')
                if len(improved) >= 6:
                    return {"ok": True, "improved": improved, "source": src_label}
        except Exception:
            continue

    # Fallback déterministe local si aucun Ollama n'est joignable
    structured = (
        f"Objectif : {raw}\n"
        "Contraintes : réponse concise en français, étapes vérifiables, zéro supposition non vérifiée.\n"
        "Format attendu : plan court puis action concrète / commande prête à exécuter."
    )
    return {"ok": True, "improved": structured, "source": "heuristic_fallback"}


@router.get("/visio/health")
@router.get("/visio/health/")
async def visio_health_route():
    """Santé et candidats Ollama pour le Mode Visio Live (Palier 1)."""
    try:
        from src.services.visio_stream import resolve_visio_candidates
    except ImportError:
        from visio_stream import resolve_visio_candidates  # type: ignore

    candidates = resolve_visio_candidates()
    return {
        "ok": bool(candidates),
        "mode": "palier_1_local",
        "candidates": [
            {"host": host, "model": mdl, "turbo": turbo} for host, mdl, turbo in candidates
        ],
    }


@router.post("/visio/warmup")
@router.post("/visio/warmup/")
async def visio_warmup_route(body: dict[str, Any] | None = None):
    """Précharge le modèle Visio en VRAM (.10 Turbo) à l'ouverture de l'appel."""
    try:
        from src.services.visio_stream import warmup_visio_model
    except ImportError:
        from visio_stream import warmup_visio_model  # type: ignore

    model = str((body or {}).get("model") or "").strip() or None
    return await warmup_visio_model(model=model)


@router.post("/visio/stream")
@router.post("/visio/stream/")
async def visio_stream_route(body: dict[str, Any]):
    """Flux SSE temps réel (token + phrase TTS + vision webcam optionnelle) pour le Mode Visio Lia."""
    try:
        from src.services.visio_stream import stream_visio_turn
    except ImportError:
        from visio_stream import stream_visio_turn  # type: ignore

    prompt = str(body.get("prompt") or "").strip() or "Salut Lia."
    history = body.get("history") if isinstance(body.get("history"), list) else None
    image_b64 = body.get("image_b64") if isinstance(body.get("image_b64"), str) else None
    model = str(body.get("model") or "").strip() or None
    system_prompt = str(body.get("system_prompt") or "").strip() or None
    try:
        num_predict = int(body.get("num_predict") or 180)
    except (TypeError, ValueError):
        num_predict = 180

    return StreamingResponse(
        stream_visio_turn(
            prompt,
            history=history,
            image_b64=image_b64,
            model=model,
            system_prompt=system_prompt,
            num_predict=num_predict,
        ),
        media_type="text/event-stream",
        headers=_STREAM_HEADERS,
    )


_ANTIGRAVITY_BG_TASKS: set[asyncio.Task[Any]] = set()


def _spawn_bg_task(coro: Any) -> asyncio.Task[Any]:
    task = asyncio.create_task(coro)
    _ANTIGRAVITY_BG_TASKS.add(task)
    task.add_done_callback(_ANTIGRAVITY_BG_TASKS.discard)
    return task


def _import_antigravity_bridge():
    try:
        from src.services import antigravity_bridge as ab
    except ImportError:
        import antigravity_bridge as ab  # type: ignore
    return ab


@router.get("/antigravity/status")
@router.get("/antigravity/status/")
async def antigravity_status_route():
    """État live des sessions Antigravity suivies, relais récents et backends locaux."""
    ab = _import_antigravity_bridge()
    return await ab.get_bridge_status()


@router.post("/antigravity/events")
@router.post("/antigravity/events/")
async def antigravity_events_route(
    body: dict[str, Any],
    request: Request,
    x_gladys_token: str | None = Header(default=None, alias="X-Gladys-Token"),
    llm_router: RouterIA = Depends(get_router_ia),
):
    """Webhook de réception des événements Antigravity (SessionStart, PostToolUse, Stop)."""
    ab = _import_antigravity_bridge()
    client_host = request.client.host if request.client else None
    if not ab.verify_bridge_token(x_gladys_token, client_host=client_host):
        raise HTTPException(status_code=401, detail="Token X-Gladys-Token invalide.")

    res = ab.record_antigravity_event(body if isinstance(body, dict) else {})
    relay_scheduled = False
    if res.get("should_trigger_relay"):
        sess = res.get("session") or {}
        cid = str(res.get("conversation_id") or "default")
        task_text = str(
            (body or {}).get("task")
            or sess.get("last_user_input")
            or "Poursuivre la tâche en cours suite à saturation quota Antigravity."
        )
        dry_run = bool((body or {}).get("dry_run"))
        git_status = str((body or {}).get("git_status") or "")
        relay_cid = ab.build_relay_conversation_id(cid)
        relay_url = ab.build_interactive_relay_url(cid)

        async def _run_relay_bg() -> None:
            await ab.notify_desktop_best_effort(
                "Gladys prend le relais",
                f"Quota Antigravity saturé ({cid[:8]}) — bascule locale en cours.",
            )
            await ab.notify_slack_best_effort(
                "Quota Antigravity saturé",
                f"Session `{cid[:8]}` bloquée — Gladys prend le relais local sur : {task_text[:220]}\n"
                f"Fil interactif Compagnon : {relay_url}",
                level="warning",
            )
            relay_res = await ab.execute_local_relay(
                task=task_text,
                conversation_id=cid,
                trigger="antigravity_quota_hook",
                git_status=git_status,
                dry_run=dry_run,
            )
            try:
                from src.services.conversation_memory import persist_exchange

                summary_txt = str(
                    relay_res.get("summary")
                    or relay_res.get("error")
                    or "Relais local Gladys prêt."
                ).strip()
                interactive_content = (
                    f"**Relais local Gladys (quota Antigravity `{cid[:8]}`)**\n"
                    f"- **Statut :** `{relay_res.get('status', 'done')}` · **Modèle :** `{relay_res.get('model') or 'local'}`\n"
                    f"- **Handoff :** `docs/RELAY_HANDOFF.md`\n\n"
                    f"{summary_txt}\n\n"
                    f"Tu peux continuer directement ici : dis-moi quoi vérifier, éditer ou tester ensuite."
                )
                await persist_exchange(
                    llm_router,
                    conversation_id=relay_cid,
                    prompt=f"[Relais Antigravity {cid[:8]}] {task_text}",
                    result={
                        "content": interactive_content,
                        "source": "gladys_dev_agent",
                        "agent_action": "gladys_agent_execution",
                        "model": relay_res.get("model") or "local",
                        "provider": relay_res.get("provider") or "llama_server_local",
                    },
                )
            except Exception:
                pass

        _spawn_bg_task(_run_relay_bg())
        relay_scheduled = True

    return {**res, "relay_scheduled": relay_scheduled}


@router.post("/antigravity/relay")
@router.post("/antigravity/relay/")
async def antigravity_relay_route(
    body: dict[str, Any],
    request: Request,
    x_gladys_token: str | None = Header(default=None, alias="X-Gladys-Token"),
):
    """Déclenche manuellement un relais local Gladys (ou simulation dry_run)."""
    ab = _import_antigravity_bridge()
    client_host = request.client.host if request.client else None
    if not ab.verify_bridge_token(x_gladys_token, client_host=client_host):
        raise HTTPException(status_code=401, detail="Token X-Gladys-Token invalide.")

    payload = body if isinstance(body, dict) else {}
    task_text = str(payload.get("task") or "").strip()
    cid = str(payload.get("conversation_id") or "manual").strip()
    trigger = str(payload.get("trigger") or "manual_api").strip()
    transcript_excerpt = str(payload.get("transcript_excerpt") or "")
    git_status = str(payload.get("git_status") or "")
    create_branch = bool(payload.get("create_branch"))
    dry_run = bool(payload.get("dry_run"))
    async_mode = bool(payload.get("async_mode"))
    max_turns = max(1, min(int(payload.get("max_turns") or 6), 12))

    if async_mode:
        _spawn_bg_task(
            ab.execute_local_relay(
                task=task_text,
                conversation_id=cid,
                trigger=trigger,
                transcript_excerpt=transcript_excerpt,
                git_status=git_status,
                create_branch=create_branch,
                dry_run=dry_run,
                max_turns=max_turns,
            )
        )
        return {"ok": True, "accepted": True, "async_mode": True, "conversation_id": cid}

    return await ab.execute_local_relay(
        task=task_text,
        conversation_id=cid,
        trigger=trigger,
        transcript_excerpt=transcript_excerpt,
        git_status=git_status,
        create_branch=create_branch,
        dry_run=dry_run,
        max_turns=max_turns,
    )


@router.post("/antigravity/orchestrate")
@router.post("/antigravity/orchestrate/")
async def antigravity_orchestrate_route(
    body: dict[str, Any],
    request: Request,
    x_gladys_token: str | None = Header(default=None, alias="X-Gladys-Token"),
):
    """Pilote Antigravity CLI (`agy -p`) avec bascule automatique vers Gladys local si quota saturé."""
    ab = _import_antigravity_bridge()
    client_host = request.client.host if request.client else None
    if not ab.verify_bridge_token(x_gladys_token, client_host=client_host):
        raise HTTPException(status_code=401, detail="Token X-Gladys-Token invalide.")

    payload = body if isinstance(body, dict) else {}
    prompt = str(payload.get("prompt") or payload.get("task") or "").strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Champ 'prompt' requis.")

    return await ab.orchestrate_with_fallback(
        prompt=prompt,
        conversation_id=str(payload.get("conversation_id") or "").strip(),
        mode=str(payload.get("mode") or "accept-edits").strip(),
        model=str(payload.get("model") or "").strip(),
        timeout_s=int(payload.get("timeout_s") or 180),
        auto_fallback=payload.get("auto_fallback") is not False,
    )


def _import_webhook_spool():
    try:
        from src.services import webhook_spool as ws
    except ImportError:
        import webhook_spool as ws  # type: ignore
    return ws


@router.get("/webhooks/events")
@router.get("/webhooks/events/")
async def webhooks_events_route(
    limit: int = 30,
    source: str | None = None,
):
    """Liste les événements récents du spool webhooks 0-LLM (lecture seule LAN, secrets déjà masqués)."""
    ws = _import_webhook_spool()
    return {
        "ok": True,
        "events": ws.list_recent_events(limit=limit, source=source),
        "stats": ws.get_spool_stats(),
    }


@router.post("/webhooks/{source}")
@router.post("/webhooks/{source}/")
async def webhooks_ingest_route(
    source: str,
    body: dict[str, Any],
    request: Request,
    x_gladys_token: str | None = Header(default=None, alias="X-Gladys-Token"),
    x_webhook_token: str | None = Header(default=None, alias="X-Webhook-Token"),
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_gladys_hops: str | None = Header(default=None, alias="X-Gladys-Hops"),
):
    """Reçoit un webhook, le classe sans LLM et le persiste dans le spool borné."""
    ws = _import_webhook_spool()
    client_host = request.client.host if request.client else None
    token = x_webhook_token or x_gladys_token
    if not token and authorization:
        parts = authorization.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            token = parts[1].strip()
    if not ws.verify_webhook_token(token, client_host=client_host):
        raise HTTPException(status_code=401, detail="Token webhook invalide.")

    if not ws.is_valid_source(source):
        raise HTTPException(status_code=400, detail=f"Source webhook invalide: {source}")

    payload = body if isinstance(body, dict) else {}
    hops = 0
    if x_gladys_hops is not None and x_gladys_hops.strip():
        try:
            hops = int(x_gladys_hops.strip())
        except ValueError:
            hops = 0
    else:
        try:
            hops = int(payload.get("hops") or 0)
        except (TypeError, ValueError):
            hops = 0

    res = ws.ingest_webhook(
        source,
        payload,
        hops=hops,
        dry_run=bool(payload.get("dry_run")),
    )
    if not res.get("ok") and res.get("reason") == "max_hops_exceeded":
        raise HTTPException(
            status_code=429,
            detail=f"Boucle webhook bloquée (hops={res.get('hops')} >= {res.get('max_hops')}).",
        )
    return res


def _import_morning_briefing():
    try:
        from src.services import morning_briefing as mb
    except ImportError:
        import morning_briefing as mb  # type: ignore
    return mb


@router.get("/briefing/morning")
@router.get("/briefing/morning/")
async def morning_briefing_route(
    hours: int = 14,
    save_snapshot: bool = True,
):
    """Retourne le briefing matinal complet (infra .156 + vie MMO .246 + crons de nuit)."""
    mb = _import_morning_briefing()
    return await mb.build_morning_briefing(
        hours=max(1, min(int(hours), 72)),
        save_snapshot=bool(save_snapshot),
    )


@router.post("/briefing/morning/speak")
@router.post("/briefing/morning/speak/")
async def morning_briefing_speak_route(
    hours: int = 14,
    save_snapshot: bool = True,
    voice: str | None = None,
):
    """Construit et synthétise le briefing matinal parlé de Lia (Edge / Mimvox / fallback Piper)."""
    from fastapi import Response

    mb = _import_morning_briefing()
    try:
        audio, meta, briefing = await mb.synthesize_morning_briefing(
            hours=max(1, min(int(hours), 72)),
            save_snapshot=bool(save_snapshot),
            voice=voice,
        )
    except RuntimeError as exc:
        msg = str(exc)
        code = 503 if "disabled" in msg else 502
        raise HTTPException(status_code=code, detail=msg[:240]) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"briefing_tts:{exc}") from exc

    headers = {
        "Cache-Control": "no-store",
        "X-LBG-Briefing-Severity": str(briefing.get("severity") or "ok"),
        "X-LBG-Briefing-Chars": str(len(str(briefing.get("spoken_text") or ""))),
        "X-LBG-TTS-Provider": str(meta.get("provider") or ""),
        "X-LBG-TTS-Voice": str(meta.get("voice") or ""),
    }
    return Response(
        content=audio,
        media_type=meta.get("content_type") or "audio/mpeg",
        headers=headers,
    )





