"""Client REST Proxmox VE léger et allowlisté pour Gladys (list / create / rollback uniquement).

- Zéro dépendance externe (stdlib urllib).
- Zéro secret en dur : lit LBG_PROXMOX_API_URL, LBG_PROXMOX_TOKEN_ID, LBG_PROXMOX_TOKEN_SECRET.
- Aucune action destructive (delete / destroy / purge) n'est exposée.
"""

from __future__ import annotations

import json
import os
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

_ALLOWED_ACTIONS = frozenset({"list", "create", "rollback"})
_ALLOWED_KINDS = frozenset({"lxc", "qemu"})
_VMID_RE = re.compile(r"^\d{2,5}$")
_SNAPNAME_RE = re.compile(r"^[a-zA-Z0-9_-]{2,40}$")
_DEFAULT_ALLOWED_NODES = ("lbgr720", "proxmox", "nuc")


def _get_allowed_nodes() -> set[str]:
    raw = (os.getenv("LBG_PROXMOX_ALLOWED_NODES") or "").strip()
    if not raw:
        return set(_DEFAULT_ALLOWED_NODES)
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def _default_http_call(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    body: dict[str, Any] | None = None,
    verify_ssl: bool = False,
    timeout_s: float = 20.0,
) -> tuple[int, Any]:
    data_bytes: bytes | None = None
    req_headers = dict(headers)
    if body is not None:
        data_bytes = urllib.parse.urlencode(body).encode("utf-8")
        req_headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=method)
    ctx = None
    if url.lower().startswith("https://") and not verify_ssl:
        ctx = ssl._create_unverified_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout_s, context=ctx) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw) if raw.strip() else {}
            return int(resp.status), parsed
    except urllib.error.HTTPError as exc:
        err_raw = ""
        try:
            err_raw = exc.read().decode("utf-8", errors="replace")[:400]
        except Exception:
            pass
        return int(exc.code), {"error": err_raw or str(exc)}
    except Exception as exc:
        return 0, {"error": f"{type(exc).__name__}: {exc}"}


def proxmox_snapshot_request(
    action: str,
    node: str,
    vmid: str | int,
    *,
    kind: str = "lxc",
    snapname: str = "",
    description: str = "",
    dry_run: bool = False,
    timeout_s: float = 20.0,
    http_fn: Callable[..., tuple[int, Any]] | None = None,
) -> dict[str, Any]:
    """Valide et exécute une requête snapshot Proxmox VE (list, create, rollback)."""
    clean_action = (action or "").strip().lower()
    if clean_action not in _ALLOWED_ACTIONS:
        return {
            "ok": False,
            "error": "invalid_action",
            "detail": f"Action refusée ({clean_action}). Autorisées : {sorted(_ALLOWED_ACTIONS)}.",
        }

    clean_kind = (kind or "lxc").strip().lower()
    if clean_kind not in _ALLOWED_KINDS:
        return {
            "ok": False,
            "error": "invalid_kind",
            "detail": f"Type invalide ({clean_kind}). Autorisés : lxc, qemu.",
        }

    clean_node = (node or "").strip().lower()
    allowed_nodes = _get_allowed_nodes()
    if not clean_node or clean_node not in allowed_nodes:
        return {
            "ok": False,
            "error": "node_not_allowed",
            "detail": f"Nœud refusé ({clean_node}). Allowlist : {sorted(allowed_nodes)}.",
        }

    clean_vmid = str(vmid if vmid is not None else "").strip()
    if not _VMID_RE.fullmatch(clean_vmid):
        return {
            "ok": False,
            "error": "invalid_vmid",
            "detail": f"VMID invalide ({clean_vmid}). Attendu : 2 à 5 chiffres.",
        }

    clean_snap = (snapname or "").strip()
    if clean_action in ("create", "rollback"):
        if not _SNAPNAME_RE.fullmatch(clean_snap):
            return {
                "ok": False,
                "error": "invalid_snapname",
                "detail": "Nom de snapshot invalide (attendu : 2–40 caractères [a-zA-Z0-9_-]).",
            }

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "action": clean_action,
            "node": clean_node,
            "kind": clean_kind,
            "vmid": clean_vmid,
            "snapname": clean_snap,
        }

    api_url = (os.getenv("LBG_PROXMOX_API_URL") or "").strip().rstrip("/")
    token_id = (os.getenv("LBG_PROXMOX_TOKEN_ID") or "").strip()
    token_secret = (os.getenv("LBG_PROXMOX_TOKEN_SECRET") or "").strip()
    if not api_url or not token_id or not token_secret:
        return {
            "ok": False,
            "configured": False,
            "error": "proxmox_token_not_configured",
            "detail": "Variables manquantes : LBG_PROXMOX_API_URL, LBG_PROXMOX_TOKEN_ID, LBG_PROXMOX_TOKEN_SECRET.",
        }

    verify_ssl = (os.getenv("LBG_PROXMOX_VERIFY_SSL") or "0").strip().lower() in ("1", "true", "yes", "on")
    base_url = f"{api_url}/api2/json/nodes/{clean_node}/{clean_kind}/{clean_vmid}/snapshot"
    headers = {
        "Authorization": f"PVEAPIToken={token_id}={token_secret}",
        "Accept": "application/json",
    }

    if clean_action == "list":
        method = "GET"
        url = base_url
        body = None
    elif clean_action == "create":
        method = "POST"
        url = base_url
        body = {"snapname": clean_snap}
        if description.strip():
            body["description"] = description.strip()[:200]
    else:
        method = "POST"
        url = f"{base_url}/{clean_snap}/rollback"
        body = {}

    caller = http_fn or _default_http_call
    status_code, payload = caller(
        method,
        url,
        headers=headers,
        body=body,
        verify_ssl=verify_ssl,
        timeout_s=timeout_s,
    )
    if 200 <= status_code < 300:
        return {
            "ok": True,
            "action": clean_action,
            "node": clean_node,
            "kind": clean_kind,
            "vmid": clean_vmid,
            "snapname": clean_snap,
            "status_code": status_code,
            "data": payload.get("data") if isinstance(payload, dict) else payload,
        }
    return {
        "ok": False,
        "action": clean_action,
        "node": clean_node,
        "kind": clean_kind,
        "vmid": clean_vmid,
        "status_code": status_code,
        "error": "proxmox_api_error",
        "detail": payload.get("error") if isinstance(payload, dict) else str(payload)[:300],
    }


async def proxmox_snapshot(
    action: str,
    node: str,
    vmid: str | int,
    kind: str = "lxc",
    snapname: str = "",
    description: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Wrapper asynchrone pour l'outil Gladys `proxmox_snapshot`."""
    return proxmox_snapshot_request(
        action=action,
        node=node,
        vmid=vmid,
        kind=kind,
        snapname=snapname,
        description=description,
        dry_run=dry_run,
    )
