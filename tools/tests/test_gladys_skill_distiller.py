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


def test_match_skills_scoring_status_and_accents(tmp_path: Path) -> None:
    gsd.draft_skill(
        slug="alpha-review",
        task_name="Revue Sécurité Patch",
        description="Auditer les secrets et le git diff.",
        prompt="Fais une revue sécurité",
        steps=["Lire git diff"],
        triggers=["revue securite", "audit code"],
        verify_cmd="true",
        skills_dir=tmp_path,
    )
    gsd.draft_skill(
        slug="beta-deploy",
        task_name="Déploiement CT 100",
        description="Vérifie overlay.map et le worker .143.",
        prompt="Vérifie overlay.map",
        steps=["Lire overlay.map"],
        triggers=["overlay.map", "deploiement compagnon"],
        verify_cmd="true",
        skills_dir=tmp_path,
    )

    # Draft exclu par défaut
    m_draft = gsd.match_skills("Fais une revue sécurité", skills_dir=tmp_path)
    assert m_draft["ok"] is True
    assert m_draft["count"] == 0

    # Promotion de alpha-review uniquement
    gsd.promote_skill("alpha-review", force=True, skills_dir=tmp_path)
    m_acc = gsd.match_skills("Peux-tu faire une revue sécurité et un audit code ?", skills_dir=tmp_path)
    assert m_acc["count"] == 1
    assert m_acc["matches"][0]["slug"] == "alpha-review"
    assert m_acc["matches"][0]["score"] >= 6.0

    # beta-deploy reste invisible tant que non accepté
    m_beta = gsd.match_skills("Vérifie le déploiement compagnon overlay.map", skills_dir=tmp_path)
    assert m_beta["count"] == 0

    # Après promotion de beta-deploy, tri par score
    gsd.promote_skill("beta-deploy", force=True, skills_dir=tmp_path)
    m_both = gsd.match_skills("Fais un déploiement compagnon et vérifie overlay.map", skills_dir=tmp_path)
    assert m_both["matches"][0]["slug"] == "beta-deploy"
    assert "Garde-fous LBG" not in m_both["matches"][0]["excerpt"]


def test_quality_checks_fail_sloppy_trial(tmp_path: Path) -> None:
    gsd.draft_skill(
        slug="strict-qc",
        task_name="Strict QC",
        prompt="Donne un rapport avec overlay.map et cause racine.",
        steps=["Inspecter overlay.map"],
        quality_checks=[
            "must_contain:overlay.map",
            "must_contain:cause racine",
            "must_not_contain:```",
            "min_chars:40",
        ],
        verify_cmd="true",
        student="qwen4_10",
        skills_dir=tmp_path,
    )
    with patch.object(gsd, "_call_strata_http", return_value=(True, "Réponse trop courte.")):
        res_bad = gsd.run_trial("strict-qc", dry_run=False, skills_dir=tmp_path)
    assert res_bad["ok"] is True
    assert res_bad["passed"] is False
    assert res_bad["status"] == "draft"
    assert len(res_bad["trial"]["quality_checks_failed"]) == 3

    good_text = "Cause racine identifiée : module absent de overlay.map sur CT 100."
    with patch.object(gsd, "_call_strata_http", return_value=(True, good_text)):
        res_good = gsd.run_trial("strict-qc", dry_run=False, skills_dir=tmp_path)
    assert res_good["passed"] is True
    assert res_good["status"] == "verified"
    assert res_good["trial"]["quality_score"] == 1.0


def test_build_student_command_repo_readonly_and_thinking(tmp_path: Path) -> None:
    skill = tmp_path / "SKILL.md"
    skill.write_text("# Skill test", encoding="utf-8")

    cmd_ro = gsd.build_student_command(
        "qwen3_110",
        "Inspecte le dépôt",
        skill,
        tmp_path,
        trial_mode="repo_readonly",
    )
    assert cmd_ro["transport"] == "cli"
    assert cmd_ro["trial_mode"] == "repo_readonly"
    idx_perm = cmd_ro["cmd"].index("--permission-mode")
    assert cmd_ro["cmd"][idx_perm + 1] == "plan"
    idx_tools = cmd_ro["cmd"].index("--allowedTools")
    assert cmd_ro["cmd"][idx_tools + 1] == "Read,Glob,Grep"

    cmd_think = gsd.build_student_command(
        "qwen4_10",
        "Analyse JSON",
        skill,
        tmp_path,
        enable_thinking=True,
    )
    assert cmd_think["payload"]["chat_template_kwargs"]["enable_thinking"] is True


def test_extract_claude_json_result() -> None:
    ok, txt = gsd._extract_claude_json_result(
        json.dumps({"is_error": False, "result": "Cause racine vérifiée dans overlay.map."}),
        "",
    )
    assert ok is True
    assert txt == "Cause racine vérifiée dans overlay.map."

    ok_err, err_txt = gsd._extract_claude_json_result(
        json.dumps({"is_error": True, "result": "Erreur simulée"}),
        "",
    )
    assert ok_err is False
    assert err_txt == "Erreur simulée"


def test_build_student_command_gladys_110(tmp_path: Path) -> None:
    skill = tmp_path / "SKILL.md"
    skill.write_text("# Skill test", encoding="utf-8")

    plan = gsd.build_student_command("gladys_110", "Vérifie ruff", skill, tmp_path)
    assert plan["student"] == "gladys_110"
    assert plan["transport"] == "http"
    assert plan["url"] == "http://192.168.0.110:8085/v1/chat/completions"
    assert plan["payload"]["model"] == "huihui_ai/qwen3-coder-abliterated:30b"
    assert plan["payload"]["cache_prompt"] is True
