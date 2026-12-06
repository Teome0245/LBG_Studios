"""Tests unitaires pour le pont de pilotage 3D Gladys <-> Avatar Studio Godot (:8790)."""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

_REPO_ROOT = Path(__file__).resolve().parents[5]
_TOOLS_DIR = _REPO_ROOT / "tools"
_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
for p in (str(_REPO_ROOT), str(_TOOLS_DIR), str(_SERVER_OVERLAY)):
    if p not in sys.path:
        sys.path.insert(0, p)

import gladys_agent_loop as gal  # noqa: E402
import gladys_avatar_studio_control as gasc  # noqa: E402
import gladys_dev_tools as gdt  # noqa: E402


class GladysAvatarStudioControlTests(unittest.TestCase):
    def test_resolve_studio_url_fallback_order(self) -> None:
        calls: list[str] = []

        def _fake_get(url: str, timeout_s: float = 2.0):
            calls.append(url)
            if url.startswith("http://192.168.0.10:8790"):
                return {"ok": True, "service": "lbg_avatar_studio_godot"}
            raise ConnectionRefusedError("down")

        with (
            patch.dict("os.environ", {"LBG_AVATAR_STUDIO_URL": ""}),
            patch.object(gasc, "_http_get", side_effect=_fake_get),
        ):
            resolved = gasc.resolve_studio_url()
        self.assertEqual(resolved, "http://192.168.0.10:8790")
        self.assertEqual(
            calls,
            ["http://127.0.0.1:8790/health", "http://192.168.0.10:8790/health"],
        )

    def test_apply_scene_batch_builds_steps_and_posts(self) -> None:
        captured: list[tuple[str, dict]] = []

        def _fake_post(url: str, payload: dict, timeout_s: float = 10.0):
            captured.append((url, payload))
            return {"ok": True, "action": "batch", "results": []}

        with (
            patch.object(gasc, "resolve_studio_url", return_value="http://127.0.0.1:8790"),
            patch.object(gasc, "_http_post", side_effect=_fake_post),
        ):
            res = gasc.apply_scene_batch(
                stage="villa_terrace",
                avatar="Lia_NeonEcho.vrm",
                x=1.2,
                z=-0.5,
                yaw_deg=30.0,
                pose="idolPose",
                expression="idol",
                place_cam_name="CAM TEST",
                hud_visible=False,
            )

        self.assertTrue(res["ok"])
        self.assertEqual(len(captured), 1)
        url, body = captured[0]
        self.assertEqual(url, "http://127.0.0.1:8790/command")
        self.assertEqual(body["action"], "batch")
        actions = [s["action"] for s in body["steps"]]
        self.assertEqual(
            actions,
            [
                "set_stage",
                "load_avatar",
                "set_transform",
                "set_pose",
                "set_expression",
                "place_camera",
                "set_hud",
            ],
        )

    def test_offline_status_returns_clear_error(self) -> None:
        with patch.object(gasc, "resolve_studio_url", return_value=None):
            st = gasc.get_studio_status()
        self.assertFalse(st["ok"])
        self.assertFalse(st["online"])
        self.assertIn(":8790", st["error"])

    def test_tool_registered_and_routed_in_gladys(self) -> None:
        schema_names = {entry["function"]["name"] for entry in gdt.OPENAI_TOOLS_SCHEMA}
        self.assertIn("control_avatar_studio_3d", gdt.TOOL_DISPATCH)
        self.assertIn("control_avatar_studio_3d", schema_names)

        self.assertTrue(gal.is_gladys_dev_agent_request("Mets Lia sur la terrasse villa dans le studio 3D"))
        selected = gal.select_tools_for_prompt("Mets Lia sur la terrasse villa dans le studio 3D")
        self.assertIn("control_avatar_studio_3d", selected)
        self.assertLessEqual(len(selected), 10)

        with patch.object(gasc, "resolve_studio_url", return_value=None):
            res = asyncio.run(gdt.control_avatar_studio_3d(action="status", url="http://127.0.0.1:19999"))
        self.assertFalse(res["ok"])


if __name__ == "__main__":
    unittest.main()
