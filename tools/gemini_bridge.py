#!/usr/bin/env python3
"""Pont léger Gemini (lecture seule) pour Gladys et le serveur MCP Claude Code.

Backends supportés (en mode `auto`) :
1. `api` : API REST Google Gemini (`generateContent`) si `GEMINI_API_KEY` ou
   `GOOGLE_API_KEY` est configuré (env ou `~/.config/lbg/gemini.env`).
   Supporte le grounding Google Search et l'analyse YouTube native (`fileData`).
2. `cli` : Gemini CLI officiel (`gemini -p ... -o json --approval-mode plan --skip-trust`).
3. `agy` : Fallback lecture seule via Antigravity CLI (`agy -p ... --mode plan
   --disable-slash-commands --output-format json`) si `cli` requiert une auth.

Aucune nouvelle dépendance pip : stdlib + `httpx`.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

import httpx

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
OPTIONAL_ENV_PATH = Path.home() / ".config" / "lbg" / "gemini.env"
ALLOWED_ENV_KEYS = frozenset(
    {
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "LBG_GEMINI_MODEL",
        "LBG_GEMINI_BIN",
        "LBG_AGY_BIN",
    }
)
ALLOWED_BACKENDS = frozenset({"auto", "api", "cli", "agy"})
_API_FALLBACK_STATUS_CODES = frozenset({401, 402, 403, 429})
ALLOWED_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
IMAGE_MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
MAX_CONTEXT_FILES = 3
MAX_TEXT_FILE_CHARS = 40_000
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_TRANSCRIPT_CHARS = 30_000

DEFAULT_YOUTUBE_QUESTION = (
    "Analyse cette vidéo YouTube de façon structurée et concise (français) : "
    "1) Résumé en 3 points clés, "
    "2) Outils/stack/techniques cités, "
    "3) Pertinence concrète pour LBG Studios (O1 Compagnon/Gladys, O2 Godot MMO, O3 Agents IA), "
    "4) Recommandation actionnable ou à ignorer."
)

_YOUTUBE_URL_RE = re.compile(
    r"^https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?v=|shorts/|embed/|live/)|youtu\.be/)[\w-]{6,}",
    re.IGNORECASE,
)

_SECRET_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"), "[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"), "[REDACTED]"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{12,}\b"), "[REDACTED]"),
    (re.compile(r"(?i)\b((?:Authorization\s*:\s*)?Bearer\s+)([A-Za-z0-9._\-+/=]{12,})"), r"\1[REDACTED]"),
    (
        re.compile(r"(?i)((?:x-goog-api-key|api[_-]?key|key|token|secret|password)[\"']?\s*[:=]\s*[\"']?)([A-Za-z0-9_\-./+=]{8,})"),
        r"\1[REDACTED]",
    ),
)

_SENSITIVE_NAME_TOKENS = ("secret", "token", "credential")


def _load_optional_env_file(env_path: Path | None = None) -> None:
    """Charge les clés allowlistées depuis `~/.config/lbg/gemini.env` sans écraser `os.environ`."""
    target = env_path or OPTIONAL_ENV_PATH
    if not target.is_file():
        return
    try:
        content = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, val = line.split("=", 1)
        key = key.strip()
        if key not in ALLOWED_ENV_KEYS or os.environ.get(key):
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if val:
            os.environ[key] = val


def _get_api_key() -> str:
    _load_optional_env_file()
    return (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()


def _get_default_model(model: str = "") -> str:
    _load_optional_env_file()
    return (model or os.getenv("LBG_GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()


def _clamp_timeout(timeout_s: int, default: int = 120) -> int:
    try:
        val = int(timeout_s or default)
    except (TypeError, ValueError):
        val = default
    return max(10, min(val, 300))


def _resolve_workspace(workspace: Path | None = None) -> Path:
    if workspace is not None:
        return Path(workspace).resolve()
    env_root = (os.getenv("LBG_WORKSPACE_ROOT") or "").strip()
    if env_root:
        return Path(env_root).resolve()
    return Path(__file__).resolve().parent.parent


def _resolve_gemini_bin() -> str | None:
    _load_optional_env_file()
    env_bin = (os.getenv("LBG_GEMINI_BIN") or "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    mise_bin = (
        Path.home()
        / ".local"
        / "share"
        / "mise"
        / "installs"
        / "gemini"
        / "latest"
        / "node_modules"
        / ".bin"
        / "gemini"
    )
    if mise_bin.is_file():
        return str(mise_bin)
    return shutil.which("gemini")


def _resolve_agy_bin() -> str | None:
    _load_optional_env_file()
    env_bin = (os.getenv("LBG_AGY_BIN") or "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    home_bin = Path.home() / ".gemini" / "bin" / "agy"
    if home_bin.is_file():
        return str(home_bin)
    return shutil.which("agy")


def _detect_gemini_oauth() -> bool:
    gemini_dir = Path.home() / ".gemini"
    for name in ("oauth_creds.json", "google_accounts.json"):
        if (gemini_dir / name).is_file():
            return True
    settings_path = gemini_dir / "settings.json"
    if settings_path.is_file():
        try:
            data = json.loads(settings_path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            return False
        if isinstance(data, dict):
            sec = data.get("security")
            if isinstance(sec, dict):
                auth = sec.get("auth")
                if isinstance(auth, dict) and auth.get("selectedType"):
                    return True
            if data.get("selectedAuthType"):
                return True
    return False


def _redact_secrets(text: str) -> str:
    cleaned = text or ""
    for pattern, repl in _SECRET_REDACTION_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
    return cleaned


def _validate_youtube_url(url: str) -> str | None:
    candidate = (url or "").strip()
    if not candidate:
        return None
    if not _YOUTUBE_URL_RE.match(candidate):
        return None
    return candidate


def _is_sensitive_filename(path: Path) -> bool:
    name_low = path.name.lower()
    if name_low == ".env" or name_low.startswith(".env."):
        return True
    if name_low.startswith(("oauth", "id_rsa")):
        return True
    if path.suffix.lower() in (".key", ".pem"):
        return True
    return any(tok in name_low for tok in _SENSITIVE_NAME_TOKENS)


def _read_safe_context_files(
    files: list[str] | None,
    workspace: Path,
    *,
    max_files: int = MAX_CONTEXT_FILES,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Lit jusqu'à `max_files` fichiers bornés et sûrs à l'intérieur du workspace."""
    if not files:
        return [], []
    ws = workspace.resolve()
    loaded: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []

    for raw in files:
        if len(loaded) >= max_files:
            skipped.append({"path": str(raw), "reason": f"limite {max_files} fichiers atteinte"})
            continue
        rel = str(raw or "").strip()
        if not rel:
            continue
        cand = Path(rel)
        if not cand.is_absolute():
            cand = ws / cand
        try:
            resolved = cand.resolve()
        except OSError as exc:
            skipped.append({"path": rel, "reason": f"chemin invalide: {exc}"})
            continue

        try:
            rel_display = str(resolved.relative_to(ws))
        except ValueError:
            skipped.append({"path": rel, "reason": "hors workspace interdit"})
            continue

        if _is_sensitive_filename(resolved):
            skipped.append({"path": rel_display, "reason": "fichier sensible bloqué"})
            continue
        if not resolved.is_file():
            skipped.append({"path": rel_display, "reason": "fichier introuvable"})
            continue

        ext = resolved.suffix.lower()
        if ext in ALLOWED_IMAGE_EXTS:
            try:
                raw_bytes = resolved.read_bytes()
            except OSError as exc:
                skipped.append({"path": rel_display, "reason": f"lecture impossible: {exc}"})
                continue
            if len(raw_bytes) > MAX_IMAGE_BYTES:
                skipped.append({"path": rel_display, "reason": f"image > {MAX_IMAGE_BYTES // (1024 * 1024)} Mo"})
                continue
            loaded.append(
                {
                    "kind": "image",
                    "path": rel_display,
                    "mime_type": IMAGE_MIME_MAP[ext],
                    "data_b64": base64.b64encode(raw_bytes).decode("ascii"),
                    "bytes": len(raw_bytes),
                }
            )
            continue

        try:
            text = resolved.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            skipped.append({"path": rel_display, "reason": f"lecture impossible: {exc}"})
            continue
        truncated = len(text) > MAX_TEXT_FILE_CHARS
        if truncated:
            text = text[:MAX_TEXT_FILE_CHARS]
        loaded.append(
            {
                "kind": "text",
                "path": rel_display,
                "content": _redact_secrets(text),
                "truncated": truncated,
            }
        )

    return loaded, skipped


def _append_text_files_to_prompt(prompt: str, context_files: list[dict[str, Any]]) -> str:
    blocks = [prompt.strip()]
    for item in context_files:
        if item["kind"] == "text":
            suffix = " [TRONQUÉ]" if item.get("truncated") else ""
            blocks.append(f"\n--- Fichier: {item['path']}{suffix} ---\n{item['content']}")
        elif item["kind"] == "image":
            blocks.append(f"\n[Image jointe non envoyée au backend texte : {item['path']}]")
    return "\n".join(blocks).strip()


def _clean_vtt_text(vtt_content: str, *, max_chars: int = MAX_TRANSCRIPT_CHARS) -> str:
    """Nettoie un fichier de sous-titres WebVTT (supprime headers, timestamps, tags, doublons)."""
    if not vtt_content:
        return ""
    lines_out: list[str] = []
    seen_recent: list[str] = []
    tag_re = re.compile(r"<[^>]+>")
    ts_re = re.compile(r"^\d{2}:\d{2}(?::\d{2})?\.\d{3}\s*-->\s*\d{2}:\d{2}(?::\d{2})?\.\d{3}")
    cue_id_re = re.compile(r"^\d+$")

    for raw_line in vtt_content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE", "STYLE", "REGION")):
            continue
        if ts_re.match(line) or cue_id_re.match(line):
            continue
        line = tag_re.sub("", line).strip()
        if not line:
            continue
        if seen_recent and line == seen_recent[-1]:
            continue
        # Déduplication glissante pour les sous-titres auto-générés YouTube
        if line in seen_recent[-3:]:
            continue
        lines_out.append(line)
        seen_recent.append(line)
        if len(seen_recent) > 6:
            seen_recent.pop(0)

    joined = re.sub(r"\s+", " ", " ".join(lines_out)).strip()
    if len(joined) > max_chars:
        return joined[:max_chars] + " [TRONQUÉ]"
    return joined


def _strip_cli_noise(text: str) -> str:
    lines = [
        ln
        for ln in (text or "").splitlines()
        if not ln.startswith("Approval mode overridden to ")
    ]
    return "\n".join(lines).strip()


def _parse_json_output(raw: str) -> dict[str, Any] | None:
    text = (raw or "").strip()
    if not text:
        return None
    candidates = [text]
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(text[first_brace : last_brace + 1])
    for cand in candidates:
        try:
            obj = json.loads(cand)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    return None


def _extract_api_text_and_sources(data: dict[str, Any]) -> tuple[str, list[dict[str, str]]]:
    texts: list[str] = []
    sources: list[dict[str, str]] = []
    seen_uris: set[str] = set()

    candidates = data.get("candidates")
    if isinstance(candidates, list):
        for cand in candidates:
            if not isinstance(cand, dict):
                continue
            content = cand.get("content")
            if isinstance(content, dict):
                parts = content.get("parts")
                if isinstance(parts, list):
                    for part in parts:
                        if isinstance(part, dict) and isinstance(part.get("text"), str):
                            texts.append(part["text"])
            grounding_meta = cand.get("groundingMetadata")
            if isinstance(grounding_meta, dict):
                chunks = grounding_meta.get("groundingChunks")
                if isinstance(chunks, list):
                    for chunk in chunks:
                        if not isinstance(chunk, dict):
                            continue
                        web = chunk.get("web")
                        if not isinstance(web, dict):
                            continue
                        uri = str(web.get("uri") or "").strip()
                        title = str(web.get("title") or "").strip()
                        if uri and uri not in seen_uris:
                            seen_uris.add(uri)
                            sources.append({"title": title, "uri": uri})

    return "\n".join(t for t in texts if t).strip(), sources


async def _run_subprocess_bounded(
    cmd: list[str],
    *,
    cwd: Path,
    timeout_s: int,
) -> tuple[int | None, str, str, bool]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        await proc.wait()
        return None, "", f"Timeout après {timeout_s} s", True
    stdout_s = stdout_b.decode("utf-8", errors="replace")
    stderr_s = stderr_b.decode("utf-8", errors="replace")
    return proc.returncode, stdout_s, stderr_s, False


async def _call_gemini_api(
    parts: list[dict[str, Any]],
    *,
    model: str,
    grounding: bool,
    timeout_s: int,
) -> dict[str, Any]:
    api_key = _get_api_key()
    if not api_key:
        return {
            "ok": False,
            "auth_required": True,
            "backend_used": "gemini_api",
            "error": "GEMINI_API_KEY / GOOGLE_API_KEY absent.",
        }

    url = f"{GEMINI_API_BASE}/{model}:generateContent"
    payload: dict[str, Any] = {"contents": [{"parts": parts}]}
    if grounding:
        payload["tools"] = [{"google_search": {}}]
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    try:
        async with httpx.AsyncClient(timeout=float(timeout_s)) as client:
            resp = await client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException:
        return {
            "ok": False,
            "backend_used": "gemini_api",
            "model": model,
            "error": f"Timeout API Gemini après {timeout_s} s",
        }
    except Exception as exc:
        return {
            "ok": False,
            "backend_used": "gemini_api",
            "model": model,
            "error": _redact_secrets(f"Erreur réseau API Gemini : {type(exc).__name__}: {exc}"),
        }

    if resp.status_code != 200:
        err_body = _redact_secrets(resp.text[:600])
        auth_req = resp.status_code in (401, 403)
        return {
            "ok": False,
            "auth_required": auth_req,
            "quota_or_billing_error": resp.status_code in (402, 429),
            "backend_used": "gemini_api",
            "model": model,
            "status_code": resp.status_code,
            "error": f"API Gemini HTTP {resp.status_code} : {err_body}",
        }

    try:
        data = resp.json()
    except json.JSONDecodeError as exc:
        return {
            "ok": False,
            "backend_used": "gemini_api",
            "model": model,
            "error": f"Réponse JSON API Gemini invalide : {exc}",
        }

    text, sources = _extract_api_text_and_sources(data if isinstance(data, dict) else {})
    return {
        "ok": True,
        "backend_used": "gemini_api",
        "model": model,
        "text": _redact_secrets(text),
        "sources": sources,
    }


async def _call_gemini_cli(
    prompt: str,
    *,
    model: str,
    timeout_s: int,
    workspace: Path,
) -> dict[str, Any]:
    gemini_bin = _resolve_gemini_bin()
    if not gemini_bin:
        return {
            "ok": False,
            "backend_used": "gemini_cli",
            "error": "Binaire `gemini` introuvable.",
        }

    cmd = [gemini_bin, "-p", prompt, "-o", "json", "--approval-mode", "plan", "--skip-trust"]
    if model:
        cmd.extend(["-m", model])

    rc, stdout_s, stderr_s, timed_out = await _run_subprocess_bounded(cmd, cwd=workspace, timeout_s=timeout_s)
    if timed_out:
        return {
            "ok": False,
            "backend_used": "gemini_cli",
            "error": f"Timeout Gemini CLI après {timeout_s} s",
        }

    combined = f"{stdout_s}\n{stderr_s}"
    parsed = _parse_json_output(stdout_s)
    auth_error = rc == 41 or "Please set an Auth method" in combined
    if parsed and isinstance(parsed.get("error"), dict):
        err_msg = str(parsed["error"].get("message") or "")
        err_code = parsed["error"].get("code")
        if err_code == 41 or "Auth method" in err_msg:
            auth_error = True

    if auth_error:
        return {
            "ok": False,
            "auth_required": True,
            "returncode": rc,
            "backend_used": "gemini_cli",
            "error": _redact_secrets("Gemini CLI non authentifié (code 41)."),
        }

    if rc != 0:
        err_text = _strip_cli_noise(stderr_s) or _strip_cli_noise(stdout_s) or f"Exit code {rc}"
        return {
            "ok": False,
            "returncode": rc,
            "backend_used": "gemini_cli",
            "error": _redact_secrets(err_text[:600]),
        }

    if parsed is not None:
        resp_text = parsed.get("response") or parsed.get("output") or parsed.get("text") or ""
        if isinstance(resp_text, (dict, list)):
            resp_text = json.dumps(resp_text, ensure_ascii=False)
        final_text = str(resp_text).strip()
    else:
        final_text = _strip_cli_noise(stdout_s)

    return {
        "ok": True,
        "backend_used": "gemini_cli",
        "model": model or "",
        "text": _redact_secrets(final_text),
        "sources": [],
    }


async def _call_agy_cli(
    prompt: str,
    *,
    model: str,
    timeout_s: int,
    workspace: Path,
    fallback_note: bool = False,
) -> dict[str, Any]:
    agy_bin = _resolve_agy_bin()
    if not agy_bin:
        return {
            "ok": False,
            "backend_used": "antigravity_cli",
            "error": "Binaire `agy` introuvable.",
        }

    cmd = [agy_bin, "-p", prompt, "--mode", "plan", "--disable-slash-commands", "--output-format", "json"]
    if model:
        cmd.extend(["--model", model])

    rc, stdout_s, stderr_s, timed_out = await _run_subprocess_bounded(cmd, cwd=workspace, timeout_s=timeout_s)
    if timed_out:
        return {
            "ok": False,
            "backend_used": "antigravity_cli",
            "error": f"Timeout Antigravity CLI après {timeout_s} s",
        }

    if rc != 0:
        err_text = stderr_s.strip() or stdout_s.strip() or f"Exit code {rc}"
        return {
            "ok": False,
            "returncode": rc,
            "backend_used": "antigravity_cli",
            "error": _redact_secrets(err_text[:600]),
        }

    parsed = _parse_json_output(stdout_s)
    if parsed is not None:
        resp_text = parsed.get("response") or parsed.get("result") or parsed.get("output") or parsed.get("text") or ""
        if isinstance(resp_text, (dict, list)):
            resp_text = json.dumps(resp_text, ensure_ascii=False)
        final_text = str(resp_text).strip() or json.dumps(parsed, ensure_ascii=False)[:6000]
    else:
        final_text = stdout_s.strip()

    result: dict[str, Any] = {
        "ok": True,
        "backend_used": "antigravity_cli",
        "model": model or "",
        "text": _redact_secrets(final_text),
        "sources": [],
    }
    if fallback_note:
        result["note"] = (
            "Fallback Antigravity CLI (lecture seule). Configure GEMINI_API_KEY dans "
            "~/.config/lbg/gemini.env ou connecte 'gemini' pour appels directs légers."
        )
    return result


async def gemini_status(workspace: Path | None = None) -> dict[str, Any]:
    """Retourne la disponibilité des backends Gemini (API, CLI, Antigravity fallback, yt-dlp)."""
    _load_optional_env_file()
    api_configured = bool(_get_api_key())
    gemini_bin = _resolve_gemini_bin()
    oauth_detected = _detect_gemini_oauth()
    agy_bin = _resolve_agy_bin()
    yt_dlp_bin = shutil.which("yt-dlp")

    if api_configured:
        recommended = "gemini_api"
    elif gemini_bin and oauth_detected:
        recommended = "gemini_cli"
    elif agy_bin:
        recommended = "antigravity_cli"
    else:
        recommended = "none"

    result: dict[str, Any] = {
        "ok": True,
        "workspace": str(_resolve_workspace(workspace)),
        "default_model": _get_default_model(),
        "recommended_backend": recommended,
        "backends": {
            "gemini_api": {
                "configured": api_configured,
                "env_file": str(OPTIONAL_ENV_PATH),
                "env_file_exists": OPTIONAL_ENV_PATH.is_file(),
            },
            "gemini_cli": {
                "installed": bool(gemini_bin),
                "bin": gemini_bin,
                "oauth_detected": oauth_detected,
            },
            "antigravity_cli": {
                "installed": bool(agy_bin),
                "bin": agy_bin,
            },
            "yt_dlp": {
                "installed": bool(yt_dlp_bin),
                "bin": yt_dlp_bin,
            },
        },
    }
    if not api_configured and not oauth_detected:
        result["setup_hint"] = (
            "Ajoute GEMINI_API_KEY=... dans ~/.config/lbg/gemini.env (API directe + YouTube natif) "
            "ou exécute 'gemini' une fois en interactif pour OAuth."
        )
    return result


async def gemini_ask(
    prompt: str,
    *,
    model: str = "",
    grounding: bool = False,
    files: list[str] | None = None,
    backend: str = "auto",
    timeout_s: int = 120,
    workspace: Path | None = None,
    allow_agy_fallback: bool = True,
    allow_api: bool = True,
) -> dict[str, Any]:
    """Pose une question en lecture seule à Gemini (API → CLI → fallback agy)."""
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        return {"ok": False, "error": "Champ 'prompt' requis."}

    safe_backend = (backend or "auto").strip().lower()
    if safe_backend not in ALLOWED_BACKENDS:
        return {"ok": False, "error": f"Backend invalide '{backend}' (attendu: auto|api|cli|agy)."}

    ws = _resolve_workspace(workspace)
    bounded_timeout = _clamp_timeout(timeout_s, 120)
    resolved_model = _get_default_model(model)
    context_files, skipped_files = _read_safe_context_files(files, ws)

    def _attach_file_meta(res: dict[str, Any]) -> dict[str, Any]:
        if context_files:
            res["attached_files"] = [f["path"] for f in context_files]
        if skipped_files:
            res["skipped_files"] = skipped_files
        return res

    if safe_backend == "api":
        parts: list[dict[str, Any]] = [{"text": clean_prompt}]
        for item in context_files:
            if item["kind"] == "text":
                suffix = " [TRONQUÉ]" if item.get("truncated") else ""
                parts.append({"text": f"\n--- Fichier: {item['path']}{suffix} ---\n{item['content']}"})
            elif item["kind"] == "image":
                parts.append(
                    {
                        "inlineData": {
                            "mimeType": item["mime_type"],
                            "data": item["data_b64"],
                        }
                    }
                )
        res = await _call_gemini_api(parts, model=resolved_model, grounding=grounding, timeout_s=bounded_timeout)
        return _attach_file_meta(res)

    text_prompt = _append_text_files_to_prompt(clean_prompt, context_files)

    if safe_backend == "cli":
        cli_model = (model or "").strip()
        res = await _call_gemini_cli(text_prompt, model=cli_model, timeout_s=bounded_timeout, workspace=ws)
        return _attach_file_meta(res)

    if safe_backend == "agy":
        agy_model = (model or "").strip()
        res = await _call_agy_cli(text_prompt, model=agy_model, timeout_s=bounded_timeout, workspace=ws)
        return _attach_file_meta(res)

    # backend == "auto"
    api_fallback_reason = ""
    if allow_api and _get_api_key():
        parts = [{"text": clean_prompt}]
        for item in context_files:
            if item["kind"] == "text":
                suffix = " [TRONQUÉ]" if item.get("truncated") else ""
                parts.append({"text": f"\n--- Fichier: {item['path']}{suffix} ---\n{item['content']}"})
            elif item["kind"] == "image":
                parts.append(
                    {
                        "inlineData": {
                            "mimeType": item["mime_type"],
                            "data": item["data_b64"],
                        }
                    }
                )
        res = await _call_gemini_api(parts, model=resolved_model, grounding=grounding, timeout_s=bounded_timeout)
        if res.get("ok") or res.get("status_code") not in _API_FALLBACK_STATUS_CODES:
            return _attach_file_meta(res)
        api_fallback_reason = f"gemini_api HTTP {res.get('status_code')}"

    cli_model = (model or "").strip()
    cli_res = await _call_gemini_cli(text_prompt, model=cli_model, timeout_s=bounded_timeout, workspace=ws)
    if cli_res.get("ok"):
        if api_fallback_reason:
            cli_res["api_fallback_reason"] = api_fallback_reason
        return _attach_file_meta(cli_res)

    if cli_res.get("auth_required") and allow_agy_fallback and _resolve_agy_bin():
        agy_res = await _call_agy_cli(
            text_prompt,
            model=cli_model,
            timeout_s=bounded_timeout,
            workspace=ws,
            fallback_note=True,
        )
        if api_fallback_reason:
            agy_res["api_fallback_reason"] = api_fallback_reason
        return _attach_file_meta(agy_res)

    if api_fallback_reason:
        cli_res["api_fallback_reason"] = api_fallback_reason
    return _attach_file_meta(cli_res)


async def _fetch_youtube_metadata_and_transcript(url: str, *, timeout_s: int = 60) -> tuple[dict[str, Any], str]:
    yt_dlp_bin = shutil.which("yt-dlp")
    if not yt_dlp_bin:
        return {}, ""

    with tempfile.TemporaryDirectory(prefix="lbg_yt_") as tmpdir:
        tmp_path = Path(tmpdir)
        out_tmpl = str(tmp_path / "video.%(ext)s")
        cmd = [
            yt_dlp_bin,
            "--skip-download",
            "--no-update",
            "--print-json",
            "--write-auto-subs",
            "--write-subs",
            "--sub-lang",
            "fr,en",
            "--sub-format",
            "vtt",
            "-o",
            out_tmpl,
            url,
        ]
        rc, stdout_s, _stderr_s, timed_out = await _run_subprocess_bounded(
            cmd,
            cwd=tmp_path,
            timeout_s=max(10, min(timeout_s, 90)),
        )
        meta: dict[str, Any] = {}
        if not timed_out and stdout_s.strip():
            # yt-dlp --print-json émet une ligne JSON complète
            for line in stdout_s.splitlines():
                line = line.strip()
                if line.startswith("{"):
                    try:
                        parsed = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(parsed, dict):
                        meta = {
                            "title": str(parsed.get("title") or ""),
                            "uploader": str(parsed.get("uploader") or parsed.get("channel") or ""),
                            "duration": parsed.get("duration"),
                            "description": _redact_secrets(str(parsed.get("description") or "")[:3000]),
                        }
                        break

        transcript = ""
        vtt_files = sorted(tmp_path.glob("*.vtt"))
        # Priorité au français si disponible
        preferred = [p for p in vtt_files if ".fr." in p.name.lower()] + [
            p for p in vtt_files if ".fr." not in p.name.lower()
        ]
        if preferred:
            try:
                transcript = _clean_vtt_text(preferred[0].read_text(encoding="utf-8", errors="replace"))
            except OSError:
                transcript = ""
        if rc != 0 and not meta and not transcript:
            return {}, ""
        return meta, transcript


async def gemini_analyze_youtube(
    url: str,
    *,
    question: str = "",
    model: str = "",
    backend: str = "auto",
    timeout_s: int = 150,
    workspace: Path | None = None,
) -> dict[str, Any]:
    """Analyse une URL YouTube (multimodal natif via API Gemini ou fallback yt-dlp + Gemini)."""
    valid_url = _validate_youtube_url(url)
    if not valid_url:
        return {
            "ok": False,
            "error": "URL YouTube invalide (attendu: youtube.com/watch?v=..., /shorts/..., /embed/..., /live/... ou youtu.be/...).",
        }

    safe_backend = (backend or "auto").strip().lower()
    if safe_backend not in ALLOWED_BACKENDS:
        return {"ok": False, "error": f"Backend invalide '{backend}' (attendu: auto|api|cli|agy)."}

    bounded_timeout = _clamp_timeout(timeout_s, 150)
    resolved_model = _get_default_model(model)
    analysis_prompt = (question or "").strip() or DEFAULT_YOUTUBE_QUESTION

    api_fallback_reason = ""
    allow_api_fallback_call = True
    if safe_backend in {"auto", "api"} and _get_api_key():
        parts = [
            {"fileData": {"mimeType": "video/*", "fileUri": valid_url}},
            {"text": analysis_prompt},
        ]
        res = await _call_gemini_api(parts, model=resolved_model, grounding=False, timeout_s=bounded_timeout)
        if res.get("ok") or safe_backend == "api" or res.get("status_code") not in _API_FALLBACK_STATUS_CODES:
            res["url"] = valid_url
            res["analysis_mode"] = "native_youtube_api"
            return res
        api_fallback_reason = f"gemini_api HTTP {res.get('status_code')}"
        allow_api_fallback_call = False

    meta, transcript = await _fetch_youtube_metadata_and_transcript(valid_url, timeout_s=min(60, bounded_timeout))
    context_blocks = [f"URL YouTube : {valid_url}"]
    if meta:
        context_blocks.append(f"Titre : {meta.get('title') or '(inconnu)'}")
        if meta.get("uploader"):
            context_blocks.append(f"Chaîne : {meta['uploader']}")
        if meta.get("duration") is not None:
            context_blocks.append(f"Durée (s) : {meta['duration']}")
        if meta.get("description"):
            context_blocks.append(f"Description :\n{meta['description']}")
    if transcript:
        context_blocks.append(f"Transcription (sous-titres) :\n{transcript}")
    else:
        context_blocks.append("Transcription indisponible : appuie-toi sur la recherche web et les métadonnées.")

    combined_prompt = f"{analysis_prompt}\n\n" + "\n".join(context_blocks)
    ask_res = await gemini_ask(
        combined_prompt,
        model=model,
        grounding=True,
        backend=safe_backend,
        timeout_s=bounded_timeout,
        workspace=workspace,
        allow_api=allow_api_fallback_call,
    )
    ask_res["url"] = valid_url
    ask_res["analysis_mode"] = "yt_dlp_transcript_fallback"
    if api_fallback_reason:
        ask_res["api_fallback_reason"] = api_fallback_reason
    if meta:
        ask_res["video_metadata"] = meta
    if transcript:
        ask_res["transcript_excerpt"] = transcript[:2000]
    return ask_res


async def gemini_second_opinion(
    topic: str,
    *,
    context: str = "",
    files: list[str] | None = None,
    model: str = "",
    backend: str = "auto",
    timeout_s: int = 120,
    workspace: Path | None = None,
) -> dict[str, Any]:
    """Demande un second avis technique critique à Gemini (lecture seule, local-first 0 €)."""
    clean_topic = (topic or "").strip()
    if not clean_topic:
        return {"ok": False, "error": "Champ 'topic' requis."}

    sections = [
        "Tu es un reviewer technique senior indépendant (lecture seule). "
        "Fais une revue critique, directe et concise en français de la proposition suivante :",
        f"Sujet : {clean_topic}",
    ]
    if context and context.strip():
        sections.append(f"Contexte :\n{context.strip()}")
    sections.append(
        "Contraintes LBG Studios : privilégier le local-first 0 € (Python O1, Godot O2, "
        "`claude -p` local sur .110 pour le code), zéro sur-ingénierie, zéro mutation LLM libre "
        "sur l'économie/combat/craft/quête.\n"
        "Structure attendue : "
        "1) Risques majeurs & angles morts, "
        "2) Alternatives plus simples ou moins coûteuses, "
        "3) Ce qu'il faut valider avant d'implémenter, "
        "4) Verdict court (GO / GO avec garde-fous / STOP)."
    )
    return await gemini_ask(
        "\n\n".join(sections),
        model=model,
        grounding=False,
        files=files,
        backend=backend,
        timeout_s=timeout_s,
        workspace=workspace,
    )


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Pont léger Gemini (lecture seule) pour LBG Studios.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Affiche l'état des backends Gemini.")

    p_ask = sub.add_parser("ask", help="Pose une question en lecture seule à Gemini.")
    p_ask.add_argument("prompt", help="Question ou consigne.")
    p_ask.add_argument("--model", default="")
    p_ask.add_argument("--grounding", action="store_true")
    p_ask.add_argument("--file", action="append", dest="files", default=[])
    p_ask.add_argument("--backend", choices=sorted(ALLOWED_BACKENDS), default="auto")
    p_ask.add_argument("--timeout", type=int, default=120)

    p_yt = sub.add_parser("youtube", help="Analyse une URL YouTube.")
    p_yt.add_argument("url", help="URL YouTube.")
    p_yt.add_argument("--question", default="")
    p_yt.add_argument("--model", default="")
    p_yt.add_argument("--backend", choices=sorted(ALLOWED_BACKENDS), default="auto")
    p_yt.add_argument("--timeout", type=int, default=150)

    p_so = sub.add_parser("second-opinion", help="Demande un second avis technique critique.")
    p_so.add_argument("topic", help="Sujet ou décision à challenger.")
    p_so.add_argument("--context", default="")
    p_so.add_argument("--file", action="append", dest="files", default=[])
    p_so.add_argument("--model", default="")
    p_so.add_argument("--backend", choices=sorted(ALLOWED_BACKENDS), default="auto")
    p_so.add_argument("--timeout", type=int, default=120)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_cli_parser()
    args = parser.parse_args(argv)
    if args.command == "status":
        res = asyncio.run(gemini_status())
    elif args.command == "ask":
        res = asyncio.run(
            gemini_ask(
                args.prompt,
                model=args.model,
                grounding=args.grounding,
                files=args.files,
                backend=args.backend,
                timeout_s=args.timeout,
            )
        )
    elif args.command == "youtube":
        res = asyncio.run(
            gemini_analyze_youtube(
                args.url,
                question=args.question,
                model=args.model,
                backend=args.backend,
                timeout_s=args.timeout,
            )
        )
    elif args.command == "second-opinion":
        res = asyncio.run(
            gemini_second_opinion(
                args.topic,
                context=args.context,
                files=args.files,
                model=args.model,
                backend=args.backend,
                timeout_s=args.timeout,
            )
        )
    else:
        res = {"ok": False, "error": f"Commande inconnue : {args.command}"}

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
