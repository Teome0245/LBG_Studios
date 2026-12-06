"""Tests unitaires pour la relance croisée :5005 -> :5006 et admin_peer dans /healthz."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

AGENT_DIR = Path(__file__).resolve().parents[1]
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

import main as agent_main  # noqa: E402


def test_healthz_includes_admin_peer(monkeypatch):
    monkeypatch.setattr(
        agent_main,
        "_probe_admin_agent",
        lambda timeout_s=0.5: {
            "url": "http://127.0.0.1:5006",
            "reachable": True,
            "status": "ok",
            "is_admin": True,
            "actions_count": 14,
        },
    )
    client = TestClient(agent_main.app)
    r = client.get("/healthz")
    assert r.status_code == 200
    data = r.json()
    assert data["admin_peer"]["reachable"] is True
    assert data["admin_peer"]["actions_count"] == 14


def test_invoke_restart_agent_admin_gates_and_paths(monkeypatch, tmp_path):
    monkeypatch.setenv("LBG_DESKTOP_AUDIT_LOG_PATH", str(tmp_path / "desktop_audit.jsonl"))
    monkeypatch.delenv("LBG_DESKTOP_DRY_RUN", raising=False)
    monkeypatch.delenv("LBG_DESKTOP_APPROVAL_MODE", raising=False)
    monkeypatch.delenv("LBG_DESKTOP_SOFT_CONFIRM", raising=False)
    monkeypatch.setenv("LBG_DESKTOP_APPROVAL_TOKEN", "secret-desktop-tok")

    client = TestClient(agent_main.app)

    # 1. dry_run -> ok sans token
    r_dry = client.post(
        "/invoke",
        json={
            "actor_id": "test",
            "text": "restart admin",
            "context": {
                "desktop_dry_run": True,
                "desktop_action": {"kind": "restart_agent_admin"},
            },
        },
    )
    assert r_dry.status_code == 200
    assert r_dry.json()["ok"] is True
    assert r_dry.json()["outcome"] == "dry_run"

    # 2. sans token -> approval_denied
    r_denied = client.post(
        "/invoke",
        json={
            "actor_id": "test",
            "text": "restart admin",
            "context": {"desktop_action": {"kind": "restart_agent_admin"}},
        },
    )
    assert r_denied.status_code == 200
    assert r_denied.json()["ok"] is False
    assert r_denied.json()["outcome"] == "approval_denied"

    # 3. Voie 1 : scheduled_task reussit
    monkeypatch.setattr(agent_main.time, "sleep", lambda _s: None)
    monkeypatch.setattr(
        agent_main.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(returncode=0, stdout="SUCCESS", stderr=""),
    )
    monkeypatch.setattr(
        agent_main,
        "_probe_admin_agent",
        lambda timeout_s=1.5: {"url": "http://127.0.0.1:5006", "reachable": True, "status": "ok"},
    )
    r_task = client.post(
        "/invoke",
        json={
            "actor_id": "test",
            "text": "restart admin",
            "context": {
                "desktop_approval": "secret-desktop-tok",
                "desktop_action": {"kind": "restart_agent_admin"},
            },
        },
    )
    assert r_task.status_code == 200
    assert r_task.json()["ok"] is True
    assert r_task.json()["method"] == "scheduled_task"

    # 4. Voie 2 : schtasks echoue -> repli http_restart_self
    monkeypatch.setattr(
        agent_main.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(returncode=1, stdout="", stderr="Access is denied"),
    )
    monkeypatch.setattr(agent_main, "_read_local_admin_token", lambda: "adm-tok")

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(
        agent_main.urllib.request,
        "urlopen",
        lambda req, timeout=8.0: _FakeResp(json.dumps({"status": "success"}).encode()),
    )
    r_http = client.post(
        "/invoke",
        json={
            "actor_id": "test",
            "text": "restart admin",
            "context": {
                "desktop_approval": "secret-desktop-tok",
                "desktop_action": {"kind": "restart_agent_admin"},
            },
        },
    )
    assert r_http.status_code == 200
    assert r_http.json()["ok"] is True
    assert r_http.json()["method"] == "http_restart_self"

    # 5. Echec total -> error + hint explicite
    monkeypatch.setattr(agent_main, "_read_local_admin_token", lambda: "")
    r_fail = client.post(
        "/invoke",
        json={
            "actor_id": "test",
            "text": "restart admin",
            "context": {
                "desktop_approval": "secret-desktop-tok",
                "desktop_action": {"kind": "restart_agent_admin"},
            },
        },
    )
    assert r_fail.status_code == 200
    assert r_fail.json()["ok"] is False
    assert r_fail.json()["outcome"] == "error"
    assert "INSTALL_ADMIN_AGENT.cmd" in r_fail.json()["hint"]
