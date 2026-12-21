"""Tests unitaires pour pc_mode_lifecycle.py et agent_admin.action_service_control."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

_AGENT_DIR = Path(__file__).resolve().parent.parent
if str(_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(_AGENT_DIR))

_PC_SPEC = importlib.util.spec_from_file_location("pc_mode_lifecycle_mod", _AGENT_DIR / "pc_mode_lifecycle.py")
assert _PC_SPEC and _PC_SPEC.loader
pcm = importlib.util.module_from_spec(_PC_SPEC)
_PC_SPEC.loader.exec_module(pcm)

_ADM_SPEC = importlib.util.spec_from_file_location("agent_admin_mod", _AGENT_DIR / "agent_admin.py")
assert _ADM_SPEC and _ADM_SPEC.loader
adm = importlib.util.module_from_spec(_ADM_SPEC)
_ADM_SPEC.loader.exec_module(adm)


def test_apply_pc_mode_rejects_unknown() -> None:
    res = pcm.apply_pc_mode("inconnu")
    assert res["ok"] is False
    assert "studio_ia" in res["allowed_modes"]


def test_apply_pc_mode_dry_run_plans_actions() -> None:
    res = pcm.apply_pc_mode("studio_ia", start_strata_flag=True, dry_run=True)
    assert res["ok"] is True
    assert res["dry_run"] is True
    assert "stop:vghd.exe" in res["planned_actions"]
    assert "admin_service_stop:OVRService" in res["planned_actions"]
    assert "start_strata_async" in res["planned_actions"]


def test_apply_pc_mode_studio_ia_stops_apps_and_starts_strata() -> None:
    with (
        patch.object(pcm, "_stop_process_image", return_value=True) as m_stop,
        patch.object(pcm, "_call_admin_action", return_value={"ok": True}) as m_adm,
        patch.object(pcm, "start_strata", return_value={"ok": True, "starting": True}) as m_start,
    ):
        res_no_strata = pcm.apply_pc_mode("studio_ia", start_strata_flag=False, admin_token="tok")
        assert res_no_strata["ok"] is True
        m_start.assert_not_called()

        res_with_strata = pcm.apply_pc_mode("studio_ia", start_strata_flag=True, admin_token="tok")
        assert res_with_strata["ok"] is True
        assert res_with_strata["results"]["strata"]["starting"] is True
        m_start.assert_called_once()
    assert m_stop.call_count >= 4
    assert m_adm.call_count == 2


def test_apply_pc_mode_jeu_with_vr_and_battlenet() -> None:
    with (
        patch.object(pcm, "stop_strata", return_value={"ok": True, "stopped": True}) as m_strata_stop,
        patch.object(pcm, "stop_llama_server", return_value=True) as m_llama_stop,
        patch.object(pcm, "_is_process_running", return_value=False),
        patch.object(pcm, "_launch_exe_detached", return_value={"ok": True, "started": True}) as m_launch,
        patch.object(pcm, "_call_admin_action", return_value={"ok": True}) as m_adm,
    ):
        res = pcm.apply_pc_mode("jeu", vr=True, battlenet=True, admin_token="tok")
    assert res["ok"] is True
    m_strata_stop.assert_called_once()
    m_llama_stop.assert_called_once()
    assert m_launch.call_count == 2
    m_adm.assert_called_once_with(
        "service_control",
        {"name": "OVRService", "op": "start", "confirm": True},
        admin_url="http://127.0.0.1:5006",
        admin_token="tok",
    )


def test_apply_pc_mode_bureau_and_night_prep() -> None:
    with (
        patch.object(pcm, "stop_strata", return_value={"ok": True, "stopped": True}),
        patch.object(pcm, "stop_llama_server", return_value=True),
        patch.object(pcm, "_is_process_running", return_value=False),
        patch.object(pcm, "_launch_exe_detached", return_value={"ok": True, "started": True}) as m_launch,
        patch.object(pcm, "is_comfyui_busy", return_value=False),
    ):
        res_bureau = pcm.apply_pc_mode("bureau")
        res_night = pcm.apply_pc_mode("night_prep")
    assert res_bureau["ok"] is True
    assert m_launch.call_count == 2
    assert res_night["ok"] is True
    assert res_night["ready_for_shutdown"] is True


def test_agent_admin_service_control_allowlist_and_confirm() -> None:
    with pytest.raises(ValueError, match="Confirmation requise"):
        adm.action_service_control({"name": "OVRService", "op": "stop"})

    with pytest.raises(ValueError, match="Service non autorisé"):
        adm.action_service_control({"name": "WinDefend", "op": "stop", "confirm": True})

    with pytest.raises(ValueError, match="Service non autorisé"):
        adm.action_service_control({"name": "RpcSs", "op": "stop", "confirm": True})

    with pytest.raises(ValueError, match="Opération invalide"):
        adm.action_service_control({"name": "OVRService", "op": "delete", "confirm": True})

    with patch.object(adm, "_run_ps", return_value={"rc": 0, "out": '{"Name":"OVRService","Status":"Stopped","StartType":"Manual"}', "err": ""}) as m_ps:
        res = adm.action_service_control({"name": "OVRService", "op": "stop", "confirm": True})
    assert res["Name"] == "OVRService"
    assert res["Status"] == "Stopped"
    m_ps.assert_called_once()


def test_call_admin_action_uses_admin_action_path() -> None:
    seen: list[str] = []

    class _FakeResp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self) -> bytes:
            return b'{"ok": true}'

    def _fake_urlopen(req, timeout=8.0):
        seen.append(req.full_url)
        return _FakeResp()

    with patch.object(pcm.urllib.request, "urlopen", side_effect=_fake_urlopen):
        res = pcm._call_admin_action(
            "service_status",
            {"name": "OVRService"},
            admin_url="http://127.0.0.1:5006",
            admin_token="tok",
        )
    assert res["ok"] is True
    assert seen == ["http://127.0.0.1:5006/admin/action"]
