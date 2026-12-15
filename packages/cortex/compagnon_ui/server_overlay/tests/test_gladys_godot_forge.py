"""Tests unitaires pour la forge Godot 4.6 Gladys (`gladys_godot_forge.py` + intégration Gladys)."""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
_REPO_ROOT = _SERVER_OVERLAY.parent.parent.parent.parent
if str(_SERVER_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_SERVER_OVERLAY))

import gladys_agent_loop as gal
import gladys_dev_tools as gdt
from route_turn import route_turn


def _load_repo_tool(name: str):
    path = _REPO_ROOT / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ggf = _load_repo_tool("gladys_godot_forge")


class GladysGodotForgeTests(unittest.TestCase):
    def test_status_and_list_addons(self) -> None:
        st = ggf.forge_status()
        self.assertTrue(st["ok"])
        self.assertIn("stack_10", st)
        self.assertEqual(len(st["stack_10"]), 10)

        addons = ggf.list_addons()
        self.assertTrue(addons["ok"])
        limbo = addons["installable_addons"]["limboai"]
        self.assertEqual(limbo["version"], "v1.8.1")
        self.assertIn("gdextension-4.6.zip", limbo["url"])
        self.assertEqual(
            addons["stack_10"]["voxel_tools"]["status"],
            "unsupported_custom_engine",
        )

    def test_init_project_and_enable_jolt_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sandbox = Path(td)
            res = ggf.init_project("proto_test", physics="default", sandbox_root=sandbox)
            self.assertTrue(res["ok"])
            proj_dir = Path(res["project_dir"])
            self.assertTrue((proj_dir / "project.godot").is_file())
            self.assertTrue((proj_dir / "scenes" / "main.tscn").is_file())
            self.assertTrue((proj_dir / "scripts" / "main.gd").is_file())

            j1 = ggf.enable_jolt(str(proj_dir))
            self.assertTrue(j1["ok"])
            self.assertTrue(j1["changed"])
            self.assertIn('3d/physics_engine="Jolt Physics"', (proj_dir / "project.godot").read_text(encoding="utf-8"))

            j2 = ggf.enable_jolt(str(proj_dir))
            self.assertTrue(j2["ok"])
            self.assertFalse(j2["changed"])

            res_jolt = ggf.init_project("proto_jolt", physics="jolt", sandbox_root=sandbox)
            self.assertTrue(res_jolt["ok"])
            txt = (Path(res_jolt["project_dir"]) / "project.godot").read_text(encoding="utf-8")
            self.assertIn('3d/physics_engine="Jolt Physics"', txt)

    def test_protected_prod_o2_refused(self) -> None:
        for prod_rel in ("packages/prime-client", "packages/prime-hub"):
            prod_path = _REPO_ROOT / prod_rel
            res_jolt = ggf.enable_jolt(str(prod_path))
            self.assertFalse(res_jolt["ok"])
            self.assertIn("protégé", res_jolt["error"])

            res_addon = ggf.install_addon(str(prod_path), "limboai", dry_run=True)
            self.assertFalse(res_addon["ok"])
            self.assertIn("protégé", res_addon["error"])

            res_mcp = ggf.mcp_call("create_scene", {"projectPath": str(prod_path), "scenePath": "scenes/x.tscn"})
            self.assertFalse(res_mcp["ok"])
            self.assertIn("protégé", res_mcp["error"])

        res_init = ggf.init_project("prime-client", sandbox_root=_REPO_ROOT / "packages")
        self.assertFalse(res_init["ok"])
        self.assertIn("protégé", res_init["error"])

    def test_install_addon_dry_run_and_rejections(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sandbox = Path(td)
            init_res = ggf.init_project("addon_demo", physics="jolt", sandbox_root=sandbox)
            proj_dir = init_res["project_dir"]

            for key in ("terrain3d", "limboai", "effekseer"):
                r = ggf.install_addon(proj_dir, key, dry_run=True)
                self.assertTrue(r["ok"], msg=f"addon={key}: {r}")
                self.assertTrue(r["dry_run"])
                self.assertIn("url", r)

            r_vox = ggf.install_addon(proj_dir, "voxel_tools", dry_run=True)
            self.assertFalse(r_vox["ok"])
            self.assertIn("custom", r_vox["error"])

            r_bad = ggf.install_addon(proj_dir, "inexistant_addon", dry_run=True)
            self.assertFalse(r_bad["ok"])

    def test_optimize_glb_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            dummy_glb = Path(td) / "prop.glb"
            dummy_glb.write_bytes(b"glTF")
            r = ggf.optimize_glb(str(dummy_glb), simplify=0.5, compress=True, dry_run=True)
            self.assertTrue(r["ok"])
            self.assertTrue(r["dry_run"])
            self.assertIn("-si", r["command"])
            self.assertIn("0.5", r["command"])
            self.assertIn("-cc", r["command"])

    def test_gladys_wiring_routing_and_code_mode(self) -> None:
        self.assertIn("godot_game_forge", gdt.TOOL_CATEGORIES)
        self.assertEqual(gdt.TOOL_CATEGORIES["godot_game_forge"], "studio_3d")

        selected = gal.select_tools_for_prompt("Peux-tu créer un prototype de jeu Godot avec LimboAI et godot-mcp ?")
        self.assertIn("godot_game_forge", selected)

        self.assertFalse(gal.requires_confirmation("godot_game_forge", {"action": "status"}))
        self.assertFalse(gal.requires_confirmation("godot_game_forge", {"action": "init_project"}))
        self.assertFalse(gal.requires_confirmation("godot_game_forge", {"action": "install_addon", "dry_run": True}))
        self.assertTrue(gal.requires_confirmation("godot_game_forge", {"action": "install_addon"}))

        self.assertEqual(route_turn("Utilise godot-mcp pour lister les scènes", has_pending=False), "dev_agent")
        self.assertEqual(route_turn("Ajoute Terrain3D au prototype sandbox", has_pending=False), "dev_agent")

        res_tool = asyncio.run(gdt.godot_game_forge(action="list_addons"))
        self.assertTrue(res_tool["ok"])
        self.assertIn("limboai", res_tool["installable_addons"])

        res_cm = asyncio.run(
            gdt.run_code_mode("result = gladys.godot_forge('list_addons')")
        )
        self.assertTrue(res_cm["ok"], msg=res_cm)
        self.assertTrue(res_cm["result"]["ok"])
        self.assertIn("terrain3d", res_cm["result"]["installable_addons"])


if __name__ == "__main__":
    unittest.main()
