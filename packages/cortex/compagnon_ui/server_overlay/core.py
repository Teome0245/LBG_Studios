"""
Routes racine historiquement inline dans `app/factory.py` : /history, /models, /ask, /brain.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from fastapi import APIRouter, Depends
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

    # Résolution de la route unique
    selected_route = "talk"
    if route_turn:
        selected_route = route_turn(
            prompt,
            agent=agent,
            has_pending=bool(active_pending),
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

    # Route dev_agent : Boucle agentique Gladys outillée locale (Qwen 30b sur .110:8085)
    if selected_route == "dev_agent":
        try:
            from src.services.gladys_agent_loop import run_gladys_dev_agent
        except ImportError:
            try:
                from gladys_agent_loop import run_gladys_dev_agent  # type: ignore
            except ImportError:
                run_gladys_dev_agent = None  # type: ignore

        if run_gladys_dev_agent:
            recent_turns = None
            try:
                from src.services.conversation_memory import load_conversation_for_ui
                stored_conv = await load_conversation_for_ui(llm_router, cid)
                recent_turns = stored_conv.get("turns", []) if isinstance(stored_conv, dict) else []
            except Exception:
                pass

            return await run_gladys_dev_agent(
                prompt,
                conversation_id=cid,
                recent_turns=recent_turns,
            )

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

    turbo_url = (os.getenv("LBG_OLLAMA_TURBO_URL") or "http://192.168.0.10:11434").rstrip("/")
    turbo_model = (os.getenv("LBG_OLLAMA_TURBO_MODEL") or "huihui_ai/gemma-4-abliterated:E4b-qat").strip()
    fallback_url = (os.getenv("LBG_OLLAMA_LIGHT_URL") or "http://192.168.0.111:11434").rstrip("/")
    fallback_model = (os.getenv("LBG_OLLAMA_LIGHT_MODEL") or "huihui_ai/gemma-4-abliterated:E4b-qat").strip()

    for url, mdl, src_label in (
        (turbo_url, turbo_model, f"turbo:{turbo_model}"),
        (fallback_url, fallback_model, f"local:{fallback_model}"),
    ):
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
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
                improved = str(resp.json().get("message", {}).get("content") or "").strip()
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



