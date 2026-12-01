"""Gladys Dev Worker — Micro-service HTTP exécutant les outils dev sur le poste hôte (.143).

Permet au backend Compagnon (.100, dans son conteneur Docker) de déléguer les outils
de code (`read_file`, `write_file`, `edit_file`, `list_dir`, `grep_search`, `run_command`)
directement sur le vrai checkout Git `/home/lbg/projects/LBG_Studios` de `.143`,
avec accès au vrai `.venv`, `pytest`, `ruff` et Git.

Usage :
  LBG_WORKSPACE_ROOT=/home/lbg/projects/LBG_Studios \
  LBG_GLADYS_DEV_TOKEN=<secret> \
  packages/cortex/.venv/bin/uvicorn gladys_dev_worker:app --host 0.0.0.0 --port 8095
"""

from __future__ import annotations

import hmac
import logging
import os
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import gladys_dev_tools as gdt  # noqa: E402

logger = logging.getLogger("lbg.gladys.dev_worker")

app = FastAPI(title="Gladys Dev Worker (.143)", version="1.0.0")


class ToolExecRequest(BaseModel):
    tool: str = Field(..., min_length=1, max_length=64)
    arguments: dict[str, Any] | str = Field(default_factory=dict)


def _verify_token(x_gladys_token: str | None) -> None:
    expected = (os.getenv("LBG_GLADYS_DEV_TOKEN") or "").strip()
    allow_no_auth = (os.getenv("LBG_GLADYS_DEV_ALLOW_NO_AUTH") or "").strip() == "1"
    if not expected:
        if allow_no_auth:
            return
        raise HTTPException(
            status_code=503,
            detail="Worker non configuré : LBG_GLADYS_DEV_TOKEN absent.",
        )
    provided = (x_gladys_token or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Token X-Gladys-Token invalide.")


@app.get("/health")
async def health() -> dict[str, Any]:
    ws = gdt.get_workspace()
    return {
        "ok": True,
        "service": "gladys_dev_worker",
        "workspace": str(ws),
        "workspace_is_git": (ws / ".git").exists(),
        "read_max_lines": gdt.DEFAULT_READ_MAX_LINES,
        "auth_configured": bool((os.getenv("LBG_GLADYS_DEV_TOKEN") or "").strip()),
    }


@app.post("/tool")
async def run_tool(
    body: ToolExecRequest,
    x_gladys_token: str | None = Header(default=None, alias="X-Gladys-Token"),
) -> dict[str, Any]:
    _verify_token(x_gladys_token)
    logger.info("Worker exec tool=%s workspace=%s", body.tool, gdt.get_workspace())
    return await gdt.execute_tool_call_local(body.tool, body.arguments)
