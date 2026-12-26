"""Tests Lot 3 Studio Vidéo : Wan 2.1 VACE First-Last-Frame (3D -> Live) & Remotion Director."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"
STUDIO_DIR = TOOLS_DIR / "studio_content_engine"

for p in (str(TOOLS_DIR), str(STUDIO_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import game_to_real_pipeline as g2r  # noqa: E402
import gladys_cinematic_pipeline as gcp  # noqa: E402
import remotion_director as rd  # noqa: E402


def test_build_wan_vace_flf_workflow_structure() -> None:
    wf = gcp.build_wan_vace_flf_workflow(
        start_image_name="start_3d.png",
        end_image_name="end_real.png",
        prompt="transition test",
        width=480,
        height=832,
        frames=33,
        steps=16,
    )
    # Longueur alignee 4k+1 -> 33, donc 31 frames intermediaires
    assert wf["7"]["inputs"]["length"] == 33
    assert wf["22c"]["inputs"]["amount"] == 31
    assert wf["25c"]["inputs"]["amount"] == 31
    # Masques 0.0 (first), 1.0 (mid), 0.0 (last)
    assert wf["24a"]["inputs"]["value"] == 0.0
    assert wf["25a"]["inputs"]["value"] == 1.0
    assert wf["7"]["inputs"]["control_video"] == ["23b", 0]
    assert wf["7"]["inputs"]["control_masks"] == ["27", 0]
    # Identite ancree sur end_real.png
    assert wf["6"]["inputs"]["image"] == "end_real.png"
    assert wf["7"]["inputs"]["reference_image"] == ["6", 0]


def test_game_to_real_pipeline_dry_run_and_mocked_live(tmp_path: Path) -> None:
    start_png = tmp_path / "start_3d.png"
    end_png = tmp_path / "end_real.png"
    start_png.write_bytes(b"PNG_START")
    end_png.write_bytes(b"PNG_END")

    out_dry = tmp_path / "out_dry"
    res_dry = g2r.run_game_to_real(
        start_image=str(start_png),
        end_image=str(end_png),
        out_dir=out_dry,
        frames=25,
        mode="dry_run",
    )
    assert res_dry["ok"] is True
    assert res_dry["frames"] == 25
    assert (out_dry / "wan_vace_flf_workflow.json").is_file()
    assert (out_dry / "manifest.json").is_file()

    out_live = tmp_path / "out_live"

    def fake_upload(file_path: Path, base_url: str = "", subfolder: str = "gladys_refs"):
        return {"ok": True, "name": file_path.name, "subfolder": subfolder}

    def fake_trigger(workflow_path=None, workflow_graph=None, base_url: str = ""):
        assert workflow_graph is not None
        assert workflow_graph["20"]["inputs"]["image"] == "gladys_refs/start_3d.png"
        assert workflow_graph["21"]["inputs"]["image"] == "gladys_refs/end_real.png"
        return {"ok": True, "prompt_id": "pid-flf-123"}

    def fake_wait(prompt_id: str, dest_path: Path, base_url: str = "", timeout_s: float = 900.0):
        assert prompt_id == "pid-flf-123"
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(b"MP4_MOCK")
        return {"ok": True}

    with (
        patch.object(g2r.gcp, "upload_media_to_comfyui", side_effect=fake_upload),
        patch.object(g2r.gcp, "trigger_workflow", side_effect=fake_trigger),
        patch.object(g2r.gcp, "wait_for_comfyui_video", side_effect=fake_wait),
    ):
        res_live = g2r.run_game_to_real(
            start_image=str(start_png),
            end_image=str(end_png),
            out_dir=out_live,
            frames=25,
            mode="live",
        )
    assert res_live["ok"] is True
    assert res_live["prompt_id"] == "pid-flf-123"
    assert Path(res_live["morph_video"]).is_file()


def test_remotion_studio_and_director_dry_run(tmp_path: Path) -> None:
    rem_dir = STUDIO_DIR / "remotion_studio"
    for rel in (
        "package.json",
        "tsconfig.json",
        "props.example.json",
        "src/index.ts",
        "src/Root.tsx",
        "src/PrimeWorldPulse.tsx",
    ):
        assert (rem_dir / rel).is_file(), f"Manquant: {rel}"

    props_out = tmp_path / "props.json"
    res = rd.run_director(
        props_out=props_out,
        fetch_live=False,
        customize="Mettre en avant les 8 colonies",
        fmt="portrait",
        dry_run=True,
    )
    assert res["ok"] is True
    assert props_out.is_file()
    loaded = json.loads(props_out.read_text(encoding="utf-8"))
    assert loaded["day"] >= 1
    assert loaded["colonies_count"] == 8
    cmd = res["claude_customize_cmd"]
    assert "--bare" in cmd
    assert "--strict-mcp-config" in cmd
    assert "Read,Edit,Write" in cmd


def test_build_wan22_i2v_14b_gguf_workflow_structure() -> None:
    wf_no_up = gcp.build_wan22_i2v_14b_gguf_workflow(
        prompt="cinematic test",
        start_image_name="gladys_refs/keyframe_a_anubis.png",
        width=544,
        height=960,
        frames=65,
        steps=6,
    )
    assert wf_no_up["1a"]["class_type"] == "UnetLoaderGGUF"
    assert wf_no_up["1b"]["class_type"] == "UnetLoaderGGUF"
    assert wf_no_up["2a"]["class_type"] == "LoraLoaderModelOnly"
    assert wf_no_up["2b"]["class_type"] == "LoraLoaderModelOnly"
    assert wf_no_up["5"]["inputs"]["vae_name"] == "wan_2.1_vae.safetensors"
    assert wf_no_up["10"]["class_type"] == "WanImageToVideo"
    assert wf_no_up["10"]["inputs"]["width"] == 544
    assert wf_no_up["10"]["inputs"]["height"] == 960
    assert wf_no_up["10"]["inputs"]["length"] == 65
    assert wf_no_up["10"]["inputs"]["start_image"] == ["9", 0]
    assert wf_no_up["11"]["class_type"] == "KSamplerAdvanced"
    assert wf_no_up["11"]["inputs"]["start_at_step"] == 0
    assert wf_no_up["11"]["inputs"]["end_at_step"] == 3
    assert wf_no_up["11"]["inputs"]["cfg"] == 1.0
    assert wf_no_up["12"]["class_type"] == "KSamplerAdvanced"
    assert wf_no_up["12"]["inputs"]["start_at_step"] == 3
    assert wf_no_up["12"]["inputs"]["end_at_step"] == 10000
    assert wf_no_up["12"]["inputs"]["cfg"] == 1.0
    assert "14" not in wf_no_up
    assert wf_no_up["17"]["inputs"]["images"] == ["13", 0]

    wf_up = gcp.build_wan22_i2v_14b_gguf_workflow(
        prompt="cinematic test upscale",
        start_image_name="gladys_refs/keyframe_a_anubis.png",
        width=544,
        height=960,
        frames=65,
        steps=6,
        upscale_model="4x-UltraSharp.pth",
        upscale_width=1080,
        upscale_height=1920,
    )
    assert wf_up["14"]["class_type"] == "UpscaleModelLoader"
    assert wf_up["14"]["inputs"]["model_name"] == "4x-UltraSharp.pth"
    assert wf_up["15"]["class_type"] == "ImageUpscaleWithModel"
    assert wf_up["16"]["class_type"] == "ImageScale"
    assert wf_up["16"]["inputs"]["width"] == 1080
    assert wf_up["16"]["inputs"]["height"] == 1920
    assert wf_up["17"]["inputs"]["images"] == ["16", 0]


def test_quality_first_profile_and_dry_run(tmp_path: Path) -> None:
    prof = gcp.QUALITY_FIRST_PROFILE
    assert prof["backend"] == "wan22_14b_gguf"
    assert prof["upscale_model"] == "4x-UltraSharp.pth"
    assert prof["target_fps"] == 24
    assert prof["timeout_s"] == 3600.0

    kf = tmp_path / "kf_portrait.png"
    kf.write_bytes(b"PNG_FAKE")
    res = gcp.run_quality_clip(image_path=kf, prompt="hero portrait", dry_run=True)
    assert res["ok"] is True
    assert res["dry_run"] is True
    assert res["timeout_s"] == 3600.0
    assert res["target_fps"] == 24
    assert res["interpolate_fps"] is True
    assert res["upscale_model"] == "4x-UltraSharp.pth"
    wf_path = Path(res["workflow_path"])
    assert wf_path.is_file()
    wf_data = json.loads(wf_path.read_text(encoding="utf-8"))
    assert wf_data["14"]["inputs"]["model_name"] == "4x-UltraSharp.pth"
    wf_path.unlink(missing_ok=True)
    try:
        wf_path.parent.rmdir()
    except OSError:
        pass


def test_quality_sequence_dry_run_continuous_and_multishot(tmp_path: Path) -> None:
    kf1 = tmp_path / "kf1.png"
    kf2 = tmp_path / "kf2.png"
    kf1.write_bytes(b"PNG1")
    kf2.write_bytes(b"PNG2")

    cont_dir = tmp_path / "cont"
    res_cont = gcp.run_quality_sequence(
        plan_cfg={
            "name": "cont_12s",
            "work_dir": str(cont_dir),
            "output_mp4": str(tmp_path / "cont.mp4"),
            "shots": [
                {
                    "id": "shot01",
                    "start_image": str(kf1),
                    "segments": 3,
                    "prompts": ["p1", "p2", "p3"],
                }
            ],
        },
        dry_run=True,
    )
    assert res_cont["ok"] is True
    assert res_cont["total_segments"] == 3
    assert [e["chained"] for e in res_cont["stitch_preview"]] == [False, True, True]
    assert (cont_dir / "state.json").is_file()
    assert len(res_cont["workflows"]) == 3

    multi_dir = tmp_path / "multi"
    res_multi = gcp.run_quality_sequence(
        plan_cfg={
            "name": "multi_16s",
            "work_dir": str(multi_dir),
            "output_mp4": str(tmp_path / "multi.mp4"),
            "shots": [
                {"id": "s1", "start_image": str(kf1), "segments": 2, "prompts": ["a1", "a2"]},
                {"id": "s2", "start_image": str(kf2), "segments": 2, "prompts": ["b1", "b2"]},
            ],
        },
        dry_run=True,
    )
    assert res_multi["ok"] is True
    assert res_multi["total_segments"] == 4
    assert [e["chained"] for e in res_multi["stitch_preview"]] == [False, True, False, True]
    assert (multi_dir / "state.json").is_file()

