"""Gladys Dev Tools — Trousseau d'outils de développement local (façon Cursor / Antigravity).

Fournit les primitives d'inspection, d'édition de code, d'exécution shell et de recherche web.
Tous les outils sont exposables au format JSON Schema OpenAI tool-calling.
"""

from __future__ import annotations

import asyncio
import base64
import fnmatch
import io
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx

try:
    from .proxmox_snapshot import proxmox_snapshot
except ImportError:
    from proxmox_snapshot import proxmox_snapshot

logger = logging.getLogger("lbg.gladys.dev_tools")


def get_workspace() -> Path:
    """Détecte dynamiquement le workspace actif avec priorité stricte au checkout réel du dépôt.

    Évite le piège du conteneur (/app) si le montage hôte ou LBG_WORKSPACE_ROOT existe.
    """
    env_w = os.getenv("LBG_WORKSPACE_ROOT")
    if env_w and Path(env_w).is_dir():
        return Path(env_w).resolve()

    # Priorité aux chemins réels du monorepo sur l'hôte / dev
    for candidate in (
        "/home/lbg/Projets/LBG_Studios",
        "/home/lbg/projects/LBG_Studios",
        Path.cwd().resolve(),
        "/app",
    ):
        p = Path(candidate) if isinstance(candidate, str) else candidate
        # Si le dossier contient pyproject.toml ou packages/, c'est notre vrai repo
        if p.is_dir() and ((p / "packages").is_dir() or (p / "pyproject.toml").is_file()):
            return p.resolve()

    return Path.cwd().resolve()


# Patterns de fichiers/dossiers ignorés par défaut lors des recherches
IGNORED_DIRS = {
    ".git",
    ".venv",
    ".venv_audio",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    "_shelf",
    "_archive",
    ".godot",
}


def _resolve_safe_path(rel_or_abs_path: str) -> Path:
    """Résout le chemin absolu en s'appuyant sur le workspace actif.

    Si LBG_GLADYS_STRICT_WORKSPACE=1 (mode worker distant .143), interdit tout accès
    hors du répertoire du workspace pour éviter toute sortie de bac à sable.
    """
    ws = get_workspace()
    p = Path(rel_or_abs_path)
    if not p.is_absolute():
        p = (ws / p).resolve()
    else:
        p = p.resolve()
    if (os.getenv("LBG_GLADYS_STRICT_WORKSPACE") or "").strip() == "1":
        if not p.is_relative_to(ws):
            raise PermissionError(f"Chemin hors du workspace autorisé ({ws}) : {rel_or_abs_path}")
    return p


DEFAULT_READ_MAX_LINES = 150


def _get_lock_registry_path() -> Path:
    """Chemin du registre persistant de verrouillage de fichiers (File Lock façon Kiro v4)."""
    env_p = (os.getenv("LBG_GLADYS_LOCK_FILE") or "").strip()
    if env_p:
        return Path(env_p).expanduser().resolve()
    return (Path.home() / ".config" / "lbg" / "gladys_file_locks.json").resolve()


def _load_file_locks() -> dict[str, dict[str, Any]]:
    lp = _get_lock_registry_path()
    if not lp.is_file():
        return {}
    try:
        data = json.loads(lp.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_file_locks(locks: dict[str, dict[str, Any]]) -> None:
    lp = _get_lock_registry_path()
    lp.parent.mkdir(parents=True, exist_ok=True)
    lp.write_text(json.dumps(locks, indent=2, ensure_ascii=False), encoding="utf-8")


def _check_file_lock(resolved: Path) -> dict[str, Any] | None:
    """Retourne un dict d'erreur si le fichier est verrouillé contre l'écriture/édition."""
    locks = _load_file_locks()
    key = str(resolved.resolve())
    entry = locks.get(key)
    if not entry:
        return None
    reason = entry.get("reason") or "Fichier validé et protégé par l'utilisateur"
    return {
        "ok": False,
        "locked": True,
        "path": key,
        "reason": reason,
        "error": f"Fichier verrouillé (File Lock actif) : {resolved.name} — {reason}. Utilise unlock_file pour autoriser la modification.",
    }


async def lock_file(path: str, reason: str = "Validé — ne plus modifier") -> dict[str, Any]:
    """Verrouille un fichier contre toute modification par write_file / edit_file (File Lock)."""
    import time

    try:
        resolved = _resolve_safe_path(path)
        key = str(resolved.resolve())
        locks = _load_file_locks()
        locks[key] = {"reason": (reason or "Verrouillé").strip(), "locked_at": int(time.time())}
        _save_file_locks(locks)
        return {"ok": True, "locked": True, "path": key, "reason": locks[key]["reason"], "total_locks": len(locks)}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur lock_file : {type(exc).__name__}: {exc}"}


async def unlock_file(path: str) -> dict[str, Any]:
    """Déverrouille un fichier précédemment protégé par lock_file."""
    try:
        resolved = _resolve_safe_path(path)
        key = str(resolved.resolve())
        locks = _load_file_locks()
        existed = key in locks
        if existed:
            del locks[key]
            _save_file_locks(locks)
        return {"ok": True, "unlocked": True, "was_locked": existed, "path": key, "total_locks": len(locks)}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur unlock_file : {type(exc).__name__}: {exc}"}


async def list_locked_files() -> dict[str, Any]:
    """Liste tous les fichiers actuellement verrouillés par File Lock."""
    locks = _load_file_locks()
    return {
        "ok": True,
        "count": len(locks),
        "locks": [{"path": k, **v} for k, v in sorted(locks.items())],
    }


async def read_file(path: str, start_line: int | None = None, end_line: int | None = None) -> dict[str, Any]:
    """Lit le contenu d'un fichier texte avec pagination automatique (150 lignes max par appel pour préserver le contexte 32k)."""
    try:
        resolved = _resolve_safe_path(path)
        if not resolved.is_file():
            return {"ok": False, "error": f"Fichier introuvable : {path}"}

        with open(resolved, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()

        total_lines = len(lines)
        s = max(1, start_line or 1)
        if end_line is not None:
            e = min(total_lines, max(s, end_line))
            # Plafond de sécurité sur la plage demandée
            if (e - s + 1) > DEFAULT_READ_MAX_LINES:
                e = s + DEFAULT_READ_MAX_LINES - 1
        else:
            e = min(total_lines, s + DEFAULT_READ_MAX_LINES - 1)

        selected = lines[s - 1 : e]
        content_with_nums = "".join(f"{i + s}: {line}" for i, line in enumerate(selected))

        truncated = (e < total_lines)
        hint = (
            f"\n[Note: affichage borné lignes {s} à {e} sur {total_lines}. "
            f"Pour lire la suite : read_file(path='{path}', start_line={e + 1})]"
            if truncated else ""
        )

        return {
            "ok": True,
            "path": str(resolved),
            "start_line": s,
            "end_line": e,
            "total_lines": total_lines,
            "truncated": truncated,
            "content": content_with_nums + hint,
        }
    except Exception as exc:
        return {"ok": False, "error": f"Erreur lors de la lecture : {type(exc).__name__}: {exc}"}


async def write_file(path: str, content: str, overwrite: bool = True) -> dict[str, Any]:
    """Crée ou remplace le contenu complet d'un fichier."""
    try:
        resolved = _resolve_safe_path(path)
        lock_err = _check_file_lock(resolved)
        if lock_err is not None:
            return lock_err
        if resolved.exists() and not overwrite:
            return {"ok": False, "error": f"Le fichier existe déjà et overwrite=False : {path}"}

        resolved.parent.mkdir(parents=True, exist_ok=True)
        with open(resolved, "w", encoding="utf-8") as f:
            f.write(content)

        return {"ok": True, "path": str(resolved), "bytes_written": len(content)}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur lors de l'écriture : {type(exc).__name__}: {exc}"}


async def edit_file(path: str, target: str, replacement: str) -> dict[str, Any]:
    """Remplace un bloc de code par un nouveau bloc avec tolérance aux légères variations d'espaces/lignes."""
    try:
        resolved = _resolve_safe_path(path)
        lock_err = _check_file_lock(resolved)
        if lock_err is not None:
            return lock_err
        if not resolved.is_file():
            return {"ok": False, "error": f"Fichier introuvable : {path}"}

        with open(resolved, "r", encoding="utf-8") as f:
            current = f.read()

        # 1. Correspondance exacte standard
        if target in current:
            count = current.count(target)
            updated = current.replace(target, replacement, 1)
            with open(resolved, "w", encoding="utf-8") as f:
                f.write(updated)
            return {"ok": True, "path": str(resolved), "replacements": 1, "remaining_occurrences": count - 1, "matched_mode": "exact"}

        # 2. Tolérance retours à la ligne (\r\n vs \n)
        norm_current = current.replace("\r\n", "\n")
        norm_target = target.replace("\r\n", "\n")
        norm_replacement = replacement.replace("\r\n", "\n")
        if norm_target in norm_current:
            count = norm_current.count(norm_target)
            updated = norm_current.replace(norm_target, norm_replacement, 1)
            with open(resolved, "w", encoding="utf-8") as f:
                f.write(updated)
            return {"ok": True, "path": str(resolved), "replacements": 1, "remaining_occurrences": count - 1, "matched_mode": "line_ending_normalized"}

        # 3. Tolérance espaces de fin de ligne (trailing spaces sur chaque ligne)
        lines_current = norm_current.splitlines()
        lines_target = norm_target.splitlines()
        rstripped_target = [l.rstrip() for l in lines_target]

        target_len = len(lines_target)
        found_idx = -1
        for i in range(len(lines_current) - target_len + 1):
            slice_stripped = [l.rstrip() for l in lines_current[i : i + target_len]]
            if slice_stripped == rstripped_target:
                found_idx = i
                break

        if found_idx != -1:
            # Recomposer avec le replacement
            rep_lines = norm_replacement.splitlines()
            new_lines = lines_current[:found_idx] + rep_lines + lines_current[found_idx + target_len :]
            updated = "\n".join(new_lines)
            if norm_current.endswith("\n"):
                updated += "\n"
            with open(resolved, "w", encoding="utf-8") as f:
                f.write(updated)
            return {"ok": True, "path": str(resolved), "replacements": 1, "matched_mode": "whitespace_trimmed"}

        # Si toujours non trouvé, fournir les lignes les plus proches pour aider le modèle à réajuster
        first_target_line = target.strip().splitlines()[0] if target.strip() else ""
        suggestions = []
        if first_target_line:
            for idx, line in enumerate(current.splitlines(), start=1):
                if first_target_line[:30].lower() in line.lower():
                    suggestions.append(f"L{idx}: {line.strip()[:80]}")
                if len(suggestions) >= 3:
                    break

        hint = f" Lignes approchantes dans le fichier : {'; '.join(suggestions)}" if suggestions else ""
        return {
            "ok": False,
            "error": f"Le bloc cible 'target' n'a pas été trouvé dans {path}.{hint} Vérifie les numéros de ligne avec read_file.",
        }
    except Exception as exc:
        return {"ok": False, "error": f"Erreur lors de l'édition : {type(exc).__name__}: {exc}"}


async def list_dir(path: str = ".", max_depth: int = 2) -> dict[str, Any]:
    """Liste l'arborescence des fichiers et répertoires jusqu'à une profondeur donnée."""
    try:
        root = _resolve_safe_path(path)
        if not root.is_dir():
            return {"ok": False, "error": f"Répertoire introuvable : {path}"}

        entries: list[dict[str, Any]] = []

        def _scan(current: Path, depth: int):
            if depth > max_depth:
                return
            try:
                for item in sorted(current.iterdir()):
                    if item.name in IGNORED_DIRS or item.name.startswith("."):
                        continue
                    rel = item.relative_to(root)
                    if item.is_dir():
                        entries.append({"name": str(rel), "type": "directory"})
                        _scan(item, depth + 1)
                    else:
                        entries.append({"name": str(rel), "type": "file", "size": item.stat().st_size})
            except PermissionError:
                pass

        _scan(root, 1)
        return {"ok": True, "base": str(root), "count": len(entries), "entries": entries[:200]}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur lors du listage : {type(exc).__name__}: {exc}"}


async def grep_search(query: str, path: str = ".", max_matches: int = 40) -> dict[str, Any]:
    """Recherche une chaîne ou une expression régulière dans les fichiers du projet."""
    try:
        root = _resolve_safe_path(path)
        if not root.exists():
            return {"ok": False, "error": f"Chemin introuvable : {path}"}

        regex = re.compile(query, re.IGNORECASE)
        matches: list[dict[str, Any]] = []

        files_to_check: list[Path] = []
        if root.is_file():
            files_to_check.append(root)
        else:
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".")]
                for fname in filenames:
                    if fname.endswith((".py", ".js", ".vue", ".json", ".md", ".sh", ".gd", ".toml", ".yaml", ".yml", ".txt")):
                        files_to_check.append(Path(dirpath) / fname)

        ws = get_workspace()
        for fpath in files_to_check:
            try:
                with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                    for line_no, line in enumerate(f, start=1):
                        if regex.search(line):
                            matches.append({
                                "file": str(fpath.relative_to(ws) if fpath.is_relative_to(ws) else fpath),
                                "line": line_no,
                                "content": line.strip()[:180],
                            })
                            if len(matches) >= max_matches:
                                break
            except Exception:
                pass
            if len(matches) >= max_matches:
                break

        return {"ok": True, "query": query, "total_matches": len(matches), "matches": matches}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur de recherche grep : {type(exc).__name__}: {exc}"}


_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_CODE_MODE_BLOCKED_RE = re.compile(
    r"(?i)(?:\brm\s+-rf\b|\bshutil\.rmtree\b|\bos\.system\b|\bsubprocess\b|\bsudo\b)"
)

TOOL_CATEGORIES: dict[str, str] = {
    "read_file": "core_dev",
    "write_file": "core_dev",
    "edit_file": "core_dev",
    "list_dir": "core_dev",
    "grep_search": "core_dev",
    "run_command": "core_dev",
    "lock_file": "core_dev",
    "unlock_file": "core_dev",
    "list_locked_files": "core_dev",
    "search_tools": "core_dev",
    "run_code_mode": "core_dev",
    "local_coder_run": "core_dev",
    "web_search": "research",
    "pc_list_dir": "windows_pc",
    "pc_read_document": "windows_pc",
    "pc_write_document": "windows_pc",
    "antigravity_list_sessions": "antigravity",
    "antigravity_read_transcript": "antigravity",
    "antigravity_run_task": "antigravity",
    "antigravity_write_relay_handoff": "antigravity",
    "scrapaltai_world_status": "mmo_world",
    "create_vrm_avatar_blender": "studio_3d",
    "convert_3d_to_vrm_blender": "studio_3d",
    "remix_vrm_avatar_blender": "studio_3d",
    "build_avatar_shop_pack": "studio_3d",
    "render_vrm_turntable_360": "studio_3d",
    "video_to_vrma": "studio_3d",
    "cinematic_video_pipeline": "studio_3d",
    "generate_3d_prop_comfyui": "studio_3d",
    "forge_3d_prop_sculta": "studio_3d",
    "control_avatar_studio_3d": "studio_3d",
    "godot_game_forge": "studio_3d",
    "o4_humanoid_control": "robotics_o4",
    "run_animatic_to_anime": "studio_3d",
    "cli_anything_bridge": "desktop_apps",
    "rea_analyze": "reverse_engineering",
    "generate_showcase_10s": "studio_3d",
    "youtube_outliers_packaging": "studio_3d",
    "generate_micro_sketch_25s": "studio_3d",
    "inspect_image": "studio_3d",
    "win10_run_lbg_script": "windows_pc",
    "win10_pc_mode": "windows_pc",
    "manage_claude_queue": "local_coder",
    "proxmox_snapshot": "local_coder",
    "skill_distill": "skill_distill",
    "morning_briefing": "morning_briefing",
    "cross_review_output": "reliability",
    "action_ledger": "reliability",
}


def _dedup_consecutive_lines(text: str) -> str:
    if not text:
        return ""
    lines = text.splitlines()
    out: list[str] = []
    prev: str | None = None
    repeat = 1
    for line in lines:
        if line == prev:
            repeat += 1
        else:
            if prev is not None:
                out.append(f"{prev} [×{repeat}]" if repeat > 1 else prev)
            prev = line
            repeat = 1
    if prev is not None:
        out.append(f"{prev} [×{repeat}]" if repeat > 1 else prev)
    return "\n".join(out)


def _compact_text_block(text: str, *, max_chars: int, head_chars: int, tail_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    omitted = len(text) - head_chars - tail_chars
    if omitted <= 0:
        return text[-max_chars:]
    return f"{text[:head_chars]}\n[... {omitted} caractères omis ...]\n{text[-tail_chars:]}"


def _filter_pytest_output(text: str, max_chars: int) -> str:
    lines = text.splitlines()
    keep: list[str] = []
    tail = lines[-25:] if len(lines) > 25 else lines
    tail_start = max(0, len(lines) - len(tail))
    for idx, line in enumerate(lines[:tail_start]):
        low = line.lower()
        if (
            idx < 5
            or "platform " in low
            or "collected " in low
            or line.startswith(("FAILED", "ERROR", "E   ", "=== "))
            or "assertionerror" in low
            or "short test summary" in low
        ):
            keep.append(line)
    if keep and tail_start > len(keep):
        keep.append(f"[... {tail_start - len(keep)} lignes intermédiaires omises ...]")
    joined = "\n".join([*keep, *tail])
    if len(joined) > max_chars:
        return _compact_text_block(joined, max_chars=max_chars, head_chars=900, tail_chars=max(500, max_chars - 1000))
    return joined


def compress_cli_output(
    command: str,
    stdout: str,
    stderr: str,
    *,
    max_stdout_chars: int = 3500,
    max_stderr_chars: int = 1800,
) -> tuple[str, str, dict[str, Any]]:
    """Nettoie les codes ANSI, déduplique et condense intelligemment les sorties CLI pour économiser le contexte."""
    raw_len = len(stdout or "") + len(stderr or "")
    out_clean = _dedup_consecutive_lines(_ANSI_ESCAPE_RE.sub("", stdout or ""))
    err_clean = _dedup_consecutive_lines(_ANSI_ESCAPE_RE.sub("", stderr or ""))

    cmd_low = (command or "").lower()
    if len(out_clean) > max_stdout_chars:
        if "pytest" in cmd_low:
            out_clean = _filter_pytest_output(out_clean, max_stdout_chars)
        elif "git diff" in cmd_low:
            out_clean = _compact_text_block(out_clean, max_chars=max_stdout_chars, head_chars=1800, tail_chars=1500)
        else:
            out_clean = _compact_text_block(out_clean, max_chars=max_stdout_chars, head_chars=1200, tail_chars=2100)

    if len(err_clean) > max_stderr_chars:
        err_clean = _compact_text_block(err_clean, max_chars=max_stderr_chars, head_chars=600, tail_chars=1100)

    compact_len = len(out_clean) + len(err_clean)
    saved_pct = round(((raw_len - compact_len) / raw_len) * 100.0, 1) if raw_len > 0 else 0.0
    return out_clean, err_clean, {"raw_chars": raw_len, "compact_chars": compact_len, "saved_pct": max(0.0, saved_pct)}


async def run_command(command: str, timeout_s: int = 60, cwd: str | None = None) -> dict[str, Any]:
    """Exécute une commande shell sécurisée dans le workspace."""
    try:
        work_dir = _resolve_safe_path(cwd) if cwd else get_workspace()
        proc = await asyncio.create_subprocess_shell(
            command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(work_dir),
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=float(timeout_s))
            stdout = stdout_b.decode("utf-8", errors="replace")
            stderr = stderr_b.decode("utf-8", errors="replace")
            returncode = proc.returncode if proc.returncode is not None else -1
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except Exception:
                pass
            return {"ok": False, "returncode": 124, "error": f"Timeout dépassé ({timeout_s}s)"}

        stdout_c, stderr_c, comp_meta = compress_cli_output(command, stdout, stderr)
        return {
            "ok": (returncode == 0),
            "command": command,
            "returncode": returncode,
            "stdout": stdout_c,
            "stderr": stderr_c,
            "compression": comp_meta,
        }
    except Exception as exc:
        return {"ok": False, "returncode": 1, "error": f"Erreur d'exécution commande : {type(exc).__name__}: {exc}"}


async def search_tools(query: str = "", category: str | None = None, limit: int = 10) -> dict[str, Any]:
    """Recherche dynamique d'outils dans le catalogue Gladys par mot-clé ou catégorie."""
    q_low = (query or "").strip().lower()
    q_tokens = [tok for tok in re.split(r"[\s,;_/-]+", q_low) if tok]
    cat_filter = (category or "").strip().lower() or None
    cap = max(1, min(int(limit), 30))

    scored: list[tuple[int, dict[str, Any]]] = []
    for entry in OPENAI_TOOLS_SCHEMA:
        fn = entry.get("function") or {}
        name = str(fn.get("name") or "").strip()
        if not name:
            continue
        cat = TOOL_CATEGORIES.get(name, "core_dev")
        if cat_filter and cat.lower() != cat_filter:
            continue
        desc = str(fn.get("description") or "")
        params_obj = fn.get("parameters") or {}
        props = list((params_obj.get("properties") or {}).keys())
        required = list(params_obj.get("required") or [])

        score = 0
        if not q_tokens:
            score = 1
        else:
            name_low = name.lower()
            desc_low = desc.lower()
            props_low = " ".join(props).lower()
            cat_low = cat.lower()
            for tok in q_tokens:
                if tok in name_low:
                    score += 5
                if tok == cat_low or tok in cat_low:
                    score += 4
                if tok in desc_low:
                    score += 2
                if tok in props_low:
                    score += 1
        if score > 0:
            scored.append((
                score,
                {
                    "name": name,
                    "category": cat,
                    "description": desc,
                    "required": required,
                    "params": props,
                },
            ))

    scored.sort(key=lambda item: (-item[0], item[1]["name"]))
    matches = [item[1] for item in scored[:cap]]
    return {
        "ok": True,
        "query": query,
        "category": category,
        "count": len(matches),
        "tools": matches,
    }


async def run_code_mode(code: str, timeout_s: int = 30) -> dict[str, Any]:
    """Exécute un script Python compact dans la sandbox Code Mode (tools/gladys_code_mode.py)."""
    src = (code or "").strip()
    if not src:
        return {"ok": False, "error": "Le paramètre 'code' est vide."}
    blocked = _CODE_MODE_BLOCKED_RE.search(src)
    if blocked:
        return {
            "ok": False,
            "error": f"Code Mode refuse la primitive '{blocked.group(0)}' (usage lecture/sondes/agrégation uniquement).",
        }

    ws = get_workspace()
    script_path = (ws / "tools" / "gladys_code_mode.py").resolve()
    if not script_path.is_file():
        return {"ok": False, "error": f"Script Code Mode introuvable : {script_path}"}

    bounded_timeout = max(5, min(int(timeout_s), 60))
    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            str(script_path),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(input=src.encode("utf-8")),
                timeout=float(bounded_timeout),
            )
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except Exception:
                pass
            return {"ok": False, "error": f"Timeout Code Mode dépassé ({bounded_timeout}s)"}

        raw_out = stdout_b.decode("utf-8", errors="replace").strip()
        raw_err = stderr_b.decode("utf-8", errors="replace").strip()
        try:
            parsed = json.loads(raw_out) if raw_out else {}
        except Exception:
            return {
                "ok": False,
                "result": None,
                "stdout": raw_out[:3500],
                "stderr": raw_err[:1500],
                "error": "Sortie JSON Code Mode invalide",
            }

        return {
            "ok": bool(parsed.get("success")),
            "result": parsed.get("result"),
            "stdout": str(parsed.get("stdout") or "")[:3500],
            "stderr": str(parsed.get("stderr") or raw_err or "")[:1500],
            "error": parsed.get("error"),
        }
    except Exception as exc:
        return {"ok": False, "error": f"Erreur Code Mode : {type(exc).__name__}: {exc}"}


async def web_search(query: str, limit: int = 5) -> dict[str, Any]:
    """Interroge SearXNG en direct sur le LAN (.143:8888)."""
    import httpx
    try:
        searxng_url = os.getenv("LBG_SEARXNG_URL", "http://192.168.0.143:8888")
        params = {"q": query, "format": "json"}
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{searxng_url}/search", params=params)
        if resp.status_code != 200:
            return {"ok": False, "error": f"SearXNG HTTP {resp.status_code}"}

        data = resp.json()
        results = data.get("results", [])[:limit]
        items = []
        for r in results:
            items.append({
                "title": r.get("title"),
                "url": r.get("url"),
                "content": (r.get("content") or "")[:250],
            })
        return {"ok": True, "query": query, "count": len(items), "results": items}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur SearXNG : {type(exc).__name__}: {exc}"}


async def create_vrm_avatar_blender(
    name: str,
    gender: float = 0.5,
    age: float = 0.5,
    muscle: float = 0.55,
    weight: float = 0.45,
    height: float = 0.55,
    skin_color: str = "#E6B89C",
    hair_color: str = "#1E293B",
    outfit_style: str = "cyber_suit",
    top_color: str = "#1E3A5F",
    bottom_color: str = "#111827",
    shoes_color: str = "#0F172A",
    accent_color: str = "#00E5FF",
    include_visor: bool = False,
) -> dict[str, Any]:
    """Pilote l'usine Blender 5.2 + MPFB2 + VRM Add-on (.143:8090) pour générer un avatar 3D original CC0 (.vrm + .glb Godot + fiche boutique)."""
    import httpx

    studio_url = os.getenv("LBG_AVATAR_STUDIO_URL", "http://192.168.0.143:8090")
    payload = {
        "name": name,
        "gender": gender,
        "age": age,
        "muscle": muscle,
        "weight": weight,
        "height": height,
        "skin_color": skin_color,
        "hair_color": hair_color,
        "outfit_style": outfit_style,
        "top_color": top_color,
        "bottom_color": bottom_color,
        "shoes_color": shoes_color,
        "accent_color": accent_color,
        "include_visor": include_visor,
    }
    try:
        async with httpx.AsyncClient(timeout=180.0) as client:
            resp = await client.post(f"{studio_url}/api/blender/create_mpfb", json=payload)
        if resp.status_code != 200:
            return {"ok": False, "error": f"Studio Blender HTTP {resp.status_code}: {resp.text[:300]}"}
        data = resp.json()
        data["studio_url"] = f"{studio_url}/"
        return data
    except Exception as exc:
        return {"ok": False, "error": f"Erreur pont Blender Studio (.143:8090) : {type(exc).__name__}: {exc}"}


async def convert_3d_to_vrm_blender(
    source_path: str,
    name: str | None = None,
    mode: str = "model",
) -> dict[str, Any]:
    """Convertit via Blender 5.2 (.143:8090) un fichier .glb/.fbx (Tripo3D/Mixamo) en VRM 1.0 + GLB Godot (mode='model') ou une animation .fbx/.bvh en .vrma (mode='anim')."""
    import httpx

    studio_url = os.getenv("LBG_AVATAR_STUDIO_URL", "http://192.168.0.143:8090")
    endpoint = "/api/blender/convert_anim" if mode == "anim" else "/api/blender/convert_path"
    payload: dict[str, Any] = {"source_path": source_path}
    if name:
        payload["name"] = name
    try:
        async with httpx.AsyncClient(timeout=180.0) as client:
            resp = await client.post(f"{studio_url}{endpoint}", json=payload)
        if resp.status_code != 200:
            return {"ok": False, "error": f"Studio Blender HTTP {resp.status_code}: {resp.text[:300]}"}
        return resp.json()
    except Exception as exc:
        return {"ok": False, "error": f"Erreur conversion Blender : {type(exc).__name__}: {exc}"}


async def remix_vrm_avatar_blender(
    base_model: str,
    name: str,
    attachments: list[str] | None = None,
    primary_color: str = "#1E293B",
    accent_color: str = "#00E5FF",
    swap_hair_model: str | None = None,
) -> dict[str, Any]:
    """Part d'une base .vrm propre (VRoid, Compagnon, Aurora, Mia, Kora_CC0...), greffe des pièces 3D kitbash riggées sur le squelette (horns, halo, cat_ears, visor, headset, wings, pauldrons, cape, backpack, sword_back, tail) et/ou échange la coiffure depuis un autre .vrm, puis exporte .vrm + _godot.glb + fiche boutique."""
    import httpx

    studio_url = os.getenv("LBG_AVATAR_STUDIO_URL", "http://192.168.0.143:8090")
    payload: dict[str, Any] = {
        "base_model": base_model,
        "name": name,
        "attachments": list(attachments or []),
        "primary_color": primary_color,
        "accent_color": accent_color,
        "swap_hair_model": swap_hair_model or "",
    }
    try:
        async with httpx.AsyncClient(timeout=180.0) as client:
            resp = await client.post(f"{studio_url}/api/blender/remix_vrm", json=payload)
        if resp.status_code != 200:
            return {"ok": False, "error": f"Studio Blender HTTP {resp.status_code}: {resp.text[:300]}"}
        data = resp.json()
        data["studio_url"] = f"{studio_url}/"
        return data
    except Exception as exc:
        return {"ok": False, "error": f"Erreur remix/kitbash Blender : {type(exc).__name__}: {exc}"}


async def build_avatar_shop_pack(
    pack_name: str,
    theme: str = "dark_scifi",
    render_promo: bool = False,
    itch_target: str = "",
) -> dict[str, Any]:
    """Automatise de A à Z un Pack Boutique 3D CC0 (4 avatars Blender .vrm + .glb Godot + miniatures Cycles + bannière 1280x720 + cover itch.io 630x500 + bundle ZIP + guide itch/Gumroad + clip promo vertical 15s optionnel + push butler itch.io optionnel)."""
    import httpx

    studio_url = os.getenv("LBG_AVATAR_STUDIO_URL", "http://192.168.0.143:8090")
    payload = {
        "pack_name": pack_name,
        "theme": theme,
        "render_promo": bool(render_promo),
        "itch_target": itch_target or "",
    }
    try:
        async with httpx.AsyncClient(timeout=480.0) as client:
            resp = await client.post(f"{studio_url}/api/blender/build_pack", json=payload)
        if resp.status_code != 200:
            return {"ok": False, "error": f"Studio Pack HTTP {resp.status_code}: {resp.text[:300]}"}
        data = resp.json()
        data["studio_url"] = f"{studio_url}/"
        return data
    except Exception as exc:
        return {"ok": False, "error": f"Erreur build_avatar_shop_pack : {type(exc).__name__}: {exc}"}


async def video_to_vrma(
    name: str,
    video_path: str | None = None,
    bvh_path: str | None = None,
    label: str | None = None,
    mode: str = "3d",
    hands: bool = True,
    max_seconds: float = 20.0,
) -> dict[str, Any]:
    """Convertit une vidéo (libre/perso) ou un .bvh en animation .vrma 3D (RTMW3D-x) prête pour Lia."""
    ws = get_workspace()
    script = ws / "tools" / "studio_content_engine" / "video_to_vrma.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else "python3"

    cmd = [
        python_exe,
        str(script),
        "--name",
        name,
        "--mode",
        mode if mode in ("3d", "2d") else "3d",
        "--max-seconds",
        str(max_seconds),
    ]
    if not hands:
        cmd.append("--no-hands")
    if bvh_path:
        cmd.extend(["--bvh", bvh_path])
    elif video_path:
        cmd.extend(["--video", video_path])
    else:
        return {"ok": False, "error": "Spécifie video_path ou bvh_path."}
    if label:
        cmd.extend(["--label", label])

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=240.0)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            return {"ok": False, "error": f"video_to_vrma rc={proc.returncode}: {stderr[-400:] or stdout[-400:]}"}
        try:
            return json.loads(stdout)
        except Exception:
            return {"ok": True, "stdout": stdout[-1000:]}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur video_to_vrma : {type(exc).__name__}: {exc}"}


async def render_vrm_turntable_360(
    vrm_model: str,
    name: str | None = None,
    accent_color: str = "#00E5FF",
    frames: int = 24,
    samples: int = 8,
    fps: int = 8,
) -> dict[str, Any]:
    """Génère via Avatar Studio (.143:8090) + Blender 5.2 un turntable 360° split-screen + sheet 4 vues (0 €)."""
    studio_url = (os.getenv("LBG_AVATAR_STUDIO_URL") or "http://127.0.0.1:8090").rstrip("/")
    payload = {
        "vrm_model": vrm_model,
        "name": name,
        "accent_color": accent_color,
        "frames": frames,
        "samples": samples,
        "fps": fps,
    }
    try:
        import httpx

        async with httpx.AsyncClient(timeout=420.0) as client:
            resp = await client.post(f"{studio_url}/api/blender/turntable_360", json=payload)
        if resp.status_code != 200:
            return {"ok": False, "error": f"Avatar Studio HTTP {resp.status_code}: {resp.text[:300]}"}
        data = resp.json()
        data["studio_url"] = f"{studio_url}/"
        return data
    except Exception as exc:
        return {"ok": False, "error": f"Erreur render_vrm_turntable_360 : {type(exc).__name__}: {exc}"}


async def cinematic_video_pipeline(
    action: str = "capabilities",
    backend: str = "auto",
    prompt: str = "",
    ref_image: str = "",
    ref_video: str = "",
    input_video: str = "",
    style_video: str = "",
    style_image: str = "",
    start_sec: float = 0.0,
    duration_sec: float = 5.0,
    control_mode: str = "canny",
    strength: float = 0.85,
    crop_hud: bool = False,
    steps: int = 20,
    seed: int = 42,
    output_path: str = "",
    width: int = 512,
    height: int = 896,
    frames: int = 81,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Pilote le pipeline vidéo IA local V3 (Wan 2.2 TI2V 5B / Wan VACE / v2v / LTX-2 / SVD-XT sur RTX 3060 .10:8188)."""
    ws = get_workspace()
    script = ws / "tools" / "gladys_cinematic_pipeline.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else "python3"

    act = (action or "capabilities").strip().lower()
    if act == "status":
        cmd = [python_exe, str(script), "status", "--json"]
    elif act == "generate":
        if not prompt.strip():
            return {"ok": False, "error": "prompt requis pour action='generate'"}
        cmd = [
            python_exe,
            str(script),
            "generate",
            "--backend",
            backend or "auto",
            "--prompt",
            prompt,
            "--width",
            str(width),
            "--height",
            str(height),
            "--frames",
            str(frames),
            "--steps",
            str(steps),
            "--seed",
            str(seed),
        ]
        if ref_image:
            cmd.extend(["--ref-image", ref_image])
        if ref_video:
            cmd.extend(["--ref-video", ref_video])
        if dry_run:
            cmd.append("--dry-run")
    elif act == "v2v":
        in_vid = (input_video or ref_video).strip()
        if not in_vid:
            return {"ok": False, "error": "input_video requis pour action='v2v'"}
        cmd = [
            python_exe,
            str(script),
            "v2v",
            "--input-video",
            in_vid,
            "--start-sec",
            str(start_sec),
            "--duration-sec",
            str(duration_sec),
            "--width",
            str(width if width != 512 else 480),
            "--height",
            str(height if height != 896 else 832),
            "--frames",
            str(frames),
            "--steps",
            str(steps),
            "--strength",
            str(strength),
            "--control-mode",
            control_mode or "canny",
            "--seed",
            str(seed),
        ]
        if prompt.strip():
            cmd.extend(["--prompt", prompt])
        if style_video.strip():
            cmd.extend(["--style-video", style_video.strip()])
        s_img = (style_image or ref_image).strip()
        if s_img:
            cmd.extend(["--style-image", s_img])
        if crop_hud:
            cmd.append("--crop-hud")
        if output_path.strip():
            cmd.extend(["--output", output_path.strip()])
        if dry_run:
            cmd.append("--dry-run")
    else:
        cmd = [python_exe, str(script), "capabilities", "--json"]

    proc_timeout = 60.0
    if not dry_run:
        if act == "v2v":
            proc_timeout = 1560.0
        elif act == "generate":
            proc_timeout = 600.0

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=proc_timeout)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            return {"ok": False, "error": f"cinematic_pipeline rc={proc.returncode}: {stderr[-300:] or stdout[-300:]}"}
        return json.loads(stdout)
    except Exception as exc:
        return {"ok": False, "error": f"Erreur cinematic_video_pipeline : {type(exc).__name__}: {exc}"}


async def generate_3d_prop_comfyui(
    action: str = "capabilities",
    image_path: str = "",
    name: str = "prop_3d",
    backend: str = "auto",
    target: str = "mmo",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Pilote l'usine de props 3D (.glb) sur ComfyUI (.10:8188) via Hunyuan3D 2.1 natif ou Direct3D-V3."""
    ws = get_workspace()
    script = ws / "tools" / "gladys_3d_prop_pipeline.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else "python3"

    act = (action or "capabilities").strip().lower()
    if act == "export-workflows":
        cmd = [python_exe, str(script), "export-workflows"]
        timeout_s = 30.0
    elif act == "generate":
        if not image_path.strip():
            return {"ok": False, "error": "image_path requis pour action='generate'"}
        cmd = [
            python_exe,
            str(script),
            "generate",
            "--image",
            image_path,
            "--name",
            name or "prop_3d",
            "--backend",
            backend or "auto",
            "--target",
            target or "mmo",
        ]
        if dry_run:
            cmd.append("--dry-run")
        timeout_s = 60.0 if dry_run else 390.0
    else:
        cmd = [python_exe, str(script), "capabilities"]
        timeout_s = 30.0

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if not stdout:
            return {
                "ok": False,
                "error": f"gladys_3d_prop_pipeline rc={proc.returncode}: {stderr[-300:]}",
            }
        return json.loads(stdout)
    except Exception as exc:
        return {"ok": False, "error": f"Erreur generate_3d_prop_comfyui : {type(exc).__name__}: {exc}"}


async def cli_anything_bridge(
    action: str = "status",
    software: str = "",
    query: str = "",
    args: list[str] | None = None,
    timeout_s: int = 60,
) -> dict[str, Any]:
    """Pilote `cli-hub` & `cli-anything-<software>` (.143) pour automatiser LibreOffice, GIMP, FreeCAD, etc."""
    ws = get_workspace()
    script = ws / "tools" / "gladys_cli_anything.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else sys.executable

    act = (action or "status").strip().lower()
    req_timeout = 35.0
    if act == "list":
        cmd = [python_exe, str(script), "list"]
        if query.strip():
            cmd.extend(["--category", query.strip()])
    elif act == "search":
        q = (query or software).strip()
        if not q:
            return {"ok": False, "error": "query requis pour action='search'"}
        cmd = [python_exe, str(script), "search", q]
    elif act == "install":
        target_sw = software.strip().lower()
        if not target_sw:
            return {"ok": False, "error": "software requis pour action='install'"}
        cmd = [python_exe, str(script), "install", target_sw]
        req_timeout = 190.0
    elif act == "run":
        target_sw = software.strip().lower()
        if not target_sw:
            return {"ok": False, "error": "software requis pour action='run'"}
        bounded = max(5, min(int(timeout_s), 180))
        cmd = [python_exe, str(script), "run", target_sw, "--timeout", str(bounded), "--"]
        if args:
            cmd.extend([str(a) for a in args])
        req_timeout = float(bounded + 15)
    else:
        cmd = [python_exe, str(script), "status"]

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=req_timeout)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if not stdout:
            return {"ok": False, "error": f"gladys_cli_anything rc={proc.returncode}: {stderr[-300:]}"}
        return json.loads(stdout)
    except Exception as exc:
        return {"ok": False, "error": f"Erreur cli_anything_bridge : {type(exc).__name__}: {exc}"}


async def rea_analyze(
    action: str = "status",
    command: str = "",
    target: str = "",
    args: list[str] | None = None,
    query: str = "",
    token_limit: int = 2500,
    timeout_s: int = 60,
) -> dict[str, Any]:
    """Pilote `morluto/rea` en lecture seule O1 via `tools/gladys_rea_bridge.py`."""
    ws = get_workspace()
    script = ws / "tools" / "gladys_rea_bridge.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else sys.executable

    act = (action or "status").strip().lower()
    req_timeout = 35.0
    if act == "providers":
        cmd = [python_exe, str(script), "providers"]
    elif act == "commands":
        cmd = [python_exe, str(script), "commands"]
        if query.strip():
            cmd.extend(["--query", query.strip()])
    elif act == "run":
        clean_cmd = (command or "").strip().lower()
        if not clean_cmd:
            return {"ok": False, "error": "command requis pour action='run'"}
        bounded = max(5, min(int(timeout_s), 180))
        bounded_tokens = max(200, min(int(token_limit or 2500), 8000))
        cmd = [
            python_exe,
            str(script),
            "run",
            clean_cmd,
            "--token-limit",
            str(bounded_tokens),
            "--timeout",
            str(bounded),
        ]
        if target.strip():
            cmd.extend(["--target", target.strip()])
        if args:
            cmd.append("--")
            cmd.extend([str(a) for a in args])
        req_timeout = float(bounded + 15)
    elif act == "status":
        cmd = [python_exe, str(script), "status"]
    else:
        return {
            "ok": False,
            "error": f"Action rea_analyze invalide '{action}' (attendu: status | providers | commands | run).",
        }

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=req_timeout)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if not stdout:
            return {"ok": False, "error": f"gladys_rea_bridge rc={proc.returncode}: {stderr[-300:]}"}
        return json.loads(stdout)
    except asyncio.TimeoutError:
        try:
            proc.kill()
            await proc.wait()
        except Exception:
            pass
        return {"ok": False, "timeout": True, "error": f"Timeout rea_analyze ({int(req_timeout)}s) dépassé."}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur rea_analyze : {type(exc).__name__}: {exc}"}


async def control_avatar_studio_3d(
    action: str = "status",
    params: dict[str, Any] | None = None,
    url: str = "",
) -> dict[str, Any]:
    """Pilote le Studio 3D Godot natif (`packages/avatar-studio-godot/` :8790) : décor, avatar, pos/angle, poses, caméras, capture PNG."""
    ws = get_workspace()
    script = ws / "tools" / "gladys_avatar_studio_control.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else sys.executable

    act = (action or "status").strip().lower()
    cmd = [python_exe, str(script)]
    if url.strip():
        cmd.extend(["--url", url.strip()])

    if act in ("status", "state"):
        cmd.append("status")
        req_timeout = 20.0
    elif act == "shoot":
        p_dict = params or {}
        cmd.extend(["shoot", "--preset", str(p_dict.get("preset", "villa_showcase")), "--mode", str(p_dict.get("mode", "dry_run"))])
        if p_dict.get("stage"):
            cmd.extend(["--stage", str(p_dict["stage"])])
        if p_dict.get("avatar"):
            cmd.extend(["--avatar", str(p_dict["avatar"])])
        if p_dict.get("secondary_avatar"):
            cmd.extend(["--secondary-avatar", str(p_dict["secondary_avatar"])])
        if p_dict.get("horizontal"):
            cmd.append("--horizontal")
        req_timeout = 320.0 if str(p_dict.get("mode", "")) == "render" else 30.0
    else:
        cmd.extend(["command", act, "--params-json", json.dumps(params or {}, ensure_ascii=False)])
        req_timeout = 60.0

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=req_timeout)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if not stdout:
            return {
                "ok": False,
                "error": f"gladys_avatar_studio_control rc={proc.returncode}: {stderr[-300:]}",
            }
        return json.loads(stdout)
    except Exception as exc:
        return {"ok": False, "error": f"Erreur control_avatar_studio_3d : {type(exc).__name__}: {exc}"}


async def godot_game_forge(
    action: str = "status",
    params: dict[str, Any] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Pilote la forge Godot 4.6 Gladys (`tools/gladys_godot_forge.py`) : godot-mcp, gltfpack, sandbox Jolt, addons Terrain3D/LimboAI/Effekseer."""
    ws = get_workspace()
    script = ws / "tools" / "gladys_godot_forge.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else sys.executable

    act = (action or "status").strip().lower()
    p = dict(params or {})
    dr = bool(dry_run or p.get("dry_run", False))
    cmd = [python_exe, str(script)]
    req_timeout = 25.0

    if act == "status":
        cmd.append("status")
    elif act == "list_addons":
        cmd.append("list_addons")
    elif act == "init_project":
        cmd.extend(
            [
                "init_project",
                "--name",
                str(p.get("name") or ""),
                "--physics",
                str(p.get("physics") or "jolt"),
                "--template",
                str(p.get("template") or "3d_basic"),
            ]
        )
        if p.get("overwrite"):
            cmd.append("--overwrite")
    elif act == "enable_jolt":
        cmd.extend(["enable_jolt", "--project", str(p.get("project") or p.get("project_path") or "")])
    elif act == "install_addon":
        cmd.extend(
            [
                "install_addon",
                "--project",
                str(p.get("project") or p.get("project_path") or ""),
                "--addon",
                str(p.get("addon") or ""),
            ]
        )
        if dr:
            cmd.append("--dry-run")
        req_timeout = 150.0
    elif act == "optimize_glb":
        cmd.extend(["optimize_glb", "--input", str(p.get("input") or p.get("input_path") or "")])
        if p.get("output"):
            cmd.extend(["--output", str(p["output"])])
        if p.get("simplify") is not None:
            cmd.extend(["--simplify", str(p["simplify"])])
        if p.get("compress"):
            cmd.append("--compress")
        if dr:
            cmd.append("--dry-run")
        req_timeout = 150.0
    elif act == "mcp_tools":
        cmd.append("mcp_tools")
        if p.get("timeout"):
            cmd.extend(["--timeout", str(p["timeout"])])
    elif act == "mcp_call":
        raw_args = p.get("arguments") if p.get("arguments") is not None else p.get("args", {})
        if isinstance(raw_args, str):
            args_str = raw_args
        else:
            args_str = json.dumps(raw_args if isinstance(raw_args, dict) else {}, ensure_ascii=False)
        cmd.extend(["mcp_call", "--tool", str(p.get("tool") or ""), "--args-json", args_str])
        if p.get("timeout"):
            cmd.extend(["--timeout", str(p["timeout"])])
        req_timeout = 60.0
    elif act == "validate_project":
        cmd.extend(["validate_project", "--project", str(p.get("project") or p.get("project_path") or "")])
        if p.get("timeout"):
            cmd.extend(["--timeout", str(p["timeout"])])
        req_timeout = 60.0
    else:
        return {"ok": False, "error": f"Action godot_game_forge inconnue : {action}"}

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=req_timeout)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if not stdout:
            return {
                "ok": False,
                "error": f"gladys_godot_forge rc={proc.returncode}: {stderr[-300:]}",
            }
        return json.loads(stdout)
    except Exception as exc:
        return {"ok": False, "error": f"Erreur godot_game_forge : {type(exc).__name__}: {exc}"}


_SAFE_WIN_SCRIPT_RE = re.compile(r"^[A-Za-z0-9_.-]+\.(?:ps1|cmd)$")
_UNSAFE_WIN_ARG_RE = re.compile(r"[;&|`$\r\n<>]")


_WIN10_PC_MODES = ("status", "studio_ia", "jeu", "bureau", "night_prep")


_O4_HUMANOID_ACTIONS: tuple[str, ...] = ("health", "status", "report", "pose", "gesture", "look_at", "walk", "stop")


async def o4_humanoid_control(
    action: str = "status",
    pose: str = "",
    gesture: str = "",
    yaw: float = 0.0,
    pitch: float = 0.0,
    vx: float = 0.35,
    yaw_rate: float = 0.0,
    step_s: float = 0.6,
) -> dict[str, Any]:
    """Pilote le bridge HTTP O4 humanoïde simulé (LBG_O4_BRIDGE_URL, défaut http://127.0.0.1:8099)."""
    act = (action or "status").strip().lower()
    if act not in _O4_HUMANOID_ACTIONS:
        return {
            "ok": False,
            "error": "invalid_action",
            "detail": f"Action O4 inconnue '{action}'. Autorisées : {', '.join(_O4_HUMANOID_ACTIONS)}.",
            "allowed_actions": list(_O4_HUMANOID_ACTIONS),
        }
    bridge_url = (os.getenv("LBG_O4_BRIDGE_URL", "").strip() or "http://127.0.0.1:8099").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=3.0)) as client:
            if act == "health":
                resp = await client.get(f"{bridge_url}/health")
            elif act == "status":
                resp = await client.get(f"{bridge_url}/state")
            elif act == "report":
                resp = await client.get(f"{bridge_url}/report")
            elif act == "pose":
                resp = await client.post(f"{bridge_url}/pose", json={"pose": pose, "step_s": float(step_s)})
            elif act == "gesture":
                resp = await client.post(f"{bridge_url}/gesture", json={"gesture": gesture, "step_s": float(step_s)})
            elif act == "look_at":
                resp = await client.post(
                    f"{bridge_url}/look_at",
                    json={"yaw": float(yaw), "pitch": float(pitch), "step_s": float(step_s)},
                )
            elif act == "walk":
                resp = await client.post(
                    f"{bridge_url}/walk",
                    json={"vx": float(vx), "yaw_rate": float(yaw_rate), "step_s": float(step_s)},
                )
            else:  # stop
                resp = await client.post(f"{bridge_url}/stop", json={"step_s": float(step_s)})
            if resp.status_code != 200:
                return {
                    "ok": False,
                    "status_code": resp.status_code,
                    "detail": f"Bridge O4 ({bridge_url}) a répondu HTTP {resp.status_code}.",
                }
            data = resp.json() if resp.content else {}
            return data if isinstance(data, dict) else {"ok": True, "data": data}
    except Exception as exc:
        return {
            "ok": False,
            "reachable": False,
            "detail": f"Bridge O4 injoignable ({bridge_url}) : {exc}. Lancer `python -m o4_sim.bridge_server`.",
        }


async def win10_pc_mode(
    mode: str = "status",
    start_strata: bool = False,
    vr: bool = False,
    battlenet: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Pilote les modes PC Windows .10 via Agent_IA (:5005) : status, studio_ia, jeu, bureau, night_prep."""
    target = (mode or "status").strip().lower()
    if target not in _WIN10_PC_MODES:
        return {
            "ok": False,
            "error": "invalid_mode",
            "detail": f"Mode inconnu '{mode}'. Autorisés : {', '.join(_WIN10_PC_MODES)}.",
            "allowed_modes": list(_WIN10_PC_MODES),
        }
    agent_url = (os.getenv("LBG_WINDOWS_AGENT_URL", "").strip() or "http://192.168.0.10:5005").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=3.0)) as client:
            if target == "status":
                resp = await client.get(f"{agent_url}/pc/mode")
            else:
                resp = await client.post(
                    f"{agent_url}/pc/mode",
                    json={
                        "mode": target,
                        "start_strata": bool(start_strata),
                        "vr": bool(vr),
                        "battlenet": bool(battlenet),
                        "dry_run": bool(dry_run),
                    },
                )
            if resp.status_code != 200:
                return {
                    "ok": False,
                    "status_code": resp.status_code,
                    "detail": f"Agent_IA .10 /pc/mode a répondu HTTP {resp.status_code}.",
                }
            data = resp.json() if resp.content else {}
            return data if isinstance(data, dict) else {"ok": True, "data": data}
    except Exception as exc:
        return {
            "ok": False,
            "reachable": False,
            "detail": f"Agent_IA .10 injoignable ({exc}). Vérifier que .10 est allumé.",
        }


async def win10_run_lbg_script(
    script_name: str,
    args: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Prépare ou tente d'exécuter un script LBG allowlisté sous tools/ sur Windows .10 (jamais de simulation)."""
    name = (script_name or "").strip()
    if not _SAFE_WIN_SCRIPT_RE.fullmatch(name):
        return {
            "ok": False,
            "error": "invalid_script_name",
            "detail": "Nom de script refusé : seuls ^[A-Za-z0-9_.-]+\\.(ps1|cmd)$ dans tools/ sont autorisés.",
        }
    ws = get_workspace()
    local_script = (ws / "tools" / name).resolve()
    tools_root = (ws / "tools").resolve()
    if tools_root not in local_script.parents or not local_script.is_file():
        return {
            "ok": False,
            "error": "script_not_found",
            "detail": f"Script introuvable dans tools/ : {name}",
        }
    clean_args: list[str] = []
    for raw_arg in args or []:
        s = str(raw_arg).strip()
        if not s:
            continue
        if _UNSAFE_WIN_ARG_RE.search(s):
            return {
                "ok": False,
                "error": "unsafe_argument",
                "detail": f"Argument refusé (caractères shell interdits) : {s[:40]}",
            }
        clean_args.append(s)

    win_path = f"A:\\LBG_Studios\\tools\\{name}"
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "script_name": name,
            "win_path": win_path,
            "args": clean_args,
        }

    agent_url = (os.getenv("LBG_WINDOWS_AGENT_URL", "").strip() or "http://192.168.0.10:5005").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(6.0, connect=2.5)) as client:
            h = await client.get(f"{agent_url}/healthz")
            if h.status_code != 200:
                return {
                    "ok": False,
                    "reachable": False,
                    "win_path": win_path,
                    "detail": f"Agent_IA .10 indisponible (HTTP {h.status_code}).",
                }
            hdata = h.json() if h.content else {}
            desktop_info = hdata.get("desktop") if isinstance(hdata, dict) else {}
            if isinstance(desktop_info, dict) and desktop_info.get("approval_gate_active"):
                return {
                    "ok": False,
                    "requires_manual_or_approval": True,
                    "win_path": win_path,
                    "args": clean_args,
                    "detail": (
                        "Agent_IA .10 a approval_gate_active=true (exécution shell non autorisée sans validation). "
                        f"Exécuter manuellement sur .10 : {win_path}"
                    ),
                }
            r = await client.post(
                f"{agent_url}/execute",
                json={"action": "run_lbg_script", "params": {"script": win_path, "args": clean_args}},
            )
            if r.status_code == 200:
                body = r.json() if r.content else {}
                if isinstance(body, dict) and body.get("status") == "success":
                    return {"ok": True, "win_path": win_path, "args": clean_args, "result": body.get("result")}
            return {
                "ok": False,
                "requires_manual_or_approval": True,
                "win_path": win_path,
                "args": clean_args,
                "detail": f"Action run_lbg_script non supportée ou refusée sur Agent_IA (HTTP {r.status_code}).",
            }
    except Exception as exc:
        return {
            "ok": False,
            "reachable": False,
            "win_path": win_path,
            "detail": f"Windows .10 injoignable ({type(exc).__name__}: {exc}).",
        }


async def manage_claude_queue(
    action: str = "list",
    task_id: str = "",
    title: str = "",
    prompt: str = "",
    handoff: str = "",
    verify_cmd: str = "",
    backend: str = "110",
    status: str = "",
    timeout_s: int = 0,
    model_profile: str = "",
    mesures_path: str | None = None,
    queue_path: str | None = None,
) -> dict[str, Any]:
    """Pilote la file d'attente FIFO Claude Code (.110:8085 ou .10:8085) dans docs/claude_queue.json."""
    ws = get_workspace()
    act = (action or "list").strip().lower()
    qfile = Path(queue_path) if queue_path else (ws / "docs" / "claude_queue.json")
    runner_script = ws / "tools" / "claude_queue_runner.py"

    def _load() -> dict[str, Any]:
        if not qfile.exists():
            return {"version": 1, "tasks": []}
        return json.loads(qfile.read_text(encoding="utf-8"))

    def _save(data: dict[str, Any]) -> None:
        qfile.parent.mkdir(parents=True, exist_ok=True)
        tmp = qfile.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(qfile)

    def _probe_slot_110_busy() -> bool:
        slots_url = (
            os.getenv("LBG_CLAUDE_SLOTS_URL", "").strip()
            or "http://192.168.0.110:8085/slots"
        )
        try:
            r = httpx.get(slots_url, timeout=0.8)
            if r.status_code != 200:
                return False
            data = r.json()
            return isinstance(data, list) and bool(data) and bool(data[0].get("is_processing", False))
        except Exception:
            return False

    slot_busy = _probe_slot_110_busy()

    if act in ("list", "status"):
        q = _load()
        tasks = q.get("tasks", [])
        return {
            "ok": True,
            "action": act,
            "slot_110_busy": slot_busy,
            "count": len(tasks),
            "tasks": [
                {"id": t.get("id"), "status": t.get("status", "pending"), "title": t.get("title", "")}
                for t in tasks
                if isinstance(t, dict)
            ],
        }

    if act == "add":
        tid = (task_id or "").strip()
        ttitle = (title or "").strip()
        tprompt = (prompt or "").strip()
        if not tid or not ttitle or not tprompt:
            return {"ok": False, "error": "missing_fields", "detail": "task_id, title et prompt sont requis."}
        q = _load()
        tasks = q.setdefault("tasks", [])
        if any(isinstance(t, dict) and t.get("id") == tid for t in tasks):
            return {"ok": False, "error": "duplicate_task_id", "detail": f"Tâche déjà présente : {tid}"}
        entry: dict[str, Any] = {
            "id": tid,
            "title": ttitle,
            "handoff": (handoff or "").strip(),
            "prompt": tprompt,
            "verify_cmd": (verify_cmd or "").strip(),
            "status": "pending",
        }
        if int(timeout_s or 0) > 0:
            entry["timeout_s"] = int(timeout_s)
        if (model_profile or "").strip():
            entry["model_profile"] = model_profile.strip().lower()
        tasks.append(entry)
        _save(q)
        return {"ok": True, "action": "add", "task": entry, "count": len(tasks)}

    if act == "set_status":
        tid = (task_id or "").strip()
        st = (status or "").strip().lower()
        if st not in ("pending", "done", "skipped", "failed"):
            return {"ok": False, "error": "invalid_status"}
        q = _load()
        for t in q.get("tasks", []):
            if isinstance(t, dict) and t.get("id") == tid:
                t["status"] = st
                _save(q)
                return {"ok": True, "action": "set_status", "task_id": tid, "status": st}
        return {"ok": False, "error": "task_not_found", "task_id": tid}

    if act == "run_next":
        b = (backend or "110").strip().lower()
        if b not in ("110", "win10"):
            return {"ok": False, "error": "invalid_backend"}
        if b == "110" and slot_busy:
            return {
                "ok": False,
                "error": "slot_110_busy",
                "detail": "Le slot .110:8085 est déjà occupé ; attendre la fin de la tâche en cours.",
            }
        if not runner_script.is_file():
            return {"ok": False, "error": "runner_missing"}
        log_out = ws / "logs" / "claude_queue_runner.out"
        log_out.parent.mkdir(parents=True, exist_ok=True)
        with log_out.open("a", encoding="utf-8") as fh:
            proc = subprocess.Popen(
                [sys.executable, str(runner_script), "--queue", str(qfile), "run", "--backend", b],
                cwd=str(ws),
                stdout=fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        return {"ok": True, "action": "run_next", "backend": b, "pid": proc.pid, "log": str(log_out)}

    if act == "metrics":
        mpath = Path(mesures_path) if mesures_path else (ws / "logs" / "claude_queue" / "mesures.jsonl")
        if not mpath.is_file():
            return {"ok": True, "action": "metrics", "path": str(mpath), "total": 0, "recent": []}
        records: list[dict[str, Any]] = []
        for line in mpath.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                item = json.loads(s)
                if isinstance(item, dict):
                    records.append(item)
            except Exception:
                continue
        ok_count = sum(1 for r in records if r.get("fin") == "ok")
        hors_delai = sum(1 for r in records if r.get("fin") == "hors_delai")
        return {
            "ok": True,
            "action": "metrics",
            "path": str(mpath),
            "total": len(records),
            "ok_count": ok_count,
            "hors_delai_count": hors_delai,
            "total_duree_s": round(sum(float(r.get("duree_s") or 0.0) for r in records), 2),
            "tokens": {
                "entree": sum(int(r.get("entree") or 0) for r in records),
                "sortie": sum(int(r.get("sortie") or 0) for r in records),
                "cache": sum(int(r.get("cache") or 0) for r in records),
            },
            "recent": records[-10:],
        }

    return {"ok": False, "error": "unknown_action", "detail": f"Action inconnue : {act}"}


async def run_animatic_to_anime(
    stage: str = "villa_terrace",
    avatar: str = "Lia_NeonEcho.vrm",
    style_preset: str = "cyber_anime",
    prompt_override: str = "",
    duration_sec: float = 5.0,
    strength: float = 0.82,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Chaîne une animatique 3D Godot vers un rendu anime IA via Wan 2.1 VACE Canny (.10:8188)."""
    ws = get_workspace()
    script = ws / "tools" / "studio_content_engine" / "animatic_to_anime_pipeline.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else sys.executable

    cmd = [
        python_exe,
        str(script),
        "--stage",
        stage or "villa_terrace",
        "--avatar",
        avatar or "Lia_NeonEcho.vrm",
        "--preset",
        style_preset or "cyber_anime",
        "--duration",
        str(duration_sec),
        "--strength",
        str(strength),
    ]
    if prompt_override.strip():
        cmd.extend(["--prompt", prompt_override.strip()])
    if dry_run:
        cmd.append("--dry-run")

    req_timeout = 45.0 if dry_run else 560.0
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=req_timeout)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if not stdout:
            return {"ok": False, "error": f"animatic_to_anime rc={proc.returncode}: {stderr[-300:]}"}
        return json.loads(stdout)
    except Exception as exc:
        return {"ok": False, "error": f"Erreur run_animatic_to_anime : {type(exc).__name__}: {exc}"}


async def generate_showcase_10s(
    avatar_stem: str = "",
    image_path: str = "",
    subject: str = "",
    preset: str = "avatar_boutique",
    prompt_shot1: str = "",
    prompt_shot2: str = "",
    width: int = 512,
    height: int = 896,
    frames_per_shot: int = 121,
    wait_and_stitch: bool = True,
    queue_promo: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Produit une vidéo Vitrine 10s 9:16 (2x5s enchaînés Wan 2.2 TI2V 5B sur .10:8188) pour un avatar 3D ou une photo produit."""
    ws = get_workspace()
    script = ws / "tools" / "gladys_cinematic_pipeline.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else "python3"

    cmd = [
        python_exe,
        str(script),
        "showcase-10s",
        "--preset",
        preset if preset in ("avatar_boutique", "product_fashion", "cyber_hero") else "avatar_boutique",
        "--width",
        str(width),
        "--height",
        str(height),
        "--frames-per-shot",
        str(frames_per_shot),
    ]
    if avatar_stem.strip():
        cmd.extend(["--avatar", avatar_stem.strip()])
    if image_path.strip():
        resolved = _resolve_safe_path(image_path.strip())
        cmd.extend(["--image", str(resolved)])
    if subject.strip():
        cmd.extend(["--subject", subject.strip()])
    if prompt_shot1.strip():
        cmd.extend(["--prompt-shot1", prompt_shot1.strip()])
    if prompt_shot2.strip():
        cmd.extend(["--prompt-shot2", prompt_shot2.strip()])
    if not wait_and_stitch:
        cmd.append("--no-wait")
    if queue_promo:
        cmd.append("--queue-promo")
    if dry_run:
        cmd.append("--dry-run")

    timeout_s = 90.0 if (dry_run or not wait_and_stitch) else 1500.0
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            return {"ok": False, "error": f"showcase_10s rc={proc.returncode}: {stderr[-300:] or stdout[-300:]}"}
        return json.loads(stdout)
    except Exception as exc:
        return {"ok": False, "error": f"Erreur generate_showcase_10s : {type(exc).__name__}: {exc}"}


async def youtube_outliers_packaging(
    action: str = "scan",
    channels: list[str] | None = None,
    min_multiplier: float = 3.0,
    title: str = "",
    channel_name: str = "",
    thumb_hook: str = "",
    thumb_sub: str = "",
    hook_text: str = "",
    description: str = "",
    topic: str = "",
    count: int = 3,
    csv_path: str = "",
    hours_per_week: float = 4.0,
    weeks: int = 4,
) -> dict[str, Any]:
    """Suite YouTube locale 0 € (/yt-viral, /yt-package, 21 hooks + scorer, /yt-retention, /yt-plan)."""
    ws = get_workspace()
    script = ws / "tools" / "studio_content_engine" / "youtube_outliers_packaging.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else "python3"

    act = (action or "scan").strip().lower()
    if act == "bend":
        if not title.strip():
            return {"ok": False, "error": "title requis pour action='bend'"}
        cmd = [python_exe, str(script), "bend", "--title", title, "--channel", channel_name, "--mult", str(min_multiplier)]
    elif act == "audit":
        if not title.strip() or not thumb_hook.strip():
            return {"ok": False, "error": "title et thumb_hook requis pour action='audit'"}
        cmd = [
            python_exe,
            str(script),
            "audit",
            "--title",
            title,
            "--thumb-hook",
            thumb_hook,
            "--thumb-sub",
            thumb_sub,
            "--hook",
            hook_text,
            "--description",
            description,
        ]
    elif act == "hooks":
        cmd = [python_exe, str(script), "hooks", "--count", str(count)]
        if topic.strip():
            cmd.extend(["--topic", topic.strip()])
    elif act in ("score_hook", "score-hook"):
        if not hook_text.strip():
            return {"ok": False, "error": "hook_text requis pour action='score_hook'"}
        cmd = [python_exe, str(script), "score-hook", "--hook", hook_text]
    elif act == "retention":
        if not csv_path.strip():
            return {"ok": False, "error": "csv_path requis pour action='retention'"}
        resolved_csv = _resolve_safe_path(csv_path)
        cmd = [python_exe, str(script), "retention", "--csv", str(resolved_csv)]
    elif act == "plan":
        cmd = [python_exe, str(script), "plan", "--hours-per-week", str(hours_per_week), "--weeks", str(weeks)]
    else:
        cmd = [python_exe, str(script), "scan", "--min-mult", str(min_multiplier), "--max-videos", "15"]
        if channels:
            cmd.append("--channels")
            cmd.extend([str(c) for c in channels[:6]])

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=120.0)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            return {"ok": False, "error": f"youtube_outliers rc={proc.returncode}: {stderr[-300:] or stdout[-300:]}"}
        return json.loads(stdout)
    except Exception as exc:
        return {"ok": False, "error": f"Erreur youtube_outliers_packaging : {type(exc).__name__}: {exc}"}


async def generate_micro_sketch_25s(
    preset: str = "scrapaltai_campfire",
    concept: str = "",
    avatar_stem: str = "",
    backend: str = "wan_vace",
    submit_comfyui: bool = False,
) -> dict[str, Any]:
    """Génère un micro-sketch viral 25s sans dialogue (8 plans + twist + SFX + 8 workflows ComfyUI Wan VACE/LTX-2)."""
    ws = get_workspace()
    script = ws / "tools" / "studio_content_engine" / "micro_sketch_builder.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else "python3"

    cmd = [python_exe, str(script), "--backend", backend if backend in ("wan_vace", "ltx2") else "wan_vace"]
    if concept.strip():
        cmd.extend(["--concept", concept.strip()])
    elif preset:
        cmd.extend(["--preset", preset])
    if avatar_stem.strip():
        cmd.extend(["--avatar", avatar_stem.strip()])
    if submit_comfyui:
        cmd.append("--submit-comfyui")

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=120.0)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            return {"ok": False, "error": f"micro_sketch rc={proc.returncode}: {stderr[-300:] or stdout[-300:]}"}
        return json.loads(stdout)
    except Exception as exc:
        return {"ok": False, "error": f"Erreur generate_micro_sketch_25s : {type(exc).__name__}: {exc}"}


# ---------------------------------------------------------------------------
# Accès documentaire PC Windows (via Agent_IA .10:5005 /invoke sécurisé)
# ---------------------------------------------------------------------------


def _windows_agent_url() -> str:
    for key in ("LBG_AGENT_DESKTOP_URL", "CORTEX_AGENT_DESKTOP_URL", "AGENT_WINDOWS_URL"):
        cand = (os.getenv(key) or "").strip()
        if cand and not cand.endswith(":1") and "127.0.0.1:1" not in cand:
            return cand.rstrip("/")
    return "http://192.168.0.10:5005"


def _windows_approval_token() -> str:
    return (
        (os.getenv("LBG_DESKTOP_APPROVAL_TOKEN") or "").strip()
        or (os.getenv("LBG_DEVOPS_APPROVAL_TOKEN") or "").strip()
        or "confirmed"
    )


async def _invoke_windows_agent(
    desktop_action: dict[str, Any],
    *,
    text: str = "",
    timeout_s: float = 25.0,
) -> dict[str, Any]:
    """Appelle POST /invoke sur l'agent Windows (.10:5005) avec approval token + allowlist."""
    import httpx

    url = f"{_windows_agent_url()}/invoke"
    payload = {
        "actor_id": "gladys:pc_docs",
        "text": text,
        "context": {
            "desktop_dry_run": False,
            "desktop_approval": _windows_approval_token(),
            "desktop_action": desktop_action,
        },
    }
    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            resp = await client.post(url, json=payload)
        if resp.status_code != 200:
            return {
                "ok": False,
                "error": f"Agent Windows HTTP {resp.status_code} ({url}) : {resp.text[:300]}",
            }
        data = resp.json()
        if not isinstance(data, dict):
            return {"ok": False, "error": "Réponse agent Windows invalide"}
        return data
    except Exception as exc:
        return {
            "ok": False,
            "error": (
                f"Agent Windows injoignable ({url}) : {type(exc).__name__}: {exc}. "
                "Vérifier que le PC Windows (.10) est allumé et Agent_IA actif sur le port 5005."
            ),
        }


async def pc_list_dir(path: str, max_depth: int = 2, max_entries: int = 200) -> dict[str, Any]:
    """Liste les fichiers d'un dossier autorisé sur le PC Windows (ex: C:\\Users\\sdesh\\Documents\\Laura)."""
    if not path or not path.strip():
        return {"ok": False, "error": "Champ 'path' requis (ex: C:\\Users\\sdesh\\Documents\\Laura)."}
    return await _invoke_windows_agent(
        {"kind": "list_dir", "path": path.strip(), "max_depth": max_depth, "max_entries": max_entries},
        text=f"list_dir {path}",
    )


async def pc_read_document(path: str, max_chars: int = 24000) -> dict[str, Any]:
    """Lit le texte d'un document autorisé sur le PC Windows (.txt, .md, .docx, .odt, .rtf, .pdf)."""
    if not path or not path.strip():
        return {"ok": False, "error": "Champ 'path' requis."}
    return await _invoke_windows_agent(
        {"kind": "read_document", "path": path.strip(), "max_chars": max_chars},
        text=f"read_document {path}",
    )


async def pc_write_document(
    path: str,
    content: str,
    overwrite: bool = True,
    open_in_editor: bool = False,
) -> dict[str, Any]:
    """Crée ou met à jour un document (.md, .txt, .html, .docx) dans un dossier autorisé du PC Windows."""
    if not path or not path.strip():
        return {"ok": False, "error": "Champ 'path' requis."}
    return await _invoke_windows_agent(
        {
            "kind": "write_document",
            "path": path.strip(),
            "content": content,
            "overwrite": overwrite,
            "open_in_editor": open_in_editor,
        },
        text=f"write_document {path}",
    )


async def pc_sort_images(
    path: str = "",
    limit: int = 25,
    dry_run: bool = True,
    vlm_model: str = "",
    action: str = "batch",
    batch_size: int = 20,
) -> dict[str, Any]:
    """Trie par lots ou en tâche de fond continue les images d'un dossier (Windows O:\\... via .10:5005 ou local) via le VLM local."""
    ws = get_workspace()
    script = ws / "tools" / "studio_content_engine" / "win10_image_sorter.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else sys.executable

    act = (action or "batch").strip().lower()
    if act not in ("batch", "start_bg", "status", "stop"):
        return {"ok": False, "error": f"Action invalide '{action}' (attendu: batch | start_bg | status | stop)."}

    clean_path = (path or "").strip()
    if act in ("status", "stop"):
        cmd = [python_exe, str(script), "--bg-action", act]
        timeout_s = 15.0
    elif act == "start_bg":
        if not clean_path:
            return {"ok": False, "error": "Champ 'path' requis pour action='start_bg'."}
        eff_bs = max(1, min(int(batch_size or 20), 200))
        cmd = [python_exe, str(script), "--path", clean_path, "--bg-action", "start", "--batch-size", str(eff_bs)]
        if (vlm_model or "").strip():
            cmd.extend(["--vlm-model", vlm_model.strip()])
        timeout_s = 30.0
    else:
        if not clean_path:
            return {"ok": False, "error": "Champ 'path' requis pour action='batch'."}
        eff_limit = max(1, min(int(limit or 25), 200))
        cmd = [python_exe, str(script), "--path", clean_path, "--limit", str(eff_limit)]
        if not dry_run:
            cmd.append("--apply")
        if (vlm_model or "").strip():
            cmd.extend(["--vlm-model", vlm_model.strip()])
        timeout_s = 120.0 if dry_run else 350.0
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if not stdout:
            return {"ok": False, "error": f"win10_image_sorter rc={proc.returncode}: {stderr[-300:]}"}
        return json.loads(stdout)
    except asyncio.TimeoutError:
        try:
            proc.kill()
            await proc.wait()
        except Exception:
            pass
        return {"ok": False, "timeout": True, "error": f"Timeout pc_sort_images ({int(timeout_s)}s) dépassé."}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur pc_sort_images : {type(exc).__name__}: {exc}"}


async def image_to_vrm_pipeline(
    source_path: str,
    name: str = "",
    mode: str = "remix",
    batch_limit: int = 3,
    dry_run: bool = False,
    vlm_model: str = "",
) -> dict[str, Any]:
    """Analyse une image d'inspiration (ou dossier) via VLM local puis génère un vrai avatar VRM 1.0 + GLB via blender_vrm_factory.py."""
    clean_src = (source_path or "").strip()
    if not clean_src:
        return {"ok": False, "error": "Champ 'source_path' requis."}
    safe_mode = (mode or "remix").strip().lower()
    if safe_mode not in ("remix", "mpfb"):
        return {"ok": False, "error": f"mode invalide '{mode}' (attendu: remix | mpfb)."}
    ws = get_workspace()
    script = ws / "tools" / "studio_content_engine" / "image_to_vrm_pipeline.py"
    if not script.is_file():
        return {"ok": False, "error": f"Script introuvable : {script}"}
    py_bin = ws / "packages" / "cortex" / ".venv" / "bin" / "python"
    python_exe = str(py_bin) if py_bin.is_file() else sys.executable

    eff_limit = max(1, min(int(batch_limit or 3), 10))
    cmd = [
        python_exe,
        str(script),
        "--source",
        clean_src,
        "--mode",
        safe_mode,
        "--batch-limit",
        str(eff_limit),
    ]
    if (name or "").strip():
        cmd.extend(["--name", name.strip()])
    if dry_run:
        cmd.append("--dry-run")
    if (vlm_model or "").strip():
        cmd.extend(["--vlm-model", vlm_model.strip()])

    timeout_s = 120.0 if dry_run else 590.0
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if not stdout:
            return {"ok": False, "error": f"image_to_vrm_pipeline rc={proc.returncode}: {stderr[-300:]}"}
        return json.loads(stdout)
    except asyncio.TimeoutError:
        try:
            proc.kill()
            await proc.wait()
        except Exception:
            pass
        return {"ok": False, "timeout": True, "error": f"Timeout image_to_vrm_pipeline ({int(timeout_s)}s) dépassé."}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur image_to_vrm_pipeline : {type(exc).__name__}: {exc}"}


# ---------------------------------------------------------------------------
# Pont Antigravity (sessions, transcripts, orchestration CLI, RELAY_HANDOFF.md)
# ---------------------------------------------------------------------------

_AGY_QUOTA_RE = re.compile(
    r"(?i)(\bquota\b|rate[\s_-]*limit|\b429\b|resource_exhausted|weekly\s+limit|"
    r"5h\s+limit|limit\s+remaining|out\s+of\s+credits|ai\s+credit|usage\s+limit|"
    r"MAX_TOKEN_BUDGET_EXCEEDED)"
)


def _antigravity_brain_dir() -> Path:
    env_dir = (os.getenv("LBG_ANTIGRAVITY_BRAIN_DIR") or "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return (Path.home() / ".gemini" / "antigravity" / "brain").resolve()


def _extract_last_user_from_transcript(transcript_file: Path, max_chars: int = 180) -> str:
    if not transcript_file.is_file():
        return ""
    try:
        lines = transcript_file.read_text(encoding="utf-8", errors="replace").splitlines()
        for raw in reversed(lines[-40:]):
            raw = raw.strip()
            if not raw:
                continue
            item = json.loads(raw)
            if isinstance(item, dict) and item.get("type") == "USER_INPUT":
                txt = str(item.get("content") or "").strip()
                txt = re.sub(r"</?USER_REQUEST>", "", txt).strip()
                txt = re.sub(r"\s+", " ", txt)
                return txt[:max_chars]
    except Exception:
        pass
    return ""


async def antigravity_list_sessions(limit: int = 10) -> dict[str, Any]:
    """Liste les sessions Antigravity récentes depuis ~/.gemini/antigravity/brain (lecture seule)."""
    brain_dir = _antigravity_brain_dir()
    if not brain_dir.is_dir():
        return {"ok": False, "error": f"Dossier Antigravity introuvable : {brain_dir}", "sessions": []}

    cap = max(1, min(int(limit or 10), 30))
    candidates: list[tuple[float, Path]] = []
    for entry in brain_dir.iterdir():
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        tr = entry / ".system_generated" / "logs" / "transcript.jsonl"
        try:
            mtime = tr.stat().st_mtime if tr.is_file() else entry.stat().st_mtime
            candidates.append((mtime, entry))
        except OSError:
            continue

    candidates.sort(key=lambda t: t[0], reverse=True)
    sessions: list[dict[str, Any]] = []
    for mtime, folder in candidates[:cap]:
        tr = folder / ".system_generated" / "logs" / "transcript.jsonl"
        sessions.append(
            {
                "conversation_id": folder.name,
                "updated_epoch": int(mtime),
                "has_transcript": tr.is_file(),
                "last_user_input": _extract_last_user_from_transcript(tr),
            }
        )
    return {"ok": True, "brain_dir": str(brain_dir), "count": len(sessions), "sessions": sessions}


async def antigravity_read_transcript(
    conversation_id: str = "latest",
    max_entries: int = 12,
) -> dict[str, Any]:
    """Lit un extrait compact du transcript.jsonl d'une conversation Antigravity."""
    brain_dir = _antigravity_brain_dir()
    if not brain_dir.is_dir():
        return {"ok": False, "error": f"Dossier Antigravity introuvable : {brain_dir}"}

    cid = (conversation_id or "latest").strip()
    if cid == "latest":
        listed = await antigravity_list_sessions(limit=5)
        sessions = listed.get("sessions") or []
        with_tr = [s for s in sessions if s.get("has_transcript")]
        pick = with_tr[0] if with_tr else (sessions[0] if sessions else None)
        if not pick:
            return {"ok": False, "error": "Aucune session Antigravity trouvée."}
        cid = str(pick["conversation_id"])

    if not re.fullmatch(r"[A-Za-z0-9_.-]+", cid):
        return {"ok": False, "error": f"conversation_id invalide : {cid}"}

    target_dir = (brain_dir / cid).resolve()
    if not target_dir.is_relative_to(brain_dir) or target_dir == brain_dir:
        return {"ok": False, "error": f"Chemin hors périmètre Antigravity : {cid}"}

    tr_file = target_dir / ".system_generated" / "logs" / "transcript.jsonl"
    if not tr_file.is_file():
        return {"ok": False, "conversation_id": cid, "error": f"Transcript absent : {tr_file}"}

    cap = max(1, min(int(max_entries or 12), 40))
    lines = tr_file.read_text(encoding="utf-8", errors="replace").splitlines()
    entries: list[dict[str, Any]] = []
    for raw in lines[-cap:]:
        raw = raw.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        content = str(obj.get("content") or obj.get("thinking") or "").strip()
        content = re.sub(r"</?USER_REQUEST>", "", content).strip()
        content = re.sub(r"\s+", " ", content)
        entries.append(
            {
                "step_index": obj.get("step_index"),
                "source": obj.get("source") or "",
                "type": obj.get("type") or "",
                "status": obj.get("status") or "",
                "model": obj.get("model") or "",
                "excerpt": content[:400],
            }
        )

    return {
        "ok": True,
        "conversation_id": cid,
        "total_lines": len(lines),
        "returned": len(entries),
        "entries": entries,
    }


def _load_claude_sub_env() -> dict[str, str]:
    """Construit l'environnement de sous-processus Claude Code (.110:8085, ~/.claude/settings.json)."""
    sub_env = os.environ.copy()
    settings_path = Path.home() / ".claude" / "settings.json"
    if settings_path.is_file():
        try:
            data = json.loads(settings_path.read_text(encoding="utf-8", errors="replace"))
            env_block = data.get("env") if isinstance(data, dict) else None
            if isinstance(env_block, dict):
                for key, val in env_block.items():
                    if isinstance(key, str) and isinstance(val, str):
                        sub_env.setdefault(key, val)
        except Exception:
            pass
    sub_env.setdefault("ANTHROPIC_BASE_URL", os.getenv("LBG_LLAMA_SERVER_URL", "http://192.168.0.110:8085").rstrip("/"))
    sub_env.setdefault("ANTHROPIC_AUTH_TOKEN", "ollama")
    if not (sub_env.get("ANTHROPIC_API_KEY") or "").strip():
        sub_env["ANTHROPIC_API_KEY"] = (sub_env.get("ANTHROPIC_AUTH_TOKEN") or "").strip() or "ollama"
    return sub_env


def _check_llama_110_slot_busy(base_url: str) -> bool:
    """Sonde `/slots` de llama-server (.110:8085) pour éviter d'empiler une requête sur un slot actif."""
    if (os.getenv("LBG_LOCAL_CODER_SKIP_SLOT_CHECK") or "").strip() == "1":
        return False
    clean_base = (base_url or "").strip().rstrip("/")
    if clean_base.endswith("/v1"):
        clean_base = clean_base[:-3].rstrip("/")
    if not clean_base:
        return False
    import urllib.request

    slots_url = f"{clean_base}/slots"
    try:
        req = urllib.request.Request(slots_url, method="GET")
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        payload = json.loads(raw)
        if isinstance(payload, list):
            return any(isinstance(s, dict) and s.get("is_processing") is True for s in payload)
    except Exception:
        return False
    return False


async def local_coder_run(
    prompt: str,
    engine: str = "claude",
    mode: str = "accept-edits",
    target_files: list[str] | None = None,
    timeout_s: int = 240,
) -> dict[str, Any]:
    """Délègue une tâche de code locale 0 € sur .110:8085 à Claude Code (priorité) ou Cline (secours)."""
    import shutil
    import tempfile

    try:
        import fcntl
    except ImportError:
        fcntl = None  # type: ignore[assignment]

    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        return {"ok": False, "error": "Champ 'prompt' requis."}

    safe_engine = (engine or "claude").strip().lower()
    if safe_engine not in {"claude", "cline"}:
        return {
            "ok": False,
            "error": f"Engine invalide '{engine}' (attendu: claude | cline).",
        }

    safe_mode = (mode or "accept-edits").strip().lower()
    if safe_mode not in {"accept-edits", "plan", "auto"}:
        safe_mode = "accept-edits"

    clean_targets: list[str] = []
    if isinstance(target_files, list):
        for item in target_files:
            if not isinstance(item, str):
                continue
            cand = item.strip()
            if not cand or ".." in Path(cand).parts:
                continue
            clean_targets.append(cand)

    full_prompt = (
        f"Fichiers cibles prioritaires : {', '.join(clean_targets)}\n\n{clean_prompt}"
        if clean_targets
        else clean_prompt
    )
    ws = get_workspace()
    applied_skills: list[str] = []
    try:
        distiller = _load_skill_distiller()
        matched = distiller.match_skills(
            clean_prompt,
            top_k=1,
            statuses=("accepted",),
            max_chars_per_skill=1400,
            skills_dir=ws / ".agents" / "skills" / "distilled",
        )
        items = matched.get("matches") if isinstance(matched, dict) else None
        if isinstance(items, list) and items:
            top = items[0]
            slug = str(top.get("slug") or "")
            ver = top.get("version") or 1
            excerpt = str(top.get("excerpt") or "").strip()
            if slug and excerpt:
                full_prompt = (
                    f"Playbook LBG distillé à suivre strictement ({slug} v{ver}) :\n"
                    f"{excerpt}\n\n---\n{full_prompt}"
                )
                applied_skills.append(slug)
    except Exception:
        pass
    bounded_timeout = max(30, min(int(timeout_s or 240), 600))
    sub_env = _load_claude_sub_env()

    if safe_engine == "claude":
        bin_path = (os.getenv("LBG_CLAUDE_BIN") or "").strip() or str(Path.home() / ".local" / "bin" / "claude")
        if not Path(bin_path).is_file():
            found = shutil.which("claude")
            if not found:
                return {"ok": False, "engine": safe_engine, "error": f"Binaire claude introuvable ({bin_path})."}
            bin_path = found
        perm_mode = {"accept-edits": "acceptEdits", "plan": "plan", "auto": "auto"}[safe_mode]
        allowed_tools = {
            "plan": "Read,Glob,Grep",
            "accept-edits": "Read,Edit,Write,Glob,Grep",
            "auto": "Read,Edit,Write,Glob,Grep,Bash",
        }[safe_mode]
        cmd = [
            bin_path,
            "--bare",
            "--strict-mcp-config",
        ]
        settings_path = Path.home() / ".claude" / "settings.json"
        if settings_path.is_file():
            cmd.extend(["--settings", str(settings_path)])
        cmd.extend([
            "--permission-mode",
            perm_mode,
            "--permission-prompts",
            "none",
            "--allowedTools",
            allowed_tools,
            "--output-format",
            "json",
            "--no-session-persistence",
            "-p",
            full_prompt,
        ])
    else:
        bin_path = (os.getenv("LBG_CLINE_BIN") or "").strip() or str(Path.home() / ".local" / "bin" / "cline")
        if not Path(bin_path).is_file():
            found = shutil.which("cline")
            if not found:
                return {"ok": False, "engine": safe_engine, "error": f"Binaire cline introuvable ({bin_path})."}
            bin_path = found
        cmd = [bin_path, "--json", "-c", str(ws)]
        if safe_mode == "plan":
            cmd.append("-p")
        else:
            cmd.extend(["--auto-approve", "true"])
        cmd.append(full_prompt)

    slot_base_url = sub_env.get("ANTHROPIC_BASE_URL") or os.getenv("LBG_LLAMA_SERVER_URL", "http://192.168.0.110:8085")
    if await asyncio.to_thread(_check_llama_110_slot_busy, slot_base_url):
        return {
            "ok": False,
            "busy": True,
            "slot_busy": True,
            "engine": safe_engine,
            "mode": safe_mode,
            "error": "Le slot .110:8085 est déjà occupé par une autre tâche (ex. Claude/Cline IDE). Réessaie dès qu'il est libre.",
        }

    lock_env = (os.getenv("LBG_LOCAL_CODER_LOCK_FILE") or "").strip()
    lock_path = Path(lock_env) if lock_env else (Path(tempfile.gettempdir()) / "lbg_local_coder_110.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_fd = lock_path.open("a+", encoding="utf-8")
    locked = False
    if fcntl is not None:
        try:
            fcntl.flock(lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except BlockingIOError:
            lock_fd.close()
            return {
                "ok": False,
                "busy": True,
                "engine": safe_engine,
                "mode": safe_mode,
                "error": "Un agent de code local (Claude/Cline) utilise déjà .110:8085. Réessaie après sa fin.",
            }

    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(ws),
            env=sub_env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=bounded_timeout)
        stdout_s = stdout_b.decode("utf-8", errors="replace").strip()
        stderr_s = stderr_b.decode("utf-8", errors="replace").strip()

        parsed_json: dict[str, Any] | None = None
        if stdout_s.startswith("{"):
            try:
                cand = json.loads(stdout_s)
                if isinstance(cand, dict):
                    parsed_json = cand
            except Exception:
                parsed_json = None

        result_text = ""
        is_err = False
        if parsed_json is not None:
            is_err = bool(parsed_json.get("is_error"))
            if "result" in parsed_json and parsed_json.get("result") is not None:
                result_text = str(parsed_json.get("result") or "")[:4000]
        else:
            result_text = stdout_s[:4000]

        ok = proc.returncode == 0 and not is_err
        err_msg = ""
        if not ok:
            if parsed_json and parsed_json.get("error"):
                err_msg = str(parsed_json.get("error"))[:600]
            elif is_err and result_text:
                err_msg = result_text[:600]
            else:
                err_msg = stderr_s[:600] or stdout_s[:600] or f"Exit code {proc.returncode}"

        ret: dict[str, Any] = {
            "ok": ok,
            "engine": safe_engine,
            "mode": safe_mode,
            "returncode": proc.returncode,
            "output": parsed_json if parsed_json is not None else stdout_s[:4000],
            "result_text": result_text,
            "stderr": stderr_s[:1000],
            "error": err_msg,
        }
        if applied_skills:
            ret["applied_skills"] = applied_skills
        return ret
    except asyncio.TimeoutError:
        if proc is not None and proc.returncode is None:
            try:
                proc.kill()
                await proc.wait()
            except Exception:
                pass
        return {
            "ok": False,
            "engine": safe_engine,
            "mode": safe_mode,
            "error": f"Timeout {safe_engine} CLI après {bounded_timeout} s",
        }
    except Exception as exc:
        return {
            "ok": False,
            "engine": safe_engine,
            "mode": safe_mode,
            "error": f"Erreur exécution {safe_engine} : {type(exc).__name__}: {exc}",
        }
    finally:
        if fcntl is not None and locked:
            try:
                fcntl.flock(lock_fd.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
        try:
            lock_fd.close()
        except Exception:
            pass


async def antigravity_run_task(
    prompt: str,
    conversation_id: str = "",
    mode: str = "accept-edits",
    model: str = "",
    timeout_s: int = 180,
) -> dict[str, Any]:
    """Lance une tâche non interactive via le CLI officiel Antigravity (`agy -p`)."""
    import shutil

    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        return {"ok": False, "quota_exhausted": False, "error": "Champ 'prompt' requis."}

    agy_bin = (os.getenv("LBG_AGY_BIN") or "").strip() or str(Path.home() / ".gemini" / "bin" / "agy")
    if not Path(agy_bin).is_file():
        found = shutil.which("agy")
        if not found:
            return {
                "ok": False,
                "quota_exhausted": False,
                "error": f"Binaire agy introuvable ({agy_bin}).",
            }
        agy_bin = found

    allowed_modes = {"accept-edits", "auto", "plan"}
    safe_mode = mode if mode in allowed_modes else "accept-edits"
    cmd = [agy_bin, "-p", clean_prompt, "--output-format", "json", "--mode", safe_mode]
    if conversation_id and conversation_id.strip():
        cmd.extend(["--resume", conversation_id.strip()])
    if model and model.strip():
        cmd.extend(["--model", model.strip()])

    bounded_timeout = max(15, min(int(timeout_s or 180), 600))
    ws = get_workspace()
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(ws),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=bounded_timeout)
        stdout_s = stdout_b.decode("utf-8", errors="replace").strip()
        stderr_s = stderr_b.decode("utf-8", errors="replace").strip()
        combined = f"{stdout_s}\n{stderr_s}".strip()
        quota_hit = bool(_AGY_QUOTA_RE.search(combined))

        parsed_json: dict[str, Any] | None = None
        if stdout_s.startswith("{"):
            try:
                cand = json.loads(stdout_s)
                if isinstance(cand, dict):
                    parsed_json = cand
            except Exception:
                parsed_json = None

        resolved_cid = (
            str(parsed_json.get("conversationId") or parsed_json.get("conversation_id") or "")
            if parsed_json
            else ""
        ) or conversation_id.strip()

        ok = proc.returncode == 0 and not quota_hit
        err_msg = ""
        if not ok:
            err_msg = stderr_s[:600] or stdout_s[:600] or f"Exit code {proc.returncode}"

        return {
            "ok": ok,
            "quota_exhausted": quota_hit,
            "returncode": proc.returncode,
            "conversation_id": resolved_cid,
            "output": parsed_json if parsed_json is not None else stdout_s[:4000],
            "stderr": stderr_s[:1000],
            "error": err_msg,
        }
    except asyncio.TimeoutError:
        return {
            "ok": False,
            "quota_exhausted": False,
            "conversation_id": conversation_id.strip(),
            "error": f"Timeout Antigravity CLI après {bounded_timeout} s",
        }
    except Exception as exc:
        return {
            "ok": False,
            "quota_exhausted": False,
            "conversation_id": conversation_id.strip(),
            "error": f"Erreur exécution agy : {type(exc).__name__}: {exc}",
        }


async def antigravity_write_relay_handoff(
    summary: str,
    objective: str,
    actions: str = "",
    diff_stat: str = "",
    tests_summary: str = "",
    conversation_id: str = "",
    trigger: str = "quota_exhausted",
    model_used: str = "",
    status: str = "PENDING_REVIEW",
) -> dict[str, Any]:
    """Écrit le fichier de passation normalisé `docs/RELAY_HANDOFF.md` pour reprise dans Antigravity."""
    from datetime import datetime, timezone

    ws = get_workspace()
    target = (ws / "docs" / "RELAY_HANDOFF.md").resolve()
    lock_err = _check_file_lock(target)
    if lock_err is not None:
        return lock_err

    safe_status = status.strip().upper() if status and status.strip() else "PENDING_REVIEW"
    now_str = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    md = "\n".join(
        [
            "# Relay Handoff — Gladys → Antigravity",
            "",
            f"- **Status:** {safe_status}",
            f"- **Horodatage:** {now_str}",
            f"- **Conversation ID:** {conversation_id or 'N/A'}",
            f"- **Déclencheur:** {trigger or 'quota_exhausted'}",
            f"- **Modèle local utilisé:** {model_used or 'local'}",
            "",
            "## Objectif repris",
            objective.strip() or "(non spécifié)",
            "",
            "## Synthèse du relais",
            summary.strip() or "(aucune synthèse)",
            "",
            "## Actions exécutées",
            actions.strip() or "- Aucune action outil enregistrée",
            "",
            "## État Git / Diff",
            "```text",
            (diff_stat or "(aucune modification)").strip(),
            "```",
            "",
            "## Tests & vérifications",
            tests_summary.strip() or "(non exécuté)",
            "",
            "## Instructions de reprise dans Antigravity",
            "1. Vérifier `git status` et `git diff` sur les fichiers listés ci-dessus.",
            "2. Valider ou ajuster les changements effectués par le relais local Gladys.",
            "3. Marquer ce handoff comme relu via `python3 tools/gladys_relay_cli.py ack-handoff`.",
            "",
        ]
    )

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(md, encoding="utf-8")
    return {
        "ok": True,
        "path": str(target),
        "status": safe_status,
        "bytes_written": len(md),
    }


def _load_gemini_bridge() -> Any:
    """Charge dynamiquement `tools/gemini_bridge.py` depuis le workspace actif."""
    import importlib.util

    bridge_path = (get_workspace() / "tools" / "gemini_bridge.py").resolve()
    if not bridge_path.is_file():
        raise FileNotFoundError(f"gemini_bridge.py introuvable ({bridge_path}).")
    spec = importlib.util.spec_from_file_location("lbg_gemini_bridge", str(bridge_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Impossible de charger le module depuis {bridge_path}.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def gemini_assist(
    action: str = "ask",
    prompt: str = "",
    url: str = "",
    context: str = "",
    files: list[str] | None = None,
    grounding: bool = False,
    model: str = "",
    backend: str = "auto",
    timeout_s: int = 120,
) -> dict[str, Any]:
    """Assistance Gemini en lecture seule (status, ask, analyze_youtube, second_opinion)."""
    act = (action or "ask").strip().lower()
    allowed_actions = {"status", "ask", "analyze_youtube", "second_opinion"}
    if act not in allowed_actions:
        return {
            "ok": False,
            "error": f"Action invalide '{action}' (attendu: status|ask|analyze_youtube|second_opinion).",
        }

    ws = get_workspace()
    try:
        bridge = _load_gemini_bridge()
    except Exception as exc:
        return {"ok": False, "error": f"Chargement gemini_bridge impossible : {type(exc).__name__}: {exc}"}

    if act == "status":
        return await bridge.gemini_status(workspace=ws)
    if act == "ask":
        return await bridge.gemini_ask(
            prompt,
            model=model,
            grounding=bool(grounding),
            files=files,
            backend=backend,
            timeout_s=timeout_s,
            workspace=ws,
        )
    if act == "analyze_youtube":
        return await bridge.gemini_analyze_youtube(
            url,
            question=prompt,
            model=model,
            backend=backend,
            timeout_s=timeout_s,
            workspace=ws,
        )
    # second_opinion
    return await bridge.gemini_second_opinion(
        prompt,
        context=context,
        files=files,
        model=model,
        backend=backend,
        timeout_s=timeout_s,
        workspace=ws,
    )


def _load_skill_distiller() -> Any:
    """Charge dynamiquement `tools/gladys_skill_distiller.py` depuis le workspace actif."""
    import importlib.util

    path = (get_workspace() / "tools" / "gladys_skill_distiller.py").resolve()
    if not path.is_file():
        raise FileNotFoundError(f"gladys_skill_distiller.py introuvable ({path}).")
    spec = importlib.util.spec_from_file_location("lbg_gladys_skill_distiller", str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Impossible de charger le module depuis {path}.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def skill_distill(
    action: str = "list",
    slug: str = "",
    task_name: str = "",
    description: str = "",
    prompt: str = "",
    steps: list[str] | None = None,
    pitfalls: list[str] | None = None,
    triggers: list[str] | None = None,
    quality_checks: list[str] | None = None,
    trial_mode: str = "isolated",
    enable_thinking: bool = False,
    verify_cmd: str = "",
    student: str = "qwen3_110",
    query: str = "",
    top_k: int = 2,
    include_verified: bool = False,
    dry_run: bool = True,
    force: bool = False,
    timeout_s: int = 300,
) -> dict[str, Any]:
    """Workflow skill-distill LBG : status, list, show, match, draft, trial, promote."""
    act = (action or "list").strip().lower()
    allowed = {"status", "list", "show", "match", "draft", "trial", "promote"}
    if act not in allowed:
        return {"ok": False, "error": f"Action invalide '{action}' (attendu: {'|'.join(sorted(allowed))})."}

    try:
        distiller = _load_skill_distiller()
    except Exception as exc:
        return {"ok": False, "error": f"Chargement gladys_skill_distiller impossible : {type(exc).__name__}: {exc}"}

    skills_dir = get_workspace() / ".agents" / "skills" / "distilled"
    try:
        if act == "status":
            return distiller.status_summary(skills_dir=skills_dir)
        if act == "list":
            return distiller.list_skills(skills_dir=skills_dir)
        if act == "show":
            return distiller.show_skill(slug, skills_dir=skills_dir)
        if act == "match":
            statuses = ("accepted", "verified") if include_verified else ("accepted",)
            return distiller.match_skills(
                query,
                top_k=max(1, min(int(top_k or 2), 5)),
                statuses=statuses,
                skills_dir=skills_dir,
            )
        if act == "draft":
            return distiller.draft_skill(
                slug=slug,
                task_name=task_name or slug,
                description=description,
                prompt=prompt,
                steps=steps,
                pitfalls=pitfalls,
                triggers=triggers,
                quality_checks=quality_checks,
                trial_mode=trial_mode,
                verify_cmd=verify_cmd,
                student=student,
                skills_dir=skills_dir,
            )
        if act == "trial":
            return distiller.run_trial(
                slug,
                dry_run=bool(dry_run),
                student=student or None,
                trial_mode=trial_mode or None,
                enable_thinking=bool(enable_thinking),
                max_timeout_s=timeout_s,
                skills_dir=skills_dir,
            )
        return distiller.promote_skill(slug, force=bool(force), skills_dir=skills_dir)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


async def match_distilled_skills(
    query: str,
    *,
    top_k: int = 2,
    include_verified: bool = False,
) -> dict[str, Any]:
    """Recherche rapide et non bloquante des skills distillés applicables (local ou worker .143)."""
    clean_query = (query or "").strip()
    if not clean_query:
        return {"ok": True, "count": 0, "matches": []}

    safe_top_k = max(1, min(int(top_k or 2), 5))
    worker_url = (os.getenv("LBG_GLADYS_DEV_WORKER_URL") or "").strip().rstrip("/")
    if not worker_url:
        try:
            distiller = _load_skill_distiller()
            statuses = ("accepted", "verified") if include_verified else ("accepted",)
            return distiller.match_skills(
                clean_query,
                top_k=safe_top_k,
                statuses=statuses,
                skills_dir=get_workspace() / ".agents" / "skills" / "distilled",
            )
        except Exception as exc:
            return {"ok": False, "count": 0, "matches": [], "error": f"{type(exc).__name__}: {exc}"}

    token = (os.getenv("LBG_GLADYS_DEV_TOKEN") or "").strip()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Gladys-Token"] = token
    try:
        import httpx

        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.post(
                f"{worker_url}/tool",
                headers=headers,
                json={
                    "tool": "skill_distill",
                    "arguments": {
                        "action": "match",
                        "query": clean_query,
                        "top_k": safe_top_k,
                        "include_verified": bool(include_verified),
                    },
                },
            )
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, dict):
                return data
        return {"ok": False, "count": 0, "matches": [], "error": f"HTTP {resp.status_code}"}
    except Exception as exc:
        return {"ok": False, "count": 0, "matches": [], "error": f"{type(exc).__name__}: {exc}"}


async def morning_briefing(hours: int = 14, save_snapshot: bool = False) -> dict[str, Any]:
    """Récupère le briefing matinal de Lia (infra .156 + vie/comportements MMO .246 + crons de nuit)."""
    try:
        from src.services import morning_briefing as mb  # type: ignore
    except ImportError:
        import morning_briefing as mb  # type: ignore

    return await mb.build_morning_briefing(
        hours=max(1, min(int(hours or 14), 72)),
        save_snapshot=bool(save_snapshot),
    )


def _load_sculta_prop_forge() -> Any:
    """Charge dynamiquement `tools/sculta_prop_forge.py` depuis le workspace actif."""
    import importlib.util

    path = (get_workspace() / "tools" / "sculta_prop_forge.py").resolve()
    if not path.is_file():
        raise FileNotFoundError(f"sculta_prop_forge.py introuvable ({path}).")
    spec = importlib.util.spec_from_file_location("lbg_sculta_prop_forge", str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Impossible de charger le module depuis {path}.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def forge_3d_prop_sculta(
    action: str = "list_presets",
    preset: str = "",
    script_path: str = "",
    name: str = "",
    file_path: str = "",
    view: str = "quad",
    validate_godot: bool = True,
    install_prime_client: bool = False,
    emit_svg: bool = False,
    strict: bool = True,
    timeout_s: int = 90,
) -> dict[str, Any]:
    """Génère ou inspecte des props hard-surface (.glb) sans GPU via Sculta (pure-Rust/WASM)."""
    act = (action or "list_presets").strip().lower()
    if act not in ("list_presets", "build", "inspect"):
        return {"ok": False, "error": f"Action invalide '{action}' (attendu: list_presets|build|inspect)."}
    try:
        forge = _load_sculta_prop_forge()
    except Exception as exc:
        return {"ok": False, "error": f"Chargement sculta_prop_forge impossible : {type(exc).__name__}: {exc}"}

    def _run() -> dict[str, Any]:
        if act == "list_presets":
            return forge.list_presets()
        if act == "inspect":
            return forge.inspect_glb(file_path, timeout_s=max(15, min(int(timeout_s or 45), 120)))
        return forge.build_prop(
            preset=preset,
            script_path=script_path or None,
            name=name,
            view=view or "quad",
            strict=bool(strict),
            emit_svg=bool(emit_svg),
            validate_godot=bool(validate_godot),
            install_prime_client=bool(install_prime_client),
            timeout_s=max(20, min(int(timeout_s or 90), 180)),
        )

    return await asyncio.to_thread(_run)


async def cross_review_output(
    content: str,
    context: str = "",
    producer_model: str = "",
    affected_files: list[str] | None = None,
    mode: str = "auto",
    timeout_s: float = 45.0,
) -> dict[str, Any]:
    """Niveau 4 Vibeworker : relecture croisée déterministe + 2e modèle local indépendant."""
    try:
        from src.services import gladys_cross_review as cr  # type: ignore
    except ImportError:
        import gladys_cross_review as cr  # type: ignore

    return await cr.cross_review_output(
        content,
        context=context,
        producer_model=producer_model,
        affected_files=affected_files,
        mode=mode,
        timeout_s=max(5.0, min(float(timeout_s or 45.0), 120.0)),
    )


async def action_ledger(
    action: str = "status",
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
    limit: int = 30,
) -> dict[str, Any]:
    """Niveau 5 Vibeworker : liste de suivi persistante anti-doublons."""
    try:
        from src.services import gladys_action_ledger as al  # type: ignore
    except ImportError:
        import gladys_action_ledger as al  # type: ignore

    return al.manage_action_ledger(
        action=action,
        dedup_key=dedup_key,
        title=title,
        category=category,
        owner=owner,
        status=status,
        result_summary=result_summary,
        error_summary=error_summary,
        reason=reason,
        reviewed_by=reviewed_by,
        max_runs=max_runs,
        cooldown_s=cooldown_s,
        limit=limit,
    )


async def scrapaltai_world_status(limit: int = 8) -> dict[str, Any]:
    """Récupère l'état live de Scrapaltaï (prime-hub .246:8787 : horloge, PNJ, événements)."""
    try:
        from src.services import world_stream as ws  # type: ignore

        if not callable(getattr(ws, "fetch_world_stream", None)):
            raise ImportError("stub src.services.world_stream")
    except ImportError:
        import world_stream as ws  # type: ignore

    safe_limit = max(1, min(int(limit or 8), 20))
    data = ws.fetch_world_stream(since=0, limit=safe_limit, use_cache=False)
    report = ws.format_world_stream_report(data if isinstance(data, dict) else {})
    events = data.get("events") if isinstance(data, dict) and isinstance(data.get("events"), list) else []
    return {
        "ok": bool(isinstance(data, dict) and data.get("ok")),
        "report": report,
        "events_count": len(events),
    }


_VISION_ALLOWED_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
_VISION_MAX_RAW_BYTES = 4 * 1024 * 1024


def _encode_image_for_vision(img_path: Path, max_dim: int = 1024) -> tuple[str, str, dict[str, Any]]:
    """Encode une image locale en base64 (redimensionnée via Pillow si disponible)."""
    safe_dim = max(128, min(int(max_dim or 1024), 2048))
    ext = img_path.suffix.lower()
    raw_bytes = img_path.read_bytes()

    try:
        from PIL import Image  # type: ignore

        with Image.open(io.BytesIO(raw_bytes)) as im:
            orig_w, orig_h = im.size
            resized = False
            work = im
            if max(orig_w, orig_h) > safe_dim:
                work = im.copy()
                work.thumbnail((safe_dim, safe_dim), Image.Resampling.LANCZOS)
                resized = True

            buf = io.BytesIO()
            if len(raw_bytes) > 1_000_000 or ext in (".jpg", ".jpeg", ".bmp"):
                if work.mode not in ("RGB", "L"):
                    work = work.convert("RGB")
                work.save(buf, format="JPEG", quality=85, optimize=True)
                mime = "image/jpeg"
            else:
                if work.mode not in ("RGBA", "RGB", "L"):
                    work = work.convert("RGBA")
                work.save(buf, format="PNG", optimize=True)
                mime = "image/png"
            encoded_bytes = buf.getvalue()
            w, h = work.size
            return mime, base64.b64encode(encoded_bytes).decode("ascii"), {
                "width": w,
                "height": h,
                "orig_width": orig_w,
                "orig_height": orig_h,
                "bytes": len(encoded_bytes),
                "resized": resized,
            }
    except ImportError:
        if len(raw_bytes) > _VISION_MAX_RAW_BYTES:
            raise ValueError(
                f"Image trop lourde sans Pillow ({len(raw_bytes)} > {_VISION_MAX_RAW_BYTES} octets) : {img_path}"
            )
        mime_map = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".bmp": "image/bmp",
        }
        mime = mime_map.get(ext, "image/png")
        return mime, base64.b64encode(raw_bytes).decode("ascii"), {
            "bytes": len(raw_bytes),
            "resized": False,
        }


def _resolve_vision_endpoints(endpoint_url: str = "") -> list[dict[str, str]]:
    """Construit la liste ordonnée et dédupliquée des endpoints multimodaux locaux."""
    candidates: list[tuple[str, str]] = []
    if (endpoint_url or "").strip():
        candidates.append((endpoint_url.strip(), ""))
    env_vision = (os.getenv("LBG_GLADYS_VISION_URL") or "").strip()
    if env_vision:
        candidates.append((env_vision, os.getenv("LBG_GLADYS_VISION_MODEL", "").strip()))
    env_turbo = (os.getenv("LBG_GLADYS_TURBO_URL") or os.getenv("LBG_OLLAMA_TURBO_URL") or "").strip()
    if env_turbo:
        candidates.append((env_turbo, ""))
    candidates.append(("http://192.168.0.10:8085/v1", ""))
    candidates.append(("http://192.168.0.10:8086/v1", ""))
    ollama_host = (os.getenv("LBG_OLLAMA_E4B_HOST") or "http://192.168.0.111:11434").strip()
    if not ollama_host.startswith("http"):
        ollama_host = f"http://{ollama_host}:11434"
    candidates.append((ollama_host, os.getenv("LBG_GLADYS_VISION_FALLBACK_MODEL", "huihui_ai/gemma-4-abliterated:E4b-qat")))

    seen: set[str] = set()
    resolved: list[dict[str, str]] = []
    for raw_url, default_model in candidates:
        base = raw_url.rstrip("/")
        if not base or base in seen:
            continue
        seen.add(base)
        is_openai = base.endswith("/v1") or ":8085" in base or ":8086" in base or ":8080" in base
        resolved.append({
            "base": base if (not is_openai or base.endswith("/v1")) else f"{base}/v1",
            "kind": "openai" if is_openai else "ollama",
            "default_model": default_model,
        })
    return resolved


def _vision_auth_headers(base_url: str, api_key: str = "") -> dict[str, str]:
    """Construit le header Bearer pour les endpoints OpenAI protégés (ex. Strata :8080)."""
    token = (
        (api_key or "").strip()
        or (os.getenv("LBG_GLADYS_VISION_API_KEY") or "").strip()
        or (os.getenv("LBG_GLADYS_TURBO_API_KEY") or "").strip()
    )
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


async def inspect_image(
    path: str,
    question: str = "Analyse cette image : décris ce qui est visible et liste les 3 défauts visuels majeurs à corriger.",
    ref_path: str = "",
    max_dim: int = 1024,
    endpoint_url: str = "",
    model: str = "",
    api_key: str = "",
    timeout_s: float = 60.0,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Inspecte un rendu PNG/JPG (ou compare rendu vs maquette ref_path) via un VLM local (.10/.111)."""
    try:
        target = _resolve_safe_path(path)
    except PermissionError as exc:
        return {"ok": False, "error": "forbidden_path", "detail": str(exc)}
    if not target.is_file():
        return {"ok": False, "error": "file_not_found", "path": str(target)}
    if target.suffix.lower() not in _VISION_ALLOWED_EXTS:
        return {
            "ok": False,
            "error": "unsupported_extension",
            "path": str(target),
            "allowed": sorted(_VISION_ALLOWED_EXTS),
        }

    ref_target: Path | None = None
    if (ref_path or "").strip():
        try:
            ref_target = _resolve_safe_path(ref_path.strip())
        except PermissionError as exc:
            return {"ok": False, "error": "forbidden_ref_path", "detail": str(exc)}
        if not ref_target.is_file():
            return {"ok": False, "error": "ref_file_not_found", "ref_path": str(ref_target)}
        if ref_target.suffix.lower() not in _VISION_ALLOWED_EXTS:
            return {
                "ok": False,
                "error": "unsupported_ref_extension",
                "ref_path": str(ref_target),
                "allowed": sorted(_VISION_ALLOWED_EXTS),
            }

    try:
        target_mime, target_b64, target_meta = _encode_image_for_vision(target, max_dim=max_dim)
        ref_encoded: tuple[str, str, dict[str, Any]] | None = None
        if ref_target is not None:
            ref_encoded = _encode_image_for_vision(ref_target, max_dim=max_dim)
    except Exception as exc:
        return {"ok": False, "error": f"encode_error: {type(exc).__name__}: {exc}"}

    endpoints = _resolve_vision_endpoints(endpoint_url)
    q_text = (question or "").strip() or (
        "Analyse cette image : décris ce qui est visible et liste les 3 défauts visuels majeurs à corriger."
    )
    if ref_encoded is not None:
        prompt_text = (
            "Image 1 = maquette de référence. Image 2 = rendu généré à évaluer.\n"
            f"Consigne : {q_text}\n"
            "Compare fidèlement Image 2 à Image 1 (silhouette, proportions, orientation, éclairage, défauts) "
            "et liste exactement les 3 défauts majeurs à corriger en priorité."
        )
    else:
        prompt_text = q_text

    if dry_run:
        images_meta = [{"role": "render", "path": str(target), "mime": target_mime, **target_meta}]
        if ref_encoded is not None and ref_target is not None:
            images_meta.insert(0, {"role": "reference", "path": str(ref_target), "mime": ref_encoded[0], **ref_encoded[2]})
        return {
            "ok": True,
            "dry_run": True,
            "path": str(target),
            "ref_path": str(ref_target) if ref_target else "",
            "has_reference": ref_target is not None,
            "question": prompt_text,
            "images": images_meta,
            "endpoints": endpoints,
        }

    eff_timeout = max(10.0, min(float(timeout_s or 60.0), 180.0))
    attempts: list[dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=httpx.Timeout(eff_timeout, connect=2.5)) as client:
        for ep in endpoints:
            base = ep["base"]
            kind = ep["kind"]
            used_model = (model or "").strip() or ep["default_model"]
            try:
                if kind == "openai":
                    auth_headers = _vision_auth_headers(base, api_key=api_key)
                    if not used_model:
                        try:
                            m_resp = await client.get(f"{base}/models", headers=auth_headers or None, timeout=1.8)
                            if m_resp.status_code == 200:
                                m_data = m_resp.json()
                                first = ((m_data.get("data") or m_data.get("models") or [{}])[0]) or {}
                                used_model = str(first.get("id") or first.get("name") or "local-vision")
                        except Exception:
                            used_model = "local-vision"
                    if not used_model:
                        used_model = "local-vision"

                    content_parts: list[dict[str, Any]] = [{"type": "text", "text": prompt_text}]
                    if ref_encoded is not None:
                        content_parts.append(
                            {"type": "image_url", "image_url": {"url": f"data:{ref_encoded[0]};base64,{ref_encoded[1]}"}}
                        )
                    content_parts.append(
                        {"type": "image_url", "image_url": {"url": f"data:{target_mime};base64,{target_b64}"}}
                    )
                    payload = {
                        "model": used_model,
                        "messages": [{"role": "user", "content": content_parts}],
                        "max_tokens": 700,
                        "temperature": 0.2,
                        "chat_template_kwargs": {"enable_thinking": False},
                    }
                    resp = await client.post(
                        f"{base}/chat/completions",
                        json=payload,
                        headers=auth_headers or None,
                    )
                    if resp.status_code != 200:
                        attempts.append({"endpoint": base, "status": resp.status_code, "detail": resp.text[:200]})
                        continue
                    data = resp.json()
                    choices = data.get("choices") or []
                    msg = (choices[0].get("message") or {}) if choices else {}
                    text = str(msg.get("content") or "").strip()
                    if not text:
                        attempts.append({"endpoint": base, "status": 200, "detail": "empty_content"})
                        continue
                    return {
                        "ok": True,
                        "analysis": text,
                        "endpoint": base,
                        "model": str(data.get("model") or used_model),
                        "path": str(target),
                        "ref_path": str(ref_target) if ref_target else "",
                        "has_reference": ref_target is not None,
                    }

                b64_images = [ref_encoded[1], target_b64] if ref_encoded is not None else [target_b64]
                ollama_model = used_model or "huihui_ai/gemma-4-abliterated:E4b-qat"
                payload_ol = {
                    "model": ollama_model,
                    "messages": [{"role": "user", "content": prompt_text, "images": b64_images}],
                    "stream": False,
                    "think": False,
                }
                resp = await client.post(f"{base}/api/chat", json=payload_ol)
                if resp.status_code != 200:
                    attempts.append({"endpoint": base, "status": resp.status_code, "detail": resp.text[:200]})
                    continue
                data = resp.json()
                text = str((data.get("message") or {}).get("content") or "").strip()
                if not text:
                    attempts.append({"endpoint": base, "status": 200, "detail": "empty_content"})
                    continue
                return {
                    "ok": True,
                    "analysis": text,
                    "endpoint": base,
                    "model": ollama_model,
                    "path": str(target),
                    "ref_path": str(ref_target) if ref_target else "",
                    "has_reference": ref_target is not None,
                }
            except Exception as exc:
                attempts.append({"endpoint": base, "error": f"{type(exc).__name__}: {exc}"})

    return {
        "ok": False,
        "error": "vision_unreachable",
        "path": str(target),
        "attempts": attempts,
    }


# Table de dispatch des fonctions
TOOL_DISPATCH: dict[str, Any] = {
    "read_file": read_file,
    "write_file": write_file,
    "edit_file": edit_file,
    "lock_file": lock_file,
    "unlock_file": unlock_file,
    "list_locked_files": list_locked_files,
    "list_dir": list_dir,
    "grep_search": grep_search,
    "run_command": run_command,
    "search_tools": search_tools,
    "run_code_mode": run_code_mode,
    "web_search": web_search,
    "pc_list_dir": pc_list_dir,
    "pc_read_document": pc_read_document,
    "pc_write_document": pc_write_document,
    "pc_sort_images": pc_sort_images,
    "image_to_vrm_pipeline": image_to_vrm_pipeline,
    "antigravity_list_sessions": antigravity_list_sessions,
    "antigravity_read_transcript": antigravity_read_transcript,
    "local_coder_run": local_coder_run,
    "antigravity_run_task": antigravity_run_task,
    "antigravity_write_relay_handoff": antigravity_write_relay_handoff,
    "gemini_assist": gemini_assist,
    "skill_distill": skill_distill,
    "morning_briefing": morning_briefing,
    "forge_3d_prop_sculta": forge_3d_prop_sculta,
    "cross_review_output": cross_review_output,
    "action_ledger": action_ledger,
    "scrapaltai_world_status": scrapaltai_world_status,
    "create_vrm_avatar_blender": create_vrm_avatar_blender,
    "convert_3d_to_vrm_blender": convert_3d_to_vrm_blender,
    "remix_vrm_avatar_blender": remix_vrm_avatar_blender,
    "build_avatar_shop_pack": build_avatar_shop_pack,
    "render_vrm_turntable_360": render_vrm_turntable_360,
    "cinematic_video_pipeline": cinematic_video_pipeline,
    "generate_3d_prop_comfyui": generate_3d_prop_comfyui,
    "control_avatar_studio_3d": control_avatar_studio_3d,
    "godot_game_forge": godot_game_forge,
    "o4_humanoid_control": o4_humanoid_control,
    "run_animatic_to_anime": run_animatic_to_anime,
    "cli_anything_bridge": cli_anything_bridge,
    "rea_analyze": rea_analyze,
    "generate_showcase_10s": generate_showcase_10s,
    "youtube_outliers_packaging": youtube_outliers_packaging,
    "generate_micro_sketch_25s": generate_micro_sketch_25s,
    "video_to_vrma": video_to_vrma,
    "inspect_image": inspect_image,
    "win10_run_lbg_script": win10_run_lbg_script,
    "win10_pc_mode": win10_pc_mode,
    "manage_claude_queue": manage_claude_queue,
    "proxmox_snapshot": proxmox_snapshot,
}


# Définition compacte des schémas JSON pour OpenAI / llama-server (économie de tokens prefill sur 30B local)
OPENAI_TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Lit un fichier (150 lignes max).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "start_line": {"type": "integer"},
                    "end_line": {"type": "integer"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Crée ou écrase un fichier.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Remplace target par replacement dans un fichier.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "target": {"type": "string"},
                    "replacement": {"type": "string"},
                },
                "required": ["path", "target", "replacement"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "Liste un dossier.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "max_depth": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "grep_search",
            "description": "Cherche un motif dans les fichiers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "path": {"type": "string"},
                    "max_matches": {"type": "integer"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Exécute une commande bash (pytest, ruff, git).",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string"},
                    "timeout_s": {"type": "integer"},
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_tools",
            "description": "Découvre les outils Gladys disponibles (studio_3d, antigravity, windows_pc, core_dev, research) pour les charger à la demande.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "category": {"type": "string"},
                    "limit": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_code_mode",
            "description": "Exécute un script Python dans le namespace `gladys` (probe_topology, glob_files, grep_lines, read_text, blast_radius, search, challenge) en une passe.",
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {"type": "string"},
                    "timeout_s": {"type": "integer"},
                },
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Recherche web locale SearXNG.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_vrm_avatar_blender",
            "description": "Génère dans Blender 5.2 + MPFB2 un avatar 3D original CC0 (.vrm 1.0 + .glb Godot + fiche boutique) pour le studio vidéo, le MMO ou la vente.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Nom du personnage sans espaces (ex: Kora_Pilote)"},
                    "gender": {"type": "number", "description": "0.0=féminin à 1.0=masculin"},
                    "age": {"type": "number", "description": "0.0=jeune à 1.0=senior (0.5=adulte)"},
                    "muscle": {"type": "number", "description": "0.0 à 1.0"},
                    "weight": {"type": "number", "description": "0.0 à 1.0"},
                    "height": {"type": "number", "description": "0.0 à 1.0"},
                    "skin_color": {"type": "string", "description": "Couleur hex peau (ex: #E6B89C)"},
                    "hair_color": {"type": "string", "description": "Couleur hex cheveux"},
                    "outfit_style": {"type": "string", "enum": ["cyber_suit", "tactical_armor", "tunic_mmo", "none"]},
                    "top_color": {"type": "string"},
                    "bottom_color": {"type": "string"},
                    "shoes_color": {"type": "string"},
                    "accent_color": {"type": "string"},
                    "include_visor": {"type": "boolean"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "convert_3d_to_vrm_blender",
            "description": "Convertit dans Blender 5.2 un modèle .glb/.fbx (Tripo3D, Meshy, Mixamo) en VRM 1.0 + GLB Godot, ou une animation .fbx/.bvh en .vrma.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source_path": {"type": "string"},
                    "name": {"type": "string"},
                    "mode": {"type": "string", "enum": ["model", "anim"]},
                },
                "required": ["source_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remix_vrm_avatar_blender",
            "description": "Remix / Kitbash dans Blender 5.2 à partir d'une base .vrm propre (ex: Kora_CC0.vrm, Aurora.vrm, Compagnon.vrm, Mia.vrm, NeonNeko.vrm) : greffe des pièces 3D riggées (horns, halo, cat_ears, visor, headset, wings, pauldrons, cape, backpack, sword_back, tail) et/ou échange la coiffure depuis un autre .vrm, puis exporte .vrm + .glb Godot + fiche boutique.",
            "parameters": {
                "type": "object",
                "properties": {
                    "base_model": {"type": "string", "description": "Fichier .vrm de base (ex: Aurora.vrm, Kora_CC0.vrm, Compagnon.vrm)"},
                    "name": {"type": "string", "description": "Nom du nouvel avatar sans espaces (ex: Aurora_Valkyrie)"},
                    "attachments": {
                        "type": "array",
                        "items": {
                            "type": "string",
                            "enum": [
                                "horns",
                                "halo",
                                "cat_ears",
                                "visor",
                                "headset",
                                "wings",
                                "pauldrons",
                                "cape",
                                "backpack",
                                "sword_back",
                                "tail",
                                "crown",
                                "drone",
                                "staff",
                                "scarf",
                            ],
                        },
                        "description": "Pièces 3D à greffer sur le squelette VRM",
                    },
                    "primary_color": {"type": "string", "description": "Couleur hex armure/métal (ex: #1E293B)"},
                    "accent_color": {"type": "string", "description": "Couleur hex néon/énergie (ex: #00E5FF)"},
                    "swap_hair_model": {"type": "string", "description": "Optionnel : nom d'un autre .vrm dont on emprunte la coiffure"},
                },
                "required": ["base_model", "name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "build_avatar_shop_pack",
            "description": "Génère automatiquement un Pack Boutique 3D CC0 complet prêt pour itch.io / Gumroad / Godot 4 : 4 avatars remixés dans Blender + miniatures Cycles + bannière 1280x720 + cover itch.io 630x500 + bundle ZIP + guide copier-coller (+ clip promo vertical 15s si render_promo=true, + push itch.io via butler si itch_target fourni).",
            "parameters": {
                "type": "object",
                "properties": {
                    "pack_name": {"type": "string", "description": "Nom du pack sans espaces (ex: DarkSciFi_Pack2)"},
                    "theme": {"type": "string", "enum": ["cyber_fantasy", "dark_scifi", "royal_fantasy"], "description": "Thème du pack CC0"},
                    "render_promo": {"type": "boolean", "description": "True pour rendre aussi le clip TikTok/Shorts vertical 15s (30 FPS)"},
                    "itch_target": {"type": "string", "description": "Optionnel : cible butler (ex: sdesharches/mon-pack:assets)"},
                },
                "required": ["pack_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "video_to_vrma",
            "description": "Mocap 3D locale (RTMW3D-x) : vidéo libre/perso ou .bvh → clip .vrma pour Lia.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "video_path": {"type": "string"},
                    "bvh_path": {"type": "string"},
                    "label": {"type": "string"},
                    "mode": {"type": "string", "enum": ["3d", "2d"]},
                    "hands": {"type": "boolean"},
                    "max_seconds": {"type": "number"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lock_file",
            "description": "Verrouille un fichier contre toute modification accidentelle (File Lock).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "unlock_file",
            "description": "Déverrouille un fichier protégé par File Lock.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_locked_files",
            "description": "Liste les fichiers actuellement protégés par File Lock.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "render_vrm_turntable_360",
            "description": "Rend dans Blender 5.2 un turntable 360° split-screen (plein pied + gros plan visage) + sheet 4 vues (0 €, AI Video Consistency).",
            "parameters": {
                "type": "object",
                "properties": {
                    "vrm_model": {"type": "string"},
                    "name": {"type": "string"},
                    "accent_color": {"type": "string"},
                    "frames": {"type": "integer"},
                    "samples": {"type": "integer"},
                    "fps": {"type": "integer"},
                },
                "required": ["vrm_model"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cinematic_video_pipeline",
            "description": "Pilote ComfyUI RTX 3060 (.10:8188) : capabilities/status/generate/v2v (Video-to-Video Wan 2.1 VACE, Wan 2.2 TI2V 5B, LTX-2).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["status", "capabilities", "generate", "v2v"]},
                    "backend": {"type": "string", "enum": ["auto", "wan22_ti2v", "wan_vace", "ltx2", "svd_xt"]},
                    "prompt": {"type": "string"},
                    "ref_image": {"type": "string"},
                    "ref_video": {"type": "string"},
                    "input_video": {"type": "string"},
                    "style_video": {"type": "string"},
                    "style_image": {"type": "string"},
                    "start_sec": {"type": "number"},
                    "duration_sec": {"type": "number"},
                    "control_mode": {"type": "string", "enum": ["canny", "raw"]},
                    "strength": {"type": "number"},
                    "crop_hud": {"type": "boolean"},
                    "steps": {"type": "integer"},
                    "seed": {"type": "integer"},
                    "output_path": {"type": "string"},
                    "width": {"type": "integer"},
                    "height": {"type": "integer"},
                    "frames": {"type": "integer"},
                    "dry_run": {"type": "boolean"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_3d_prop_comfyui",
            "description": "Génère un prop ou accessoire 3D (.glb) localement sur ComfyUI (.10:8188) via Hunyuan3D 2.1 natif ou Direct3D-V3 (MMO/kitbash).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["capabilities", "export-workflows", "generate"]},
                    "image_path": {"type": "string"},
                    "name": {"type": "string"},
                    "backend": {"type": "string", "enum": ["auto", "hunyuan3d_v2", "direct3d_v3"]},
                    "target": {"type": "string", "enum": ["mmo", "shop_cc0", "rd"]},
                    "dry_run": {"type": "boolean"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "control_avatar_studio_3d",
            "description": "Pilote le Studio 3D Godot (:8790 sur .143/.10) : status, set_stage, load_avatar, add_actor, select_actor, remove_actor, spawn_prop, transform_prop, sit_on_prop, set_lighting, set_transform, set_pose, set_expression, place_camera, select_camera, load_storyboard, shoot (tournage auto micro-sketch/MP4), batch, capture_snapshot.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "status | batch | shoot | set_stage | load_avatar | add_actor | select_actor | remove_actor | spawn_prop | transform_prop | remove_prop | sit_on_prop | set_lighting | load_storyboard | set_transform | set_pose | set_expression | set_tints | set_camera_preset | set_camera_orbit | place_camera | select_camera | set_hud | set_playing | capture_snapshot",
                    },
                    "params": {"type": "object"},
                    "url": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "godot_game_forge",
            "description": "Forge Godot 4.6 Gladys (sandbox packages/godot-sandbox/, O2 prod protégé) : godot-mcp (mcp_tools/mcp_call), gltfpack (optimize_glb), Jolt Physics (enable_jolt), addons Terrain3D/LimboAI/Effekseer (install_addon), init_project, validate_project.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "status",
                            "list_addons",
                            "init_project",
                            "enable_jolt",
                            "install_addon",
                            "optimize_glb",
                            "mcp_tools",
                            "mcp_call",
                            "validate_project",
                        ],
                    },
                    "params": {"type": "object"},
                    "dry_run": {"type": "boolean"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "o4_humanoid_control",
            "description": "Pilote le prototype humanoïde simulé O4 MuJoCo (bridge HTTP :8099) : health, status, report, pose (stand/ready_arms/squat), gesture (wave_right/look_around), look_at, walk, stop.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["health", "status", "report", "pose", "gesture", "look_at", "walk", "stop"],
                    },
                    "pose": {"type": "string"},
                    "gesture": {"type": "string"},
                    "yaw": {"type": "number"},
                    "pitch": {"type": "number"},
                    "vx": {"type": "number"},
                    "yaw_rate": {"type": "number"},
                    "step_s": {"type": "number"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "win10_pc_mode",
            "description": "Pilote le mode du PC Windows .10 (Agent_IA :5005) : status, studio_ia (coupe vghd/Steam/VR, libère RTX 3060), jeu (stop Strata, lance Steam/VR/Battle.net), bureau (stop Strata, relance vghd/Rainmeter), night_prep (stop Strata/llama + vérif ComfyUI idle).",
            "parameters": {
                "type": "object",
                "properties": {
                    "mode": {"type": "string", "enum": ["status", "studio_ia", "jeu", "bureau", "night_prep"]},
                    "start_strata": {"type": "boolean"},
                    "vr": {"type": "boolean"},
                    "battlenet": {"type": "boolean"},
                    "dry_run": {"type": "boolean"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "win10_run_lbg_script",
            "description": "Exécute ou prépare un script LBG autorisé sous A:\\LBG_Studios\\tools\\ (*.ps1/*.cmd) sur Windows .10 via Agent_IA. Jamais de simulation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "script_name": {"type": "string", "description": "Nom simple du script dans tools/ (ex: INSTALL_SOUP_QWEN_IMAGE_WIN10.cmd)"},
                    "args": {"type": "array", "items": {"type": "string"}},
                    "dry_run": {"type": "boolean"},
                },
                "required": ["script_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manage_claude_queue",
            "description": "Pilote la file d'attente FIFO Claude Code (docs/claude_queue.json) : list, status, add, set_status, run_next, metrics.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list", "status", "add", "set_status", "run_next", "metrics"]},
                    "task_id": {"type": "string"},
                    "title": {"type": "string"},
                    "prompt": {"type": "string"},
                    "handoff": {"type": "string"},
                    "verify_cmd": {"type": "string"},
                    "backend": {"type": "string", "enum": ["110", "win10"]},
                    "status": {"type": "string", "enum": ["pending", "done", "skipped", "failed"]},
                    "timeout_s": {"type": "integer"},
                    "model_profile": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_animatic_to_anime",
            "description": "Chaîne une animatique 3D Godot (Movie Maker) vers un rendu Anime IA (Wan 2.1 VACE Canny sur .10:8188) avec storyboard DA.",
            "parameters": {
                "type": "object",
                "properties": {
                    "stage": {"type": "string"},
                    "avatar": {"type": "string"},
                    "style_preset": {"type": "string", "enum": ["cyber_anime", "ghibli_warm", "noir_neon", "viking_epic"]},
                    "prompt_override": {"type": "string"},
                    "duration_sec": {"type": "number"},
                    "strength": {"type": "number"},
                    "dry_run": {"type": "boolean"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cli_anything_bridge",
            "description": "Découvre, installe et pilote en `--json` les logiciels desktop open-source sur .143 via CLI-Anything (LibreOffice, GIMP, Inkscape, FreeCAD, Audacity...).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["status", "list", "search", "install", "run"]},
                    "software": {"type": "string", "description": "Nom du logiciel (ex: libreoffice, gimp, freecad)"},
                    "query": {"type": "string"},
                    "args": {"type": "array", "items": {"type": "string"}},
                    "timeout_s": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "rea_analyze",
            "description": (
                "Analyse statique & rétro-ingénierie lecture seule O1 via REA (morluto/rea) : "
                "binaires ELF/PE/Mach-O/Go/Rust/WASM, apps JS/Electron (.asar), APK, SQLite, PCAP. "
                "Actions: status, providers, commands, run."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["status", "providers", "commands", "run"]},
                    "command": {
                        "type": "string",
                        "description": "Sous-commande REA (ex: inspect-artifact, analyze-javascript-application, inspect-binary-layout, inspect-sqlite-database)",
                    },
                    "target": {"type": "string", "description": "Chemin local du fichier ou dossier à analyser"},
                    "args": {"type": "array", "items": {"type": "string"}},
                    "query": {"type": "string", "description": "Filtre pour action='commands'"},
                    "token_limit": {"type": "integer", "description": "Plafond de tokens de sortie (défaut 2500)"},
                    "timeout_s": {"type": "integer", "description": "Timeout en secondes (défaut 60)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_showcase_10s",
            "description": "Génère une vidéo Vitrine TikTok/Shorts 10s verticale 9:16 (2x5s enchaînés Wan 2.2 TI2V 5B sur RTX 3060 .10:8188) pour un avatar 3D boutique (ex: LBG_Nova_Valkyrie, Lia_NeonEcho) ou une photo produit.",
            "parameters": {
                "type": "object",
                "properties": {
                    "avatar_stem": {"type": "string", "description": "Nom dossier avatar vrm_factory (ex: LBG_Nova_Valkyrie, Lia_NeonEcho)"},
                    "image_path": {"type": "string", "description": "Chemin relatif d'une photo produit ou portrait"},
                    "subject": {"type": "string"},
                    "preset": {"type": "string", "enum": ["avatar_boutique", "product_fashion", "cyber_hero"]},
                    "prompt_shot1": {"type": "string"},
                    "prompt_shot2": {"type": "string"},
                    "wait_and_stitch": {"type": "boolean"},
                    "queue_promo": {"type": "boolean"},
                    "dry_run": {"type": "boolean"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "youtube_outliers_packaging",
            "description": "Suite YouTube 0 € : scan outliers (x3), bending Triforce, audit packaging, 21 formules de hooks + scorer, analyse rétention CSV (/yt-retention) et planning mensuel (/yt-plan).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["scan", "bend", "audit", "hooks", "score_hook", "retention", "plan"]},
                    "channels": {"type": "array", "items": {"type": "string"}},
                    "min_multiplier": {"type": "number"},
                    "title": {"type": "string"},
                    "channel_name": {"type": "string"},
                    "thumb_hook": {"type": "string"},
                    "thumb_sub": {"type": "string"},
                    "hook_text": {"type": "string"},
                    "description": {"type": "string"},
                    "topic": {"type": "string"},
                    "count": {"type": "integer"},
                    "csv_path": {"type": "string"},
                    "hours_per_week": {"type": "number"},
                    "weeks": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_micro_sketch_25s",
            "description": "Crée un micro-sketch viral 25s sans dialogue (8 plans 9:16 + twist + SFX + 8 workflows ComfyUI Wan VACE/LTX-2 liés aux avatars Blender 360°).",
            "parameters": {
                "type": "object",
                "properties": {
                    "preset": {"type": "string", "enum": ["scrapaltai_campfire", "cyber_forge_katana", "wrong_loot_box", "lia_server_3am"]},
                    "concept": {"type": "string"},
                    "avatar_stem": {"type": "string"},
                    "backend": {"type": "string", "enum": ["wan_vace", "ltx2"]},
                    "submit_comfyui": {"type": "boolean"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pc_list_dir",
            "description": "Liste un dossier sur le PC Windows de Stève (ex: C:\\Users\\sdesh\\Documents\\Laura) via l'agent Windows (.10:5005).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Chemin Windows complet (ex: C:\\Users\\sdesh\\Documents\\Laura)"},
                    "max_depth": {"type": "integer"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pc_read_document",
            "description": "Lit un document sur le PC Windows (.txt, .md, .docx, .odt, .rtf, .pdf) dans les dossiers autorisés.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Chemin Windows complet du fichier"},
                    "max_chars": {"type": "integer"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pc_write_document",
            "description": "Écrit un document (.docx, .md, .txt, .html) dans un dossier autorisé du PC Windows (ex: sauvegarder un CV généré).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Chemin Windows complet du document à créer"},
                    "content": {"type": "string", "description": "Contenu texte ou Markdown (converti automatiquement si .docx)"},
                    "overwrite": {"type": "boolean"},
                    "open_in_editor": {"type": "boolean"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pc_sort_images",
            "description": (
                "Trie visuellement les images d'un dossier (Windows O:\\... via .10:5005 ou local) "
                "dans 5 sous-dossiers (01_personnages_vrm, 02_creatures_monstres, 03_equipements_armes, "
                "04_decors_architecture, 05_ui_concepts_divers) via le VLM local. "
                "action='batch' (défaut, dry_run=true par défaut), "
                "'start_bg' (tri complet continu en tâche de fond sur .143), "
                "'status' (avancement en direct du job continu), 'stop' (arrêt propre)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["batch", "start_bg", "status", "stop"], "description": "Mode d'exécution (défaut: batch)."},
                    "path": {"type": "string", "description": "Dossier contenant les images (requis pour batch et start_bg)."},
                    "limit": {"type": "integer", "description": "Nombre max d'images pour action='batch' (défaut 25, max 200)."},
                    "batch_size": {"type": "integer", "description": "Taille de lot pour action='start_bg' (défaut 20)."},
                    "dry_run": {"type": "boolean", "description": "True = aperçu JSON sans déplacer, False = déplace réellement."},
                    "vlm_model": {"type": "string", "description": "Modèle VLM optionnel à forcer."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "image_to_vrm_pipeline",
            "description": (
                "Analyse une image d'inspiration (ou un dossier 01_personnages_vrm) via le VLM local pour "
                "extraire un brief VRM structuré puis génère réellement un avatar .vrm 1.0 + _godot.glb + miniature "
                "via blender_vrm_factory.py (Blender 5.2 headless sur .143)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "source_path": {"type": "string", "description": "Image ou dossier (Windows O:\\... ou Linux local)."},
                    "name": {"type": "string", "description": "Nom d'avatar optionnel."},
                    "mode": {"type": "string", "enum": ["remix", "mpfb"], "description": "remix (base CC0 + kitbash, défaut) ou mpfb (MakeHuman CC0)."},
                    "batch_limit": {"type": "integer", "description": "Max images si source_path est un dossier (1..10, défaut 3)."},
                    "dry_run": {"type": "boolean", "description": "True = retourne le brief VLM sans lancer Blender."},
                    "vlm_model": {"type": "string", "description": "Modèle VLM optionnel."},
                },
                "required": ["source_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "antigravity_list_sessions",
            "description": "Liste les sessions Antigravity récentes (lecture seule dans ~/.gemini/antigravity/brain).",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "antigravity_read_transcript",
            "description": "Lit les dernières étapes d'une session Antigravity (conversation_id ou 'latest').",
            "parameters": {
                "type": "object",
                "properties": {
                    "conversation_id": {"type": "string"},
                    "max_entries": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "local_coder_run",
            "description": (
                "Délègue une tâche de code locale 0 € sur .110:8085 à Claude Code "
                "(engine='claude', prioritaire) ou Cline (engine='cline', secours). "
                "À utiliser AVANT antigravity_run_task pour économiser les tokens cloud."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {"type": "string"},
                    "engine": {"type": "string", "enum": ["claude", "cline"]},
                    "mode": {"type": "string", "enum": ["accept-edits", "plan", "auto"]},
                    "target_files": {"type": "array", "items": {"type": "string"}},
                    "timeout_s": {"type": "integer"},
                },
                "required": ["prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "antigravity_run_task",
            "description": "Exécute une tâche dans Antigravity via `agy -p` et détecte une éventuelle saturation de quota.",
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {"type": "string"},
                    "conversation_id": {"type": "string"},
                    "mode": {"type": "string", "enum": ["accept-edits", "auto", "plan"]},
                    "model": {"type": "string"},
                    "timeout_s": {"type": "integer"},
                },
                "required": ["prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "antigravity_write_relay_handoff",
            "description": "Écrit le rapport de passation structuré `docs/RELAY_HANDOFF.md` pour reprise dans Antigravity.",
            "parameters": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "objective": {"type": "string"},
                    "actions": {"type": "string"},
                    "diff_stat": {"type": "string"},
                    "tests_summary": {"type": "string"},
                    "conversation_id": {"type": "string"},
                    "trigger": {"type": "string"},
                    "model_used": {"type": "string"},
                    "status": {"type": "string"},
                },
                "required": ["summary", "objective"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gemini_assist",
            "description": (
                "Assistance Gemini en LECTURE SEULE : status, ask (recherche Google si grounding=true), "
                "analyze_youtube (URL vidéo/Short), second_opinion (revue critique). "
                "Ne modifie aucun fichier ; confier ensuite le code à local_coder_run (claude -p 0 €)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["status", "ask", "analyze_youtube", "second_opinion"],
                    },
                    "prompt": {
                        "type": "string",
                        "description": "Question, sujet de second avis, ou question optionnelle pour analyze_youtube.",
                    },
                    "url": {
                        "type": "string",
                        "description": "URL YouTube pour action='analyze_youtube'.",
                    },
                    "context": {
                        "type": "string",
                        "description": "Contexte additionnel pour action='second_opinion'.",
                    },
                    "files": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Max 3 fichiers sûrs relatifs au workspace.",
                    },
                    "grounding": {
                        "type": "boolean",
                        "description": "Active Google Search grounding sur API Gemini.",
                    },
                    "model": {"type": "string"},
                    "backend": {
                        "type": "string",
                        "enum": ["auto", "api", "cli", "agy"],
                    },
                    "timeout_s": {"type": "integer"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "skill_distill",
            "description": (
                "Distille une tâche validée en skill réutilisable SKILL.md pour modèles locaux 0 € "
                "(qwen3_110 ou qwen4_10). Actions : status, list, show, match, draft, trial (dry_run=true par défaut), promote."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["status", "list", "show", "match", "draft", "trial", "promote"],
                    },
                    "slug": {"type": "string", "description": "Identifiant sûr [a-z0-9_-]."},
                    "task_name": {"type": "string"},
                    "description": {"type": "string"},
                    "prompt": {"type": "string", "description": "Prompt de référence de la tâche."},
                    "steps": {"type": "array", "items": {"type": "string"}},
                    "pitfalls": {"type": "array", "items": {"type": "string"}},
                    "triggers": {"type": "array", "items": {"type": "string"}},
                    "quality_checks": {"type": "array", "items": {"type": "string"}},
                    "trial_mode": {"type": "string", "enum": ["isolated", "repo_readonly"]},
                    "verify_cmd": {"type": "string", "description": "Commande de preuve objective."},
                    "student": {"type": "string", "enum": ["qwen3_110", "gladys_110", "qwen4_10"]},
                    "query": {"type": "string", "description": "Requête pour action='match'."},
                    "top_k": {"type": "integer"},
                    "include_verified": {"type": "boolean"},
                    "dry_run": {"type": "boolean"},
                    "force": {"type": "boolean"},
                    "timeout_s": {"type": "integer"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "morning_briefing",
            "description": (
                "Génère le briefing matinal de Lia (lecture seule) : état Uptime Kuma .156, "
                "évolution de la vie et des comportements MMO .246 (PNJ, bâtiments, pistes, événements), "
                "et bilan des crons/webhooks de nuit."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "hours": {"type": "integer", "description": "Fenêtre d'analyse crons/webhooks (défaut 14 h)."},
                    "save_snapshot": {"type": "boolean", "description": "Sauvegarder le snapshot MMO pour le prochain delta."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "forge_3d_prop_sculta",
            "description": (
                "Génère ou inspecte des props 3D hard-surface (.glb) sans GPU via Sculta (pure-Rust/WASM) "
                "pour Godot prime-client. Actions : list_presets, build, inspect."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list_presets", "build", "inspect"]},
                    "preset": {"type": "string", "description": "sci_fi_crate | colony_beacon | terminal_pedestal"},
                    "script_path": {"type": "string", "description": "Chemin vers un script .sculta personnalisé."},
                    "name": {"type": "string"},
                    "file_path": {"type": "string", "description": "Chemin .glb pour action='inspect'."},
                    "view": {"type": "string", "enum": ["quad", "front", "back", "right", "left", "top", "iso"]},
                    "validate_godot": {"type": "boolean"},
                    "install_prime_client": {"type": "boolean"},
                    "emit_svg": {"type": "boolean"},
                    "strict": {"type": "boolean"},
                    "timeout_s": {"type": "integer"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cross_review_output",
            "description": (
                "Niveau 4 fiabilité : relecture croisée d'une proposition/code/plan par garde-fous déterministes "
                "LBG + 2e modèle local indépendant. Retourne verdict (ok/issues_found/blocked) et anomalies uniquement."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "Proposition, diff, script ou réponse à vérifier."},
                    "context": {"type": "string"},
                    "producer_model": {"type": "string", "description": "Modèle ayant produit la sortie (évite l'auto-relecture)."},
                    "affected_files": {"type": "array", "items": {"type": "string"}},
                    "mode": {"type": "string", "enum": ["auto", "static", "strict"]},
                    "timeout_s": {"type": "number"},
                },
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "action_ledger",
            "description": (
                "Niveau 5 fiabilité : liste de suivi persistante anti-doublons (JSON atomique). "
                "Actions : status, list, claim (vérifie si déjà fait/en cours/cooldown), complete, fail, skip, reset (HITL)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["status", "list", "claim", "complete", "fail", "skip", "reset"]},
                    "dedup_key": {"type": "string", "description": "Clé unique stable (ex: relance_client_123)."},
                    "title": {"type": "string"},
                    "category": {"type": "string"},
                    "owner": {"type": "string"},
                    "status": {"type": "string"},
                    "result_summary": {"type": "string"},
                    "error_summary": {"type": "string"},
                    "reason": {"type": "string"},
                    "reviewed_by": {"type": "string"},
                    "max_runs": {"type": "integer"},
                    "cooldown_s": {"type": "number"},
                    "limit": {"type": "integer"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "scrapaltai_world_status",
            "description": "Consulte l'état live du monde Scrapaltaï sur prime-hub (.246:8787) : horloge, PNJ, faits marquants.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Nombre max d'événements (défaut 8)."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_image",
            "description": "Analyse une image PNG/JPG (ou compare un rendu à une maquette ref_path) via le VLM local pour détecter les défauts visuels.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Chemin du rendu ou de la capture à inspecter."},
                    "question": {"type": "string", "description": "Question ou critères visuels à vérifier."},
                    "ref_path": {"type": "string", "description": "Image maquette de référence optionnelle à comparer."},
                    "max_dim": {"type": "integer", "description": "Dimension max en pixels (défaut 1024)."},
                    "dry_run": {"type": "boolean"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "proxmox_snapshot",
            "description": "Gère les snapshots Proxmox VE via token API restreint (list, create, rollback ; jamais delete). create/rollback requièrent confirmation HITL.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list", "create", "rollback"]},
                    "node": {"type": "string", "description": "Nœud autorisé (ex: lbgr720, nuc)."},
                    "vmid": {"type": "string", "description": "Identifiant LXC/VM (2 à 5 chiffres)."},
                    "kind": {"type": "string", "enum": ["lxc", "qemu"]},
                    "snapname": {"type": "string", "description": "Nom du snapshot (requis pour create/rollback)."},
                    "description": {"type": "string"},
                    "dry_run": {"type": "boolean"},
                },
                "required": ["action", "node", "vmid"],
            },
        },
    },
]


async def execute_tool_call_local(tool_name: str, arguments: dict[str, Any] | str) -> dict[str, Any]:
    """Exécute un tool call directement dans le processus local."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except Exception as exc:
            return {"ok": False, "error": f"Arguments JSON invalides : {exc}"}

    if not isinstance(arguments, dict):
        return {"ok": False, "error": f"Arguments doivent être un objet JSON, reçu {type(arguments).__name__}"}

    handler = TOOL_DISPATCH.get(tool_name)
    if not handler:
        return {"ok": False, "error": f"Outil inconnu : {tool_name}. Outils disponibles : {list(TOOL_DISPATCH.keys())}"}

    try:
        return await handler(**arguments)
    except TypeError as exc:
        return {"ok": False, "error": f"Arguments incompatibles pour {tool_name} : {exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur d'exécution de {tool_name} : {type(exc).__name__}: {exc}"}


async def get_active_workspace_label() -> str:
    """Retourne le chemin du workspace réellement ciblé (local ou via worker distant .143)."""
    worker_url = (os.getenv("LBG_GLADYS_DEV_WORKER_URL") or "").strip().rstrip("/")
    if not worker_url:
        return str(get_workspace())
    try:
        import httpx

        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get(f"{worker_url}/health")
        if resp.status_code == 200:
            data = resp.json()
            ws = data.get("workspace") or "?"
            return f"{ws} (worker distant {worker_url})"
        return f"worker indisponible HTTP {resp.status_code} ({worker_url})"
    except Exception as exc:
        return f"worker injoignable ({worker_url} : {type(exc).__name__})"


async def execute_tool_call(tool_name: str, arguments: dict[str, Any] | str) -> dict[str, Any]:
    """Exécute un tool call en local ou le délègue au worker distant (.143) si configuré.

    Si LBG_GLADYS_DEV_WORKER_URL est défini (ex. depuis le conteneur .100), l'exécution
    passe systématiquement par le worker distant sur .143 — jamais de repli silencieux
    sur /app dans le conteneur.
    """
    # Les outils PC Windows (pc_*) appellent directement l'agent Windows (.10:5005)
    # depuis le serveur Compagnon (.100) qui dispose déjà de LBG_DESKTOP_APPROVAL_TOKEN.
    # search_tools et scrapaltai_world_status s'exécutent également côté serveur .100.
    if tool_name in ("pc_list_dir", "pc_read_document", "pc_write_document", "search_tools", "scrapaltai_world_status"):
        return await execute_tool_call_local(tool_name, arguments)

    worker_url = (os.getenv("LBG_GLADYS_DEV_WORKER_URL") or "").strip().rstrip("/")
    if not worker_url:
        return await execute_tool_call_local(tool_name, arguments)

    parsed_args: dict[str, Any] | str = arguments
    if isinstance(arguments, str):
        try:
            parsed_args = json.loads(arguments)
        except Exception as exc:
            return {"ok": False, "error": f"Arguments JSON invalides : {exc}"}

    token = (os.getenv("LBG_GLADYS_DEV_TOKEN") or "").strip()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Gladys-Token"] = token

    req_timeout = 90.0
    if tool_name == "generate_showcase_10s":
        req_timeout = 120.0 if (isinstance(parsed_args, dict) and parsed_args.get("dry_run")) else 1550.0
    elif tool_name == "cinematic_video_pipeline":
        act = str(parsed_args.get("action") or "").lower() if isinstance(parsed_args, dict) else ""
        is_dry = bool(parsed_args.get("dry_run")) if isinstance(parsed_args, dict) else False
        if act == "v2v" and not is_dry:
            req_timeout = 1600.0
        elif act == "generate" and not is_dry:
            req_timeout = 620.0
    elif tool_name in (
        "build_avatar_shop_pack",
        "remix_vrm_avatar_blender",
        "create_vrm_avatar_blender",
        "convert_3d_to_vrm_blender",
        "render_vrm_turntable_360",
        "video_to_vrma",
    ):
        req_timeout = 500.0
    elif tool_name in ("youtube_outliers_packaging", "generate_micro_sketch_25s"):
        req_timeout = 150.0
    elif tool_name == "generate_3d_prop_comfyui":
        req_timeout = 420.0
    elif tool_name == "forge_3d_prop_sculta":
        req_timeout = 120.0
    elif tool_name == "cross_review_output":
        try:
            t_arg = parsed_args.get("timeout_s") if isinstance(parsed_args, dict) else 45
            req_timeout = max(30.0, float(t_arg or 45) + 20.0)
        except Exception:
            req_timeout = 65.0
    elif tool_name == "action_ledger":
        req_timeout = 15.0
    elif tool_name == "control_avatar_studio_3d":
        req_timeout = 75.0
    elif tool_name == "godot_game_forge":
        act = str(parsed_args.get("action") or "").lower() if isinstance(parsed_args, dict) else ""
        if act in ("install_addon", "optimize_glb"):
            req_timeout = 150.0
        elif act in ("mcp_call", "validate_project"):
            req_timeout = 60.0
        else:
            req_timeout = 25.0
    elif tool_name in ("win10_run_lbg_script", "win10_pc_mode", "o4_humanoid_control", "manage_claude_queue", "proxmox_snapshot"):
        req_timeout = 30.0
    elif tool_name == "run_animatic_to_anime":
        req_timeout = 600.0
    elif tool_name == "pc_sort_images":
        sort_act = str(parsed_args.get("action") or "batch").lower() if isinstance(parsed_args, dict) else "batch"
        if sort_act in ("status", "stop", "start_bg"):
            req_timeout = 40.0
        else:
            is_dry = bool(parsed_args.get("dry_run", True)) if isinstance(parsed_args, dict) else True
            req_timeout = 130.0 if is_dry else 365.0
    elif tool_name == "image_to_vrm_pipeline":
        is_dry = bool(parsed_args.get("dry_run", False)) if isinstance(parsed_args, dict) else False
        req_timeout = 130.0 if is_dry else 610.0
    elif tool_name == "inspect_image":
        try:
            t_arg = parsed_args.get("timeout_s") if isinstance(parsed_args, dict) else 60
            req_timeout = max(60.0, float(t_arg or 60) + 15.0)
        except Exception:
            req_timeout = 75.0
    elif tool_name == "cli_anything_bridge":
        act = parsed_args.get("action") if isinstance(parsed_args, dict) else "status"
        if act == "install":
            req_timeout = 210.0
        else:
            try:
                t_arg = parsed_args.get("timeout_s") if isinstance(parsed_args, dict) else 60
                req_timeout = max(90.0, float(t_arg or 60) + 30.0)
            except Exception:
                req_timeout = 90.0
    elif tool_name == "rea_analyze":
        try:
            t_arg = parsed_args.get("timeout_s") if isinstance(parsed_args, dict) else 60
            req_timeout = max(90.0, float(t_arg or 60) + 30.0)
        except Exception:
            req_timeout = 90.0
    elif tool_name == "local_coder_run":
        try:
            t_arg = parsed_args.get("timeout_s") if isinstance(parsed_args, dict) else 240
            req_timeout = max(120.0, float(t_arg or 240) + 30.0)
        except Exception:
            req_timeout = 270.0
    elif tool_name == "antigravity_run_task":
        try:
            t_arg = parsed_args.get("timeout_s") if isinstance(parsed_args, dict) else 180
            req_timeout = max(120.0, float(t_arg or 180) + 30.0)
        except Exception:
            req_timeout = 210.0
    elif tool_name == "gemini_assist":
        try:
            t_arg = parsed_args.get("timeout_s") if isinstance(parsed_args, dict) else 120
            req_timeout = max(90.0, float(t_arg or 120) + 30.0)
        except Exception:
            req_timeout = 150.0
    elif tool_name == "skill_distill":
        try:
            t_arg = parsed_args.get("timeout_s") if isinstance(parsed_args, dict) else 300
            act = str((parsed_args or {}).get("action") or "list").strip().lower() if isinstance(parsed_args, dict) else "list"
            if act == "trial" and not bool((parsed_args or {}).get("dry_run", True)):
                req_timeout = max(120.0, float(t_arg or 300) + 30.0)
            else:
                req_timeout = 45.0
        except Exception:
            req_timeout = 90.0
    elif isinstance(parsed_args, dict) and tool_name == "run_code_mode":
        try:
            req_timeout = max(45.0, float(parsed_args.get("timeout_s") or 30) + 15.0)
        except Exception:
            req_timeout = 45.0
    elif isinstance(parsed_args, dict) and tool_name == "run_command":
        try:
            req_timeout = max(90.0, float(parsed_args.get("timeout_s") or 60) + 15.0)
        except Exception:
            req_timeout = 90.0

    try:
        import httpx

        async with httpx.AsyncClient(timeout=req_timeout) as client:
            resp = await client.post(
                f"{worker_url}/tool",
                headers=headers,
                json={"tool": tool_name, "arguments": parsed_args},
            )
        if resp.status_code != 200:
            return {
                "ok": False,
                "error": f"Worker dev (.143) HTTP {resp.status_code} : {resp.text[:250]}",
            }
        data = resp.json()
        return data if isinstance(data, dict) else {"ok": False, "error": "Réponse worker invalide"}
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Worker dev (.143) injoignable ({worker_url}) : {type(exc).__name__}: {exc}",
        }
