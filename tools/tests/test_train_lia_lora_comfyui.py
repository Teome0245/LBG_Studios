"""Tests unitaires pour tools/studio_content_engine/train_lia_lora_comfyui.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINE_DIR = REPO_ROOT / "tools" / "studio_content_engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import train_lia_lora_comfyui as tl


def test_select_training_images_prioritizes_refs(tmp_path: Path) -> None:
    refs = tmp_path / "refs_3d"
    vars_ = tmp_path / "variations_comfyui"
    refs.mkdir()
    vars_.mkdir()
    for i in range(4):
        (refs / f"r_{i}.png").write_bytes(b"png")
    for i in range(4):
        (vars_ / f"v_{i}.png").write_bytes(b"png")
    sel = tl.select_training_images(tmp_path, max_images=6)
    assert len(sel) == 6
    assert [p.parent.name for p in sel[:4]] == ["refs_3d"] * 4
    assert [p.parent.name for p in sel[4:]] == ["variations_comfyui"] * 2


def test_build_train_lora_workflow_graph() -> None:
    wf = tl.build_train_lora_workflow(["a.png", "b.png", "c.png"], lora_name="lia_test", steps=120, rank=16)
    assert wf["train"]["class_type"] == "TrainLoraNode"
    assert wf["train"]["inputs"]["steps"] == 120
    assert wf["train"]["inputs"]["rank"] == 16
    assert wf["save_lora"]["class_type"] == "SaveLoRA"
    assert wf["save_lora"]["inputs"]["prefix"] == "loras/lia_test"
    assert wf["loss_graph"]["class_type"] == "LossGraphNode"
    assert wf["lora_apply"]["class_type"] == "LoraModelLoader"
    assert wf["preview_save"]["class_type"] == "SaveImage"
    assert "img_batch_01" in wf and "img_batch_02" in wf


def test_check_ready_blocks_when_strata_active() -> None:
    r = tl.check_ready_for_training(
        http_fn=lambda url, **_kw: (True, {"active": True}) if "/strata/status" in url else (True, {"TrainLoraNode": {}})
    )
    assert r["ok"] is False
    assert r["reason"] == "strata_active_gpu_busy"


def test_dry_run_no_write(tmp_path: Path, capsys: Any) -> None:
    refs = tmp_path / "refs_3d"
    refs.mkdir()
    (refs / "front.png").write_bytes(b"png")
    out_dir = tmp_path / "out"
    rc = tl.main(["--dry-run", "--dataset-dir", str(tmp_path), "--out-dir", str(out_dir)])
    assert rc == 0
    assert not out_dir.exists()
    data = json.loads(capsys.readouterr().out)
    assert data["dry_run"] is True
    assert data["images_selected"] == 1
