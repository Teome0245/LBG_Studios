#!/usr/bin/env python3
"""Daemon collaborateur Slack « Lia / Gladys » pour LBG Studios.

- Écoute le Message Direct (DM) avec Stève (conversation libre + commandes Antigravity/Gladys)
  et les commandes préfixées (`agy ...`, `gladys ...`, `lia ...`) dans `#lbg-ops` (en thread).
- Ne touche ni ne concurrence `lbg-slack-hitl-poll` / `lbg-slack-hitl-socket` sur `.140`.
- Zéro port entrant requis (polling Slack sortant sur allowlist stricte).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
import noel_slack_deploy_gate as nsdg  # noqa: E402

DEFAULT_STATE_FILE = Path.home() / ".config" / "lbg" / "gladys_slack_bridge_state.json"

_BOT_MENTION_RE = re.compile(r"^(?:<@[A-Z0-9]+>\s*)+")


def _parse_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k:
                out[k] = v
    except OSError:
        pass
    return out


def load_config() -> dict[str, Any]:
    """Charge la config depuis os.environ puis ~/.config/lbg/gladys_slack.env & gladys_dev_worker.env."""
    merged: dict[str, str] = {}
    for env_path in (
        Path.home() / ".config" / "lbg" / "gladys_dev_worker.env",
        Path.home() / ".config" / "lbg" / "gladys_slack.env",
    ):
        merged.update(_parse_env_file(env_path))

    def _get(key: str, default: str = "") -> str:
        val = os.getenv(key)
        if val is not None and val.strip():
            return val.strip()
        return merged.get(key, default).strip()

    allow_raw = _get("LBG_SLACK_ALLOWLIST", "")
    allowlist = [u.strip() for u in allow_raw.split(",") if u.strip()]
    try:
        poll_s = max(2.0, float(_get("LBG_GLADYS_SLACK_POLL_S", "4.0")))
    except ValueError:
        poll_s = 4.0

    state_raw = _get("LBG_GLADYS_SLACK_STATE", "")
    state_path = Path(state_raw).expanduser() if state_raw else DEFAULT_STATE_FILE

    return {
        "bot_token": _get("LBG_SLACK_BOT_TOKEN", ""),
        "allowlist": allowlist,
        "channel_ops": _get("LBG_SLACK_CHANNEL_OPS", ""),
        "dm_channel": _get("LBG_SLACK_DM_CHANNEL", ""),
        "gladys_url": _get("LBG_GLADYS_URL", "http://192.168.0.100:5174/api").rstrip("/"),
        "gladys_token": _get("LBG_GLADYS_DEV_TOKEN", ""),
        "poll_s": poll_s,
        "state_path": state_path,
    }


def slack_api(
    method: str,
    bot_token: str,
    payload: dict[str, Any] | None = None,
    *,
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    if not bot_token:
        return {"ok": False, "error": "missing_bot_token"}
    url = f"https://slack.com/api/{method}"
    data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {bot_token}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return {"ok": False, "error": f"http_{exc.code}: {body[:200]}"}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    token: str = "",
    timeout_s: float = 30.0,
) -> dict[str, Any]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Gladys-Token"] = token
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return {"ok": False, "status_code": exc.code, "error": body[:400]}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _parse_known_subcommand(body: str) -> dict[str, str] | None:
    low = body.strip().lower()
    if not low:
        return None
    if low in ("help", "aide", "?"):
        return {"cmd": "help", "arg": ""}
    if low == "status":
        return {"cmd": "status", "arg": ""}
    if low == "handoff":
        return {"cmd": "handoff", "arg": ""}
    if low == "ack":
        return {"cmd": "ack", "arg": ""}
    if low in ("deploys", "deploy list", "deploy status"):
        return {"cmd": "deploy_list", "arg": ""}

    m_deploy_rej = re.match(r"^(?:refuser|annuler|reject)\s+deploy\s+([a-zA-Z0-9_-]{3,48})$", body.strip(), re.IGNORECASE)
    if m_deploy_rej:
        return {"cmd": "deploy_reject", "arg": m_deploy_rej.group(1)}

    m_deploy_app = re.match(r"^(?:valider\s+deploy|deploy\s+prod|deploy)\s+([a-zA-Z0-9_-]{3,48})$", body.strip(), re.IGNORECASE)
    if m_deploy_app:
        return {"cmd": "deploy_approve", "arg": m_deploy_app.group(1)}

    m_relay = re.match(r"^relay(?:\s+(.*))?$", body.strip(), re.IGNORECASE | re.DOTALL)
    if m_relay:
        arg = (m_relay.group(1) or "").strip()
        if not arg:
            return {"cmd": "help", "arg": "Précise la consigne après `relay`."}
        return {"cmd": "relay", "arg": arg}

    m_orch = re.match(r"^(?:run|orchestrate)(?:\s+(.*))?$", body.strip(), re.IGNORECASE | re.DOTALL)
    if m_orch:
        arg = (m_orch.group(1) or "").strip()
        if not arg:
            return {"cmd": "help", "arg": "Précise la consigne après `run`."}
        return {"cmd": "orchestrate", "arg": arg}

    return None


def parse_slack_command(text: str, *, is_dm: bool) -> dict[str, str] | None:
    """Route un message Slack vers une commande structurée ou `ask`, ou None si hors périmètre."""
    clean = _BOT_MENTION_RE.sub("", (text or "").strip()).strip()
    if not clean:
        return None

    m_agy = re.match(r"^agy(?:\s+(.*))?$", clean, re.IGNORECASE | re.DOTALL)
    if m_agy:
        rest = (m_agy.group(1) or "").strip()
        if not rest:
            return {"cmd": "help", "arg": ""}
        sub = _parse_known_subcommand(rest)
        return sub if sub is not None else {"cmd": "help", "arg": ""}

    m_persona = re.match(r"^(?:gladys|lia)\s*[:,]?\s*(.*)$", clean, re.IGNORECASE | re.DOTALL)
    if m_persona:
        rest = (m_persona.group(1) or "").strip()
        if not rest:
            return {"cmd": "help", "arg": ""}
        if rest.lower().startswith("agy ") or rest.lower() == "agy":
            return parse_slack_command(rest, is_dm=is_dm)
        sub = _parse_known_subcommand(rest)
        if sub is not None:
            return sub
        return {"cmd": "ask", "arg": rest}

    if not is_dm:
        return None

    sub_dm = _parse_known_subcommand(clean)
    if sub_dm is not None:
        return sub_dm
    return {"cmd": "ask", "arg": clean}


def _help_text(hint: str = "") -> str:
    prefix = f"⚠️ {hint}\n\n" if hint else ""
    return (
        f"{prefix}*Lia / Gladys — Pilotage Antigravity & Studio (Slack)*\n"
        "• `agy status` — état sessions Antigravity, backends `.10`/`.110`/`.111` et handoff\n"
        "• `agy relay <tâche>` — force un relais local Gladys maintenant\n"
        "• `agy run <tâche>` — lance Antigravity (`agy -p`) avec repli auto Gladys si quota saturé\n"
        "• `agy handoff` — affiche le dernier `docs/RELAY_HANDOFF.md`\n"
        "• `agy ack` — marque `docs/RELAY_HANDOFF.md` comme `REVIEWED`\n"
        "• `deploys` · `deploy <id>` · `refuser deploy <id>` — valider ou annuler un déploiement prod en attente\n"
        "• *En DM* : écris directement ta demande (ou `gladys <ordre>` dans `#lbg-ops`)."
    )


def format_status_reply(status_data: dict[str, Any]) -> str:
    if not status_data.get("ok"):
        return f"❌ Gladys bridge injoignable : `{status_data.get('error', 'erreur inconnue')}`"

    handoff = status_data.get("handoff") or {}
    backends = status_data.get("backends") or {}
    sessions = status_data.get("sessions") or []

    b_parts: list[str] = []
    for label, key in (("GPU .10", "turbo_10"), ("30B .110", "heavy_110"), ("H24 .111", "light_111")):
        info = backends.get(key) or {}
        b_parts.append(f"{'🟢' if info.get('ok') else '🔴'} {label}")

    lines = [
        "*État Gladys ↔ Antigravity*",
        f"• Backends : {' · '.join(b_parts)}",
        f"• Handoff (`docs/RELAY_HANDOFF.md`) : `{handoff.get('status', 'NONE')}`",
        f"• Sessions suivies : `{status_data.get('sessions_count', len(sessions))}`",
    ]
    for s in sessions[:3]:
        cid = str(s.get("conversation_id") or "?")[:8]
        st = s.get("status") or "?"
        mdl = s.get("model") or "?"
        q_flag = " ⚠️QUOTA" if s.get("quota_exhausted") else ""
        lines.append(f"  - `{cid}` · `{st}`{q_flag} · `{mdl}`")
    return "\n".join(lines)


def read_handoff_text(repo_root: Path = REPO_ROOT) -> str:
    hp = repo_root / "docs" / "RELAY_HANDOFF.md"
    if not hp.is_file():
        return "ℹ️ Aucun fichier `docs/RELAY_HANDOFF.md` présent."
    content = hp.read_text(encoding="utf-8", errors="replace").strip()
    if len(content) > 2800:
        content = content[:2800] + "\n\n[… tronqué …]"
    return content


def ack_handoff_file(repo_root: Path = REPO_ROOT) -> str:
    hp = repo_root / "docs" / "RELAY_HANDOFF.md"
    if not hp.is_file():
        return "ℹ️ Aucun fichier `docs/RELAY_HANDOFF.md` à acquitter."
    content = hp.read_text(encoding="utf-8", errors="replace")
    now_str = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    updated = content.replace("**Status:** PENDING_REVIEW", "**Status:** REVIEWED").replace(
        "Status: PENDING_REVIEW", "Status: REVIEWED"
    )
    if "**Relu le:**" not in updated:
        updated = updated.rstrip() + f"\n\n- **Relu le:** {now_str}\n"
    hp.write_text(updated, encoding="utf-8")
    return f"✅ `docs/RELAY_HANDOFF.md` marqué `REVIEWED` ({now_str})."


def format_ask_reply(ask_res: dict[str, Any]) -> str:
    if not ask_res:
        return "❌ Réponse vide de Gladys."
    inner = ask_res.get("response")
    if isinstance(inner, dict):
        txt = str(inner.get("content") or inner.get("response") or "").strip()
        if not txt and inner.get("error"):
            txt = f"⚠️ {inner.get('error')}"
    elif isinstance(inner, str):
        txt = inner.strip()
    else:
        txt = str(ask_res.get("content") or "").strip()
    if not txt:
        txt = f"⚠️ Erreur Gladys : `{ask_res.get('error', 'réponse vide')}`"
    return txt[:2800]


def execute_parsed_command(
    parsed: dict[str, str],
    *,
    cfg: dict[str, Any],
    user_id: str,
    channel: str,
    thread_ts: str | None,
    repo_root: Path = REPO_ROOT,
) -> str:
    cmd = parsed["cmd"]
    arg = parsed.get("arg", "")
    gladys_url = cfg["gladys_url"]
    token = cfg["gladys_token"]
    bot_token = cfg["bot_token"]

    if cmd == "help":
        return _help_text(arg)

    if cmd == "status":
        st = http_json(f"{gladys_url}/antigravity/status", timeout_s=8.0)
        return format_status_reply(st)

    if cmd == "handoff":
        return read_handoff_text(repo_root)

    if cmd == "ack":
        return ack_handoff_file(repo_root)

    if cmd == "deploy_list":
        return nsdg.format_pending_deploys()

    if cmd == "deploy_approve":
        slack_api(
            "chat.postMessage",
            bot_token,
            {
                "channel": channel,
                "text": f"⏳ Déploiement prod `{arg}` lancé (re-check CI obligatoire + déploiement)...",
                **({"thread_ts": thread_ts} if thread_ts else {}),
            },
        )
        res = nsdg.approve_and_execute_deploy(arg, approved_by=user_id, repo_root=repo_root)
        return str(res.get("message") or f"❌ Échec `{arg}`")

    if cmd == "deploy_reject":
        res = nsdg.reject_deploy(arg, rejected_by=user_id)
        return str(res.get("message") or f"❌ Échec refus `{arg}`")

    if cmd == "relay":
        slack_api(
            "chat.postMessage",
            bot_token,
            {
                "channel": channel,
                "text": f"⏳ Relais local Gladys lancé sur : _{arg[:180]}_",
                **({"thread_ts": thread_ts} if thread_ts else {}),
            },
        )
        res = http_json(
            f"{gladys_url}/antigravity/relay",
            method="POST",
            token=token,
            payload={"task": arg, "trigger": "slack_command", "max_turns": 4},
            timeout_s=300.0,
        )
        if res.get("ok"):
            mdl = res.get("model") or "local"
            prov = res.get("provider") or "local"
            summary = str(res.get("summary") or "").strip()[:1400]
            return f"✅ *Relais terminé* (`{mdl}` / `{prov}`)\n{summary}\n\n📄 `docs/RELAY_HANDOFF.md` (`PENDING_REVIEW`)"
        return f"❌ *Échec relais* : `{res.get('error', 'erreur inconnue')}`"

    if cmd == "orchestrate":
        slack_api(
            "chat.postMessage",
            bot_token,
            {
                "channel": channel,
                "text": f"🚀 Orchestration Antigravity lancée (repli auto Gladys) : _{arg[:180]}_",
                **({"thread_ts": thread_ts} if thread_ts else {}),
            },
        )
        res = http_json(
            f"{gladys_url}/antigravity/orchestrate",
            method="POST",
            token=token,
            payload={"prompt": arg, "mode": "accept-edits", "timeout_s": 180, "auto_fallback": True},
            timeout_s=320.0,
        )
        if res.get("ok"):
            engine = res.get("engine") or "antigravity"
            fb = " (repli local déclenché)" if res.get("fallback_used") else ""
            if res.get("fallback_used") and isinstance(res.get("relay"), dict):
                summary = str(res["relay"].get("summary") or "").strip()[:1400]
            else:
                out = (res.get("result") or {}).get("output")
                summary = json.dumps(out, ensure_ascii=False)[:1400] if isinstance(out, dict) else str(out or "Terminé")[:1400]
            return f"✅ *Orchestration terminée* (`{engine}`{fb})\n{summary}"
        return f"❌ *Échec orchestration* : `{res.get('error', 'erreur inconnue')}`"

    if cmd == "ask":
        res = http_json(
            f"{gladys_url}/ask",
            method="POST",
            payload={
                "prompt": arg,
                "conversation_id": f"slack_dm_{user_id}",
                "agent": "auto",
                "profile": "compagnon_lab",
            },
            timeout_s=120.0,
        )
        return format_ask_reply(res)

    return _help_text()


def _load_state(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"channels": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("channels"), dict):
            return data
    except Exception:
        pass
    return {"channels": {}}


def _save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def resolve_dm_channel(cfg: dict[str, Any]) -> str:
    dm = cfg.get("dm_channel") or ""
    if dm:
        return dm
    allow = cfg.get("allowlist") or []
    if not allow or not cfg.get("bot_token"):
        return ""
    res = slack_api("conversations.open", cfg["bot_token"], {"users": allow[0]})
    if res.get("ok") and isinstance(res.get("channel"), dict):
        return str(res["channel"].get("id") or "")
    return ""


def poll_antigravity_relays(
    cfg: dict[str, Any],
    state: dict[str, Any],
    *,
    now_ts: float | None = None,
) -> int:
    """Pousse en DM Slack les transitions d'état des relais Antigravity → Gladys (sans doublon)."""
    bot_token = cfg.get("bot_token") or ""
    gladys_url = (cfg.get("gladys_url") or "").rstrip("/")
    if not bot_token or not gladys_url:
        return 0

    now = time.time() if now_ts is None else float(now_ts)
    last_poll = float(state.get("last_relay_poll_ts") or 0.0)
    if (now - last_poll) < 15.0:
        return 0
    state["last_relay_poll_ts"] = now

    dm_ch = resolve_dm_channel(cfg)
    if not dm_ch:
        return 0

    status_res = http_json(f"{gladys_url}/antigravity/status", timeout_s=5.0)
    if not isinstance(status_res, dict) or not status_res.get("ok"):
        return 0

    recent_relays = status_res.get("recent_relays") or []
    if not isinstance(recent_relays, list):
        return 0

    # Bootstrap silencieux : si seen_relay_states est absent, mémoriser l'existant sans spam
    if "seen_relay_states" not in state or not isinstance(state.get("seen_relay_states"), dict):
        state["seen_relay_states"] = {
            str(r.get("relay_id")): str(r.get("status") or "")
            for r in recent_relays
            if isinstance(r, dict) and r.get("relay_id")
        }
        return 0

    seen_states: dict[str, str] = state["seen_relay_states"]
    sent = 0
    for rel in recent_relays:
        if not isinstance(rel, dict):
            continue
        rid = str(rel.get("relay_id") or "").strip()
        st = str(rel.get("status") or "").strip().lower()
        if not rid or st not in ("running", "done", "error"):
            continue
        if seen_states.get(rid) == st:
            continue

        task_txt = str(rel.get("task") or "").strip()[:240]
        model_txt = str(rel.get("model") or "local").strip()
        interactive_url = str(rel.get("interactive_url") or "").strip()
        summary_txt = str(rel.get("summary") or rel.get("error") or "").strip()[:500]

        if st == "running":
            lines = [
                "⚡ *Quota Antigravity saturé — Gladys prend le relais*",
                f"Objectif : {task_txt or 'Tâche en cours'}",
            ]
            if interactive_url:
                lines.append(f"Fil Compagnon : {interactive_url}")
            lines.append("Tu peux aussi me répondre directement ici en DM pour continuer sur le repo `.143`.")
        else:
            icon = "✅" if st == "done" else "❌"
            lines = [
                f"{icon} *Relais local Gladys `{st}`* (`{model_txt}`)",
            ]
            if summary_txt:
                lines.append(summary_txt)
            if interactive_url:
                lines.append(f"Fil Compagnon : {interactive_url}")
            lines.append("Commandes : `agy handoff` · `agy ack`")

        post_res = slack_api(
            "chat.postMessage",
            bot_token,
            {"channel": dm_ch, "text": "\n".join(lines)},
        )
        if post_res.get("ok", True):
            seen_states[rid] = st
            sent += 1

    if len(seen_states) > 50:
        kept_keys = list(seen_states.keys())[-50:]
        state["seen_relay_states"] = {k: seen_states[k] for k in kept_keys}

    return sent


def process_once(
    cfg: dict[str, Any],
    *,
    executor: concurrent.futures.ThreadPoolExecutor | None = None,
    repo_root: Path = REPO_ROOT,
) -> dict[str, Any]:
    bot_token = cfg.get("bot_token") or ""
    allowlist = set(cfg.get("allowlist") or [])
    if not bot_token or not allowlist:
        return {"ok": False, "error": "LBG_SLACK_BOT_TOKEN ou LBG_SLACK_ALLOWLIST manquant"}

    channels: list[tuple[str, bool]] = []
    dm_ch = resolve_dm_channel(cfg)
    if dm_ch:
        cfg["dm_channel"] = dm_ch
        channels.append((dm_ch, True))
    ops_ch = cfg.get("channel_ops") or ""
    if ops_ch and ops_ch != dm_ch:
        channels.append((ops_ch, False))

    if not channels:
        return {"ok": False, "error": "Aucun canal Slack configuré"}

    state_path = Path(cfg["state_path"])
    state = _load_state(state_path)
    ch_state = state["channels"]
    handled = 0
    bootstrapped: list[str] = []

    for ch_id, is_dm in channels:
        entry = ch_state.get(ch_id)
        if not isinstance(entry, dict) or not entry.get("oldest_ts"):
            # Bootstrap propre : mémoriser le ts le plus récent sans rejouer l'historique
            hist = slack_api("conversations.history", bot_token, {"channel": ch_id, "limit": 1})
            msgs = hist.get("messages") if hist.get("ok") else []
            latest_ts = str(msgs[0].get("ts")) if msgs and isinstance(msgs[0], dict) and msgs[0].get("ts") else f"{time.time():.6f}"
            ch_state[ch_id] = {"oldest_ts": latest_ts, "seen_ts": [latest_ts]}
            bootstrapped.append(ch_id)
            continue

        oldest_ts = str(entry.get("oldest_ts") or "")
        seen = set(entry.get("seen_ts") or [])
        hist = slack_api(
            "conversations.history",
            bot_token,
            {"channel": ch_id, "oldest": oldest_ts, "limit": 25},
        )
        if not hist.get("ok"):
            continue
        msgs = [m for m in (hist.get("messages") or []) if isinstance(m, dict)]
        newest = oldest_ts

        for msg in reversed(msgs):
            ts = str(msg.get("ts") or "")
            if not ts or ts in seen:
                continue
            seen.add(ts)
            if not newest or float(ts) > float(newest):
                newest = ts

            if msg.get("bot_id") or msg.get("subtype"):
                continue
            user = str(msg.get("user") or "").strip()
            if user not in allowlist:
                continue

            parsed = parse_slack_command(str(msg.get("text") or ""), is_dm=is_dm)
            if parsed is None:
                continue

            handled += 1
            slack_api("reactions.add", bot_token, {"channel": ch_id, "timestamp": ts, "name": "eyes"})
            reply_thread = None if is_dm else ts

            def _run_and_reply(
                p: dict[str, str] = parsed,
                u: str = user,
                c: str = ch_id,
                rt: str | None = reply_thread,
            ) -> None:
                reply_text = execute_parsed_command(
                    p,
                    cfg=cfg,
                    user_id=u,
                    channel=c,
                    thread_ts=rt,
                    repo_root=repo_root,
                )
                slack_api(
                    "chat.postMessage",
                    bot_token,
                    {
                        "channel": c,
                        "text": reply_text,
                        **({"thread_ts": rt} if rt else {}),
                    },
                )

            if executor is not None:
                executor.submit(_run_and_reply)
            else:
                _run_and_reply()

        ch_state[ch_id] = {
            "oldest_ts": newest,
            "seen_ts": sorted(seen)[-200:],
        }

    relay_notifs = poll_antigravity_relays(cfg, state)
    _save_state(state_path, state)
    return {"ok": True, "handled": handled, "bootstrapped": bootstrapped, "relay_notifs": relay_notifs}


def greet_dm(cfg: dict[str, Any]) -> dict[str, Any]:
    dm_ch = resolve_dm_channel(cfg)
    if not dm_ch:
        return {"ok": False, "error": "Impossible de résoudre le canal DM Slack."}
    msg = (
        "👋 *Lia / Gladys est connectée en DM !*\n"
        "Tu peux maintenant me parler directement ici ou piloter Antigravity à distance :\n"
        "• `agy status` — état Antigravity + GPU `.10` / `.110` / `.111`\n"
        "• `agy relay <tâche>` — relais local immédiat\n"
        "• `agy run <tâche>` — lancer Antigravity avec repli auto Gladys\n"
        "• `agy handoff` / `agy ack` — lire ou acquitter `docs/RELAY_HANDOFF.md`\n"
        "• Ou écris-moi n'importe quoi en langage naturel."
    )
    res = slack_api("chat.postMessage", cfg["bot_token"], {"channel": dm_ch, "text": msg})
    return {"ok": bool(res.get("ok")), "dm_channel": dm_ch, "ts": res.get("ts"), "error": res.get("error")}


def main() -> int:
    parser = argparse.ArgumentParser(description="Daemon collaborateur Slack Lia / Gladys")
    parser.add_argument("--once", action="store_true", help="Exécute une passe de polling et quitte")
    parser.add_argument("--greet-dm", action="store_true", help="Envoie un message d'accueil dans le DM et quitte")
    args = parser.parse_args()

    cfg = load_config()
    if args.greet_dm:
        out = greet_dm(cfg)
        print(json.dumps(out, ensure_ascii=False))
        return 0 if out.get("ok") else 1

    if args.once:
        out = process_once(cfg, executor=None)
        print(json.dumps(out, ensure_ascii=False))
        return 0 if out.get("ok") else 1

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        while True:
            try:
                out = process_once(cfg, executor=pool)
                if not out.get("ok"):
                    print(json.dumps(out, ensure_ascii=False), file=sys.stderr, flush=True)
            except Exception as exc:
                print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}), file=sys.stderr, flush=True)
            time.sleep(cfg["poll_s"])


if __name__ == "__main__":
    raise SystemExit(main())
