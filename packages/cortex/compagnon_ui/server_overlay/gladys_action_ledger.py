"""Gladys Action Ledger — Niveau 5 Vibeworker : liste de suivi persistante anti-doublons.

Stockage JSON atomique (hors dépôt Git par défaut : `~/.config/lbg/gladys_action_ledger.json`,
configurable via `LBG_GLADYS_LEDGER_PATH`) protégé par `fcntl.flock` + écriture `.tmp` + `os.replace`.

Empêche les relances multiples / boucles autonomes sur une même action identifiée par `dedup_key`.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

_KEY_SANITIZE_RE = re.compile(r"[^a-z0-9._:/-]+")
VALID_STATUSES = {"todo", "in_progress", "done", "failed", "skipped", "blocked"}


def default_ledger_path() -> Path:
    env_path = (os.getenv("LBG_GLADYS_LEDGER_PATH") or "").strip()
    if env_path:
        return Path(env_path).expanduser().resolve()
    return (Path.home() / ".config" / "lbg" / "gladys_action_ledger.json").resolve()


def normalize_dedup_key(raw: str) -> str:
    cleaned = _KEY_SANITIZE_RE.sub("_", (raw or "").strip().lower()).strip("_")
    return cleaned[:128]


def _iso_utc(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time(), tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


class ActionLedger:
    """Registre persistant atomique des actions exécutées / planifiées par Gladys."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path).expanduser().resolve() if path is not None else default_ledger_path()
        self.lock_path = self.path.with_suffix(self.path.suffix + ".lock")

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.lock_path, "a+", encoding="utf-8") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

    def _read_unlocked(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"version": 1, "entries": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("entries"), dict):
                return data
        except (OSError, json.JSONDecodeError, ValueError):
            pass
        return {"version": 1, "entries": {}}

    def _write_unlocked(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp_path, self.path)

    def status(self) -> dict[str, Any]:
        with self._locked():
            data = self._read_unlocked()
        entries = list(data["entries"].values())
        counts = {s: 0 for s in sorted(VALID_STATUSES)}
        for e in entries:
            st = str(e.get("status") or "todo")
            counts[st] = counts.get(st, 0) + 1
        recent = sorted(entries, key=lambda e: float(e.get("updated_ts") or 0.0), reverse=True)[:10]
        return {
            "ok": True,
            "path": str(self.path),
            "total": len(entries),
            "counts": counts,
            "recent": recent,
        }

    def list_entries(
        self,
        *,
        status: str = "",
        category: str = "",
        limit: int = 30,
    ) -> dict[str, Any]:
        st_filter = (status or "").strip().lower()
        cat_filter = (category or "").strip().lower()
        cap = max(1, min(200, int(limit)))
        with self._locked():
            data = self._read_unlocked()
        items = list(data["entries"].values())
        if st_filter:
            items = [e for e in items if str(e.get("status") or "").lower() == st_filter]
        if cat_filter:
            items = [e for e in items if str(e.get("category") or "").lower() == cat_filter]
        items.sort(key=lambda e: float(e.get("updated_ts") or 0.0), reverse=True)
        return {
            "ok": True,
            "count": len(items[:cap]),
            "total_matched": len(items),
            "entries": items[:cap],
        }

    def claim(
        self,
        *,
        dedup_key: str,
        title: str = "",
        category: str = "general",
        owner: str = "gladys",
        max_runs: int = 1,
        cooldown_s: float = 0.0,
        stale_in_progress_s: float = 1800.0,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        key = normalize_dedup_key(dedup_key)
        if not key:
            return {"ok": False, "allowed": False, "error": "dedup_key obligatoire."}
        ts = float(now_ts) if now_ts is not None else time.time()
        cap_runs = max(1, int(max_runs))
        cool = max(0.0, float(cooldown_s))
        stale_s = max(1.0, float(stale_in_progress_s))

        with self._locked():
            data = self._read_unlocked()
            entries: dict[str, Any] = data["entries"]
            existing = entries.get(key)

            if isinstance(existing, dict):
                st = str(existing.get("status") or "todo")
                runs = int(existing.get("runs") or 0)
                last_claimed_ts = float(existing.get("last_claimed_ts") or 0.0)
                last_done_ts = float(existing.get("last_completed_ts") or 0.0)

                if st == "in_progress" and (ts - last_claimed_ts) < stale_s:
                    return {
                        "ok": True,
                        "allowed": False,
                        "reason": "in_progress",
                        "entry": existing,
                    }
                if st == "done":
                    if runs >= cap_runs:
                        return {
                            "ok": True,
                            "allowed": False,
                            "reason": "max_runs_reached" if cap_runs > 1 else "already_done",
                            "entry": existing,
                        }
                    if cool > 0 and last_done_ts > 0 and (ts - last_done_ts) < cool:
                        return {
                            "ok": True,
                            "allowed": False,
                            "reason": "cooldown_active",
                            "retry_after_s": round(cool - (ts - last_done_ts), 1),
                            "entry": existing,
                        }
                if st == "skipped":
                    return {
                        "ok": True,
                        "allowed": False,
                        "reason": "skipped",
                        "entry": existing,
                    }
                if st == "blocked":
                    return {
                        "ok": True,
                        "allowed": False,
                        "reason": "blocked",
                        "entry": existing,
                    }

                entry = {
                    **existing,
                    "title": title or existing.get("title") or key,
                    "category": (category or existing.get("category") or "general").strip().lower(),
                    "owner": owner or existing.get("owner") or "gladys",
                    "status": "in_progress",
                    "max_runs": cap_runs,
                    "cooldown_s": cool,
                    "last_claimed_ts": ts,
                    "last_claimed_at": _iso_utc(ts),
                    "updated_ts": ts,
                    "updated_at": _iso_utc(ts),
                }
            else:
                entry = {
                    "dedup_key": key,
                    "title": title or key,
                    "category": (category or "general").strip().lower(),
                    "owner": owner or "gladys",
                    "status": "in_progress",
                    "runs": 0,
                    "failures": 0,
                    "max_runs": cap_runs,
                    "cooldown_s": cool,
                    "created_ts": ts,
                    "created_at": _iso_utc(ts),
                    "last_claimed_ts": ts,
                    "last_claimed_at": _iso_utc(ts),
                    "last_completed_ts": 0.0,
                    "last_completed_at": None,
                    "updated_ts": ts,
                    "updated_at": _iso_utc(ts),
                    "result_summary": "",
                    "error_summary": "",
                    "reviewed_by": None,
                }

            entries[key] = entry
            self._write_unlocked(data)
            return {"ok": True, "allowed": True, "reason": "claimed", "entry": entry}

    def complete(
        self,
        *,
        dedup_key: str,
        result_summary: str = "",
        reviewed_by: str = "",
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        key = normalize_dedup_key(dedup_key)
        if not key:
            return {"ok": False, "error": "dedup_key obligatoire."}
        ts = float(now_ts) if now_ts is not None else time.time()
        with self._locked():
            data = self._read_unlocked()
            entries = data["entries"]
            base = entries.get(key) or {
                "dedup_key": key,
                "title": key,
                "category": "general",
                "owner": "gladys",
                "runs": 0,
                "failures": 0,
                "created_ts": ts,
                "created_at": _iso_utc(ts),
            }
            entry = {
                **base,
                "status": "done",
                "runs": int(base.get("runs") or 0) + 1,
                "result_summary": str(result_summary or "")[:600],
                "error_summary": "",
                "reviewed_by": (reviewed_by or base.get("reviewed_by") or None),
                "last_completed_ts": ts,
                "last_completed_at": _iso_utc(ts),
                "updated_ts": ts,
                "updated_at": _iso_utc(ts),
            }
            entries[key] = entry
            self._write_unlocked(data)
            return {"ok": True, "entry": entry}

    def fail(
        self,
        *,
        dedup_key: str,
        error_summary: str = "",
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        key = normalize_dedup_key(dedup_key)
        if not key:
            return {"ok": False, "error": "dedup_key obligatoire."}
        ts = float(now_ts) if now_ts is not None else time.time()
        with self._locked():
            data = self._read_unlocked()
            entries = data["entries"]
            base = entries.get(key) or {
                "dedup_key": key,
                "title": key,
                "category": "general",
                "owner": "gladys",
                "runs": 0,
                "failures": 0,
                "created_ts": ts,
                "created_at": _iso_utc(ts),
            }
            entry = {
                **base,
                "status": "failed",
                "failures": int(base.get("failures") or 0) + 1,
                "error_summary": str(error_summary or "")[:600],
                "updated_ts": ts,
                "updated_at": _iso_utc(ts),
            }
            entries[key] = entry
            self._write_unlocked(data)
            return {"ok": True, "entry": entry}

    def skip(
        self,
        *,
        dedup_key: str,
        reason: str = "",
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        key = normalize_dedup_key(dedup_key)
        if not key:
            return {"ok": False, "error": "dedup_key obligatoire."}
        ts = float(now_ts) if now_ts is not None else time.time()
        with self._locked():
            data = self._read_unlocked()
            entries = data["entries"]
            base = entries.get(key) or {
                "dedup_key": key,
                "title": key,
                "category": "general",
                "owner": "gladys",
                "runs": 0,
                "failures": 0,
                "created_ts": ts,
                "created_at": _iso_utc(ts),
            }
            entry = {
                **base,
                "status": "skipped",
                "result_summary": str(reason or "")[:400],
                "updated_ts": ts,
                "updated_at": _iso_utc(ts),
            }
            entries[key] = entry
            self._write_unlocked(data)
            return {"ok": True, "entry": entry}

    def reset(
        self,
        *,
        dedup_key: str,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        key = normalize_dedup_key(dedup_key)
        if not key:
            return {"ok": False, "error": "dedup_key obligatoire."}
        ts = float(now_ts) if now_ts is not None else time.time()
        with self._locked():
            data = self._read_unlocked()
            entries = data["entries"]
            if key not in entries:
                return {"ok": False, "error": f"Entrée introuvable : {key}"}
            entry = {
                **entries[key],
                "status": "todo",
                "runs": 0,
                "last_claimed_ts": 0.0,
                "last_completed_ts": 0.0,
                "error_summary": "",
                "updated_ts": ts,
                "updated_at": _iso_utc(ts),
            }
            entries[key] = entry
            self._write_unlocked(data)
            return {"ok": True, "entry": entry}


def manage_action_ledger(
    action: str = "status",
    *,
    dedup_key: str = "",
    title: str = "",
    category: str = "general",
    owner: str = "gladys",
    status: str = "",
    result_summary: str = "",
    error_summary: str = "",
    reason: str = "",
    reviewed_by: str = "",
    max_runs: int = 1,
    cooldown_s: float = 0.0,
    stale_in_progress_s: float = 1800.0,
    limit: int = 30,
    ledger_path: Path | str | None = None,
) -> dict[str, Any]:
    """Point d'entrée unique utilisé par l'outil Gladys `action_ledger`."""
    ledger = ActionLedger(path=ledger_path)
    act = (action or "status").strip().lower()
    if act == "status":
        return ledger.status()
    if act == "list":
        return ledger.list_entries(status=status, category=category, limit=limit)
    if act == "claim":
        return ledger.claim(
            dedup_key=dedup_key,
            title=title,
            category=category,
            owner=owner,
            max_runs=max_runs,
            cooldown_s=cooldown_s,
            stale_in_progress_s=stale_in_progress_s,
        )
    if act == "complete":
        return ledger.complete(dedup_key=dedup_key, result_summary=result_summary, reviewed_by=reviewed_by)
    if act == "fail":
        return ledger.fail(dedup_key=dedup_key, error_summary=error_summary)
    if act == "skip":
        return ledger.skip(dedup_key=dedup_key, reason=reason)
    if act == "reset":
        return ledger.reset(dedup_key=dedup_key)
    return {
        "ok": False,
        "error": f"Action invalide '{action}' (attendu: status|list|claim|complete|fail|skip|reset).",
    }
