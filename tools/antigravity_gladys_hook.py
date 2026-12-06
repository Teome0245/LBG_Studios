#!/usr/bin/env python3
"""Hook de cycle de vie Antigravity ↔ Gladys (SessionStart, PostToolUse, Stop).

Lit le payload JSON Antigravity sur stdin, informe Gladys (.100:5174/api/antigravity/events)
de façon non bloquante, déclenche le relais local en cas de saturation quota, et injecte
le rappel de relecture `docs/RELAY_HANDOFF.md` à la reprise de session.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

QUOTA_RE = re.compile(
    r"(?i)(\bquota\b|rate[\s_-]*limit|\b429\b|resource_exhausted|weekly\s+limit|"
    r"5h\s+limit|five\s+hour\s+limit|limit\s+remaining|out\s+of\s+credits|"
    r"ai\s+credit|\bcapacity\b|\boverloaded\b|usage\s+limit|MAX_TOKEN_BUDGET_EXCEEDED)"
)

HEARTBEAT_FILE = Path("/tmp/lbg_antigravity_hook_hb.ts")
THROTTLE_SECONDS = 5.0


def _load_env_fallback() -> tuple[str, str]:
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


def _resolve_workspace(payload: dict[str, Any]) -> Path:
    candidates: list[str] = []
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd.strip():
        candidates.append(cwd.strip())
    wpaths = payload.get("workspacePaths")
    if isinstance(wpaths, list):
        for wp in wpaths:
            if isinstance(wp, str) and wp.strip():
                candidates.append(wp.strip())
    candidates.append(str(Path(__file__).resolve().parent.parent))

    for c in candidates:
        p = Path(c).expanduser().resolve()
        if p.is_dir():
            if (p / ".git").exists() or (p / "docs").is_dir():
                return p
    return Path(__file__).resolve().parent.parent


def _is_quota_hit(payload: dict[str, Any]) -> bool:
    if payload.get("quota_exhausted") is True:
        return True
    reason = str(payload.get("terminationReason") or payload.get("termination_reason") or "").strip()
    if reason.upper() == "MAX_TOKEN_BUDGET_EXCEEDED":
        return True
    err = str(payload.get("error") or "").strip()
    return bool(QUOTA_RE.search(f"{reason} {err}"))


def _collect_git_status(workspace: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "status", "--short"],
            cwd=str(workspace),
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        lines = (proc.stdout or "").strip().splitlines()[:20]
        return "\n".join(lines)
    except Exception:
        return ""


def _post_event(
    gladys_url: str,
    token: str,
    body: dict[str, Any],
    *,
    timeout_s: float = 2.0,
) -> tuple[bool, str]:
    url = f"{gladys_url}/antigravity/events"
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Gladys-Token"] = token
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return 200 <= resp.status < 300, raw
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _append_relay_log(line: str) -> None:
    try:
        log_path = Path.home() / ".config" / "lbg" / "antigravity_relay.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {line}\n")
    except OSError:
        pass


def _spawn_local_relay_fallback(
    workspace: Path,
    cid: str,
    task: str,
    *,
    dry_run: bool = False,
) -> None:
    cli = workspace / "tools" / "gladys_relay_cli.py"
    if not cli.is_file():
        return
    cmd = [
        sys.executable,
        str(cli),
        "relay",
        "--local-direct",
        "--conversation-id",
        cid or "hook_fallback",
        "--task",
        task or "Poursuivre la tâche interrompue suite à saturation quota Antigravity.",
    ]
    if dry_run:
        cmd.append("--dry-run")

    log_path = Path.home() / ".config" / "lbg" / "antigravity_relay.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_f = open(log_path, "a", encoding="utf-8")
        subprocess.Popen(
            cmd,
            cwd=str(workspace),
            stdout=log_f,
            stderr=log_f,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception as exc:
        _append_relay_log(f"spawn fallback error: {type(exc).__name__}: {exc}")


def _should_throttle_post_tool(has_error: bool) -> bool:
    if has_error or (os.getenv("LBG_ANTIGRAVITY_HOOK_NO_THROTTLE") or "").strip() == "1":
        return False
    now = time.time()
    try:
        if HEARTBEAT_FILE.is_file():
            last = float(HEARTBEAT_FILE.read_text(encoding="utf-8").strip() or "0")
            if (now - last) < THROTTLE_SECONDS:
                return True
        HEARTBEAT_FILE.write_text(str(now), encoding="utf-8")
    except Exception:
        return False
    return False


def main() -> int:
    raw_stdin = sys.stdin.read()
    try:
        payload = json.loads(raw_stdin) if raw_stdin.strip() else {}
        if not isinstance(payload, dict):
            payload = {}
    except Exception:
        payload = {}

    event_name = str(payload.get("hookEventName") or payload.get("event") or "").strip()
    cid = str(payload.get("conversationId") or payload.get("conversation_id") or "default").strip()
    workspace = _resolve_workspace(payload)
    gladys_url, token = _load_env_fallback()

    tool_call = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
    tool_name = str(tool_call.get("name") or payload.get("toolName") or payload.get("tool_name") or "").strip()
    error_text = str(payload.get("error") or "").strip()
    termination_reason = str(
        payload.get("terminationReason") or payload.get("termination_reason") or ""
    ).strip()
    last_user_input = str(
        payload.get("lastUserInput") or payload.get("last_user_input") or ""
    ).strip()
    model_name = str(payload.get("modelName") or payload.get("model") or "").strip()
    transcript_path = str(
        payload.get("transcriptPath") or payload.get("transcript_path") or ""
    ).strip()

    base_event: dict[str, Any] = {
        "event": event_name or "SessionStart",
        "conversation_id": cid,
        "workspace": str(workspace),
        "model": model_name,
        "last_user_input": last_user_input[:1000],
        "transcript_path": transcript_path,
        "ls_address": os.getenv("ANTIGRAVITY_LS_ADDRESS", ""),
        "project_id": os.getenv("ANTIGRAVITY_PROJECT_ID", ""),
    }

    if event_name == "SessionStart":
        _post_event(gladys_url, token, base_event, timeout_s=2.0)
        handoff_file = workspace / "docs" / "RELAY_HANDOFF.md"
        if handoff_file.is_file():
            try:
                content = handoff_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                content = ""
            if "Status: PENDING_REVIEW" in content or "**Status:** PENDING_REVIEW" in content:
                out = {
                    "injectSteps": [
                        {
                            "systemMessage": {
                                "systemMessage": (
                                    "Un relais local Gladys a été exécuté pendant une saturation de quota. "
                                    "Lis docs/RELAY_HANDOFF.md et vérifie git status / git diff avant de "
                                    "poursuivre, puis marque le handoff comme relu via "
                                    "`python3 tools/gladys_relay_cli.py ack-handoff`."
                                )
                            }
                        }
                    ]
                }
                sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
                return 0
        sys.stdout.write("{}\n")
        return 0

    if event_name == "PostToolUse":
        if not _should_throttle_post_tool(bool(error_text)):
            _post_event(
                gladys_url,
                token,
                {
                    **base_event,
                    "tool_name": tool_name,
                    "error": error_text[:500],
                },
                timeout_s=1.5,
            )
        sys.stdout.write("{}\n")
        return 0

    if event_name == "Stop":
        quota_hit = _is_quota_hit(payload)
        git_status = _collect_git_status(workspace)
        stop_payload = {
            **base_event,
            "termination_reason": termination_reason,
            "error": error_text[:800],
            "quota_exhausted": quota_hit,
            "auto_relay": bool(quota_hit and payload.get("auto_relay") is not False),
            "git_status": git_status,
            "dry_run": bool(payload.get("dry_run")),
            "task": str(payload.get("task") or last_user_input)[:1000],
        }
        posted, detail = _post_event(gladys_url, token, stop_payload, timeout_s=2.5)
        if quota_hit:
            _append_relay_log(
                f"QUOTA_HIT cid={cid} reason={termination_reason} posted={posted} detail={detail[:160]}"
            )
            if (
                not posted
                and not payload.get("no_local_spawn")
                and (os.getenv("LBG_ANTIGRAVITY_HOOK_SPAWN_LOCAL") or "1").strip() != "0"
            ):
                _spawn_local_relay_fallback(
                    workspace,
                    cid,
                    str(payload.get("task") or last_user_input),
                    dry_run=bool(payload.get("dry_run")),
                )

        sys.stdout.write('{"decision": "allow"}\n')
        return 0

    # Événement générique ou test manuel sans hookEventName explicite
    if event_name:
        _post_event(gladys_url, token, base_event, timeout_s=1.5)
    sys.stdout.write("{}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
