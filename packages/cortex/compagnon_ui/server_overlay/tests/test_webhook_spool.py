"""Tests unitaires pour webhook_spool.py (spool webhooks 0-LLM, anti-boucle, redaction, rotation)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
if str(_SERVER_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_SERVER_OVERLAY))

import webhook_spool as ws


class WebhookSpoolTests(unittest.TestCase):
    def test_classification_and_ingestion_0llm(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spool = Path(td) / "spool.jsonl"

            r_comfy = ws.ingest_webhook(
                "comfyui",
                {"event": "batch_done", "message": "Clip 15s terminé"},
                dry_run=True,
                spool_path=spool,
            )
            self.assertTrue(r_comfy["ok"])
            self.assertEqual(r_comfy["severity"], "info")
            self.assertEqual(r_comfy["action"], "notify_slack")
            self.assertEqual(r_comfy["next_hops"], 1)

            r_err = ws.ingest_webhook(
                "prime_hub",
                {"status": "error", "message": "SQLite verrouillée sur .246"},
                dry_run=True,
                spool_path=spool,
            )
            self.assertTrue(r_err["ok"])
            self.assertEqual(r_err["severity"], "critical")
            self.assertEqual(r_err["action"], "wake_gladys")

            r_cd = ws.ingest_webhook(
                "changedetection",
                {"url": "https://github.com/ggml-org/llama.cpp/releases"},
                dry_run=True,
                spool_path=spool,
            )
            self.assertTrue(r_cd["ok"])
            self.assertEqual(r_cd["action"], "notify_slack")

            r_hb = ws.ingest_webhook(
                "proxmox",
                {"status": "ok", "message": "heartbeat"},
                dry_run=True,
                spool_path=spool,
            )
            self.assertTrue(r_hb["ok"])
            self.assertEqual(r_hb["severity"], "info")
            self.assertEqual(r_hb["action"], "log_only")

            events_all = ws.list_recent_events(limit=10, spool_path=spool)
            self.assertEqual(len(events_all), 4)
            self.assertEqual(events_all[0]["source"], "proxmox")

            events_hub = ws.list_recent_events(limit=10, source="prime_hub", spool_path=spool)
            self.assertEqual(len(events_hub), 1)
            self.assertEqual(events_hub[0]["action"], "wake_gladys")

            stats = ws.get_spool_stats(spool_path=spool)
            self.assertEqual(stats["total"], 4)
            self.assertEqual(stats["by_action"]["notify_slack"], 2)
            self.assertEqual(stats["by_action"]["wake_gladys"], 1)
            self.assertEqual(stats["by_action"]["log_only"], 1)

    def test_max_hops_guard_blocks_loops(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spool = Path(td) / "spool.jsonl"
            res = ws.ingest_webhook(
                "comfyui",
                {"event": "batch_done"},
                hops=ws.MAX_HOPS,
                spool_path=spool,
            )
            self.assertFalse(res["ok"])
            self.assertTrue(res["rejected"])
            self.assertEqual(res["reason"], "max_hops_exceeded")
            self.assertFalse(spool.exists())

    def test_invalid_source_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spool = Path(td) / "spool.jsonl"
            for bad in ("../bad", "foo/bar", "UPPER", "", "a b"):
                res = ws.ingest_webhook(bad, {"status": "ok"}, spool_path=spool)
                self.assertFalse(res["ok"])
                self.assertEqual(res["reason"], "invalid_source")
            self.assertFalse(spool.exists())

    def test_secrets_redacted_in_summary_and_preview(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spool = Path(td) / "spool.jsonl"
            res = ws.ingest_webhook(
                "ci_runner",
                {
                    "status": "error",
                    "message": "Echec upload avec token=sk-proj_1234567890abcdef1234",
                    "api_key": "ghp_1234567890abcdef1234567890",
                },
                dry_run=True,
                spool_path=spool,
            )
            self.assertTrue(res["ok"])
            self.assertNotIn("sk-proj_1234567890abcdef1234", res["summary"])
            self.assertNotIn("sk-proj_1234567890abcdef1234", res["payload_preview"])
            self.assertNotIn("ghp_1234567890abcdef1234567890", res["payload_preview"])

    def test_spool_rotation_caps_at_max_events(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spool = Path(td) / "spool.jsonl"
            with patch.object(ws, "MAX_SPOOL_EVENTS", 5):
                for i in range(8):
                    r = ws.ingest_webhook(
                        "heartbeat",
                        {"status": "ok", "seq": i},
                        dry_run=True,
                        spool_path=spool,
                    )
                    self.assertTrue(r["ok"])
                stats = ws.get_spool_stats(spool_path=spool)
                self.assertEqual(stats["total"], 5)
                recent = ws.list_recent_events(limit=10, spool_path=spool)
                self.assertEqual(len(recent), 5)
                self.assertIn('"seq": 7', recent[0]["payload_preview"])
                self.assertIn('"seq": 3', recent[-1]["payload_preview"])

    def test_verify_webhook_token_env_override(self) -> None:
        with patch.dict(os.environ, {"LBG_WEBHOOK_TOKEN": "super_secret_hook_token"}, clear=False):
            self.assertTrue(ws.verify_webhook_token("super_secret_hook_token", client_host="10.0.0.5"))
            self.assertFalse(ws.verify_webhook_token("wrong", client_host="127.0.0.1"))


if __name__ == "__main__":
    unittest.main()
