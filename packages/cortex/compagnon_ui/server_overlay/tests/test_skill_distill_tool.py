"""Tests unitaires pour le câblage de l'outil Gladys `skill_distill`."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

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
    assert gal.requires_confirmation("skill_distill", {"action": "match", "query": "ruff"}) is False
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


def test_skill_distill_match_action() -> None:
    res = asyncio.run(gdt.skill_distill(action="match", query="ruff pytest preflight", include_verified=True))
    assert res["ok"] is True
    assert "matches" in res


def test_gladys_loop_injects_accepted_distilled_skills() -> None:
    fake_match = {
        "ok": True,
        "count": 1,
        "matches": [
            {
                "slug": "ruff-pytest-preflight",
                "version": 2,
                "excerpt": "## Étapes exactes\n1. Lancer ruff check puis pytest par package.",
            }
        ],
    }
    captured_payloads: list[dict[str, Any]] = []

    class _FakeResp:
        status_code = 200
        text = ""

        def json(self) -> dict[str, Any]:
            return {
                "choices": [
                    {"message": {"role": "assistant", "content": "Preflight prêt.", "tool_calls": []}}
                ]
            }

    class _FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> _FakeClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, url: str, json: dict[str, Any], headers: Any = None) -> _FakeResp:
            captured_payloads.append(json)
            return _FakeResp()

    mock_match = AsyncMock(return_value=fake_match)
    with (
        patch.object(gal, "get_active_workspace_label", new=AsyncMock(return_value="/tmp/ws")),
        patch.object(gal, "_resolve_gladys_turbo", new=AsyncMock(return_value=None)),
        patch.object(gal, "_is_heavy_slot_busy", new=AsyncMock(return_value=False)),
        patch.object(gal, "match_distilled_skills", new=mock_match),
        patch.object(gal.httpx, "AsyncClient", _FakeClient),
    ):
        out = asyncio.run(gal.run_gladys_dev_agent("Lance le preflight ruff et pytest"))

    assert out["ok"] is True
    assert out["applied_skills"] == ["ruff-pytest-preflight"]
    sys_msg = captured_payloads[0]["messages"][0]["content"]
    assert "Playbooks distillés applicables" in sys_msg
    assert "ruff-pytest-preflight" in sys_msg
    assert any(step.get("label") == "Playbooks distillés injectés" for step in out["timeline"])

    # system_prompt_override désactive l'injection automatique
    mock_match.reset_mock()
    captured_payloads.clear()
    with (
        patch.object(gal, "get_active_workspace_label", new=AsyncMock(return_value="/tmp/ws")),
        patch.object(gal, "_resolve_gladys_turbo", new=AsyncMock(return_value=None)),
        patch.object(gal, "_is_heavy_slot_busy", new=AsyncMock(return_value=False)),
        patch.object(gal, "match_distilled_skills", new=mock_match),
        patch.object(gal.httpx, "AsyncClient", _FakeClient),
    ):
        out_ovr = asyncio.run(
            gal.run_gladys_dev_agent("Ping", system_prompt_override="Prompt custom strict")
        )
    mock_match.assert_not_awaited()
    assert out_ovr["applied_skills"] == []


def test_local_coder_run_prepends_accepted_skill(tmp_path: Path) -> None:
    fake_distiller = MagicMock()
    fake_distiller.match_skills.return_value = {
        "ok": True,
        "count": 1,
        "matches": [
            {
                "slug": "antigravity-diagnostic-root-cause",
                "version": 1,
                "excerpt": "## Étapes exactes\n1. Lire overlay.map avant tout.",
            }
        ],
    }

    fake_claude = tmp_path / "claude"
    fake_claude.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_claude.chmod(0o755)

    captured_cmd: list[str] = []

    class _FakeProc:
        returncode = 0

        async def communicate(self) -> tuple[bytes, bytes]:
            return json.dumps({"is_error": False, "result": "OK"}).encode("utf-8"), b""

    async def _fake_exec(*cmd: str, **kwargs: Any) -> _FakeProc:
        captured_cmd.extend(cmd)
        return _FakeProc()

    with (
        patch.object(gdt, "_load_skill_distiller", return_value=fake_distiller),
        patch.object(gdt, "_check_llama_110_slot_busy", return_value=False),
        patch.object(gdt.asyncio, "create_subprocess_exec", side_effect=_fake_exec),
        patch.dict(
            "os.environ",
            {
                "LBG_CLAUDE_BIN": str(fake_claude),
                "LBG_LOCAL_CODER_LOCK_FILE": str(tmp_path / "test.lock"),
            },
        ),
    ):
        res = asyncio.run(gdt.local_coder_run("Diagnostique la cause racine du crash"))

    assert res["ok"] is True
    assert res["applied_skills"] == ["antigravity-diagnostic-root-cause"]
    assert "Playbook LBG distillé à suivre strictement (antigravity-diagnostic-root-cause v1)" in captured_cmd[-1]
    assert "Lire overlay.map avant tout." in captured_cmd[-1]
