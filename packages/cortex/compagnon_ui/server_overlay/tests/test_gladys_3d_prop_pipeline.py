"""Tests unitaires pour le pipeline Props 3D ComfyUI (Hunyuan3D 2.1 natif + Direct3D-V3 isolé)."""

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
_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
for p in (str(_TOOLS_DIR), str(_SERVER_OVERLAY)):
    if p not in sys.path:
        sys.path.insert(0, p)

import gladys_3d_prop_pipeline as g3d  # noqa: E402
import gladys_dev_tools as gdt  # noqa: E402


class Gladys3DPropPipelineTests(unittest.TestCase):
    def test_build_hunyuan3d_workflow_uses_native_nodes(self) -> None:
        wf = g3d.build_hunyuan3d_v2_workflow("crate.png", ckpt_name="hunyuan_3d_v2.1.safetensors", steps=18, octree_resolution=256, seed=42)
        self.assertEqual(wf["1"]["class_type"], "LoadImage")
        self.assertEqual(wf["2"]["class_type"], "ImageOnlyCheckpointLoader")
        self.assertEqual(wf["4"]["class_type"], "Hunyuan3Dv2Conditioning")
        self.assertEqual(wf["8"]["class_type"], "VAEDecodeHunyuan3D")
        self.assertEqual(wf["9"]["class_type"], "VoxelToMesh")
        self.assertEqual(wf["10"]["class_type"], "SaveGLB")
        self.assertEqual(wf["7"]["inputs"]["seed"], 42)

    def test_detect_3d_capabilities_parses_mocked_comfyui(self) -> None:
        fake_stats = {
            "system": {"comfyui_version": "0.20.1", "python_version": "3.11.9", "pytorch_version": "2.7.1+cu118"},
            "devices": [{"name": "RTX 3060", "vram_free": 11 * 1024**3}],
        }
        fake_obj = {
            "ImageOnlyCheckpointLoader": {"input": {"required": {"ckpt_name": [["hunyuan_3d_v2.1.safetensors"]]}}},
            "CLIPVisionEncode": {},
            "Hunyuan3Dv2Conditioning": {},
            "EmptyLatentHunyuan3Dv2": {},
            "ModelSamplingAuraFlow": {},
            "KSampler": {},
            "VAEDecodeHunyuan3D": {},
            "VoxelToMesh": {},
            "SaveGLB": {},
        }
        with patch.object(g3d, "_http_get_json", side_effect=[fake_stats, fake_obj]):
            caps = g3d.detect_3d_capabilities("http://127.0.0.1:8188")

        self.assertTrue(caps["ok"])
        self.assertTrue(caps["online"])
        self.assertIn("hunyuan3d_v2", caps["ready_backends"])
        self.assertTrue(caps["backends"]["hunyuan3d_v2"]["ready"])
        self.assertFalse(caps["backends"]["direct3d_v3"]["commercial_cc0_safe"])

    def test_shop_cc0_blocks_direct3d_v3_license(self) -> None:
        res = g3d.generate_3d_prop("ref.png", "helmet_test", backend="direct3d_v3", target="shop_cc0", dry_run=True)
        self.assertFalse(res["ok"])
        self.assertIn("DINOv3", res["error"])

    def test_dry_run_and_export_workflows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            exported = g3d.export_3d_workflows(tmp_path / "wf")
            self.assertTrue(Path(exported["hunyuan3d_v2"]).is_file())
            self.assertTrue(Path(exported["direct3d_v3"]).is_file())

            fake_caps = {
                "ok": True,
                "online": False,
                "backends": {"hunyuan3d_v2": {"ready": False, "missing_nodes": [], "missing_weights": ["hunyuan_3d_v2.1.safetensors"]}},
                "ready_backends": [],
            }
            with (
                patch.object(g3d, "PROPS_OUT_DIR", tmp_path / "props"),
                patch.object(g3d, "detect_3d_capabilities", return_value=fake_caps),
            ):
                res = g3d.generate_3d_prop("crate.png", "SciFi Crate", backend="auto", target="mmo", dry_run=True)
            self.assertTrue(res["ok"])
            self.assertTrue(res["dry_run"])
            self.assertTrue(Path(res["workflow_path"]).is_file())
            self.assertTrue(Path(res["metadata_path"]).is_file())
            meta = json.loads(Path(res["metadata_path"]).read_text(encoding="utf-8"))
            self.assertEqual(meta["target"], "mmo")

    def test_tool_registered_in_gladys_dev_tools(self) -> None:
        schema_names = {entry["function"]["name"] for entry in gdt.OPENAI_TOOLS_SCHEMA}
        self.assertIn("generate_3d_prop_comfyui", gdt.TOOL_DISPATCH)
        self.assertIn("generate_3d_prop_comfyui", schema_names)

        res = asyncio.run(gdt.generate_3d_prop_comfyui(action="generate", image_path="", name="x"))
        self.assertFalse(res["ok"])
        self.assertIn("image_path", res["error"])


if __name__ == "__main__":
    unittest.main()
