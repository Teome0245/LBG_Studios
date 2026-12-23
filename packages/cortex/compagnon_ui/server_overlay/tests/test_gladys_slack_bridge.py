"""Tests unitaires pour le daemon collaborateur Slack Lia / Gladys (tools/gladys_slack_bridge.py)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[5]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import gladys_slack_bridge as gsb


class GladysSlackBridgeTests(unittest.TestCase):
    def test_parse_slack_command_dm_vs_channel(self) -> None:
        # En DM : commandes directes + conversation libre
        self.assertEqual(gsb.parse_slack_command("agy status", is_dm=True), {"cmd": "status", "arg": ""})
        self.assertEqual(gsb.parse_slack_command("status", is_dm=True), {"cmd": "status", "arg": ""})
        self.assertEqual(gsb.parse_slack_command("agy relay Vérifie le worker", is_dm=True), {"cmd": "relay", "arg": "Vérifie le worker"})
        self.assertEqual(gsb.parse_slack_command("run Corrige foo.py", is_dm=True), {"cmd": "orchestrate", "arg": "Corrige foo.py"})
        self.assertEqual(gsb.parse_slack_command("handoff", is_dm=True), {"cmd": "handoff", "arg": ""})
        self.assertEqual(gsb.parse_slack_command("ack", is_dm=True), {"cmd": "ack", "arg": ""})
        self.assertEqual(gsb.parse_slack_command("Salut Lia, quoi de neuf ?", is_dm=True), {"cmd": "ask", "arg": "Salut Lia, quoi de neuf ?"})
        self.assertEqual(gsb.parse_slack_command("<@U0BTPLTV4SU> dis-moi l'état du GPU", is_dm=True), {"cmd": "ask", "arg": "dis-moi l'état du GPU"})

        # Dans #lbg-ops : préfixes agy / gladys / lia uniquement, jamais les commandes HITL ni le bavardage
        self.assertIsNone(gsb.parse_slack_command("approve abc123", is_dm=False))
        self.assertIsNone(gsb.parse_slack_command("reject abc123", is_dm=False))
        self.assertIsNone(gsb.parse_slack_command("Quelqu'un a vérifié la prod ?", is_dm=False))
        self.assertEqual(gsb.parse_slack_command("agy status", is_dm=False), {"cmd": "status", "arg": ""})
        self.assertEqual(gsb.parse_slack_command("gladys fais un point", is_dm=False), {"cmd": "ask", "arg": "fais un point"})
        self.assertEqual(gsb.parse_slack_command("Lia: ack", is_dm=False), {"cmd": "ack", "arg": ""})

    def test_bootstrap_allowlist_and_bot_ignore(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "slack_state.json"
            cfg = {
                "bot_token": "xoxb-test",
                "allowlist": ["U_STEVE"],
                "channel_ops": "C_OPS",
                "dm_channel": "D_DM",
                "gladys_url": "http://127.0.0.1:9/api",
                "gladys_token": "",
                "poll_s": 4.0,
                "state_path": state_path,
            }

            # 1er passage = bootstrap (mémorise ts sans répondre aux anciens messages)
            with patch.object(
                gsb,
                "slack_api",
                side_effect=lambda method, tok, payload=None, **kw: {
                    "ok": True,
                    "messages": [{"ts": "100.0001", "user": "U_STEVE", "text": "ancien message"}],
                }
                if method == "conversations.history"
                else {"ok": True},
            ):
                r_boot = gsb.process_once(cfg)
            self.assertTrue(r_boot["ok"])
            self.assertEqual(r_boot["handled"], 0)
            self.assertEqual(set(r_boot["bootstrapped"]), {"D_DM", "C_OPS"})

            # 2e passage : un message bot + un intrus hors allowlist + un message autorisé
            posted: list[dict] = []

            def _fake_slack(method: str, tok: str, payload: dict | None = None, **kw):
                payload = payload or {}
                if method == "conversations.history":
                    if payload.get("channel") == "D_DM":
                        return {
                            "ok": True,
                            "messages": [
                                {"ts": "103.0001", "user": "U_STEVE", "text": "status"},
                                {"ts": "102.0001", "user": "U_INTRUS", "text": "agy relay hack"},
                                {"ts": "101.0001", "bot_id": "B01", "text": "bot msg"},
                            ],
                        }
                    return {"ok": True, "messages": []}
                if method == "chat.postMessage":
                    posted.append(payload)
                    return {"ok": True, "ts": "104.0001"}
                return {"ok": True}

            with (
                patch.object(gsb, "slack_api", side_effect=_fake_slack),
                patch.object(
                    gsb,
                    "http_json",
                    return_value={
                        "ok": True,
                        "sessions_count": 1,
                        "handoff": {"status": "REVIEWED"},
                        "backends": {"turbo_10": {"ok": True}, "heavy_110": {"ok": True}, "light_111": {"ok": True}},
                        "sessions": [{"conversation_id": "conv-1234", "status": "idle", "model": "gemini-4"}],
                    },
                ),
            ):
                r2 = gsb.process_once(cfg)
            self.assertTrue(r2["ok"])
            self.assertEqual(r2["handled"], 1)
            self.assertEqual(len(posted), 1)
            self.assertEqual(posted[0]["channel"], "D_DM")
            self.assertNotIn("thread_ts", posted[0])
            self.assertIn("État Gladys ↔ Antigravity", posted[0]["text"])
            self.assertIn("REVIEWED", posted[0]["text"])

    def test_handoff_read_ack_and_ask_formatting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "docs").mkdir()
            (ws / "docs" / "RELAY_HANDOFF.md").write_text(
                "# Relay Handoff\n\n- **Status:** PENDING_REVIEW\n",
                encoding="utf-8",
            )
            txt = gsb.read_handoff_text(ws)
            self.assertIn("PENDING_REVIEW", txt)
            ack_msg = gsb.ack_handoff_file(ws)
            self.assertIn("REVIEWED", ack_msg)
            self.assertIn("Status:** REVIEWED", (ws / "docs" / "RELAY_HANDOFF.md").read_text(encoding="utf-8"))

        self.assertEqual(gsb.format_ask_reply({"response": {"content": "Salut Stève !"}}), "Salut Stève !")

    def test_poll_antigravity_relays_bootstrap_and_dm_notifications(self) -> None:
        cfg = {
            "bot_token": "xoxb-test",
            "allowlist": ["U_STEVE"],
            "dm_channel": "D_DM",
            "gladys_url": "http://192.168.0.100:5174/api",
        }
        state: dict = {"channels": {}}
        posted: list[dict] = []

        def _fake_slack(method: str, token: str, payload: dict | None = None):
            if method == "chat.postMessage":
                posted.append(payload or {})
            return {"ok": True}

        # 1. Bootstrap : ne doit rien envoyer sur l'historique existant
        with (
            patch.object(gsb, "slack_api", side_effect=_fake_slack),
            patch.object(
                gsb,
                "http_json",
                return_value={
                    "ok": True,
                    "recent_relays": [
                        {"relay_id": "relay_old", "status": "done", "task": "Ancien relais"}
                    ],
                },
            ),
        ):
            n0 = gsb.poll_antigravity_relays(cfg, state, now_ts=100.0)
        self.assertEqual(n0, 0)
        self.assertEqual(len(posted), 0)
        self.assertEqual(state["seen_relay_states"]["relay_old"], "done")

        # 2. Nouveau relais running → 1 DM avec lien Compagnon
        with (
            patch.object(gsb, "slack_api", side_effect=_fake_slack),
            patch.object(
                gsb,
                "http_json",
                return_value={
                    "ok": True,
                    "recent_relays": [
                        {
                            "relay_id": "relay_new",
                            "status": "running",
                            "task": "Finaliser correctif routeur",
                            "interactive_url": "http://192.168.0.100:5174/?conversation=relay_conv",
                        }
                    ],
                },
            ),
        ):
            n1 = gsb.poll_antigravity_relays(cfg, state, now_ts=120.0)
            # Appel immédiat dans la même fenêtre → pas de doublon
            n2 = gsb.poll_antigravity_relays(cfg, state, now_ts=125.0)
        self.assertEqual(n1, 1)
        self.assertEqual(n2, 0)
        self.assertEqual(len(posted), 1)
        self.assertIn("Quota Antigravity saturé", posted[0]["text"])
        self.assertIn("http://192.168.0.100:5174/?conversation=relay_conv", posted[0]["text"])

        # 3. Passage à done → 1 DM de synthèse
        with (
            patch.object(gsb, "slack_api", side_effect=_fake_slack),
            patch.object(
                gsb,
                "http_json",
                return_value={
                    "ok": True,
                    "recent_relays": [
                        {
                            "relay_id": "relay_new",
                            "status": "done",
                            "model": "qwen3-coder-30b",
                            "summary": "Tests verts 10/10.",
                            "interactive_url": "http://192.168.0.100:5174/?conversation=relay_conv",
                        }
                    ],
                },
            ),
        ):
            n3 = gsb.poll_antigravity_relays(cfg, state, now_ts=140.0)
        self.assertEqual(n3, 1)
        self.assertEqual(len(posted), 2)
        self.assertIn("Relais local Gladys `done`", posted[1]["text"])
        self.assertIn("Tests verts 10/10.", posted[1]["text"])

    def test_deploy_commands_parsing_and_execution(self) -> None:
        # En DM : direct
        self.assertEqual(gsb.parse_slack_command("deploys", is_dm=True), {"cmd": "deploy_list", "arg": ""})
        self.assertEqual(
            gsb.parse_slack_command("deploy deploy_noel_day1_code", is_dm=True),
            {"cmd": "deploy_approve", "arg": "deploy_noel_day1_code"},
        )
        self.assertEqual(
            gsb.parse_slack_command("valider deploy deploy_noel_day1_code", is_dm=True),
            {"cmd": "deploy_approve", "arg": "deploy_noel_day1_code"},
        )
        self.assertEqual(
            gsb.parse_slack_command("refuser deploy deploy_noel_day1_code", is_dm=True),
            {"cmd": "deploy_reject", "arg": "deploy_noel_day1_code"},
        )

        # En #lbg-ops : préfixe requis, jamais de capture sans préfixe
        self.assertIsNone(gsb.parse_slack_command("deploy deploy_noel_day1_code", is_dm=False))
        self.assertIsNone(gsb.parse_slack_command("refuser deploy deploy_noel_day1_code", is_dm=False))
        self.assertEqual(
            gsb.parse_slack_command("gladys deploy deploy_noel_day1_code", is_dm=False),
            {"cmd": "deploy_approve", "arg": "deploy_noel_day1_code"},
        )
        self.assertEqual(
            gsb.parse_slack_command("agy refuser deploy deploy_noel_day1_code", is_dm=False),
            {"cmd": "deploy_reject", "arg": "deploy_noel_day1_code"},
        )

        cfg = {
            "bot_token": "xoxb-test",
            "gladys_url": "http://127.0.0.1:9/api",
            "gladys_token": "",
        }
        posted: list[dict] = []
        with patch.object(gsb.nsdg, "format_pending_deploys", return_value="LIST_OK"):
            out = gsb.execute_parsed_command(
                {"cmd": "deploy_list", "arg": ""},
                cfg=cfg,
                user_id="U_STEVE",
                channel="D_DM",
                thread_ts=None,
            )
            self.assertEqual(out, "LIST_OK")

        with (
            patch.object(gsb, "slack_api", side_effect=lambda m, t, p: posted.append(p) or {"ok": True}),
            patch.object(gsb.nsdg, "approve_and_execute_deploy", return_value={"ok": True, "message": "DEPLOY_OK"}) as m_app,
        ):
            out_app = gsb.execute_parsed_command(
                {"cmd": "deploy_approve", "arg": "deploy_noel_day1_code"},
                cfg=cfg,
                user_id="U_STEVE",
                channel="D_DM",
                thread_ts=None,
            )
            self.assertEqual(out_app, "DEPLOY_OK")
            self.assertEqual(len(posted), 1)
            m_app.assert_called_once()

        with patch.object(gsb.nsdg, "reject_deploy", return_value={"ok": True, "message": "REJ_OK"}) as m_rej:
            out_rej = gsb.execute_parsed_command(
                {"cmd": "deploy_reject", "arg": "deploy_noel_day1_code"},
                cfg=cfg,
                user_id="U_STEVE",
                channel="D_DM",
                thread_ts=None,
            )
            self.assertEqual(out_rej, "REJ_OK")
            m_rej.assert_called_once()


if __name__ == "__main__":
    unittest.main()
