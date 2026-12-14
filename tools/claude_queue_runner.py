#!/usr/bin/env python3
"""File d'attente FIFO devant Claude Code CLI (.110:8085, 0 EUR).

Exécute les tâches séquentiellement en mode `--bare` (contexte 32k neuf à
chaque tâche, sans saturation IDE) et attend automatiquement que le slot
`.110:8085` soit libre (`is_processing == false`) pour éviter toute contention.
Utilisable en CLI par l'humain ou pilotable par Gladys (`manage_claude_queue`).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_QUEUE_PATH = REPO_ROOT / "docs" / "claude_queue.json"
DEFAULT_LOG_DIR = REPO_ROOT / "logs" / "claude_queue"
SLOTS_URL = os.environ.get("LBG_CLAUDE_SLOTS_URL", "http://192.168.0.110:8085/slots")
WIN10_OLLAMA_URL = os.environ.get("LBG_WIN10_LLAMA_URL", "http://192.168.0.10:8085/v1/models")
WIN10_AGENT_URL = os.environ.get("LBG_WIN10_AGENT_URL", "http://192.168.0.10:5005")
CLAUDE_SETTINGS = os.path.expanduser("~/.claude/settings.json")
CLAUDE_SETTINGS_WIN10 = os.path.expanduser("~/.claude/settings-win10.json")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_slot_110(timeout_s: float = 2.0) -> dict[str, Any]:
    """Interroge /slots sur .110:8085 pour savoir si le serveur est libre."""
    try:
        with urllib.request.urlopen(SLOTS_URL, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        if isinstance(data, list) and data:
            slot = data[0]
            return {
                "reachable": True,
                "busy": bool(slot.get("is_processing", False)),
                "n_ctx": slot.get("n_ctx"),
                "prompt_tokens": slot.get("n_prompt_tokens"),
                "processed_tokens": slot.get("n_prompt_tokens_processed"),
            }
        return {"reachable": True, "busy": False}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {"reachable": False, "busy": True, "error": str(exc)}


def load_queue(queue_path: Path = DEFAULT_QUEUE_PATH) -> dict[str, Any]:
    if not queue_path.exists():
        return {"version": 1, "tasks": []}
    return json.loads(queue_path.read_text(encoding="utf-8"))


def save_queue(data: dict[str, Any], queue_path: Path = DEFAULT_QUEUE_PATH) -> None:
    queue_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = queue_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(queue_path)


def wait_for_free_slot(poll_seconds: int = 15, max_wait_seconds: int = 0) -> bool:
    """Attend que le slot .110:8085 soit libre. Retourne True si libre."""
    waited = 0
    while True:
        st = check_slot_110()
        if st.get("reachable") and not st.get("busy"):
            return True
        if max_wait_seconds > 0 and waited >= max_wait_seconds:
            return False
        print(
            f"[{_now_iso()}] Slot .110 occupé/indispo ({st}), nouvelle vérif dans {poll_seconds}s...",
            flush=True,
        )
        time.sleep(poll_seconds)
        waited += poll_seconds


def check_win10_gpu(timeout_s: float = 2.0) -> dict[str, Any]:
    """Vérifie si llama-server GPU (.10:8085) est joignable."""
    try:
        with urllib.request.urlopen(WIN10_OLLAMA_URL, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        models = [m.get("id") or m.get("name", "") for m in (data.get("data") or data.get("models") or [])]
        return {"reachable": True, "busy": False, "backend": "win10", "models_count": len(models), "models": models}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {"reachable": False, "busy": True, "backend": "win10", "error": str(exc)}


def switch_win10_profile(profile: str = "coder", timeout_s: float = 45.0) -> dict[str, Any]:
    """Demande à Agent_IA (.10:5005) de basculer llama-server sur le profil souhaité (coder/qwen3/gemma4)."""
    url = WIN10_AGENT_URL.rstrip("/") + "/llama/switch"
    payload = json.dumps({"profile": profile, "wait_s": max(10.0, timeout_s - 5.0)}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {"ok": False, "unreachable_agent": True, "error": str(exc)}


def cmd_switch(args: argparse.Namespace) -> int:
    res = switch_win10_profile(args.profile)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


def build_claude_cmd(
    prompt: str,
    allowed_tools: str = "Read,Edit,Write,Glob,Grep,Bash",
    backend: str = "110",
) -> list[str]:
    settings_path = CLAUDE_SETTINGS_WIN10 if backend == "win10" else CLAUDE_SETTINGS
    return [
        "claude",
        "--bare",
        "--strict-mcp-config",
        "--settings",
        settings_path,
        "--permission-mode",
        "acceptEdits",
        "--permission-prompts",
        "none",
        "--allowedTools",
        allowed_tools,
        "--output-format",
        "json",
        "--no-session-persistence",
        "-p",
        prompt,
    ]


def run_task(
    task: dict[str, Any],
    queue_data: dict[str, Any],
    queue_path: Path,
    dry_run: bool = False,
    backend: str = "110",
) -> bool:
    tid = str(task["id"])
    DEFAULT_LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_file = DEFAULT_LOG_DIR / f"{tid}.log"

    cmd = build_claude_cmd(str(task["prompt"]), backend=backend)
    if dry_run:
        print(f"[DRY-RUN] {tid} -> {' '.join(cmd[:8])} ... -p <{len(task['prompt'])} chars>")
        return True

    task["status"] = "running"
    task["started_at"] = _now_iso()
    task["log_file"] = str(log_file.relative_to(REPO_ROOT))
    save_queue(queue_data, queue_path)

    env = os.environ.copy()
    env.setdefault("ANTHROPIC_API_KEY", "ollama")

    print(f"[{_now_iso()}] Lancement tâche {tid} : {task.get('title', '')}", flush=True)
    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    log_text = f"=== CMD ===\n{' '.join(cmd)}\n\n=== RC: {proc.returncode} ===\n"
    log_text += f"=== STDOUT ===\n{proc.stdout}\n\n=== STDERR ===\n{proc.stderr}\n"

    verify_ok = True
    verify_cmd = str(task.get("verify_cmd") or "").strip()
    if proc.returncode == 0 and verify_cmd:
        print(f"[{_now_iso()}] Vérification CI ({tid}) : {verify_cmd}", flush=True)
        vproc = subprocess.run(
            verify_cmd,
            cwd=str(REPO_ROOT),
            shell=True,
            capture_output=True,
            text=True,
            check=False,
        )
        verify_ok = vproc.returncode == 0
        log_text += f"\n=== VERIFY ({verify_cmd}) RC: {vproc.returncode} ===\n"
        log_text += f"{vproc.stdout}\n{vproc.stderr}\n"

    log_file.write_text(log_text, encoding="utf-8")

    ok = proc.returncode == 0 and verify_ok
    # Recharge la file depuis le disque pour ne jamais écraser une tâche ajoutée pendant le run.
    latest_data = load_queue(queue_path)
    target_task = next((t for t in latest_data.get("tasks", []) if t.get("id") == tid), None)
    if target_task is None:
        target_task = task
        latest_data.setdefault("tasks", []).append(target_task)
    target_task["status"] = "done" if ok else "failed"
    target_task["finished_at"] = _now_iso()
    target_task["exit_code"] = proc.returncode
    target_task["verify_ok"] = verify_ok
    target_task["log_file"] = str(log_file.relative_to(REPO_ROOT))
    save_queue(latest_data, queue_path)
    print(f"[{_now_iso()}] Fin tâche {tid} -> {target_task['status']} (log: {log_file})", flush=True)
    return ok


def cmd_list(args: argparse.Namespace) -> int:
    q = load_queue(Path(args.queue))
    slot = check_slot_110()
    if args.json:
        print(json.dumps({"slot_110": slot, "tasks": q.get("tasks", [])}, indent=2, ensure_ascii=False))
        return 0
    print(f"Slot .110:8085 -> {'OCCUPÉ' if slot.get('busy') else 'LIBRE'} ({slot})")
    for idx, t in enumerate(q.get("tasks", []), 1):
        print(f"  {idx}. [{t.get('status', 'pending'):7}] {t.get('id')} — {t.get('title', '')}")
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    qpath = Path(args.queue)
    q = load_queue(qpath)
    tasks = q.setdefault("tasks", [])
    if any(t.get("id") == args.id for t in tasks):
        print(f"Erreur: id '{args.id}' déjà présent dans la file.", file=sys.stderr)
        return 2
    tasks.append(
        {
            "id": args.id,
            "title": args.title,
            "handoff": args.handoff or "",
            "prompt": args.prompt,
            "verify_cmd": args.verify_cmd or "",
            "status": "pending",
            "added_at": _now_iso(),
        }
    )
    save_queue(q, qpath)
    print(f"Tâche '{args.id}' ajoutée à {qpath}.")
    return 0


def cmd_set_status(args: argparse.Namespace) -> int:
    qpath = Path(args.queue)
    q = load_queue(qpath)
    for t in q.get("tasks", []):
        if t.get("id") == args.id:
            t["status"] = args.status
            t["updated_at"] = _now_iso()
            save_queue(q, qpath)
            print(f"Tâche '{args.id}' -> {args.status}.")
            return 0
    print(f"Erreur: id '{args.id}' introuvable.", file=sys.stderr)
    return 2


def cmd_run(args: argparse.Namespace) -> int:
    qpath = Path(args.queue)
    while True:
        q = load_queue(qpath)
        pending = [t for t in q.get("tasks", []) if t.get("status") == "pending"]
        if not pending:
            print("Aucune tâche pending dans la file.")
            return 0
        if not args.dry_run:
            if args.backend == "win10":
                desired_profile = str(pending[0].get("model_profile") or getattr(args, "profile", "auto") or "auto").strip().lower()
                if desired_profile in {"coder", "qwen3", "gemma4"}:
                    sw = switch_win10_profile(desired_profile)
                    if sw.get("busy_comfyui"):
                        print(f"ComfyUI actif sur .10 — attente différée ({sw.get('detail')}).", file=sys.stderr)
                        return 3
                    if sw.get("ok"):
                        print(f"[{_now_iso()}] Win10 GPU prêt (profil={desired_profile}, active={sw.get('active_profile') or desired_profile}).", flush=True)
                st = check_win10_gpu()
                if not st.get("reachable"):
                    print(f"Backend win10 indisponible ({st}).", file=sys.stderr)
                    return 3
            else:
                free = wait_for_free_slot(poll_seconds=args.poll, max_wait_seconds=args.max_wait)
                if not free:
                    print("Timeout d'attente du slot .110:8085.", file=sys.stderr)
                    return 3
        ok = run_task(pending[0], q, qpath, dry_run=args.dry_run, backend=args.backend)
        if not args.all:
            return 0 if ok else 1
        if not ok and args.stop_on_error:
            return 1
        if args.dry_run:
            return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="File d'attente FIFO devant Claude Code CLI (.110:8085)")
    p.add_argument("--queue", default=str(DEFAULT_QUEUE_PATH), help="Chemin du fichier JSON de file")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="Affiche la file et l'état du slot .110")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_add = sub.add_parser("add", help="Ajoute une tâche à la file")
    p_add.add_argument("--id", required=True)
    p_add.add_argument("--title", required=True)
    p_add.add_argument("--prompt", required=True)
    p_add.add_argument("--handoff", default="")
    p_add.add_argument("--verify-cmd", default="")
    p_add.set_defaults(func=cmd_add)

    p_set = sub.add_parser("set-status", help="Change le statut d'une tâche (pending/done/skipped/failed)")
    p_set.add_argument("--id", required=True)
    p_set.add_argument("--status", required=True, choices=["pending", "done", "skipped", "failed"])
    p_set.set_defaults(func=cmd_set_status)

    p_run = sub.add_parser("run", help="Exécute la prochaine tâche (ou toute la file avec --all)")
    p_run.add_argument("--backend", choices=["110", "win10"], default="110", help="Backend LLM (.110 CPU H24 ou win10 RTX 3060 GPU)")
    p_run.add_argument("--profile", choices=["auto", "coder", "qwen3", "gemma4"], default="coder", help="Profil modèle Win10 GPU (bascule auto via Agent_IA :5005)")
    p_run.add_argument("--all", action="store_true", help="Enchaîne toutes les tâches pending")
    p_run.add_argument("--poll", type=int, default=15, help="Intervalle (s) de vérification du slot .110")
    p_run.add_argument("--max-wait", type=int, default=0, help="Attente max (s) avant abandon (0=infini)")
    p_run.add_argument("--stop-on-error", action="store_true", help="Arrête la file si une tâche échoue")
    p_run.add_argument("--dry-run", action="store_true")
    p_run.set_defaults(func=cmd_run)

    p_sw = sub.add_parser("switch", help="Bascule automatiquement le modèle GPU actif sur Windows .10:8085")
    p_sw.add_argument("--profile", required=True, choices=["coder", "qwen3", "gemma4"])
    p_sw.set_defaults(func=cmd_switch)

    args = p.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
