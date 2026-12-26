"""Tests unitaires pour tools/studio_content_engine/lia_lora_dataset_builder.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINE_DIR = REPO_ROOT / "tools" / "studio_content_engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import lia_lora_dataset_builder as ldb


def test_shot_specs_and_blender_script(tmp_path: Path) -> None:
    assert len(ldb.SHOT_SPECS) == 12
    assert len(ldb.POSE_PRESETS) == 4
    visor_hidden = [s for s in ldb.SHOT_SPECS if "Lia_Techwear_Visor" in s.get("hide_meshes", [])]
    assert len(visor_hidden) >= 8
    for s in ldb.SHOT_SPECS:
        assert s["pose"] in ldb.POSE_PRESETS
        assert s["bg"] in ldb.BG_PRESETS
        assert isinstance(s["hide_meshes"], list)
    code = ldb.build_blender_render_script(tmp_path / "lia.vrm", tmp_path / "out")
    assert "import_scene.gltf" in code
    assert "768" in code
    assert "front_close" in code
    assert "J_Bip_L_UpperArm" in code
    assert "J_Bip_R_UpperArm" in code
    assert "hide_render" in code
    assert "world.use_nodes" in code


def test_comfy_workflow_denoise_clamped() -> None:
    wf_low = ldb.build_comfy_img2img_workflow("lia.png", "portrait", "ckpt.safetensors", seed=1, denoise=0.1)
    wf_hi = ldb.build_comfy_img2img_workflow("lia.png", "portrait", "ckpt.safetensors", seed=2, denoise=0.95)
    assert wf_low["6"]["inputs"]["denoise"] == 0.38
    assert wf_hi["6"]["inputs"]["denoise"] == 0.52


def test_check_strata_and_comfyui_guards() -> None:
    # Strata actif -> blocage anti-OOM
    r_strata = ldb.check_strata_and_comfyui(
        http_fn=lambda url, **_kw: (True, {"active": True}) if "/strata/status" in url else (True, {})
    )
    assert r_strata["can_use_comfy"] is False
    assert r_strata["reason"] == "strata_active_gpu_busy"

    # ComfyUI offline -> fallback render_only
    r_off = ldb.check_strata_and_comfyui(
        http_fn=lambda url, **_kw: (True, {"active": False}) if "/strata/status" in url else (False, {"error": "down"})
    )
    assert r_off["can_use_comfy"] is False
    assert r_off["reason"] == "comfyui_unavailable_or_missing_nodes"

    # Tout OK -> checkpoint détecté
    r_ok = ldb.check_strata_and_comfyui(
        http_fn=lambda url, **_kw: (True, {"active": False})
        if "/strata/status" in url
        else (
            True,
            {
                "LoadImage": {},
                "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["sdxl_base.safetensors"]]}}},
            },
        )
    )
    assert r_ok["can_use_comfy"] is True
    assert r_ok["checkpoint"] == "sdxl_base.safetensors"


def test_contact_sheet_and_manifest(tmp_path: Path) -> None:
    imgs: list[Path] = []
    for i in range(4):
        p = tmp_path / f"shot_{i}.png"
        Image.new("RGB", (128, 128), (40 * i, 120, 200)).save(p)
        imgs.append(p)
    sheet = ldb.build_contact_sheet(imgs, tmp_path / "contact_sheet.jpg", cols=2, cell_size=128)
    assert sheet.is_file()
    mp = ldb.write_manifest(
        tmp_path,
        status="ready_for_human_curation",
        mode="render_only",
        refs_3d=imgs,
        variations=[],
        fallback_reason="comfyui_unavailable_or_missing_nodes",
        contact_sheet=sheet,
    )
    data = json.loads(mp.read_text(encoding="utf-8"))
    assert data["refs_3d_count"] == 4
    assert data["variations_count"] == 0
    assert data["status"] == "ready_for_human_curation"


def test_dry_run_no_write(capsys: Any, tmp_path: Path) -> None:
    out_dir = tmp_path / "should_not_exist"
    rc = ldb.main(["--dry-run", "--out-dir", str(out_dir)])
    assert rc == 0
    assert not out_dir.exists()
    data = json.loads(capsys.readouterr().out)
    assert data["dry_run"] is True
    assert data["shots_count"] == 12
