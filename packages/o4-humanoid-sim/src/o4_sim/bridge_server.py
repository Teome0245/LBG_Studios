"""HTTP bridge server exposing SimHumanoidHAL + optional 0-LLM webhook emission to Gladys."""

from __future__ import annotations

import argparse
import io
import json
import os
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from o4_sim.controller import list_gestures, list_poses
from o4_sim.hal import SimHumanoidHAL
from o4_sim.profiles import list_profiles
from o4_sim.renderer import render_camera_image

DEFAULT_WEBHOOK_URL = "http://192.168.0.100:5174/api/webhooks/o4_humanoid"


def emit_o4_webhook(
    event: str,
    severity: str,
    detail: str,
    metrics: dict[str, object] | None = None,
    *,
    webhook_url: str | None = None,
    token: str | None = None,
    timeout_s: float = 2.0,
) -> dict[str, object]:
    """Best-effort 0-LLM webhook emitter toward Gladys (.100:5174/api/webhooks/o4_humanoid)."""
    url = (webhook_url or os.getenv("LBG_O4_WEBHOOK_URL") or DEFAULT_WEBHOOK_URL).strip()
    eff_token = (
        token
        if token is not None
        else (os.getenv("LBG_WEBHOOK_TOKEN") or os.getenv("LBG_GLADYS_DEV_TOKEN") or "").strip()
    )
    payload: dict[str, object] = {
        "event": event,
        "severity": severity,
        "status": "fallen" if event == "fall_detected" else ("warning" if severity == "warning" else "ok"),
        "message": detail,
        "metrics": metrics or {},
    }
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Gladys-Hops": "0",
    }
    if eff_token:
        headers["X-Gladys-Token"] = eff_token
        headers["X-Webhook-Token"] = eff_token
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return {"ok": 200 <= resp.status < 300, "status": resp.status}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


class HumanoidBridgeServer:
    """Thread-safe HTTP wrapper around SimHumanoidHAL."""

    def __init__(
        self,
        profile: str = "full_c",
        host: str = "127.0.0.1",
        port: int = 8099,
        *,
        webhook_enabled: bool = False,
        webhook_url: str | None = None,
    ) -> None:
        self.hal = SimHumanoidHAL(profile)
        self.lock = threading.Lock()
        self.host = host
        self.port = port
        self.webhook_enabled = bool(webhook_enabled)
        self.webhook_url = webhook_url
        self._notified_fall = False
        self._notified_sat = False

        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_json(self, code: int, payload: dict[str, object]) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _send_png(self, png_bytes: bytes) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png_bytes)))
                self.end_headers()
                self.wfile.write(png_bytes)

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length") or 0)
                if length <= 0:
                    return {}
                raw = self.rfile.read(length)
                return json.loads(raw.decode("utf-8"))

            def _check_webhooks(self) -> None:
                if not outer.webhook_enabled:
                    return
                if outer.hal.fallen and not outer._notified_fall:
                    outer._notified_fall = True
                    emit_o4_webhook(
                        "fall_detected",
                        "critical",
                        f"{outer.hal.profile.label} tombé à t={outer.hal.data.time:.2f}s",
                        {"profile": outer.hal.profile.name, "pelvis_z_m": round(outer.hal._get_pelvis_z(), 4)},
                        webhook_url=outer.webhook_url,
                    )
                if not outer._notified_sat:
                    stats = outer.hal.profiler.summary()
                    sat_joints = [k for k, v in stats.items() if int(v["saturated_steps"]) > 20]
                    if sat_joints:
                        outer._notified_sat = True
                        emit_o4_webhook(
                            "torque_saturation",
                            "warning",
                            f"Saturation couple (>20 pas) sur {', '.join(sat_joints[:4])}",
                            {"profile": outer.hal.profile.name, "joints": sat_joints},
                            webhook_url=outer.webhook_url,
                        )

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/health":
                    with outer.lock:
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "profile": outer.hal.profile.name,
                                "dof": outer.hal.profile.dof,
                                "poses": list_poses(),
                                "gestures": list_gestures(),
                                "walking": outer.hal.controller.walking,
                                "fallen": outer.hal.fallen,
                                "webhook_enabled": outer.webhook_enabled,
                            },
                        )
                    return
                if self.path == "/state":
                    with outer.lock:
                        self._send_json(200, outer.hal.get_state())
                    return
                if self.path == "/report":
                    with outer.lock:
                        self._send_json(200, outer.hal.get_torque_report())
                    return
                if self.path == "/snapshot.png":
                    try:
                        with outer.lock:
                            img = render_camera_image(outer.hal.model, outer.hal.data, "studio_iso")
                        buf = io.BytesIO()
                        img.save(buf, format="PNG")
                        self._send_png(buf.getvalue())
                    except Exception as exc:
                        self._send_json(503, {"ok": False, "error": f"Rendu indisponible: {exc}"})
                    return
                self._send_json(404, {"ok": False, "error": f"Unknown route: {self.path}"})

            def do_POST(self) -> None:  # noqa: N802
                try:
                    data = self._read_json()
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": f"Invalid JSON: {exc}"})
                    return

                try:
                    with outer.lock:
                        if self.path == "/pose":
                            pose = str(data.get("pose", "")).strip()
                            transition_s = float(data.get("transition_s", 0.65))
                            step_s = float(data.get("step_s", 0.5))
                            outer.hal.set_pose(pose, transition_s=transition_s)
                            if step_s > 0:
                                outer.hal.run_for(step_s)
                            self._check_webhooks()
                            self._send_json(200, {"ok": True, "state": outer.hal.get_state()})
                            return
                        if self.path == "/gesture":
                            gesture = str(data.get("gesture", "")).strip()
                            step_s = float(data.get("step_s", 0.5))
                            outer.hal.set_gesture(gesture)
                            if step_s > 0:
                                outer.hal.run_for(step_s)
                            self._check_webhooks()
                            self._send_json(200, {"ok": True, "state": outer.hal.get_state()})
                            return
                        if self.path == "/look_at":
                            yaw = float(data.get("yaw", 0.0))
                            pitch = float(data.get("pitch", 0.0))
                            step_s = float(data.get("step_s", 0.25))
                            outer.hal.look_at(yaw, pitch)
                            if step_s > 0:
                                outer.hal.run_for(step_s)
                            self._check_webhooks()
                            self._send_json(200, {"ok": True, "state": outer.hal.get_state()})
                            return
                        if self.path == "/walk":
                            vx = float(data.get("vx", 0.35))
                            yaw_rate = float(data.get("yaw_rate", 0.0))
                            step_s = float(data.get("step_s", 1.0))
                            outer.hal.start_walk(vx=vx, yaw_rate=yaw_rate)
                            if step_s > 0:
                                outer.hal.run_for(step_s)
                            self._check_webhooks()
                            self._send_json(200, {"ok": True, "state": outer.hal.get_state()})
                            return
                        if self.path == "/stop":
                            step_s = float(data.get("step_s", 0.6))
                            outer.hal.stop_walk(transition_s=max(0.2, step_s))
                            if step_s > 0:
                                outer.hal.run_for(step_s)
                            self._check_webhooks()
                            self._send_json(200, {"ok": True, "state": outer.hal.get_state()})
                            return
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                    return

                self._send_json(404, {"ok": False, "error": f"Unknown route: {self.path}"})

        self.httpd = ThreadingHTTPServer((self.host, self.port), Handler)
        self.server_address = self.httpd.server_address

    def serve_forever(self) -> None:
        self.httpd.serve_forever()

    def shutdown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="O4 Humanoid HAL HTTP bridge server")
    parser.add_argument("--profile", default="full_c", choices=list_profiles())
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument("--webhook", action="store_true", help="Active l'émission webhook 0-LLM vers Gladys")
    parser.add_argument("--webhook-url", default=None, help="URL webhook cible (override LBG_O4_WEBHOOK_URL)")
    args = parser.parse_args(argv)

    server = HumanoidBridgeServer(
        profile=args.profile,
        host=args.host,
        port=args.port,
        webhook_enabled=args.webhook,
        webhook_url=args.webhook_url,
    )
    print(f"[o4_bridge] Listening on http://{args.host}:{args.port} (profile={args.profile}, webhook={args.webhook})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
