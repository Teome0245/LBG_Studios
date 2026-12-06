"""Tests unitaires pour le pont Gladys ↔ Antigravity Orchestrator & Quota Relay."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
if str(_SERVER_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_SERVER_OVERLAY))

import antigravity_bridge as ab
import gladys_agent_loop as gal
import gladys_dev_tools as gdt
from route_turn import route_turn

REPO_ROOT = _SERVER_OVERLAY.parents[3]
HOOK_SCRIPT = REPO_ROOT / "tools" / "antigravity_gladys_hook.py"


class AntigravityBridgeTests(unittest.TestCase):
    def test_is_quota_error_true_and_false_positives(self) -> None:
        self.assertTrue(ab.is_quota_error("MAX_TOKEN_BUDGET_EXCEEDED", ""))
        self.assertTrue(ab.is_quota_error("ERROR", "HTTP 429 Too Many Requests"))
        self.assertTrue(ab.is_quota_error("ERROR", "RESOURCE_EXHAUSTED: Weekly limit remaining 0%"))
        self.assertTrue(ab.is_quota_error("", "Out of credits / AI credit exhausted"))
        self.assertTrue(ab.is_quota_error("", "5h limit reached"))

        self.assertFalse(ab.is_quota_error("NO_TOOL_CALL", ""))
        self.assertFalse(ab.is_quota_error("ERROR", "SyntaxError: invalid syntax in foo.py"))
        self.assertFalse(ab.is_quota_error("", "AssertionError: 1 != 2"))

    def test_record_event_lifecycle_and_anti_duplicate_relay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = str(Path(tmp) / "bridge_state.json")
            with patch.dict(os.environ, {"LBG_ANTIGRAVITY_BRIDGE_STATE": state_path, "LBG_ANTIGRAVITY_AUTO_RELAY": "1"}):
                r1 = ab.record_antigravity_event(
                    {
                        "event": "SessionStart",
                        "conversation_id": "conv-123",
                        "cwd": str(REPO_ROOT),
                        "model": "gemini-4-neon-high",
                        "last_user_input": "Corrige le bug XYZ",
                    }
                )
                self.assertTrue(r1["ok"])
                self.assertEqual(r1["status"], "active")
                self.assertFalse(r1["should_trigger_relay"])

                r2 = ab.record_antigravity_event(
                    {
                        "event": "PostToolUse",
                        "conversation_id": "conv-123",
                        "tool_name": "edit_file",
                    }
                )
                self.assertEqual(len(r2["session"]["recent_tools"]), 1)

                r3 = ab.record_antigravity_event(
                    {
                        "event": "Stop",
                        "conversation_id": "conv-123",
                        "termination_reason": "NO_TOOL_CALL",
                    }
                )
                self.assertEqual(r3["status"], "idle")
                self.assertFalse(r3["should_trigger_relay"])

                r4 = ab.record_antigravity_event(
                    {
                        "event": "Stop",
                        "conversation_id": "conv-123",
                        "termination_reason": "ERROR",
                        "error": "RESOURCE_EXHAUSTED: quota exceeded",
                    }
                )
                self.assertEqual(r4["status"], "quota_exhausted")
                self.assertTrue(r4["quota_exhausted"])
                self.assertTrue(r4["should_trigger_relay"])

                # Simuler un relais récent → anti-doublon bloque le 2e déclenchement dans les 120s
                ab._save_relay_entry(
                    {
                        "relay_id": "relay_recent",
                        "conversation_id": "conv-123",
                        "status": "running",
                        "created_epoch": __import__("time").time(),
                    }
                )
                r5 = ab.record_antigravity_event(
                    {
                        "event": "Stop",
                        "conversation_id": "conv-123",
                        "termination_reason": "ERROR",
                        "error": "429 quota",
                    }
                )
                self.assertTrue(r5["quota_exhausted"])
                self.assertFalse(r5["should_trigger_relay"])

    def test_execute_local_relay_dry_run_and_mocked_agent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "repo"
            (ws / "docs").mkdir(parents=True)
            state_path = str(Path(tmp) / "bridge_state.json")

            with patch.dict(
                os.environ,
                {
                    "LBG_WORKSPACE_ROOT": str(ws),
                    "LBG_ANTIGRAVITY_BRIDGE_STATE": state_path,
                    "LBG_GLADYS_DEV_WORKER_URL": "",
                },
            ):
                # 1. Dry run
                res_dry = asyncio.run(
                    ab.execute_local_relay(
                        task="Vérifier état dépôt",
                        conversation_id="conv-dry",
                        dry_run=True,
                    )
                )
                self.assertTrue(res_dry["ok"])
                self.assertEqual(res_dry["provider"], "dry_run")
                handoff = ws / "docs" / "RELAY_HANDOFF.md"
                self.assertTrue(handoff.is_file())
                txt = handoff.read_text(encoding="utf-8")
                self.assertIn("Status:** PENDING_REVIEW", txt)
                self.assertIn("Vérifier état dépôt", txt)

                # 2. Mocked run_gladys_dev_agent
                fake_agent_res = {
                    "ok": True,
                    "content": "Patch appliqué et tests vérifiés.",
                    "model_used": "huihui_ai/qwen3-coder-abliterated:30b",
                    "provider": "llama_server_local",
                    "tools_used": [{"tool": "read_file", "ok": True, "ms": 12.4}],
                }
                with patch.object(ab, "run_gladys_dev_agent", new=AsyncMock(return_value=fake_agent_res)):
                    res_real = asyncio.run(
                        ab.execute_local_relay(
                            task="Corriger route_turn",
                            conversation_id="conv-real",
                            git_status="M route_turn.py",
                        )
                    )
                self.assertTrue(res_real["ok"])
                self.assertEqual(res_real["provider"], "llama_server_local")
                txt2 = handoff.read_text(encoding="utf-8")
                self.assertIn("Patch appliqué et tests vérifiés.", txt2)
                self.assertIn("Status:** PENDING_REVIEW", txt2)

    def test_orchestrate_with_fallback_nominal_and_quota(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = str(Path(tmp) / "bridge_state.json")
            with patch.dict(os.environ, {"LBG_ANTIGRAVITY_BRIDGE_STATE": state_path}):
                # Chemin nominal Antigravity OK
                with patch.object(
                    ab,
                    "execute_tool_call",
                    new=AsyncMock(
                        return_value={
                            "ok": True,
                            "quota_exhausted": False,
                            "conversation_id": "agy-1",
                            "output": {"result": "done"},
                        }
                    ),
                ):
                    ok_res = asyncio.run(ab.orchestrate_with_fallback(prompt="Ajoute un test"))
                self.assertTrue(ok_res["ok"])
                self.assertEqual(ok_res["engine"], "antigravity")
                self.assertFalse(ok_res["fallback_used"])

                # Chemin quota saturé → bascule automatique sur Gladys local
                with (
                    patch.object(
                        ab,
                        "execute_tool_call",
                        new=AsyncMock(
                            return_value={
                                "ok": False,
                                "quota_exhausted": True,
                                "conversation_id": "agy-2",
                                "error": "429 RESOURCE_EXHAUSTED",
                            }
                        ),
                    ),
                    patch.object(
                        ab,
                        "execute_local_relay",
                        new=AsyncMock(return_value={"ok": True, "relay_id": "r1", "handoff_path": "docs/RELAY_HANDOFF.md"}),
                    ) as mock_relay,
                ):
                    fb_res = asyncio.run(ab.orchestrate_with_fallback(prompt="Ajoute un test"))
                self.assertTrue(fb_res["ok"])
                self.assertEqual(fb_res["engine"], "gladys_local_relay")
                self.assertTrue(fb_res["fallback_used"])
                mock_relay.assert_awaited_once()

    def test_antigravity_dev_tools_and_path_traversal_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            sess_dir = brain / "conv-abc" / ".system_generated" / "logs"
            sess_dir.mkdir(parents=True)
            tr = sess_dir / "transcript.jsonl"
            tr.write_text(
                "\n".join(
                    [
                        json.dumps({"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "<USER_REQUEST>\nFix bug\n</USER_REQUEST>"}),
                        json.dumps({"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "OK je corrige", "model": "gemini-4-neon-high"}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            ws = Path(tmp) / "ws"
            ws.mkdir()

            with patch.dict(
                os.environ,
                {"LBG_ANTIGRAVITY_BRAIN_DIR": str(brain), "LBG_WORKSPACE_ROOT": str(ws)},
            ):
                listed = asyncio.run(gdt.antigravity_list_sessions(limit=5))
                self.assertTrue(listed["ok"])
                self.assertEqual(listed["count"], 1)
                self.assertEqual(listed["sessions"][0]["last_user_input"], "Fix bug")

                read_ok = asyncio.run(gdt.antigravity_read_transcript("latest", max_entries=5))
                self.assertTrue(read_ok["ok"])
                self.assertEqual(read_ok["returned"], 2)

                # Anti path-traversal
                read_bad = asyncio.run(gdt.antigravity_read_transcript("../../etc", max_entries=5))
                self.assertFalse(read_bad["ok"])

                handoff_res = asyncio.run(
                    gdt.antigravity_write_relay_handoff(
                        summary="Résumé test",
                        objective="Objectif test",
                        conversation_id="conv-abc",
                    )
                )
                self.assertTrue(handoff_res["ok"])
                self.assertTrue((ws / "docs" / "RELAY_HANDOFF.md").is_file())

        schema_names = {entry["function"]["name"] for entry in gdt.OPENAI_TOOLS_SCHEMA}
        for name in (
            "antigravity_list_sessions",
            "antigravity_read_transcript",
            "antigravity_run_task",
            "antigravity_write_relay_handoff",
        ):
            self.assertIn(name, gdt.TOOL_DISPATCH)
            self.assertIn(name, schema_names)

    def test_hook_script_session_start_and_stop_quota(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            (ws / "docs").mkdir(parents=True)
            (ws / ".git").mkdir()

            env = {
                **os.environ,
                "LBG_GLADYS_URL": "http://127.0.0.1:9/api",
                "LBG_ANTIGRAVITY_HOOK_SPAWN_LOCAL": "0",
                "LBG_ANTIGRAVITY_HOOK_NO_THROTTLE": "1",
            }

            # 1. SessionStart sans RELAY_HANDOFF.md -> {}
            p1 = subprocess.run(
                [sys.executable, str(HOOK_SCRIPT)],
                input=json.dumps({"hookEventName": "SessionStart", "conversationId": "c1", "cwd": str(ws)}),
                capture_output=True,
                text=True,
                env=env,
                timeout=10,
                check=False,
            )
            self.assertEqual(p1.returncode, 0)
            self.assertEqual(json.loads(p1.stdout), {})

            # 2. SessionStart avec RELAY_HANDOFF.md PENDING_REVIEW -> injectSteps
            (ws / "docs" / "RELAY_HANDOFF.md").write_text("# Relay\n\n- **Status:** PENDING_REVIEW\n", encoding="utf-8")
            p2 = subprocess.run(
                [sys.executable, str(HOOK_SCRIPT)],
                input=json.dumps({"hookEventName": "SessionStart", "conversationId": "c1", "cwd": str(ws)}),
                capture_output=True,
                text=True,
                env=env,
                timeout=10,
                check=False,
            )
            self.assertEqual(p2.returncode, 0)
            out2 = json.loads(p2.stdout)
            self.assertIn("injectSteps", out2)
            self.assertIn("RELAY_HANDOFF.md", out2["injectSteps"][0]["systemMessage"]["systemMessage"])

            # 3. Stop avec erreur quota (même si Gladys injoignable -> exit 0 + allow)
            p3 = subprocess.run(
                [sys.executable, str(HOOK_SCRIPT)],
                input=json.dumps(
                    {
                        "hookEventName": "Stop",
                        "conversationId": "c1",
                        "cwd": str(ws),
                        "terminationReason": "ERROR",
                        "error": "RESOURCE_EXHAUSTED: Weekly limit remaining 0%",
                        "no_local_spawn": True,
                    }
                ),
                capture_output=True,
                text=True,
                env=env,
                timeout=10,
                check=False,
            )
            self.assertEqual(p3.returncode, 0)
            self.assertEqual(json.loads(p3.stdout), {"decision": "allow"})

    def test_route_turn_and_agent_loop_triggers(self) -> None:
        for phrase in (
            "Prends le relais d'Antigravity sur la tâche en cours",
            "Suis Antigravity et lis le dernier transcript",
            "Orchestre Antigravity pour corriger ce test",
            "Lis docs/RELAY_HANDOFF.md",
        ):
            self.assertEqual(route_turn(phrase, has_pending=False), "dev_agent", phrase)
            self.assertTrue(gal.is_gladys_dev_agent_request(phrase), phrase)

    def test_get_bridge_status_detects_markdown_bold_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = str(Path(tmp) / "bridge_state.json")
            with (
                patch.dict(os.environ, {"LBG_ANTIGRAVITY_BRIDGE_STATE": state_path}),
                patch.object(
                    ab,
                    "execute_tool_call",
                    new=AsyncMock(
                        return_value={
                            "ok": True,
                            "content": "1: # Relay Handoff\n3: - **Status:** PENDING_REVIEW\n",
                        }
                    ),
                ),
                patch.object(
                    ab,
                    "_probe_backend",
                    new=AsyncMock(return_value={"ok": False, "error": "mocked"}),
                ),
            ):
                status = asyncio.run(ab.get_bridge_status())
            self.assertTrue(status["ok"])
            self.assertTrue(status["handoff"]["exists"])
            self.assertEqual(status["handoff"]["status"], "PENDING_REVIEW")

    def test_tools_subset_filters_openai_schema(self) -> None:
        captured_payloads: list[dict] = []

        async def _fake_post(_self, url: str, json: dict | None = None, **kwargs):
            captured_payloads.append(json or {})
            r = MagicMock(status_code=200)
            r.json.return_value = {
                "choices": [{"message": {"role": "assistant", "content": "OK", "tool_calls": []}}]
            }
            return r

        with (
            patch("httpx.AsyncClient.post", new=_fake_post),
            patch.dict(os.environ, {"LBG_GLADYS_TURBO_ENABLED": "0"}),
        ):
            res = asyncio.run(
                gal.run_gladys_dev_agent(
                    "Résume git status",
                    tools_subset=ab.RELAY_CORE_TOOLS,
                    system_prompt_override=ab.RELAY_COMPACT_SYSTEM_PROMPT,
                )
            )
        self.assertTrue(res["ok"])
        self.assertEqual(len(captured_payloads), 1)
        sent_tools = [t["function"]["name"] for t in captured_payloads[0]["tools"]]
        self.assertEqual(set(sent_tools), set(ab.RELAY_CORE_TOOLS))
        self.assertEqual(len(sent_tools), len(ab.RELAY_CORE_TOOLS))
        self.assertEqual(captured_payloads[0]["messages"][0]["content"], ab.RELAY_COMPACT_SYSTEM_PROMPT)

    def test_notify_slack_best_effort(self) -> None:
        with patch.dict(os.environ, {"LBG_SLACK_WEBHOOK_OPS": "", "LBG_ANTIGRAVITY_NOTIFY_SLACK": "1"}):
            self.assertFalse(asyncio.run(ab.notify_slack_best_effort("Titre", "Message")))

        posted: list[tuple[str, dict]] = []

        async def _fake_post(_self, url: str, json: dict | None = None, **kwargs):
            posted.append((url, json or {}))
            return MagicMock(status_code=200)

        with (
            patch("httpx.AsyncClient.post", new=_fake_post),
            patch.dict(
                os.environ,
                {
                    "LBG_SLACK_WEBHOOK_OPS": "https://hooks.slack.com/services/T00/B00/XXX",
                    "LBG_ANTIGRAVITY_NOTIFY_SLACK": "1",
                },
            ),
        ):
            ok = asyncio.run(ab.notify_slack_best_effort("Quota saturé", "Relais local lancé", level="warning"))
        self.assertTrue(ok)
        self.assertEqual(len(posted), 1)
        self.assertIn("https://hooks.slack.com/services/T00/B00/XXX", posted[0][0])
        self.assertIn("*Quota saturé*", posted[0][1]["text"])
        self.assertIn("Relais local lancé", posted[0][1]["text"])

    def test_global_anti_storm_dedup_across_distinct_conversations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = str(Path(tmp) / "bridge_state.json")
            with patch.dict(
                os.environ,
                {
                    "LBG_ANTIGRAVITY_BRIDGE_STATE": state_path,
                    "LBG_ANTIGRAVITY_AUTO_RELAY": "1",
                    "LBG_ANTIGRAVITY_GLOBAL_DEDUP_S": "45",
                },
            ):
                r1 = ab.record_antigravity_event(
                    {
                        "event": "Stop",
                        "conversation_id": "conv-A",
                        "termination_reason": "ERROR",
                        "error": "RESOURCE_EXHAUSTED: quota",
                    }
                )
                self.assertTrue(r1["should_trigger_relay"])
                ab._save_relay_entry(
                    {
                        "relay_id": "relay_A",
                        "conversation_id": "conv-A",
                        "status": "done",
                        "created_epoch": __import__("time").time(),
                    }
                )
                # Même une autre conversation conv-B dans les 45 s ne relance pas de tempête
                r2 = ab.record_antigravity_event(
                    {
                        "event": "Stop",
                        "conversation_id": "conv-B",
                        "termination_reason": "ERROR",
                        "error": "429 quota",
                    }
                )
                self.assertTrue(r2["quota_exhausted"])
                self.assertFalse(r2["should_trigger_relay"])

    def test_execute_local_relay_exposes_interactive_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "repo"
            (ws / "docs").mkdir(parents=True)
            state_path = str(Path(tmp) / "bridge_state.json")
            with patch.dict(
                os.environ,
                {
                    "LBG_WORKSPACE_ROOT": str(ws),
                    "LBG_ANTIGRAVITY_BRIDGE_STATE": state_path,
                    "LBG_GLADYS_DEV_WORKER_URL": "",
                    "LBG_COMPAGNON_PUBLIC_URL": "http://192.168.0.100:5174",
                },
            ):
                res = asyncio.run(
                    ab.execute_local_relay(
                        task="Test interactif",
                        conversation_id="conv-interactive-99",
                        dry_run=True,
                    )
                )
            self.assertTrue(res["ok"])
            self.assertEqual(res["interactive_conversation_id"], ab.build_relay_conversation_id("conv-interactive-99"))
            self.assertIn("http://192.168.0.100:5174/?conversation=relay_", res["interactive_url"])

    def test_get_bridge_status_probes_openai_turbo_8085(self) -> None:
        seen_probes: list[tuple[str, str]] = []

        async def _fake_probe(url: str, *, kind: str) -> dict:
            seen_probes.append((url, kind))
            return {"ok": True, "url": url, "kind": kind, "models": ["huihui_ai/gemma-4-abliterated:E4b-qat"]}

        with tempfile.TemporaryDirectory() as tmp:
            state_path = str(Path(tmp) / "bridge_state.json")
            with (
                patch.dict(
                    os.environ,
                    {
                        "LBG_ANTIGRAVITY_BRIDGE_STATE": state_path,
                        "LBG_OLLAMA_TURBO_URL": "http://192.168.0.10:8085/v1",
                    },
                ),
                patch.object(ab, "_probe_backend", side_effect=_fake_probe),
            ):
                st = asyncio.run(ab.get_bridge_status())
        self.assertTrue(st["ok"])
        self.assertEqual(st["backends"]["turbo_10"]["kind"], "openai")
        self.assertIn(("http://192.168.0.10:8085/v1/models", "openai"), seen_probes)


if __name__ == "__main__":
    unittest.main()
