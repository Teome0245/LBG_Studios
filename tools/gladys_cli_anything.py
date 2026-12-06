#!/usr/bin/env python3
"""Gladys CLI-Anything Bridge — Pont sécurisé vers `cli-hub` & `cli-anything-*` (.143).

Permet à Gladys et à Code Mode de découvrir, installer et exécuter des harnesses CLI `--json`
pour des logiciels open-source desktop (LibreOffice, GIMP, Inkscape, FreeCAD, Audacity...)
dans un environnement Python isolé (`~/.local/share/lbg-cli-anything-venv`), sans écraser
nos pipelines spécialisés existants (`blender_vrm_worker.py`, `gladys_cinematic_pipeline.py`).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

VENV_DIR = Path(
    os.environ.get(
        "LBG_CLI_ANYTHING_VENV",
        str(Path.home() / ".local" / "share" / "lbg-cli-anything-venv"),
    )
)
VENV_BIN = VENV_DIR / "bin"
LOCAL_BIN_DIR = Path(os.environ.get("LBG_LOCAL_BIN", str(Path.home() / ".local" / "bin")))

HOST_APPS = (
    "libreoffice",
    "gimp",
    "inkscape",
    "freecad",
    "audacity",
    "blender",
    "ffmpeg",
    "magick",
)

PROTECTED_PIPELINES: dict[str, str] = {
    "blender": "Utiliser blender_vrm_worker.py / gladys-blender-mcp pour les avatars VRM et packs boutique.",
    "comfyui": "Utiliser gladys_cinematic_pipeline.py / gladys_3d_prop_pipeline.py pour ComfyUI .10:8188.",
}

_VALID_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,48}$")
_VALID_SOFTWARE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")


def _resolve_cli_hub() -> str | None:
    candidate = VENV_BIN / "cli-hub"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return shutil.which("cli-hub")


def _resolve_harness_bin(software: str) -> str | None:
    bin_name = f"cli-anything-{software}"
    candidate = VENV_BIN / bin_name
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return shutil.which(bin_name)


def _discover_installed_harnesses() -> list[str]:
    names: set[str] = set()
    if VENV_BIN.is_dir():
        for entry in VENV_BIN.iterdir():
            if entry.name.startswith("cli-anything-") and entry.is_file():
                names.add(entry.name.removeprefix("cli-anything-"))
    if LOCAL_BIN_DIR.is_dir():
        for entry in LOCAL_BIN_DIR.iterdir():
            if entry.name.startswith("cli-anything-"):
                names.add(entry.name.removeprefix("cli-anything-"))
    return sorted(names)


def _symlink_new_harnesses() -> list[str]:
    linked: list[str] = []
    if not VENV_BIN.is_dir():
        return linked
    LOCAL_BIN_DIR.mkdir(parents=True, exist_ok=True)
    for entry in sorted(VENV_BIN.iterdir()):
        if entry.name.startswith("cli-anything-") and entry.is_file() and os.access(entry, os.X_OK):
            dest = LOCAL_BIN_DIR / entry.name
            if not dest.exists():
                dest.symlink_to(entry)
                linked.append(str(dest))
    return linked


def get_status() -> dict[str, Any]:
    """Retourne l'état du venv CLI-Anything, des harnesses installés et des apps hôtes .143."""
    cli_hub = _resolve_cli_hub()
    cli_hub_version = None
    if cli_hub:
        try:
            proc = subprocess.run(
                [cli_hub, "--version"],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            if proc.returncode == 0:
                cli_hub_version = (proc.stdout or proc.stderr).strip()
        except Exception:
            cli_hub_version = None

    host_apps: dict[str, dict[str, Any]] = {}
    for app in HOST_APPS:
        found = shutil.which(app)
        host_apps[app] = {"installed": bool(found), "path": found}

    return {
        "ok": bool(cli_hub),
        "venv_dir": str(VENV_DIR),
        "venv_exists": VENV_DIR.is_dir(),
        "cli_hub_bin": cli_hub,
        "cli_hub_version": cli_hub_version,
        "installed_harnesses": _discover_installed_harnesses(),
        "host_apps": host_apps,
        "protected_pipelines": PROTECTED_PIPELINES,
    }


def _parse_json_or_text(raw: str) -> Any:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        return None


def list_harnesses(category: str | None = None, source: str = "harness") -> dict[str, Any]:
    """Liste les harnesses disponibles dans CLI-Hub (avec sortie JSON si disponible)."""
    cli_hub = _resolve_cli_hub()
    if not cli_hub:
        return {"ok": False, "error": "cli-hub introuvable dans le venv isolé."}

    cmd = [cli_hub, "list", "--json"]
    if category and category.strip():
        cmd.extend(["-c", category.strip()])
    if source and source.strip():
        cmd.extend(["-s", source.strip()])

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=25, check=False)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Timeout cli-hub list (25s)"}

    parsed = _parse_json_or_text(proc.stdout)
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "category": category,
        "data": parsed,
        "stdout": "" if parsed is not None else (proc.stdout or "")[:3500],
        "stderr": (proc.stderr or "")[:1500],
    }


def search_harnesses(query: str) -> dict[str, Any]:
    """Recherche un harness dans CLI-Hub par mot-clé."""
    q = (query or "").strip()
    if not q:
        return {"ok": False, "error": "Le paramètre 'query' est requis."}
    cli_hub = _resolve_cli_hub()
    if not cli_hub:
        return {"ok": False, "error": "cli-hub introuvable dans le venv isolé."}

    try:
        proc = subprocess.run(
            [cli_hub, "search", "--json", q],
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Timeout cli-hub search (25s)"}

    parsed = _parse_json_or_text(proc.stdout)
    return {
        "ok": proc.returncode == 0,
        "query": q,
        "returncode": proc.returncode,
        "data": parsed,
        "stdout": "" if parsed is not None else (proc.stdout or "")[:3500],
        "stderr": (proc.stderr or "")[:1500],
    }


def install_harness(name: str, *, allow_protected: bool = False) -> dict[str, Any]:
    """Installe un harness CLI-Anything dans le venv isolé, avec garde-fou sur les pipelines LBG."""
    cleaned = (name or "").strip().lower()
    if not _VALID_NAME_RE.match(cleaned):
        return {"ok": False, "error": f"Nom de harness invalide : '{name}'"}

    if cleaned in PROTECTED_PIPELINES and not allow_protected:
        return {
            "ok": False,
            "protected": True,
            "name": cleaned,
            "error": (
                f"Harness '{cleaned}' bloqué par défaut pour éviter un doublon : "
                f"{PROTECTED_PIPELINES[cleaned]}"
            ),
        }

    cli_hub = _resolve_cli_hub()
    if not cli_hub:
        return {"ok": False, "error": "cli-hub introuvable dans le venv isolé."}

    try:
        proc = subprocess.run(
            [cli_hub, "install", cleaned],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Timeout installation '{cleaned}' (180s)"}

    linked = _symlink_new_harnesses()
    host_bin = shutil.which(cleaned)
    res: dict[str, Any] = {
        "ok": proc.returncode == 0,
        "name": cleaned,
        "returncode": proc.returncode,
        "symlinks_created": linked,
        "harness_bin": _resolve_harness_bin(cleaned),
        "host_app_installed": bool(host_bin),
        "stdout": (proc.stdout or "")[-2500:],
        "stderr": (proc.stderr or "")[-1500:],
    }
    if not host_bin:
        res["host_app_hint"] = (
            f"Le binaire système '{cleaned}' n'est pas installé sur .143 "
            f"(ex: installer le paquet OS pour les opérations nécessitant le backend natif)."
        )
    return res


def run_harness(
    software: str,
    args: list[str],
    *,
    cwd: str | None = None,
    timeout_s: int = 60,
) -> dict[str, Any]:
    """Exécute `cli-anything-<software>` sans shell, avec parsing JSON automatique."""
    cleaned = (software or "").strip().lower()
    if not _VALID_SOFTWARE_RE.match(cleaned):
        return {"ok": False, "error": f"Nom logiciel invalide : '{software}'"}

    bin_path = _resolve_harness_bin(cleaned)
    if not bin_path:
        return {
            "ok": False,
            "error": (
                f"Harness 'cli-anything-{cleaned}' introuvable. "
                f"Installe-le d'abord via install_harness('{cleaned}')."
            ),
        }

    bounded_timeout = max(5, min(int(timeout_s), 180))
    cmd = [bin_path, *[str(a) for a in args]]
    work_dir = cwd if (cwd and Path(cwd).is_dir()) else None

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=work_dir,
            timeout=bounded_timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": 124, "error": f"Timeout cli-anything-{cleaned} ({bounded_timeout}s)"}

    parsed = _parse_json_or_text(proc.stdout)
    return {
        "ok": proc.returncode == 0,
        "software": cleaned,
        "command": cmd,
        "returncode": proc.returncode,
        "parsed_json": parsed,
        "stdout": "" if parsed is not None else (proc.stdout or "")[-3500:],
        "stderr": (proc.stderr or "")[-1500:],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Gladys CLI-Anything Bridge (.143)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Affiche l'état du venv CLI-Anything et des logiciels hôtes")

    p_list = sub.add_parser("list", help="Liste les harnesses CLI-Hub")
    p_list.add_argument("--category", default=None)
    p_list.add_argument("--source", default="harness")

    p_search = sub.add_parser("search", help="Recherche un harness dans CLI-Hub")
    p_search.add_argument("query")

    p_inst = sub.add_parser("install", help="Installe un harness dans le venv isolé")
    p_inst.add_argument("name")
    p_inst.add_argument("--allow-protected", action="store_true")

    p_run = sub.add_parser("run", help="Exécute un harness cli-anything-<software>")
    p_run.add_argument("software")
    p_run.add_argument("--cwd", default=None)
    p_run.add_argument("--timeout", type=int, default=60)
    p_run.add_argument("harness_args", nargs=argparse.REMAINDER)

    args = parser.parse_args()
    if args.cmd == "status":
        res = get_status()
    elif args.cmd == "list":
        res = list_harnesses(category=args.category, source=args.source)
    elif args.cmd == "search":
        res = search_harnesses(args.query)
    elif args.cmd == "install":
        res = install_harness(args.name, allow_protected=args.allow_protected)
    else:
        raw_args = list(args.harness_args or [])
        if raw_args and raw_args[0] == "--":
            raw_args = raw_args[1:]
        res = run_harness(args.software, raw_args, cwd=args.cwd, timeout_s=args.timeout)

    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
