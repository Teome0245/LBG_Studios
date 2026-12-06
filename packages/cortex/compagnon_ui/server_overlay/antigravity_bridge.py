"""Pont bidirectionnel Gladys ↔ Antigravity Orchestrator & Quota Relay.

Permet à Gladys (.100:5174 + worker .143:8095) :
1. D'observer en direct les sessions Antigravity (SessionStart, PostToolUse, Stop).
2. De détecter les saturations de quota / crédits et de prendre automatiquement
   le relais via les modèles locaux (.10 Turbo GPU / .110:8085 Qwen3-Coder 30B / .111).
3. D'orchestrer Antigravity (`agy -p`) avec bascule transparente en cas de quota épuisé.
4. De rédiger un fichier normalisé `docs/RELAY_HANDOFF.md` pour une reprise propre dans l'IDE.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

try:
    from src.services.gladys_agent_loop import run_gladys_dev_agent
    from src.services.gladys_dev_tools import (
        _invoke_windows_agent,
        execute_tool_call,
    )
except ImportError:
    from gladys_agent_loop import run_gladys_dev_agent  # type: ignore
    from gladys_dev_tools import (  # type: ignore
        _invoke_windows_agent,
        execute_tool_call,
    )

logger = logging.getLogger("lbg.gladys.antigravity_bridge")

_STATE_LOCK = threading.Lock()
_MAX_RECENT_TOOLS = 15
_MAX_EVENTS = 50
_MAX_RELAYS = 20
_RELAY_DEDUP_WINDOW_S = 120.0
_GLOBAL_RELAY_DEDUP_WINDOW_S = float(os.getenv("LBG_ANTIGRAVITY_GLOBAL_DEDUP_S", "45.0"))
_RELAY_EXEC_LOCKS: dict[int, asyncio.Lock] = {}


def _get_relay_exec_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    key = id(loop)
    lock = _RELAY_EXEC_LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _RELAY_EXEC_LOCKS[key] = lock
    return lock

RELAY_CORE_TOOLS: tuple[str, ...] = (
    "read_file",
    "edit_file",
    "write_file",
    "list_dir",
    "grep_search",
    "run_command",
    "antigravity_read_transcript",
    "antigravity_write_relay_handoff",
)

RELAY_COMPACT_SYSTEM_PROMPT = (
    "Tu es Gladys en mode Relais Local LBG Studios. Réponds en français, concis et factuel.\n"
    "1. Lis uniquement les lignes ciblées (read_file) avant toute édition.\n"
    "2. Si tu modifies du code, lance ruff/pytest via run_command.\n"
    "3. Ne fais aucune supposition non vérifiée : résume uniquement ce que tu as observé."
)

QUOTA_ERROR_RE = re.compile(
    r"(?i)("
    r"\bquota\b|"
    r"rate[\s_-]*limit|"
    r"\b429\b|"
    r"resource_exhausted|"
    r"weekly\s+limit|"
    r"5h\s+limit|"
    r"five\s+hour\s+limit|"
    r"limit\s+remaining|"
    r"out\s+of\s+credits|"
    r"ai\s+credit|"
    r"\bcapacity\b|"
    r"\boverloaded\b|"
    r"usage\s+limit"
    r")"
)


def _utc_iso(ts: float | None = None) -> str:
    dt = datetime.fromtimestamp(ts if ts is not None else time.time(), tz=timezone.utc)
    return dt.isoformat(timespec="seconds")


def _get_state_path() -> Path:
    env_p = (os.getenv("LBG_ANTIGRAVITY_BRIDGE_STATE") or "").strip()
    if env_p:
        return Path(env_p).expanduser().resolve()
    app_data = Path("/app/data")
    if app_data.is_dir():
        return app_data / "antigravity_bridge.json"
    return Path("/tmp/lbg_antigravity_bridge.json")


def _default_state() -> dict[str, Any]:
    return {"sessions": {}, "events": [], "relays": []}


def _load_state() -> dict[str, Any]:
    path = _get_state_path()
    if not path.is_file():
        return _default_state()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return _default_state()
        return {
            "sessions": raw.get("sessions") if isinstance(raw.get("sessions"), dict) else {},
            "events": raw.get("events") if isinstance(raw.get("events"), list) else [],
            "relays": raw.get("relays") if isinstance(raw.get("relays"), list) else [],
        }
    except Exception as exc:
        logger.warning("Lecture état antigravity_bridge impossible (%s): %s", path, exc)
        return _default_state()


def _save_state(state: dict[str, Any]) -> None:
    path = _get_state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def is_quota_error(termination_reason: str = "", error_text: str = "") -> bool:
    """Détecte une saturation de quota / limite de tokens ou crédits Antigravity."""
    reason = (termination_reason or "").strip().upper()
    if reason == "MAX_TOKEN_BUDGET_EXCEEDED":
        return True
    combined = f"{termination_reason or ''} {error_text or ''}".strip()
    if not combined:
        return False
    return bool(QUOTA_ERROR_RE.search(combined))


def verify_bridge_token(
    provided_token: str | None,
    *,
    client_host: str | None = None,
) -> bool:
    """Vérifie le header X-Gladys-Token contre LBG_GLADYS_DEV_TOKEN."""
    expected = (os.getenv("LBG_GLADYS_DEV_TOKEN") or "").strip()
    if expected:
        provided = (provided_token or "").strip()
        return bool(provided) and hmac.compare_digest(provided, expected)

    if (os.getenv("LBG_GLADYS_DEV_ALLOW_NO_AUTH") or "").strip() == "1":
        return True

    host = (client_host or "").strip().lower()
    if host in ("127.0.0.1", "::1", "localhost", "testclient"):
        return True
    if host == "" and os.getenv("PYTEST_CURRENT_TEST"):
        return True
    return False


def _slugify(text: str, max_len: int = 28) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return (cleaned[:max_len].strip("-") or "task")


def build_relay_conversation_id(cid: str) -> str:
    """Identifiant déterministe du fil interactif Compagnon UI pour un relais donné."""
    return f"relay_{_slugify(cid, 12)}"


def build_interactive_relay_url(cid: str) -> str:
    """URL directe Compagnon UI pour poursuivre le relais en direct avec Gladys."""
    base = (os.getenv("LBG_COMPAGNON_PUBLIC_URL") or "http://192.168.0.100:5174").strip().rstrip("/")
    return f"{base}/?conversation={build_relay_conversation_id(cid)}"


def record_antigravity_event(payload: dict[str, Any]) -> dict[str, Any]:
    """Enregistre un événement du cycle de vie Antigravity et décide d'un éventuel relais."""
    now = time.time()
    event_name = str(payload.get("event") or payload.get("hookEventName") or "unknown").strip()
    cid = str(
        payload.get("conversation_id") or payload.get("conversationId") or "default"
    ).strip() or "default"
    workspace = str(payload.get("workspace") or payload.get("cwd") or "").strip()
    model = str(payload.get("model") or payload.get("modelName") or "").strip()
    last_user_input = str(
        payload.get("last_user_input") or payload.get("lastUserInput") or ""
    ).strip()
    tool_name = str(payload.get("tool_name") or payload.get("toolName") or "").strip()
    termination_reason = str(
        payload.get("termination_reason") or payload.get("terminationReason") or ""
    ).strip()
    error_text = str(payload.get("error") or "").strip()
    transcript_path = str(
        payload.get("transcript_path") or payload.get("transcriptPath") or ""
    ).strip()
    ls_address = str(payload.get("ls_address") or "").strip()
    project_id = str(payload.get("project_id") or "").strip()
    git_status = str(payload.get("git_status") or "").strip()

    quota_exhausted = bool(payload.get("quota_exhausted")) or is_quota_error(
        termination_reason, error_text
    )

    if quota_exhausted:
        session_status = "quota_exhausted"
    elif event_name == "Stop":
        session_status = "error" if error_text else "idle"
    elif event_name in ("SessionStart", "PostToolUse", "PreInvocation", "PostInvocation"):
        session_status = "active"
    else:
        session_status = "active"

    with _STATE_LOCK:
        state = _load_state()
        sessions = state["sessions"]
        prev = sessions.get(cid) if isinstance(sessions.get(cid), dict) else {}

        recent_tools = list(prev.get("recent_tools") or [])
        if tool_name:
            recent_tools.append(
                {
                    "tool": tool_name,
                    "ok": not bool(error_text),
                    "ts": _utc_iso(now),
                }
            )
            recent_tools = recent_tools[-_MAX_RECENT_TOOLS:]

        session_entry = {
            "conversation_id": cid,
            "workspace": workspace or prev.get("workspace") or "",
            "model": model or prev.get("model") or "",
            "status": session_status,
            "last_event": event_name,
            "last_user_input": last_user_input or prev.get("last_user_input") or "",
            "last_error": error_text if event_name == "Stop" or error_text else prev.get("last_error", ""),
            "termination_reason": termination_reason or prev.get("termination_reason", ""),
            "quota_exhausted": quota_exhausted,
            "ls_address": ls_address or prev.get("ls_address") or "",
            "project_id": project_id or prev.get("project_id") or "",
            "transcript_path": transcript_path or prev.get("transcript_path") or "",
            "git_status": git_status or prev.get("git_status") or "",
            "recent_tools": recent_tools,
            "updated_at": _utc_iso(now),
        }
        sessions[cid] = session_entry

        # Garder les 30 sessions les plus récentes
        if len(sessions) > 30:
            ordered = sorted(
                sessions.items(),
                key=lambda kv: str(kv[1].get("updated_at") or ""),
                reverse=True,
            )
            state["sessions"] = dict(ordered[:30])

        event_entry = {
            "ts": _utc_iso(now),
            "epoch": round(now, 3),
            "event": event_name,
            "conversation_id": cid,
            "model": session_entry["model"],
            "tool_name": tool_name,
            "termination_reason": termination_reason,
            "quota_exhausted": quota_exhausted,
            "error": error_text[:280],
        }
        state["events"] = (state["events"] + [event_entry])[-_MAX_EVENTS:]

        auto_relay_env = os.getenv("LBG_ANTIGRAVITY_AUTO_RELAY", "1").strip().lower()
        auto_relay_allowed = (payload.get("auto_relay") is not False) and (
            auto_relay_env not in ("0", "false", "no", "off")
        )

        global_dedup_s = float(os.getenv("LBG_ANTIGRAVITY_GLOBAL_DEDUP_S", str(_GLOBAL_RELAY_DEDUP_WINDOW_S)))
        duplicate_recent = False
        for rel in reversed(state["relays"]):
            rel_ts = float(rel.get("created_epoch") or 0.0)
            age = now - rel_ts
            if rel.get("status") == "running" and age < 600.0:
                duplicate_recent = True
                break
            if rel.get("conversation_id") == cid and age < _RELAY_DEDUP_WINDOW_S:
                duplicate_recent = True
                break
            if age < global_dedup_s:
                duplicate_recent = True
                break

        should_trigger_relay = bool(
            quota_exhausted and auto_relay_allowed and not duplicate_recent
        )
        _save_state(state)

    return {
        "ok": True,
        "conversation_id": cid,
        "status": session_status,
        "quota_exhausted": quota_exhausted,
        "should_trigger_relay": should_trigger_relay,
        "session": session_entry,
    }


async def notify_desktop_best_effort(title: str, message: str) -> bool:
    """Notifie le poste Windows (.10:5005) en best-effort sans jamais bloquer ni lever."""
    enabled = (os.getenv("LBG_ANTIGRAVITY_NOTIFY_DESKTOP") or "1").strip().lower()
    if enabled in ("0", "false", "no", "off"):
        return False
    try:
        res = await _invoke_windows_agent(
            {"kind": "notify", "title": title[:80], "message": message[:240]},
            text=f"{title}: {message[:120]}",
            timeout_s=2.0,
        )
        return bool(res.get("ok"))
    except Exception as exc:
        logger.debug("Notification bureau best-effort ignorée : %s", exc)
        return False


async def notify_slack_best_effort(
    title: str,
    message: str,
    *,
    level: str = "info",
) -> bool:
    """Envoie une alerte Slack (#lbg-ops) via LBG_SLACK_WEBHOOK_OPS en best-effort."""
    enabled = (os.getenv("LBG_ANTIGRAVITY_NOTIFY_SLACK") or "1").strip().lower()
    if enabled in ("0", "false", "no", "off"):
        return False
    webhook = (os.getenv("LBG_SLACK_WEBHOOK_OPS") or "").strip()
    if not webhook:
        return False

    icons = {
        "warning": "⚠️",
        "error": "❌",
        "success": "✅",
        "info": "🤖",
    }
    icon = icons.get(level, "🤖")
    text = f"{icon} *{title[:120]}*\n{message[:2800]}"
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.post(webhook, json={"text": text})
        return 200 <= resp.status_code < 300
    except Exception as exc:
        logger.debug("Notification Slack best-effort ignorée : %s", exc)
        return False


def _save_relay_entry(entry: dict[str, Any]) -> None:
    with _STATE_LOCK:
        state = _load_state()
        relays = [r for r in state["relays"] if r.get("relay_id") != entry.get("relay_id")]
        relays.append(entry)
        state["relays"] = relays[-_MAX_RELAYS:]
        _save_state(state)


def _format_transcript_excerpt(res: dict[str, Any]) -> str:
    if not isinstance(res, dict) or not res.get("ok"):
        return ""
    entries = res.get("entries") or []
    lines: list[str] = []
    for item in entries[-8:]:
        if not isinstance(item, dict):
            continue
        role = item.get("source") or item.get("type") or "step"
        text = str(item.get("excerpt") or "").strip().replace("\n", " ")
        if text:
            lines.append(f"- [{role}] {text[:220]}")
    return "\n".join(lines)


async def execute_local_relay(
    *,
    task: str,
    conversation_id: str = "manual",
    trigger: str = "quota_exhausted",
    transcript_excerpt: str = "",
    git_status: str = "",
    create_branch: bool = False,
    dry_run: bool = False,
    max_turns: int = 6,
) -> dict[str, Any]:
    """Prend le relais d'Antigravity avec Gladys Dev Agent et génère docs/RELAY_HANDOFF.md."""
    now = time.time()
    cid = (conversation_id or "manual").strip() or "manual"
    task_clean = (task or "").strip()
    relay_id = f"relay_{int(now)}_{_slugify(cid, 8)}"

    interactive_cid = build_relay_conversation_id(cid)
    interactive_url = build_interactive_relay_url(cid)
    entry: dict[str, Any] = {
        "relay_id": relay_id,
        "conversation_id": cid,
        "interactive_conversation_id": interactive_cid,
        "interactive_url": interactive_url,
        "trigger": trigger,
        "status": "running",
        "task": task_clean,
        "provider": "",
        "model": "",
        "handoff_path": "docs/RELAY_HANDOFF.md",
        "branch": "",
        "summary": "",
        "tools_used": [],
        "error": "",
        "created_at": _utc_iso(now),
        "created_epoch": now,
        "finished_at": "",
    }
    _save_relay_entry(entry)

    try:
        async with _get_relay_exec_lock():
            excerpt = (transcript_excerpt or "").strip()
            if not excerpt and cid not in ("manual", "default", ""):
                tr_res = await execute_tool_call(
                    "antigravity_read_transcript",
                    {"conversation_id": cid, "max_entries": 8},
                )
                excerpt = _format_transcript_excerpt(tr_res)

            if not task_clean:
                with _STATE_LOCK:
                    sess = _load_state()["sessions"].get(cid, {})
                task_clean = str(sess.get("last_user_input") or "").strip() or (
                    "Reprendre la tâche en cours sur le dépôt, vérifier git status et produire un état clair."
                )
                entry["task"] = task_clean

            g_status = (git_status or "").strip()
            if not g_status:
                gs_res = await execute_tool_call(
                    "run_command",
                    {"command": "git status --short", "timeout_s": 10},
                )
                if gs_res.get("ok"):
                    g_status = str(gs_res.get("stdout") or "").strip()

            branch_note = "branche courante conservée"
            if create_branch:
                br_res = await execute_tool_call(
                    "run_command",
                    {"command": "git rev-parse --abbrev-ref HEAD", "timeout_s": 8},
                )
                current_branch = str(br_res.get("stdout") or "").strip()
                if not g_status:
                    new_branch = f"relay/{_slugify(task_clean, 20)}-{int(now) % 10000}"
                    co_res = await execute_tool_call(
                        "run_command",
                        {"command": f"git checkout -b {new_branch}", "timeout_s": 10},
                    )
                    if co_res.get("ok"):
                        entry["branch"] = new_branch
                        branch_note = f"branche dédiée créée : {new_branch} (depuis {current_branch})"
                    else:
                        entry["branch"] = current_branch
                        branch_note = f"échec création branche ({co_res.get('stderr', '')[:80]}), resté sur {current_branch}"
                else:
                    entry["branch"] = current_branch
                    branch_note = f"working tree non vide → resté sur {current_branch} (aucune modification détruite)"

            if dry_run:
                summary = (
                    f"Simulation de relais local réussie (dry_run=True). "
                    f"Déclencheur : {trigger}. {branch_note}."
                )
                handoff_res = await execute_tool_call(
                    "antigravity_write_relay_handoff",
                    {
                        "summary": summary,
                        "objective": task_clean,
                        "actions": f"- Simulation dry-run sans appel LLM ({branch_note})",
                        "diff_stat": g_status or "(propre)",
                        "tests_summary": "dry_run — aucun test exécuté",
                        "conversation_id": cid,
                        "trigger": trigger,
                        "model_used": "dry_run",
                        "status": "PENDING_REVIEW",
                    },
                )
                entry.update(
                    {
                        "status": "done" if handoff_res.get("ok") else "error",
                        "provider": "dry_run",
                        "model": "dry_run",
                        "summary": summary,
                        "error": "" if handoff_res.get("ok") else str(handoff_res.get("error") or ""),
                        "finished_at": _utc_iso(),
                    }
                )
                _save_relay_entry(entry)
                await notify_slack_best_effort(
                    f"Relais local Gladys [dry-run] ({cid[:8]})",
                    f"Déclencheur : `{trigger}` · Objectif : {task_clean[:200]}\n"
                    f"Handoff : `docs/RELAY_HANDOFF.md` (`PENDING_REVIEW`)\n"
                    f"Compagnon UI : {interactive_url}",
                    level="info",
                )
                return {"ok": bool(handoff_res.get("ok")), **entry, "handoff": handoff_res}

            relay_prompt_parts = [
                f"RELAIS LOCAL GLADYS (Antigravity indisponible — déclencheur : {trigger}).",
                f"Objectif à poursuivre : {task_clean}",
            ]
            if excerpt:
                relay_prompt_parts.append(f"Extrait récent de la session Antigravity ({cid}) :\n{excerpt}")
            if g_status:
                relay_prompt_parts.append(f"État Git actuel (git status --short) :\n{g_status[:1200]}")
            relay_prompt_parts.append(
                "Consignes strictes :\n"
                "- Effectue uniquement des actions ciblées et vérifiables pour avancer sur l'objectif.\n"
                "- Lis la zone concernée avant d'éditer, respecte les File Locks, et lance ruff/pytest si tu modifies du code.\n"
                "- Ne fais pas d'hypothèses non vérifiées et termine par un résumé factuel (fichiers, commandes, résultat)."
            )
            relay_prompt = "\n\n".join(relay_prompt_parts)

            relay_timeout_s = float(os.getenv("LBG_GLADYS_RELAY_TURN_TIMEOUT_S", "180"))
            wait_heavy_s = float(os.getenv("LBG_GLADYS_RELAY_WAIT_HEAVY_S", "35"))
            agent_res = await run_gladys_dev_agent(
                relay_prompt,
                conversation_id=interactive_cid,
                max_turns=max_turns,
                timeout_per_turn_s=relay_timeout_s,
                tools_subset=RELAY_CORE_TOOLS,
                system_prompt_override=RELAY_COMPACT_SYSTEM_PROMPT,
                prefer_fast_relay=True,
                wait_for_heavy_slot_s=wait_heavy_s,
            )

            diff_res = await execute_tool_call(
                "run_command",
                {"command": "git diff --stat", "timeout_s": 10},
            )
            post_status_res = await execute_tool_call(
                "run_command",
                {"command": "git status --short", "timeout_s": 10},
            )
            diff_stat = str(diff_res.get("stdout") or "").strip()
            post_status = str(post_status_res.get("stdout") or "").strip()
            combined_diff = "\n".join(
                part for part in (diff_stat, f"Status:\n{post_status}" if post_status else "") if part
            )

            tools_used = agent_res.get("tools_used") or []
            actions_lines = [f"- Branche / contexte : {branch_note}"]
            for t in tools_used[:12]:
                if isinstance(t, dict):
                    actions_lines.append(
                        f"- `{t.get('tool')}` ({'ok' if t.get('ok') else 'erreur'}, {round(float(t.get('ms') or 0), 1)} ms)"
                    )

            summary_text = str(agent_res.get("content") or agent_res.get("response") or "").strip()
            if not summary_text:
                summary_text = "Relais exécuté sans texte de synthèse."

            model_used = str(agent_res.get("model_used") or agent_res.get("model") or "local")
            provider_used = str(agent_res.get("provider") or "llama_server_local")

            handoff_res = await execute_tool_call(
                "antigravity_write_relay_handoff",
                {
                    "summary": summary_text,
                    "objective": task_clean,
                    "actions": "\n".join(actions_lines),
                    "diff_stat": combined_diff or "(aucune modification de fichiers)",
                    "tests_summary": f"Outils appelés : {len(tools_used)} | ok={bool(agent_res.get('ok'))}",
                    "conversation_id": cid,
                    "trigger": trigger,
                    "model_used": f"{model_used} ({provider_used})",
                    "status": "PENDING_REVIEW",
                },
            )

            ok_flag = bool(agent_res.get("ok")) and bool(handoff_res.get("ok"))
            entry.update(
                {
                    "status": "done" if ok_flag else "error",
                    "provider": provider_used,
                    "model": model_used,
                    "summary": summary_text[:1500],
                    "tools_used": tools_used[:12],
                    "error": "" if ok_flag else str(handoff_res.get("error") or summary_text[:300]),
                    "finished_at": _utc_iso(),
                }
            )
            _save_relay_entry(entry)
            await notify_slack_best_effort(
                f"Relais local Gladys {'terminé' if ok_flag else 'en échec'} ({cid[:8]})",
                f"Modèle : `{model_used}` (`{provider_used}`) · Déclencheur : `{trigger}`\n"
                f"Handoff : `docs/RELAY_HANDOFF.md` (`PENDING_REVIEW`)\n"
                f"Compagnon UI : {interactive_url}\n"
                f"Résumé : {summary_text[:600]}",
                level="success" if ok_flag else "error",
            )
            return {"ok": ok_flag, **entry, "handoff": handoff_res}
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
        entry.update(
            {
                "status": "error",
                "error": err,
                "finished_at": _utc_iso(),
            }
        )
        _save_relay_entry(entry)
        return {"ok": False, **entry}


async def orchestrate_with_fallback(
    *,
    prompt: str,
    conversation_id: str = "",
    mode: str = "accept-edits",
    model: str = "",
    timeout_s: int = 180,
    auto_fallback: bool = True,
) -> dict[str, Any]:
    """Exécute un mandat via Antigravity CLI (`agy -p`) avec repli auto sur Gladys local si quota saturé."""
    res = await execute_tool_call(
        "antigravity_run_task",
        {
            "prompt": prompt,
            "conversation_id": conversation_id,
            "mode": mode,
            "model": model,
            "timeout_s": timeout_s,
        },
    )

    cid = str(res.get("conversation_id") or conversation_id or "orchestrate").strip()
    quota_hit = bool(res.get("quota_exhausted")) or is_quota_error(
        "", str(res.get("error") or "")
    )

    if res.get("ok") and not quota_hit:
        record_antigravity_event(
            {
                "event": "Stop",
                "conversation_id": cid,
                "last_user_input": prompt[:400],
                "model": model or "antigravity",
                "termination_reason": "NO_TOOL_CALL",
                "quota_exhausted": False,
                "auto_relay": False,
            }
        )
        return {
            "ok": True,
            "engine": "antigravity",
            "fallback_used": False,
            "result": res,
        }

    record_antigravity_event(
        {
            "event": "Stop",
            "conversation_id": cid,
            "last_user_input": prompt[:400],
            "model": model or "antigravity",
            "termination_reason": "ERROR",
            "error": str(res.get("error") or "Antigravity failure")[:400],
            "quota_exhausted": quota_hit,
            "auto_relay": False,
        }
    )

    if quota_hit and auto_fallback:
        await notify_slack_best_effort(
            f"Bascule auto Antigravity → Gladys ({cid[:8]})",
            f"Quota saturé pendant `agy -p` — relais local lancé sur : {prompt[:220]}",
            level="warning",
        )
        relay = await execute_local_relay(
            task=prompt,
            conversation_id=cid,
            trigger="orchestrate_quota_fallback",
        )
        return {
            "ok": bool(relay.get("ok")),
            "engine": "gladys_local_relay",
            "fallback_used": True,
            "antigravity_error": res.get("error"),
            "relay": relay,
        }

    return {
        "ok": False,
        "engine": "antigravity",
        "fallback_used": False,
        "quota_exhausted": quota_hit,
        "error": res.get("error") or "Échec Antigravity CLI",
        "result": res,
    }


async def _probe_backend(url: str, *, kind: str) -> dict[str, Any]:
    t0 = time.time()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(1.5, connect=1.0)) as client:
            resp = await client.get(url)
        latency_ms = round((time.time() - t0) * 1000, 1)
        if resp.status_code != 200:
            return {"ok": False, "url": url, "kind": kind, "status_code": resp.status_code, "ms": latency_ms}
        data = resp.json()
        models: list[str] = []
        raw_items = data.get("models") or data.get("data") or []
        for item in raw_items[:8]:
            if isinstance(item, dict):
                name = item.get("name") or item.get("id") or item.get("model")
                if isinstance(name, str) and name:
                    models.append(name)
        return {"ok": True, "url": url, "kind": kind, "ms": latency_ms, "models": models}
    except Exception as exc:
        return {
            "ok": False,
            "url": url,
            "kind": kind,
            "error": type(exc).__name__,
            "ms": round((time.time() - t0) * 1000, 1),
        }


async def get_bridge_status() -> dict[str, Any]:
    """Retourne l'état complet du pont Antigravity ↔ Gladys et des backends locaux."""
    with _STATE_LOCK:
        state = _load_state()

    sessions_list = sorted(
        state["sessions"].values(),
        key=lambda s: str(s.get("updated_at") or ""),
        reverse=True,
    )

    handoff_info: dict[str, Any] = {"exists": False, "status": "NONE", "path": "docs/RELAY_HANDOFF.md"}
    try:
        rf = await execute_tool_call(
            "read_file",
            {"path": "docs/RELAY_HANDOFF.md", "start_line": 1, "end_line": 25},
        )
        if rf.get("ok"):
            content = str(rf.get("content") or "")
            m = re.search(r"Status:\*{0,2}\s*([A-Z_]+)", content)
            handoff_info = {
                "exists": True,
                "status": m.group(1) if m else "UNKNOWN",
                "path": "docs/RELAY_HANDOFF.md",
            }
    except Exception:
        pass

    turbo_base = (os.getenv("LBG_OLLAMA_TURBO_URL") or "http://192.168.0.10:8085/v1").rstrip("/")
    heavy_base = (os.getenv("LBG_LLAMA_SERVER_URL") or "http://192.168.0.110:8085/v1").rstrip("/")
    light_base = (os.getenv("LBG_OLLAMA_LIGHT_URL") or "http://192.168.0.111:11434").rstrip("/")

    if turbo_base.endswith("/v1") or ":8085" in turbo_base:
        turbo_v1 = turbo_base if turbo_base.endswith("/v1") else f"{turbo_base}/v1"
        turbo_probe = await _probe_backend(f"{turbo_v1}/models", kind="openai")
    else:
        turbo_probe = await _probe_backend(f"{turbo_base}/api/tags", kind="ollama")

    backends = {
        "turbo_10": turbo_probe,
        "heavy_110": await _probe_backend(f"{heavy_base}/models", kind="openai"),
        "light_111": await _probe_backend(f"{light_base}/api/tags", kind="ollama"),
    }

    return {
        "ok": True,
        "service": "antigravity_bridge",
        "auto_relay_enabled": os.getenv("LBG_ANTIGRAVITY_AUTO_RELAY", "1").strip().lower()
        not in ("0", "false", "no", "off"),
        "sessions_count": len(sessions_list),
        "sessions": sessions_list[:10],
        "recent_events": state["events"][-10:],
        "recent_relays": state["relays"][-5:],
        "handoff": handoff_info,
        "backends": backends,
    }
