"""Tests unitaires pour tools/gemini_bridge.py et tools/gemini_mcp_server.py."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

_TOOLS_DIR = Path(__file__).resolve().parent.parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import gemini_bridge as gb  # noqa: E402
import gemini_mcp_server as gms  # noqa: E402


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = text or (json.dumps(payload) if payload is not None else "")

    def json(self) -> dict:
        if self._payload is None:
            raise json.JSONDecodeError("bad", "", 0)
        return self._payload


class GeminiBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_gemini_status_without_and_with_api_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_gemini = Path(tmp) / "gemini"
            fake_gemini.write_text("#!/bin/sh\n", encoding="utf-8")
            fake_agy = Path(tmp) / "agy"
            fake_agy.write_text("#!/bin/sh\n", encoding="utf-8")

            with (
                patch.dict(os.environ, {"LBG_GEMINI_BIN": str(fake_gemini), "LBG_AGY_BIN": str(fake_agy)}, clear=False),
                patch.object(gb, "OPTIONAL_ENV_PATH", Path(tmp) / "missing.env"),
                patch.object(gb, "_detect_gemini_oauth", return_value=False),
            ):
                os.environ.pop("GEMINI_API_KEY", None)
                os.environ.pop("GOOGLE_API_KEY", None)
                st_no_key = await gb.gemini_status(workspace=Path(tmp))

            self.assertTrue(st_no_key["ok"])
            self.assertFalse(st_no_key["backends"]["gemini_api"]["configured"])
            self.assertEqual(st_no_key["recommended_backend"], "antigravity_cli")
            self.assertIn("setup_hint", st_no_key)

            with (
                patch.dict(
                    os.environ,
                    {
                        "GEMINI_API_KEY": "AIzaSyTestFakeKey1234567890",
                        "LBG_GEMINI_BIN": str(fake_gemini),
                        "LBG_AGY_BIN": str(fake_agy),
                    },
                    clear=False,
                ),
                patch.object(gb, "OPTIONAL_ENV_PATH", Path(tmp) / "missing.env"),
            ):
                st_key = await gb.gemini_status(workspace=Path(tmp))

            self.assertTrue(st_key["backends"]["gemini_api"]["configured"])
            self.assertEqual(st_key["recommended_backend"], "gemini_api")
            self.assertNotIn("AIzaSyTestFakeKey1234567890", json.dumps(st_key))

    async def test_gemini_ask_api_header_grounding_and_file_guardrails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "notes.md").write_text("Architecture O1/O2", encoding="utf-8")
            (ws / ".env").write_text("SECRET=should_never_leak", encoding="utf-8")

            captured: dict = {}

            async def _fake_post(url: str, headers: dict, json: dict) -> _FakeResponse:
                captured["url"] = url
                captured["headers"] = headers
                captured["json"] = json
                return _FakeResponse(
                    200,
                    {
                        "candidates": [
                            {
                                "content": {"parts": [{"text": "Réponse Gemini grounded"}]},
                                "groundingMetadata": {
                                    "groundingChunks": [
                                        {"web": {"title": "Doc", "uri": "https://example.org/doc"}}
                                    ]
                                },
                            }
                        ]
                    },
                )

            fake_client = MagicMock()
            fake_client.post = AsyncMock(side_effect=_fake_post)
            fake_cm = MagicMock()
            fake_cm.__aenter__ = AsyncMock(return_value=fake_client)
            fake_cm.__aexit__ = AsyncMock(return_value=False)

            with (
                patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaSyFakeKeyABCDEFGHIJKLM"}, clear=False),
                patch.object(gb, "OPTIONAL_ENV_PATH", ws / "missing.env"),
                patch.object(gb.httpx, "AsyncClient", return_value=fake_cm),
            ):
                res = await gb.gemini_ask(
                    "Explique",
                    grounding=True,
                    files=["notes.md", ".env", "../outside.txt"],
                    backend="api",
                    workspace=ws,
                )

        self.assertTrue(res["ok"])
        self.assertEqual(res["backend_used"], "gemini_api")
        self.assertEqual(res["text"], "Réponse Gemini grounded")
        self.assertEqual(res["sources"], [{"title": "Doc", "uri": "https://example.org/doc"}])
        self.assertNotIn("AIzaSyFakeKeyABCDEFGHIJKLM", captured["url"])
        self.assertEqual(captured["headers"]["x-goog-api-key"], "AIzaSyFakeKeyABCDEFGHIJKLM")
        self.assertEqual(captured["json"]["tools"], [{"google_search": {}}])
        self.assertEqual(res["attached_files"], ["notes.md"])
        reasons = {item["path"]: item["reason"] for item in res["skipped_files"]}
        self.assertIn(".env", reasons)
        self.assertIn("../outside.txt", reasons)

    async def test_gemini_ask_cli_code_41_falls_back_to_agy_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            fake_gemini = ws / "gemini"
            fake_gemini.write_text("#!/bin/sh\n", encoding="utf-8")
            fake_agy = ws / "agy"
            fake_agy.write_text("#!/bin/sh\n", encoding="utf-8")

            proc_cli = MagicMock()
            proc_cli.returncode = 41
            proc_cli.communicate = AsyncMock(
                return_value=(
                    json.dumps({"error": {"code": 41, "message": "Please set an Auth method"}}).encode("utf-8"),
                    b"Approval mode overridden to \"default\"",
                )
            )
            proc_agy = MagicMock()
            proc_agy.returncode = 0
            proc_agy.communicate = AsyncMock(
                return_value=(json.dumps({"response": "Réponse via fallback agy"}).encode("utf-8"), b"")
            )

            with (
                patch.dict(
                    os.environ,
                    {"LBG_GEMINI_BIN": str(fake_gemini), "LBG_AGY_BIN": str(fake_agy)},
                    clear=False,
                ),
                patch.object(gb, "OPTIONAL_ENV_PATH", ws / "missing.env"),
                patch("asyncio.create_subprocess_exec", new=AsyncMock(side_effect=[proc_cli, proc_agy])) as mock_exec,
            ):
                os.environ.pop("GEMINI_API_KEY", None)
                os.environ.pop("GOOGLE_API_KEY", None)
                res = await gb.gemini_ask("Salut", backend="auto", workspace=ws)

        self.assertTrue(res["ok"])
        self.assertEqual(res["backend_used"], "antigravity_cli")
        self.assertEqual(res["text"], "Réponse via fallback agy")
        self.assertIn("note", res)
        self.assertEqual(mock_exec.call_count, 2)
        cli_cmd = list(mock_exec.call_args_list[0].args)
        agy_cmd = list(mock_exec.call_args_list[1].args)
        self.assertIn("--approval-mode", cli_cmd)
        self.assertIn("plan", cli_cmd)
        self.assertIn("--mode", agy_cmd)
        self.assertIn("--disable-slash-commands", agy_cmd)

    async def test_gemini_ask_timeout_kills_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            fake_gemini = ws / "gemini"
            fake_gemini.write_text("#!/bin/sh\n", encoding="utf-8")

            proc = MagicMock()
            proc.kill = MagicMock()
            proc.wait = AsyncMock(return_value=-9)

            async def _slow_comm():
                await asyncio.sleep(5)
                return b"", b""

            proc.communicate = AsyncMock(side_effect=_slow_comm)

            async def _fake_wait_for(coro, timeout):
                coro.close()
                raise asyncio.TimeoutError()

            with (
                patch.dict(os.environ, {"LBG_GEMINI_BIN": str(fake_gemini)}, clear=False),
                patch.object(gb, "OPTIONAL_ENV_PATH", ws / "missing.env"),
                patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)),
                patch("asyncio.wait_for", side_effect=_fake_wait_for),
            ):
                res = await gb.gemini_ask("Test timeout", backend="cli", timeout_s=10, workspace=ws)

        self.assertFalse(res["ok"])
        self.assertIn("Timeout", res["error"])
        proc.kill.assert_called_once()
        proc.wait.assert_awaited_once()

    async def test_youtube_url_validation_and_native_api(self) -> None:
        for bad in ("https://evil.example/watch?v=1234567", "not-a-url", ""):
            res_bad = await gb.gemini_analyze_youtube(bad)
            self.assertFalse(res_bad["ok"])

        self.assertIsNotNone(gb._validate_youtube_url("https://www.youtube.com/shorts/km7V-LZlr40"))
        self.assertIsNotNone(gb._validate_youtube_url("https://www.youtube.com/watch?v=km7V-LZlr40"))
        self.assertIsNotNone(gb._validate_youtube_url("https://youtu.be/km7V-LZlr40"))

        captured: dict = {}

        async def _fake_post(url: str, headers: dict, json: dict) -> _FakeResponse:
            captured["json"] = json
            return _FakeResponse(
                200,
                {"candidates": [{"content": {"parts": [{"text": "Analyse vidéo native"}]}}]},
            )

        fake_client = MagicMock()
        fake_client.post = AsyncMock(side_effect=_fake_post)
        fake_cm = MagicMock()
        fake_cm.__aenter__ = AsyncMock(return_value=fake_client)
        fake_cm.__aexit__ = AsyncMock(return_value=False)

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaSyFakeKeyABCDEFGHIJKLM"}, clear=False),
            patch.object(gb, "OPTIONAL_ENV_PATH", Path("/nonexistent/gemini.env")),
            patch.object(gb.httpx, "AsyncClient", return_value=fake_cm),
        ):
            res = await gb.gemini_analyze_youtube("https://www.youtube.com/shorts/km7V-LZlr40", backend="auto")

        self.assertTrue(res["ok"])
        self.assertEqual(res["analysis_mode"], "native_youtube_api")
        parts = captured["json"]["contents"][0]["parts"]
        self.assertEqual(parts[0]["fileData"]["fileUri"], "https://www.youtube.com/shorts/km7V-LZlr40")

    async def test_youtube_fallback_ytdlp_and_clean_vtt(self) -> None:
        vtt = (
            "WEBVTT\n"
            "Kind: captions\n"
            "Language: fr\n\n"
            "00:00:00.000 --> 00:00:02.000\n"
            "<c>Bonjour</c> à tous\n\n"
            "00:00:02.000 --> 00:00:04.000\n"
            "Bonjour à tous\n"
            "Claude et Gemini ensemble\n"
        )
        cleaned = gb._clean_vtt_text(vtt)
        self.assertEqual(cleaned, "Bonjour à tous Claude et Gemini ensemble")

        with (
            patch.object(gb, "_get_api_key", return_value=""),
            patch.object(
                gb,
                "_fetch_youtube_metadata_and_transcript",
                new=AsyncMock(return_value=({"title": "Short Demo", "uploader": "LBG"}, cleaned)),
            ),
            patch.object(
                gb,
                "gemini_ask",
                new=AsyncMock(return_value={"ok": False, "auth_required": True, "error": "auth requise"}),
            ) as mock_ask,
        ):
            res = await gb.gemini_analyze_youtube("https://www.youtube.com/shorts/km7V-LZlr40", backend="auto")

        self.assertFalse(res["ok"])
        self.assertTrue(res["auth_required"])
        self.assertEqual(res["analysis_mode"], "yt_dlp_transcript_fallback")
        self.assertEqual(res["video_metadata"]["title"], "Short Demo")
        self.assertIn("Claude et Gemini ensemble", res["transcript_excerpt"])
        self.assertTrue(mock_ask.call_args.kwargs["grounding"])

    async def test_second_opinion_framing(self) -> None:
        with patch.object(
            gb,
            "gemini_ask",
            new=AsyncMock(return_value={"ok": True, "text": "Verdict: GO avec garde-fous"}),
        ) as mock_ask:
            res = await gb.gemini_second_opinion("Ajouter un MCP Gemini", context="Claude Code local")

        self.assertTrue(res["ok"])
        prompt_sent = mock_ask.call_args.args[0]
        self.assertIn("local-first 0 €", prompt_sent)
        self.assertIn("Ajouter un MCP Gemini", prompt_sent)
        self.assertIn("Claude Code local", prompt_sent)

    async def test_gemini_ask_api_402_falls_back_to_agy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            fake_gemini = ws / "gemini"
            fake_gemini.write_text("#!/bin/sh\n", encoding="utf-8")
            fake_agy = ws / "agy"
            fake_agy.write_text("#!/bin/sh\n", encoding="utf-8")

            with (
                patch.dict(
                    os.environ,
                    {
                        "GEMINI_API_KEY": "AIzaSyDepletedKey1234567890",
                        "LBG_GEMINI_BIN": str(fake_gemini),
                        "LBG_AGY_BIN": str(fake_agy),
                    },
                    clear=False,
                ),
                patch.object(gb, "OPTIONAL_ENV_PATH", ws / "missing.env"),
                patch.object(
                    gb,
                    "_call_gemini_api",
                    new=AsyncMock(
                        return_value={
                            "ok": False,
                            "auth_required": False,
                            "quota_or_billing_error": True,
                            "status_code": 402,
                            "backend_used": "gemini_api",
                            "error": "API Gemini HTTP 402 : depleted",
                        }
                    ),
                ),
                patch.object(
                    gb,
                    "_call_gemini_cli",
                    new=AsyncMock(
                        return_value={
                            "ok": False,
                            "auth_required": True,
                            "backend_used": "gemini_cli",
                            "error": "non auth",
                        }
                    ),
                ),
                patch.object(
                    gb,
                    "_call_agy_cli",
                    new=AsyncMock(
                        return_value={
                            "ok": True,
                            "backend_used": "antigravity_cli",
                            "text": "OK via agy",
                        }
                    ),
                ),
            ):
                res = await gb.gemini_ask("Test 402", backend="auto", workspace=ws)

        self.assertTrue(res["ok"])
        self.assertEqual(res["backend_used"], "antigravity_cli")
        self.assertEqual(res["api_fallback_reason"], "gemini_api HTTP 402")

    async def test_youtube_api_402_falls_back_to_ytdlp_without_retrying_api(self) -> None:
        with (
            patch.object(gb, "_get_api_key", return_value="AIzaSyDepletedKey1234567890"),
            patch.object(
                gb,
                "_call_gemini_api",
                new=AsyncMock(
                    return_value={
                        "ok": False,
                        "quota_or_billing_error": True,
                        "status_code": 402,
                        "backend_used": "gemini_api",
                        "error": "API Gemini HTTP 402 : depleted",
                    }
                ),
            ),
            patch.object(
                gb,
                "_fetch_youtube_metadata_and_transcript",
                new=AsyncMock(return_value=({"title": "Short 402"}, "texte")),
            ),
            patch.object(
                gb,
                "gemini_ask",
                new=AsyncMock(return_value={"ok": True, "backend_used": "antigravity_cli", "text": "OK"}),
            ) as mock_ask,
        ):
            res = await gb.gemini_analyze_youtube("https://www.youtube.com/shorts/km7V-LZlr40", backend="auto")

        self.assertTrue(res["ok"])
        self.assertEqual(res["analysis_mode"], "yt_dlp_transcript_fallback")
        self.assertEqual(res["api_fallback_reason"], "gemini_api HTTP 402")
        self.assertFalse(mock_ask.call_args.kwargs["allow_api"])


class GeminiMcpServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_fastmcp_lists_four_tools_and_calls_status(self) -> None:
        tools = await gms.mcp.list_tools()
        names = {t.name for t in tools}
        self.assertEqual(
            names,
            {"gemini_status", "gemini_ask", "gemini_analyze_youtube", "gemini_second_opinion"},
        )
        raw = await gms.gemini_status()
        parsed = json.loads(raw)
        self.assertTrue(parsed["ok"])
        self.assertIn("backends", parsed)


if __name__ == "__main__":
    unittest.main()
