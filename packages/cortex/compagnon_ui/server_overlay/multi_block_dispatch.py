"""Dispatch multi-blocs : un message court numéroté (1) 2) 3)) peut mélanger
chat LLM, ``team:`` et questions LAN — chaque bloc est routé séparément.

Durcissement anti-explosion : un collage de conversation / log / document
structuré avec des puces ou numéros n'est JAMAIS découpé en N appels LLM.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

try:
    from src.services.lan_llm_grounding import (
        format_direct_lan_answer,
        load_lan_llm_audit,
        wants_factual_lan_answer,
        wants_lan_llm_context,
    )
    from src.services.team_proxy import call_cortex_pilot_route
    from src.services.team_routing import strip_team_prefix
    from src.settings import get_settings
except ImportError:
    from team_routing import strip_team_prefix  # type: ignore

    format_direct_lan_answer = None  # type: ignore
    load_lan_llm_audit = None  # type: ignore
    call_cortex_pilot_route = None  # type: ignore
    get_settings = None  # type: ignore

    def wants_factual_lan_answer(_t: str) -> bool:  # type: ignore
        return False

    def wants_lan_llm_context(_t: str) -> bool:  # type: ignore
        return False


logger = logging.getLogger("lbg.router.multi_block")

# Blocs numérotés : "1)", "1.", "1:", "1 -"
_NUMBERED_BLOCK_RE = re.compile(
    r"(?:^|\n)\s*(\d+)\s*[\)\.\:\-]\s+",
    re.MULTILINE,
)

_MAX_MULTI_BLOCK_CHARS = 1800
_MAX_MULTI_BLOCK_LINES = 16
_MAX_MULTI_BLOCK_COUNT = 6
_MAX_CHAT_BLOCK_AVG_CHARS = 220
_MAX_INTRO_CHARS = 200


def split_numbered_blocks(prompt: str) -> tuple[str, list[dict[str, str]]]:
    """Retourne (intro, [{n, text}, ...]). Si < 2 blocs, intro = prompt entier et blocks = []."""
    text = (prompt or "").strip()
    matches = list(_NUMBERED_BLOCK_RE.finditer(text))
    if len(matches) < 2:
        return text, []

    intro = text[: matches[0].start()].strip()
    blocks: list[dict[str, str]] = []
    for i, m in enumerate(matches):
        num = m.group(1)
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if body:
            blocks.append({"n": num, "text": body})
    return intro, blocks


def classify_block(text: str) -> str:
    """``team`` | ``lan`` | ``chat``."""
    stripped, forced = strip_team_prefix(text)
    if forced and stripped:
        return "team"
    if re.match(r"(?i)^\s*(?:team|mission|campus)\s*:", text or ""):
        return "team"
    if wants_factual_lan_answer(text) or (
        wants_lan_llm_context(text)
        and re.search(r"(?i)(quels?|attendus?|install|mod[eè]les?|providers?)", text or "")
    ):
        return "lan"
    return "chat"


def is_numbered_multi_block(prompt: str) -> bool:
    """True uniquement sur une courte liste d'ordres numérotés (2..6 blocs), jamais sur un transcript collé."""
    text = (prompt or "").strip()
    if not text or len(text) > _MAX_MULTI_BLOCK_CHARS:
        return False
    if len(text.splitlines()) > _MAX_MULTI_BLOCK_LINES:
        return False

    matches = list(_NUMBERED_BLOCK_RE.finditer(text))
    if not (2 <= len(matches) <= _MAX_MULTI_BLOCK_COUNT):
        return False

    intro, blocks = split_numbered_blocks(text)
    if len(blocks) < 2 or len(intro) > _MAX_INTRO_CHARS:
        return False

    kinds = [classify_block(b["text"]) for b in blocks]
    has_structured_cmd = any(k in ("team", "lan") for k in kinds)
    if has_structured_cmd:
        return True

    if intro and len(intro.splitlines()) > 1:
        return False
    avg_len = sum(len(b["text"]) for b in blocks) / len(blocks)
    return avg_len <= 120


def _content_of(result: Any) -> str:
    if not isinstance(result, dict):
        return str(result)
    return str(result.get("content") or result.get("response") or result.get("message") or "")


async def _run_team_block(text: str, *, conversation_id: str) -> dict[str, Any]:
    payload_text, _ = strip_team_prefix(text)
    if not payload_text:
        payload_text = text
    if not re.match(r"(?i)^\s*(?:team|mission|campus)\s*:", payload_text):
        route_prompt = f"team: {payload_text}"
    else:
        route_prompt = payload_text
    t0 = time.monotonic()
    try:
        team_payload = await call_cortex_pilot_route(
            prompt=route_prompt,
            conversation_id=conversation_id,
        )
        latency = float(team_payload.get("latency") or (time.monotonic() - t0))
        content = _content_of(team_payload)
        return {
            "kind": "team",
            "content": content,
            "latency": latency,
            "raw": team_payload,
        }
    except Exception as e:
        logger.warning("multi-block team failed: %s", e, exc_info=True)
        return {
            "kind": "team",
            "content": f"Team Cortex indisponible : {type(e).__name__}: {e}",
            "latency": time.monotonic() - t0,
            "raw": None,
        }


async def _run_lan_block() -> dict[str, Any]:
    settings = get_settings()
    t0 = time.monotonic()
    try:
        audit = await load_lan_llm_audit(settings=settings)
        return {
            "kind": "lan",
            "content": format_direct_lan_answer(audit),
            "latency": time.monotonic() - t0,
            "raw": audit,
        }
    except Exception as e:
        return {
            "kind": "lan",
            "content": f"Audit LAN indisponible : {type(e).__name__}: {e}",
            "latency": time.monotonic() - t0,
            "raw": None,
        }


async def _run_chat_block(
    router: Any,
    text: str,
    *,
    mode: str,
    profile: str,
    conversation_id: str,
    memory: dict,
    short_ctx: list,
) -> dict[str, Any]:
    from src.services.llm_chat_phase import run_llm_chat_phase

    t0 = time.monotonic()
    result = await run_llm_chat_phase(
        router,
        prompt=text,
        profile=profile,
        mode=mode,
        task=None,
        model=None,
        agent=None,
        conversation_id=conversation_id,
        memory=memory,
        short_ctx=short_ctx,
        _auto_retry=False,
    )
    return {
        "kind": "chat",
        "content": _content_of(result),
        "latency": float(result.get("latency") or (time.monotonic() - t0))
        if isinstance(result, dict)
        else (time.monotonic() - t0),
        "raw": result,
    }


async def run_multi_block_dispatch(
    router: Any,
    *,
    prompt: str,
    mode: str,
    profile: str,
    conversation_id: str,
    memory: dict,
    short_ctx: list,
) -> dict[str, Any] | None:
    """Si le prompt est multi-blocs numérotés courts, exécute chaque bloc et fusionne."""
    if not is_numbered_multi_block(prompt):
        return None

    intro, blocks = split_numbered_blocks(prompt)
    if len(blocks) < 2:
        return None

    parts: list[str] = []
    kinds: list[str] = []
    total_latency = 0.0
    providers: list[str] = []

    for block in blocks:
        n = block["n"]
        text = block["text"]
        kind = classify_block(text)
        kinds.append(kind)

        if kind == "team":
            out = await _run_team_block(text, conversation_id=conversation_id)
            providers.append("cortex_team")
        elif kind == "lan":
            out = await _run_lan_block()
            providers.append("local_grounding")
        else:
            out = await _run_chat_block(
                router,
                text,
                mode=mode,
                profile=profile,
                conversation_id=conversation_id,
                memory=memory,
                short_ctx=short_ctx,
            )
            raw = out.get("raw") if isinstance(out.get("raw"), dict) else {}
            providers.append(str((raw or {}).get("provider") or "llm"))

        total_latency += float(out.get("latency") or 0.0)
        parts.append(f"**{n})** ({kind})\n{out.get('content') or ''}".strip())

    merged = "\n\n".join(parts)
    result = router.normalize_llm(
        merged,
        "multi_block",
        "+".join(sorted(set(providers))),
        latency=total_latency,
    )
    if isinstance(result, dict):
        result["source"] = "multi_block"
        result["multi_block"] = {
            "count": len(blocks),
            "kinds": kinds,
            "intro": intro[:200] if intro else "",
        }
    return result
