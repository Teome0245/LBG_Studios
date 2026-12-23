"""HTTP bridge tests for O4 SimHumanoidHAL."""

from __future__ import annotations

import json
import threading
import urllib.request

from o4_sim.bridge_server import HumanoidBridgeServer


def _get_json(url: str) -> dict[str, object]:
    with urllib.request.urlopen(url, timeout=5) as resp:
        assert resp.status == 200
        return json.loads(resp.read().decode("utf-8"))


def _post_json(url: str, payload: dict[str, object]) -> dict[str, object]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        assert resp.status == 200
        return json.loads(resp.read().decode("utf-8"))


def test_bridge_endpoints_roundtrip() -> None:
    server = HumanoidBridgeServer(profile="full_c", host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        health = _get_json(f"{base}/health")
        assert health["ok"] is True
        assert health["profile"] == "full_c"
        assert health["dof"] == 23

        state = _get_json(f"{base}/state")
        assert state["fallen"] is False

        pose_resp = _post_json(f"{base}/pose", {"pose": "ready_arms", "step_s": 0.4})
        assert pose_resp["ok"] is True
        assert pose_resp["state"]["active_pose"] == "ready_arms"

        gest_resp = _post_json(f"{base}/gesture", {"gesture": "wave_right", "step_s": 0.4})
        assert gest_resp["ok"] is True
        assert gest_resp["state"]["active_gesture"] == "wave_right"

        look_resp = _post_json(f"{base}/look_at", {"yaw": 0.25, "pitch": -0.1, "step_s": 0.3})
        assert look_resp["ok"] is True
        assert look_resp["state"]["joints"]["neck_yaw"] != 0.0

        walk_resp = _post_json(f"{base}/walk", {"vx": 0.35, "step_s": 0.6})
        assert walk_resp["ok"] is True
        assert walk_resp["state"]["walking"] is True

        stop_resp = _post_json(f"{base}/stop", {"step_s": 0.4})
        assert stop_resp["ok"] is True
        assert stop_resp["state"]["walking"] is False

        report = _get_json(f"{base}/report")
        assert report["profile"] == "full_c"
        assert "bom_comparison" in report
    finally:
        server.shutdown()
        thread.join(timeout=3)


def test_bridge_webhook_on_fall() -> None:
    received: list[dict[str, object]] = []

    class HookHandler(BaseHTTPRequestHandler := __import__("http.server").server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            received.append(json.loads(self.rfile.read(length).decode("utf-8")))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

    from http.server import ThreadingHTTPServer

    hook_srv = ThreadingHTTPServer(("127.0.0.1", 0), HookHandler)
    hook_port = hook_srv.server_address[1]
    ht = threading.Thread(target=hook_srv.serve_forever, daemon=True)
    ht.start()

    server = HumanoidBridgeServer(
        profile="full_c",
        host="127.0.0.1",
        port=0,
        webhook_enabled=True,
        webhook_url=f"http://127.0.0.1:{hook_port}/api/webhooks/o4_humanoid",
    )
    port = server.server_address[1]
    st = threading.Thread(target=server.serve_forever, daemon=True)
    st.start()
    try:
        # Force a fall state before calling /pose so webhook emitter fires deterministically
        server.hal.fallen = True
        server.hal.ever_fallen = True
        _post_json(f"http://127.0.0.1:{port}/pose", {"pose": "stand", "step_s": 0.0})
        assert len(received) == 1
        assert received[0]["event"] == "fall_detected"
        assert received[0]["severity"] == "critical"
    finally:
        server.shutdown()
        st.join(timeout=3)
        hook_srv.shutdown()
        hook_srv.server_close()
        ht.join(timeout=3)
