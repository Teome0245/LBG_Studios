"""Tests unitaires pour l'outil Gladys `gemini_assist` et son routage."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
if str(_SERVER_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_SERVER_OVERLAY))

import gladys_agent_loop as gal  # noqa: E402
import gladys_dev_tools as gdt  # noqa: E402
import route_turn as rt  # noqa: E402


class GeminiAssistToolTests(unittest.IsolatedAsyncioTestCase):
    def test_schema_dispatch_and_no_confirmation(self) -> None:
        self.assertIn("gemini_assist", gdt.TOOL_DISPATCH)
        schema_names = {entry["function"]["name"] for entry in gdt.OPENAI_TOOLS_SCHEMA}
        self.assertIn("gemini_assist", schema_names)
        self.assertFalse(gal.requires_confirmation("gemini_assist", {"action": "ask", "prompt": "Test"}))
        self.assertFalse(
            gal.requires_confirmation(
                "gemini_assist",
                {"action": "analyze_youtube", "url": "https://www.youtube.com/shorts/km7V-LZlr40"},
            )
        )

    def test_routing_youtube_and_second_opinion(self) -> None:
        yt_prompt = "https://www.youtube.com/shorts/km7V-LZlr40 analyse cette vidéo"
        self.assertEqual(rt.route_turn(yt_prompt), "dev_agent")
        self.assertTrue(gal.is_gladys_dev_agent_request(yt_prompt))
        yt_tools = gal.select_tools_for_prompt(yt_prompt)
        self.assertIn("gemini_assist", yt_tools)

        collab_prompt = "demande un second avis à gemini avant de coder avec claude"
        self.assertEqual(rt.route_turn(collab_prompt), "dev_agent")
        self.assertTrue(gal.is_gladys_dev_agent_request(collab_prompt))
        collab_tools = gal.select_tools_for_prompt(collab_prompt)
        self.assertIn("gemini_assist", collab_tools)
        self.assertIn("local_coder_run", collab_tools)

    async def test_dispatch_all_actions_and_invalid(self) -> None:
        fake_bridge = MagicMock()
        fake_bridge.gemini_status = AsyncMock(return_value={"ok": True, "action": "status"})
        fake_bridge.gemini_ask = AsyncMock(return_value={"ok": True, "action": "ask"})
        fake_bridge.gemini_analyze_youtube = AsyncMock(return_value={"ok": True, "action": "youtube"})
        fake_bridge.gemini_second_opinion = AsyncMock(return_value={"ok": True, "action": "second_opinion"})

        bad = await gdt.gemini_assist(action="delete_all")
        self.assertFalse(bad["ok"])

        with patch.object(gdt, "_load_gemini_bridge", return_value=fake_bridge):
            r_status = await gdt.gemini_assist(action="status")
            r_ask = await gdt.gemini_assist(action="ask", prompt="Bonjour", grounding=True)
            r_yt = await gdt.gemini_assist(
                action="analyze_youtube",
                url="https://www.youtube.com/shorts/km7V-LZlr40",
                prompt="Résumé court",
            )
            r_so = await gdt.gemini_assist(
                action="second_opinion",
                prompt="Refacto module",
                context="O1 Studio",
            )

        self.assertEqual(r_status["action"], "status")
        self.assertEqual(r_ask["action"], "ask")
        self.assertEqual(r_yt["action"], "youtube")
        self.assertEqual(r_so["action"], "second_opinion")
        fake_bridge.gemini_ask.assert_awaited_once()
        fake_bridge.gemini_analyze_youtube.assert_awaited_once()
        fake_bridge.gemini_second_opinion.assert_awaited_once()

    async def test_remote_worker_timeout_for_gemini_assist(self) -> None:
        captured: dict = {}

        class _FakeResp:
            status_code = 200
            text = '{"ok": true}'

            def json(self) -> dict:
                return {"ok": True}

        class _FakeAsyncClient:
            def __init__(self, *args, **kwargs) -> None:
                captured["timeout"] = kwargs.get("timeout")

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args) -> bool:
                return False

            async def post(self, url: str, headers: dict, json: dict) -> _FakeResp:
                captured["url"] = url
                captured["payload"] = json
                return _FakeResp()

        with (
            patch.dict(os.environ, {"LBG_GLADYS_DEV_WORKER_URL": "http://192.168.0.143:8095"}),
            patch("httpx.AsyncClient", _FakeAsyncClient),
        ):
            res = await gdt.execute_tool_call("gemini_assist", {"action": "ask", "prompt": "Hi", "timeout_s": 180})

        self.assertTrue(res["ok"])
        self.assertEqual(captured["timeout"], 210.0)
        self.assertEqual(captured["payload"]["tool"], "gemini_assist")


if __name__ == "__main__":
    unittest.main()
