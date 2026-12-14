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
