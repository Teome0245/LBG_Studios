"""Spool Webhooks / Événements 0-LLM pour Gladys (inspiré Harness Maxxing).

Reçoit des webhooks LAN/externes (ComfyUI, prime-hub, Proxmox, changedetection.io…),
filtre et classe de façon 100 % déterministe (zéro appel LLM), applique une garde
anti-boucle (`MAX_HOPS`), masque les secrets, persiste dans un spool JSONL borné
et ne notifie Slack que sur les événements pertinents.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import tempfile
import threading
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_HOPS = 3
MAX_SPOOL_EVENTS = 500
_SOURCE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
_SPOOL_LOCK = threading.Lock()

_FALLBACK_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED]"),
    (re.compile(r"\bhf_[A-Za-z0-9]{16,}\b"), "[REDACTED]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[REDACTED]"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{12,}\b"), "[REDACTED]"),
    (re.compile(r"(?i)\b((?:Authorization\s*:\s*)?Bearer\s+)([A-Za-z0-9._\-+/=]{12,})"), r"\1[REDACTED]"),
    (
        re.compile(
            r"(?i)((?:api[_-]?key|secret|token|password|passwd)[\"']?\s*[:=]\s*[\"']?)([A-Za-z0-9_\-./+=]{12,})"
        ),
        r"\1[REDACTED]",
    ),
)

_CRITICAL_STATUSES = frozenset({"error", "failed", "fail", "down", "oom", "crash", "critical", "fatal"})
_WARNING_STATUSES = frozenset({"warn", "warning", "degraded", "retry", "slow", "timeout"})
_NOTIFY_EVENTS = frozenset({"batch_done", "render_done", "deploy_ok", "job_done", "change_detected", "monitor_up"})


def _redact_text(text: str) -> str:
    try:
        from src.services.gladys_agent_loop import redact_secrets  # type: ignore
    except ImportError:
        try:
            from gladys_agent_loop import redact_secrets  # type: ignore
        except ImportError:
            redact_secrets = None  # type: ignore[assignment]

    if callable(redact_secrets):
        return redact_secrets(text)
    out = str(text or "")
    for pat, repl in _FALLBACK_SECRET_PATTERNS:
        out = pat.sub(repl, out)
    return out


def is_valid_source(source: str) -> bool:
    """Valide le nom de source webhook (anti path-traversal et caractères spéciaux)."""
    return bool(_SOURCE_RE.fullmatch((source or "").strip()))


def verify_webhook_token(
    provided_token: str | None,
    *,
    client_host: str | None = None,
) -> bool:
    """Vérifie le token webhook contre LBG_WEBHOOK_TOKEN ou via antigravity_bridge."""
    expected = (os.getenv("LBG_WEBHOOK_TOKEN") or "").strip()
    if expected:
        provided = (provided_token or "").strip()
        return bool(provided) and hmac.compare_digest(provided, expected)

    try:
        from src.services import antigravity_bridge as ab  # type: ignore
    except ImportError:
        import antigravity_bridge as ab  # type: ignore

    return ab.verify_bridge_token(provided_token, client_host=client_host)


def _resolve_spool_path(spool_path: Path | None = None) -> Path:
    if spool_path is not None:
        return Path(spool_path)
    env_path = (os.getenv("LBG_WEBHOOK_SPOOL_PATH") or "").strip()
    if env_path:
        return Path(env_path)
    return Path(__file__).resolve().parent / "data" / "webhook_spool.jsonl"


def classify_webhook_event(source: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Classe un événement webhook de façon 100 % déterministe (0 appel LLM)."""
    data = payload if isinstance(payload, dict) else {}
    status = str(data.get("status") or "").strip().lower()
    event = str(data.get("event") or data.get("type") or "").strip().lower()
    raw_sev = str(data.get("severity") or data.get("level") or "").strip().lower()
    msg = str(
        data.get("message")
        or data.get("title")
        or data.get("detail")
        or data.get("url")
        or ""
    ).strip()

    if source in ("uptime_kuma", "uptime-kuma") or (
        isinstance(data.get("heartbeat"), dict) and isinstance(data.get("monitor"), dict)
    ):
        hb = data.get("heartbeat") if isinstance(data.get("heartbeat"), dict) else {}
        mon = data.get("monitor") if isinstance(data.get("monitor"), dict) else {}
        hb_status = hb.get("status")
        if hb_status == 0 or str(hb_status).strip() == "0":
            status = "down"
            raw_sev = "critical"
            event = "monitor_down"
        elif hb_status == 1 or str(hb_status).strip() == "1":
            status = "up"
            raw_sev = "info"
            event = "monitor_up"
        elif not event:
            event = "monitor_event"
        mon_name = str(mon.get("name") or "").strip()
        hb_msg = str(hb.get("msg") or data.get("msg") or "").strip()
        mon_url = str(mon.get("url") or "").strip()
        uk_parts = [p for p in (mon_name, hb_msg, mon_url) if p]
        if uk_parts:
            msg = " · ".join(uk_parts)
    elif source == "karakeep" or "bookmarkId" in data or "jobId" in data:
        op = str(data.get("operation") or data.get("type") or "bookmark").strip().lower()
        event = op or "bookmark"
        if not status:
            status = "ok"
        if not raw_sev:
            raw_sev = "info"
        title = str(data.get("title") or "").strip()
        url = str(data.get("url") or "").strip()
        raw_tags = data.get("tags")
        if isinstance(raw_tags, list):
            tags_str = ", ".join(str(t).strip() for t in raw_tags if str(t).strip())
        else:
            tags_str = str(raw_tags or "").strip()
        label = title or url or str(data.get("bookmarkId") or data.get("jobId") or "").strip()
        if label and tags_str:
            msg = f"{label} (tags: {tags_str})"
        elif label:
            msg = label
    elif source in ("o4_humanoid", "o4-humanoid"):
        if event == "fall_detected" or status == "fallen":
            status = "fallen"
            raw_sev = "critical"
            if not event:
                event = "fall_detected"
        elif event == "torque_saturation":
            if not status:
                status = "warning"
            raw_sev = "warning"
        elif event in ("walk_done", "pose_applied", "training_done"):
            if not status:
                status = "ok"
            if not raw_sev:
                raw_sev = "info"

    if raw_sev in ("critical", "crit", "fatal", "error") or status in _CRITICAL_STATUSES:
        severity = "critical"
    elif raw_sev in ("warning", "warn") or status in _WARNING_STATUSES:
        severity = "warning"
    else:
        severity = "info"

    no_wake = data.get("no_wake") is True
    if severity == "critical" or status in ("error", "failed", "down", "oom", "crash"):
        action = "notify_slack" if no_wake else "wake_gladys"
    elif (
        severity == "warning"
        or source == "changedetection"
        or data.get("notify") is True
        or event in _NOTIFY_EVENTS
    ):
        action = "notify_slack"
    else:
        action = "log_only"

    parts = [f"[{source}]"]
    if event:
        parts.append(event)
    if status:
        parts.append(f"status={status}")
    if msg:
        parts.append(msg[:220])
    elif not event and not status:
        parts.append("événement reçu")

    summary = _redact_text(" · ".join(parts))[:320]
    return {
        "severity": severity,
        "action": action,
        "summary": summary,
        "event": event or None,
        "status": status or None,
    }


def _send_slack_notification_if_configured(record: dict[str, Any], *, dry_run: bool = False) -> bool:
    if dry_run or record.get("action") not in ("notify_slack", "wake_gladys"):
        return False
    webhook_url = (os.getenv("LBG_SLACK_WEBHOOK_URL") or "").strip()
    if not webhook_url:
        return False

    icon = "🚨" if record.get("action") == "wake_gladys" else "🔔"
    body = json.dumps(
        {
            "text": f"{icon} *Webhook {record.get('source')}* ({record.get('severity')}): {record.get('summary')}"
        },
        ensure_ascii=False,
    ).encode("utf-8")
    try:
        req = urllib.request.Request(
            webhook_url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except Exception:
        return False


def _append_and_rotate_spool(record: dict[str, Any], path: Path) -> int:
    """Ajoute une ligne JSONL et applique une rotation atomique au-delà de MAX_SPOOL_EVENTS."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False)
    with _SPOOL_LOCK:
        lines: list[str] = []
        if path.is_file():
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                lines = [ln.rstrip("\r\n") for ln in fh if ln.strip()]
        lines.append(line)
        if len(lines) > MAX_SPOOL_EVENTS:
            lines = lines[-MAX_SPOOL_EVENTS:]
            fd, tmp_name = tempfile.mkstemp(prefix=".webhook_spool_", suffix=".tmp", dir=str(path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as tmp_fh:
                    tmp_fh.write("\n".join(lines) + "\n")
                os.replace(tmp_name, path)
            except Exception:
                Path(tmp_name).unlink(missing_ok=True)
                raise
        else:
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        return len(lines)


def ingest_webhook(
    source: str,
    payload: dict[str, Any],
    *,
    hops: int = 0,
    dry_run: bool = False,
    spool_path: Path | None = None,
) -> dict[str, Any]:
    """Valide, classe (0-LLM), persiste dans le spool JSONL et notifie Slack si pertinent."""
    clean_source = (source or "").strip()
    if not is_valid_source(clean_source):
        return {
            "ok": False,
            "rejected": True,
            "reason": "invalid_source",
            "source": clean_source,
        }

    safe_hops = max(0, int(hops))
    if safe_hops >= MAX_HOPS:
        return {
            "ok": False,
            "rejected": True,
            "reason": "max_hops_exceeded",
            "hops": safe_hops,
            "max_hops": MAX_HOPS,
            "source": clean_source,
        }

    data = payload if isinstance(payload, dict) else {}
    classified = classify_webhook_event(clean_source, data)
    raw_preview = _redact_text(json.dumps(data, ensure_ascii=False))
    if len(raw_preview) > 1200:
        raw_preview = raw_preview[:1185] + "...[tronqué]"

    record: dict[str, Any] = {
        "id": uuid.uuid4().hex[:12],
        "ts": datetime.now(timezone.utc).isoformat(),
        "ts_epoch": round(time.time(), 3),
        "source": clean_source,
        "hops": safe_hops,
        "next_hops": safe_hops + 1,
        "severity": classified["severity"],
        "action": classified["action"],
        "summary": classified["summary"],
        "payload_preview": raw_preview,
    }

    target_path = _resolve_spool_path(spool_path)
    spool_count = _append_and_rotate_spool(record, target_path)
    notified_slack = _send_slack_notification_if_configured(record, dry_run=dry_run)
    record["notified_slack"] = notified_slack

    return {
        "ok": True,
        "dry_run": dry_run,
        "spool_count": spool_count,
        "notified_slack": notified_slack,
        **record,
    }


def _read_spool_records(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    with _SPOOL_LOCK:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                s = ln.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                    if isinstance(obj, dict):
                        records.append(obj)
                except Exception:
                    continue
    return records


def list_recent_events(
    *,
    limit: int = 30,
    source: str | None = None,
    spool_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Retourne les événements les plus récents du spool (du plus récent au plus ancien)."""
    path = _resolve_spool_path(spool_path)
    records = _read_spool_records(path)
    src_filter = (source or "").strip()
    if src_filter:
        records = [r for r in records if r.get("source") == src_filter]
    cap = max(1, min(int(limit), MAX_SPOOL_EVENTS))
    return list(reversed(records[-cap:]))


def get_spool_stats(*, spool_path: Path | None = None) -> dict[str, Any]:
    """Retourne les compteurs synthétiques du spool webhooks."""
    path = _resolve_spool_path(spool_path)
    records = _read_spool_records(path)
    by_action: dict[str, int] = {}
    by_source: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for rec in records:
        act = str(rec.get("action") or "unknown")
        src = str(rec.get("source") or "unknown")
        sev = str(rec.get("severity") or "info")
        by_action[act] = by_action.get(act, 0) + 1
        by_source[src] = by_source.get(src, 0) + 1
        by_severity[sev] = by_severity.get(sev, 0) + 1
    return {
        "total": len(records),
        "max_events": MAX_SPOOL_EVENTS,
        "spool_path": str(path),
        "by_action": by_action,
        "by_source": by_source,
        "by_severity": by_severity,
    }
