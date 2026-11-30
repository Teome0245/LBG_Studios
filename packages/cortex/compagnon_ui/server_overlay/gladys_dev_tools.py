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
    """Détecte dynamiquement le workspace actif selon l'environnement (local .143, CT .100 /app, ou env)."""
    env_w = os.getenv("LBG_WORKSPACE_ROOT")
    if env_w and Path(env_w).is_dir():
        return Path(env_w).resolve()

    for candidate in ("/home/lbg/Projets/LBG_Studios", "/app", "."):
        p = Path(candidate)
        if p.is_dir():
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
    """Résout le chemin absolu en s'appuyant sur le workspace actif."""
    ws = get_workspace()
    p = Path(rel_or_abs_path)
    if not p.is_absolute():
        p = (ws / p).resolve()
    else:
        p = p.resolve()
    return p


async def read_file(path: str, start_line: int | None = None, end_line: int | None = None) -> dict[str, Any]:
    """Lit le contenu d'un fichier texte avec support de plage de lignes."""
    try:
        resolved = _resolve_safe_path(path)
        if not resolved.is_file():
            return {"ok": False, "error": f"Fichier introuvable : {path}"}

        with open(resolved, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()

        total_lines = len(lines)
        s = max(1, start_line or 1)
        e = min(total_lines, end_line or total_lines)

        selected = lines[s - 1 : e]
        content_with_nums = "".join(f"{i + s}: {line}" for i, line in enumerate(selected))

        return {
            "ok": True,
            "path": str(resolved),
            "start_line": s,
            "end_line": e,
            "total_lines": total_lines,
            "content": content_with_nums,
        }
    except Exception as exc:
        return {"ok": False, "error": f"Erreur lors de la lecture : {type(exc).__name__}: {exc}"}


async def write_file(path: str, content: str, overwrite: bool = True) -> dict[str, Any]:
    """Crée ou remplace le contenu complet d'un fichier."""
    try:
        resolved = _resolve_safe_path(path)
        if resolved.exists() and not overwrite:
            return {"ok": False, "error": f"Le fichier existe déjà et overwrite=False : {path}"}

        resolved.parent.mkdir(parents=True, exist_ok=True)
        with open(resolved, "w", encoding="utf-8") as f:
            f.write(content)

        return {"ok": True, "path": str(resolved), "bytes_written": len(content)}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur lors de l'écriture : {type(exc).__name__}: {exc}"}


async def edit_file(path: str, target: str, replacement: str) -> dict[str, Any]:
    """Remplace un bloc de code exact par un nouveau bloc (style Cursor / Antigravity)."""
    try:
        resolved = _resolve_safe_path(path)
        if not resolved.is_file():
            return {"ok": False, "error": f"Fichier introuvable : {path}"}

        with open(resolved, "r", encoding="utf-8") as f:
            current = f.read()

        if target not in current:
            return {"ok": False, "error": f"Le bloc cible 'target' n'a pas été trouvé dans {path}."}

        count = current.count(target)
        updated = current.replace(target, replacement, 1)

        with open(resolved, "w", encoding="utf-8") as f:
            f.write(updated)

        return {"ok": True, "path": str(resolved), "replacements": 1, "remaining_occurrences": count - 1}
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


# Table de dispatch des fonctions
TOOL_DISPATCH: dict[str, Any] = {
    "read_file": read_file,
    "write_file": write_file,
    "edit_file": edit_file,
    "list_dir": list_dir,
    "grep_search": grep_search,
    "run_command": run_command,
    "web_search": web_search,
}


# Définition des schémas JSON pour OpenAI / llama-server
OPENAI_TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
          "name": "read_file",
          "description": "Lit le contenu d'un fichier texte avec numéros de lignes et option de plage (start_line, end_line).",
          "parameters": {
            "type": "object",
            "properties": {
              "path": {"type": "string", "description": "Chemin relatif ou absolu du fichier à lire."},
              "start_line": {"type": "integer", "description": "Ligne de début (base 1). Optionnel."},
              "end_line": {"type": "integer", "description": "Ligne de fin inclusive. Optionnel."}
            },
            "required": ["path"]
          }
        }
    },
    {
        "type": "function",
        "function": {
          "name": "write_file",
          "description": "Crée ou écrase un fichier avec le contenu spécifié.",
          "parameters": {
            "type": "object",
            "properties": {
              "path": {"type": "string", "description": "Chemin du fichier à écrire."},
              "content": {"type": "string", "description": "Contenu texte complet du fichier."}
            },
            "required": ["path", "content"]
          }
        }
    },
    {
        "type": "function",
        "function": {
          "name": "edit_file",
          "description": "Remplace un bloc de texte exact ('target') par un nouveau bloc ('replacement') dans un fichier existant.",
          "parameters": {
            "type": "object",
            "properties": {
              "path": {"type": "string", "description": "Chemin du fichier à modifier."},
              "target": {"type": "string", "description": "Texte exact à remplacer (doit correspondre mot pour mot)."},
              "replacement": {"type": "string", "description": "Nouveau texte de remplacement."}
            },
            "required": ["path", "target", "replacement"]
          }
        }
    },
    {
        "type": "function",
        "function": {
          "name": "list_dir",
          "description": "Liste les répertoires et fichiers d'un dossier avec filtrage des dossiers parasites (.git, node_modules, etc.).",
          "parameters": {
            "type": "object",
            "properties": {
              "path": {"type": "string", "description": "Dossier à inspecter (défaut '.')."},
              "max_depth": {"type": "integer", "description": "Profondeur maximale de scan (défaut 2)."}
            }
          }
        }
    },
    {
        "type": "function",
        "function": {
          "name": "grep_search",
          "description": "Recherche une chaîne ou regex dans les fichiers source du projet.",
          "parameters": {
            "type": "object",
            "properties": {
              "query": {"type": "string", "description": "Mot-clé ou expression régulière à chercher."},
              "path": {"type": "string", "description": "Dossier ou fichier racine de recherche."},
              "max_matches": {"type": "integer", "description": "Nombre maximum de résultats (défaut 40)."}
            },
            "required": ["query"]
          }
        }
    },
    {
        "type": "function",
        "function": {
          "name": "run_command",
          "description": "Exécute une commande shell bash dans le workspace (tests, git, lint, vérifications système).",
          "parameters": {
            "type": "object",
            "properties": {
              "command": {"type": "string", "description": "Commande bash complète à exécuter."},
              "timeout_s": {"type": "integer", "description": "Délai d'expiration en secondes (défaut 60)."}
            },
            "required": ["command"]
          }
        }
    },
    {
        "type": "function",
        "function": {
          "name": "web_search",
          "description": "Recherche sur le web via le moteur SearXNG local (.143:8888).",
          "parameters": {
            "type": "object",
            "properties": {
              "query": {"type": "string", "description": "Requête de recherche web."},
              "limit": {"type": "integer", "description": "Nombre de résultats souhaités (défaut 5)."}
            },
            "required": ["query"]
          }
        }
    }
]


async def execute_tool_call(tool_name: str, arguments: dict[str, Any] | str) -> dict[str, Any]:
    """Exécute un tool call émis par le modèle de façon asynchrone."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except Exception as exc:
            return {"ok": False, "error": f"Arguments JSON invalides : {exc}"}

    handler = TOOL_DISPATCH.get(tool_name)
    if not handler:
        return {"ok": False, "error": f"Outil inconnu : {tool_name}. Outils disponibles : {list(TOOL_DISPATCH.keys())}"}

    try:
        return await handler(**arguments)
    except TypeError as exc:
        return {"ok": False, "error": f"Arguments incompatibles pour {tool_name} : {exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"Erreur d'exécution de {tool_name} : {type(exc).__name__}: {exc}"}
