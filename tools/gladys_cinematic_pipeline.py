#!/usr/bin/env python3
"""Gladys Cinematic Video Pipeline — Rendu I2V / SVD-XT sur RTX 3060 (.10:8188).

Orchestre la production cinématique et vidéo IA de Gladys et du MMO :
1. Sonde l'état du serveur ComfyUI et la VRAM libre de la RTX 3060 (12 Go).
2. Soumet des workflows I2V (Stable Video Diffusion XT) pour animer Lia ou créer des cinématiques MMO.
3. Surveille la file d'attente (queue / history) jusqu'à finalisation.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
COMFYUI_URL = "http://192.168.0.10:8188"


def _http_get(url: str, timeout: float = 5.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "Gladys-Cinematic-Agent/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        sys.stderr.write(f"[Gladys Cinematic] GET {url} error: {e}\n")
    return None


def get_gpu_status(base_url: str = COMFYUI_URL) -> dict[str, Any]:
    """Récupère l'état live de la RTX 3060 et de ComfyUI."""
    stats = _http_get(f"{base_url}/system_stats")
    if not stats or not isinstance(stats, dict):
        return {"online": False, "error": "comfyui_offline"}

    devices = stats.get("devices", [])
    gpu_info = devices[0] if devices else {}
    vram_total_mb = int(gpu_info.get("vram_total", 0)) // (1024 * 1024)
    vram_free_mb = int(gpu_info.get("vram_free", 0)) // (1024 * 1024)

    queue = _http_get(f"{base_url}/queue") or {}
    running_count = len(queue.get("queue_running", []))
    pending_count = len(queue.get("queue_pending", []))

    return {
        "online": True,
        "gpu_name": gpu_info.get("name", "Inconnu"),
        "vram_total_mb": vram_total_mb,
        "vram_free_mb": vram_free_mb,
        "vram_used_percent": round(((vram_total_mb - vram_free_mb) / max(1, vram_total_mb)) * 100, 1),
        "queue_running": running_count,
        "queue_pending": pending_count,
    }


def trigger_workflow(workflow_path: Path, base_url: str = COMFYUI_URL) -> dict[str, Any]:
    """Soumet un workflow JSON à l'API ComfyUI sur le poste .10."""
    if not workflow_path.exists():
        return {"ok": False, "error": f"Workflow introuvable: {workflow_path}"}

    with open(workflow_path, encoding="utf-8") as f:
        wf_data = json.load(f)

    # Payload officiel ComfyUI : {"prompt": workflow_graph}
    prompt_payload = {"prompt": wf_data.get("prompt", wf_data)}
    data_bytes = json.dumps(prompt_payload).encode("utf-8")

    req = urllib.request.Request(
        f"{base_url}/prompt",
        data=data_bytes,
        headers={"Content-Type": "application/json", "User-Agent": "Gladys-Cinematic-Agent/1.0"},
    )

    try:
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            if resp.status == 200:
                res_json = json.loads(resp.read().decode("utf-8"))
                return {
                    "ok": True,
                    "prompt_id": res_json.get("prompt_id"),
                    "number": res_json.get("number"),
                }
    except Exception as e:
        return {"ok": False, "error": str(e)}

    return {"ok": False, "error": "unknown_failure"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Gladys Cinematic Pipeline (RTX 3060 ComfyUI)")
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    # Subcommand: status
    p_stat = subparsers.add_parser("status", help="État de la RTX 3060 et de la file d'attente")
    p_stat.add_argument("--json", action="store_true")

    # Subcommand: render
    p_render = subparsers.add_parser("render", help="Soumet un workflow I2V/SVD")
    p_render.add_argument("--workflow", type=Path, help="Fichier JSON du workflow")
    p_render.add_argument("--json", action="store_true")

    args = parser.parse_args()

    if args.cmd == "status":
        stat = get_gpu_status()
        if args.json:
            print(json.dumps(stat, indent=2, ensure_ascii=False))
        else:
            print("=== [Gladys Cinematic] État GPU RTX 3060 (.10:8188) ===")
            if stat.get("online"):
                print(f"🎮 GPU          : {stat['gpu_name']}")
                print(f"💾 VRAM Totale  : {stat['vram_total_mb']} Mo")
                print(f"🟢 VRAM Libre   : {stat['vram_free_mb']} Mo ({stat['vram_used_percent']}% utilisé)")
                print(f"⏳ File d'attente : {stat['queue_running']} en cours, {stat['queue_pending']} en attente")
            else:
                print(f"❌ ComfyUI hors ligne : {stat.get('error')}")

    elif args.cmd == "render":
        wf_path = args.workflow or (
            REPO_ROOT / "packages" / "cortex" / "compagnon_ui" / "public" / "vrm" / "lia_svd_rtx3060_workflow.json"
        )
        print(f"=== [Gladys Cinematic] Soumission du workflow '{wf_path.name}' ===")
        res = trigger_workflow(wf_path)
        print(json.dumps(res, indent=2, ensure_ascii=False))

    return 0


if __name__ == "__main__":
    sys.exit(main())
