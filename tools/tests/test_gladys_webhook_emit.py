"""Tests unitaires pour gladys_webhook_emit.py et les producteurs câblés."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

_REPO_ROOT = Path(__file__).resolve().parents[2]
_TOOLS_DIR = _REPO_ROOT / "tools"
for p in (str(_REPO_ROOT), str(_TOOLS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import claude_queue_runner as cqr  # noqa: E402
import gladys_webhook_emit as gwe  # noqa: E402
import nocturnal_gladys_auditor as nga  # noqa: E402


class GladysWebhookEmitTests(unittest.TestCase):
    def test_emit_webhook_sends_headers_and_payload(self) -> None:
        captured: dict[str, object] = {}

        def _fake_urlopen(req, timeout=2.5):
            captured["url"] = req.full_url
            captured["headers"] = {k.lower(): v for k, v in req.header_items()}
            captured["body"] = json.loads(req.data.decode("utf-8"))
            captured["timeout"] = timeout
            resp = MagicMock()
            resp.status = 200
            resp.read.return_value = b'{"ok": true, "id": "abc123", "action": "notify_slack"}'
            resp.__enter__.return_value = resp
            return resp

        with patch.object(gwe.urllib.request, "urlopen", side_effect=_fake_urlopen):
            res = gwe.emit_webhook(
                "comfyui",
                {"event": "batch_done", "status": "ok", "message": "Clip prêt"},
                hops=1,
                base_url="http://127.0.0.1:5174/api",
                token="tok_test_123",
            )

        self.assertTrue(res["ok"])
        self.assertEqual(res["id"], "abc123")
        self.assertEqual(captured["url"], "http://127.0.0.1:5174/api/webhooks/comfyui")
        headers = captured["headers"]
        assert isinstance(headers, dict)
        self.assertEqual(headers["x-gladys-hops"], "1")
        self.assertEqual(headers["x-gladys-token"], "tok_test_123")
        self.assertEqual(headers["x-webhook-token"], "tok_test_123")

    def test_emit_webhook_graceful_on_network_error(self) -> None:
        with patch.object(gwe.urllib.request, "urlopen", side_effect=OSError("Connection refused")):
            res = gwe.emit_webhook(
                "proxmox",
                {"status": "ok"},
                base_url="http://127.0.0.1:5999/api",
                token="",
            )
        self.assertFalse(res["ok"])
        self.assertIn("OSError", res["error"])

    def test_nocturnal_auditor_emits_critical_when_hub_ko(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            report = Path(td) / "AUDIT.md"

            def _fake_probe(url: str, timeout: float = 3.0):
                if "8787" in url:
                    return {"ok": False, "error": "timed out", "ms": 3000.0}
                return {"ok": True, "status": 200, "ms": 12.0, "data": {}}

            def _fake_cmd(cmd: str, cwd: str = td, timeout: int = 15):
                if "systemctl" in cmd:
                    return {"returncode": 0, "stdout": "active", "stderr": ""}
                return {"returncode": 0, "stdout": "All checks passed!", "stderr": ""}

            with (
                patch.object(nga, "REPORT_PATH", str(report)),
                patch.object(nga, "probe_http", side_effect=_fake_probe),
                patch.object(nga, "run_cmd", side_effect=_fake_cmd),
                patch.object(nga, "emit_webhook", return_value={"ok": True}) as mock_emit,
            ):
                nga.audit_round()

            self.assertTrue(report.is_file())
            mock_emit.assert_called_once()
            src, payload = mock_emit.call_args.args
            self.assertEqual(src, "nocturnal_audit")
            self.assertEqual(payload["status"], "error")
            self.assertEqual(payload["severity"], "critical")
            self.assertIn("Prime Hub Godot G5+ (.246:8787)", payload["ko_nodes"])

    def test_claude_queue_runner_emits_webhook_after_task(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            q_path = td_path / "queue.json"
            m_path = td_path / "mesures.jsonl"
            task = {"id": "t_demo", "title": "Demo task", "prompt": "Say ok"}
            q_data = {"tasks": [task]}
            q_path.write_text(json.dumps(q_data), encoding="utf-8")

            fake_proc = MagicMock(returncode=0, stdout='{"result": "ok"}', stderr="")
            with (
                patch.object(cqr, "DEFAULT_LOG_DIR", td_path / "logs"),
                patch.object(cqr.subprocess, "run", return_value=fake_proc),
                patch.object(cqr, "emit_webhook", return_value={"ok": True}) as mock_emit,
            ):
                ok = cqr.run_task(
                    task,
                    q_data,
                    q_path,
                    dry_run=False,
                    backend="110",
                    mesures_path=m_path,
                )

            self.assertTrue(ok)
            mock_emit.assert_called_once()
            src, payload = mock_emit.call_args.args
            self.assertEqual(src, "claude_queue")
            self.assertEqual(payload["event"], "job_done")
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["task_id"], "t_demo")


if __name__ == "__main__":
    unittest.main()
