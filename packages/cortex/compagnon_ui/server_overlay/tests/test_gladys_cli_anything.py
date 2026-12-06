"""Tests unitaires pour le pont CLI-Anything / CLI-Hub (.143)."""

from __future__ import annotations

import asyncio
import json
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
import gladys_cli_anything as gca  # noqa: E402
import gladys_dev_tools as gdt  # noqa: E402


class GladysCliAnythingTests(unittest.TestCase):
    def test_status_detects_isolated_venv_and_libreoffice(self) -> None:
        st = gca.get_status()
        self.assertTrue(st["ok"])
        self.assertTrue(st["venv_exists"])
        self.assertIn("libreoffice", st["installed_harnesses"])
        self.assertTrue(st["host_apps"]["libreoffice"]["installed"])

    def test_protected_pipelines_blocked_by_default(self) -> None:
        for protected in ("blender", "comfyui"):
            res = gca.install_harness(protected)
            self.assertFalse(res["ok"])
            self.assertTrue(res.get("protected"))
            self.assertIn("bloqué", res["error"])

    def test_invalid_names_rejected(self) -> None:
        res_inst = gca.install_harness("libreoffice; rm -rf /")
        self.assertFalse(res_inst["ok"])
        self.assertIn("invalide", res_inst["error"])

        res_run = gca.run_harness("../evil", ["--help"])
        self.assertFalse(res_run["ok"])
        self.assertIn("invalide", res_run["error"])

    def test_run_harness_parses_json_output(self) -> None:
        fake_proc = MagicMock(returncode=0, stdout=json.dumps({"ok": True, "doc": "demo.pdf"}), stderr="")
        with (
            patch.object(gca, "_resolve_harness_bin", return_value="/usr/local/bin/cli-anything-libreoffice"),
            patch("subprocess.run", return_value=fake_proc) as mock_run,
        ):
            res = gca.run_harness("libreoffice", ["--json", "document", "info"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["parsed_json"], {"ok": True, "doc": "demo.pdf"})
        mock_run.assert_called_once()

    def test_tool_registered_and_routed_in_agent_loop(self) -> None:
        schema_names = {entry["function"]["name"] for entry in gdt.OPENAI_TOOLS_SCHEMA}
        self.assertIn("cli_anything_bridge", gdt.TOOL_DISPATCH)
        self.assertIn("cli_anything_bridge", schema_names)

        self.assertTrue(gal.is_gladys_dev_agent_request("Crée un PDF avec LibreOffice"))
        selected = gal.select_tools_for_prompt("Convertis ce document via LibreOffice")
        self.assertIn("cli_anything_bridge", selected)
        self.assertIn("search_tools", selected)

        res_status = asyncio.run(gdt.cli_anything_bridge(action="status"))
        self.assertTrue(res_status["ok"])
        self.assertIn("libreoffice", res_status["installed_harnesses"])


if __name__ == "__main__":
    unittest.main()
