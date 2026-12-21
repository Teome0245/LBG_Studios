"""Modes PC Windows .10 pilotés par Gladys (studio_ia / jeu / bureau / night_prep)."""

from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from llama_lifecycle import (
    DEFAULT_COMFYUI_URL,
    DEFAULT_LLAMA_URL,
    DEFAULT_STRATA_URL,
    is_comfyui_busy,
    is_llama_reachable,
    is_strata_active,
    start_strata,
    stop_llama_server,
    stop_strata,
)

ALLOWED_MODES: tuple[str, ...] = ("studio_ia", "jeu", "bureau", "night_prep")

DEFAULT_VGHD_EXE = os.environ.get("LBG_VGHD_EXE", r"E:\vghd\bin\vghd.exe")
DEFAULT_STEAM_EXE = os.environ.get("LBG_STEAM_EXE", r"J:\Steam\steam.exe")
DEFAULT_BATTLENET_EXE = os.environ.get("LBG_BATTLENET_EXE", r"J:\Blizzard\Blizzard App\Battle.net Launcher.exe")
DEFAULT_RAINMETER_EXE = os.environ.get("LBG_RAINMETER_EXE", r"C:\Program Files\Rainmeter\Rainmeter.exe")


def _is_process_running(image_name: str) -> bool:
    """Retourne True si le processus Windows `image_name` est actif (False hors Windows ou erreur)."""
    if os.name != "nt":
        return False
    try:
        proc = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {image_name}", "/NH"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        out = (proc.stdout or "").lower()
        return image_name.lower() in out
    except Exception:
        return False


def _stop_process_image(image_name: str) -> bool:
    """Termine best-effort un processus Windows par nom d'image."""
    if os.name != "nt":
        return False
    try:
        proc = subprocess.run(
            ["taskkill", "/F", "/IM", image_name, "/T"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


def _launch_exe_detached(exe_path: str) -> dict[str, Any]:
    """Lance un exécutable détaché s'il existe sur disque."""
    p = Path(exe_path)
    if not p.is_file():
        return {"ok": False, "missing": True, "path": exe_path}
    try:
        proc = subprocess.Popen(
            [str(p)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {"ok": True, "started": True, "pid": getattr(proc, "pid", None), "path": exe_path}
    except OSError as exc:
        return {"ok": False, "error": str(exc), "path": exe_path}


def _call_admin_action(
    action: str,
    parameters: dict[str, Any],
    *,
    admin_url: str = "http://127.0.0.1:5006",
    admin_token: str = "",
    timeout_s: float = 8.0,
) -> dict[str, Any]:
    """Appelle POST /admin/action sur Agent_IA Admin (:5006) avec X-Admin-Token."""
    if not admin_token:
        return {"ok": False, "error": "admin_token_missing"}
    url = admin_url.rstrip("/") + "/admin/action"
    payload = json.dumps({"action": action, "parameters": parameters}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Admin-Token": admin_token,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace") or "{}"
            data = json.loads(raw)
            return {"ok": 200 <= getattr(resp, "status", 200) < 300, "data": data}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": exc.code, "error": f"HTTP {exc.code}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _probe_ovr_service(admin_url: str, admin_token: str, timeout_s: float = 0.8) -> dict[str, Any]:
    if not admin_token:
        return {"known": False, "reason": "admin_token_missing"}
    res = _call_admin_action(
        "service_status",
        {"name": "OVRService"},
        admin_url=admin_url,
        admin_token=admin_token,
        timeout_s=max(0.8, timeout_s),
    )
    if not res.get("ok"):
        return {"known": False, "error": res.get("error")}
    body = res.get("data") or {}
    result = body.get("result") if isinstance(body, dict) and "result" in body else body
    services = result.get("services") if isinstance(result, dict) else []
    if isinstance(services, dict):
        services = [services]
    if services and isinstance(services[0], dict):
        svc = services[0]
        return {
            "known": True,
            "name": svc.get("Name", "OVRService"),
            "status": svc.get("Status"),
            "start_type": svc.get("StartType"),
        }
    return {"known": False, "reason": "not_found"}


def get_pc_mode_status(
    *,
    admin_url: str = "http://127.0.0.1:5006",
    admin_token: str = "",
    strata_url: str = DEFAULT_STRATA_URL,
    llama_url: str = DEFAULT_LLAMA_URL,
    comfy_url: str = DEFAULT_COMFYUI_URL,
    timeout_s: float = 0.8,
) -> dict[str, Any]:
    """État synthétique du PC .10 et mode inféré (sondes parallèles)."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        f_strata = pool.submit(is_strata_active, strata_url, timeout_s=timeout_s)
        f_llama = pool.submit(is_llama_reachable, llama_url, timeout_s=timeout_s)
        f_comfy = pool.submit(is_comfyui_busy, comfy_url, timeout_s=timeout_s)
        f_ovr = pool.submit(_probe_ovr_service, admin_url, admin_token, timeout_s)
        strata_active = f_strata.result()
        llama_active = f_llama.result()
        comfy_busy = f_comfy.result()
        ovr_info = f_ovr.result()

    processes = {
        "vghd": _is_process_running("vghd.exe"),
        "steam": _is_process_running("steam.exe"),
        "battlenet": _is_process_running("Battle.net.exe"),
        "rainmeter": _is_process_running("Rainmeter.exe"),
    }

    ovr_running = str(ovr_info.get("status") or "").lower() in ("running", "4")
    if strata_active or llama_active or comfy_busy:
        inferred = "studio_ia"
    elif processes["steam"] or processes["battlenet"] or ovr_running:
        inferred = "jeu"
    else:
        inferred = "bureau"

    return {
        "ok": True,
        "inferred_mode": inferred,
        "strata_active": strata_active,
        "llama_active": llama_active,
        "comfyui_busy": comfy_busy,
        "ovr_service": ovr_info,
        "processes": processes,
        "allowed_modes": list(ALLOWED_MODES),
    }


def _plan_mode_actions(
    mode: str,
    *,
    start_strata_flag: bool = False,
    vr: bool = False,
    battlenet: bool = False,
) -> list[str]:
    if mode == "studio_ia":
        steps = [
            "stop:vghd.exe",
            "stop:steam.exe",
            "stop:steamwebhelper.exe",
            "stop:Battle.net.exe",
            "admin_service_stop:OVRService",
        ]
        if start_strata_flag:
            steps.append("start_strata_async")
        return steps
    if mode == "jeu":
        steps = ["stop_strata", "stop_llama_server", f"launch:{DEFAULT_STEAM_EXE}"]
        if battlenet:
            steps.append(f"launch:{DEFAULT_BATTLENET_EXE}")
        if vr:
            steps.append("admin_service_start:OVRService")
        return steps
    if mode == "bureau":
        return ["stop_strata", f"launch:{DEFAULT_VGHD_EXE}", f"launch:{DEFAULT_RAINMETER_EXE}"]
    if mode == "night_prep":
        return ["stop_strata", "stop_llama_server", "check_comfyui_idle"]
    return []


def apply_pc_mode(
    mode: str,
    *,
    start_strata_flag: bool = False,
    vr: bool = False,
    battlenet: bool = False,
    dry_run: bool = False,
    admin_url: str = "http://127.0.0.1:5006",
    admin_token: str = "",
    strata_url: str = DEFAULT_STRATA_URL,
    llama_url: str = DEFAULT_LLAMA_URL,
    comfy_url: str = DEFAULT_COMFYUI_URL,
) -> dict[str, Any]:
    """Applique un mode PC .10 (studio_ia / jeu / bureau / night_prep)."""
    target = (mode or "").strip().lower()
    if target not in ALLOWED_MODES:
        return {
            "ok": False,
            "error": f"Mode inconnu '{mode}'. Autorisés : {', '.join(ALLOWED_MODES)}.",
            "allowed_modes": list(ALLOWED_MODES),
        }

    planned = _plan_mode_actions(
        target,
        start_strata_flag=start_strata_flag,
        vr=vr,
        battlenet=battlenet,
    )
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "mode": target,
            "planned_actions": planned,
        }

    results: dict[str, Any] = {}
    if target == "studio_ia":
        results["stopped_processes"] = {
            img: _stop_process_image(img)
            for img in ("vghd.exe", "steam.exe", "steamwebhelper.exe", "Battle.net.exe")
        }
        results["ovr_stop"] = _call_admin_action(
            "service_control",
            {"name": "OVRService", "op": "stop", "confirm": True},
            admin_url=admin_url,
            admin_token=admin_token,
        )
        if start_strata_flag:
            results["strata"] = start_strata(
                strata_url=strata_url,
                comfy_url=comfy_url,
                llama_url=llama_url,
                wait=False,
            )
        return {"ok": True, "mode": target, "results": results}

    if target == "jeu":
        results["strata_stop"] = stop_strata(strata_url=strata_url, wait_s=8.0)
        results["llama_stop"] = stop_llama_server(llama_url)
        if not _is_process_running("steam.exe"):
            results["steam"] = _launch_exe_detached(DEFAULT_STEAM_EXE)
        else:
            results["steam"] = {"ok": True, "already_running": True}
        if battlenet:
            if not _is_process_running("Battle.net.exe"):
                results["battlenet"] = _launch_exe_detached(DEFAULT_BATTLENET_EXE)
            else:
                results["battlenet"] = {"ok": True, "already_running": True}
        if vr:
            results["ovr_start"] = _call_admin_action(
                "service_control",
                {"name": "OVRService", "op": "start", "confirm": True},
                admin_url=admin_url,
                admin_token=admin_token,
            )
        return {"ok": True, "mode": target, "results": results}

    if target == "bureau":
        results["strata_stop"] = stop_strata(strata_url=strata_url, wait_s=8.0)
        results["vghd"] = (
            {"ok": True, "already_running": True}
            if _is_process_running("vghd.exe")
            else _launch_exe_detached(DEFAULT_VGHD_EXE)
        )
        results["rainmeter"] = (
            {"ok": True, "already_running": True}
            if _is_process_running("Rainmeter.exe")
            else _launch_exe_detached(DEFAULT_RAINMETER_EXE)
        )
        return {"ok": True, "mode": target, "results": results}

    # night_prep
    results["strata_stop"] = stop_strata(strata_url=strata_url, wait_s=8.0)
    results["llama_stop"] = stop_llama_server(llama_url)
    comfy_busy = is_comfyui_busy(comfy_url, timeout_s=1.0)
    return {
        "ok": True,
        "mode": target,
        "comfyui_busy": comfy_busy,
        "ready_for_shutdown": not comfy_busy,
        "results": results,
    }
