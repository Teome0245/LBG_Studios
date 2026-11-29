#!/usr/bin/env python3
"""Gladys CPU Sentinel — Inférence Légère & Mode Survie Sans GPU (0€ Cloud).

Garantit la disponibilité continue de Gladys et Lia en cas de panne GPU ou
de déconnexion LAN des centres neuraux (.110 / .111) :
1. Sonde la disponibilité des nœuds neuraux (.110 Heavy MoE 30B / .111 Light 0.8B).
2. Fournit un mode 'Safe-Mode' / Sentinelle de secours CPU autonome sans GPU.
3. Permet à Lia de répondre et de maintenir la télémétrie de l'organisme active.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent

NEURAL_NODES = {
    "heavy_110": {
        "host": "192.168.0.110",
        "port": 11434,
        "default_model": "huihui_ai/qwen3-coder-abliterated:30b",
        "role": "MoE 30B Heavy (CPU/AVX Cluster)",
    },
    "light_111": {
        "host": "192.168.0.111",
        "port": 11434,
        "default_model": "huihui_ai/qwen3.5-abliterated:0.8B",
        "role": "Lightweight Router & Causerie",
    },
}


def probe_tcp(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (OSError, socket.timeout):
        return False


def query_ollama(
    host: str,
    port: int,
    model: str,
    prompt: str,
    system_prompt: str = "Tu es Gladys, l'organisme cybernétique de LBG Studios.",
    timeout: float = 12.0,
) -> dict[str, Any]:
    url = f"http://host:{port}/api/generate".replace("host", host)
    payload = {
        "model": model,
        "prompt": prompt,
        "system": system_prompt,
        "stream": False,
        "options": {"num_predict": 150, "temperature": 0.4},
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "Gladys-CPU-Sentinel/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                res_json = json.loads(resp.read().decode("utf-8"))
                return {
                    "ok": True,
                    "response": res_json.get("response", "").strip(),
                    "eval_duration_ms": round(res_json.get("eval_duration", 0) / 1_000_000, 2),
                    "node_used": f"{host}:{port} ({model})",
                }
    except Exception as e:
        sys.stderr.write(f"[Gladys Sentinel] Ollama query failed on {host}:{port}: {e}\n")
    return {"ok": False, "error": "query_failed"}


def fallback_sentinel_response(prompt: str) -> dict[str, Any]:
    """Réponse d'urgence déterministe quand aucun LLM n'est accessible (Safe-Mode)."""
    p_lower = prompt.lower()
    if "status" in p_lower or "santé" in p_lower or "état" in p_lower:
        text = "Sentinelle Safe-Mode active. Tous les centres GPU/Ollama distants sont inaccessibles. L'infrastructure locale .143 reste sous contrôle."
    elif "heure" in p_lower or "temps" in p_lower:
        from datetime import datetime
        text = f"Horloge système sentinelle : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}."
    else:
        text = f"Sentinelle de secours Gladys en écoute : requête reçue ('{prompt[:40]}...'). Nœuds neuraux principaux au repos."

    return {
        "ok": True,
        "response": text,
        "eval_duration_ms": 0.1,
        "node_used": "sentinel_safe_mode (CPU déterministe local)",
    }


def ask_gladys(prompt: str, force_light: bool = False) -> dict[str, Any]:
    """Tente le meilleur nœud disponible et dégrade proprement vers la sentinelle locale."""
    nodes_to_try = ["light_111", "heavy_110"] if force_light else ["heavy_110", "light_111"]

    for node_key in nodes_to_try:
        info = NEURAL_NODES[node_key]
        if probe_tcp(info["host"], info["port"]):
            res = query_ollama(info["host"], info["port"], info["default_model"], prompt)
            if res.get("ok"):
                return res

    # Si aucun nœud neural n'est joignable -> Safe-mode local
    return fallback_sentinel_response(prompt)


def main() -> int:
    parser = argparse.ArgumentParser(description="Gladys CPU Sentinel & Safe-Mode")
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    # Subcommand: status
    p_s = subparsers.add_parser("status", help="État des centres neuraux CPU/MoE")
    p_s.add_argument("--json", action="store_true")

    # Subcommand: ask
    p_a = subparsers.add_parser("ask", help="Interroge la sentinelle avec bascule automatique")
    p_a.add_argument("prompt", help="Texte ou commande à envoyer")
    p_a.add_argument("--light", action="store_true", help="Forcer le nœud léger")
    p_a.add_argument("--json", action="store_true")

    args = parser.parse_args()

    if args.cmd == "status":
        status_report = {}
        for k, v in NEURAL_NODES.items():
            status_report[k] = {
                "target": f"{v['host']}:{v['port']}",
                "alive": probe_tcp(v["host"], v["port"]),
                "role": v["role"],
                "model": v["default_model"],
            }
        if args.json:
            print(json.dumps(status_report, indent=2, ensure_ascii=False))
        else:
            print("=== [Gladys Sentinel] État des Centres Neuraux CPU ===")
            for k, info in status_report.items():
                print(f"- **{k}** ({info['target']}) : {'EN LIGNE 🟢' if info['alive'] else 'HORS LIGNE 🔴'}")
                print(f"  Modèle : {info['model']} [{info['role']}]")

    elif args.cmd == "ask":
        res = ask_gladys(args.prompt, force_light=args.light)
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(f"=== [Gladys Sentinel] Réponse ({res['node_used']}) ===")
            print(res["response"])
            print(f"⏱️  Latence : {res['eval_duration_ms']} ms")

    return 0


if __name__ == "__main__":
    sys.exit(main())
