"""Tests unitaires pour le câblage de l'outil Gladys `skill_distill`."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

OVERLAY = Path(__file__).resolve().parent.parent
if str(OVERLAY) not in sys.path:
    sys.path.insert(0, str(OVERLAY))

import gladys_agent_loop as gal  # noqa: E402
import gladys_dev_tools as gdt  # noqa: E402
import route_turn as rt  # noqa: E402


def test_skill_distill_registered_and_schema() -> None:
    assert "skill_distill" in gdt.TOOL_DISPATCH
    names = [s["function"]["name"] for s in gdt.OPENAI_TOOLS_SCHEMA]
    assert "skill_distill" in names
    assert "skill_distill" in gal.TOOL_GROUPS


def test_skill_distill_hitl_gating() -> None:
    assert gal.requires_confirmation("skill_distill", {"action": "status"}) is False
    assert gal.requires_confirmation("skill_distill", {"action": "list"}) is False
    assert gal.requires_confirmation("skill_distill", {"action": "show", "slug": "x"}) is False
    assert gal.requires_confirmation("skill_distill", {"action": "draft", "slug": "x"}) is False
    assert gal.requires_confirmation("skill_distill", {"action": "trial", "slug": "x", "dry_run": True}) is False
    assert gal.requires_confirmation("skill_distill", {"action": "trial", "slug": "x", "dry_run": False}) is True
    assert gal.requires_confirmation("skill_distill", {"action": "promote", "slug": "x"}) is True


def test_skill_distill_routing_and_selection() -> None:
    r = rt.route_turn("Utilise skill_distill pour distiller cette tâche vers qwen4")
    assert r == "dev_agent"
    selected = gal.select_tools_for_prompt("Peux-tu distiller ce skill pour qwen3_110 ?")
    assert "skill_distill" in selected


def test_skill_distill_exec_list() -> None:
    res = asyncio.run(gdt.skill_distill(action="list"))
    assert res["ok"] is True
    slugs = [s["slug"] for s in res["skills"]]
    assert "ruff-pytest-preflight" in slugs
