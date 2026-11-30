"""Tests unitaires pour les outils Gladys Dev et la boucle agentique tool-calling."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import sys

_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
if str(_SERVER_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_SERVER_OVERLAY))

import gladys_dev_tools as gdt
import gladys_agent_loop as gal


class GladysDevToolsTests(unittest.TestCase):
    def test_read_file(self) -> None:
        with tempfile.NamedTemporaryFile("w+", delete=False, suffix=".txt") as tf:
            tf.write("Ligne 1\nLigne 2\nLigne 3\n")
            tname = tf.name

        try:
            res = asyncio.run(gdt.read_file(tname, start_line=2, end_line=3))
            self.assertTrue(res["ok"])
            self.assertEqual(res["start_line"], 2)
            self.assertEqual(res["end_line"], 3)
            self.assertIn("2: Ligne 2", res["content"])
            self.assertIn("3: Ligne 3", res["content"])

            # Fichier inexistant
            res_bad = asyncio.run(gdt.read_file("/chemin/totalement/inexistant/xyz.txt"))
            self.assertFalse(res_bad["ok"])
        finally:
            Path(tname).unlink(missing_ok=True)

    def test_write_and_edit_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fpath = str(Path(td) / "test.py")
            res_w = asyncio.run(gdt.write_file(fpath, "def hello():\n    return 'world'\n"))
            self.assertTrue(res_w["ok"])

            res_e = asyncio.run(gdt.edit_file(fpath, target="'world'", replacement="'lbg'"))
            self.assertTrue(res_e["ok"])

            res_r = asyncio.run(gdt.read_file(fpath))
            self.assertIn("return 'lbg'", res_r["content"])

            # Cible introuvable
            res_e_bad = asyncio.run(gdt.edit_file(fpath, target="'inexistant'", replacement="x"))
            self.assertFalse(res_e_bad["ok"])

    def test_list_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "a.py").touch()
            (Path(td) / "sub").mkdir()
            (Path(td) / "sub" / "b.py").touch()
            (Path(td) / ".git").mkdir()
            (Path(td) / ".git" / "ignored.txt").touch()

            res = asyncio.run(gdt.list_dir(td, max_depth=2))
            self.assertTrue(res["ok"])
            names = [e["name"] for e in res["entries"]]
            self.assertIn("a.py", names)
            self.assertIn("sub", names)
            self.assertNotIn(".git", names)

    def test_run_command(self) -> None:
        res = asyncio.run(gdt.run_command("echo 'gladys test'", timeout_s=5))
        self.assertTrue(res["ok"])
        self.assertEqual(res["returncode"], 0)
        self.assertIn("gladys test", res["stdout"])

    def test_execute_tool_call_dispatch(self) -> None:
        res = asyncio.run(gdt.execute_tool_call("run_command", '{"command": "echo 42"}'))
        self.assertTrue(res["ok"])
        self.assertIn("42", res["stdout"])

        # Outil inconnu
        res_unk = asyncio.run(gdt.execute_tool_call("unknown_tool", {}))
        self.assertFalse(res_unk["ok"])


class GladysAgentLoopTests(unittest.TestCase):
    @patch("httpx.AsyncClient.post")
    def test_agent_loop_multi_turn_tool_calling(self, mock_post: MagicMock) -> None:
        # Simuler un tour 1 avec un tool_call read_file, puis un tour 2 avec réponse finale
        mock_resp_1 = MagicMock()
        mock_resp_1.status_code = 200
        mock_resp_1.json.return_value = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_123",
                                "type": "function",
                                "function": {
                                    "name": "run_command",
                                    "arguments": json.dumps({"command": "echo 'ok tool'"}),
                                },
                            }
                        ],
                    }
                }
            ]
        }

        mock_resp_2 = MagicMock()
        mock_resp_2.status_code = 200
        mock_resp_2.json.return_value = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "La commande a retourné 'ok tool'. Tout est validé.",
                        "tool_calls": [],
                    }
                }
            ]
        }

        mock_post.side_effect = [mock_resp_1, mock_resp_2]

        out = asyncio.run(gal.run_gladys_dev_agent("Exécute echo 'ok tool' et donne le résultat."))

        self.assertTrue(out["ok"])
        self.assertEqual(out["source"], "gladys_dev_agent")
        self.assertIn("ok tool", out["content"])

        # Vérifier que la timeline a bien capté le tool call
        kinds = [step["kind"] for step in out["timeline"]]
        self.assertIn("plan", kinds)
        self.assertIn("tool", kinds)
        self.assertIn("synthesize", kinds)


if __name__ == "__main__":
    unittest.main()
