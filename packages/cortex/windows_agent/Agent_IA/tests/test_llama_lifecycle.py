"""Tests unitaires pour llama_lifecycle.py (auto-ensure llama-server Win .10 + anti-OOM ComfyUI)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

_MOD_PATH = Path(__file__).resolve().parent.parent / "llama_lifecycle.py"
_SPEC = importlib.util.spec_from_file_location("llama_lifecycle_mod", _MOD_PATH)
assert _SPEC and _SPEC.loader
ll = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ll)


def test_ensure_returns_already_running() -> None:
    with patch.object(ll, "is_llama_reachable", return_value=True):
        res = ll.ensure_llama_server()
    assert res["ok"] is True
    assert res["already_running"] is True


def test_ensure_defers_when_comfyui_busy() -> None:
    with (
        patch.object(ll, "is_llama_reachable", return_value=False),
        patch.object(ll, "is_comfyui_busy", return_value=True),
    ):
        res = ll.ensure_llama_server()
    assert res["ok"] is False
    assert res["busy_comfyui"] is True


def test_ensure_starts_and_waits_until_ready() -> None:
    fake_proc = MagicMock(pid=4242)
    with (
        patch.object(ll, "is_llama_reachable", side_effect=[False, False, True]),
        patch.object(ll, "is_comfyui_busy", return_value=False),
        patch.object(ll, "is_strata_active", return_value=False),
        patch.object(ll.subprocess, "Popen", return_value=fake_proc) as popen_mock,
        patch.object(ll.time, "sleep"),
    ):
        res = ll.ensure_llama_server(wait_s=5.0, poll_s=0.1)
    assert res["ok"] is True
    assert res["started"] is True
    assert res["pid"] == 4242
    popen_mock.assert_called_once()


def test_ensure_reports_clean_timeout() -> None:
    fake_proc = MagicMock(pid=9999)
    with (
        patch.object(ll, "is_llama_reachable", return_value=False),
        patch.object(ll, "is_comfyui_busy", return_value=False),
        patch.object(ll, "is_strata_active", return_value=False),
        patch.object(ll.subprocess, "Popen", return_value=fake_proc),
        patch.object(ll.time, "sleep"),
    ):
        res = ll.ensure_llama_server(wait_s=0.2, poll_s=0.1)
    assert res["ok"] is False
    assert res["timeout"] is True


def test_is_comfyui_busy_detects_running_and_empty_queue() -> None:
    resp_busy = MagicMock(status=200)
    resp_busy.__enter__.return_value = resp_busy
    resp_busy.read.return_value = b'{"queue_running": [["job1"]], "queue_pending": []}'
    with patch.object(ll.urllib.request, "urlopen", return_value=resp_busy):
        assert ll.is_comfyui_busy() is True

    resp_idle = MagicMock(status=200)
    resp_idle.__enter__.return_value = resp_idle
    resp_idle.read.return_value = b'{"queue_running": [], "queue_pending": []}'
    with patch.object(ll.urllib.request, "urlopen", return_value=resp_idle):
        assert ll.is_comfyui_busy() is False


def test_switch_llama_model_rejects_unknown_profile() -> None:
    res = ll.switch_llama_model("unknown_xyz")
    assert res["ok"] is False
    assert "coder" in res["allowed_profiles"]


def test_switch_llama_model_noop_when_already_active() -> None:
    active = {
        "reachable": True,
        "active_profile": "coder",
        "model_path": r"E:\LLM_Models\qwen-coder-win10\Qwen2.5-Coder-14B-Instruct-IQ4_XS.gguf",
        "aliases": ["qwen-coder-win10:latest", "qwen2.5-coder:14b"],
    }
    with patch.object(ll, "get_active_llama_info", return_value=active):
        res = ll.switch_llama_model("coder")
    assert res["ok"] is True
    assert res["already_active"] is True


def test_switch_llama_model_defers_when_comfyui_busy() -> None:
    with (
        patch.object(ll, "get_active_llama_info", return_value={"reachable": True, "active_profile": "qwen3"}),
        patch.object(ll, "is_comfyui_busy", return_value=True),
    ):
        res = ll.switch_llama_model("coder")
    assert res["ok"] is False
    assert res["busy_comfyui"] is True


def test_switch_llama_model_stops_old_and_starts_new() -> None:
    fake_proc = MagicMock(pid=7777)
    before = {"reachable": True, "active_profile": "qwen3", "model_path": "Qwen3-14B.gguf", "aliases": []}
    after = {"reachable": True, "active_profile": "coder", "model_path": "Qwen2.5-Coder-14B.gguf", "aliases": ["qwen2.5-coder:14b"]}
    with (
        patch.object(ll, "get_active_llama_info", side_effect=[before, after]),
        patch.object(ll, "is_comfyui_busy", return_value=False),
        patch.object(ll, "is_strata_active", return_value=False),
        patch.object(ll, "_resolve_profile_launcher", return_value=(r"C:\llama_cpp\start_qwen25_coder_win10.ps1", True)),
        patch.object(ll, "stop_llama_server", return_value=True) as stop_mock,
        patch.object(ll.subprocess, "Popen", return_value=fake_proc) as popen_mock,
    ):
        res = ll.switch_llama_model("coder", wait_s=5.0, poll_s=0.1)
    assert res["ok"] is True
    assert res["switched"] is True
    assert res["active_profile"] == "coder"
    stop_mock.assert_called_once()
    popen_mock.assert_called_once()


def test_get_active_llama_info_detects_inkling2() -> None:
    models_resp = MagicMock(status=200)
    models_resp.__enter__.return_value = models_resp
    models_resp.read.return_value = b'{"data": [{"id": "inkling2-mini:latest", "aliases": ["huihui_ai/inkling-2-mini-abliterated"]}]}'
    props_resp = MagicMock(status=200)
    props_resp.__enter__.return_value = props_resp
    props_resp.read.return_value = b'{"model_path": "E:\\\\LLM_Models\\\\inkling2-mini-abliterated\\\\Inkling-2-Mini-UD-Q3_K_XL.gguf"}'
    with patch.object(ll.urllib.request, "urlopen", side_effect=[models_resp, props_resp]):
        info = ll.get_active_llama_info()
    assert info["reachable"] is True
    assert info["active_profile"] == "inkling2"


def test_switch_llama_model_to_inkling2() -> None:
    fake_proc = MagicMock(pid=8888)
    before = {"reachable": True, "active_profile": "gemma4", "model_path": "gemma-4-12b.gguf", "aliases": []}
    after = {"reachable": True, "active_profile": "inkling2", "model_path": "Inkling-2-Mini-UD-Q3_K_XL.gguf", "aliases": ["inkling2-mini:latest"]}
    with (
        patch.object(ll, "get_active_llama_info", side_effect=[before, after]),
        patch.object(ll, "is_comfyui_busy", return_value=False),
        patch.object(ll, "is_strata_active", return_value=False),
        patch.object(ll, "_resolve_profile_launcher", return_value=(r"C:\llama_cpp\start_inkling2_win10.ps1", True)),
        patch.object(ll, "stop_llama_server", return_value=True) as stop_mock,
        patch.object(ll.subprocess, "Popen", return_value=fake_proc) as popen_mock,
    ):
        res = ll.switch_llama_model("inkling2", wait_s=5.0, poll_s=0.1)
    assert res["ok"] is True
    assert res["switched"] is True
    assert res["active_profile"] == "inkling2"
    stop_mock.assert_called_once()
    popen_mock.assert_called_once()


def test_get_active_llama_info_detects_qwen4() -> None:
    models_resp = MagicMock(status=200)
    models_resp.__enter__.return_value = models_resp
    models_resp.read.return_value = b'{"data": [{"id": "qwen4-35b-a3b", "aliases": ["unsloth/Qwen4-35B-A3B-GGUF"]}]}'
    props_resp = MagicMock(status=200)
    props_resp.__enter__.return_value = props_resp
    props_resp.read.return_value = b'{"model_path": "E:\\\\llama_models\\\\qwen4\\\\Qwen4-35B-A3B-UD-IQ3_XXS-00001-of-00002.gguf"}'
    with patch.object(ll.urllib.request, "urlopen", side_effect=[models_resp, props_resp]):
        info = ll.get_active_llama_info()
    assert info["reachable"] is True
    assert info["active_profile"] == "qwen4"


def test_switch_llama_model_to_qwen4() -> None:
    fake_proc = MagicMock(pid=9004)
    before = {"reachable": True, "active_profile": "coder", "model_path": "Qwen2.5-Coder-14B.gguf", "aliases": []}
    after = {"reachable": True, "active_profile": "qwen4", "model_path": "Qwen4-35B-A3B-IQ4_XS.gguf", "aliases": ["qwen4-35b-a3b"]}
    with (
        patch.object(ll, "get_active_llama_info", side_effect=[before, after]),
        patch.object(ll, "is_comfyui_busy", return_value=False),
        patch.object(ll, "is_strata_active", return_value=False),
        patch.object(ll, "_resolve_profile_launcher", return_value=(r"C:\llama_cpp\start_qwen4_win10.ps1", True)),
        patch.object(ll, "stop_llama_server", return_value=True) as stop_mock,
        patch.object(ll.subprocess, "Popen", return_value=fake_proc) as popen_mock,
    ):
        res = ll.switch_llama_model("qwen4", wait_s=5.0, poll_s=0.1)
    assert res["ok"] is True
    assert res["switched"] is True
    assert res["active_profile"] == "qwen4"
    stop_mock.assert_called_once()
    popen_mock.assert_called_once()


def test_is_strata_active_detects_200_401_and_down() -> None:
    resp_ok = MagicMock(status=200)
    resp_ok.__enter__.return_value = resp_ok
    with patch.object(ll.urllib.request, "urlopen", return_value=resp_ok):
        assert ll.is_strata_active() is True

    err_401 = ll.urllib.error.HTTPError("http://127.0.0.1:8080/v1/models", 401, "Unauthorized", None, None)
    with patch.object(ll.urllib.request, "urlopen", side_effect=err_401):
        assert ll.is_strata_active() is True

    with patch.object(ll.urllib.request, "urlopen", side_effect=OSError("refused")):
        assert ll.is_strata_active() is False


def test_ensure_defers_when_strata_active() -> None:
    with (
        patch.object(ll, "is_llama_reachable", return_value=False),
        patch.object(ll, "is_comfyui_busy", return_value=False),
        patch.object(ll, "is_strata_active", return_value=True),
    ):
        res = ll.ensure_llama_server()
    assert res["ok"] is False
    assert res["busy_strata"] is True


def test_switch_llama_model_defers_when_strata_active() -> None:
    with (
        patch.object(ll, "get_active_llama_info", return_value={"reachable": False, "active_profile": None}),
        patch.object(ll, "is_comfyui_busy", return_value=False),
        patch.object(ll, "is_strata_active", return_value=True),
    ):
        res = ll.switch_llama_model("coder")
    assert res["ok"] is False
    assert res["busy_strata"] is True


def test_llama_status_parallel_and_fields() -> None:
    fake_info = {"reachable": False, "active_profile": None, "model_path": "", "aliases": []}
    with (
        patch.object(ll, "get_active_llama_info", return_value=fake_info) as m_info,
        patch.object(ll, "is_comfyui_busy", return_value=True) as m_comfy,
        patch.object(ll, "is_strata_active", return_value=False) as m_strata,
    ):
        res = ll.llama_status(timeout_s=0.5)
    assert res["ok"] is True
    assert res["reachable"] is False
    assert res["comfyui_busy"] is True
    assert res["strata_active"] is False
    assert "profiles" in res and "qwen4" in res["profiles"] and "cascade3" in res["profiles"]
    m_info.assert_called_once()
    m_comfy.assert_called_once()
    m_strata.assert_called_once()


def test_get_active_llama_info_detects_cascade3() -> None:
    models_resp = MagicMock(status=200)
    models_resp.__enter__.return_value = models_resp
    models_resp.read.return_value = b'{"data": [{"id": "cascade3", "aliases": ["cascade-3-30b-a3b"]}]}'
    props_resp = MagicMock(status=200)
    props_resp.__enter__.return_value = props_resp
    props_resp.read.return_value = b'{"model_path": "E:\\\\llama_models\\\\cascade3\\\\Nemotron-Labs-Cascade-3-30B-A3B-Q4_0.gguf"}'
    with patch.object(ll.urllib.request, "urlopen", side_effect=[models_resp, props_resp]):
        info = ll.get_active_llama_info()
    assert info["reachable"] is True
    assert info["active_profile"] == "cascade3"


def test_switch_llama_model_to_cascade3() -> None:
    fake_proc = MagicMock(pid=9103)
    before = {"reachable": True, "active_profile": "qwen4", "model_path": "Qwen4-35B-A3B.gguf", "aliases": []}
    after = {"reachable": True, "active_profile": "cascade3", "model_path": "Nemotron-Labs-Cascade-3-30B-A3B-Q4_0.gguf", "aliases": ["cascade-3-30b-a3b"]}
    with (
        patch.object(ll, "get_active_llama_info", side_effect=[before, after]),
        patch.object(ll, "is_comfyui_busy", return_value=False),
        patch.object(ll, "is_strata_active", return_value=False),
        patch.object(ll, "_resolve_profile_launcher", return_value=(r"C:\llama_cpp\start_cascade3_win10.ps1", True)),
        patch.object(ll, "stop_llama_server", return_value=True) as stop_mock,
        patch.object(ll.subprocess, "Popen", return_value=fake_proc) as popen_mock,
    ):
        res = ll.switch_llama_model("cascade3", wait_s=5.0, poll_s=0.1)
    assert res["ok"] is True
    assert res["switched"] is True
    assert res["active_profile"] == "cascade3"
    stop_mock.assert_called_once()
    popen_mock.assert_called_once()


def test_strata_status_returns_flags() -> None:
    with (
        patch.object(ll, "is_strata_active", return_value=True),
        patch.object(ll, "is_comfyui_busy", return_value=False),
        patch.object(ll, "is_llama_reachable", return_value=False),
        patch.object(ll, "_resolve_strata_launcher", return_value=r"C:\Agent_IA\start_strata.ps1"),
    ):
        res = ll.strata_status(timeout_s=0.5)
    assert res["ok"] is True
    assert res["active"] is True
    assert res["comfyui_busy"] is False
    assert res["llama_active"] is False
    assert res["launcher_installed"] is True
    assert res["launcher"] == r"C:\Agent_IA\start_strata.ps1"


def test_start_strata_already_active() -> None:
    with patch.object(ll, "is_strata_active", return_value=True):
        res = ll.start_strata()
    assert res["ok"] is True
    assert res["already_active"] is True


def test_start_strata_defers_when_comfyui_busy() -> None:
    with (
        patch.object(ll, "is_strata_active", return_value=False),
        patch.object(ll, "is_comfyui_busy", return_value=True),
    ):
        res = ll.start_strata()
    assert res["ok"] is False
    assert res["busy_comfyui"] is True


def test_start_strata_missing_launcher() -> None:
    with (
        patch.object(ll, "is_strata_active", return_value=False),
        patch.object(ll, "is_comfyui_busy", return_value=False),
        patch.object(ll, "_resolve_strata_launcher", return_value=None),
    ):
        res = ll.start_strata()
    assert res["ok"] is False
    assert res["missing_launcher"] is True


def test_start_strata_stops_llama_and_waits_ready() -> None:
    fake_proc = MagicMock(pid=5151)
    with (
        patch.object(ll, "is_strata_active", side_effect=[False, False, True]),
        patch.object(ll, "is_comfyui_busy", return_value=False),
        patch.object(ll, "_resolve_strata_launcher", return_value=r"C:\Agent_IA\start_strata.ps1"),
        patch.object(ll, "is_llama_reachable", return_value=True),
        patch.object(ll, "stop_llama_server", return_value=True) as stop_llama_mock,
        patch.object(ll.subprocess, "Popen", return_value=fake_proc) as popen_mock,
        patch.object(ll.time, "sleep"),
    ):
        res = ll.start_strata(wait_s=5.0, poll_s=0.1)
    assert res["ok"] is True
    assert res["started"] is True
    assert res["pid"] == 5151
    assert res["launcher"] == r"C:\Agent_IA\start_strata.ps1"
    stop_llama_mock.assert_called_once()
    popen_mock.assert_called_once()


def test_stop_strata_already_stopped_and_kills_when_active() -> None:
    with patch.object(ll, "is_strata_active", return_value=False):
        res_noop = ll.stop_strata()
    assert res_noop["ok"] is True
    assert res_noop["already_stopped"] is True
    assert res_noop["stopped"] is True

    with (
        patch.object(ll, "is_strata_active", side_effect=[True, False]),
        patch.object(ll.subprocess, "run") as run_mock,
        patch.object(ll.time, "sleep"),
    ):
        res_stop = ll.stop_strata(wait_s=2.0)
    assert res_stop["ok"] is True
    assert res_stop["stopped"] is True
    run_mock.assert_called_once()
    assert run_mock.call_args.args[0][0] == "taskkill"


def test_stop_strata_uses_stop_ps1_when_present(tmp_path: Path) -> None:
    fake_stop = tmp_path / "stop_strata.ps1"
    fake_stop.write_text("# stub\n", encoding="utf-8")
    with (
        patch.object(ll, "is_strata_active", side_effect=[True, False]),
        patch.object(ll.subprocess, "run") as run_mock,
        patch.object(ll.time, "sleep"),
    ):
        res_stop = ll.stop_strata(stop_ps1=str(fake_stop), wait_s=2.0)
    assert res_stop["ok"] is True
    assert res_stop["stopped"] is True
    run_mock.assert_called_once()
    cmd = run_mock.call_args.args[0]
    assert cmd[0] == "powershell.exe"
    assert str(fake_stop) in cmd


def test_start_strata_async_no_wait() -> None:
    fake_proc = MagicMock(pid=6262)
    with (
        patch.object(ll, "is_strata_active", return_value=False),
        patch.object(ll, "is_comfyui_busy", return_value=False),
        patch.object(ll, "_resolve_strata_launcher", return_value=r"C:\Agent_IA\start_strata.ps1"),
        patch.object(ll, "is_llama_reachable", return_value=False),
        patch.object(ll.subprocess, "Popen", return_value=fake_proc) as popen_mock,
    ):
        res = ll.start_strata(wait=False)
    assert res["ok"] is True
    assert res["starting"] is True
    assert res["pid"] == 6262
    assert res["launcher"] == r"C:\Agent_IA\start_strata.ps1"
    popen_mock.assert_called_once()
