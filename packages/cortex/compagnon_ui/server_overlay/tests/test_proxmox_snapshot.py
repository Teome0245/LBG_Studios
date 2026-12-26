"""Tests unitaires mockés pour proxmox_snapshot et son garde-fou HITL."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

OVERLAY_DIR = Path(__file__).resolve().parents[1]
if str(OVERLAY_DIR) not in sys.path:
    sys.path.insert(0, str(OVERLAY_DIR))

import gladys_agent_loop as gal
import proxmox_snapshot as ps


def test_missing_env_returns_not_configured(monkeypatch: Any) -> None:
    for k in ("LBG_PROXMOX_API_URL", "LBG_PROXMOX_TOKEN_ID", "LBG_PROXMOX_TOKEN_SECRET"):
        monkeypatch.delenv(k, raising=False)
    res = ps.proxmox_snapshot_request("list", "lbgr720", "100")
    assert res["ok"] is False
    assert res["configured"] is False
    assert res["error"] == "proxmox_token_not_configured"


def test_validation_rejects_bad_inputs(monkeypatch: Any) -> None:
    monkeypatch.setenv("LBG_PROXMOX_ALLOWED_NODES", "lbgr720,nuc")
    assert ps.proxmox_snapshot_request("delete", "lbgr720", "100")["error"] == "invalid_action"
    assert ps.proxmox_snapshot_request("list", "rogue-node", "100")["error"] == "node_not_allowed"
    assert ps.proxmox_snapshot_request("list", "lbgr720", "1a")["error"] == "invalid_vmid"
    assert ps.proxmox_snapshot_request("list", "lbgr720", "100", kind="docker")["error"] == "invalid_kind"
    assert ps.proxmox_snapshot_request("create", "lbgr720", "100", snapname="bad name!")["error"] == "invalid_snapname"
    assert ps.proxmox_snapshot_request("rollback", "lbgr720", "100", snapname="x")["error"] == "invalid_snapname"


def test_dry_run_skips_network(monkeypatch: Any) -> None:
    for k in ("LBG_PROXMOX_API_URL", "LBG_PROXMOX_TOKEN_ID", "LBG_PROXMOX_TOKEN_SECRET"):
        monkeypatch.delenv(k, raising=False)
    res = ps.proxmox_snapshot_request("create", "nuc", "156", snapname="pre_update", dry_run=True)
    assert res["ok"] is True
    assert res["dry_run"] is True
    assert res["snapname"] == "pre_update"


def test_list_create_rollback_mocked_with_pve_token(monkeypatch: Any) -> None:
    monkeypatch.setenv("LBG_PROXMOX_API_URL", "https://192.168.0.201:8006")
    monkeypatch.setenv("LBG_PROXMOX_TOKEN_ID", "gladys@pve!snap")
    monkeypatch.setenv("LBG_PROXMOX_TOKEN_SECRET", "fake-secret-token")
    monkeypatch.setenv("LBG_PROXMOX_ALLOWED_NODES", "lbgr720,nuc")

    calls: list[dict[str, Any]] = []

    def _fake_http(method: str, url: str, *, headers: dict[str, str], body: Any, **_kw: Any) -> tuple[int, Any]:
        calls.append({"method": method, "url": url, "headers": headers, "body": body})
        return 200, {"data": [{"name": "current"}]}

    r_list = ps.proxmox_snapshot_request("list", "lbgr720", "100", http_fn=_fake_http)
    assert r_list["ok"] is True
    assert calls[-1]["method"] == "GET"
    assert calls[-1]["url"].endswith("/nodes/lbgr720/lxc/100/snapshot")
    assert calls[-1]["headers"]["Authorization"] == "PVEAPIToken=gladys@pve!snap=fake-secret-token"

    r_create = ps.proxmox_snapshot_request("create", "nuc", "156", snapname="pre_patch", description="before patch", http_fn=_fake_http)
    assert r_create["ok"] is True
    assert calls[-1]["method"] == "POST"
    assert calls[-1]["body"]["snapname"] == "pre_patch"

    r_rb = ps.proxmox_snapshot_request("rollback", "nuc", "156", kind="qemu", snapname="pre_patch", http_fn=_fake_http)
    assert r_rb["ok"] is True
    assert calls[-1]["method"] == "POST"
    assert calls[-1]["url"].endswith("/nodes/nuc/qemu/156/snapshot/pre_patch/rollback")


def test_requires_confirmation_hitl() -> None:
    assert gal.requires_confirmation("proxmox_snapshot", {"action": "list", "node": "lbgr720", "vmid": "100"}) is False
    assert gal.requires_confirmation("proxmox_snapshot", {"action": "create", "node": "lbgr720", "vmid": "100", "dry_run": True}) is False
    assert gal.requires_confirmation("proxmox_snapshot", {"action": "create", "node": "lbgr720", "vmid": "100", "snapname": "snap1"}) is True
    assert gal.requires_confirmation("proxmox_snapshot", {"action": "rollback", "node": "lbgr720", "vmid": "100", "snapname": "snap1"}) is True
