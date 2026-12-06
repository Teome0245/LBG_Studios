"""Tests unitaires pour Agent_IA Admin (:5006) — auth fail-closed, allowlist, SMART."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

AGENT_DIR = Path(__file__).resolve().parents[1]
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

import agent_admin  # noqa: E402


def _make_smart_blob(entries: list[tuple[int, int, int, int]]) -> list[int]:
    """Construit un tampon VendorSpecific de 362 octets avec des attributs (id, val, worst, raw)."""
    buf = [0] * 362
    for idx, (attr_id, val, worst, raw) in enumerate(entries):
        off = 2 + idx * 12
        buf[off] = attr_id & 0xFF
        buf[off + 3] = val & 0xFF
        buf[off + 4] = worst & 0xFF
        for shift_idx in range(6):
            buf[off + 5 + shift_idx] = (raw >> (8 * shift_idx)) & 0xFF
    return buf


def test_decode_ata_smart_bytes_samsung():
    blob = _make_smart_blob(
        [
            (5, 100, 100, 0),
            (187, 100, 100, 0),
            (190, 71, 60, 29),
            (199, 99, 99, 20),
            (241, 99, 99, 1369887915),
        ]
    )
    attrs = agent_admin.decode_ata_smart_bytes(blob)
    by_id = {a["id"]: a for a in attrs}
    assert by_id[5]["name"] == "Reallocated_Sector_Count"
    assert by_id[5]["raw"] == 0
    assert by_id[190]["raw"] == 29
    assert by_id[199]["name"] == "UDMA_CRC_Error_Count"
    assert by_id[199]["raw"] == 20
    assert by_id[241]["raw"] == 1369887915


def test_fail_closed_without_token(monkeypatch, tmp_path):
    monkeypatch.delenv("LBG_ADMIN_TOKEN", raising=False)
    monkeypatch.setenv("LBG_ADMIN_ENV_FILE", str(tmp_path / "missing.env"))
    monkeypatch.setenv("LBG_ADMIN_ALLOWED_IPS", "testclient,127.0.0.1")
    monkeypatch.setenv("LBG_ADMIN_AUDIT_LOG", str(tmp_path / "audit.jsonl"))

    client = TestClient(agent_admin.app)
    r_health = client.get("/healthz")
    assert r_health.status_code == 200
    assert r_health.json()["token_configured"] is False

    r_cap = client.get("/admin/capabilities", headers={"X-Admin-Token": "anything"})
    assert r_cap.status_code == 503


def test_auth_and_ip_allowlist(monkeypatch, tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("LBG_ADMIN_TOKEN", "super-secret-token")
    monkeypatch.setenv("LBG_ADMIN_ALLOWED_IPS", "testclient,127.0.0.1")
    monkeypatch.setenv("LBG_ADMIN_AUDIT_LOG", str(audit_path))

    client = TestClient(agent_admin.app)
    assert client.get("/admin/capabilities").status_code == 401
    assert client.get("/admin/capabilities", headers={"X-Admin-Token": "wrong"}).status_code == 401

    ok = client.get("/admin/capabilities", headers={"X-Admin-Token": "super-secret-token"})
    assert ok.status_code == 200
    assert "smart_health" in ok.json()["actions"]
    assert "resize_partition_extend" in ok.json()["actions"]

    # IP non autorisee -> 403
    monkeypatch.setenv("LBG_ADMIN_ALLOWED_IPS", "192.168.0.143")
    denied = client.get("/admin/capabilities", headers={"X-Admin-Token": "super-secret-token"})
    assert denied.status_code == 403
    assert audit_path.is_file()


def test_unknown_action_and_confirm_guards(monkeypatch, tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("LBG_ADMIN_TOKEN", "tok123")
    monkeypatch.setenv("LBG_ADMIN_ALLOWED_IPS", "testclient")
    monkeypatch.setenv("LBG_ADMIN_AUDIT_LOG", str(audit_path))

    client = TestClient(agent_admin.app)
    headers = {"X-Admin-Token": "tok123"}

    r_unk = client.post("/admin/action", json={"action": "run_shell", "parameters": {}}, headers=headers)
    assert r_unk.status_code == 400

    # resize sans confirm -> 400
    r_no_confirm = client.post(
        "/admin/action",
        json={"action": "resize_partition_extend", "parameters": {"drive": "C", "add_gb": 100}},
        headers=headers,
    )
    assert r_no_confirm.status_code == 400

    # drive invalide -> 400
    r_bad_drive = client.post(
        "/admin/action",
        json={"action": "disk_layout", "parameters": {"drive": "C; rm -rf"}},
        headers=headers,
    )
    assert r_bad_drive.status_code == 400

    # set_machine_env cle hors allowlist -> 400
    r_bad_env = client.post(
        "/admin/action",
        json={"action": "set_machine_env", "parameters": {"key": "PATH", "value": "C:\\evil"}},
        headers=headers,
    )
    assert r_bad_env.status_code == 400

    lines = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
    assert len(lines) >= 4
    assert lines[0]["status"] == "unknown_action"


def test_cross_restart_capabilities_and_actions(monkeypatch, tmp_path):
    import io

    audit_path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("LBG_ADMIN_TOKEN", "tok-cross")
    monkeypatch.setenv("LBG_ADMIN_ALLOWED_IPS", "testclient")
    monkeypatch.setenv("LBG_ADMIN_AUDIT_LOG", str(audit_path))

    client = TestClient(agent_admin.app)
    headers = {"X-Admin-Token": "tok-cross"}

    caps = client.get("/admin/capabilities", headers=headers)
    assert caps.status_code == 200
    actions = caps.json()["actions"]
    assert "agent_user_health" in actions
    assert "restart_agent_user" in actions
    assert "restart_self" in actions

    # 1. agent_user_health (mock urlopen)
    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(
        agent_admin.urllib.request,
        "urlopen",
        lambda req, timeout=2.0: _FakeResp(b'{"status":"ok","session":{"self_session_id":1}}'),
    )
    r_health = client.post(
        "/admin/action",
        json={"action": "agent_user_health", "parameters": {}},
        headers=headers,
    )
    assert r_health.status_code == 200
    assert r_health.json()["result"]["reachable"] is True
    assert r_health.json()["result"]["healthz"]["status"] == "ok"

    # 2. restart_agent_user sans confirm -> 400
    r_no_conf = client.post(
        "/admin/action",
        json={"action": "restart_agent_user", "parameters": {}},
        headers=headers,
    )
    assert r_no_conf.status_code == 400

    # 2b. restart_agent_user avec confirm -> ok (mock _run_ps)
    monkeypatch.setattr(
        agent_admin,
        "_run_ps",
        lambda ps_code, timeout=35: {
            "rc": 0,
            "out": json.dumps(
                {
                    "killed_pids": [1234],
                    "task_triggered": "LBG-AgentIA-restart-morning",
                    "healthz_ok": True,
                    "session_id": 1,
                    "session0_risk": False,
                }
            ),
            "err": "",
        },
    )
    r_ru = client.post(
        "/admin/action",
        json={"action": "restart_agent_user", "parameters": {"confirm": True}},
        headers=headers,
    )
    assert r_ru.status_code == 200
    assert r_ru.json()["result"]["healthz_ok"] is True
    assert r_ru.json()["result"]["task_triggered"] == "LBG-AgentIA-restart-morning"

    # 3. restart_self sans confirm -> 400
    r_self_no_conf = client.post(
        "/admin/action",
        json={"action": "restart_self", "parameters": {}},
        headers=headers,
    )
    assert r_self_no_conf.status_code == 400

    # 3b. restart_self avec confirm -> ok (mock script + Popen)
    fake_script = tmp_path / "restart_admin_agent.ps1"
    fake_script.write_text("# mock", encoding="utf-8")
    monkeypatch.setattr(agent_admin, "_resolve_restart_admin_script", lambda: fake_script)
    spawned = []
    monkeypatch.setattr(agent_admin.subprocess, "Popen", lambda cmd, **kw: spawned.append(cmd))
    r_self = client.post(
        "/admin/action",
        json={"action": "restart_self", "parameters": {"confirm": True}},
        headers=headers,
    )
    assert r_self.status_code == 200
    assert r_self.json()["result"]["status"] == "restarting"
    assert len(spawned) == 1
    assert str(fake_script) in spawned[0]

