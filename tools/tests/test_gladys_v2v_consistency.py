"""Tests unitaires pour le chaînage temporel et le fenêtrage V2V (Wan 2.1 VACE)."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import gladys_cinematic_pipeline as gcp  # noqa: E402
import gladys_v2v_full_clip as v2v  # noqa: E402


def test_wan_vace_workflow_no_chaining_unchanged() -> None:
    wf = gcp.build_wan_vace_multiref_workflow(
        prompt="cyber idol",
        ref_image_name="gladys_refs/style_ref.png",
        ref_video_name="gladys_refs/seg_00_ctrl.mp4",
        width=384,
        height=672,
        frames=81,
        control_mode="canny",
    )
    assert wf["7"]["inputs"]["length"] == 81
    assert wf["7"]["inputs"]["control_video"] == ["12c", 0]
    assert "control_masks" not in wf["7"]["inputs"]
    for forbidden in ("12b_trim", "13", "14", "15", "16a", "18b"):
        assert forbidden not in wf


def test_wan_vace_workflow_with_chaining_overlap_masks() -> None:
    wf = gcp.build_wan_vace_multiref_workflow(
        prompt="cyber idol",
        ref_image_name="gladys_refs/anchor_ref.png",
        ref_video_name="gladys_refs/seg_01_ctrl.mp4",
        prev_tail_video_name="gladys_refs/seg_01_tail.mp4",
        overlap_frames=5,
        width=384,
        height=672,
        frames=85,
        control_mode="canny",
    )
    assert wf["7"]["inputs"]["length"] == 85
    assert wf["12b_trim"]["inputs"]["length"] == 80
    assert wf["14c"]["inputs"]["length"] == 5
    assert wf["15"]["class_type"] == "ImageBatch"
    assert wf["15"]["inputs"] == {"image1": ["14c", 0], "image2": ["12c", 0]}
    assert wf["16a"]["inputs"]["value"] == 0.0
    assert wf["16c"]["inputs"]["amount"] == 5
    assert wf["17a"]["inputs"]["value"] == 1.0
    assert wf["17c"]["inputs"]["amount"] == 80
    assert wf["7"]["inputs"]["control_video"] == ["15", 0]
    assert wf["7"]["inputs"]["control_masks"] == ["18b", 0]


def test_build_segment_plan_windowed_with_overlap() -> None:
    plan = v2v.build_segment_plan(
        157.6,
        seg_len_sec=5.0,
        start_sec=5.0,
        duration_sec=15.0,
        overlap_frames=5,
    )
    assert len(plan) == 3
    assert [(s["start_sec"], s["end_sec"]) for s in plan] == [
        (5.0, 10.0),
        (10.0, 15.0),
        (15.0, 20.0),
    ]
    assert [s["frames"] for s in plan] == [81, 85, 85]
    assert [s["overlap_frames"] for s in plan] == [0, 5, 5]
    assert [s["new_frames"] for s in plan] == [81, 80, 80]


def test_style_presets_available() -> None:
    assert "cyber_idol_3d" in v2v.STYLE_PRESETS
    assert "photoreal_cyborg" in v2v.STYLE_PRESETS
    assert v2v.STYLE_PRESETS["cyber_idol_3d"]["default_strength"] == 0.78
