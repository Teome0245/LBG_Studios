"""Tests unitaires pour l'outil local_coder_run (Claude Code priorité / Cline secours)."""

from __future__ import annotations

import asyncio
import fcntl
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
if str(_SERVER_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_SERVER_OVERLAY))

import gladys_agent_loop as gal  # noqa: E402
import gladys_dev_tools as gdt  # noqa: E402
import route_turn as rt  # noqa: E402


class LocalCoderRunAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_claude_accept_edits_command_and_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "claude"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
            lock_file = Path(tmp) / "coder.lock"

            proc = MagicMock()
            proc.returncode = 0
            proc.communicate = AsyncMock(
                return_value=(json.dumps({"result": "Fait", "is_error": False}).encode("utf-8"), b"")
            )

            with (
                patch.dict(
                    os.environ,
                    {
                        "LBG_CLAUDE_BIN": str(fake_bin),
                        "LBG_LOCAL_CODER_LOCK_FILE": str(lock_file),
                        "LBG_LOCAL_CODER_SKIP_SLOT_CHECK": "1",
                    },
                ),
                patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)) as mock_exec,
            ):
                res = await gdt.local_coder_run(
                    prompt="Corrige X",
                    engine="claude",
                    mode="accept-edits",
                    target_files=["a.py", "../bad.py"],
                )

        self.assertTrue(res["ok"])
        self.assertEqual(res["result_text"], "Fait")
        cmd = list(mock_exec.call_args.args)
        self.assertEqual(cmd[0], str(fake_bin))
        for flag in (
            "--bare",
            "--strict-mcp-config",
            "--permission-mode",
            "acceptEdits",
            "--permission-prompts",
            "none",
            "--allowedTools",
            "Read,Edit,Write,Glob,Grep",
            "--output-format",
            "json",
            "--no-session-persistence",
            "-p",
        ):
            self.assertIn(flag, cmd)
        prompt_sent = cmd[cmd.index("-p") + 1]
        self.assertIn("a.py", prompt_sent)
        self.assertNotIn("../bad.py", prompt_sent)
        sub_env = mock_exec.call_args.kwargs.get("env") or {}
        self.assertTrue(sub_env.get("ANTHROPIC_API_KEY"))

    async def test_cline_plan_mode_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "cline"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
            lock_file = Path(tmp) / "coder.lock"

            proc = MagicMock()
            proc.returncode = 0
            proc.communicate = AsyncMock(return_value=(b'{"ok": true}', b""))

            with (
                patch.dict(
                    os.environ,
                    {
                        "LBG_CLINE_BIN": str(fake_bin),
                        "LBG_LOCAL_CODER_LOCK_FILE": str(lock_file),
                        "LBG_LOCAL_CODER_SKIP_SLOT_CHECK": "1",
                    },
                ),
                patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)) as mock_exec,
            ):
                res = await gdt.local_coder_run(prompt="Analyse", engine="cline", mode="plan")

        self.assertTrue(res["ok"])
        cmd = list(mock_exec.call_args.args)
        self.assertIn("--json", cmd)
        self.assertIn("-c", cmd)
        self.assertIn("-p", cmd)
        self.assertNotIn("--auto-approve", cmd)

    async def test_file_lock_anti_contention(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "claude"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
            lock_file = Path(tmp) / "coder.lock"
            fd = lock_file.open("a+", encoding="utf-8")
            fcntl.flock(fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                with (
                    patch.dict(
                        os.environ,
                        {
                            "LBG_CLAUDE_BIN": str(fake_bin),
                            "LBG_LOCAL_CODER_LOCK_FILE": str(lock_file),
                            "LBG_LOCAL_CODER_SKIP_SLOT_CHECK": "1",
                        },
                    ),
                    patch("asyncio.create_subprocess_exec", new=AsyncMock()) as mock_exec,
                ):
                    res = await gdt.local_coder_run(prompt="Test lock", engine="claude")
            finally:
                fcntl.flock(fd.fileno(), fcntl.LOCK_UN)
                fd.close()

        self.assertFalse(res["ok"])
        self.assertTrue(res.get("busy"))
        mock_exec.assert_not_called()

    async def test_slot_busy_probe_blocks_launch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "claude"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
            with (
                patch.dict(os.environ, {"LBG_CLAUDE_BIN": str(fake_bin)}),
                patch.object(gdt, "_check_llama_110_slot_busy", return_value=True),
                patch("asyncio.create_subprocess_exec", new=AsyncMock()) as mock_exec,
            ):
                res = await gdt.local_coder_run(prompt="Test slot", engine="claude")

        self.assertFalse(res["ok"])
        self.assertTrue(res.get("busy"))
        self.assertTrue(res.get("slot_busy"))
        mock_exec.assert_not_called()

    async def test_timeout_kills_process(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "claude"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
            lock_file = Path(tmp) / "coder.lock"

            proc = MagicMock()
            proc.returncode = None
            proc.kill = MagicMock()
            proc.wait = AsyncMock(return_value=-9)
            proc.communicate = AsyncMock(side_effect=asyncio.TimeoutError)

            with (
                patch.dict(
                    os.environ,
                    {
                        "LBG_CLAUDE_BIN": str(fake_bin),
                        "LBG_LOCAL_CODER_LOCK_FILE": str(lock_file),
                        "LBG_LOCAL_CODER_SKIP_SLOT_CHECK": "1",
                    },
                ),
                patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)),
            ):
                res = await gdt.local_coder_run(prompt="Lent", engine="claude", timeout_s=30)

        self.assertFalse(res["ok"])
        proc.kill.assert_called_once()
        proc.wait.assert_awaited_once()

    async def test_validation_errors(self) -> None:
        res_empty = await gdt.local_coder_run(prompt="   ")
        self.assertFalse(res_empty["ok"])

        res_engine = await gdt.local_coder_run(prompt="Fais X", engine="gpt4")
        self.assertFalse(res_engine["ok"])


class LocalCoderRoutingTests(unittest.TestCase):
    def test_registration_and_routing(self) -> None:
        self.assertIn("local_coder_run", gdt.TOOL_DISPATCH)
        self.assertEqual(gdt.TOOL_CATEGORIES.get("local_coder_run"), "core_dev")
        schema_names = {entry["function"]["name"] for entry in gdt.OPENAI_TOOLS_SCHEMA}
        self.assertIn("local_coder_run", schema_names)

        selected = gal.select_tools_for_prompt("Délègue ce refactor à Claude Code")
        self.assertIn("local_coder_run", selected)
        self.assertTrue(gal.is_gladys_dev_agent_request("Délègue ce refactor à Claude Code"))
        self.assertIsNotNone(rt._DEV_AGENT_TRIGGERS_RE.search("claude code"))
        self.assertIsNotNone(rt._DEV_AGENT_TRIGGERS_RE.search("utilise local_coder_run"))
