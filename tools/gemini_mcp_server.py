#!/usr/bin/env python3
"""Serveur MCP stdio `gemini-lbg` exposant les capacités lecture seule de Gemini à Claude Code.

Ne jamais écrire sur `stdout` hors protocole JSON-RPC MCP : tout logging part sur `stderr`.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

logging.basicConfig(level=logging.WARNING, stream=sys.stderr)

from mcp.server.fastmcp import FastMCP  # noqa: E402

import gemini_bridge  # noqa: E402

mcp = FastMCP("gemini-lbg")


def _dump(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)


@mcp.tool()
async def gemini_status() -> str:
    """Retourne l'état des backends Gemini (API, CLI, fallback Antigravity, yt-dlp)."""
    return _dump(await gemini_bridge.gemini_status())


@mcp.tool()
async def gemini_ask(
    prompt: str,
    model: str = "",
    grounding: bool = False,
    files: list[str] | None = None,
    backend: str = "auto",
) -> str:
    """Interroge Gemini en lecture seule (recherche Google si grounding=True, fichiers du workspace)."""
    res = await gemini_bridge.gemini_ask(
        prompt,
        model=model,
        grounding=grounding,
        files=files,
        backend=backend,
    )
    return _dump(res)


@mcp.tool()
async def gemini_analyze_youtube(
    url: str,
    question: str = "",
    model: str = "",
    backend: str = "auto",
) -> str:
    """Analyse une vidéo ou un Short YouTube (API multimodale native ou fallback yt-dlp + transcription)."""
    res = await gemini_bridge.gemini_analyze_youtube(
        url,
        question=question,
        model=model,
        backend=backend,
    )
    return _dump(res)


@mcp.tool()
async def gemini_second_opinion(
    topic: str,
    context: str = "",
    files: list[str] | None = None,
    model: str = "",
    backend: str = "auto",
) -> str:
    """Demande un second avis technique critique en lecture seule (risques, alternatives, verdict)."""
    res = await gemini_bridge.gemini_second_opinion(
        topic,
        context=context,
        files=files,
        model=model,
        backend=backend,
    )
    return _dump(res)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
