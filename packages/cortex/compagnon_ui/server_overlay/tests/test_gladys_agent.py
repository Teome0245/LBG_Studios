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
            "generate_showcase_10s",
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

    def test_cinematic_pipeline_v3_wan22_and_showcase_10s(self) -> None:
        """Vérifie Wan 2.2 TI2V 5B (9:16 natif), TrimVideoLatent Wan VACE et showcase-10s dry_run."""
        import sys as _sys

        tools_dir = str(Path(__file__).resolve().parents[5] / "tools")
        if tools_dir not in _sys.path:
            _sys.path.insert(0, tools_dir)
        import gladys_cinematic_pipeline as gcp

        wf22 = gcp.build_wan22_ti2v_workflow(
            prompt="Showcase 9:16 test",
            start_image_name="thumbnail.png",
            width=520,
            height=900,
            frames=120,
        )
        self.assertEqual(wf22["1"]["class_type"], "UNETLoader")
        self.assertEqual(wf22["1"]["inputs"]["weight_dtype"], "fp8_e4m3fn")
        self.assertEqual(wf22["3"]["inputs"]["device"], "cpu")
        self.assertEqual(wf22["9"]["class_type"], "Wan22ImageToVideoLatent")
        self.assertEqual(wf22["9"]["inputs"]["width"] % 32, 0)
        self.assertEqual(wf22["9"]["inputs"]["height"] % 32, 0)
        self.assertEqual((wf22["9"]["inputs"]["length"] - 1) % 4, 0)
        self.assertEqual(wf22["12"]["class_type"], "CreateVideo")
        self.assertEqual(wf22["13"]["class_type"], "SaveVideo")
        self.assertEqual(wf22["13"]["inputs"]["format"], "mp4")

        wf_vace = gcp.build_wan_vace_multiref_workflow(prompt="VACE multi-ref test")
        self.assertEqual(wf_vace["8b"]["class_type"], "TrimVideoLatent")
        self.assertEqual(wf_vace["8b"]["inputs"]["trim_amount"], ["7", 3])
        self.assertEqual(wf_vace["10b"]["class_type"], "SaveVideo")

        with tempfile.TemporaryDirectory() as tmp:
            fake_img = Path(tmp) / "product.png"
            fake_img.write_bytes(b"\x89PNG\r\n\x1a\n")
            with patch.object(gcp, "SHOWCASE_OUT_DIR", Path(tmp) / "showcases"):
                res = gcp.build_showcase_10s(
                    image_path=fake_img,
                    subject="Cyber Jacket",
                    preset="product_fashion",
                    dry_run=True,
                )
                self.assertTrue(res["ok"])
                self.assertTrue(res["dry_run"])
                self.assertEqual(res["backend"], "wan22_ti2v")
                self.assertEqual(res["resolution_gen"], "512x896")
                self.assertEqual(len(res["workflows"]), 2)
                self.assertTrue(Path(res["plan_md"]).is_file())
                for wf_path in res["workflows"]:
                    self.assertTrue(Path(wf_path).is_file())

    def test_compress_cli_output(self) -> None:
        raw_ansi = "\x1b[32mPASS\x1b[0m\n" + ("tick\n" * 6) + "done\n"
        out_c, err_c, meta = gdt.compress_cli_output("echo ok", raw_ansi, "")
        self.assertNotIn("\x1b[32m", out_c)
        self.assertIn("tick [×6]", out_c)
        self.assertEqual(err_c, "")
        self.assertGreater(meta["saved_pct"], 0.0)

        long_pytest = "\n".join(
            [
                "platform linux -- Python 3.12",
                "collected 42 items",
                *[f"test_ok_{i}.py .." for i in range(250)],
                "FAILED tests/test_demo.py::test_fail - AssertionError: boom",
                "E   AssertionError: boom",
                "=== short test summary info ===",
                "FAILED tests/test_demo.py::test_fail",
            ]
        )
        p_out, _, p_meta = gdt.compress_cli_output("pytest tests/", long_pytest, "", max_stdout_chars=900)
        self.assertIn("FAILED tests/test_demo.py::test_fail", p_out)
        self.assertIn("AssertionError", p_out)
        self.assertLessEqual(len(p_out), 900)
        self.assertGreater(p_meta["saved_pct"], 50.0)

    def test_search_tools(self) -> None:
        res_b = asyncio.run(gdt.search_tools(query="blender"))
        self.assertTrue(res_b["ok"])
        names_b = [t["name"] for t in res_b["tools"]]
        self.assertIn("create_vrm_avatar_blender", names_b)

        res_cat = asyncio.run(gdt.search_tools(category="studio_3d", limit=15))
        self.assertTrue(res_cat["ok"])
        self.assertGreaterEqual(res_cat["count"], 5)
        self.assertTrue(all(t["category"] == "studio_3d" for t in res_cat["tools"]))

    def test_run_code_mode(self) -> None:
        res_ok = asyncio.run(
            gdt.run_code_mode('result = len(gladys.glob_files("tools/*.py", limit=20))')
        )
        self.assertTrue(res_ok["ok"], res_ok)
        self.assertIsInstance(res_ok["result"], int)
        self.assertGreater(res_ok["result"], 0)

        res_blocked = asyncio.run(gdt.run_code_mode("import shutil; shutil.rmtree('/tmp/x')"))
        self.assertFalse(res_blocked["ok"])
        self.assertIn("refuse", res_blocked["error"])

    @patch("httpx.AsyncClient.post")
    def test_agent_loop_dynamic_tool_hydration_via_search_tools(self, mock_post: MagicMock) -> None:
        seen_tools_per_turn: list[list[str]] = []

        def _make_resp(payload: dict) -> MagicMock:
            m = MagicMock()
            m.status_code = 200
            m.json.return_value = payload
            return m

        async def _fake_post(*args, **kwargs):
            body = kwargs.get("json") or {}
            seen_tools_per_turn.append(
                [t["function"]["name"] for t in (body.get("tools") or []) if "function" in t]
            )
            if len(seen_tools_per_turn) == 1:
                return _make_resp(
                    {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "",
                                    "tool_calls": [
                                        {
                                            "id": "call_st_1",
                                            "type": "function",
                                            "function": {
                                                "name": "search_tools",
                                                "arguments": json.dumps({"query": "turntable"}),
                                            },
                                        }
                                    ],
                                }
                            }
                        ]
                    }
                )
            return _make_resp(
                {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "Outil render_vrm_turntable_360 découvert et prêt.",
                                "tool_calls": [],
                            }
                        }
                    ]
                }
            )

        mock_post.side_effect = _fake_post
        out = asyncio.run(gal.run_gladys_dev_agent("Trouve l'outil de rendu circulaire."))
        self.assertTrue(out["ok"])
        self.assertEqual(len(seen_tools_per_turn), 2)
        self.assertIn("search_tools", seen_tools_per_turn[0])
        self.assertNotIn("render_vrm_turntable_360", seen_tools_per_turn[0])
        self.assertIn("render_vrm_turntable_360", seen_tools_per_turn[1])

    def test_select_tools_for_followup_uses_recent_turns(self) -> None:
        tools = gal.select_tools_for_prompt(
            "ok go",
            recent_turns=[
                {"role": "user", "content": r"analyse ce clip O:\OneDrive\clip.mp4 en video vers video"},
                {"role": "assistant", "content": "Il faut vérifier le dossier Documents."},
            ],
        )
        self.assertIn("pc_list_dir", tools)
        self.assertIn("pc_read_document", tools)
        self.assertIn("cinematic_video_pipeline", tools)

    def test_scrapaltai_world_status_tool_registered_and_runs(self) -> None:
        import world_stream as ws

        names = {t["function"]["name"] for t in gdt.OPENAI_TOOLS_SCHEMA}
        self.assertIn("scrapaltai_world_status", names)
        fake_stream = {"ok": True, "events": [{"text": "Nouveau jour à La Perle"}]}
        with patch.object(ws, "fetch_world_stream", return_value=fake_stream), patch.object(
            ws, "format_world_stream_report", return_value="Rapport Scrapaltaï OK"
        ):
            res = asyncio.run(gdt.execute_tool_call("scrapaltai_world_status", {"limit": 5}))
        self.assertTrue(res["ok"])
        self.assertEqual(res["report"], "Rapport Scrapaltaï OK")
        self.assertEqual(res["events_count"], 1)

    @patch("httpx.AsyncClient.post")
    def test_wait_for_heavy_slot_stays_on_110_when_freed(self, mock_post: AsyncMock) -> None:
        def _make_resp(payload: dict) -> MagicMock:
            r = MagicMock()
            r.status_code = 200
            r.json.return_value = payload
            return r

        mock_post.return_value = _make_resp(
            {"choices": [{"message": {"role": "assistant", "content": "Fait sur 30B.", "tool_calls": []}}]}
        )

        with (
            patch.object(gal, "_resolve_gladys_turbo", new=AsyncMock(return_value=None)),
            patch.object(gal, "_is_heavy_slot_busy", new=AsyncMock(return_value=True)),
            patch.object(gal, "_wait_for_heavy_slot_free", new=AsyncMock(return_value=True)) as mock_wait,
        ):
            out = asyncio.run(
                gal.run_gladys_dev_agent(
                    "Vérifie le fichier",
                    prefer_fast_relay=True,
                    wait_for_heavy_slot_s=10.0,
                )
            )

        mock_wait.assert_awaited_once()
        self.assertTrue(out["ok"])
        self.assertEqual(out["provider"], "llama_server_local")
        self.assertEqual(out["model_used"], gal.DEFAULT_MODEL_NAME)

    def test_cinematic_v2v_dry_run_builds_wan_vace_canny_graph(self) -> None:
        from tools import gladys_cinematic_pipeline as gcp

        wf = gcp.build_wan_vace_multiref_workflow(
            prompt="Cyborg singer concert",
            ref_image_name="style_ref.png",
            ref_video_name="control_clip.mp4",
            width=480,
            height=832,
            frames=81,
            strength=0.85,
            control_mode="canny",
        )
        self.assertEqual(wf["11"]["class_type"], "LoadVideo")
        self.assertEqual(wf["12"]["class_type"], "GetVideoComponents")
        self.assertEqual(wf["12b"]["class_type"], "ImageScale")
        self.assertEqual(wf["12c"]["class_type"], "Canny")
        self.assertEqual(wf["7"]["class_type"], "WanVaceToVideo")
        self.assertEqual(wf["7"]["inputs"]["control_video"], ["12c", 0])
        self.assertEqual(wf["7"]["inputs"]["reference_image"], ["6", 0])
        self.assertEqual(wf["7"]["inputs"]["strength"], 0.85)

    def test_redact_secrets_masks_tokens_without_breaking_paths(self) -> None:
        sample = (
            "path=/home/lbg/projects/LBG_Studios/tools/gladys_agent_loop.py "
            "openai=sk-proj_1234567890abcdef1234 "
            "gh=ghp_1234567890abcdef1234567890 "
            "slack=xoxb-123456789012-abcdef123456 "
            "Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9 "
            'api_key="my_super_secret_value_123"'
        )
        redacted = gal.redact_secrets(sample)
        self.assertIn("/home/lbg/projects/LBG_Studios/tools/gladys_agent_loop.py", redacted)
        self.assertNotIn("sk-proj_1234567890abcdef1234", redacted)
        self.assertNotIn("ghp_1234567890abcdef1234567890", redacted)
        self.assertNotIn("xoxb-123456789012-abcdef123456", redacted)
        self.assertNotIn("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9", redacted)
        self.assertNotIn("my_super_secret_value_123", redacted)
        self.assertIn("Bearer [REDACTED]", redacted)

    def test_format_tool_result_and_compact_messages_preserves_prefix(self) -> None:
        big = {"ok": True, "token": "hf_secretToken1234567890ab", "content": "A" * 1200}
        formatted = gal.format_tool_result_for_llm(big, max_chars=450)
        self.assertLessEqual(len(formatted), 450)
        self.assertNotIn("hf_secretToken1234567890ab", formatted)
        self.assertIn("tronqué:", formatted)

        msgs = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "go"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]},
            {"role": "tool", "tool_call_id": "1", "content": "OLD_" + ("X" * 900)},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "2"}]},
            {"role": "tool", "tool_call_id": "2", "content": "NEW_" + ("Y" * 300)},
        ]
        # Sous le seuil -> aucune mutation (KV cache préfixe préservé)
        untouched = gal.compact_messages_if_needed(msgs, max_total_chars=5000, old_tool_max_chars=250)
        self.assertIs(untouched, msgs)

        # Au-dessus du seuil -> seul l'ancien tour tool est compacté, le dernier tour reste intact
        compacted = gal.compact_messages_if_needed(msgs, max_total_chars=800, old_tool_max_chars=250)
        self.assertLessEqual(len(compacted[3]["content"]), 260)
        self.assertIn("historique compacté", compacted[3]["content"])
        self.assertEqual(compacted[5]["content"], msgs[5]["content"])

    @patch("httpx.AsyncClient.post")
    def test_cache_prompt_sent_to_llama_server_only(self, mock_post: AsyncMock) -> None:
        sent_payloads: list[tuple[str, dict]] = []

        async def _fake_post(url: str, json: dict | None = None, **kwargs):
            sent_payloads.append((url, json or {}))
            r = MagicMock()
            r.status_code = 200
            r.json.return_value = {"choices": [{"message": {"role": "assistant", "content": "OK", "tool_calls": []}}]}
            return r

        mock_post.side_effect = _fake_post

        with (
            patch.object(gal, "_resolve_gladys_turbo", new=AsyncMock(return_value=None)),
            patch.object(gal, "_is_heavy_slot_busy", new=AsyncMock(return_value=False)),
        ):
            asyncio.run(gal.run_gladys_dev_agent("Ping", api_base_url="http://192.168.0.110:8085/v1"))

        self.assertTrue(sent_payloads[0][1].get("cache_prompt") is True)

        sent_payloads.clear()
        asyncio.run(
            gal.run_gladys_dev_agent(
                "Ping ollama",
                api_base_url="http://192.168.0.111:11434/v1",
                model="huihui_ai/gemma-4-abliterated:E4b-qat",
            )
        )
        self.assertNotIn("cache_prompt", sent_payloads[0][1])


if __name__ == "__main__":
    unittest.main()
