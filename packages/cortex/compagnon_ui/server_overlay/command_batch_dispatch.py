"""Dispatch multi-lignes : collage de commandes explicites (team:, diagnostic, LAN).

Durcissement anti-explosion : seuls 2 à 6 ordres explicites structurés déclenchent
un batch. Un texte multi-lignes libre ou un transcript collé n'est JAMAIS découpé.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

try:
    from src.services.multi_block_dispatch import (
        _run_lan_block,
        _run_team_block,
        classify_block,
    )
    from src.services.tool_loop import run_tool_loop, wants_tool_loop
    from src.services.zero_caps_wiring import format_zero_caps_wiring_report, wants_zero_caps_query
    from src.settings import get_settings
except ImportError:
    from multi_block_dispatch import (  # type: ignore
        _run_lan_block,
        _run_team_block,
        classify_block,
    )
    from tool_loop import run_tool_loop, wants_tool_loop  # type: ignore

    format_zero_caps_wiring_report = None  # type: ignore
    get_settings = None  # type: ignore

    def wants_zero_caps_query(_t: str) -> bool:  # type: ignore
        return False


logger = logging.getLogger("lbg.router.command_batch")

_SKIP_LINE_RE = re.compile(
    r"(?i)^(?:suite\s*—|local|prod|user|agent|tool_loop|llm)\s*$|"
    r"^(?:lan|prod)\s*\w[\w\s]*—\s*$"
)

_FOLLOWUP_LINE_RE = re.compile(r"^[-*•]\s+")

_EXPLICIT_COMMAND_KINDS = frozenset({"team", "tools", "zero_caps", "lan"})
_MAX_BATCH_CHARS = 1500
_MAX_BATCH_LINES = 6


def normalize_command_line(raw: str) -> str:
    """Nettoie les lignes recollées depuis le follow-up (puces, backticks)."""
    line = (raw or "").strip()
    line = _FOLLOWUP_LINE_RE.sub("", line)
    line = line.strip().strip("`").strip()
    return line


def split_command_lines(prompt: str) -> list[str]:
    lines: list[str] = []
    for raw in (prompt or "").splitlines():
        line = normalize_command_line(raw)
        if not line or _SKIP_LINE_RE.match(line):
            continue
        lines.append(line)
    return lines


def classify_command_line(line: str) -> str:
    line = normalize_command_line(line)
    if _SKIP_LINE_RE.match(line):
        return "skip"
    if re.match(r"(?i)^(team|mission|campus)\s*:", line):
        return "team"
    if wants_tool_loop(line):
        return "tools"
    if wants_zero_caps_query(line):
        return "zero_caps"
    low = line.lower()
    if re.search(
        r"(?i)\b(status|état|etat)\b.{0,40}\b(orchestrateur|campus|systemd|ops|team)\b",
        low,
    ) or re.search(r"(?i)\b(jobs systemd|agents ops)\b", low):
        return "tools"
    if classify_block(line) == "lan":
        return "lan"
    return "chat"


def is_command_batch(prompt: str) -> bool:
    """True uniquement sur un petit collage (2..6 lignes, ≤1500 car) de vraies commandes explicites."""
    raw = (prompt or "").strip()
    if not raw or len(raw) > _MAX_BATCH_CHARS:
        return False

    lines = split_command_lines(raw)
    if not (2 <= len(lines) <= _MAX_BATCH_LINES):
        return False

    explicit_cmds = 0
    chat_lines = 0
    for line in lines:
        kind = classify_command_line(line)
        if kind in _EXPLICIT_COMMAND_KINDS:
            explicit_cmds += 1
        elif kind == "chat":
            chat_lines += 1

    return explicit_cmds >= 2 and chat_lines <= 1


async def run_command_batch_dispatch(
    router: Any,
    *,
    prompt: str,
    mode: str,
    profile: str,
    conversation_id: str,
    memory: dict,
    short_ctx: list,
) -> dict[str, Any] | None:
    if not is_command_batch(prompt):
        return None

    lines = split_command_lines(prompt)
    settings = get_settings()
    parts: list[str] = []
    kinds: list[str] = []
    total_latency = 0.0
    providers: list[str] = []

    for i, line in enumerate(lines, start=1):
        kind = classify_command_line(line)
        if kind == "skip":
            continue
        kinds.append(kind)

        if kind == "team":
            out = await _run_team_block(line, conversation_id=conversation_id)
            providers.append("cortex_team")
            content = out.get("content") or ""
            total_latency += float(out.get("latency") or 0.0)
        elif kind == "tools":
            t0 = time.monotonic()
            payload = await run_tool_loop(
                prompt=line,
                settings=settings,
                conversation_id=conversation_id,
            )
            content = str(payload.get("content") or "")
            total_latency += float(payload.get("latency") or (time.monotonic() - t0))
            providers.append("tool_loop")
        elif kind == "zero_caps":
            t0 = time.monotonic()
            content = await format_zero_caps_wiring_report(router)
            total_latency += time.monotonic() - t0
            providers.append("agent_wiring")
        elif kind == "lan":
            out = await _run_lan_block()
            content = out.get("content") or ""
            total_latency += float(out.get("latency") or 0.0)
            providers.append("local_grounding")
        else:
            from src.services.multi_block_dispatch import _run_chat_block

            out = await _run_chat_block(
                router,
                line,
                mode=mode,
                profile=profile,
                conversation_id=conversation_id,
                memory=memory,
                short_ctx=short_ctx,
            )
            content = out.get("content") or ""
            total_latency += float(out.get("latency") or 0.0)
            raw = out.get("raw") if isinstance(out.get("raw"), dict) else {}
            providers.append(str((raw or {}).get("provider") or "llm"))

        parts.append(f"**Ligne {i}** (`{kind}`)\n{content}".strip())

    if len(parts) < 2:
        return None

    merged = "\n\n".join(parts)
    result = router.normalize_llm(
        merged,
        "command_batch",
        "+".join(sorted(set(providers))),
        latency=total_latency,
    )
    if isinstance(result, dict):
        result["source"] = "multi_block"
        result["multi_block"] = {
            "count": len(parts),
            "kinds": kinds,
            "intro": "command_batch",
        }
    return result
