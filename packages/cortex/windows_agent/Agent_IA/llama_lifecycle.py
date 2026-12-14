"""Cycle de vie llama-server Windows (.10:8085) — probe / anti-conflit ComfyUI / ensure."""

from __future__ import annotations

import json
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_LLAMA_URL = "http://127.0.0.1:8085"
DEFAULT_COMFYUI_URL = "http://127.0.0.1:8188"
DEFAULT_LAUNCHER_PS1 = r"C:\llama_cpp\start_gemma4_12b_96k.ps1"


def is_llama_reachable(base_url: str = DEFAULT_LLAMA_URL, *, timeout_s: float = 2.0) -> bool:
    """Retourne True si llama-server répond 200 sur /v1/models (modèle chargé)."""
    url = base_url.rstrip("/") + "/v1/models"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except Exception:
        return False


def is_comfyui_busy(comfy_url: str = DEFAULT_COMFYUI_URL, *, timeout_s: float = 2.0) -> bool:
    """Retourne True si ComfyUI a un job en cours ou en file (anti-OOM RTX 3060 12 Go)."""
    url = comfy_url.rstrip("/") + "/queue"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if not (200 <= getattr(resp, "status", 200) < 300):
                return False
            data = json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
        if not isinstance(data, dict):
            return False
        return bool(data.get("queue_running")) or bool(data.get("queue_pending"))
    except Exception:
        return False


def ensure_llama_server(
    *,
    launcher_ps1: str = DEFAULT_LAUNCHER_PS1,
    base_url: str = DEFAULT_LLAMA_URL,
    comfy_url: str = DEFAULT_COMFYUI_URL,
    wait_s: float = 25.0,
    poll_s: float = 1.5,
) -> dict[str, Any]:
    """Démarre llama-server (:8085) à la demande si absent et si ComfyUI n'occupe pas la RTX 3060."""
    if is_llama_reachable(base_url):
        return {"ok": True, "already_running": True, "base_url": base_url}

    if is_comfyui_busy(comfy_url):
        return {
            "ok": False,
            "busy_comfyui": True,
            "base_url": base_url,
            "detail": "ComfyUI actif sur RTX 3060 12 Go — démarrage llama-server différé (anti-OOM).",
        }

    launcher_path = Path(launcher_ps1)
    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(launcher_path),
    ]
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        return {
            "ok": False,
            "base_url": base_url,
            "detail": f"Impossible de lancer {launcher_ps1}: {exc}",
        }

    deadline = time.monotonic() + max(1.0, wait_s)
    while time.monotonic() < deadline:
        if is_llama_reachable(base_url, timeout_s=1.5):
            return {"ok": True, "started": True, "pid": getattr(proc, "pid", None), "base_url": base_url}
        time.sleep(max(0.1, poll_s))

    return {
        "ok": False,
        "timeout": True,
        "pid": getattr(proc, "pid", None),
        "base_url": base_url,
        "detail": f"llama-server lancé mais /v1/models pas encore prêt après {wait_s:.0f}s.",
    }
