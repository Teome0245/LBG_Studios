"""Tests unitaires pour tools/studio_content_engine/studio3d_director.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import studio3d_director as director  # noqa: E402


def test_list_presets_includes_showcases_and_micro_sketches() -> None:
    presets = director.list_director_presets()
    assert "villa_showcase" in presets
    assert "lounge_duo" in presets
    assert "lia_server_3am" in presets
    assert "invisible_bug_duel" in presets


def test_build_storyboard_from_micro_sketch_preset() -> None:
    sb = director.build_godot_storyboard("lia_server_3am", secondary_avatar="Aurora.vrm")
    assert sb["stage"] == "tech_stage"
    assert len(sb["actors"]) == 2
    assert len(sb["shots"]) == 8
    assert sb["shots"][0]["start"] == 0.0
    assert sb["shots"][-1]["end"] == pytest.approx(25.0, abs=0.5)
    assert any(s.get("pose") == "walk" for s in sb["shots"])


def test_build_storyboard_lounge_duo_has_two_actors_and_props() -> None:
    sb = director.build_godot_storyboard("lounge_duo")
    assert sb["stage"] == "lounge_suite"
    assert len(sb["actors"]) == 2
    assert len(sb["props"]) >= 2
    assert len(sb["shots"]) == 4


def test_shoot_storyboard_dry_run_writes_json_files(tmp_path: Path) -> None:
    res = director.shoot_storyboard("villa_showcase", mode="dry_run", out_dir=tmp_path)
    assert res["ok"] is True
    assert res["shots_count"] == 4
    sb_file = Path(res["storyboard_path"])
    pkg_file = Path(res["packaging_path"])
    assert sb_file.is_file()
    assert pkg_file.is_file()
    data = json.loads(sb_file.read_text(encoding="utf-8"))
    assert data["stage"] == "villa_terrace"
    assert any(s.get("pose") == "sit" for s in data["shots"])
