"""Tests O1 : compaction précoce 55-60 % (gladys_agent_loop), Tech Lead lecture seule (claude_queue_runner) et kit Strata."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_OVERLAY_DIR = REPO_ROOT / "packages" / "cortex" / "compagnon_ui" / "server_overlay"
TOOLS_DIR = REPO_ROOT / "tools"

for p in (str(SERVER_OVERLAY_DIR), str(TOOLS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import claude_queue_runner as cqr  # noqa: E402
import gladys_agent_loop as gal  # noqa: E402


def test_compute_compact_budget_chars_58_percent_and_backcompat() -> None:
    assert gal.compute_compact_budget_chars(max_total_chars=12345) == 12345
    assert gal.compute_compact_budget_chars(max_total_chars=100) == 500

    # 16384 tokens * 4 chars * 0.58 - 4000 tools_chars = 34010 < DEFAULT_MAX_LOOP_CHARS (36000)
    budget = gal.compute_compact_budget_chars(context_tokens=16384, compact_ratio=0.58, tools_chars=4000)
    assert budget == int(16384 * 4 * 0.58) - 4000


def test_compact_messages_triggers_early_and_preserves_prefix_and_tail() -> None:
    huge_old_tool = "A" * 20000
    huge_recent_tool = "B" * 2000
    messages = [
        {"role": "system", "content": "SYSTEM_PROMPT_FIXE"},
        {"role": "user", "content": "Premier prompt utilisateur"},
        {"role": "assistant", "content": "Premier appel outil"},
        {"role": "tool", "content": huge_old_tool},
        {"role": "assistant", "content": "Dernier appel outil"},
        {"role": "tool", "content": huge_recent_tool},
    ]

    compacted = gal.compact_messages_if_needed(
        messages,
        context_tokens=8192,
        compact_ratio=0.55,
        tools_chars=2000,
    )
    assert compacted[0]["content"] == "SYSTEM_PROMPT_FIXE"
    assert compacted[1]["content"] == "Premier prompt utilisateur"
    assert len(compacted[3]["content"]) < len(huge_old_tool)
    assert compacted[5]["content"] == huge_recent_tool


def test_tech_lead_cmd_is_strictly_read_only() -> None:
    cmd = cqr.build_tech_lead_review_cmd("Relis ce diff", backend="110")
    assert "--permission-mode" in cmd
    assert cmd[cmd.index("--permission-mode") + 1] == "plan"
    assert "--allowedTools" in cmd
    tools_arg = cmd[cmd.index("--allowedTools") + 1]
    assert tools_arg == "Read,Glob,Grep"
    for forbidden in ("Edit", "Write", "Bash"):
        assert forbidden not in tools_arg


def test_parse_tech_lead_verdict_cases() -> None:
    ok_json = json.dumps({"result": "Analyse ok\nVERDICT: VALIDE\n- Rien à signaler"})
    r_ok = cqr.parse_tech_lead_verdict(ok_json)
    assert r_ok["verdict"] == "valide"
    assert r_ok["passed"] is True

    ko_json = json.dumps({"result": "Bug null pointer\nVERDICT: A_REFAIRE\n- Fixer x"})
    r_ko = cqr.parse_tech_lead_verdict(ko_json)
    assert r_ko["verdict"] == "a_refaire"
    assert r_ko["passed"] is False

    ambiguous = cqr.parse_tech_lead_verdict("Réponse sans verdict explicite")
    assert ambiguous["verdict"] == "inconnu"
    assert ambiguous["passed"] is False


def test_run_task_with_tech_lead_review_pass_and_reject(tmp_path: Path) -> None:
    queue_path = tmp_path / "queue.json"
    mesures_path = tmp_path / "mesures.jsonl"
    task = {
        "id": "t_review_1",
        "title": "Test Tech Lead",
        "prompt": "Faire un petit fix",
        "verify_cmd": "true",
        "review_pass": True,
        "status": "pending",
    }
    qdata = {"tasks": [dict(task)]}
    queue_path.write_text(json.dumps(qdata), encoding="utf-8")

    dev_out = json.dumps({"num_turns": 2, "usage": {"input_tokens": 100, "output_tokens": 40}})
    review_ok_out = json.dumps({"result": "Diff propre\nVERDICT: VALIDE\n- OK"})
    review_ko_out = json.dumps({"result": "Risque null\nVERDICT: A_REFAIRE\n- Corriger"})

    def fake_run_ok(cmd, **_kwargs):
        if cmd[:2] == ["git", "diff"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="1 file changed", stderr="")
        if "--permission-mode" in cmd and cmd[cmd.index("--permission-mode") + 1] == "plan":
            return subprocess.CompletedProcess(cmd, 0, stdout=review_ok_out, stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout=dev_out, stderr="")

    with patch.object(cqr.subprocess, "run", side_effect=fake_run_ok), patch.object(cqr, "emit_webhook"):
        ok = cqr.run_task(task, qdata, queue_path, mesures_path=mesures_path)
    assert ok is True
    saved = cqr.load_queue(queue_path)["tasks"][0]
    assert saved["status"] == "done"
    assert saved["fin"] == "ok"
    assert saved["review_verdict"] == "valide"

    # Second run : rejet par Tech Lead
    task2 = {**task, "id": "t_review_2"}
    qdata2 = {"tasks": [dict(task2)]}
    queue_path.write_text(json.dumps(qdata2), encoding="utf-8")

    def fake_run_ko(cmd, **_kwargs):
        if cmd[:2] == ["git", "diff"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="1 file changed", stderr="")
        if "--permission-mode" in cmd and cmd[cmd.index("--permission-mode") + 1] == "plan":
            return subprocess.CompletedProcess(cmd, 0, stdout=review_ko_out, stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout=dev_out, stderr="")

    with patch.object(cqr.subprocess, "run", side_effect=fake_run_ko), patch.object(cqr, "emit_webhook"):
        ok2 = cqr.run_task(task2, qdata2, queue_path, mesures_path=mesures_path)
    assert ok2 is False
    saved2 = cqr.load_queue(queue_path)["tasks"][0]
    assert saved2["status"] == "failed"
    assert saved2["fin"] == "rejet_tech_lead"
    assert saved2["review_verdict"] == "a_refaire"


def test_strata_win10_kit_present_and_safe() -> None:
    ps1 = TOOLS_DIR / "llama_win10" / "install_strata_qwen4_win10.ps1"
    cmd = TOOLS_DIR / "llama_win10" / "TEST_STRATA_QWEN4_WIN10.cmd"
    assert ps1.is_file()
    assert cmd.is_file()
    raw_bytes = ps1.read_bytes()
    assert all(b < 128 for b in raw_bytes), "PowerShell 5.1 requiert un script 100% ASCII sans tirets longs UTF-8"
    txt = raw_bytes.decode("ascii")
    assert "8087" in txt
    assert "Win32_PhysicalMemory" in txt
    assert "--mtp off" in txt
    assert "balanced" in txt


def test_strata_backend_and_turbo_headers(monkeypatch) -> None:
    cmd_dev = cqr.build_claude_cmd("Test Strata", backend="strata")
    cmd_rev = cqr.build_tech_lead_review_cmd("Review Strata", backend="strata")
    assert cmd_dev[cmd_dev.index("--settings") + 1].endswith("settings-strata.json")
    assert cmd_rev[cmd_rev.index("--settings") + 1].endswith("settings-strata.json")

    monkeypatch.setenv("LBG_GLADYS_TURBO_API_KEY", "sk-test-token-123456")
    assert gal._gladys_turbo_headers() == {"Authorization": "Bearer sk-test-token-123456"}
    monkeypatch.delenv("LBG_GLADYS_TURBO_API_KEY", raising=False)
    assert gal._gladys_turbo_headers() == {}
