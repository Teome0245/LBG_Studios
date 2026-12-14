"""Tests unitaires Lots 4 & 5 : anti-contention .110, win10_run_lbg_script, manage_claude_queue, Gladys LLM-First."""

from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

_OVERLAY_DIR = str(Path(__file__).resolve().parent.parent)
if _OVERLAY_DIR not in sys.path:
    sys.path.insert(0, _OVERLAY_DIR)

if "src.http_timeouts" not in sys.modules:
    _fake_src = sys.modules.setdefault("src", types.ModuleType("src"))
    _fake_timeouts = types.ModuleType("src.http_timeouts")
    _fake_timeouts.httpx_timeout = lambda read=30.0: read
    _fake_timeouts.httpx_timeout_stream = lambda read=30.0: read
    _fake_settings = types.ModuleType("src.settings")

    class _Settings:
        ollama_base_url = "http://192.168.0.111:11434"
        httpx_agent_capabilities_read_s = 5.0
        httpx_stream_read_timeout_s = 90.0

    _fake_settings.get_settings = lambda: _Settings()
    sys.modules["src.http_timeouts"] = _fake_timeouts
    sys.modules["src.settings"] = _fake_settings

import gladys_agent_loop as gal  # noqa: E402
import gladys_dev_tools as gdt  # noqa: E402
import local_llm_provider as llp  # noqa: E402


def test_is_slot_110_busy_detects_processing_and_errors() -> None:
    resp_busy = MagicMock(status_code=200)
    resp_busy.json.return_value = [{"id": 0, "is_processing": True}]
    with patch.object(llp.httpx, "get", return_value=resp_busy):
        assert llp.is_slot_110_busy() is True

    resp_idle = MagicMock(status_code=200)
    resp_idle.json.return_value = [{"id": 0, "is_processing": False}]
    with patch.object(llp.httpx, "get", return_value=resp_idle):
        assert llp.is_slot_110_busy() is False

    with patch.object(llp.httpx, "get", side_effect=OSError("refused")):
        assert llp.is_slot_110_busy() is False


def test_win10_run_lbg_script_allowlist_and_injection_guard() -> None:
    bad_path = asyncio.run(gdt.win10_run_lbg_script("../evil.ps1", dry_run=True))
    assert bad_path["ok"] is False
    assert bad_path["error"] == "invalid_script_name"

    bad_arg = asyncio.run(
        gdt.win10_run_lbg_script("windows_install_soup_and_qwen_image.ps1", args=["-DownloadModel; rm -rf /"], dry_run=True)
    )
    assert bad_arg["ok"] is False
    assert bad_arg["error"] == "unsafe_argument"

    ok_dry = asyncio.run(
        gdt.win10_run_lbg_script("windows_install_soup_and_qwen_image.ps1", args=["-DownloadModel"], dry_run=True)
    )
    assert ok_dry["ok"] is True
    assert ok_dry["win_path"].endswith("windows_install_soup_and_qwen_image.ps1")


def test_manage_claude_queue_list_and_add(tmp_path: Path) -> None:
    qfile = tmp_path / "queue.json"
    resp_idle = MagicMock(status_code=200)
    resp_idle.json.return_value = [{"id": 0, "is_processing": False}]
    with patch.object(gdt.httpx, "get", return_value=resp_idle):
        added = asyncio.run(
            gdt.manage_claude_queue(
                action="add",
                task_id="demo_task",
                title="Demo",
                prompt="Faire un test",
                queue_path=str(qfile),
            )
        )
        assert added["ok"] is True
        assert added["count"] == 1

        listed = asyncio.run(gdt.manage_claude_queue(action="list", queue_path=str(qfile)))
        assert listed["ok"] is True
        assert listed["slot_110_busy"] is False
        assert listed["tasks"][0]["id"] == "demo_task"

    resp_busy = MagicMock(status_code=200)
    resp_busy.json.return_value = [{"id": 0, "is_processing": True}]
    with patch.object(gdt.httpx, "get", return_value=resp_busy):
        blocked = asyncio.run(gdt.manage_claude_queue(action="run_next", backend="110", queue_path=str(qfile)))
        assert blocked["ok"] is False
        assert blocked["error"] == "slot_110_busy"


def test_gladys_llm_first_compact_tools_and_confirmation_gate(monkeypatch) -> None:
    monkeypatch.setenv("LBG_GLADYS_LLM_FIRST", "1")
    tools = gal.select_tools_for_prompt("Fais un point général sur le studio aujourd'hui")
    assert len(tools) <= 10
    assert "manage_claude_queue" in tools
    assert "win10_run_lbg_script" in tools
    assert "search_tools" in tools

    assert gal.requires_confirmation("manage_claude_queue", {"action": "list"}) is False
    assert gal.requires_confirmation("win10_run_lbg_script", {"script_name": "a.ps1", "dry_run": True}) is False
    assert gal.requires_confirmation("win10_run_lbg_script", {"script_name": "a.ps1", "dry_run": False}) is True
    assert gal.requires_confirmation("cli_anything_bridge", {"action": "install"}) is True
    assert "ZÉRO SIMULATION" in gal.GLADYS_DEV_SYSTEM_PROMPT
