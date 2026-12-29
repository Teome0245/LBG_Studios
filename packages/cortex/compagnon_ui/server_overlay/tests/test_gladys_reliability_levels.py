"""Tests unitaires pour les Niveaux 3–5 Vibeworker (cross-review + action ledger) et câblage Sculta."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

SERVER_OVERLAY = Path(__file__).resolve().parent.parent
if str(SERVER_OVERLAY) not in sys.path:
    sys.path.insert(0, str(SERVER_OVERLAY))

import gladys_action_ledger as al  # noqa: E402
import gladys_agent_loop as gal  # noqa: E402
import gladys_cross_review as cr  # noqa: E402
import gladys_dev_tools as gdt  # noqa: E402


def test_select_independent_reviewer_never_picks_producer() -> None:
    pool = [
        {"name": "turbo", "url": "http://192.168.0.10:8085/v1", "model": "qwen4-35b-a3b-ud-iq3_xxs", "api_key": "", "is_ollama": False},
        {"name": "heavy_110", "url": "http://192.168.0.110:8085/v1", "model": "huihui_ai/qwen3-coder-abliterated:30b", "api_key": "", "is_ollama": False},
        {"name": "light_111", "url": "http://192.168.0.111:11434/v1", "model": "huihui_ai/gemma-4-abliterated:E4b-qat", "api_key": "", "is_ollama": True},
    ]
    r1 = cr.select_independent_reviewer("qwen4-35b-a3b-ud-iq3_xxs", candidates=pool)
    assert r1 is not None and r1["name"] == "heavy_110"

    r2 = cr.select_independent_reviewer("huihui_ai/qwen3-coder-abliterated:30b", candidates=pool)
    assert r2 is not None and r2["name"] == "turbo"

    # Si un seul modèle identique au producteur -> None (jamais auto-relecture)
    r3 = cr.select_independent_reviewer("qwen4-35b-a3b-ud-iq3_xxs", candidates=[pool[0]])
    assert r3 is None


def test_deterministic_checks_catch_secrets_hard_mutations_and_legacy() -> None:
    fake_secret = "sk-" + "A" * 24
    res = cr.run_deterministic_checks(
        f"key = '{fake_secret}'\nUPDATE economy SET gold = 999\nDROP TABLE players;\nvoir LBG_IA_MMORPG",
        affected_files=["packages/prime-hub/scripts/hub_economy.gd"],
    )
    assert res["blocked"] is True
    assert res["requires_human_validation"] is True
    codes = {f["code"] for f in res["flags"]}
    assert "secret:openai_or_anthropic_key" in codes
    assert "destructive:sql_drop" in codes
    assert "hard_mutation_domain" in codes
    assert "legacy:legacy_lbg_ia_mmorpg" in codes
    assert "critical_files" in codes


def test_cross_review_mock_ok_and_issues_and_fallback() -> None:
    async def _poster_ok(url: str, headers: dict, payload: dict, timeout_s: float):
        assert payload["chat_template_kwargs"]["enable_thinking"] is False
        return 200, {"choices": [{"message": {"content": '{"verdict":"ok","issues":[]}'}}]}

    res_ok = asyncio.run(
        cr.cross_review_output(
            "Ajout d'un log de diagnostic en lecture seule.",
            producer_model="qwen4-35b-a3b-ud-iq3_xxs",
            http_post_fn=_poster_ok,
        )
    )
    assert res_ok["ok"] is True
    assert res_ok["verdict"] == "ok"
    assert res_ok["llm_reviewed"] is True
    assert res_ok["reviewer_model"] != "qwen4-35b-a3b-ud-iq3_xxs"

    async def _poster_issues(url: str, headers: dict, payload: dict, timeout_s: float):
        return 200, {
            "choices": [
                {
                    "message": {
                        "content": '```json\n{"verdict":"issues_found","issues":[{"severity":"high","detail":"Division par zéro"}]}\n```'
                    }
                }
            ]
        }

    res_iss = asyncio.run(
        cr.cross_review_output(
            "def f(x): return 1 / x",
            producer_model="huihui_ai/qwen3-coder-abliterated:30b",
            http_post_fn=_poster_issues,
        )
    )
    assert res_iss["verdict"] == "issues_found"
    assert res_iss["requires_human_validation"] is True
    assert res_iss["llm_issues"][0]["detail"] == "Division par zéro"

    async def _poster_down(url: str, headers: dict, payload: dict, timeout_s: float):
        raise ConnectionError("offline")

    res_fb = asyncio.run(
        cr.cross_review_output(
            "Simple commentaire documentation.",
            producer_model="qwen4-35b-a3b-ud-iq3_xxs",
            http_post_fn=_poster_down,
        )
    )
    assert res_fb["ok"] is True
    assert res_fb["llm_reviewed"] is False
    assert res_fb["llm_skip_reason"] is not None


def test_action_ledger_dedup_cooldown_and_reset(tmp_path: Path) -> None:
    ledger_file = tmp_path / "ledger.json"
    led = al.ActionLedger(ledger_file)

    c1 = led.claim(dedup_key="relance:client_42", title="Relance devis", category="followup", now_ts=1000.0)
    assert c1["ok"] is True and c1["allowed"] is True

    # Double claim pendant in_progress -> refusé
    c2 = led.claim(dedup_key="relance:client_42", now_ts=1010.0)
    assert c2["allowed"] is False and c2["reason"] == "in_progress"

    # Clôture puis nouveau claim -> refusé (already_done)
    done = led.complete(dedup_key="relance:client_42", result_summary="Mail envoyé", reviewed_by="heavy_110", now_ts=1050.0)
    assert done["ok"] is True and done["entry"]["status"] == "done" and done["entry"]["runs"] == 1

    c3 = led.claim(dedup_key="relance:client_42", now_ts=2000.0)
    assert c3["allowed"] is False and c3["reason"] == "already_done"

    # Cooldown avec max_runs=2
    c4 = led.claim(dedup_key="relance:client_42", max_runs=2, cooldown_s=1500.0, now_ts=2000.0)
    assert c4["allowed"] is False and c4["reason"] == "cooldown_active"
    c5 = led.claim(dedup_key="relance:client_42", max_runs=2, cooldown_s=1500.0, now_ts=2600.0)
    assert c5["allowed"] is True

    # Échec puis reprise autorisée
    led.fail(dedup_key="task:retry", error_summary="timeout", now_ts=3000.0)
    cr_retry = led.claim(dedup_key="task:retry", now_ts=3010.0)
    assert cr_retry["allowed"] is True

    # Persistance disque + reset
    st = al.ActionLedger(ledger_file).status()
    assert st["total"] == 2
    rst = led.reset(dedup_key="relance:client_42", now_ts=4000.0)
    assert rst["ok"] is True and rst["entry"]["status"] == "todo" and rst["entry"]["runs"] == 0


def test_overlay_map_and_tools_wiring() -> None:
    overlay_map = (SERVER_OVERLAY / "overlay.map").read_text(encoding="utf-8")
    assert "gladys_cross_review.py\tbackend/src/services/gladys_cross_review.py" in overlay_map
    assert "gladys_action_ledger.py\tbackend/src/services/gladys_action_ledger.py" in overlay_map

    schema_names = {t["function"]["name"] for t in gdt.OPENAI_TOOLS_SCHEMA}
    assert "cross_review_output" in schema_names
    assert "action_ledger" in schema_names
    assert "forge_3d_prop_sculta" in schema_names

    # Politique de confirmation HITL
    assert gal.requires_confirmation("cross_review_output", {"content": "test"}) is False
    assert gal.requires_confirmation("action_ledger", {"action": "claim", "dedup_key": "x"}) is False
    assert gal.requires_confirmation("action_ledger", {"action": "reset", "dedup_key": "x"}) is True
    assert gal.requires_confirmation("forge_3d_prop_sculta", {"action": "build", "preset": "sci_fi_crate"}) is False
    assert gal.requires_confirmation("forge_3d_prop_sculta", {"action": "build", "preset": "sci_fi_crate", "install_prime_client": True}) is True

    # Routage vers le groupe reliability + sculta_3d
    tools = gal.select_tools_for_prompt("Fais une relecture croisée et vérifie la liste de suivi anti-doublon")
    assert "cross_review_output" in tools
    assert "action_ledger" in tools

    tools_combo = gal.select_tools_for_prompt("Liste les presets Sculta via forge_3d_prop_sculta et action_ledger")
    assert "forge_3d_prop_sculta" in tools_combo
    assert "action_ledger" in tools_combo
