"""Tests — routage desktop portable-sds / pc (overlay)."""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

_OVERLAY = Path(__file__).resolve().parents[1]
if str(_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_OVERLAY))

# Stubs pour import hors venv Orch (httpx / settings)
sys.modules.setdefault("httpx", types.ModuleType("httpx"))
sys.modules["src.http_timeouts"] = SimpleNamespace(httpx_timeout=lambda **_k: None)
sys.modules["src.settings"] = SimpleNamespace(Settings=object)

import desktop_dispatch as dd  # noqa: E402


class DesktopDispatchTargets(unittest.TestCase):
    def test_infer_open_app_keeps_notepad(self) -> None:
        action = dd.infer_open_app_from_text("ouvre notepad sur PORTABLE-SDS")
        assert action is not None
        self.assertEqual(action["app"], "notepad")
        action_pp = dd.infer_open_app_from_text("ouvre notepad++ sur le portable")
        assert action_pp is not None
        self.assertEqual(action_pp["app"], "notepadpp")

    def test_infer_open_app_vqhd_typo(self) -> None:
        action = dd.infer_open_app_from_text("ouvre vqhd sur mon pc (.10)")
        assert action is not None
        self.assertEqual(action["app"], "vghd")

    def test_infer_open_app_notpad_typo_and_dot10_locus(self) -> None:
        for prompt in (
            "Bonjour Lia, tu peux ouvrir Notpad sur .10 ?",
            "tu peux ouvrir Notpad sur .10 ?",
        ):
            self.assertTrue(dd.wants_desktop_open(prompt), prompt)
            action = dd.infer_open_app_from_text(prompt)
            assert action is not None
            self.assertEqual(action["app"], "notepad")
            self.assertEqual(dd.infer_desktop_target_id(prompt), "pc")

        self.assertEqual(dd.infer_desktop_target_id("ouvre un terminal sur .143"), "omarchy")
        self.assertEqual(dd.infer_desktop_target_id("ouvre htop sur .142"), "hands")

    def test_infer_portable_sds(self) -> None:
        self.assertEqual(
            dd.infer_desktop_target_id("tu peux ouvrir notepad sur PORTABLE-SDS"),
            "portable",
        )
        self.assertEqual(
            dd.infer_desktop_target_id("ouvre notepad sur le portable"),
            "portable",
        )
        self.assertIsNone(dd.infer_desktop_target_id("ouvre notepad"))

    def test_resolve_portable_fallback_lab(self) -> None:
        settings = SimpleNamespace(
            cortex_agent_desktop_url="",
            agent_windows_url="",
            httpx_agent_execute_read_s=30,
        )
        url, label, tid = dd.resolve_desktop_worker(
            "ouvre notepad sur PORTABLE-SDS",
            settings=settings,
        )
        self.assertEqual(tid, "portable")
        self.assertIn("192.168.0.77", url)
        self.assertIn("portable", label.lower())

    def test_resolve_default_pc(self) -> None:
        settings = SimpleNamespace(
            cortex_agent_desktop_url="http://192.168.0.10:5005",
            agent_windows_url="",
            httpx_agent_execute_read_s=30,
        )
        url, label, tid = dd.resolve_desktop_worker(
            "ouvre notepad sur mon pc",
            settings=settings,
        )
        self.assertEqual(tid, "pc")
        self.assertIn("192.168.0.10", url)

    def test_session0_risk_from_probe(self) -> None:
        self.assertFalse(dd._session0_risk_from_probe(None))
        self.assertFalse(dd._session0_risk_from_probe({"session": {"session0_risk": False}}))
        self.assertTrue(dd._session0_risk_from_probe({"session": {"session0_risk": True}}))

    def test_annotate_session0_auto(self) -> None:
        raw = {"ok": True, "content": "ok vghd", "desktop": {"target": "pc"}}
        out = dd._annotate_session0_auto(raw, {"ok": True, "note": "session0_auto_ok"})
        self.assertIn("remédiation auto", out["content"])
        self.assertEqual(out["desktop"]["session0_auto"]["note"], "session0_auto_ok")
        unchanged = dd._annotate_session0_auto({"ok": True, "content": "x"}, None)
        self.assertEqual(unchanged["content"], "x")


if __name__ == "__main__":
    unittest.main()
