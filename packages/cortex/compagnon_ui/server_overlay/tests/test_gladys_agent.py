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
            res_w = asyncio.run(gdt.write_file(fpath, "def hello():\n    return 'world'  \n"))
            self.assertTrue(res_w["ok"])

            # Test tolérance espaces de fin de ligne (trailing whitespace)
            res_e = asyncio.run(gdt.edit_file(fpath, target="def hello():\n    return 'world'", replacement="def hello():\n    return 'lbg'"))
            self.assertTrue(res_e["ok"])

            res_r = asyncio.run(gdt.read_file(fpath))
            self.assertIn("return 'lbg'", res_r["content"])

            # Cible introuvable avec indice
            res_e_bad = asyncio.run(gdt.edit_file(fpath, target="'inexistant'", replacement="x"))
            self.assertFalse(res_e_bad["ok"])
            self.assertIn("n'a pas été trouvé", res_e_bad.get("error", ""))

    def test_read_file_capped_lines(self) -> None:
        # Vérifie le plafonnement à 150 lignes par lecture pour protéger le contexte 32k
        with tempfile.NamedTemporaryFile("w+", delete=False, suffix=".txt") as tf:
            for i in range(1, 301):
                tf.write(f"Ligne {i}\n")
            tname = tf.name

        try:
            res = asyncio.run(gdt.read_file(tname))
            self.assertTrue(res["ok"])
            self.assertEqual(res["start_line"], 1)
            self.assertEqual(res["end_line"], 150)
            self.assertTrue(res["truncated"])
            self.assertEqual(res["total_lines"], 300)
            self.assertIn("Ligne 150", res["content"])
            self.assertNotIn("Ligne 151:", res["content"])

            # Pagination suivante
            res2 = asyncio.run(gdt.read_file(tname, start_line=151))
            self.assertTrue(res2["ok"])
            self.assertEqual(res2["start_line"], 151)
            self.assertEqual(res2["end_line"], 300)
            self.assertFalse(res2["truncated"])
            self.assertIn("Ligne 300", res2["content"])
        finally:
            Path(tname).unlink(missing_ok=True)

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

    @patch.dict("os.environ", {"LBG_GLADYS_STRICT_WORKSPACE": "1"})
    def test_strict_workspace_blocks_outside_path(self) -> None:
        res = asyncio.run(gdt.read_file("/etc/hosts"))
        self.assertFalse(res["ok"])
        self.assertIn("hors du workspace", res["error"])

    @patch("httpx.AsyncClient.post")
    @patch.dict(
        "os.environ",
        {
            "LBG_GLADYS_DEV_WORKER_URL": "http://192.168.0.143:8095",
            "LBG_GLADYS_DEV_TOKEN": "secret-test-token",
        },
    )
    def test_execute_tool_call_delegates_to_remote_worker(self, mock_post: MagicMock) -> None:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"ok": True, "path": "/home/lbg/projects/LBG_Studios/README.md", "content": "1: # LBG"}
        mock_post.return_value = mock_resp

        res = asyncio.run(gdt.execute_tool_call("read_file", '{"path": "README.md"}'))
        self.assertTrue(res["ok"])
        self.assertIn("LBG", res["content"])
        mock_post.assert_called_once()
        _, kwargs = mock_post.call_args
        self.assertEqual(kwargs["headers"]["X-Gladys-Token"], "secret-test-token")
        self.assertEqual(kwargs["json"], {"tool": "read_file", "arguments": {"path": "README.md"}})

    def test_worker_auth_enforced(self) -> None:
        from fastapi.testclient import TestClient
        import gladys_dev_worker as gdw

        client = TestClient(gdw.app)
        with patch.dict("os.environ", {"LBG_GLADYS_DEV_TOKEN": "tok123"}):
            r_health = client.get("/health")
            self.assertEqual(r_health.status_code, 200)
            self.assertTrue(r_health.json()["auth_configured"])

            r_unauth = client.post("/tool", json={"tool": "list_dir", "arguments": {"path": "."}})
            self.assertEqual(r_unauth.status_code, 401)

            r_ok = client.post(
                "/tool",
                headers={"X-Gladys-Token": "tok123"},
                json={"tool": "run_command", "arguments": {"command": "echo worker_ok"}},
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertTrue(r_ok.json()["ok"])
            self.assertIn("worker_ok", r_ok.json()["stdout"])


if __name__ == "__main__":
    unittest.main()
