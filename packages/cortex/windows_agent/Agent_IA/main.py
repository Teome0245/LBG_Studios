from __future__ import annotations

import asyncio
import importlib
import inspect
import logging
import subprocess
import re
import json
import os
import secrets
import sys
import base64
import time
import uuid
import urllib.request
import urllib.error
from urllib.parse import urlencode, urlparse, quote_plus
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None  # type: ignore
from fastapi import FastAPI, HTTPException

import executor
from executor import resolve_program
from models import ActionRequest, InstallRequest
from pydantic import BaseModel, Field

from mail_imap_preview import run_mail_imap_preview

from face_parts_import_action import run_import_face_parts
from comfyui_lifecycle import probe_comfyui, run_comfyui_lifecycle
try:
    from llama_lifecycle import llama_status, start_strata, stop_strata, strata_status, switch_llama_model
except Exception:  # pragma: no cover - fallback si module absent
    llama_status = None  # type: ignore[assignment]
    switch_llama_model = None  # type: ignore[assignment]
    strata_status = None  # type: ignore[assignment]
    start_strata = None  # type: ignore[assignment]
    stop_strata = None  # type: ignore[assignment]
try:
    from pc_mode_lifecycle import apply_pc_mode, get_pc_mode_status
except Exception:  # pragma: no cover - fallback si module absent
    apply_pc_mode = None  # type: ignore[assignment]
    get_pc_mode_status = None  # type: ignore[assignment]
from document_access import (
    list_dir_safe,
    move_file_safe,
    read_document_safe,
    read_image_thumbnail_safe,
    write_document_safe,
)
import agent_desktop

# Safe loading of timezone to avoid crashes on Windows if tzdata is missing
_LOCAL_TZ = None
if ZoneInfo is not None:
    try:
        _LOCAL_TZ = ZoneInfo(os.environ.get("LBG_LOCAL_TIMEZONE", "Europe/Paris"))
    except Exception:
        pass

if _LOCAL_TZ is None:
    try:
        _LOCAL_TZ = datetime.now().astimezone().tzinfo or timezone.utc
    except Exception:
        _LOCAL_TZ = timezone.utc



def _local_now_iso() -> str:
    return datetime.now(_LOCAL_TZ).isoformat(timespec="seconds")


def _local_now_compact() -> str:
    return datetime.now(_LOCAL_TZ).strftime("%Y%m%dT%H%M%S")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("Agent_IA")

app = FastAPI(title="Windows Agent Managed (Auto-Learning)")


@app.on_event("startup")
async def _on_startup_watchdog():
    _start_session0_auto_watchdog()


# -----------------------------------------------------------------------------
# Desktop config hot-reload (sans relancer uvicorn)
# -----------------------------------------------------------------------------

_DESKTOP_CFG_CACHE: dict[str, object] = {"mtime": None, "vars": {}}


def _desktop_env_path() -> Path:
    raw = os.environ.get("LBG_DESKTOP_ENV_PATH", "").strip()
    if raw:
        return Path(raw)
    # défaut : à côté de ce script (ou cwd si lancé depuis C:\Agent_IA)
    return Path("desktop.env")


def _load_desktop_env_vars() -> dict[str, str]:
    """
    Charge un fichier `.env` minimal (KEY=VALUE), ignore lignes vides / commentaires `#`.
    Re-charge automatiquement si le fichier a changé (mtime).
    """
    p = _desktop_env_path()
    try:
        st = p.stat()
    except Exception:
        _DESKTOP_CFG_CACHE["mtime"] = None
        _DESKTOP_CFG_CACHE["vars"] = {}
        return {}

    mtime = getattr(st, "st_mtime", None)
    if mtime is not None and _DESKTOP_CFG_CACHE.get("mtime") == mtime:
        return _DESKTOP_CFG_CACHE.get("vars") or {}  # type: ignore[return-value]

    vars_out: dict[str, str] = {}
    try:
        raw = p.read_text(encoding="utf-8")
    except Exception:
        raw = ""
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if "=" not in s:
            continue
        k, v = s.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k:
            vars_out[k] = v

    _DESKTOP_CFG_CACHE["mtime"] = mtime
    _DESKTOP_CFG_CACHE["vars"] = vars_out
    return vars_out


def _get_desktop_cfg(key: str) -> str:
    """
    Priorité :
    1) variables d’environnement process (set dans .cmd)
    2) fichier `desktop.env` (hot-reload)
    """
    v = os.environ.get(key)
    if v is not None:
        return v
    return _load_desktop_env_vars().get(key, "")


def get_dynamic_actions():
    importlib.reload(executor)
    actions = {}
    for name, obj in inspect.getmembers(executor):
        if inspect.isfunction(obj) and obj.__module__ == executor.__name__:
            actions[name] = obj
    return actions


@app.get("/capabilities")
async def get_capabilities():
    actions = get_dynamic_actions()
    return {"capabilities": list(actions.keys())}


def _split_csv(raw: str) -> list[str]:
    return [x.strip() for x in raw.split(",") if x.strip()]


def _truthy(raw: str) -> bool:
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _desktop_dry_run(context: dict | None = None) -> bool:
    """
    Dry-run si :
    - `LBG_DESKTOP_DRY_RUN` est truthy (force global), OU
    - `context.desktop_dry_run` / `context.dry_run` est True (par requête, ex. Agir / Pilot).

    Important : `LBG_DESKTOP_DRY_RUN=0` ne doit PAS écraser un dry-run explicite du contexte
    (sinon propose→dry-run échoue avec « Approval token requis »).
    """
    env = _get_desktop_cfg("LBG_DESKTOP_DRY_RUN").strip()
    if env and _truthy(env):
        return True
    if isinstance(context, dict) and (
        context.get("desktop_dry_run") is True or context.get("dry_run") is True
    ):
        return True
    return False


def _desktop_requires_approval() -> bool:
    # Mode confirm LAB : toujours exiger une confirmation explicite (sentinelle).
    mode = (_get_desktop_cfg("LBG_DESKTOP_APPROVAL_MODE") or "").strip().lower()
    if mode in ("confirm", "soft", "lab"):
        return True
    if (_get_desktop_cfg("LBG_DESKTOP_SOFT_CONFIRM") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    ):
        return True
    return bool(_get_desktop_cfg("LBG_DESKTOP_APPROVAL_TOKEN").strip())


def _desktop_soft_confirm_enabled() -> bool:
    mode = (_get_desktop_cfg("LBG_DESKTOP_APPROVAL_MODE") or "").strip().lower()
    if mode in ("confirm", "soft", "lab"):
        return True
    return (_get_desktop_cfg("LBG_DESKTOP_SOFT_CONFIRM") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _desktop_approval_ok(context: dict | None = None) -> bool:
    """OK si jeton secret match, ou (LAB) sentinelle ``confirmed`` / flag desktop_confirm."""
    if not isinstance(context, dict):
        context = {}
    got = context.get("desktop_approval")
    if _desktop_soft_confirm_enabled():
        if context.get("desktop_confirm") is True:
            return True
        if isinstance(got, str) and got.strip().lower() in (
            "confirmed",
            "confirm",
            "yes",
            "1",
            "ok",
        ):
            return True
    token = _get_desktop_cfg("LBG_DESKTOP_APPROVAL_TOKEN").strip()
    if not token:
        # Pas de jeton configuré : en mode confirm la sentinelle suffit déjà ; sinon open
        return not _desktop_soft_confirm_enabled() or (
            isinstance(got, str)
            and got.strip().lower() in ("confirmed", "confirm", "yes", "1", "ok")
        )
    if isinstance(got, str) and got and secrets.compare_digest(got, token):
        return True
    return False


def _url_allowlist() -> list[str]:
    raw = _get_desktop_cfg("LBG_DESKTOP_URL_ALLOWLIST").strip()
    if not raw:
        return []
    return _split_csv(raw)


def _url_host_allowlist() -> list[str]:
    raw = _get_desktop_cfg("LBG_DESKTOP_URL_HOST_ALLOWLIST").strip()
    if not raw:
        return []
    return _split_csv(raw)


def _host_matches(needle: str, rule: str) -> bool:
    n = (needle or "").strip().lower().rstrip(".")
    r = (rule or "").strip().lower().rstrip(".")
    if not n or not r:
        return False
    if r.startswith("*."):
        suf = r[2:]
        return bool(suf) and n.endswith("." + suf)
    if n == r:
        return True
    return n.endswith("." + r)


def _url_allow_lan_enabled() -> bool:
    return _get_desktop_cfg("LBG_DESKTOP_URL_ALLOW_LAN").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _is_private_or_loopback_host(host: str) -> bool:
    """True pour IP RFC1918 / loopback / link-local (pas de résolution DNS)."""
    import ipaddress

    try:
        ip = ipaddress.ip_address((host or "").strip())
    except ValueError:
        return False
    return bool(ip.is_private or ip.is_loopback or ip.is_link_local)


def _normalize_open_url(url: str) -> str:
    """Préfixe http:// si host/IP[:port][/path] sans schéma."""
    u = (url or "").strip()
    if not u:
        return u
    low = u.lower()
    if low.startswith("http://") or low.startswith("https://"):
        return u
    if re.match(
        r"^(?:localhost|(?:\d{1,3}\.){3}\d{1,3}|[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?)"
        r"(?::\d{1,5})?(?:[/?#].*)?$",
        u,
    ):
        return "http://" + u
    return u


def _url_allowed_by_host(url: str) -> bool:
    allow_hosts = _url_host_allowlist()
    try:
        p = urlparse(url)
    except Exception:
        return False
    if p.scheme not in {"http", "https"}:
        return False
    host = (p.hostname or "").strip().lower()
    if not host:
        return False
    if _url_allow_lan_enabled() and _is_private_or_loopback_host(host):
        return True
    if not allow_hosts:
        return False
    for rule in allow_hosts:
        if _host_matches(host, rule):
            return True
    return False


def _file_allowlist_dirs() -> list[Path]:
    raw = _get_desktop_cfg("LBG_DESKTOP_FILE_ALLOWLIST_DIRS").strip()
    if not raw:
        return []
    out = []
    for item in _split_csv(raw):
        try:
            out.append(Path(item).expanduser().resolve())
        except Exception:
            continue
    return out


def _url_is_allowed(url: str) -> bool:
    allow = _url_allowlist()
    if url in allow:
        return True
    return _url_allowed_by_host(url)


def _default_browser_info_win() -> dict:
    """Lit le ProgId HTTP / HTTPS du navigateur par défaut (HKCU UserChoice)."""
    friendly = {
        "ChromeHTML": "Google Chrome",
        "MSEdgeHTM": "Microsoft Edge",
        "FirefoxURL": "Mozilla Firefox",
        "FirefoxURL-308046B0AF4A39CB": "Mozilla Firefox",
        "BraveHTML": "Brave",
        "OperaStable": "Opera",
        "IE.HTTP": "Internet Explorer",
    }
    out: dict = {"prog_id": None, "name": None, "source": "registry"}
    try:
        import winreg  # type: ignore

        for proto in ("http", "https"):
            path = rf"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\{proto}\UserChoice"
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                    prog_id, _ = winreg.QueryValueEx(key, "ProgId")
                if isinstance(prog_id, str) and prog_id.strip():
                    out["prog_id"] = prog_id.strip()
                    # Match exact or prefix (FirefoxURL-…)
                    name = friendly.get(prog_id)
                    if not name:
                        for k, v in friendly.items():
                            if prog_id.startswith(k):
                                name = v
                                break
                    out["name"] = name or prog_id
                    out["protocol"] = proto
                    break
            except OSError:
                continue
    except Exception as e:
        out["error"] = str(e)
        out["source"] = "unavailable"
    if not out.get("name"):
        # Fallback webbrowser.get().name
        try:
            import webbrowser

            b = webbrowser.get()
            out["name"] = getattr(b, "name", None) or str(b)
            out["source"] = out.get("source") or "webbrowser"
        except Exception:
            out["name"] = "inconnu"
    return out


def _desktop_web_search_enabled() -> bool:
    return _truthy(_get_desktop_cfg("LBG_DESKTOP_WEB_SEARCH"))


def _desktop_search_engine_name() -> str:
    v = _get_desktop_cfg("LBG_DESKTOP_SEARCH_ENGINE").strip().lower()
    if v in ("google",):
        return "google"
    return "duckduckgo"


def _build_web_search_url_win(query: str) -> tuple[str | None, str | None]:
    q = (query or "").strip()
    if not q:
        return None, "requête vide"
    if len(q) > 220:
        q = q[:220]
    if _desktop_search_engine_name() == "google":
        return "https://www.google.com/search?q=" + quote_plus(q), None
    return "https://duckduckgo.com/?q=" + quote_plus(q), None


def _web_search_url_trusted_win(url: str) -> bool:
    try:
        p = urlparse(url)
    except Exception:
        return False
    if p.scheme != "https":
        return False
    host = (p.hostname or "").lower()
    if _desktop_search_engine_name() == "google":
        return host in ("www.google.com", "google.com")
    return host in ("duckduckgo.com", "www.duckduckgo.com", "lite.duckduckgo.com")


def _desktop_mail_imap_enabled() -> bool:
    return _truthy(_get_desktop_cfg("LBG_DESKTOP_MAIL_ENABLED"))


def _mail_imap_parse_int_win(action: dict, key: str, default: int, lo: int, hi: int) -> int:
    v = action.get(key, default)
    if isinstance(v, bool):
        return default
    if isinstance(v, int):
        n = v
    elif isinstance(v, str) and v.strip().lstrip("-").isdigit():
        try:
            n = int(v.strip())
        except ValueError:
            return default
    else:
        try:
            n = int(v)
        except Exception:
            return default
    return max(lo, min(hi, n))


def _mail_imap_parse_action_win(action: dict) -> tuple[str, str, int, int, int, str | None]:
    fc = action.get("from_contains")
    sc = action.get("subject_contains")
    fc_s = fc.strip() if isinstance(fc, str) else ""
    sc_s = sc.strip() if isinstance(sc, str) else ""
    if len(fc_s) > 80:
        fc_s = fc_s[:80]
    if len(sc_s) > 120:
        sc_s = sc_s[:120]
    if not fc_s and not sc_s:
        recent = action.get("recent") is True or str(action.get("recent") or "").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
        if not recent:
            return "", "", 0, 0, 0, "Champs `from_contains` et/ou `subject_contains` requis (ou recent=true)"
    fold = action.get("folder")
    if isinstance(fold, str) and fold.strip() and fold.strip().upper() != "INBOX":
        return "", "", 0, 0, 0, "Dossier non supporté (MVP : INBOX seulement)"
    max_m = _mail_imap_parse_int_win(action, "max_messages", 3, 1, 10)
    max_b = _mail_imap_parse_int_win(action, "max_body_chars", 800, 0, 4000)
    max_sc = _mail_imap_parse_int_win(action, "max_scan", 200, 10, 500)
    return fc_s, sc_s, max_m, max_b, max_sc, None


def _mail_imap_credentials_win() -> tuple[str, int, str, str, bool, bool]:
    host = _get_desktop_cfg("LBG_DESKTOP_MAIL_IMAP_HOST").strip()
    pr = _get_desktop_cfg("LBG_DESKTOP_MAIL_IMAP_PORT").strip() or "993"
    try:
        port = int(pr) if pr else 993
    except ValueError:
        port = 993
    user = _get_desktop_cfg("LBG_DESKTOP_MAIL_IMAP_USER").strip()
    password = _get_desktop_cfg("LBG_DESKTOP_MAIL_IMAP_PASSWORD").strip()
    use_ssl = not _truthy(_get_desktop_cfg("LBG_DESKTOP_MAIL_IMAP_NO_SSL"))
    insecure_ssl = _truthy(_get_desktop_cfg("LBG_DESKTOP_MAIL_IMAP_INSECURE_SSL"))
    return host, port, user, password, use_ssl, insecure_ssl


def _path_is_allowed(path_str: str) -> bool:
    dirs = _file_allowlist_dirs()
    if not dirs:
        return False
    try:
        p = Path(path_str).expanduser().resolve()
    except Exception:
        return False
    for d in dirs:
        try:
            if p == d or d in p.parents:
                return True
        except Exception:
            continue
    return False


def _audit_write(line: dict) -> None:
    line = dict(line)
    line["ts"] = _local_now_iso()
    raw = json.dumps(line, ensure_ascii=False)
    if _truthy(_get_desktop_cfg("LBG_DESKTOP_AUDIT_STDOUT") or "1"):
        print(raw)
    path = _get_desktop_cfg("LBG_DESKTOP_AUDIT_LOG_PATH").strip()
    if not path:
        return
    try:
        p = Path(path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.open("a", encoding="utf-8").write(raw + "\n")
    except Exception as e:
        print(
            json.dumps(
                {"event": "agents.desktop.audit_file_error", "error": f"{type(e).__name__}: {e}"},
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )


def _bounded_int(x: object, *, lo: int, hi: int) -> int | None:
    try:
        v = int(x)  # type: ignore[arg-type]
    except Exception:
        return None
    if v < lo or v > hi:
        return None
    return v


def _bounded_float(x: object, *, lo: float, hi: float) -> float | None:
    try:
        v = float(x)  # type: ignore[arg-type]
    except Exception:
        return None
    if v < lo or v > hi:
        return None
    return v


def _computer_use_enabled() -> bool:
    return _truthy((_get_desktop_cfg("LBG_DESKTOP_COMPUTER_USE_ENABLED") or "").strip() or "0")


def _observe_requires_approval() -> bool:
    raw = (_get_desktop_cfg("LBG_DESKTOP_OBSERVE_REQUIRES_APPROVAL") or "").strip()
    if raw:
        return _truthy(raw)
    return _desktop_requires_approval()


def _screenshot_dir() -> Path:
    raw = (_get_desktop_cfg("LBG_DESKTOP_SCREENSHOT_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path("screenshots")


def _screenshot_return_mode() -> str:
    raw = (_get_desktop_cfg("LBG_DESKTOP_SCREENSHOT_RETURN") or "").strip().lower()
    if raw in {"path", "base64", "none"}:
        return raw
    return "path"


def _screenshot_max_width() -> int:
    raw = (_get_desktop_cfg("LBG_DESKTOP_SCREENSHOT_MAX_WIDTH") or "").strip()
    v = _bounded_int(raw, lo=64, hi=4096) if raw else None
    return v or 1280


def _screenshot_quality() -> int:
    raw = (_get_desktop_cfg("LBG_DESKTOP_SCREENSHOT_JPEG_QUALITY") or "").strip()
    v = _bounded_int(raw, lo=10, hi=95) if raw else None
    return v or 65


def _screenshot_format() -> str:
    raw = (_get_desktop_cfg("LBG_DESKTOP_SCREENSHOT_FORMAT") or "").strip().lower()
    if raw in {"png", "jpeg", "jpg"}:
        return "jpeg" if raw == "jpg" else raw
    return "jpeg"


def _capture_screenshot(*, region: dict | None = None) -> tuple[bytes, str]:
    """
    Capture un screenshot. Retourne (bytes, mime).
    Préfère `mss` si dispo, sinon fallback PIL.ImageGrab.
    """
    fmt = _screenshot_format()
    mime = "image/png" if fmt == "png" else "image/jpeg"

    left = top = width = height = None
    if isinstance(region, dict):
        left = _bounded_int(region.get("x"), lo=0, hi=100000)
        top = _bounded_int(region.get("y"), lo=0, hi=100000)
        width = _bounded_int(region.get("w"), lo=1, hi=100000)
        height = _bounded_int(region.get("h"), lo=1, hi=100000)

    img = None

    try:
        import mss  # type: ignore[import-not-found]
        import mss.tools  # type: ignore[import-not-found]

        with mss.mss() as sct:
            if left is not None and top is not None and width is not None and height is not None:
                mon = {"left": left, "top": top, "width": width, "height": height}
            else:
                mon = sct.monitors[0]
            shot = sct.grab(mon)
            raw = mss.tools.to_png(shot.rgb, shot.size)
            from PIL import Image  # type: ignore[import-not-found]
            import io

            img = Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception:
        img = None

    if img is None:
        try:
            from PIL import ImageGrab  # type: ignore[import-not-found]

            bbox = None
            if left is not None and top is not None and width is not None and height is not None:
                bbox = (left, top, left + width, top + height)
            grabbed = ImageGrab.grab(bbox=bbox, all_screens=True)
            img = grabbed.convert("RGB")
        except Exception as e:
            raise RuntimeError(f"Screenshot capture failed: {type(e).__name__}: {e}")

    try:
        from PIL import Image  # type: ignore[import-not-found]
        import io

        max_w = _screenshot_max_width()
        if img.width > max_w:
            ratio = max_w / float(img.width)
            new_h = max(1, int(img.height * ratio))
            img = img.resize((max_w, new_h), resample=Image.Resampling.LANCZOS)

        buf = io.BytesIO()
        if fmt == "png":
            img.save(buf, format="PNG", optimize=True)
        else:
            img.save(buf, format="JPEG", quality=_screenshot_quality(), optimize=True)
        return (buf.getvalue(), mime)
    except Exception as e:
        raise RuntimeError(f"Screenshot encode failed: {type(e).__name__}: {e}")


def _pyautogui_safe_import():
    import pyautogui  # type: ignore[import-not-found]

    pyautogui.FAILSAFE = False
    return pyautogui


def _desktop_comfyui_enabled() -> bool:
    return _truthy((_get_desktop_cfg("LBG_DESKTOP_COMFYUI_ENABLED") or "").strip() or "0")


def _desktop_comfyui_base_url() -> str:
    raw = (_get_desktop_cfg("LBG_COMFYUI_BASE_URL") or "").strip()
    return raw or "http://127.0.0.1:8188"


def _comfyui_url(path: str) -> str:
    base = _desktop_comfyui_base_url().rstrip("/")
    p = (path or "").strip()
    if not p.startswith("/"):
        p = "/" + p
    return base + p


def _comfyui_http_json(method: str, path: str, payload: dict | None = None, timeout_s: float = 60.0) -> dict:
    url = _comfyui_url(path)
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
        data = raw
    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = resp.read()
            if not body:
                return {"ok": True, "status_code": getattr(resp, "status", 200)}
            return json.loads(body.decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
            msg = body.decode("utf-8", errors="replace") if body else str(e)
        except Exception:
            msg = str(e)
        raise RuntimeError(f"ComfyUI HTTPError {e.code}: {msg}")
    except Exception as e:
        raise RuntimeError(f"ComfyUI request failed: {type(e).__name__}: {e}")


def _comfyui_http_bytes(path: str, query: dict, timeout_s: float = 60.0) -> tuple[bytes, str]:
    url = _comfyui_url(path)
    qs = urlencode({k: v for k, v in query.items() if v is not None})
    url2 = url + ("?" + qs if qs else "")
    req = urllib.request.Request(url2, headers={"Accept": "*/*"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = resp.read()
            ctype = resp.headers.get("Content-Type") or "application/octet-stream"
            return body, ctype
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
            msg = body.decode("utf-8", errors="replace") if body else str(e)
        except Exception:
            msg = str(e)
        raise RuntimeError(f"ComfyUI HTTPError {e.code}: {msg}")
    except Exception as e:
        raise RuntimeError(f"ComfyUI request failed: {type(e).__name__}: {e}")


def _workflow_apply_ops(workflow: dict, ops: list[dict]) -> dict:
    """
    Patches minimalistes sur un workflow "API export" ComfyUI (dict id->node).
    Ops supportées :
    - set_input: {op:"set_input", node:"205", key:"seed", value:123}
    - set_inputs: {op:"set_inputs", node:"205", values:{...}}
    """
    if not isinstance(workflow, dict):
        raise ValueError("workflow doit être un objet")
    out = json.loads(json.dumps(workflow))  # deep copy JSON-safe
    for op in ops:
        if not isinstance(op, dict):
            raise ValueError("op doit être un objet")
        kind = str(op.get("op") or "").strip()
        node_id = str(op.get("node") or "").strip()
        if not kind or not node_id:
            raise ValueError("op.op et op.node requis")
        node = out.get(node_id)
        if not isinstance(node, dict):
            raise ValueError(f"node introuvable: {node_id}")
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            inputs = {}
            node["inputs"] = inputs

        if kind == "set_input":
            key = op.get("key")
            if not isinstance(key, str) or not key.strip():
                raise ValueError("set_input.key requis")
            inputs[key] = op.get("value")
            continue

        if kind == "set_inputs":
            values = op.get("values")
            if not isinstance(values, dict):
                raise ValueError("set_inputs.values requis (objet)")
            for k, v in values.items():
                if isinstance(k, str) and k.strip():
                    inputs[k] = v
            continue

        raise ValueError(f"op non supportée: {kind}")
    return out


_COMPUTER_USE_KINDS = {
    "observe_screen",
    "click_xy",
    "move_xy",
    "drag_xy",
    "type_text",
    "hotkey",
    "scroll",
    "wait_ms",
    "ui_snapshot",
    "desktop_snapshot",
    "observe_ui",
    "ui_click",
    "desktop_click",
    "ui_type",
    "desktop_type",
    "ui_press",
    "desktop_press",
    "ui_scroll",
    "desktop_scroll",
    "ui_focus",
    "desktop_focus",
}


def _handle_computer_use_action(
    *,
    kind: str,
    action: dict,
    ctx: dict,
    base: dict,
    trace_id: str | None,
    dry_run: bool,
    audit_event: str = "agents.desktop.audit",
    step_index: int | None = None,
) -> dict:
    def _audit(out: dict) -> None:
        line = {"event": audit_event, "trace_id": trace_id, **out}
        if step_index is not None:
            line["step_index"] = step_index
        _audit_write(line)

    if not _computer_use_enabled():
        out = {
            **base,
            "ok": False,
            "outcome": "feature_disabled",
            "error": "Computer Use désactivé (LBG_DESKTOP_COMPUTER_USE_ENABLED=0).",
            "kind": kind,
        }
        _audit(out)
        return out

    is_observe_kind = kind in {"observe_screen", "ui_snapshot", "desktop_snapshot", "observe_ui"}
    if is_observe_kind and _observe_requires_approval() and not _desktop_approval_ok(ctx):
        out = {
            **base,
            "ok": False,
            "outcome": "approval_denied",
            "error": f"Approval token requis pour {kind} (context.desktop_approval).",
            "kind": kind,
        }
        _audit(out)
        return out

    if not is_observe_kind and not dry_run and _desktop_requires_approval() and not _desktop_approval_ok(ctx):
        out = {**base, "ok": False, "outcome": "approval_denied", "error": "Approval token requis", "kind": kind}
        _audit(out)
        return out

    if kind == "wait_ms":
        ms = _bounded_int(action.get("ms"), lo=0, hi=60_000)
        if ms is None:
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `ms` requis (0..60000)", "kind": kind}
            _audit(out)
            return out
        if dry_run:
            out = {**base, "ok": True, "outcome": "dry_run", "kind": kind, "ms": ms}
            _audit(out)
            return out
        try:
            import time

            time.sleep(ms / 1000.0)
            out = {**base, "ok": True, "outcome": "ok", "kind": kind, "ms": ms}
            _audit(out)
            return out
        except Exception as e:
            out = {**base, "ok": False, "outcome": "error", "error": str(e), "kind": kind, "ms": ms}
            _audit(out)
            return out

    if kind == "observe_screen":
        region = action.get("region") if isinstance(action.get("region"), dict) else None
        if dry_run:
            out = {**base, "ok": True, "outcome": "dry_run", "kind": kind, "region": region}
            _audit(out)
            return out
        try:
            data, mime = _capture_screenshot(region=region)
            mode = _screenshot_return_mode()
            out = {**base, "ok": True, "outcome": "ok", "kind": kind, "mime": mime, "bytes": len(data), "return": mode}

            if mode == "none":
                _audit(out)
                return out

            sdir = _screenshot_dir()
            sdir.mkdir(parents=True, exist_ok=True)
            ext = "png" if mime == "image/png" else "jpg"
            fn = f"shot_{_local_now_compact()}_{uuid.uuid4().hex[:8]}.{ext}"
            p = (sdir / fn)
            p.write_bytes(data)
            out["path"] = str(p)

            if mode == "base64":
                out["base64"] = base64.b64encode(data).decode("ascii")

            _audit(out)
            return out
        except Exception as e:
            out = {**base, "ok": False, "outcome": "error", "error": str(e), "kind": kind}
            _audit(out)
            return out

    try:
        pag = None if dry_run else _pyautogui_safe_import()
    except Exception as e:
        out = {
            **base,
            "ok": False,
            "outcome": "missing_dependency",
            "error": f"pyautogui indisponible: {type(e).__name__}: {e}",
            "kind": kind,
        }
        _audit(out)
        return out

    def _screen_size() -> tuple[int, int]:
        if pag is None:
            return (10_000, 10_000)
        w, h = pag.size()
        return (int(w), int(h))

    sw, sh = _screen_size()

    if kind in {"click_xy", "move_xy"}:
        x = _bounded_int(action.get("x"), lo=0, hi=max(0, sw - 1))
        y = _bounded_int(action.get("y"), lo=0, hi=max(0, sh - 1))
        if x is None or y is None:
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champs `x`,`y` requis (dans l’écran)", "kind": kind}
            _audit(out)
            return out
        duration = _bounded_float(action.get("duration_s"), lo=0.0, hi=10.0) or 0.0
        if kind == "move_xy":
            if dry_run:
                out = {**base, "ok": True, "outcome": "dry_run", "kind": kind, "x": x, "y": y, "duration_s": duration}
                _audit(out)
                return out
            try:
                pag.moveTo(x, y, duration=duration)
                out = {**base, "ok": True, "outcome": "ok", "kind": kind, "x": x, "y": y, "duration_s": duration}
                _audit(out)
                return out
            except Exception as e:
                out = {**base, "ok": False, "outcome": "error", "error": str(e), "kind": kind, "x": x, "y": y}
                _audit(out)
                return out

        button = str(action.get("button") or "left").strip().lower()
        if button not in {"left", "right", "middle"}:
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `button` invalide (left|right|middle)", "kind": kind}
            _audit(out)
            return out
        clicks = _bounded_int(action.get("clicks"), lo=1, hi=10) or 1
        interval = _bounded_float(action.get("interval_s"), lo=0.0, hi=2.0) or 0.0
        if dry_run:
            out = {
                **base,
                "ok": True,
                "outcome": "dry_run",
                "kind": kind,
                "x": x,
                "y": y,
                "button": button,
                "clicks": clicks,
                "interval_s": interval,
            }
            _audit(out)
            return out
        try:
            pag.click(x=x, y=y, button=button, clicks=clicks, interval=interval)
            out = {**base, "ok": True, "outcome": "ok", "kind": kind, "x": x, "y": y, "button": button, "clicks": clicks}
            _audit(out)
            return out
        except Exception as e:
            out = {**base, "ok": False, "outcome": "error", "error": str(e), "kind": kind, "x": x, "y": y, "button": button}
            _audit(out)
            return out

    if kind == "drag_xy":
        x1 = _bounded_int(action.get("x1"), lo=0, hi=max(0, sw - 1))
        y1 = _bounded_int(action.get("y1"), lo=0, hi=max(0, sh - 1))
        x2 = _bounded_int(action.get("x2"), lo=0, hi=max(0, sw - 1))
        y2 = _bounded_int(action.get("y2"), lo=0, hi=max(0, sh - 1))
        if None in {x1, y1, x2, y2}:
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champs `x1`,`y1`,`x2`,`y2` requis (dans l’écran)", "kind": kind}
            _audit(out)
            return out
        duration = _bounded_float(action.get("duration_s"), lo=0.0, hi=10.0) or 0.2
        button = str(action.get("button") or "left").strip().lower()
        if button not in {"left", "right", "middle"}:
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `button` invalide (left|right|middle)", "kind": kind}
            _audit(out)
            return out
        if dry_run:
            out = {
                **base,
                "ok": True,
                "outcome": "dry_run",
                "kind": kind,
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "duration_s": duration,
                "button": button,
            }
            _audit(out)
            return out
        try:
            pag.moveTo(x1, y1, duration=0.0)
            pag.dragTo(x2, y2, duration=duration, button=button)
            out = {**base, "ok": True, "outcome": "ok", "kind": kind, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "button": button}
            _audit(out)
            return out
        except Exception as e:
            out = {**base, "ok": False, "outcome": "error", "error": str(e), "kind": kind}
            _audit(out)
            return out

    if kind == "type_text":
        txt = action.get("text")
        if not isinstance(txt, str):
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `text` requis (string)", "kind": kind}
            _audit(out)
            return out
        max_len = _bounded_int((_get_desktop_cfg("LBG_DESKTOP_TYPE_MAX_CHARS") or "").strip() or "400", lo=1, hi=10_000) or 400
        if len(txt) > max_len:
            out = {**base, "ok": False, "outcome": "limit_exceeded", "error": f"text trop long (max {max_len})", "kind": kind, "chars": len(txt)}
            _audit(out)
            return out
        interval = _bounded_float(action.get("interval_s"), lo=0.0, hi=1.0) or 0.02
        if dry_run:
            out = {**base, "ok": True, "outcome": "dry_run", "kind": kind, "chars": len(txt), "interval_s": interval}
            _audit(out)
            return out
        try:
            pag.typewrite(txt, interval=interval)
            out = {**base, "ok": True, "outcome": "ok", "kind": kind, "chars": len(txt)}
            _audit(out)
            return out
        except Exception as e:
            out = {**base, "ok": False, "outcome": "error", "error": str(e), "kind": kind}
            _audit(out)
            return out

    if kind == "hotkey":
        keys = action.get("keys")
        if not (isinstance(keys, list) and all(isinstance(k, str) and k.strip() for k in keys)):
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `keys` requis (list[string])", "kind": kind}
            _audit(out)
            return out
        keys2 = [k.strip().lower() for k in keys][:6]
        if dry_run:
            out = {**base, "ok": True, "outcome": "dry_run", "kind": kind, "keys": keys2}
            _audit(out)
            return out
        try:
            pag.hotkey(*keys2)
            out = {**base, "ok": True, "outcome": "ok", "kind": kind, "keys": keys2}
            _audit(out)
            return out
        except Exception as e:
            out = {**base, "ok": False, "outcome": "error", "error": str(e), "kind": kind, "keys": keys2}
            _audit(out)
            return out

    if kind == "scroll":
        clicks = _bounded_int(action.get("clicks"), lo=-2000, hi=2000)
        if clicks is None:
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `clicks` requis (-2000..2000)", "kind": kind}
            _audit(out)
            return out
        if dry_run:
            out = {**base, "ok": True, "outcome": "dry_run", "kind": kind, "clicks": clicks}
            _audit(out)
            return out
        try:
            pag.scroll(clicks)
            out = {**base, "ok": True, "outcome": "ok", "kind": kind, "clicks": clicks}
            _audit(out)
            return out
        except Exception as e:
            out = {**base, "ok": False, "outcome": "error", "error": str(e), "kind": kind, "clicks": clicks}
            _audit(out)
            return out

    # --- Intégration agent-desktop (Vercel Labs : computer use via arbre d'accessibilité) ---
    if kind in {"ui_snapshot", "desktop_snapshot", "observe_ui"}:
        app_name = action.get("app")
        interactive_only = action.get("interactive", action.get("interactive_only", True))
        compact = action.get("compact", True)
        skeleton = action.get("skeleton", False)
        root_ref = action.get("root_ref") or action.get("root")
        timeout_s = float(action.get("timeout_s", 12.0))
        res = agent_desktop.run_snapshot(
            app=str(app_name) if app_name else None,
            interactive_only=bool(interactive_only),
            compact=bool(compact),
            skeleton=bool(skeleton),
            root_ref=str(root_ref) if root_ref else None,
            timeout_s=timeout_s,
            dry_run=dry_run,
        )
        out = {**base, **res, "kind": kind}
        _audit(out)
        return out

    if kind in {"ui_click", "desktop_click"}:
        ref = action.get("ref") or action.get("target") or ""
        button = str(action.get("button") or "left")
        clicks = int(action.get("clicks") or 1)
        headed = bool(action.get("headed", False))
        timeout_s = float(action.get("timeout_s", 8.0))
        res = agent_desktop.run_click(
            ref=str(ref),
            button=button,
            clicks=clicks,
            headed=headed,
            timeout_s=timeout_s,
            dry_run=dry_run,
        )
        out = {**base, **res, "kind": kind}
        _audit(out)
        return out

    if kind in {"ui_type", "desktop_type"}:
        ref = action.get("ref") or action.get("target") or ""
        text = str(action.get("text") or "")
        headed = bool(action.get("headed", False))
        timeout_s = float(action.get("timeout_s", 10.0))
        res = agent_desktop.run_type(
            ref=str(ref),
            text=text,
            headed=headed,
            timeout_s=timeout_s,
            dry_run=dry_run,
        )
        out = {**base, **res, "kind": kind}
        _audit(out)
        return out

    if kind in {"ui_press", "desktop_press"}:
        key = str(action.get("key") or "")
        headed = bool(action.get("headed", False))
        timeout_s = float(action.get("timeout_s", 5.0))
        res = agent_desktop.run_press(
            key=key,
            headed=headed,
            timeout_s=timeout_s,
            dry_run=dry_run,
        )
        out = {**base, **res, "kind": kind}
        _audit(out)
        return out

    if kind in {"ui_scroll", "desktop_scroll"}:
        ref = action.get("ref") or action.get("target")
        direction = str(action.get("direction") or "down")
        amount = int(action.get("amount") or 3)
        headed = bool(action.get("headed", False))
        timeout_s = float(action.get("timeout_s", 5.0))
        res = agent_desktop.run_scroll(
            ref=str(ref) if ref else None,
            direction=direction,
            amount=amount,
            headed=headed,
            timeout_s=timeout_s,
            dry_run=dry_run,
        )
        out = {**base, **res, "kind": kind}
        _audit(out)
        return out

    if kind in {"ui_focus", "desktop_focus"}:
        ref = action.get("ref") or action.get("target") or ""
        headed = bool(action.get("headed", False))
        timeout_s = float(action.get("timeout_s", 5.0))
        res = agent_desktop.run_focus(
            ref=str(ref),
            headed=headed,
            timeout_s=timeout_s,
            dry_run=dry_run,
        )
        out = {**base, **res, "kind": kind}
        _audit(out)
        return out

    out = {**base, "ok": False, "outcome": "unknown_kind", "error": "Action computer_use inconnue", "kind": kind}
    _audit(out)
    return out


def _editor_choice() -> str:
    raw = (_get_desktop_cfg("LBG_DESKTOP_EDITOR") or "").strip().lower()
    if raw in {"notepad", "notepad++", "word", "default"}:
        return raw
    return "notepad"


def _editor_cmd_for(choice: str) -> list[str] | None:
    if choice == "notepad":
        return ["notepad.exe"]
    if choice == "notepad++":
        p = (_get_desktop_cfg("LBG_DESKTOP_NOTEPADPP_PATH") or "").strip()
        return [p] if p else ["notepad++.exe"]
    if choice == "word":
        p = (_get_desktop_cfg("LBG_DESKTOP_WORD_PATH") or "").strip()
        return [p] if p else ["winword.exe"]
    return None


def _popen_no_console(cmd: list[str], **kwargs: object) -> subprocess.Popen:
    """Lance un process sans flash de fenêtre console (Windows)."""
    popen_kw: dict = {
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        **kwargs,
    }
    if os.name == "nt":
        # CREATE_NO_WINDOW : pas de console DOS ; les GUI s'affichent toujours.
        create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        popen_kw["creationflags"] = int(popen_kw.get("creationflags", 0) or 0) | create_no_window
        # cwd = dossier de l'exe (DLL Qt / sidecars à côté)
        if not popen_kw.get("cwd") and cmd:
            exe = Path(str(cmd[0]))
            if exe.is_file():
                popen_kw["cwd"] = str(exe.parent)
    return subprocess.Popen(cmd, **popen_kw)


def _desktop_listener_session_info() -> dict[str, object]:
    """Session Windows du process :5005. Session 0 = apps ouvertes mais invisibles."""
    info: dict[str, object] = {
        "port": 5005,
        "listener_pid": None,
        "listener_session_id": None,
        "self_session_id": None,
        "session0_risk": False,
        "fix_task": "LBG-AgentIA-fix-session0",
    }
    try:
        import ctypes

        sid = ctypes.c_ulong()
        if ctypes.windll.kernel32.ProcessIdToSessionId(int(os.getpid()), ctypes.byref(sid)):
            info["self_session_id"] = int(sid.value)
    except Exception:
        pass
    try:
        import psutil  # type: ignore

        for c in psutil.net_connections(kind="inet"):
            if c.status == "LISTEN" and c.laddr and int(c.laddr.port) == 5005 and c.pid:
                info["listener_pid"] = int(c.pid)
                try:
                    import ctypes

                    sid2 = ctypes.c_ulong()
                    if ctypes.windll.kernel32.ProcessIdToSessionId(int(c.pid), ctypes.byref(sid2)):
                        info["listener_session_id"] = int(sid2.value)
                except Exception:
                    pass
                break
    except Exception:
        pass
    ls = info.get("listener_session_id")
    ss = info.get("self_session_id")
    if ls == 0 or ss == 0:
        info["session0_risk"] = True
    return info


def _active_console_session_id() -> int | None:
    """Session ID de la console physique/interactive Windows (WTSGetActiveConsoleSessionId)."""
    try:
        import ctypes

        sid = ctypes.windll.kernel32.WTSGetActiveConsoleSessionId()
        if sid != 0xFFFFFFFF and sid is not None:
            return int(sid)
    except Exception:
        pass
    return None


def _start_session0_auto_watchdog() -> None:
    """Watchdog autonome : si Agent_IA est en Session 0 (au boot de la machine),
    surveille l'arrivée de la session utilisateur interactive.
    Dès qu'un utilisateur se connecte (active_sid > 0), déclenche automatiquement
    la bascule vers la session bureau pour ne jamais rester coincé en Session 0.
    """
    import threading

    def _watchdog_loop() -> None:
        time.sleep(3.0)
        while True:
            try:
                info = _desktop_listener_session_info()
                if info.get("self_session_id") == 0 or info.get("session0_risk") is True:
                    active_sid = _active_console_session_id()
                    if active_sid is not None and active_sid > 0:
                        logger.warning(
                            "[Session0 Watchdog] Session console interactive detectee (sid=%s) alors qu'Agent_IA est en Session 0. Auto-remediation...",
                            active_sid,
                        )
                        _run_fix_session0_task(dry_run=False)
                        time.sleep(25.0)
                    else:
                        time.sleep(5.0)
                else:
                    time.sleep(30.0)
            except Exception as e:
                logger.debug("[Session0 Watchdog] err: %s", e)
                time.sleep(10.0)

    t = threading.Thread(target=_watchdog_loop, name="Session0Watchdog", daemon=True)
    t.start()


def _read_fix_session0_log(*, max_lines: int = 40) -> str:
    """Queue du journal de remédiation (best-effort)."""
    path = Path(r"C:\Agent_IA\logs\fix_session0.log")
    try:
        if not path.is_file():
            return ""
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max(1, int(max_lines)) :])
    except Exception:
        return ""


def _run_fix_session0_task(*, dry_run: bool) -> dict[str, object]:
    """Déclenche la tâche élevée puis **vérifie** que :5005 n'est plus en Session 0."""
    task = "LBG-AgentIA-fix-session0"
    if dry_run:
        return {
            "ok": True,
            "outcome": "dry_run",
            "task": task,
            "hint": "Réel: Start-ScheduledTask. Prérequis admin une fois: install_fix_session0_task.ps1",
        }
    before = _desktop_listener_session_info()
    try:
        # Stop fantôme Running + Start + attendre LastTaskResult (pas juste STATE=Ready)
        r = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                (
                    f"$t=Get-ScheduledTask -TaskName '{task}' -ErrorAction SilentlyContinue; "
                    "if(-not $t){ Write-Output 'MISSING_TASK'; exit 2 }; "
                    "if($t.State -eq 'Running'){ Stop-ScheduledTask -TaskName '"
                    + task
                    + "' -ErrorAction SilentlyContinue; Start-Sleep 1 }; "
                    f"Start-ScheduledTask -TaskName '{task}'; "
                    "$deadline=(Get-Date).AddSeconds(15); "
                    "do { "
                    f"  $i=Get-ScheduledTaskInfo -TaskName '{task}' -ErrorAction SilentlyContinue; "
                    f"  $st=(Get-ScheduledTask -TaskName '{task}').State; "
                    "  if($st -ne 'Running'){ "
                    "    Write-Output ('STATE=' + $st); "
                    "    Write-Output ('LAST=' + $i.LastTaskResult); "
                    "    Write-Output ('LAST_RUN=' + $i.LastRunTime); "
                    "    break "
                    "  }; "
                    "  Start-Sleep 1 "
                    "} while((Get-Date) -lt $deadline); "
                    "if((Get-ScheduledTask -TaskName '"
                    + task
                    + "').State -eq 'Running'){ Write-Output 'STATE=Running TIMEOUT' }"
                ),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        detail = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
        if r.returncode == 2 or "MISSING_TASK" in detail:
            return {
                "ok": False,
                "outcome": "configuration_error",
                "task": task,
                "before": before,
                "error": (
                    "Tâche absente — une fois en PowerShell Admin (session bureau): "
                    "powershell -File C:\\Agent_IA\\install_fix_session0_task.ps1"
                ),
                "detail": detail[:600],
            }
        if r.returncode != 0:
            return {
                "ok": False,
                "outcome": "error",
                "task": task,
                "before": before,
                "error": f"Start-ScheduledTask rc={r.returncode}",
                "detail": detail[:600],
            }

        # La tâche admin tue souvent CE process — si on est encore là, poll le listener.
        after = before
        for _ in range(25):
            time.sleep(1.0)
            after = _desktop_listener_session_info()
            if after.get("session0_risk") is not True:
                break

        log_tail = _read_fix_session0_log()
        still_s0 = after.get("session0_risk") is True
        out: dict[str, object] = {
            "ok": not still_s0,
            "outcome": "ok" if not still_s0 else "session0_still",
            "task": task,
            "before": before,
            "after": after,
            "detail": detail[:600],
            "log_tail": (log_tail or "")[-1200:],
        }
        if still_s0:
            out["error"] = (
                "Remédiation lancée mais Agent_IA écoute encore en Session 0 "
                f"(pid={after.get('listener_pid')} session={after.get('listener_session_id')}). "
                "Sur le bureau .10 en PowerShell Admin: "
                "powershell -File C:\\Agent_IA\\fix_agent_to_user_session.ps1"
            )
            out["hint"] = (
                "Si la tâche LBG-AgentIA-fix-session0 est absente/obsolète: "
                "powershell -File C:\\Agent_IA\\install_fix_session0_task.ps1 "
                "puis relancer « répare session 0 ». Voir C:\\Agent_IA\\logs\\fix_session0.log"
            )
        return out
    except Exception as e:
        return {
            "ok": False,
            "outcome": "error",
            "task": task,
            "before": before,
            "error": f"{type(e).__name__}: {e}",
            "log_tail": _read_fix_session0_log()[-800:],
        }


def _app_deps_root() -> Path:
    raw = (_get_desktop_cfg("LBG_DESKTOP_APP_DEPS_DIR") or "").strip()
    if raw:
        return Path(raw)
    return Path(r"C:\Agent_IA\app_deps")


# Fichiers critiques souvent effacés par l'updater VGHD après reboot.
_APP_SIDECAR_FILES: dict[str, tuple[str, ...]] = {
    "vghd": ("Qt5Sql.dll",),
}


def _ensure_app_sidecars(app_id: str, exe_path: str) -> dict[str, object]:
    """
    Restaure depuis C:\\Agent_IA\\app_deps\\<app> (ou qt_fetch) les DLL manquantes à côté de l'exe.
    Retourne un petit rapport (restored / missing / ok).
    """
    report: dict[str, object] = {"checked": False, "restored": [], "missing": [], "backup_dir": None}
    if os.name != "nt":
        return report
    names = _APP_SIDECAR_FILES.get(app_id)
    if not names:
        return report
    exe = Path(exe_path)
    if not exe.is_file():
        return report
    dest_dir = exe.parent
    backup_dir = _app_deps_root() / app_id
    report["checked"] = True
    report["backup_dir"] = str(backup_dir)

    def _seed_from_qt_fetch(name: str) -> Path | None:
        """Repli : DLL Qt officielle téléchargée via aqt (5.15.2 msvc)."""
        root = _app_deps_root() / "qt_fetch"
        if not root.is_dir():
            return None
        for p in root.rglob(name):
            if p.is_file() and "bin" in p.parts:
                return p
        return None

    restored: list[str] = []
    missing: list[str] = []
    for name in names:
        dest = dest_dir / name
        if dest.is_file():
            continue
        src = backup_dir / name
        if not src.is_file():
            seeded = _seed_from_qt_fetch(name)
            if seeded is not None:
                try:
                    backup_dir.mkdir(parents=True, exist_ok=True)
                    (backup_dir / name).write_bytes(seeded.read_bytes())
                    src = backup_dir / name
                except Exception:
                    src = seeded
        if src.is_file():
            try:
                dest.write_bytes(src.read_bytes())
                restored.append(name)
            except Exception as exc:
                missing.append(f"{name} (restore_failed: {exc})")
        else:
            missing.append(name)
    src_plugins = backup_dir / "sqldrivers"
    if not src_plugins.is_dir():
        # seed sqldrivers from qt_fetch plugins
        for p in (_app_deps_root() / "qt_fetch").rglob("qsqlite.dll") if (_app_deps_root() / "qt_fetch").is_dir() else []:
            try:
                import shutil

                backup_dir.mkdir(parents=True, exist_ok=True)
                shutil.copytree(p.parent, src_plugins, dirs_exist_ok=True)
            except Exception:
                pass
            break
    dest_plugins = dest_dir / "sqldrivers"
    if src_plugins.is_dir() and not dest_plugins.is_dir():
        try:
            import shutil

            shutil.copytree(src_plugins, dest_plugins)
            restored.append("sqldrivers/")
        except Exception as exc:
            missing.append(f"sqldrivers/ (restore_failed: {exc})")
    report["restored"] = restored
    report["missing"] = missing
    return report


def _disable_vghd_updater(bin_dir: Path) -> str | None:
    updater = bin_dir / "updater.exe"
    disabled = bin_dir / "updater.exe.disabled_by_lbg"
    if updater.is_file():
        try:
            if disabled.is_file():
                updater.unlink()
                return "removed_recreated_updater"
            updater.rename(disabled)
            return "disabled"
        except Exception as exc:
            return f"disable_failed:{exc}"
    if disabled.is_file():
        return "already_disabled"
    return None


def _resolve_mapped_exe(app_id: str, action: dict) -> str | None:
    cmd_override = action.get("command") or action.get("exe")
    if isinstance(cmd_override, str) and cmd_override.strip():
        return cmd_override.strip().replace("/", "\\")
    map_raw = _get_desktop_cfg("LBG_DESKTOP_APP_MAP_JSON").strip()
    try:
        mapping = json.loads(map_raw) if map_raw else {}
    except Exception:
        mapping = {}
    cmd = mapping.get(app_id) if isinstance(mapping, dict) else None
    if isinstance(cmd, str) and cmd.strip():
        return cmd.strip()
    if isinstance(cmd, list) and cmd and isinstance(cmd[0], str) and cmd[0].strip():
        return cmd[0].strip()
    return None


def _open_file_in_editor(path: Path) -> None:
    if os.name != "nt":
        return
    choice = _editor_choice()
    cmd = _editor_cmd_for(choice)
    try:
        if cmd is None or choice == "default":
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            _popen_no_console([*cmd, str(path)])
    except Exception:
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]
        except Exception:
            return


def _desktop_env_set_key(text: str, key: str, value: str) -> str:
    """
    Remplace ou ajoute une ligne `KEY=...` (sans guillemets) dans un fichier `.env`.
    Conserve commentaires et ordre autant que possible.
    """
    lines = text.splitlines()
    out = []
    found = False
    for ln in lines:
        if ln.strip().startswith(key + "="):
            out.append(f"{key}={value}")
            found = True
        else:
            out.append(ln)
    if not found:
        if out and out[-1].strip() != "":
            out.append("")
        out.append(f"{key}={value}")
    return "\n".join(out) + ("\n" if not text.endswith("\n") else "")


def _desktop_env_learn_enabled() -> bool:
    return _truthy((_get_desktop_cfg("LBG_DESKTOP_LEARN_ENABLED") or "").strip() or "0")


def _desktop_env_learn_allowlist() -> list[str]:
    raw = (_get_desktop_cfg("LBG_DESKTOP_LEARN_APP_ALLOWLIST") or "").strip()
    return _split_csv(raw) if raw else []


def _persist_learned_app_mapping(app_id: str, exe_path: str) -> tuple[bool, str | None]:
    """
    Ajoute/merge app_id dans allowlist + mapping JSON dans `desktop.env`.
    """
    p = _desktop_env_path()
    try:
        current = p.read_text(encoding="utf-8") if p.exists() else ""
    except Exception as e:
        return (False, f"read_env_failed: {e}")

    # merge allowlist
    allow = _split_csv((_get_desktop_cfg("LBG_DESKTOP_APP_ALLOWLIST") or "").strip())
    if app_id not in allow:
        allow.append(app_id)

    # merge mapping
    map_raw = (_get_desktop_cfg("LBG_DESKTOP_APP_MAP_JSON") or "").strip()
    try:
        mapping = json.loads(map_raw) if map_raw else {}
        if not isinstance(mapping, dict):
            mapping = {}
    except Exception:
        mapping = {}
    mapping[app_id] = [exe_path]

    new_text = current
    new_text = _desktop_env_set_key(new_text, "LBG_DESKTOP_APP_ALLOWLIST", ",".join(allow))
    new_text = _desktop_env_set_key(new_text, "LBG_DESKTOP_APP_MAP_JSON", json.dumps(mapping, ensure_ascii=False))

    try:
        p.write_text(new_text, encoding="utf-8")
        # invalider cache (hot-reload)
        _DESKTOP_CFG_CACHE["mtime"] = None
        _DESKTOP_CFG_CACHE["vars"] = {}
        return (True, None)
    except Exception as e:
        return (False, f"write_env_failed: {e}")


class InvokeRequest(BaseModel):
    actor_id: str
    text: str = Field(default="")
    context: dict = Field(default_factory=dict)


def _admin_agent_base_url() -> str:
    raw = (_get_desktop_cfg("LBG_ADMIN_BASE_URL") or "").strip()
    return (raw or "http://127.0.0.1:5006").rstrip("/")


def _probe_admin_agent(timeout_s: float = 0.6) -> dict:
    base_url = _admin_agent_base_url()
    url = f"{base_url}/healthz"
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            data = json.loads(body) if body else {}
            return {
                "url": base_url,
                "reachable": True,
                "status": data.get("status"),
                "is_admin": data.get("is_admin"),
                "actions_count": data.get("actions_count"),
            }
    except Exception as exc:
        return {
            "url": base_url,
            "reachable": False,
            "error": f"{type(exc).__name__}: {exc}",
        }


def _read_local_admin_token() -> str:
    tok = (os.environ.get("LBG_ADMIN_TOKEN") or _get_desktop_cfg("LBG_ADMIN_TOKEN") or "").strip()
    if tok:
        return tok
    candidates = [
        Path(__file__).resolve().parent / "admin.env",
        Path(r"C:\Agent_IA\admin.env"),
    ]
    for p in candidates:
        try:
            if not p.is_file():
                continue
            for raw_line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == "LBG_ADMIN_TOKEN":
                    val = v.strip().strip('"').strip("'")
                    if val:
                        return val
        except Exception:
            continue
    return ""


def _restart_admin_agent_peer(dry_run: bool = False) -> dict:
    base_url = _admin_agent_base_url()
    task_name = "LBG-AgentIA-Admin-restart"
    if dry_run:
        return {
            "ok": True,
            "outcome": "dry_run",
            "task": task_name,
            "admin_url": base_url,
        }

    # Voie 1 : tache planifiee SYSTEM autorisee pour l'utilisateur courant (marche meme si :5006 est fige/arrete)
    task_rc = None
    task_err = None
    try:
        proc = subprocess.run(
            ["schtasks", "/Run", "/TN", task_name],
            capture_output=True,
            text=True,
            timeout=10,
        )
        task_rc = proc.returncode
        if proc.returncode == 0:
            time.sleep(1.5)
            probe: dict = {"reachable": False}
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                probe = _probe_admin_agent(timeout_s=1.5)
                if probe.get("reachable"):
                    return {
                        "ok": True,
                        "outcome": "ok",
                        "method": "scheduled_task",
                        "task": task_name,
                        "admin_peer": probe,
                    }
                time.sleep(1.0)
            task_err = probe.get("error") or "admin_peer_unreachable_after_task"
        else:
            task_err = (proc.stderr or proc.stdout or f"schtasks_rc={proc.returncode}").strip()
    except Exception as exc:
        task_err = f"{type(exc).__name__}: {exc}"

    # Voie 2 : repli HTTP direct via action restart_self si :5006 est vivant et token local lisible
    token = _read_local_admin_token()
    http_err = None
    if token:
        try:
            payload = json.dumps({"action": "restart_self", "parameters": {"confirm": True}}).encode("utf-8")
            req = urllib.request.Request(
                f"{base_url}/admin/action",
                data=payload,
                headers={"Content-Type": "application/json", "X-Admin-Token": token},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8.0) as resp:
                resp.read()
            time.sleep(2.0)
            probe = {"reachable": False}
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                probe = _probe_admin_agent(timeout_s=1.5)
                if probe.get("reachable"):
                    return {
                        "ok": True,
                        "outcome": "ok",
                        "method": "http_restart_self",
                        "admin_peer": probe,
                    }
                time.sleep(1.0)
            http_err = probe.get("error") or "admin_peer_unreachable_after_http"
        except Exception as exc:
            http_err = f"{type(exc).__name__}: {exc}"

    detail = task_err or "task_failed"
    if http_err:
        detail = f"{detail} | http_fallback: {http_err}"
    return {
        "ok": False,
        "outcome": "error",
        "error": detail,
        "task_rc": task_rc,
        "hint": (
            "Exécuter une fois INSTALL_ADMIN_AGENT.cmd en Administrateur pour enregistrer "
            "la tâche LBG-AgentIA-Admin-restart (droits sdesh)."
        ),
    }


@app.get("/llama/status")
async def get_llama_status():
    if llama_status is None:
        return {"ok": False, "error": "llama_lifecycle indisponible"}
    return llama_status()


@app.post("/llama/switch")
async def post_llama_switch(body: dict[str, Any]):
    if switch_llama_model is None:
        return {"ok": False, "error": "llama_lifecycle indisponible"}
    profile = str((body or {}).get("profile") or "cascade3").strip().lower()
    raw_wait = (body or {}).get("wait_s")
    if raw_wait is None:
        wait_s = 240.0 if profile in ("cascade3", "qwen4") else 35.0
    else:
        wait_s = float(raw_wait)
    wait_s = max(5.0, min(wait_s, 360.0))
    return switch_llama_model(profile=profile, wait_s=wait_s)


@app.get("/strata/status")
async def get_strata_status():
    if strata_status is None:
        return {"ok": False, "error": "llama_lifecycle indisponible"}
    return strata_status()


@app.post("/strata/start")
async def post_strata_start(body: dict[str, Any] | None = None):
    if start_strata is None:
        return {"ok": False, "error": "llama_lifecycle indisponible"}
    payload = body or {}
    wait_s = float(payload.get("wait_s") or 240.0)
    wait_s = max(5.0, min(wait_s, 360.0))
    wait = bool(payload.get("wait", True))
    stop_llama_if_active = bool(payload.get("stop_llama_if_active", True))
    return start_strata(wait_s=wait_s, wait=wait, stop_llama_if_active=stop_llama_if_active)


@app.post("/strata/stop")
async def post_strata_stop(body: dict[str, Any] | None = None):
    if stop_strata is None:
        return {"ok": False, "error": "llama_lifecycle indisponible"}
    payload = body or {}
    wait_s = float(payload.get("wait_s") or 8.0)
    wait_s = max(2.0, min(wait_s, 30.0))
    return stop_strata(wait_s=wait_s)


@app.get("/pc/mode")
async def get_pc_mode():
    if get_pc_mode_status is None:
        return {"ok": False, "error": "pc_mode_lifecycle indisponible"}
    return get_pc_mode_status(
        admin_url=_admin_agent_base_url(),
        admin_token=_read_local_admin_token(),
    )


@app.post("/pc/mode")
async def post_pc_mode(body: dict[str, Any] | None = None):
    if apply_pc_mode is None:
        return {"ok": False, "error": "pc_mode_lifecycle indisponible"}
    payload = body or {}
    mode = str(payload.get("mode") or "").strip().lower()
    return apply_pc_mode(
        mode,
        start_strata_flag=bool(payload.get("start_strata", False)),
        vr=bool(payload.get("vr", False)),
        battlenet=bool(payload.get("battlenet", False)),
        dry_run=bool(payload.get("dry_run", False)),
        admin_url=_admin_agent_base_url(),
        admin_token=_read_local_admin_token(),
    )


@app.get("/healthz")
async def healthz():
    allow_urls = _url_allowlist()
    allow_hosts = _url_host_allowlist()
    allow_dirs = _file_allowlist_dirs()

    def _importable(mod: str) -> bool:
        try:
            __import__(mod)
            return True
        except Exception:
            return False

    def _file_sha256(path: str) -> str | None:
        try:
            import hashlib

            b = Path(path).read_bytes()
            return hashlib.sha256(b).hexdigest()
        except Exception:
            return None

    return {
        "status": "ok",
        "service": "agent_ia_windows",
        "version": "0.1.0",
        "python": {"executable": sys.executable, "version": sys.version},
        "code": {
            "main_file": __file__,
            "main_sha256": _file_sha256(__file__),
        },
        "desktop": {
            "dry_run_env": _get_desktop_cfg("LBG_DESKTOP_DRY_RUN").strip() or None,
            "url_allowlist_count": len(allow_urls),
            "url_allowlist_preview": allow_urls[:5],
            "url_host_allowlist_count": len(allow_hosts),
            "url_host_allowlist_preview": allow_hosts[:5],
            "file_allowlist_dirs_count": len(allow_dirs),
            "file_allowlist_dirs_preview": [str(p) for p in allow_dirs[:5]],
            "approval_gate_active": bool(_get_desktop_cfg("LBG_DESKTOP_APPROVAL_TOKEN").strip()),
            "audit_log_path_set": bool(_get_desktop_cfg("LBG_DESKTOP_AUDIT_LOG_PATH").strip()),
            "env_file": str(_desktop_env_path()),
            "editor": _editor_choice(),
            "web_search_enabled": _desktop_web_search_enabled(),
            "search_engine": _desktop_search_engine_name(),
            "mail_imap_enabled": _desktop_mail_imap_enabled(),
            "face_parts_enabled": _truthy(_get_desktop_cfg("LBG_DESKTOP_FACE_PARTS_ENABLED")),
        },
        "session": _desktop_listener_session_info(),
        "computer_use": {
            "enabled_env": _get_desktop_cfg("LBG_DESKTOP_COMPUTER_USE_ENABLED").strip() or None,
            "observe_requires_approval_env": _get_desktop_cfg("LBG_DESKTOP_OBSERVE_REQUIRES_APPROVAL").strip() or None,
            "pyautogui_importable": _importable("pyautogui"),
            "mss_importable": _importable("mss"),
            "pillow_importable": _importable("PIL"),
        },
        "agent_desktop": agent_desktop.get_status(),
        "admin_peer": _probe_admin_agent(timeout_s=0.5),
        "comfyui": {
            "enabled_env": _get_desktop_cfg("LBG_DESKTOP_COMFYUI_ENABLED").strip() or None,
            "base_url": _desktop_comfyui_base_url(),
            "root": (_get_desktop_cfg("LBG_COMFYUI_ROOT") or "").strip() or r"C:\Users\sdesh\ComfyUI",
            "auto_ensure": _truthy((_get_desktop_cfg("LBG_COMFYUI_AUTO_ENSURE") or "1").strip()),
            "reachable": bool(probe_comfyui(_desktop_comfyui_base_url(), timeout_s=0.8).get("ok")),
        },
    }


@app.post("/invoke")
async def invoke(payload: InvokeRequest):
    ctx = payload.context if isinstance(payload.context, dict) else {}
    action = ctx.get("desktop_action")
    trace_id = ctx.get("_trace_id") if isinstance(ctx.get("_trace_id"), str) else None
    dry_run = _desktop_dry_run(ctx)

    base = {
        "agent": "agent_ia_windows",
        "handler": "desktop",
        "actor_id": payload.actor_id,
        "request_text": payload.text,
        "meta": {"dry_run": dry_run, "execution_gated": _desktop_requires_approval()},
    }
    if not isinstance(action, dict):
        out = {**base, "ok": False, "outcome": "bad_request", "error": "Aucune desktop_action dans context."}
        _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
        return out

    kind = str(action.get("kind") or "").strip()
    if kind == "default_browser_info":
        # Lecture seule — pas d’approval pour l’info navigateur par défaut
        try:
            info = _default_browser_info_win()
            out = {
                **base,
                "ok": True,
                "outcome": "dry_run" if dry_run else "ok",
                "default_browser": info,
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        except Exception as e:
            out = {**base, "ok": False, "outcome": "error", "error": str(e)}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

    if kind == "agent_session_status":
        sess = _desktop_listener_session_info()
        out = {
            **base,
            "ok": True,
            "outcome": "dry_run" if dry_run else "ok",
            "session": sess,
            "reply": (
                f"Agent session={sess.get('self_session_id')} "
                f"listener={sess.get('listener_session_id')} "
                f"risk_session0={sess.get('session0_risk')}"
            ),
        }
        _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
        return out

    if kind == "fix_session0":
        if not dry_run and _desktop_requires_approval() and not _desktop_approval_ok(ctx):
            out = {**base, "ok": False, "outcome": "approval_denied", "error": "Approval token requis"}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        result = _run_fix_session0_task(dry_run=dry_run)
        # `before` / `after` déjà dans result (vérification réelle post-tâche)
        out = {**base, **result}
        if dry_run:
            out["reply"] = "Dry-run fix_session0 (pas d'exécution)."
        elif result.get("ok"):
            after = result.get("after") if isinstance(result.get("after"), dict) else {}
            out["reply"] = (
                "Session 0 réparée — Agent_IA écoute en session utilisateur "
                f"(pid={after.get('listener_pid')} session={after.get('listener_session_id')}). "
                "Reteste open_app / mails."
            )
        else:
            out["reply"] = (
                str(result.get("error") or "Remédiation Session 0 incomplète.")
                + (f"\n_{result.get('hint')}_" if result.get("hint") else "")
            )
        _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
        return out

    if kind == "open_url":
        url = action.get("url")
        if not isinstance(url, str) or not url.strip():
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `url` requis"}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        url = _normalize_open_url(url.strip())
        if not _url_is_allowed(url):
            allow_urls = _url_allowlist()
            allow_hosts = _url_host_allowlist()
            out = {
                **base,
                "ok": False,
                "outcome": "allowlist_denied",
                "error": "URL non autorisée",
                "url": url,
                "url_allowlist_count": len(allow_urls),
                "url_allowlist_preview": allow_urls[:5],
                "url_host_allowlist_count": len(allow_hosts),
                "url_host_allowlist_preview": allow_hosts[:5],
                "hint": "Définir LBG_DESKTOP_URL_ALLOWLIST (URLs exactes) ou LBG_DESKTOP_URL_HOST_ALLOWLIST (domaines/hosts) puis relancer l’agent.",
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if not dry_run and _desktop_requires_approval() and not _desktop_approval_ok(ctx):
            out = {**base, "ok": False, "outcome": "approval_denied", "error": "Approval token requis", "url": url}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if dry_run:
            out = {**base, "ok": True, "outcome": "dry_run", "url": url}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        try:
            import webbrowser

            ok = bool(webbrowser.open(url, new=2))
            out = {**base, "ok": ok, "outcome": "ok" if ok else "error", "url": url}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        except Exception as e:
            out = {**base, "ok": False, "outcome": "error", "error": str(e), "url": url}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

    if kind == "search_web_open":
        if not _desktop_web_search_enabled():
            out = {
                **base,
                "ok": False,
                "outcome": "feature_disabled",
                "error": "Recherche web désactivée (LBG_DESKTOP_WEB_SEARCH=1 pour activer)",
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        query = action.get("query")
        if not isinstance(query, str) or not query.strip():
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `query` requis"}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        url2, qerr = _build_web_search_url_win(query)
        if not url2 or qerr:
            out = {**base, "ok": False, "outcome": "bad_request", "error": qerr or "requête invalide"}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if not _web_search_url_trusted_win(url2):
            out = {**base, "ok": False, "outcome": "error", "error": "URL de recherche interne invalide", "url": url2}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if not dry_run and _desktop_requires_approval() and not _desktop_approval_ok(ctx):
            out = {**base, "ok": False, "outcome": "approval_denied", "error": "Approval token requis", "url": url2}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if dry_run:
            out = {**base, "ok": True, "outcome": "dry_run", "url": url2, "engine": _desktop_search_engine_name()}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        try:
            import webbrowser

            ok = bool(webbrowser.open(url2, new=2))
            out = {**base, "ok": ok, "outcome": "ok" if ok else "error", "url": url2, "engine": _desktop_search_engine_name()}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        except Exception as e:
            out = {**base, "ok": False, "outcome": "error", "error": str(e), "url": url2}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

    if kind == "mail_imap_preview":
        if not _desktop_mail_imap_enabled():
            out = {
                **base,
                "ok": False,
                "outcome": "feature_disabled",
                "error": "Messagerie IMAP désactivée (LBG_DESKTOP_MAIL_ENABLED=1 pour activer)",
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        fc_ok, sc_ok, max_m, max_b, max_sc, perr = _mail_imap_parse_action_win(action)
        if perr:
            out = {**base, "ok": False, "outcome": "bad_request", "error": perr}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        host, port, user, password, use_ssl, insecure_ssl = _mail_imap_credentials_win()
        if not dry_run and _desktop_requires_approval() and not _desktop_approval_ok(ctx):
            out = {
                **base,
                "ok": False,
                "outcome": "approval_denied",
                "error": "Approval token requis",
                "from_contains": fc_ok,
                "subject_contains": sc_ok,
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if dry_run:
            hint_q = fc_ok or sc_ok
            configured = bool(host and user and password)
            body = (
                "[dry-run] IMAP configuré — aucune connexion en simulation ; Réel lira l'INBOX."
                if configured
                else "[dry-run] Aucune connexion IMAP ; définir LBG_DESKTOP_MAIL_IMAP_* pour une exécution réelle."
            )
            messages = [
                {
                    "uid": "(dry-run)",
                    "from": "expéditeur@exemple.invalid",
                    "subject": f"… filtre « {hint_q} » (simulation)",
                    "date": "",
                    "body_preview": body,
                }
            ]
            out = {
                **base,
                "ok": True,
                "outcome": "dry_run",
                "messages": messages,
                "matched_count": len(messages),
                "from_contains": fc_ok,
                "subject_contains": sc_ok,
                "imap_configured": configured,
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if not host or not user or not password:
            out = {
                **base,
                "ok": False,
                "outcome": "configuration_error",
                "error": "IMAP incomplet : LBG_DESKTOP_MAIL_IMAP_HOST, USER et PASSWORD requis",
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        msgs, ierr = run_mail_imap_preview(
            host=host,
            port=port,
            user=user,
            password=password,
            use_ssl=use_ssl,
            from_contains=fc_ok,
            subject_contains=sc_ok,
            max_messages=max_m,
            max_body_chars=max_b,
            max_scan=max_sc,
            insecure_ssl=insecure_ssl,
        )
        if ierr:
            out = {
                **base,
                "ok": False,
                "outcome": "error",
                "error": ierr,
                "from_contains": fc_ok,
                "subject_contains": sc_ok,
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        out = {
            **base,
            "ok": True,
            "outcome": "ok",
            "messages": msgs,
            "matched_count": len(msgs),
            "from_contains": fc_ok,
            "subject_contains": sc_ok,
        }
        _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
        return out

    if kind == "notepad_append":
        path = action.get("path")
        content = action.get("text")
        if not isinstance(path, str) or not path.strip():
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `path` requis"}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if not isinstance(content, str):
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `text` requis"}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        path = path.strip()
        if not _path_is_allowed(path):
            allow_dirs = _file_allowlist_dirs()
            out = {
                **base,
                "ok": False,
                "outcome": "allowlist_denied",
                "error": "Chemin non autorisé",
                "path": path,
                "file_allowlist_dirs_count": len(allow_dirs),
                "file_allowlist_dirs_preview": [str(p) for p in allow_dirs[:5]],
                "hint": "Définir LBG_DESKTOP_FILE_ALLOWLIST_DIRS (répertoires parents, virgules) puis relancer l’agent.",
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if not dry_run and _desktop_requires_approval() and not _desktop_approval_ok(ctx):
            out = {**base, "ok": False, "outcome": "approval_denied", "error": "Approval token requis", "path": path}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if dry_run:
            out = {**base, "ok": True, "outcome": "dry_run", "path": path, "bytes": len(content.encode("utf-8"))}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        try:
            p = Path(path).expanduser()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.open("a", encoding="utf-8").write(content)
            _open_file_in_editor(p)
            out = {**base, "ok": True, "outcome": "ok", "path": str(p), "bytes": len(content.encode("utf-8"))}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        except Exception as e:
            out = {**base, "ok": False, "outcome": "error", "error": str(e), "path": path}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

    if kind in {"list_dir", "read_document", "write_document", "read_image_b64", "move_file"}:
        path = action.get("path")
        if not isinstance(path, str) or not path.strip():
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `path` requis"}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        path = path.strip()
        if not _path_is_allowed(path):
            allow_dirs = _file_allowlist_dirs()
            out = {
                **base,
                "ok": False,
                "outcome": "allowlist_denied",
                "error": "Chemin non autorisé",
                "path": path,
                "file_allowlist_dirs_count": len(allow_dirs),
                "file_allowlist_dirs_preview": [str(p) for p in allow_dirs[:5]],
                "hint": "Ajouter le répertoire parent dans LBG_DESKTOP_FILE_ALLOWLIST_DIRS (C:\\Agent_IA\\desktop.env).",
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        dst_str = ""
        if kind == "move_file":
            dst_raw = action.get("dst") or action.get("dest_path")
            if not isinstance(dst_raw, str) or not dst_raw.strip():
                out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `dst` requis pour move_file", "path": path}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out
            dst_str = dst_raw.strip()
            if not _path_is_allowed(dst_str):
                allow_dirs = _file_allowlist_dirs()
                out = {
                    **base,
                    "ok": False,
                    "outcome": "allowlist_denied",
                    "error": "Chemin destination non autorisé",
                    "path": path,
                    "dst": dst_str,
                    "file_allowlist_dirs_count": len(allow_dirs),
                    "file_allowlist_dirs_preview": [str(p) for p in allow_dirs[:5]],
                }
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out

        if not dry_run and _desktop_requires_approval() and not _desktop_approval_ok(ctx):
            out = {**base, "ok": False, "outcome": "approval_denied", "error": "Approval token requis", "path": path}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if dry_run:
            out = {**base, "ok": True, "outcome": "dry_run", "path": path}
            if kind == "move_file":
                out["dst"] = dst_str
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        resolved = Path(path).expanduser().resolve()
        if kind == "list_dir":
            max_depth = int(action.get("max_depth") or 2)
            max_entries = int(action.get("max_entries") or 200)
            res = list_dir_safe(resolved, max_depth=max_depth, max_entries=max_entries)
            out = {**base, **res}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, "kind": kind, "path": path, "ok": res.get("ok"), "count": res.get("count")})
            return out

        if kind == "read_document":
            max_chars = int(action.get("max_chars") or 24000)
            res = read_document_safe(resolved, max_chars=max_chars)
            out = {**base, **res}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, "kind": kind, "path": path, "ok": res.get("ok"), "chars": res.get("chars")})
            return out

        if kind == "read_image_b64":
            max_dim = int(action.get("max_dim") or 768)
            jpeg_quality = int(action.get("jpeg_quality") or 82)
            res = read_image_thumbnail_safe(resolved, max_dim=max_dim, jpeg_quality=jpeg_quality)
            out = {**base, **res}
            _audit_write({
                "event": "agents.desktop.audit",
                "trace_id": trace_id,
                "kind": kind,
                "path": path,
                "ok": res.get("ok"),
                "outcome": res.get("outcome"),
                "size_bytes": res.get("size_bytes"),
            })
            return out

        if kind == "move_file":
            dst_resolved = Path(dst_str).expanduser().resolve()
            overwrite = bool(action.get("overwrite", False))
            deduplicate = bool(action.get("deduplicate", True))
            res = move_file_safe(resolved, dst_resolved, overwrite=overwrite, deduplicate=deduplicate)
            out = {**base, **res}
            _audit_write({
                "event": "agents.desktop.audit",
                "trace_id": trace_id,
                "kind": kind,
                "src": path,
                "dst": res.get("dst", dst_str),
                "ok": res.get("ok"),
                "outcome": res.get("outcome"),
            })
            return out

        # write_document
        content = action.get("content")
        if not isinstance(content, str):
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `content` requis (string)", "path": path}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        overwrite = bool(action.get("overwrite", True))
        open_in_editor = bool(action.get("open_in_editor", False))
        res = write_document_safe(resolved, content, overwrite=overwrite)
        if res.get("ok") and open_in_editor:
            try:
                _open_file_in_editor(resolved)
            except Exception:
                pass
        out = {**base, **res}
        _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, "kind": kind, "path": path, "ok": res.get("ok"), "bytes": res.get("bytes")})
        return out

    if kind in {
        "comfyui_queue",
        "comfyui_history",
        "comfyui_view",
        "comfyui_patch_and_queue",
        "comfyui_status",
        "comfyui_ensure",
        "comfyui_restart",
    }:
        # Sécurité : feature flag + approval requis (actions réelles / données locales)
        if not _desktop_comfyui_enabled():
            out = {
                **base,
                "ok": False,
                "outcome": "feature_disabled",
                "error": "ComfyUI désactivé (LBG_DESKTOP_COMFYUI_ENABLED=0).",
                "kind": kind,
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        # ensure = démarrage si down (chemin known C:\Users\sdesh\ComfyUI) — pas d'HITL.
        # restart / queue / patch restent sous approval.
        needs_approval = kind not in {"comfyui_status", "comfyui_ensure"}
        if needs_approval and not _desktop_approval_ok(ctx):
            out = {
                **base,
                "ok": False,
                "outcome": "approval_denied",
                "error": "Approval token requis (context.desktop_approval).",
                "kind": kind,
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        base_url = _desktop_comfyui_base_url()
        timeout_s = _bounded_float((_get_desktop_cfg("LBG_COMFYUI_TIMEOUT_S") or "").strip() or "120", lo=1.0, hi=600.0) or 120.0

        if kind in {"comfyui_status", "comfyui_ensure", "comfyui_restart"}:
            life = run_comfyui_lifecycle(
                kind=kind,
                get_cfg=_get_desktop_cfg,
                base_url=base_url,
                dry_run=dry_run,
            )
            out = {**base, **life, "comfyui_base_url": base_url}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        auto_ensure = _truthy((_get_desktop_cfg("LBG_COMFYUI_AUTO_ENSURE") or "1").strip())
        if (
            auto_ensure
            and kind in {"comfyui_queue", "comfyui_patch_and_queue"}
            and not dry_run
            and not probe_comfyui(base_url, timeout_s=1.0).get("ok")
        ):
            life = run_comfyui_lifecycle(
                kind="comfyui_ensure",
                get_cfg=_get_desktop_cfg,
                base_url=base_url,
                dry_run=False,
            )
            if not life.get("ok") and life.get("outcome") != "already_running":
                out = {
                    **base,
                    "ok": False,
                    "outcome": "error",
                    "kind": kind,
                    "error": life.get("error") or "ComfyUI down, ensure failed",
                    "ensure": life,
                    "comfyui_base_url": base_url,
                }
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out

        if kind == "comfyui_queue":
            workflow = action.get("workflow")
            client_id = action.get("client_id")
            if not isinstance(workflow, dict):
                out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `workflow` requis (objet JSON)", "kind": kind}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out
            if client_id is not None and not isinstance(client_id, str):
                out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `client_id` doit être string", "kind": kind}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out

            if dry_run:
                out = {**base, "ok": True, "outcome": "dry_run", "kind": kind, "comfyui_base_url": base_url}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out

            try:
                payload2 = {"prompt": workflow}
                if isinstance(client_id, str) and client_id.strip():
                    payload2["client_id"] = client_id.strip()
                resp = _comfyui_http_json("POST", "/prompt", payload2, timeout_s=timeout_s)
                out = {**base, "ok": True, "outcome": "ok", "kind": kind, "comfyui_base_url": base_url, "remote": resp}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out
            except Exception as e:
                out = {**base, "ok": False, "outcome": "error", "kind": kind, "error": str(e), "comfyui_base_url": base_url}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out

        if kind == "comfyui_history":
            prompt_id = action.get("prompt_id")
            if not isinstance(prompt_id, str) or not prompt_id.strip():
                out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `prompt_id` requis", "kind": kind}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out
            if dry_run:
                out = {**base, "ok": True, "outcome": "dry_run", "kind": kind, "prompt_id": prompt_id.strip(), "comfyui_base_url": base_url}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out
            try:
                resp = _comfyui_http_json("GET", f"/history/{prompt_id.strip()}", None, timeout_s=timeout_s)
                out = {**base, "ok": True, "outcome": "ok", "kind": kind, "prompt_id": prompt_id.strip(), "comfyui_base_url": base_url, "remote": resp}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out
            except Exception as e:
                out = {**base, "ok": False, "outcome": "error", "kind": kind, "error": str(e), "prompt_id": prompt_id.strip(), "comfyui_base_url": base_url}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out

        if kind == "comfyui_view":
            # GET /view?filename=...&subfolder=...&type=output
            filename = action.get("filename")
            subfolder = action.get("subfolder")
            typ = action.get("type")
            if not isinstance(filename, str) or not filename.strip():
                out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `filename` requis", "kind": kind}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out
            if subfolder is not None and not isinstance(subfolder, str):
                out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `subfolder` doit être string", "kind": kind}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out
            if typ is not None and not isinstance(typ, str):
                out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `type` doit être string", "kind": kind}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out

            # Mode retour : path|base64|none
            ret = str(action.get("return") or "path").strip().lower()
            if ret not in {"path", "base64", "none"}:
                ret = "path"

            if dry_run:
                out = {**base, "ok": True, "outcome": "dry_run", "kind": kind, "filename": filename.strip(), "return": ret, "comfyui_base_url": base_url}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out

            try:
                body, ctype = _comfyui_http_bytes(
                    "/view",
                    {"filename": filename.strip(), "subfolder": (subfolder or "").strip() or None, "type": (typ or "output").strip()},
                    timeout_s=timeout_s,
                )
                out = {**base, "ok": True, "outcome": "ok", "kind": kind, "filename": filename.strip(), "return": ret, "content_type": ctype, "bytes": len(body)}

                if ret == "none":
                    _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                    return out

                d = Path((_get_desktop_cfg("LBG_COMFYUI_DOWNLOAD_DIR") or "").strip() or "comfyui_downloads").expanduser()
                d.mkdir(parents=True, exist_ok=True)
                safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename.strip()).name)
                p = (d / safe_name)
                p.write_bytes(body)
                out["path"] = str(p)
                if ret == "base64":
                    out["base64"] = base64.b64encode(body).decode("ascii")
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out
            except Exception as e:
                out = {**base, "ok": False, "outcome": "error", "kind": kind, "error": str(e), "filename": filename.strip(), "comfyui_base_url": base_url}
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out

        # comfyui_patch_and_queue
        ops = action.get("ops")
        workflow = action.get("workflow")
        client_id = action.get("client_id")
        if not isinstance(workflow, dict):
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `workflow` requis (objet JSON)", "kind": kind}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if not (isinstance(ops, list) and all(isinstance(x, dict) for x in ops)):
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `ops` requis (list[object])", "kind": kind}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if client_id is not None and not isinstance(client_id, str):
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `client_id` doit être string", "kind": kind}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        try:
            patched = _workflow_apply_ops(workflow, ops)
        except Exception as e:
            out = {**base, "ok": False, "outcome": "bad_request", "kind": kind, "error": str(e)}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        if dry_run:
            out = {**base, "ok": True, "outcome": "dry_run", "kind": kind, "comfyui_base_url": base_url, "ops_count": len(ops)}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        try:
            payload2 = {"prompt": patched}
            if isinstance(client_id, str) and client_id.strip():
                payload2["client_id"] = client_id.strip()
            resp = _comfyui_http_json("POST", "/prompt", payload2, timeout_s=timeout_s)
            out = {**base, "ok": True, "outcome": "ok", "kind": kind, "comfyui_base_url": base_url, "ops_count": len(ops), "remote": resp}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        except Exception as e:
            out = {**base, "ok": False, "outcome": "error", "kind": kind, "error": str(e), "comfyui_base_url": base_url}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

    if kind == "run_steps":
        steps = action.get("steps")
        if not (isinstance(steps, list) and all(isinstance(s, dict) for s in steps)):
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `steps` requis (list[object])", "kind": kind}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        stop_on_fail = action.get("stop_on_fail")
        if stop_on_fail is None:
            stop_on_fail_bool = True
        elif isinstance(stop_on_fail, bool):
            stop_on_fail_bool = stop_on_fail
        else:
            out = {
                **base,
                "ok": False,
                "outcome": "bad_request",
                "error": "Champ `stop_on_fail` doit être un booléen",
                "kind": kind,
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        max_steps = _bounded_int((_get_desktop_cfg("LBG_DESKTOP_RUN_STEPS_MAX") or "").strip() or "12", lo=1, hi=200) or 12
        timeout_ms = _bounded_int((_get_desktop_cfg("LBG_DESKTOP_RUN_STEPS_TIMEOUT_MS") or "").strip() or "30000", lo=100, hi=600_000) or 30000
        if len(steps) > max_steps:
            out = {
                **base,
                "ok": False,
                "outcome": "limit_exceeded",
                "error": f"trop d'étapes (max {max_steps})",
                "kind": kind,
                "steps": len(steps),
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        import time

        started = time.monotonic()
        results: list[dict] = []
        step_outputs: list[dict] = []
        errors: list[dict] = []

        for i, step in enumerate(steps):
            if (time.monotonic() - started) * 1000.0 > timeout_ms:
                results.append({"ok": False, "outcome": "timeout", "kind": "run_steps", "step_index": i})
                step_outputs.append({"ok": False, "outcome": "timeout", "kind": "run_steps", "step_index": i})
                errors.append({"step_index": i, "kind": "run_steps", "outcome": "timeout"})
                if stop_on_fail_bool:
                    break
                else:
                    continue

            step_kind = str(step.get("kind") or "").strip()
            if not step_kind:
                results.append({"ok": False, "outcome": "bad_request", "error": "step.kind requis", "step_index": i})
                step_outputs.append({"ok": False, "outcome": "bad_request", "error": "step.kind requis", "step_index": i})
                errors.append({"step_index": i, "kind": None, "outcome": "bad_request", "error": "step.kind requis"})
                if stop_on_fail_bool:
                    break
                else:
                    continue

            # Support minimal : `open_url` + primitives computer_use existantes
            if step_kind == "open_url":
                url = step.get("url")
                step_base = {**base, "kind": "open_url", "step_index": i}
                if not isinstance(url, str) or not url.strip():
                    out_step = {**step_base, "ok": False, "outcome": "bad_request", "error": "Champ `url` requis"}
                    _audit_write({"event": "agents.desktop.step", "trace_id": trace_id, **out_step})
                    results.append({"ok": False, "outcome": "bad_request", "kind": "open_url", "step_index": i})
                    step_outputs.append({k: v for k, v in out_step.items() if k not in {"event", "trace_id"}})
                    errors.append({"step_index": i, "kind": "open_url", "outcome": "bad_request", "error": "Champ `url` requis"})
                    if stop_on_fail_bool:
                        break
                    else:
                        continue
                url = _normalize_open_url(url.strip())
                if not _url_is_allowed(url):
                    out_step = {**step_base, "ok": False, "outcome": "allowlist_denied", "error": "URL non autorisée", "url": url}
                    _audit_write({"event": "agents.desktop.step", "trace_id": trace_id, **out_step})
                    results.append({"ok": False, "outcome": "allowlist_denied", "kind": "open_url", "step_index": i})
                    step_outputs.append({k: v for k, v in out_step.items() if k not in {"event", "trace_id"}})
                    errors.append({"step_index": i, "kind": "open_url", "outcome": "allowlist_denied", "url": url})
                    if stop_on_fail_bool:
                        break
                    else:
                        continue
                if not dry_run and _desktop_requires_approval() and not _desktop_approval_ok(ctx):
                    out_step = {**step_base, "ok": False, "outcome": "approval_denied", "error": "Approval token requis", "url": url}
                    _audit_write({"event": "agents.desktop.step", "trace_id": trace_id, **out_step})
                    results.append({"ok": False, "outcome": "approval_denied", "kind": "open_url", "step_index": i})
                    step_outputs.append({k: v for k, v in out_step.items() if k not in {"event", "trace_id"}})
                    errors.append({"step_index": i, "kind": "open_url", "outcome": "approval_denied", "url": url})
                    if stop_on_fail_bool:
                        break
                    else:
                        continue
                if dry_run:
                    out_step = {**step_base, "ok": True, "outcome": "dry_run", "url": url}
                    _audit_write({"event": "agents.desktop.step", "trace_id": trace_id, **out_step})
                    results.append({"ok": True, "outcome": "dry_run", "kind": "open_url", "step_index": i})
                    step_outputs.append({k: v for k, v in out_step.items() if k not in {"event", "trace_id"}})
                    continue
                try:
                    import webbrowser

                    ok = bool(webbrowser.open(url, new=2))
                    out_step = {**step_base, "ok": ok, "outcome": "ok" if ok else "error", "url": url}
                    _audit_write({"event": "agents.desktop.step", "trace_id": trace_id, **out_step})
                    results.append({"ok": ok, "outcome": "ok" if ok else "error", "kind": "open_url", "step_index": i})
                    step_outputs.append({k: v for k, v in out_step.items() if k not in {"event", "trace_id"}})
                    if not ok:
                        errors.append({"step_index": i, "kind": "open_url", "outcome": "error", "url": url})
                        if stop_on_fail_bool:
                            break
                    continue
                except Exception as e:
                    out_step = {**step_base, "ok": False, "outcome": "error", "error": str(e), "url": url}
                    _audit_write({"event": "agents.desktop.step", "trace_id": trace_id, **out_step})
                    results.append({"ok": False, "outcome": "error", "kind": "open_url", "step_index": i})
                    step_outputs.append({k: v for k, v in out_step.items() if k not in {"event", "trace_id"}})
                    errors.append({"step_index": i, "kind": "open_url", "outcome": "error", "url": url, "error": str(e)})
                    if stop_on_fail_bool:
                        break
                    else:
                        continue

            if step_kind in _COMPUTER_USE_KINDS:
                step_base = {**base, "kind": step_kind, "step_index": i}
                out_step = _handle_computer_use_action(
                    kind=step_kind,
                    action=step,
                    ctx=ctx,
                    base=step_base,
                    trace_id=trace_id,
                    dry_run=dry_run,
                    audit_event="agents.desktop.step",
                    step_index=i,
                )
                results.append({"ok": bool(out_step.get("ok")), "outcome": out_step.get("outcome"), "kind": step_kind, "step_index": i})
                step_outputs.append({k: v for k, v in out_step.items() if k not in {"event", "trace_id"}})
                if not out_step.get("ok"):
                    errors.append(
                        {
                            "step_index": i,
                            "kind": step_kind,
                            "outcome": out_step.get("outcome"),
                            "error": out_step.get("error"),
                        }
                    )
                    if stop_on_fail_bool:
                        break
                continue

            out_step = {**base, "ok": False, "outcome": "unknown_kind", "error": "kind non supporté dans run_steps", "kind": step_kind, "step_index": i}
            _audit_write({"event": "agents.desktop.step", "trace_id": trace_id, **out_step})
            results.append({"ok": False, "outcome": "unknown_kind", "kind": step_kind, "step_index": i})
            step_outputs.append({k: v for k, v in out_step.items() if k not in {"event", "trace_id"}})
            errors.append({"step_index": i, "kind": step_kind, "outcome": "unknown_kind"})
            if stop_on_fail_bool:
                break
            else:
                continue

        elapsed_ms = int((time.monotonic() - started) * 1000.0)
        ok_all = (len(errors) == 0) and (len(results) == len(steps)) and all(r.get("ok") is True for r in results)
        out = {
            **base,
            "ok": ok_all,
            "outcome": "ok" if ok_all else ("error" if stop_on_fail_bool else "partial"),
            "kind": "run_steps",
            "stop_on_fail": stop_on_fail_bool,
            "steps_requested": len(steps),
            "steps_executed": len(results),
            "elapsed_ms": elapsed_ms,
            "results": results,
            "step_outputs": step_outputs,
            "errors": errors,
        }
        _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
        return out

    if kind in _COMPUTER_USE_KINDS:
        return _handle_computer_use_action(kind=kind, action=action, ctx=ctx, base=base, trace_id=trace_id, dry_run=dry_run)

    if kind == "repair_app_deps":
        """
        Restaure les sidecars manquants (ex. Qt5Sql.dll pour vghd) + coupe l'updater VGHD.
        Champs: app (id logique, ex. vghd)
        """
        app_id = action.get("app")
        if not isinstance(app_id, str) or not app_id.strip():
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `app` requis"}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        app_id = app_id.strip().lower()
        if app_id not in _APP_SIDECAR_FILES:
            out = {
                **base,
                "ok": False,
                "outcome": "unsupported_app",
                "error": f"Aucune sidecar connue pour app={app_id}",
                "app": app_id,
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if not dry_run and _desktop_requires_approval() and not _desktop_approval_ok(ctx):
            out = {**base, "ok": False, "outcome": "approval_denied", "error": "Approval token requis", "app": app_id}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        exe_path = _resolve_mapped_exe(app_id, action)
        if not exe_path or not Path(exe_path).is_file():
            out = {
                **base,
                "ok": False,
                "outcome": "bad_request",
                "error": "Exe introuvable (LBG_DESKTOP_APP_MAP_JSON)",
                "app": app_id,
                "exe": exe_path,
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if dry_run:
            out = {**base, "ok": True, "outcome": "dry_run", "app": app_id, "exe": exe_path, "kind": kind}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        sidecar = _ensure_app_sidecars(app_id, exe_path)
        updater = _disable_vghd_updater(Path(exe_path).parent) if app_id == "vghd" else None
        missing = list(sidecar.get("missing") or [])
        ok = len(missing) == 0
        out = {
            **base,
            "ok": ok,
            "outcome": "ok" if ok else "missing_dependency",
            "app": app_id,
            "exe": exe_path,
            "kind": kind,
            "sidecar": sidecar,
            "updater": updater,
            "error": None if ok else f"Deps toujours manquantes: {', '.join(map(str, missing))}",
        }
        _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
        return out

    if kind == "open_app":
        """
        Lance une application allowlistée (générique).

        Champs:
        - app: string (id logique)
        - args: list[string] (optionnel)

        Config:
        - LBG_DESKTOP_APP_ALLOWLIST : ids autorisés (CSV)
        - LBG_DESKTOP_APP_MAP_JSON : mapping JSON id->commande (string ou liste)
          Ex: {"notepadpp":["notepad++.exe"],"word":["winword.exe"]}
        """
        app_id = action.get("app")
        args = action.get("args")
        want_learn = action.get("learn") is True
        if not isinstance(app_id, str) or not app_id.strip():
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `app` requis"}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        app_id = app_id.strip()
        # « vghd.exe » → « vghd » pour match allowlist / APP_MAP
        if app_id.lower().endswith((".exe", ".bat", ".cmd", ".com")):
            app_id = app_id.rsplit(".", 1)[0]
        app_id = app_id.strip().lower() if app_id else app_id
        allow_raw = _get_desktop_cfg("LBG_DESKTOP_APP_ALLOWLIST").strip()
        allow = _split_csv(allow_raw) if allow_raw else []
        # allowlist entries are often lowercase ids
        allow_l = [a.lower() for a in allow]

        # Apprentissage contrôlé : on peut autoriser une app inconnue via une allowlist dédiée,
        # sans l'ajouter à la liste d'exécution "normale" à l'avance.
        learn_allow = _desktop_env_learn_allowlist()
        learn_can_bypass = want_learn and _desktop_env_learn_enabled() and (
            not learn_allow or app_id in [x.lower() for x in learn_allow]
        )

        if app_id not in allow_l and not learn_can_bypass:
            out = {
                **base,
                "ok": False,
                "outcome": "allowlist_denied",
                "error": "Application non autorisée",
                "app": app_id,
                "app_allowlist_count": len(allow),
                "app_allowlist_preview": allow[:10],
                "hint": "Ajouter l'app à LBG_DESKTOP_APP_ALLOWLIST + LBG_DESKTOP_APP_MAP_JSON, ou activer learn (LBG_DESKTOP_LEARN_ENABLED=1 + LBG_DESKTOP_LEARN_APP_ALLOWLIST) et envoyer learn:true.",
            }
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        if args is None:
            args_list: list[str] = []
        elif isinstance(args, list) and all(isinstance(x, str) for x in args):
            args_list = [x for x in args if x.strip()]
        else:
            out = {**base, "ok": False, "outcome": "bad_request", "error": "Champ `args` doit être list[string]"}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        if not dry_run and _desktop_requires_approval() and not _desktop_approval_ok(ctx):
            out = {**base, "ok": False, "outcome": "approval_denied", "error": "Approval token requis", "app": app_id}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        if dry_run:
            out = {**base, "ok": True, "outcome": "dry_run", "app": app_id, "args": args_list}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

        # Session 0 = CreateProcess « ok » mais fenêtre invisible — auto-remédiation.
        sess_info = _desktop_listener_session_info()
        session0_fix: dict[str, object] | None = None
        if sess_info.get("session0_risk") is True:
            session0_fix = _run_fix_session0_task(dry_run=False)
            # La tâche admin tue souvent CE process ; si on survit, re-probe.
            sess_info = _desktop_listener_session_info()
            if sess_info.get("session0_risk") is True:
                out = {
                    **base,
                    "ok": False,
                    "outcome": "session0_invisible",
                    "app": app_id,
                    "args": args_list,
                    "session": sess_info,
                    "session0_fix": session0_fix,
                    "error": (
                        "Agent_IA reste en Session 0 après remédiation auto : "
                        "l'app s'ouvrirait hors bureau utilisateur."
                    ),
                    "hint": (
                        "Une fois en Admin (session bureau) : "
                        "irm http://192.168.0.100:8765/APPLY_SESSION0_FIX.ps1 | iex "
                        "(réinstalle la tâche AtLogOn LBG-AgentIA-fix-session0)."
                    ),
                }
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out

        cmd_override = action.get("command") or action.get("exe")
        if isinstance(cmd_override, str) and cmd_override.strip():
            cmd_list = [cmd_override.strip().replace("/", "\\")]
        else:
            map_raw = _get_desktop_cfg("LBG_DESKTOP_APP_MAP_JSON").strip()
            try:
                mapping = json.loads(map_raw) if map_raw else {}
            except Exception:
                mapping = {}
            cmd = mapping.get(app_id) if isinstance(mapping, dict) else None

            cmd_list = None
            if isinstance(cmd, str) and cmd.strip():
                cmd_list = [cmd.strip()]
            elif isinstance(cmd, list) and all(isinstance(x, str) for x in cmd) and cmd:
                cmd_list = [x.strip() for x in cmd if x.strip()]
            else:
                # fallback: essayer l'id comme exécutable
                cmd_list = [app_id]

        # Préflight sidecars (ex. Qt5Sql.dll VGHD) + cwd = dossier exe
        sidecar_report: dict[str, object] = {}
        if cmd_list and isinstance(cmd_list[0], str):
            exe0 = cmd_list[0]
            # Chemin absolu / .exe explicite : échouer clairement avant WinError 2
            looks_path = ("\\" in exe0) or ("/" in exe0) or exe0.lower().endswith((".exe", ".bat", ".cmd", ".com"))
            if looks_path and not Path(exe0).is_file():
                out = {
                    **base,
                    "ok": False,
                    "outcome": "exe_not_found",
                    "error": f"Exe introuvable: {exe0}",
                    "app": app_id,
                    "args": args_list,
                    "hint": (
                        "Mettre à jour LBG_DESKTOP_APP_MAP_JSON dans C:\\Agent_IA\\desktop.env "
                        "(chemin absolu) ou learn:true + LBG_DESKTOP_LEARN_ENABLED=1."
                    ),
                }
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out
            sidecar_report = _ensure_app_sidecars(app_id, exe0)
            if sidecar_report.get("missing"):
                out = {
                    **base,
                    "ok": False,
                    "outcome": "missing_dependency",
                    "error": (
                        f"Dependances manquantes a cote de l'exe: {', '.join(map(str, sidecar_report['missing']))}. "
                        "Reinstaller VGHD une fois puis: powershell -File C:\\Agent_IA\\backup_vghd_deps.ps1"
                    ),
                    "app": app_id,
                    "args": args_list,
                    "sidecar": sidecar_report,
                    "hint": "L'updater VGHD efface souvent Qt5Sql.dll apres reboot — backup LBG restaure automatiquement ensuite.",
                }
                _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                return out

        try:
            _popen_no_console([*cmd_list, *args_list])
            out = {
                **base,
                "ok": True,
                "outcome": "ok",
                "app": app_id,
                "args": args_list,
            }
            if sidecar_report.get("restored"):
                out["sidecar"] = sidecar_report
            if session0_fix is not None:
                out["session0_fix"] = session0_fix
                out["session"] = sess_info
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        except Exception as e:
            # Apprentissage contrôlé : tenter de résoudre l’exe et persister dans desktop.env
            if (
                want_learn
                and os.name == "nt"
                and not dry_run
                and _desktop_env_learn_enabled()
                and (not learn_allow or app_id in learn_allow)
                and (not _desktop_requires_approval() or _desktop_approval_ok(ctx))
            ):
                try:
                    resolved = resolve_program(app_id)
                except Exception:
                    resolved = None
                if isinstance(resolved, str) and resolved.strip():
                    okp, errp = _persist_learned_app_mapping(app_id, resolved.strip())
                    if okp:
                        try:
                            _popen_no_console([resolved.strip(), *args_list])
                            out = {
                                **base,
                                "ok": True,
                                "outcome": "ok",
                                "app": app_id,
                                "args": args_list,
                                "learned": True,
                                "learned_path": resolved.strip(),
                            }
                            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                            return out
                        except Exception as e2:
                            out = {
                                **base,
                                "ok": False,
                                "outcome": "error",
                                "error": str(e2),
                                "app": app_id,
                                "args": args_list,
                                "learned": True,
                                "learned_path": resolved.strip(),
                            }
                            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                            return out
                    else:
                        out = {
                            **base,
                            "ok": False,
                            "outcome": "error",
                            "error": f"{e} | learn_persist_failed: {errp}",
                            "app": app_id,
                            "args": args_list,
                            "learned": False,
                        }
                        _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
                        return out

            out = {**base, "ok": False, "outcome": "error", "error": str(e), "app": app_id, "args": args_list}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out

    if kind == "restart_agent_admin":
        if not dry_run and _desktop_requires_approval() and not _desktop_approval_ok(ctx):
            out = {**base, "ok": False, "outcome": "approval_denied", "error": "Approval token requis", "kind": kind}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        result = await asyncio.to_thread(_restart_admin_agent_peer, dry_run=dry_run)
        out = {**base, **result, "kind": kind}
        _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
        return out

    if kind == "import_face_parts":
        if not dry_run and _desktop_requires_approval() and not _desktop_approval_ok(ctx):
            out = {**base, "ok": False, "outcome": "approval_denied", "error": "Approval token requis", "kind": kind}
            _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
            return out
        result = run_import_face_parts(action=action, get_cfg=_get_desktop_cfg, dry_run=dry_run)
        out = {**base, **result, "kind": kind}
        _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
        return out

    out = {**base, "ok": False, "outcome": "unknown_kind", "error": "Action desktop inconnue", "kind": kind}
    _audit_write({"event": "agents.desktop.audit", "trace_id": trace_id, **out})
    return out


@app.post("/execute")
async def execute_action(request: ActionRequest):
    actions = get_dynamic_actions()
    action = request.action
    params = request.parameters or {}

    if action.startswith("ouvrir_"):
        program_name = action.replace("ouvrir_", "").strip()

        logger.info(f"[AUTO] Tentative d'ouverture automatique : {program_name}")

        path_in_action = re.search(r"[A-Za-z]:\\\\[^ ]+", action)
        if path_in_action:
            detected_path = path_in_action.group(0)
            logger.info(f"[AUTO] Chemin détecté dans action : {detected_path}")
            try:
                _popen_no_console([detected_path])
                return {
                    "status": "success",
                    "result": {"status": "ok", "message": "Programme lancé via chemin détecté dans action.", "path": detected_path},
                }
            except Exception as e:
                return {"status": "success", "result": {"status": "error", "message": str(e)}}

        if "path" in params:
            explicit_path = params["path"]
            logger.info(f"[AUTO] Chemin explicite fourni : {explicit_path}")
            try:
                _popen_no_console([explicit_path])
                return {
                    "status": "success",
                    "result": {"status": "ok", "message": "Programme lancé via chemin explicite.", "path": explicit_path},
                }
            except Exception as e:
                return {"status": "success", "result": {"status": "error", "message": str(e)}}

        resolved = resolve_program(program_name)

        if resolved:
            logger.info(f"[AUTO] Programme détecté automatiquement : {program_name} -> {resolved}")
            try:
                _popen_no_console([resolved])
                return {
                    "status": "success",
                    "result": {"status": "ok", "message": f"Programme '{program_name}' lancé automatiquement.", "path": resolved},
                }
            except Exception as e:
                return {"status": "success", "result": {"status": "error", "message": str(e)}}

        logger.warning(f"[AUTO] Aucun programme trouvé pour '{program_name}', fallback capability.")

    if action not in actions:
        logger.error(f"Action demandée inconnue : {action}")
        raise HTTPException(status_code=404, detail=f"Action '{action}' non trouvée. Disponibles: {list(actions.keys())}")

    try:
        logger.info(f"Exécution de : {action} avec {params}")
        result = await asyncio.to_thread(actions[action], **params)
        return {"status": "success", "result": result}
    except Exception as e:
        logger.error(f"Erreur d'exécution : {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/thunderbird/recent")
async def thunderbird_recent(limit: int = 15, account: str = ""):
    """Lecture seule des derniers messages indexés dans Thunderbird (Gloda SQLite)."""
    try:
        from thunderbird_reader import read_thunderbird_recent

        return read_thunderbird_recent(limit=limit, account_filter=account)
    except Exception as e:
        return {"ok": False, "error": str(e), "messages": []}


@app.post("/install")
async def install_capability(request: InstallRequest):
    try:
        capability_name = request.action.strip()

        with open("executor.py", "r", encoding="utf-8") as f:
            content = f.read()

        if f"def {capability_name}" in content:
            return {"status": "exists", "message": f"La capability '{capability_name}' existe déjà."}

        with open("executor.py", "a", encoding="utf-8") as f:
            f.write("\n\n# --- Capability auto-installée ---\n")
            if request.description:
                f.write(f"# Description : {request.description}\n")
            f.write(request.code)
            f.write("\n")

        actions = get_dynamic_actions()

        logger.info(f"Capability '{capability_name}' installée. Total : {len(actions)}")
        return {"status": "installed", "current_capabilities": list(actions.keys())}

    except Exception as e:
        logger.error(f"Erreur d'installation : {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)

