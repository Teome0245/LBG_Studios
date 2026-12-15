"""Tests unitaires pour le pont lecture seule O1 REA (`tools/gladys_rea_bridge.py` + `rea_analyze`)."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

_REPO_ROOT = Path(__file__).resolve().parents[5]
_TOOLS_DIR = _REPO_ROOT / "tools"
_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
for p in (str(_REPO_ROOT), str(_TOOLS_DIR), str(_SERVER_OVERLAY)):
    if p not in sys.path:
        sys.path.insert(0, p)

import gladys_agent_loop as gal  # noqa: E402
import gladys_dev_tools as gdt  # noqa: E402
import gladys_rea_bridge as grb  # noqa: E402
import route_turn as rt  # noqa: E402
import router_prompts as rp  # noqa: E402


class GladysReaBridgeTests(unittest.TestCase):
    def test_list_commands_full_and_filtered(self) -> None:
        all_cmds = grb.list_commands()
        self.assertTrue(all_cmds["ok"])
        self.assertGreater(all_cmds["count"], 30)
        self.assertIn("inspect-artifact", all_cmds["commands"])
        self.assertNotIn("setup", all_cmds["commands"])

        filtered = grb.list_commands(query="binary")
        self.assertTrue(filtered["ok"])
        self.assertIn("inspect-binary-layout", filtered["commands"])
        self.assertIn("inspect-go-binary", filtered["commands"])
        self.assertNotIn("inspect-sqlite-database", filtered["commands"])

    def test_mutating_and_injection_commands_blocked(self) -> None:
        blocked_cmds = (
            "setup",
            "uninstall",
            "update",
            "mcp",
            "install-adb-package",
            "debug-with-gdb",
            "instrument-with-frida",
            "extract-artifact",
            "inspect-artifact; rm -rf /",
            "../evil",
            "",
        )
        for cmd in blocked_cmds:
            res = grb.run_rea(cmd)
            self.assertFalse(res["ok"], f"Commande aurait dû être bloquée : {cmd!r}")
            self.assertTrue(res.get("blocked"), f"blocked=True attendu pour {cmd!r}")

    def test_forbidden_flags_blocked(self) -> None:
        for flag in ("--update", "--mcp", "-o", "--output", "--output=/tmp/out.json"):
            res = grb.run_rea("inspect-artifact", target="app.bin", extra_args=[flag])
            self.assertFalse(res["ok"], f"Flag aurait dû être bloqué : {flag!r}")
            self.assertTrue(res.get("blocked"), f"blocked=True attendu pour {flag!r}")

    def test_run_rea_executes_and_parses_json(self) -> None:
        fake_proc = MagicMock(
            returncode=0,
            stdout=json.dumps({"artifact": "demo.db", "tables": ["users"]}),
            stderr="",
        )
        with (
            patch.object(grb, "_resolve_rea_bin", return_value=["/usr/local/bin/rea"]),
            patch("subprocess.run", return_value=fake_proc) as mock_run,
        ):
            res = grb.run_rea(
                "inspect-sqlite-database",
                target="demo.db",
                extra_args=["--limit", "5"],
                token_limit=1500,
                timeout_s=45,
            )

        self.assertTrue(res["ok"])
        self.assertEqual(res["parsed_json"], {"artifact": "demo.db", "tables": ["users"]})
        cmd = list(mock_run.call_args.args[0])
        self.assertEqual(cmd[:3], ["/usr/local/bin/rea", "inspect-sqlite-database", "demo.db"])
        self.assertIn("--format", cmd)
        self.assertEqual(cmd[cmd.index("--format") + 1], "json")
        self.assertNotIn("--token-limit", cmd)

    def test_cli_main_parses_target_after_command(self) -> None:
        with patch.object(grb, "run_rea", return_value={"ok": True}) as mock_run_rea:
            rc = grb.main(
                [
                    "run",
                    "inspect-artifact",
                    "--target",
                    "app.exe",
                    "--token-limit",
                    "1800",
                    "--timeout",
                    "45",
                    "--",
                    "--integrity-policy",
                    "record-and-continue",
                ]
            )
        self.assertEqual(rc, 0)
        mock_run_rea.assert_called_once_with(
            "inspect-artifact",
            target="app.exe",
            extra_args=["--integrity-policy", "record-and-continue"],
            token_limit=1800,
            timeout_s=45,
        )

    def test_run_rea_handles_timeout(self) -> None:
        with (
            patch.object(grb, "_resolve_rea_bin", return_value=["/usr/local/bin/rea"]),
            patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="rea", timeout=10)),
        ):
            res = grb.run_rea("inspect-artifact", target="big.bin", timeout_s=10)

        self.assertFalse(res["ok"])
        self.assertTrue(res.get("timeout"))

    def test_get_status_and_providers_compact_summary(self) -> None:
        doctor_payload = {
            "healthy": False,
            "scope_checks": [
                {"name": "node", "ok": True, "classification": "healthy", "detail": "26.8.1"},
                {"name": "ghidra", "ok": False, "classification": "missing_analysis_engine"},
            ],
            "identity": {
                "cli_package_version": "6.7.0",
                "catalog": {"counts": {"cli_commands": 153, "mcp_tools": 207}},
            },
        }
        providers_payload = {
            "capabilities": [
                {
                    "provider": {"id": "sqlite", "name": "REA SQLite database inspector"},
                    "groups": [{"available": True, "operations": ["inspect_sqlite_database"]}],
                },
                {
                    "provider": {"id": "native-macos", "name": "macOS native inspection utilities"},
                    "groups": [{"available": False, "operations": ["inspect_macho", "inspect_plist"]}],
                },
            ],
            "server_identity": {"package": {"version": "6.7.0"}},
        }
        with (
            patch.object(grb, "_resolve_rea_bin", return_value=["/usr/local/bin/rea"]),
            patch(
                "subprocess.run",
                side_effect=[
                    MagicMock(returncode=0, stdout=json.dumps(doctor_payload), stderr=""),
                    MagicMock(returncode=0, stdout=json.dumps(providers_payload), stderr=""),
                ],
            ),
        ):
            st = grb.get_status()
            pv = grb.get_providers()

        self.assertTrue(st["ok"])
        self.assertEqual(st["version"], "6.7.0")
        self.assertTrue(st["node_ok"])
        self.assertEqual(st["missing_engines"], ["ghidra"])
        self.assertEqual(st["cli_commands_count"], 153)

        self.assertTrue(pv["ok"])
        self.assertEqual(pv["providers_count"], 2)
        self.assertEqual(pv["providers"][0]["available_ops"], 1)
        self.assertEqual(pv["providers"][1]["unavailable_ops"], 2)

    def test_tool_registered_and_routed_in_gladys(self) -> None:
        schema_names = {entry["function"]["name"] for entry in gdt.OPENAI_TOOLS_SCHEMA}
        self.assertIn("rea_analyze", gdt.TOOL_DISPATCH)
        self.assertEqual(gdt.TOOL_CATEGORIES.get("rea_analyze"), "reverse_engineering")
        self.assertIn("rea_analyze", schema_names)
        self.assertFalse(gal.requires_confirmation("rea_analyze", {"action": "run", "command": "inspect-artifact"}))

        res_cmds = asyncio.run(gdt.rea_analyze(action="commands", query="sqlite"))
        self.assertTrue(res_cmds["ok"])
        self.assertIn("inspect-sqlite-database", res_cmds["commands"])

        prompts = (
            "Fais du reverse engineering sur ce binaire ELF",
            "Décompile cet executable et inspecte app.asar",
            "Lance rea inspect sur packages/prime-client",
        )
        for p in prompts:
            self.assertTrue(gal.is_gladys_dev_agent_request(p), f"Dev agent attendu pour : {p!r}")
            selected = gal.select_tools_for_prompt(p)
            self.assertIn("rea_analyze", selected, f"rea_analyze attendu dans {selected} pour {p!r}")
            self.assertIn("search_tools", selected)
            self.assertIsNotNone(rt._DEV_AGENT_TRIGGERS_RE.search(p))

        ops_block = rp.select_relevant_ops_blocks("Lance une analyse reverse-engineering sur ce binaire")
        self.assertIn("rea_analyze", ops_block)

    def test_no_false_positives_on_french_words_containing_rea(self) -> None:
        ordinary = (
            "Bonjour Gladys",
            "Réalise une synthèse rapide",
            "Quelle est ta réaction ?",
            "Peux-tu créer une blague courte ?",
        )
        for p in ordinary:
            self.assertFalse(gal.is_gladys_dev_agent_request(p), f"Faux positif dev_agent pour : {p!r}")
            self.assertIsNone(rt._DEV_AGENT_TRIGGERS_RE.search(p), f"Faux positif route_turn pour : {p!r}")
            selected = gal.select_tools_for_prompt(p)
            self.assertNotIn("rea_analyze", selected, f"Faux positif tool select pour : {p!r}")


if __name__ == "__main__":
    unittest.main()
