"""Cycle de vie llama-server Windows (.10:8085) — probe / anti-conflit ComfyUI / ensure / switch."""

from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_LLAMA_URL = "http://127.0.0.1:8085"
DEFAULT_STRATA_URL = "http://127.0.0.1:8080"
DEFAULT_COMFYUI_URL = "http://127.0.0.1:8188"
DEFAULT_LAUNCHER_PS1 = r"C:\llama_cpp\start_gemma4_12b_96k.ps1"
DEFAULT_STRATA_LAUNCHER_PS1 = r"C:\Agent_IA\start_strata.ps1"
DEFAULT_STRATA_STOP_PS1 = r"C:\Agent_IA\stop_strata.ps1"
FALLBACK_STRATA_LAUNCHER_PS1 = r"C:\strata_test\start_strata_qwen4.ps1"

MODEL_PROFILES: dict[str, dict[str, Any]] = {
    "coder": {
        "launcher": r"C:\llama_cpp\start_qwen25_coder_win10.ps1",
        "fallback_launcher": r"C:\llama_cpp\start_qwen_coder_win10.ps1",
        "match_tokens": ("qwen2.5-coder", "qwen25-coder"),
        "label": "Qwen2.5-Coder-14B (code & diffs stricts)",
    },
    "qwen3": {
        "launcher": r"C:\llama_cpp\start_qwen3_win10.ps1",
        "fallback_launcher": r"C:\llama_cpp\start_qwen_coder_win10.ps1",
        "match_tokens": ("qwen3-14b", "qwen3_14b"),
        "label": "Qwen3-14B (raisonnement & tool-calling)",
    },
    "gemma4": {
        "launcher": r"C:\llama_cpp\start_gemma4_12b_96k.ps1",
        "fallback_launcher": r"C:\llama_cpp\start_gemma4_12b_96k.ps1",
        "match_tokens": ("gemma-4", "gemma4"),
        "label": "Gemma 4 12B Abliterated (créatif / non censuré / 96k)",
    },
    "inkling2": {
        "launcher": r"C:\llama_cpp\start_inkling2_win10.ps1",
        "fallback_launcher": r"C:\llama_cpp\start_inkling2_win10.ps1",
        "match_tokens": ("inkling-2", "inkling2"),
        "label": "Inkling 2 Mini 26B-A3.4B Abliterated (MoE texte+vision)",
    },
    "qwen4": {
        "launcher": r"C:\llama_cpp\start_qwen4_win10.ps1",
        "fallback_launcher": r"C:\llama_cpp\start_qwen4_bench.ps1",
        "match_tokens": ("qwen4", "qwen-4"),
        "label": "Qwen4-35B-A3B MoE (moe7000_mtp_on : 39.25 tok/s moy., 41.13 code, ctx 49k)",
    },
    "cascade3": {
        "launcher": r"C:\llama_cpp\start_cascade3_win10.ps1",
        "fallback_launcher": r"C:\llama_cpp\start_qwen4_win10.ps1",
        "match_tokens": ("cascade-3", "cascade3", "nemotron-labs-cascade-3"),
        "label": "Nemotron-Labs Cascade-3 30B-A3B Q4_0 (53.28 tok/s moy., 55.78 code, ctx 32k)",
    },
}


def is_llama_reachable(base_url: str = DEFAULT_LLAMA_URL, *, timeout_s: float = 2.0) -> bool:
    """Retourne True si llama-server répond 200 sur /v1/models (modèle chargé)."""
    url = base_url.rstrip("/") + "/v1/models"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except Exception:
        return False


def get_active_llama_info(base_url: str = DEFAULT_LLAMA_URL, *, timeout_s: float = 2.0) -> dict[str, Any]:
    """Lit /v1/models et /props pour identifier exactement le GGUF actif et son profil."""
    base = base_url.rstrip("/")
    aliases: list[str] = []
    model_path = ""
    reachable = False

    try:
        req = urllib.request.Request(base + "/v1/models", headers={"Accept": "application/json"}, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if 200 <= getattr(resp, "status", 200) < 300:
                reachable = True
                data = json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
                for item in data.get("data") or []:
                    if isinstance(item, dict):
                        if item.get("id"):
                            aliases.append(str(item["id"]))
                        for a in item.get("aliases") or []:
                            if a:
                                aliases.append(str(a))
                for item in data.get("models") or []:
                    if isinstance(item, dict) and item.get("name"):
                        aliases.append(str(item["name"]))
    except Exception:
        return {"reachable": False, "active_profile": None, "model_path": "", "aliases": []}

    try:
        req_p = urllib.request.Request(base + "/props", headers={"Accept": "application/json"}, method="GET")
        with urllib.request.urlopen(req_p, timeout=timeout_s) as resp_p:
            if 200 <= getattr(resp_p, "status", 200) < 300:
                pdata = json.loads(resp_p.read().decode("utf-8", errors="replace") or "{}")
                if isinstance(pdata, dict):
                    model_path = str(pdata.get("model_path") or "")
    except Exception:
        pass

    haystack = " ".join([model_path, *aliases]).lower()
    detected_profile: str | None = None
    for prof_name, spec in MODEL_PROFILES.items():
        if any(tok in haystack for tok in spec["match_tokens"]):
            detected_profile = prof_name
            break

    uniq_aliases = list(dict.fromkeys(aliases))
    return {
        "reachable": reachable,
        "active_profile": detected_profile,
        "model_path": model_path,
        "aliases": uniq_aliases,
    }


def llama_status(
    base_url: str = DEFAULT_LLAMA_URL,
    comfy_url: str = DEFAULT_COMFYUI_URL,
    strata_url: str = DEFAULT_STRATA_URL,
    *,
    timeout_s: float = 0.8,
) -> dict[str, Any]:
    """État complet du serveur llama.cpp Win .10 + profils installés (sondes parallèles < 1s)."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        f_info = pool.submit(get_active_llama_info, base_url, timeout_s=timeout_s)
        f_comfy = pool.submit(is_comfyui_busy, comfy_url, timeout_s=timeout_s)
        f_strata = pool.submit(is_strata_active, strata_url, timeout_s=timeout_s)
        info = f_info.result()
        comfy_busy = f_comfy.result()
        strata_active = f_strata.result()
    installed: dict[str, dict[str, Any]] = {}
    for prof_name, spec in MODEL_PROFILES.items():
        primary = Path(spec["launcher"])
        fallback = Path(spec["fallback_launcher"])
        installed[prof_name] = {
            "label": spec["label"],
            "launcher": str(primary),
            "installed": primary.is_file(),
            "fallback_installed": fallback.is_file(),
        }
    return {
        "ok": True,
        "base_url": base_url,
        "comfyui_busy": comfy_busy,
        "strata_active": strata_active,
        "profiles": installed,
        **info,
    }


def stop_llama_server(base_url: str = DEFAULT_LLAMA_URL, *, wait_s: float = 5.0) -> bool:
    """Arrête proprement llama-server.exe sur Windows avant de charger un autre modèle."""
    try:
        subprocess.run(
            ["taskkill", "/F", "/IM", "llama-server.exe"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    except Exception:
        pass
    deadline = time.monotonic() + max(0.5, wait_s)
    while time.monotonic() < deadline:
        if not is_llama_reachable(base_url, timeout_s=1.0):
            return True
        time.sleep(0.3)
    return not is_llama_reachable(base_url, timeout_s=1.0)


def _resolve_profile_launcher(profile: str) -> tuple[str | None, bool]:
    """Retourne (chemin_ps1, is_exact) pour un profil donné."""
    spec = MODEL_PROFILES[profile]
    primary = Path(spec["launcher"])
    if primary.is_file():
        return str(primary), True
    fallback = Path(spec["fallback_launcher"])
    if fallback.is_file():
        return str(fallback), False
    return None, False


def switch_llama_model(
    profile: str = "cascade3",
    *,
    base_url: str = DEFAULT_LLAMA_URL,
    comfy_url: str = DEFAULT_COMFYUI_URL,
    strata_url: str = DEFAULT_STRATA_URL,
    wait_s: float = 35.0,
    poll_s: float = 1.0,
) -> dict[str, Any]:
    """Bascule automatiquement llama-server (:8085) vers le profil demandé (cascade3 / qwen4 / coder / qwen3 / gemma4 / inkling2)."""
    prof = (profile or "").strip().lower()
    if prof not in MODEL_PROFILES:
        return {
            "ok": False,
            "error": f"Profil inconnu '{profile}'. Autorisés : {', '.join(MODEL_PROFILES.keys())}.",
            "allowed_profiles": list(MODEL_PROFILES.keys()),
        }

    info = get_active_llama_info(base_url)
    if info.get("reachable") and info.get("active_profile") == prof:
        return {
            "ok": True,
            "already_active": True,
            "profile": prof,
            "base_url": base_url,
            "model_path": info.get("model_path", ""),
            "aliases": info.get("aliases", []),
        }

    if is_comfyui_busy(comfy_url):
        return {
            "ok": False,
            "busy_comfyui": True,
            "profile": prof,
            "base_url": base_url,
            "detail": "ComfyUI actif sur RTX 3060 12 Go — bascule de modèle différée (anti-OOM).",
        }

    if is_strata_active(strata_url):
        return {
            "ok": False,
            "busy_strata": True,
            "profile": prof,
            "base_url": base_url,
            "detail": "Strata actif sur RTX 3060 12 Go (:8080) — démarrage llama-server différé (anti-OOM).",
        }

    launcher_ps1, is_exact = _resolve_profile_launcher(prof)
    if not launcher_ps1:
        return {
            "ok": False,
            "missing_launcher": True,
            "profile": prof,
            "expected_launcher": MODEL_PROFILES[prof]["launcher"],
            "detail": f"Lanceur introuvable pour '{prof}'. Exécute INSTALL_QWEN_CODER_WIN10.cmd sur .10.",
        }

    # Arrête tout llama-server.exe résiduel (y compris sur :8086) pour éviter un OOM RTX 3060 12 Go.
    stop_llama_server(base_url)

    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        launcher_ps1,
    ]
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        return {
            "ok": False,
            "profile": prof,
            "launcher": launcher_ps1,
            "detail": f"Impossible de lancer {launcher_ps1}: {exc}",
        }

    deadline = time.monotonic() + max(1.0, wait_s)
    while time.monotonic() < deadline:
        cur = get_active_llama_info(base_url, timeout_s=1.5)
        if cur.get("reachable"):
            return {
                "ok": True,
                "switched": True,
                "profile": prof,
                "active_profile": cur.get("active_profile"),
                "exact_launcher": is_exact,
                "launcher": launcher_ps1,
                "pid": getattr(proc, "pid", None),
                "base_url": base_url,
                "model_path": cur.get("model_path", ""),
                "aliases": cur.get("aliases", []),
            }
        time.sleep(max(0.1, poll_s))

    return {
        "ok": False,
        "timeout": True,
        "profile": prof,
        "launcher": launcher_ps1,
        "pid": getattr(proc, "pid", None),
        "base_url": base_url,
        "detail": f"Bascule vers '{prof}' lancée mais /v1/models pas encore prêt après {wait_s:.0f}s.",
    }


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


def is_strata_active(strata_url: str = DEFAULT_STRATA_URL, *, timeout_s: float = 1.5) -> bool:
    """Retourne True si Strata (:8080) occupe déjà la RTX 3060 12 Go (HTTP 200 ou 401/403)."""
    url = strata_url.rstrip("/") + "/v1/models"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except urllib.error.HTTPError as exc:
        return exc.code in (401, 403)
    except Exception:
        return False


def _resolve_strata_launcher(launcher_ps1: str | None = None) -> str | None:
    """Retourne le premier lanceur Strata existant (paramètre → env → prod → fallback test)."""
    candidates = [
        (launcher_ps1 or "").strip(),
        (os.environ.get("LBG_STRATA_LAUNCHER_PS1") or "").strip(),
        DEFAULT_STRATA_LAUNCHER_PS1,
        FALLBACK_STRATA_LAUNCHER_PS1,
    ]
    for cand in candidates:
        if cand and Path(cand).is_file():
            return cand
    return None


def strata_status(
    strata_url: str = DEFAULT_STRATA_URL,
    comfy_url: str = DEFAULT_COMFYUI_URL,
    llama_url: str = DEFAULT_LLAMA_URL,
    launcher_ps1: str | None = None,
    *,
    timeout_s: float = 0.8,
) -> dict[str, Any]:
    """État temps réel de Strata (:8080) + garde-fous VRAM RTX 3060 (sondes parallèles)."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        f_strata = pool.submit(is_strata_active, strata_url, timeout_s=timeout_s)
        f_comfy = pool.submit(is_comfyui_busy, comfy_url, timeout_s=timeout_s)
        f_llama = pool.submit(is_llama_reachable, llama_url, timeout_s=timeout_s)
        active = f_strata.result()
        comfy_busy = f_comfy.result()
        llama_active = f_llama.result()
    resolved = _resolve_strata_launcher(launcher_ps1)
    return {
        "ok": True,
        "active": active,
        "strata_url": strata_url,
        "comfyui_busy": comfy_busy,
        "llama_active": llama_active,
        "launcher": resolved or DEFAULT_STRATA_LAUNCHER_PS1,
        "launcher_installed": resolved is not None,
    }


def stop_strata(
    strata_url: str = DEFAULT_STRATA_URL,
    *,
    stop_ps1: str | None = None,
    wait_s: float = 8.0,
) -> dict[str, Any]:
    """Arrête proprement Strata (:8080) via stop_strata.ps1 (fallback taskkill) pour libérer les 12 Go VRAM."""
    if not is_strata_active(strata_url, timeout_s=0.8):
        return {
            "ok": True,
            "already_stopped": True,
            "stopped": True,
            "strata_url": strata_url,
        }
    resolved_stop = (
        (stop_ps1 or "").strip()
        or (os.environ.get("LBG_STRATA_STOP_PS1") or "").strip()
        or DEFAULT_STRATA_STOP_PS1
    )
    if resolved_stop and Path(resolved_stop).is_file():
        try:
            subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-WindowStyle",
                    "Hidden",
                    "-File",
                    resolved_stop,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=False,
            )
        except Exception:
            pass
    else:
        try:
            subprocess.run(
                ["taskkill", "/F", "/IM", "strata.exe", "/T"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        except Exception:
            pass
    deadline = time.monotonic() + max(0.5, wait_s)
    while time.monotonic() < deadline:
        if not is_strata_active(strata_url, timeout_s=0.8):
            return {"ok": True, "stopped": True, "strata_url": strata_url}
        time.sleep(0.3)
    stopped = not is_strata_active(strata_url, timeout_s=0.8)
    return {"ok": stopped, "stopped": stopped, "strata_url": strata_url}


def start_strata(
    *,
    launcher_ps1: str | None = None,
    strata_url: str = DEFAULT_STRATA_URL,
    comfy_url: str = DEFAULT_COMFYUI_URL,
    llama_url: str = DEFAULT_LLAMA_URL,
    wait_s: float = 240.0,
    poll_s: float = 1.5,
    wait: bool = True,
    stop_llama_if_active: bool = True,
) -> dict[str, Any]:
    """Démarre Strata (:8080) à la demande si ComfyUI n'est pas actif (arrête llama-server si résiduel)."""
    if is_strata_active(strata_url, timeout_s=0.8):
        return {"ok": True, "already_active": True, "strata_url": strata_url}

    if is_comfyui_busy(comfy_url, timeout_s=0.8):
        return {
            "ok": False,
            "busy_comfyui": True,
            "strata_url": strata_url,
            "detail": "ComfyUI actif sur RTX 3060 12 Go — démarrage Strata différé (anti-OOM).",
        }

    resolved = _resolve_strata_launcher(launcher_ps1)
    if not resolved:
        return {
            "ok": False,
            "missing_launcher": True,
            "expected_launcher": DEFAULT_STRATA_LAUNCHER_PS1,
            "strata_url": strata_url,
            "detail": r"Lanceur Strata introuvable sur .10 (C:\Agent_IA\start_strata.ps1).",
        }

    if stop_llama_if_active and is_llama_reachable(llama_url, timeout_s=0.8):
        stop_llama_server(llama_url)

    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-WindowStyle",
        "Hidden",
        "-File",
        resolved,
    ]
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        return {
            "ok": False,
            "launcher": resolved,
            "strata_url": strata_url,
            "detail": f"Impossible de lancer {resolved}: {exc}",
        }

    if not wait:
        return {
            "ok": True,
            "starting": True,
            "pid": getattr(proc, "pid", None),
            "launcher": resolved,
            "strata_url": strata_url,
        }

    deadline = time.monotonic() + max(1.0, wait_s)
    while time.monotonic() < deadline:
        if is_strata_active(strata_url, timeout_s=1.0):
            return {
                "ok": True,
                "started": True,
                "pid": getattr(proc, "pid", None),
                "launcher": resolved,
                "strata_url": strata_url,
            }
        time.sleep(max(0.1, poll_s))

    return {
        "ok": False,
        "timeout": True,
        "pid": getattr(proc, "pid", None),
        "launcher": resolved,
        "strata_url": strata_url,
        "detail": f"Strata lancé mais :8080 pas encore prêt après {wait_s:.0f}s.",
    }


def ensure_llama_server(
    *,
    launcher_ps1: str = DEFAULT_LAUNCHER_PS1,
    base_url: str = DEFAULT_LLAMA_URL,
    comfy_url: str = DEFAULT_COMFYUI_URL,
    strata_url: str = DEFAULT_STRATA_URL,
    wait_s: float = 25.0,
    poll_s: float = 1.5,
) -> dict[str, Any]:
    """Démarre llama-server (:8085) à la demande si absent et si ComfyUI/Strata n'occupent pas la RTX 3060."""
    if is_llama_reachable(base_url):
        return {"ok": True, "already_running": True, "base_url": base_url}

    if is_comfyui_busy(comfy_url):
        return {
            "ok": False,
            "busy_comfyui": True,
            "base_url": base_url,
            "detail": "ComfyUI actif sur RTX 3060 12 Go — démarrage llama-server différé (anti-OOM).",
        }

    if is_strata_active(strata_url):
        return {
            "ok": False,
            "busy_strata": True,
            "base_url": base_url,
            "detail": "Strata actif sur RTX 3060 12 Go (:8080) — démarrage llama-server différé (anti-OOM).",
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
