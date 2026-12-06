#!/usr/bin/env python3
"""CLI de pilotage et test du pont Gladys ↔ Antigravity Orchestrator & Quota Relay.

Usage :
  python3 tools/gladys_relay_cli.py status
  python3 tools/gladys_relay_cli.py relay --task "..." [--local-direct] [--dry-run] [--create-branch]
  python3 tools/gladys_relay_cli.py simulate-quota --task "..." [--dry-run]
  python3 tools/gladys_relay_cli.py orchestrate --task "..." [--mode accept-edits] [--no-fallback]
  python3 tools/gladys_relay_cli.py ack-handoff
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SERVER_OVERLAY = REPO_ROOT / "packages" / "cortex" / "compagnon_ui" / "server_overlay"


def _load_env() -> tuple[str, str]:
    gladys_url = (os.getenv("LBG_GLADYS_URL") or "").strip().rstrip("/")
    token = (os.getenv("LBG_GLADYS_DEV_TOKEN") or "").strip()

    env_file = Path.home() / ".config" / "lbg" / "gladys_dev_worker.env"
    if (not token or not gladys_url) and env_file.is_file():
        try:
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k == "LBG_GLADYS_DEV_TOKEN" and not token:
                    token = v
                elif k == "LBG_GLADYS_URL" and not gladys_url:
                    gladys_url = v.rstrip("/")
        except OSError:
            pass

    if not gladys_url:
        gladys_url = "http://192.168.0.100:5174/api"
    return gladys_url, token


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    token: str = "",
    timeout_s: float = 15.0,
) -> dict[str, Any]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Gladys-Token"] = token
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return {"ok": False, "status_code": exc.code, "error": body[:400]}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _import_bridge():
    os.environ.setdefault("LBG_WORKSPACE_ROOT", str(REPO_ROOT))
    if str(SERVER_OVERLAY) not in sys.path:
        sys.path.insert(0, str(SERVER_OVERLAY))
    import antigravity_bridge as ab  # type: ignore

    return ab


def cmd_status(args: argparse.Namespace) -> int:
    gladys_url, _ = _load_env()
    remote = _http_json(f"{gladys_url}/antigravity/status", timeout_s=5.0)
    worker = _http_json("http://127.0.0.1:8095/health", timeout_s=2.0)

    handoff_file = REPO_ROOT / "docs" / "RELAY_HANDOFF.md"
    handoff_status = "NONE"
    if handoff_file.is_file():
        txt = handoff_file.read_text(encoding="utf-8", errors="replace")
        if "Status: PENDING_REVIEW" in txt or "**Status:** PENDING_REVIEW" in txt:
            handoff_status = "PENDING_REVIEW"
        elif "Status: REVIEWED" in txt or "**Status:** REVIEWED" in txt:
            handoff_status = "REVIEWED"
        else:
            handoff_status = "PRESENT"

    out = {
        "gladys_url": gladys_url,
        "gladys_bridge": remote,
        "local_worker_8095": worker,
        "local_handoff": {
            "path": str(handoff_file),
            "exists": handoff_file.is_file(),
            "status": handoff_status,
        },
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0 if (remote.get("ok") or worker.get("ok")) else 1


def cmd_relay(args: argparse.Namespace) -> int:
    gladys_url, token = _load_env()
    if args.local_direct:
        ab = _import_bridge()
        res = asyncio.run(
            ab.execute_local_relay(
                task=args.task,
                conversation_id=args.conversation_id,
                trigger="cli_local_direct",
                create_branch=args.create_branch,
                dry_run=args.dry_run,
                max_turns=args.max_turns,
            )
        )
    else:
        res = _http_json(
            f"{gladys_url}/antigravity/relay",
            method="POST",
            token=token,
            payload={
                "task": args.task,
                "conversation_id": args.conversation_id,
                "trigger": "cli_api",
                "create_branch": args.create_branch,
                "dry_run": args.dry_run,
                "max_turns": args.max_turns,
            },
            timeout_s=300.0,
        )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


def cmd_simulate_quota(args: argparse.Namespace) -> int:
    gladys_url, _ = _load_env()
    hook_script = REPO_ROOT / "tools" / "antigravity_gladys_hook.py"
    cid = args.conversation_id or f"sim-quota-{int(datetime.now().timestamp())}"
    hook_payload = {
        "hookEventName": "Stop",
        "conversationId": cid,
        "cwd": str(REPO_ROOT),
        "modelName": "gemini-4-neon-high",
        "lastUserInput": args.task,
        "terminationReason": "ERROR",
        "error": "RESOURCE_EXHAUSTED: Weekly quota limit 0% remaining (429)",
        "dry_run": bool(args.dry_run),
        "task": args.task,
    }
    proc = subprocess.run(
        [sys.executable, str(hook_script)],
        input=json.dumps(hook_payload, ensure_ascii=False),
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT / ".agents"),
        timeout=15.0,
        check=False,
    )
    status_after = _http_json(f"{gladys_url}/antigravity/status", timeout_s=5.0)
    out = {
        "hook_returncode": proc.returncode,
        "hook_stdout": proc.stdout.strip(),
        "hook_stderr": proc.stderr.strip(),
        "conversation_id": cid,
        "gladys_status_recorded": any(
            s.get("conversation_id") == cid and s.get("quota_exhausted")
            for s in (status_after.get("sessions") or [])
        ),
        "recent_events": (status_after.get("recent_events") or [])[-3:],
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0 if proc.returncode == 0 else 1


def cmd_orchestrate(args: argparse.Namespace) -> int:
    gladys_url, token = _load_env()
    if args.local_direct:
        ab = _import_bridge()
        res = asyncio.run(
            ab.orchestrate_with_fallback(
                prompt=args.task,
                conversation_id=args.conversation_id,
                mode=args.mode,
                model=args.model,
                timeout_s=args.timeout_s,
                auto_fallback=not args.no_fallback,
            )
        )
    else:
        res = _http_json(
            f"{gladys_url}/antigravity/orchestrate",
            method="POST",
            token=token,
            payload={
                "prompt": args.task,
                "conversation_id": args.conversation_id,
                "mode": args.mode,
                "model": args.model,
                "timeout_s": args.timeout_s,
                "auto_fallback": not args.no_fallback,
            },
            timeout_s=float(args.timeout_s) + 120.0,
        )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


def cmd_ack_handoff(args: argparse.Namespace) -> int:
    handoff_file = REPO_ROOT / "docs" / "RELAY_HANDOFF.md"
    if not handoff_file.is_file():
        print(json.dumps({"ok": False, "error": f"Fichier absent : {handoff_file}"}))
        return 1

    content = handoff_file.read_text(encoding="utf-8", errors="replace")
    now_str = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    updated = content.replace("**Status:** PENDING_REVIEW", "**Status:** REVIEWED").replace(
        "Status: PENDING_REVIEW", "Status: REVIEWED"
    )
    if "**Relu le:**" not in updated:
        updated = updated.rstrip() + f"\n\n- **Relu le:** {now_str}\n"
    handoff_file.write_text(updated, encoding="utf-8")
    print(json.dumps({"ok": True, "path": str(handoff_file), "status": "REVIEWED", "reviewed_at": now_str}))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="CLI Gladys ↔ Antigravity Relay & Orchestrator")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_st = sub.add_parser("status", help="Affiche l'état du pont Gladys ↔ Antigravity et des backends locaux")
    p_st.set_defaults(func=cmd_status)

    p_rl = sub.add_parser("relay", help="Déclenche un relais local Gladys")
    p_rl.add_argument("--task", required=True, help="Objectif / tâche à exécuter")
    p_rl.add_argument("--conversation-id", default="manual")
    p_rl.add_argument("--local-direct", action="store_true", help="Exécute directement sur .143 sans passer par HTTP .100")
    p_rl.add_argument("--dry-run", action="store_true", help="Génère RELAY_HANDOFF.md sans appel LLM")
    p_rl.add_argument("--create-branch", action="store_true", help="Crée une branche relay/* si le working tree est propre")
    p_rl.add_argument("--max-turns", type=int, default=6)
    p_rl.set_defaults(func=cmd_relay)

    p_sim = sub.add_parser("simulate-quota", help="Simule un événement Stop de saturation quota via le hook Antigravity")
    p_sim.add_argument("--task", default="Vérifier git status et résumer les derniers changements")
    p_sim.add_argument("--conversation-id", default="")
    p_sim.add_argument("--dry-run", action="store_true")
    p_sim.set_defaults(func=cmd_simulate_quota)

    p_orc = sub.add_parser("orchestrate", help="Exécute un mandat via `agy -p` avec fallback local Gladys si quota saturé")
    p_orc.add_argument("--task", required=True)
    p_orc.add_argument("--conversation-id", default="")
    p_orc.add_argument("--mode", default="accept-edits", choices=["accept-edits", "auto", "plan"])
    p_orc.add_argument("--model", default="")
    p_orc.add_argument("--timeout-s", type=int, default=180)
    p_orc.add_argument("--no-fallback", action="store_true")
    p_orc.add_argument("--local-direct", action="store_true")
    p_orc.set_defaults(func=cmd_orchestrate)

    p_ack = sub.add_parser("ack-handoff", help="Marque docs/RELAY_HANDOFF.md comme REVIEWED")
    p_ack.set_defaults(func=cmd_ack_handoff)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
