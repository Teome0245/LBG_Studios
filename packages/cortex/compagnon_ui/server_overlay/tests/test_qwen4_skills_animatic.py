"""Tests unitaires pour le benchmark LLM (Qwen4/.110/.10), l'audit Skills DoD et le pipeline Animatique -> Anime."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_REPO_ROOT = Path(__file__).resolve().parents[5]
_TOOLS_DIR = _REPO_ROOT / "tools"
_SCE_DIR = _TOOLS_DIR / "studio_content_engine"
_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
for p in (str(_REPO_ROOT), str(_TOOLS_DIR), str(_SCE_DIR), str(_SERVER_OVERLAY)):
    if p not in sys.path:
        sys.path.insert(0, p)

import animatic_to_anime_pipeline as aap  # noqa: E402
import bench_qwen4_vs_local as bql  # noqa: E402
import gladys_dev_tools as gdt  # noqa: E402
import gladys_skill_factory as gsf  # noqa: E402
import micro_sketch_builder as msb  # noqa: E402


class Qwen4SkillsAnimaticTests(unittest.TestCase):
    def test_bench_evaluators_and_markdown_report(self) -> None:
        good_code = (
            "```python\n"
            "def sort_semver(versions: list[str]) -> list[str]:\n"
            "    return sorted(versions, key=lambda v: tuple(int(x) for x in v.lstrip('v').split('.')))\n"
            "```"
        )
        score, note = bql.evaluate_code_answer(good_code)
        self.assertEqual(score, 4, note)

        bad_score, _ = bql.evaluate_code_answer("import os\ndef sort_semver(v): return v")
        self.assertEqual(bad_score, 0)

        good_json = '{"tool": "control_avatar_studio_3d", "arguments": {"action": "set_stage", "stage": "villa_terrace"}}'
        ok_j, note_j = bql.evaluate_json_tool_answer(good_json)
        self.assertTrue(ok_j, note_j)

        md = bql.render_markdown_report(
            [
                {
                    "label": "110",
                    "model": "qwen3-coder-abliterated:30b",
                    "online": True,
                    "speed_fr": {"prompt_tok_s": 28.0, "gen_tok_s": 13.0, "latency_s": 14.2, "completion_tokens": 180},
                    "code_exec": {"score": 4, "max": 4},
                    "json_tool": {"ok": True},
                }
            ]
        )
        self.assertIn("qwen3-coder-abliterated:30b", md)
        self.assertIn("4/4", md)

    def test_skill_factory_audit_and_dod_compliance(self) -> None:
        report = gsf.audit_skills_directory()
        self.assertTrue(report["ok"], f"Skills non conformes DoD: {report.get('missing_dod')}")
        self.assertEqual(report["missing_dod"], [])
        by_name = {d["skill"]: d for d in report["details"]}
        for key_skill in (
            "gladys-code-mode",
            "gladys-3d-props",
            "gladys-cli-anything",
            "gladys-avatar-studio-3d",
            "gladys-cinematic-pipeline",
            "gladys-youtube-studio",
            "gladys-animatic-anime",
        ):
            self.assertIn(key_skill, by_name)
            self.assertTrue(by_name[key_skill]["ok"], f"Skill non conforme DoD: {by_name[key_skill]}")

    def test_animatic_to_anime_dry_run_and_invisible_bug_sketch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(aap, "ANIMATIC_OUT_DIR", Path(tmp)):
                res = aap.run_animatic_to_anime(
                    stage="villa_terrace",
                    avatar="Lia_NeonEcho.vrm",
                    style_preset="cyber_anime",
                    dry_run=True,
                )
            self.assertTrue(res["ok"])
            self.assertTrue(res["dry_run"])
            sb = Path(res["storyboard_da"])
            self.assertTrue(sb.is_file())
            self.assertIn("Wan 2.1 VACE", sb.read_text(encoding="utf-8"))
            self.assertEqual(res["v2v_plan"]["control_mode"], "canny")

        with tempfile.TemporaryDirectory() as tmp_sk:
            with patch.object(msb, "SKETCH_OUT_DIR", Path(tmp_sk)):
                sk = msb.build_micro_sketch(preset="invisible_bug_duel", backend="wan_vace")
            self.assertTrue(sk["ok"])
            self.assertEqual(sk["shot_count"], 8)
            self.assertFalse(sk["dialogue"])

    def test_run_animatic_to_anime_registered_in_gladys(self) -> None:
        schema_names = {entry["function"]["name"] for entry in gdt.OPENAI_TOOLS_SCHEMA}
        self.assertIn("run_animatic_to_anime", gdt.TOOL_DISPATCH)
        self.assertIn("run_animatic_to_anime", schema_names)
        res = asyncio.run(gdt.run_animatic_to_anime(dry_run=True))
        self.assertTrue(res["ok"], json.dumps(res))


if __name__ == "__main__":
    unittest.main()
