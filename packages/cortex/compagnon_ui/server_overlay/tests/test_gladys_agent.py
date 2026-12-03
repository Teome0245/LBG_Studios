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

    def test_file_lock_blocks_write_and_edit_until_unlocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_reg = Path(tmp) / "locks.json"
            target = Path(tmp) / "protected.txt"
            target.write_text("ligne initiale\n", encoding="utf-8")

            with patch.dict("os.environ", {"LBG_GLADYS_LOCK_FILE": str(lock_reg)}):
                res_lock = asyncio.run(gdt.lock_file(str(target), reason="Validé par Teome"))
                self.assertTrue(res_lock["ok"])
                self.assertTrue(res_lock["locked"])

                listed = asyncio.run(gdt.list_locked_files())
                self.assertEqual(listed["count"], 1)

                res_w = asyncio.run(gdt.write_file(str(target), "écrasement interdit"))
                self.assertFalse(res_w["ok"])
                self.assertTrue(res_w.get("locked"))
                self.assertEqual(target.read_text(encoding="utf-8"), "ligne initiale\n")

                res_e = asyncio.run(gdt.edit_file(str(target), "initiale", "modifiée"))
                self.assertFalse(res_e["ok"])
                self.assertTrue(res_e.get("locked"))

                res_u = asyncio.run(gdt.unlock_file(str(target)))
                self.assertTrue(res_u["ok"])
                self.assertTrue(res_u["was_locked"])

                res_e2 = asyncio.run(gdt.edit_file(str(target), "initiale", "modifiée"))
                self.assertTrue(res_e2["ok"])
                self.assertEqual(target.read_text(encoding="utf-8"), "ligne modifiée\n")

    def test_new_studio_and_lock_tools_registered_in_schema(self) -> None:
        schema_names = {entry["function"]["name"] for entry in gdt.OPENAI_TOOLS_SCHEMA}
        for name in (
            "lock_file",
            "unlock_file",
            "list_locked_files",
            "render_vrm_turntable_360",
            "cinematic_video_pipeline",
            "youtube_outliers_packaging",
            "generate_micro_sketch_25s",
        ):
            self.assertIn(name, gdt.TOOL_DISPATCH)
            self.assertIn(name, schema_names)

    def test_youtube_hooks_retention_plan_and_micro_sketch(self) -> None:
        import sys as _sys

        sce_dir = str(Path(__file__).resolve().parents[5] / "tools" / "studio_content_engine")
        if sce_dir not in _sys.path:
            _sys.path.insert(0, sce_dir)
        import micro_sketch_builder as msb
        import youtube_outliers_packaging as yop

        self.assertEqual(len(yop.HOOK_FORMULAS_21), 21)

        good_hook = yop.score_hook("0 € cloud pour ton IA locale : voici le seul réglage qui double ta vitesse sur RTX 3060 — garde-le en tête jusqu'à la fin.")
        bad_hook = yop.score_hook("Salut tout le monde, bienvenue sur la chaîne, aujourd'hui dans cette vidéo on va parler de choses.")
        self.assertGreater(good_hook["score"], bad_hook["score"])
        self.assertGreaterEqual(good_hook["score"], 85)

        with tempfile.TemporaryDirectory() as tmp:
            csv_file = Path(tmp) / "retention.csv"
            csv_file.write_text(
                "Time,Audience retention (%)\n0:00,100\n0:15,78\n0:30,58\n1:00,55\n1:30,42\n2:00,40\n",
                encoding="utf-8",
            )
            ret = yop.analyze_retention_csv(csv_file)
            self.assertTrue(ret["ok"])
            self.assertEqual(ret["hook_hold_at"], "0:30")
            self.assertEqual(ret["hook_hold_pct"], 58.0)
            self.assertGreaterEqual(ret["drops_count"], 2)

        plan = yop.build_monthly_content_plan(hours_per_week=4.0, weeks=4)
        self.assertTrue(plan["ok"])
        self.assertGreaterEqual(plan["total_deliverables"], 12)
        self.assertIn("Semaine 4", plan["markdown"])

        sketch = msb.build_micro_sketch(preset="scrapaltai_campfire", backend="wan_vace")
        self.assertTrue(sketch["ok"])
        self.assertEqual(sketch["shot_count"], 8)
        self.assertEqual(len(sketch["workflow_files"]), 8)
        self.assertFalse(sketch["dialogue"])
        self.assertTrue(Path(sketch["storyboard_md"]).is_file())

    def test_pc_windows_document_tools_schema_and_invoke(self) -> None:
        """Vérifie l'exposition et l'appel des outils pc_list_dir / pc_read_document / pc_write_document."""
        import os

        schema_names = {t["function"]["name"] for t in gdt.OPENAI_TOOLS_SCHEMA}
        for name in ("pc_list_dir", "pc_read_document", "pc_write_document"):
            self.assertIn(name, gdt.TOOL_DISPATCH)
            self.assertIn(name, schema_names)

        captured: list[dict] = []

        async def _fake_invoke(desktop_action: dict, *, text: str = "", timeout_s: float = 25.0) -> dict:
            captured.append(desktop_action)
            return {"ok": True, "outcome": "ok", "echo": desktop_action}

        async def _run() -> tuple[dict, dict, dict]:
            with (
                patch.dict(os.environ, {"LBG_GLADYS_DEV_WORKER_URL": "http://192.168.0.143:8095"}),
                patch.object(gdt, "_invoke_windows_agent", side_effect=_fake_invoke),
            ):
                r1 = await gdt.execute_tool_call("pc_list_dir", {"path": r"C:\Users\sdesh\Documents\Laura"})
                r2 = await gdt.execute_tool_call("pc_read_document", {"path": r"C:\Users\sdesh\Documents\Laura\notes.docx"})
                r3 = await gdt.execute_tool_call(
                    "pc_write_document",
                    {"path": r"C:\Users\sdesh\Documents\Laura\CV_Laura.docx", "content": "# CV Laura"},
                )
            return r1, r2, r3

        r1, r2, r3 = asyncio.run(_run())
        self.assertTrue(r1["ok"])
        self.assertTrue(r2["ok"])
        self.assertTrue(r3["ok"])
        self.assertEqual([c["kind"] for c in captured], ["list_dir", "read_document", "write_document"])


if __name__ == "__main__":
    unittest.main()
