"""Tests Campus Conductor (Lyra)."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

os.environ["LBG_TEAM_DB_PATH"] = ":memory:"
os.environ["LBG_TEAM_CAMPUS_CONDUCTOR_ENABLED"] = "1"
os.environ["LBG_TEAM_CAMPUS_CONDUCTOR_MAX_BUSY"] = "4"
os.environ["LBG_TEAM_CAMPUS_CONDUCTOR_MAX_STARTS"] = "1"
os.environ.setdefault("LBG_DEVOPS_HTTP_ALLOWLIST", "http://127.0.0.1:8010/healthz,http://127.0.0.1:8000/healthz")

from orchestrator.main import app  # noqa: E402
from team import campus_conductor  # noqa: E402
from team import roles as team_roles  # noqa: E402
from team import store as team_store  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_team_db(monkeypatch: pytest.MonkeyPatch) -> None:
    team_store._conn = None  # type: ignore[attr-defined]
    team_roles.set_dispatch_for_tests(None)
    monkeypatch.setenv("LBG_TEAM_CAMPUS_CONDUCTOR_ENABLED", "1")
    monkeypatch.setenv("LBG_TEAM_CAMPUS_CONDUCTOR_MAX_STARTS", "1")
    campus_conductor._set_report({})


def test_campus_status_endpoint() -> None:
    client = TestClient(app)
    r = client.get("/v1/team/campus/status")
    assert r.status_code == 200
    body = r.json()
    assert body.get("ok") is True
    assert body.get("conductor_agent_id") == "studio_conductor_lyra"


def test_campus_conduct_dry_run_prefers_queued(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)
    created = client.post(
        "/v1/team/tasks",
        json={
            "role": "qa",
            "objective": "Smoke conductor dry-run",
            "actor_id": "test:campus",
            "approval_required": False,
            "context": {},
        },
    )
    assert created.status_code == 200
    task_id = created.json()["id"]

    started: list[str] = []

    def _fake_run(tid: str, *, approval_token: str | None = None):
        started.append(tid)
        return team_store.get_task(tid)

    monkeypatch.setattr(team_roles, "run_task", _fake_run)

    r = client.post("/v1/team/campus/conduct", json={"dry_run": True})
    assert r.status_code == 200
    body = r.json()
    assert body.get("ok") is True
    assert body.get("dry_run") is True
    assert any(c.get("task_id") == task_id for c in (body.get("candidates") or []))
    assert started == []


def test_campus_conduct_starts_in_background(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)
    created = client.post(
        "/v1/team/tasks",
        json={
            "role": "ops",
            "objective": "Sonde conductor start",
            "actor_id": "test:campus",
            "approval_required": False,
            "context": {},
        },
    )
    task_id = created.json()["id"]
    started: list[str] = []

    class ImmediateThread:
        def __init__(self, group=None, target=None, name=None, args=(), kwargs=None, *, daemon=None):
            self._target = target
            self._args = args
            self._kwargs = kwargs or {}

        def start(self) -> None:
            if self._target:
                self._target(*self._args, **self._kwargs)

    def _fake_run(tid: str) -> None:
        started.append(tid)
        team_store.update_task(tid, status="done", result={"ok": True, "kind": "fake"})

    monkeypatch.setattr(campus_conductor.threading, "Thread", ImmediateThread)
    monkeypatch.setattr(campus_conductor, "_run_task_safe", _fake_run)

    r = client.post("/v1/team/campus/conduct", json={"dry_run": False, "max_starts": 1})
    assert r.status_code == 200
    body = r.json()
    assert body.get("outcome") == "started"
    assert any(s.get("task_id") == task_id for s in (body.get("started") or []))
    assert task_id in started


def test_campus_skips_approval_required() -> None:
    """L2 sans jeton → status review à la création ; conduct ne l'auto-démarre pas."""
    client = TestClient(app)
    created = client.post(
        "/v1/team/tasks",
        json={
            "role": "dev_game",
            "objective": "Needs L2",
            "actor_id": "test:campus",
            "approval_required": True,
            "context": {},
        },
    )
    task_id = created.json()["id"]
    assert created.json()["status"] == "review"
    r = client.post("/v1/team/campus/conduct", json={"dry_run": True})
    body = r.json()
    started_ids = {s.get("task_id") for s in (body.get("started") or [])}
    assert task_id not in started_ids
    # Si encore dans la file queued (legacy), doit être skippé approval_required
    skipped = body.get("skipped") or []
    queued_skip = [s for s in skipped if s.get("task_id") == task_id]
    if queued_skip:
        assert queued_skip[0].get("reason") == "approval_required"


def test_campus_coffee_fill_dry_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LBG_TEAM_CAMPUS_CONDUCTOR_COFFEE_FILL", "1")
    monkeypatch.setenv("LBG_TEAM_CAMPUS_CONDUCTOR_COFFEE_MIN", "2")
    monkeypatch.setenv("LBG_TEAM_CAMPUS_CONDUCTOR_COFFEE_MAX_SPAWN", "1")
    monkeypatch.setenv("LBG_TEAM_CAMPUS_CONDUCTOR_COFFEE_COOLDOWN_S", "60")
    monkeypatch.setenv("LBG_TEAM_PLAYBOOK_SCORING", "1")
    campus_conductor._last_coffee_spawn_ts = 0.0
    # Pas de mission ouverte (sinon coffee bloqué)
    monkeypatch.setattr(campus_conductor, "last_mission", lambda: {})

    def fake_idle(_snap=None):
        return [
            {"agent_id": "studio_qa_argus", "display_name": "Argus", "reason": "coffee_available", "location": "zone_coffee"},
            {"agent_id": "studio_ops_hephaistos", "display_name": "Héphaïstos", "reason": "coffee_available", "location": "zone_coffee"},
            {"agent_id": "studio_pm_themis", "display_name": "Thémis", "reason": "coffee_available", "location": "zone_coffee"},
        ]

    monkeypatch.setattr(campus_conductor, "analyze_idle", fake_idle)
    monkeypatch.setattr(campus_conductor, "_queued_tasks", lambda: [])
    monkeypatch.setattr(campus_conductor, "_running_tasks", lambda: [])
    monkeypatch.setattr(campus_conductor, "_busy_agent_ids", lambda _r: set())
    monkeypatch.setattr(campus_conductor, "_coffee_utility_ok", lambda role, key: (True, "ok"))

    client = TestClient(app)
    r = client.post("/v1/team/campus/conduct", json={"dry_run": True, "max_starts": 2})
    assert r.status_code == 200
    body = r.json()
    props = body.get("coffee_proposals") or []
    assert props, body
    assert props[0].get("kind") == "coffee_fill"
    assert props[0].get("role") in ("qa", "ops", "pm", "admin_infra")
    assert "playbook_score" in props[0]
    assert props[0].get("context", {}).get("utility_key")


def test_campus_coffee_blocked_during_mission(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mission ouverte → pas de coffee-fill générique (évite mélange playbooks)."""
    monkeypatch.setenv("LBG_TEAM_CAMPUS_CONDUCTOR_COFFEE_FILL", "1")
    monkeypatch.setenv("LBG_TEAM_CAMPUS_CONDUCTOR_COFFEE_MIN", "1")
    monkeypatch.setattr(
        campus_conductor,
        "last_mission",
        lambda: {"id": "m-test", "status": "open", "dry_run": False},
    )
    monkeypatch.setattr(
        campus_conductor,
        "evaluate_mission_closure",
        lambda mission=None: {"closable": False, "reason": "pending"},
    )

    def fake_idle(_snap=None):
        return [
            {"agent_id": "studio_qa_argus", "display_name": "Argus", "reason": "coffee_available", "location": "zone_coffee"},
            {"agent_id": "studio_ops_hephaistos", "display_name": "Héphaïstos", "reason": "coffee_available", "location": "zone_coffee"},
        ]

    monkeypatch.setattr(campus_conductor, "analyze_idle", fake_idle)
    monkeypatch.setattr(campus_conductor, "_queued_tasks", lambda: [])
    monkeypatch.setattr(campus_conductor, "_running_tasks", lambda: [])
    monkeypatch.setattr(campus_conductor, "_busy_agent_ids", lambda _r: set())

    client = TestClient(app)
    r = client.post("/v1/team/campus/conduct", json={"dry_run": True, "max_starts": 2})
    assert r.status_code == 200
    assert (r.json().get("coffee_proposals") or []) == []

    decision = campus_conductor.decide_action({"agents": []})
    assert decision["mode"] == "mission_drive"
    assert "coffee" not in decision["mode"]


def test_campus_act_observe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        campus_conductor,
        "decide_action",
        lambda snap=None: {"mode": "observe", "reason": "test observe"},
    )
    client = TestClient(app)
    r = client.post("/v1/team/campus/act", json={"dry_run": True})
    assert r.status_code == 200
    assert r.json().get("outcome") == "observe"


def test_campus_mission_dry_run() -> None:
    client = TestClient(app)
    r = client.post(
        "/v1/team/campus/mission",
        json={"objective": "valide le LAN et fais un brief PM", "dry_run": True, "auto_act": False},
    )
    assert r.status_code == 200
    body = r.json()
    assert body.get("ok") is True
    assert body.get("created")
    assert body["mission"].get("dry_run") is True


def test_campus_utility_skips_recent_qa(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LBG_TEAM_CAMPUS_CONDUCTOR_COFFEE_UTILITY_S", "21600")
    # create a recent successful qa task
    t = team_store.create_task(
        role="qa",
        objective="Smoke recent",
        actor_id="test:util",
        approval_required=False,
        context={"_campus_coffee_fill": True},
    )
    team_store.update_task(t.id, status="done", result={"ok": True, "kind": "qa_smoke"})
    ok, why = campus_conductor._coffee_utility_ok("qa", "qa_smoke")
    assert ok is False
    assert "recent" in why


def test_campus_utility_cooldown_is_scoped_to_playbook(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LBG_TEAM_CAMPUS_CONDUCTOR_COFFEE_UTILITY_S", "21600")
    task = team_store.create_task(
        role="pm",
        objective="Brief PM récent",
        actor_id="test:utility",
        approval_required=False,
        context={"_campus_coffee_fill": True, "utility_key": "pm_brief"},
    )
    team_store.update_task(task.id, status="done", result={"ok": True})

    assert campus_conductor._coffee_utility_ok("pm", "pm_brief") == (False, "recent_success:pm_brief")
    assert campus_conductor._coffee_utility_ok("pm", "other_pm_playbook") == (True, "ok")


def test_campus_report_explains_coffee_global_cooldown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LBG_TEAM_CAMPUS_CONDUCTOR_COFFEE_FILL", "1")
    monkeypatch.setattr(campus_conductor, "last_mission", lambda: {})
    monkeypatch.setattr(
        campus_conductor,
        "analyze_idle",
        lambda _snap=None: [
            {"agent_id": "studio_qa_argus", "reason": "coffee_available", "location": "zone_coffee"},
            {"agent_id": "studio_ops_hephaistos", "reason": "coffee_available", "location": "zone_coffee"},
            {"agent_id": "studio_pm_themis", "reason": "coffee_available", "location": "zone_coffee"},
        ],
    )
    monkeypatch.setattr(campus_conductor, "_queued_tasks", lambda: [])
    monkeypatch.setattr(campus_conductor, "_running_tasks", lambda: [])
    monkeypatch.setattr(campus_conductor, "_busy_agent_ids", lambda _running: set())
    campus_conductor._last_coffee_spawn_ts = 9_999_999_999.0

    client = TestClient(app)
    response = client.post("/v1/team/campus/conduct", json={"dry_run": True, "max_starts": 1})

    assert response.status_code == 200
    body = response.json()
    assert body["coffee_proposals"] == []
    assert body["coffee_skipped"] == [{"reason": "global_cooldown"}]


def test_campus_skips_waiting_plan_deps(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """depends_on non done dans plan_evolutions.json → pas d'autorun."""
    import json

    plan = {
        "tickets": [
            {"id": "2.3", "status": "in_progress"},
            {"id": "2.1", "status": "blocked", "blocked_by": ["2.3"]},
        ]
    }
    plan_path = tmp_path / "plan_evolutions.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    monkeypatch.setenv("LBG_PLAN_EVOLUTIONS_JSON", str(plan_path))

    client = TestClient(app)
    created = client.post(
        "/v1/team/tasks",
        json={
            "role": "dev_game",
            "objective": "Ticket plan 2.1 gated",
            "actor_id": "test:deps",
            "approval_required": False,
            "context": {
                "plan_ticket": "2.1",
                "depends_on": ["2.3"],
                "plan_id": "PLAN_PROPOSITIONS_EVOLUTIONS",
            },
        },
    )
    assert created.status_code == 200
    task_id = created.json()["id"]

    r = client.post("/v1/team/campus/conduct", json={"dry_run": True})
    body = r.json()
    skipped = [s for s in (body.get("skipped") or []) if s.get("task_id") == task_id]
    assert skipped, body
    assert str(skipped[0].get("reason") or "").startswith("waiting_plan_deps")
    candidates = {c.get("task_id") for c in (body.get("candidates") or [])}
    assert task_id not in candidates


def test_execute_ide_cli_live_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    from team.ide_cli_workflow import execute_ide_cli_workflow
    from team.models import TeamTask

    captured: dict = {}

    def fake_dispatch(routed_to: str, **kwargs):
        captured["context"] = kwargs.get("context") or {}
        return {"ok": True, "outcome": "ok", "kind": "run_cli_agent"}

    monkeypatch.setenv("LBG_TEAM_IDE_CLI_ENABLED", "1")
    task = TeamTask(
        id="t-live",
        role="dev_studio",
        objective="LIVE patch",
        actor_id="u",
        context={"ide_cli": True},
    )
    out = execute_ide_cli_workflow(task, fake_dispatch)
    assert out["dry_run"] is False
    assert captured["context"].get("desktop_dry_run") is False
