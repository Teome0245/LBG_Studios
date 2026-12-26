"""Tests unitaires pour tools/gladys_skill_distiller.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import gladys_skill_distiller as gsd  # noqa: E402


def test_validate_slug_blocks_traversal() -> None:
    assert gsd.validate_slug("ruff-pytest_01") == "ruff-pytest_01"
    for bad in ("../etc/passwd", "a", "-bad", "foo/bar", "foo\\bar", "a b"):
        with pytest.raises(ValueError):
            gsd.validate_slug(bad)


def test_draft_redacts_secrets_and_bumps_version(tmp_path: Path) -> None:
    r1 = gsd.draft_skill(
        slug="sample-task",
        task_name="Sample Task",
        prompt="Exécute la tâche avec Bearer ABCDEFGHIJKLMNOPQRSTUV123456",
        steps=["Lire config", "api_key=super_secret_token_999999"],
        verify_cmd="echo ok",
        student="qwen3_110",
        skills_dir=tmp_path,
    )
    assert r1["ok"] is True
    assert r1["version"] == 1
    md = Path(r1["skill_path"]).read_text(encoding="utf-8")
    assert "ABCDEFGHIJKLMNOPQRSTUV123456" not in md
    assert "super_secret_token_999999" not in md
    assert "[REDACTED]" in md

    r2 = gsd.draft_skill(
        slug="sample-task",
        task_name="Sample Task v2",
        prompt="Nouveau prompt",
        steps=["Étape 1"],
        student="qwen4_10",
        skills_dir=tmp_path,
    )
    assert r2["ok"] is True
    assert r2["version"] == 2
    assert r2["student"] == "qwen4_10"


def test_build_student_command_both_targets(tmp_path: Path) -> None:
    skill = tmp_path / "SKILL.md"
    skill.write_text("# Skill test", encoding="utf-8")
    cmd_110 = gsd.build_student_command("qwen3_110", "Do X", skill, tmp_path)
    assert cmd_110["transport"] == "cli"
    assert "--bare" in cmd_110["cmd"]
    assert "--strict-mcp-config" in cmd_110["cmd"]

    cmd_10 = gsd.build_student_command("qwen4_10", "Do X", skill, tmp_path)
    assert cmd_10["transport"] == "http"
    assert cmd_10["url"].endswith("/v1/chat/completions")
    assert cmd_10["payload"]["chat_template_kwargs"]["enable_thinking"] is False


def test_trial_dry_run_live_mock_and_promote(tmp_path: Path) -> None:
    gsd.draft_skill(
        slug="demo-distill",
        task_name="Demo",
        prompt="Crée un fichier hello",
        steps=["Créer hello.txt"],
        verify_cmd="true",
        student="qwen4_10",
        skills_dir=tmp_path,
    )
    # Promotion refusée sans trial réussi
    p_fail = gsd.promote_skill("demo-distill", skills_dir=tmp_path)
    assert p_fail["ok"] is False

    # Trial dry-run
    t_dry = gsd.run_trial("demo-distill", dry_run=True, skills_dir=tmp_path)
    assert t_dry["ok"] is True
    assert t_dry["dry_run"] is True
    assert t_dry["execution_plan"]["transport"] == "http"

    # Trial live mocké
    with patch.object(gsd, "_call_strata_http", return_value=(True, "OK mock")):
        t_live = gsd.run_trial("demo-distill", dry_run=False, skills_dir=tmp_path)
    assert t_live["ok"] is True
    assert t_live["passed"] is True
    assert t_live["status"] == "verified"

    # Promotion acceptée
    p_ok = gsd.promote_skill("demo-distill", skills_dir=tmp_path)
    assert p_ok["ok"] is True
    assert p_ok["status"] == "accepted"


def test_cli_list_real_example(capsys: Any) -> None:
    rc = gsd.main(["list"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    slugs = [s["slug"] for s in out["skills"]]
    assert "ruff-pytest-preflight" in slugs
