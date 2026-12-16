#!/usr/bin/env python3
"""Émetteur webhook 0-LLM best-effort vers le spool Gladys (.100:5174/api/webhooks/<source>).

Utilisé par les scripts de fond (audit nocturne, queue Claude, batchs ComfyUI/V2V)
sans jamais lever d'exception ni bloquer le producteur si le serveur est indisponible.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_GLADYS_API_URL = "http://192.168.0.100:5174/api"


def _load_webhook_config() -> tuple[str, str]:
    """Lit URL et token depuis l'env puis ~/.config/lbg/gladys_dev_worker.env."""
    gladys_url = (os.getenv("LBG_GLADYS_URL") or "").strip().rstrip("/")
    token = (os.getenv("LBG_WEBHOOK_TOKEN") or os.getenv("LBG_GLADYS_DEV_TOKEN") or "").strip()

    env_file = Path.home() / ".config" / "lbg" / "gladys_dev_worker.env"
    if (not token or not gladys_url) and env_file.is_file():
        try:
            for raw_line in env_file.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                key = k.strip()
                val = v.strip().strip('"').strip("'")
                if key == "LBG_WEBHOOK_TOKEN" and not token:
                    token = val
                elif key == "LBG_GLADYS_DEV_TOKEN" and not token:
                    token = val
                elif key == "LBG_GLADYS_URL" and not gladys_url:
                    gladys_url = val.rstrip("/")
        except OSError:
            pass

    if not gladys_url:
        gladys_url = DEFAULT_GLADYS_API_URL
    return gladys_url, token


def emit_webhook(
    source: str,
    payload: dict[str, Any],
    *,
    hops: int = 0,
    timeout_s: float = 2.5,
    base_url: str | None = None,
    token: str | None = None,
) -> dict[str, Any]:
    """Envoie un événement JSON vers /webhooks/{source} en best-effort (ne lève jamais)."""
    clean_source = (source or "").strip()
    if not clean_source:
        return {"ok": False, "error": "empty_source"}

    cfg_url, cfg_token = _load_webhook_config()
    eff_url = (base_url or cfg_url).rstrip("/")
    eff_token = cfg_token if token is None else str(token).strip()
    safe_hops = max(0, int(hops))

    target = f"{eff_url}/webhooks/{clean_source}"
    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Gladys-Hops": str(safe_hops),
    }
    if eff_token:
        headers["X-Gladys-Token"] = eff_token
        headers["X-Webhook-Token"] = eff_token

    body = json.dumps(payload if isinstance(payload, dict) else {}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(target, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw) if raw.strip() else {}
            except Exception:
                parsed = {"raw": raw[:200]}
            if isinstance(parsed, dict):
                parsed.setdefault("ok", 200 <= getattr(resp, "status", 200) < 300)
                return parsed
            return {"ok": True, "response": parsed}
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            detail = str(exc)
        return {"ok": False, "status_code": exc.code, "error": f"HTTP {exc.code}: {detail}"}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Émet un événement webhook 0-LLM vers Gladys.")
    parser.add_argument("source", help="Identifiant de source (ex: nocturnal_audit, claude_queue, comfyui)")
    parser.add_argument("--event", default="", help="Nom d'événement (ex: batch_done, job_done, deploy_ok)")
    parser.add_argument("--status", default="ok", help="Statut (ok, warning, error, failed...)")
    parser.add_argument("--severity", default="", help="Sévérité explicite (info, warning, critical)")
    parser.add_argument("--message", default="", help="Résumé court de l'événement")
    parser.add_argument("--hops", type=int, default=0, help="Compteur anti-boucle X-Gladys-Hops")
    parser.add_argument("--dry-run", action="store_true", help="N'envoie pas de notification Slack côté spool")
    parser.add_argument("--no-wake", action="store_true", help="Empêche le réveil Gladys même sur erreur")
    parser.add_argument("--url", default="", help="URL API Gladys custom (sinon env/défaut .100)")
    args = parser.parse_args()

    payload: dict[str, Any] = {"status": args.status}
    if args.event:
        payload["event"] = args.event
    if args.severity:
        payload["severity"] = args.severity
    if args.message:
        payload["message"] = args.message
    if args.dry_run:
        payload["dry_run"] = True
    if args.no_wake:
        payload["no_wake"] = True

    res = emit_webhook(
        args.source,
        payload,
        hops=args.hops,
        base_url=args.url or None,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
