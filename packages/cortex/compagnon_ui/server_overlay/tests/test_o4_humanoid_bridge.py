"""Tests unitaires et d'intégration du pont O4 humanoïde côté Gladys (Lot 3)."""

from __future__ import annotations

import asyncio
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

OVERLAY_DIR = Path(__file__).resolve().parents[1]
if str(OVERLAY_DIR) not in sys.path:
    sys.path.insert(0, str(OVERLAY_DIR))

import gladys_agent_loop as gal
import gladys_dev_tools as gdt
import route_turn as rt
import webhook_spool as ws


def test_webhook_spool_classifies_o4_humanoid_events() -> None:
    fall = ws.classify_webhook_event("o4_humanoid", {"event": "fall_detected", "message": "LBG-H1 tombé"})
    assert fall["severity"] == "critical"
    assert fall["action"] == "wake_gladys"
    assert fall["status"] == "fallen"

    sat = ws.classify_webhook_event("o4_humanoid", {"event": "torque_saturation", "message": "knee_pitch > 20 steps"})
    assert sat["severity"] == "warning"
    assert sat["action"] == "notify_slack"

    done = ws.classify_webhook_event("o4_humanoid", {"event": "walk_done", "message": "marche 6s OK"})
    assert done["severity"] == "info"
    assert done["action"] == "log_only"


def test_o4_tool_registration_routing_and_no_confirm() -> None:
    assert "o4_humanoid_control" in gdt.TOOL_DISPATCH
    assert gdt.TOOL_CATEGORIES["o4_humanoid_control"] == "robotics_o4"
    schema_names = [s["function"]["name"] for s in gdt.OPENAI_TOOLS_SCHEMA]
    assert "o4_humanoid_control" in schema_names

    selected = gal.select_tools_for_prompt("Fais saluer l'humanoïde O4 LBG-H1")
    assert "o4_humanoid_control" in selected
    assert gal.requires_confirmation("o4_humanoid_control", {"action": "walk"}) is False
    assert rt._DEV_AGENT_TRIGGERS_RE.search("Fais marcher le robot simulé LBG-H1")


def test_o4_humanoid_control_invalid_and_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    bad = asyncio.run(gdt.o4_humanoid_control(action="explode"))
    assert bad["ok"] is False
    assert bad["error"] == "invalid_action"

    monkeypatch.setenv("LBG_O4_BRIDGE_URL", "http://127.0.0.1:1")
    offline = asyncio.run(gdt.o4_humanoid_control(action="status"))
    assert offline["ok"] is False
    assert offline["reachable"] is False


def test_o4_humanoid_control_roundtrip_mock_bridge(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, str, dict[str, Any]]] = []

    class MockHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send(self, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            seen.append(("GET", self.path, {}))
            self._send({"ok": True, "path": self.path, "profile": "full_c"})

        def do_POST(self) -> None:  # noqa: N802
            n = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
            seen.append(("POST", self.path, data))
            self._send({"ok": True, "path": self.path, "echo": data})

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    monkeypatch.setenv("LBG_O4_BRIDGE_URL", f"http://127.0.0.1:{port}")
    try:
        assert asyncio.run(gdt.o4_humanoid_control(action="health"))["ok"] is True
        assert asyncio.run(gdt.o4_humanoid_control(action="status"))["ok"] is True
        assert asyncio.run(gdt.o4_humanoid_control(action="report"))["ok"] is True
        assert asyncio.run(gdt.o4_humanoid_control(action="pose", pose="squat"))["echo"]["pose"] == "squat"
        assert asyncio.run(gdt.o4_humanoid_control(action="gesture", gesture="wave_right"))["echo"]["gesture"] == "wave_right"
        assert asyncio.run(gdt.o4_humanoid_control(action="look_at", yaw=0.2, pitch=-0.1))["echo"]["yaw"] == 0.2
        assert asyncio.run(gdt.o4_humanoid_control(action="walk", vx=0.35, step_s=1.0))["echo"]["vx"] == 0.35
        assert asyncio.run(gdt.o4_humanoid_control(action="stop", step_s=0.5))["ok"] is True
    finally:
        httpd.shutdown()
        httpd.server_close()
        t.join(timeout=3)

    paths = [(m, p) for m, p, _d in seen]
    assert paths == [
        ("GET", "/health"),
        ("GET", "/state"),
        ("GET", "/report"),
        ("POST", "/pose"),
        ("POST", "/gesture"),
        ("POST", "/look_at"),
        ("POST", "/walk"),
        ("POST", "/stop"),
    ]
