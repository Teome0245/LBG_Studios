"""Tests unitaires pour tools/noel_slack_deploy_gate.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import noel_slack_deploy_gate as nsdg


def _write_queue(path: Path, tasks: list[dict]) -> Path:
    path.write_text(json.dumps({"version": 1, "tasks": tasks}), encoding="utf-8")
    return path


def test_evaluate_queue_green(tmp_path: Path) -> None:
    q_ok = _write_queue(
        tmp_path / "ok.json",
        [
            {"id": "t1", "status": "done", "verify_ok": True},
            {"id": "t2", "status": "done", "verify_ok": True},
        ],
    )
    all_green, lines, _ = nsdg.evaluate_queue_green(q_ok, 0)
    assert all_green is True
    assert len(lines) == 2

    all_green_rc, _, _ = nsdg.evaluate_queue_green(q_ok, 1)
    assert all_green_rc is False

    q_fail = _write_queue(
        tmp_path / "fail.json",
        [
            {"id": "t1", "status": "done", "verify_ok": True},
            {"id": "t2", "status": "done", "verify_ok": False},
        ],
    )
    all_green_f, _, _ = nsdg.evaluate_queue_green(q_fail, 0)
    assert all_green_f is False


def test_notify_stage_slack_green_creates_ticket_and_sends_dm(tmp_path: Path) -> None:
    q_ok = _write_queue(tmp_path / "day1.json", [{"id": "lot1", "status": "done", "verify_ok": True}])
    approvals_path = tmp_path / "deploy_approvals.json"
    posted: list[dict] = []

    def _fake_slack(method: str, token: str, payload: dict) -> dict:
        posted.append({"method": method, "token": token, "payload": payload})
        return {"ok": True}

    cfg = {"bot_token": "xoxb-fake", "dm_channel": "D_TEST"}
    res = nsdg.notify_stage_slack(
        "day1_code",
        queue_path=q_ok,
        cr_path=tmp_path / "CR.md",
        rc=0,
        approvals_path=approvals_path,
        repo_root=tmp_path,
        slack_fn=_fake_slack,
        cfg=cfg,
    )
    assert res["ok"] is True
    assert res["all_green"] is True
    assert res["deploy_id"] == "deploy_noel_day1_code"
    assert len(posted) == 1
    msg = posted[0]["payload"]["text"]
    assert "TOUT AU VERT" in msg
    assert "deploy deploy_noel_day1_code" in msg
    assert "refuser deploy deploy_noel_day1_code" in msg

    saved = nsdg.load_approvals(approvals_path)
    assert saved["approvals"]["deploy_noel_day1_code"]["status"] == "pending"


def test_notify_stage_slack_red_blocks_deploy_ticket(tmp_path: Path) -> None:
    q_bad = _write_queue(tmp_path / "day1_bad.json", [{"id": "lot1", "status": "failed", "verify_ok": False}])
    approvals_path = tmp_path / "deploy_approvals.json"
    posted: list[dict] = []

    res = nsdg.notify_stage_slack(
        "day1_code",
        queue_path=q_bad,
        rc=1,
        approvals_path=approvals_path,
        repo_root=tmp_path,
        slack_fn=lambda m, t, p: posted.append(p) or {"ok": True},
        cfg={"bot_token": "xoxb-fake", "dm_channel": "D_TEST"},
    )
    assert res["ok"] is True
    assert res["all_green"] is False
    assert res["deploy_id"] is None
    assert "Déploiement Prod bloqué" in posted[0]["text"]
    assert not approvals_path.exists()


def test_notify_stage_slack_dry_run_no_side_effect(tmp_path: Path) -> None:
    q_ok = _write_queue(tmp_path / "day1.json", [{"id": "lot1", "status": "done", "verify_ok": True}])
    approvals_path = tmp_path / "deploy_approvals.json"
    called = False

    def _boom(*_a, **_kw) -> dict:
        nonlocal called
        called = True
        return {"ok": True}

    res = nsdg.notify_stage_slack(
        "day1_code",
        queue_path=q_ok,
        rc=0,
        approvals_path=approvals_path,
        repo_root=tmp_path,
        dry_run=True,
        slack_fn=_boom,
        cfg={"bot_token": "xoxb-fake", "dm_channel": "D_TEST"},
    )
    assert res["ok"] is True
    assert res["dry_run"] is True
    assert called is False
    assert not approvals_path.exists()


def test_approve_precheck_fail_skips_deploy_actions(tmp_path: Path) -> None:
    approvals_path = tmp_path / "approvals.json"
    nsdg.save_approvals(
        {
            "version": 1,
            "approvals": {
                "deploy_noel_day1_code": {
                    "id": "deploy_noel_day1_code",
                    "target": "o1_compagnon_prod",
                    "status": "pending",
                    "created_at": nsdg._iso_now(),
                    "expires_at": "2099-01-01T00:00:00+00:00",
                }
            },
        },
        approvals_path,
    )
    ran: list[list[str]] = []

    def _fake_run(cmd: list[str], **_kw) -> tuple[int, str]:
        ran.append(cmd)
        return (1, "ruff failed")

    res = nsdg.approve_and_execute_deploy(
        "deploy_noel_day1_code",
        approved_by="U_TEST",
        approvals_path=approvals_path,
        repo_root=tmp_path,
        run_cmd_fn=_fake_run,
    )
    assert res["ok"] is False
    assert res["status"] == "failed_precheck"
    assert len(ran) == 1
    assert nsdg.load_approvals(approvals_path)["approvals"]["deploy_noel_day1_code"]["status"] == "failed_precheck"


def test_approve_deploy_success_and_anti_replay(tmp_path: Path) -> None:
    approvals_path = tmp_path / "approvals.json"
    nsdg.save_approvals(
        {
            "version": 1,
            "approvals": {
                "deploy_noel_day1_code": {
                    "id": "deploy_noel_day1_code",
                    "target": "o1_compagnon_prod",
                    "status": "pending",
                    "created_at": nsdg._iso_now(),
                    "expires_at": "2099-01-01T00:00:00+00:00",
                }
            },
        },
        approvals_path,
    )
    ran: list[list[str]] = []

    def _fake_run(cmd: list[str], **_kw) -> tuple[int, str]:
        ran.append(cmd)
        return (0, "ok")

    res1 = nsdg.approve_and_execute_deploy(
        "deploy_noel_day1_code",
        approved_by="U_TEST",
        approvals_path=approvals_path,
        repo_root=tmp_path,
        run_cmd_fn=_fake_run,
    )
    assert res1["ok"] is True
    assert res1["status"] == "deployed"
    assert len(ran) == 5  # 3 prechecks + 2 actions

    res2 = nsdg.approve_and_execute_deploy(
        "deploy_noel_day1_code",
        approved_by="U_TEST",
        approvals_path=approvals_path,
        repo_root=tmp_path,
        run_cmd_fn=_fake_run,
    )
    assert res2["ok"] is False
    assert res2["status"] == "already_deployed"


def test_reject_deploy_blocks_later_approval(tmp_path: Path) -> None:
    approvals_path = tmp_path / "approvals.json"
    nsdg.save_approvals(
        {
            "version": 1,
            "approvals": {
                "deploy_noel_day2_code": {
                    "id": "deploy_noel_day2_code",
                    "target": "o1_day2_verify_and_worker",
                    "status": "pending",
                    "created_at": nsdg._iso_now(),
                    "expires_at": "2099-01-01T00:00:00+00:00",
                }
            },
        },
        approvals_path,
    )
    r_rej = nsdg.reject_deploy("deploy_noel_day2_code", rejected_by="U_TEST", approvals_path=approvals_path)
    assert r_rej["ok"] is True
    assert r_rej["status"] == "rejected"

    r_app = nsdg.approve_and_execute_deploy(
        "deploy_noel_day2_code",
        approved_by="U_TEST",
        approvals_path=approvals_path,
        repo_root=tmp_path,
        run_cmd_fn=lambda *_a, **_kw: (0, "ok"),
    )
    assert r_app["ok"] is False
    assert r_app["status"] == "already_rejected"
