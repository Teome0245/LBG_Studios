"""Gladys Dev Tools — Trousseau d'outils de développement local (façon Cursor / Antigravity).

Fournit les primitives d'inspection, d'édition de code, d'exécution shell et de recherche web.
Tous les outils sont exposables au format JSON Schema OpenAI tool-calling.
"""

from __future__ import annotations

import asyncio
import fnmatch
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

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

        return {
            "ok": (returncode == 0),
            "command": command,
            "returncode": returncode,
            "stdout": stdout[-4000:],  # Tronquer si sortie massive
            "stderr": stderr[-2000:],
        }
    except Exception as exc:
        return {"ok": False, "returncode": 1, "error": f"Erreur d'exécution commande : {type(exc).__name__}: {exc}"}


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
    dry_run: bool = False,
) -> dict[str, Any]:
    """Pilote le pipeline vidéo IA local V2 (Wan VACE multi-réf / LTX-2 / SVD-XT sur RTX 3060 .10:8188)."""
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
        cmd = [python_exe, str(script), "generate", "--backend", backend or "auto", "--prompt", prompt]
        if ref_image:
            cmd.extend(["--ref-image", ref_image])
        if ref_video:
            cmd.extend(["--ref-video", ref_video])
        if dry_run:
            cmd.append("--dry-run")
    else:
        cmd = [python_exe, str(script), "capabilities", "--json"]

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(ws),
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=60.0)
        stdout = stdout_b.decode("utf-8", errors="replace").strip()
        stderr = stderr_b.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            return {"ok": False, "error": f"cinematic_pipeline rc={proc.returncode}: {stderr[-300:] or stdout[-300:]}"}
        return json.loads(stdout)
    except Exception as exc:
        return {"ok": False, "error": f"Erreur cinematic_video_pipeline : {type(exc).__name__}: {exc}"}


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
    "web_search": web_search,
    "pc_list_dir": pc_list_dir,
    "pc_read_document": pc_read_document,
    "pc_write_document": pc_write_document,
    "create_vrm_avatar_blender": create_vrm_avatar_blender,
    "convert_3d_to_vrm_blender": convert_3d_to_vrm_blender,
    "remix_vrm_avatar_blender": remix_vrm_avatar_blender,
    "build_avatar_shop_pack": build_avatar_shop_pack,
    "render_vrm_turntable_360": render_vrm_turntable_360,
    "cinematic_video_pipeline": cinematic_video_pipeline,
    "youtube_outliers_packaging": youtube_outliers_packaging,
    "generate_micro_sketch_25s": generate_micro_sketch_25s,
    "video_to_vrma": video_to_vrma,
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
            "description": "Pilote ComfyUI RTX 3060 (.10:8188) : capabilities/status/generate en Wan VACE multi-réf, LTX-2 vidéo+audio ou SVD-XT.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["status", "capabilities", "generate"]},
                    "backend": {"type": "string", "enum": ["auto", "wan_vace", "ltx2", "svd_xt"]},
                    "prompt": {"type": "string"},
                    "ref_image": {"type": "string"},
                    "ref_video": {"type": "string"},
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
    if tool_name in ("pc_list_dir", "pc_read_document", "pc_write_document"):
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
    if tool_name in (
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
