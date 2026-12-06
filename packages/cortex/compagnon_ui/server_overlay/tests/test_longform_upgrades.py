"""Tests unitaires pour le Fact-Check SearXNG et le Plan Visuel Hybride GPU (Chantier 3)."""

from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_REPO_ROOT = Path(__file__).resolve().parents[5]
_SCE_DIR = _REPO_ROOT / "tools" / "studio_content_engine"
for p in (str(_REPO_ROOT), str(_SCE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import longform_script_builder as lsb  # noqa: E402
import tools.gladys_web_search as gws  # noqa: E402


class LongformUpgradesTests(unittest.TestCase):
    def test_extract_factual_claims(self) -> None:
        ep = copy.deepcopy(lsb.CANONICAL_EPISODES["moe_8gb_r720"])
        claims = lsb.extract_factual_claims(ep, max_claims=8)
        self.assertGreaterEqual(len(claims), 4)
        self.assertLessEqual(len(claims), 8)
        for c in claims:
            self.assertIn("chapter_index", c)
            self.assertIn("search_query", c)
            self.assertTrue(len(c["search_query"]) > 3)

    def test_fact_check_episode_searxng_mocked_ok_and_offline(self) -> None:
        ep = copy.deepcopy(lsb.CANONICAL_EPISODES["moe_8gb_r720"])

        def _fake_ok(query: str, limit: int = 2, timeout: float = 5.0):
            return [{"title": f"Doc {query[:20]}", "url": "https://github.com/ggml-org/llama.cpp", "snippet": "ok"}]

        with patch.object(gws, "gladys_search", side_effect=_fake_ok):
            fc_ok = lsb.fact_check_episode_searxng(ep, max_claims=4)
        self.assertEqual(fc_ok["status"], "ok")
        self.assertEqual(fc_ok["checked_count"], 4)
        self.assertEqual(fc_ok["verified_count"], 4)
        self.assertEqual(fc_ok["flagged_count"], 0)
        self.assertTrue(fc_ok["discovered_sources"])

        call_count = 0

        def _fake_offline(query: str, limit: int = 2, timeout: float = 5.0):
            nonlocal call_count
            call_count += 1
            raise ConnectionError("SearXNG down")

        with patch.object(gws, "gladys_search", side_effect=_fake_offline):
            fc_off = lsb.fact_check_episode_searxng(ep, max_claims=6)
        self.assertEqual(fc_off["status"], "searxng_offline")
        self.assertEqual(call_count, 1)

    def test_build_hybrid_visual_plan_caps_wan_shots(self) -> None:
        ep = copy.deepcopy(lsb.CANONICAL_EPISODES["moe_8gb_r720"])
        vp = lsb.build_hybrid_visual_plan(ep, max_wan_hero_shots=3)
        self.assertLessEqual(vp["wan_hero_count"], 3)
        self.assertGreater(vp["godot_3d_count"] + vp["slide_count"], 0)
        self.assertGreater(vp["gpu_time_saved_pct"], 0.0)
        self.assertEqual(vp["shots"][0]["visual_mode"], "wan22_hero")
        self.assertTrue(vp["shots"][0]["wan_prompt_16x9"])

    def test_export_markdown_review_includes_fact_check_and_visual_plan(self) -> None:
        with patch.object(
            gws,
            "gladys_search",
            return_value=[{"title": "llama.cpp", "url": "https://github.com/ggml-org/llama.cpp", "snippet": "MoE"}],
        ):
            ep = lsb.generate_longform_episode(topic=None, target_minutes=5.0, enable_fact_check=True, max_wan_hero_shots=4)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            json_p = tmp_p / "script_long.json"
            md_p = tmp_p / "BROUILLON_A_VALIDER.md"
            lsb.export_markdown_review(ep, json_p, md_p)
            md_text = md_p.read_text(encoding="utf-8")

        self.assertIn("Vérification Factuelle Automatique (SearXNG 0 €)", md_text)
        self.assertIn("[SOURCE OK]", md_text)
        self.assertIn("Plan Visuel Hybride GPU (Wan 2.2 Héros + Godot 3D + Slides)", md_text)
        self.assertIn("`wan22_hero`", md_text)


if __name__ == "__main__":
    unittest.main()
