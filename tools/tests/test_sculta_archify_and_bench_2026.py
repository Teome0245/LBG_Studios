"""Tests unitaires pour Sculta prop forge, Archify dependency maps, HF radar et bench LLM 2026."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import bench_local_llm_2026 as bench  # noqa: E402
import generate_archify_maps as arch  # noqa: E402
import sculta_prop_forge as sculta  # noqa: E402
import veille_hf_radar_2026 as radar  # noqa: E402


def test_sculta_presets_and_cmd_and_traversal(tmp_path: Path) -> None:
    presets = sculta.list_presets()
    assert presets["ok"] is True
    names = {p["name"] for p in presets["presets"]}
    assert {"sci_fi_crate", "colony_beacon", "terminal_pedestal"} <= names

    cmd = sculta.build_sculta_eval_cmd(
        script_path=tmp_path / "a.sculta",
        glb_out=tmp_path / "a.glb",
        render_out=tmp_path / "a.png",
        strict=True,
        pivot="base",
    )
    assert "--strict" in cmd
    assert "--pivot" in cmd and "base" in cmd
    assert "--scene" in cmd

    with pytest.raises(ValueError):
        sculta.resolve_safe_path(tmp_path, "../escape.glb")


def test_archify_tarjan_cycles_and_scanners(tmp_path: Path) -> None:
    cycles = arch.find_cycles_tarjan(["a", "b", "c", "d"], [("a", "b"), ("b", "a"), ("b", "c"), ("c", "d")])
    assert cycles == [["a", "b"]]

    # Mini package Python
    py_root = tmp_path / "py_pkg"
    (py_root / "backend").mkdir(parents=True)
    (py_root / "backend" / "a.py").write_text("import backend.b\n", encoding="utf-8")
    (py_root / "backend" / "b.py").write_text("from backend import a\n", encoding="utf-8")
    py_graph = arch.scan_python_package(py_root)
    assert py_graph["stats"]["node_count"] == 2
    assert py_graph["stats"]["edge_count"] == 2
    assert py_graph["stats"]["cycle_count"] == 1
    html_out = arch.render_html_map(py_graph)
    assert 'id="graph-data"' in html_out

    # Mini projet GDScript
    gd_root = tmp_path / "gd_pkg"
    (gd_root / "scripts").mkdir(parents=True)
    (gd_root / "scripts" / "hub_db.gd").write_text("class_name HubDb\nextends RefCounted\n", encoding="utf-8")
    (gd_root / "scripts" / "hub_sim.gd").write_text(
        'class_name HubSim\nextends Node\nconst DB = preload("res://scripts/hub_db.gd")\nvar db := HubDb.new()\n',
        encoding="utf-8",
    )
    gd_graph = arch.scan_gdscript_package(gd_root)
    assert gd_graph["stats"]["node_count"] == 2
    assert gd_graph["stats"]["edge_count"] == 1
    assert gd_graph["stats"]["cycle_count"] == 0


def test_radar_hw_fit_and_bench_json_and_report(tmp_path: Path) -> None:
    assert "IQ2_XS" in radar.estimate_hw_fit("llm", "bartowski/Agent-Venus-35BA3B-GGUF")
    assert "Q4_0" in radar.estimate_hw_fit("llm", "bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF")
    assert "small-VRAM" in radar.estimate_hw_fit("llm", "bpx03/Qwen4-35B-A3B-KF4-DenseINT8-QEngine")

    assert bench.validate_json_tool_response('{"tool":"ping","target":"192.168.0.110"}') is True
    assert bench.validate_json_tool_response('```json\n{"tool":"ping","target":"192.168.0.110"}\n```') is True
    assert bench.validate_json_tool_response("not json") is False

    # Vérifie le garde-fou slot occupé
    def _busy_req(url: str, **kwargs):
        return True, 200, [{"id": 0, "is_processing": True}]

    free, reason = bench.check_llama_slot_free("http://192.168.0.110:8085", req_fn=_busy_req)
    assert free is False and "busy_slots=1" in reason

    md = bench.render_markdown_report(
        [
            {
                "label": ".110:8085",
                "base_url": "http://192.168.0.110:8085",
                "model": "qwen3-coder-30b",
                "status": "completed",
                "avg_eval_tok_s": 4.5,
                "avg_prompt_tok_s": 12.0,
                "results": [
                    {
                        "prompt": "json_tool_call",
                        "ok": True,
                        "eval_tok_s": 4.5,
                        "prompt_tok_s": 12.0,
                        "completion_tokens": 18,
                        "elapsed_s": 4.0,
                        "json_valid": True,
                    }
                ],
            }
        ],
        win10_payload={
            "candidates": [
                {
                    "candidate": "cascade3",
                    "model": "Nemotron-Labs-Cascade-3-30B-A3B-Q4_0.gguf",
                    "status": "completed",
                    "avg_eval_tok_s": 51.2,
                    "avg_prompt_tok_s": 180.0,
                    "results": [{"prompt": "json_tool_call", "json_valid": True}],
                }
            ]
        },
    )
    assert "39.25 tok/s" in md
    assert "cascade3" in md
    assert "51.2" in md
    assert json.loads(json.dumps({"ok": True}))["ok"] is True
