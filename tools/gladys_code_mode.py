#!/usr/bin/env python3
"""Gladys Code Mode — Programmatic Tool Calling Runtime (0€ Token Optimization).

Inspiré du 'Code Mode' / Programmatic Tool Calling (Cloudflare / Anthropic) :
Permet à Gladys d'exécuter un script Python compact orchestrant plusieurs
outils et sondes internes en une seule passe, évitant les allers-retours
MCP coûteux en contexte et en latence.
"""

from __future__ import annotations

import io
import json
import os
import re
import socket
import sys
import traceback
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.gladys_code_ast import ASTAnalyzer
from tools.gladys_devils_advocate import DevilsAdvocate
from tools.gladys_web_search import gladys_search


class GladysNamespace:
    """Namespace des primitives exposées au script en Code Mode."""

    def __init__(self, repo_root: Path):
        self.repo_root = repo_root

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Recherche Web locale via SearXNG 0€."""
        return gladys_search(query, limit=limit)

    def probe(self, host: str, port: int, timeout: float = 1.5) -> bool:
        """Sonde TCP instantanée pour vérifier la disponibilité d'un service LAN."""
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except (OSError, socket.timeout):
            return False

    def probe_topology(self) -> dict[str, Any]:
        """Sonde tous les organes critiques de l'organisme Gladys."""
        targets = {
            "pilot_cortex_140": ("192.168.0.140", 8000),
            "pilot_web_140": ("192.168.0.140", 8080),
            "compagnon_100": ("192.168.0.100", 5174),
            "llama_heavy_110": ("192.168.0.110", 8085),
            "ollama_light_111": ("192.168.0.111", 11434),
            "ollama_turbo_10": ("192.168.0.10", 11434),
            "comfyui_10": ("192.168.0.10", 8188),
            "avatar_studio_143": ("127.0.0.1", 8790),
            "avatar_studio_10": ("192.168.0.10", 8790),
            "prime_hub_246": ("192.168.0.246", 8787),
            "searxng_local": ("127.0.0.1", 8888),
        }
        status = {}
        for name, (host, port) in targets.items():
            status[name] = {"host": host, "port": port, "alive": self.probe(host, port)}
        return status

    def glob_files(self, pattern: str, limit: int = 50) -> list[str]:
        """Liste les fichiers du dépôt correspondant au motif glob (borné et filtré)."""
        ignored = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache"}
        cap = max(1, min(int(limit), 200))
        results: list[str] = []
        for match in sorted(self.repo_root.glob(pattern)):
            if not match.is_file():
                continue
            try:
                rel = match.resolve().relative_to(self.repo_root.resolve())
            except ValueError:
                continue
            if any(part in ignored for part in rel.parts):
                continue
            results.append(str(rel))
            if len(results) >= cap:
                break
        return results

    def grep_lines(self, query: str, relative_path: str = ".", limit: int = 40) -> list[dict[str, Any]]:
        """Recherche une regex légère dans les fichiers texte du dépôt."""
        ignored = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache"}
        exts = (".py", ".js", ".ts", ".vue", ".json", ".md", ".sh", ".gd", ".toml", ".yaml", ".yml", ".txt")
        root = (self.repo_root / relative_path).resolve()
        if not str(root).startswith(str(self.repo_root.resolve())):
            raise PermissionError("Accès interdit hors du monorepo LBG Studios")
        if not root.exists():
            return []
        regex = re.compile(query, re.IGNORECASE)
        cap = max(1, min(int(limit), 100))
        matches: list[dict[str, Any]] = []
        files_to_scan: list[Path] = []
        if root.is_file():
            files_to_scan.append(root)
        else:
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in ignored and not d.startswith(".")]
                for fname in sorted(filenames):
                    if fname.endswith(exts):
                        files_to_scan.append(Path(dirpath) / fname)
        for fpath in files_to_scan:
            try:
                rel = str(fpath.resolve().relative_to(self.repo_root.resolve()))
                with open(fpath, encoding="utf-8", errors="ignore") as f:
                    for line_no, line in enumerate(f, start=1):
                        if regex.search(line):
                            matches.append({"file": rel, "line": line_no, "content": line.strip()[:180]})
                            if len(matches) >= cap:
                                return matches
            except OSError:
                continue
        return matches

    def blast_radius(self, target: str) -> dict[str, Any]:
        """Calcule le rayon d'impact (Blast Radius) d'un fichier ou symbole."""
        analyzer = ASTAnalyzer(self.repo_root)
        analyzer.scan()
        return analyzer.blast_radius(target)

    def challenge(
        self, title: str, description: str = "", files: list[str] | None = None
    ) -> dict[str, Any]:
        """Challenge une proposition via l'agent contradicteur (Devil's Advocate)."""
        da = DevilsAdvocate(self.repo_root)
        return da.challenge(title, description, files)

    def read_text(self, relative_path: str, max_lines: int = 200) -> str:
        """Lit un fichier du dépôt de façon sécurisée."""
        target = (self.repo_root / relative_path).resolve()
        if not str(target).startswith(str(self.repo_root)):
            raise PermissionError("Accès interdit hors du monorepo LBG Studios")
        if not target.exists():
            return f"ERR_FILE_NOT_FOUND: {relative_path}"
        with open(target, encoding="utf-8", errors="replace") as f:
            lines = [f.readline() for _ in range(max_lines)]
        return "".join(lines)

    def cli_anything(self, software: str, args: list[str], timeout_s: int = 45) -> dict[str, Any]:
        """Exécute un harness `cli-anything-<software>` en une passe (retour structuré JSON)."""
        from tools.gladys_cli_anything import run_harness

        return run_harness(software, list(args), cwd=str(self.repo_root), timeout_s=timeout_s)

    def studio_3d(
        self,
        action: str,
        params: dict[str, Any] | None = None,
        url: str | None = None,
    ) -> dict[str, Any]:
        """Pilote le studio 3D Godot (avatar-studio-godot :8790) en temps réel."""
        from tools.gladys_avatar_studio_control import get_studio_status, send_studio_command

        act = (action or "status").strip().lower()
        if act in ("status", "state"):
            return get_studio_status(url=url)
        return send_studio_command(act, params or {}, url=url)

    def godot_forge(
        self,
        action: str = "status",
        params: dict[str, Any] | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Pilote la forge Godot 4.6 Gladys (`tools/gladys_godot_forge.py`)."""
        try:
            from tools.gladys_godot_forge import run_forge_action
        except ImportError:
            import importlib.util

            mod_path = self.repo_root / "tools" / "gladys_godot_forge.py"
            spec = importlib.util.spec_from_file_location("gladys_godot_forge", mod_path)
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            run_forge_action = mod.run_forge_action

        return run_forge_action(action=action, params=params, dry_run=dry_run)


def execute_code_mode(code: str, repo_root: Path | None = None) -> dict[str, Any]:
    """Exécute un bloc de code Python dans le contexte Gladys et capture ses retours."""
    if repo_root is None:
        repo_root = Path(__file__).resolve().parent.parent

    gladys = GladysNamespace(repo_root)

    safe_globals = {
        "__builtins__": __builtins__,
        "gladys": gladys,
        "json": json,
        "Path": Path,
    }

    local_vars: dict[str, Any] = {}
    stdout_capture = io.StringIO()
    stderr_capture = io.StringIO()

    old_stdout = sys.stdout
    old_stderr = sys.stderr

    sys.stdout = stdout_capture
    sys.stderr = stderr_capture

    success = False
    result = None
    error_msg = None

    try:
        # Exécution du code scripté
        exec(code, safe_globals, local_vars)
        success = True
        result = local_vars.get("result", None)
    except Exception as e:
        error_msg = f"{type(e).__name__}: {e}\n{traceback.format_exc()}"
    finally:
        sys.stdout = old_stdout
        sys.stderr = old_stderr

    return {
        "success": success,
        "result": result,
        "stdout": stdout_capture.getvalue().strip(),
        "stderr": stderr_capture.getvalue().strip(),
        "error": error_msg,
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Gladys Code Mode Executor")
    parser.add_argument(
        "-c", "--code", help="Code Python à exécuter (ou lit depuis stdin)"
    )
    parser.add_argument("-f", "--file", help="Fichier de script Python à exécuter")
    args = parser.parse_args()

    if args.file:
        with open(args.file, encoding="utf-8") as f:
            code = f.read()
    elif args.code:
        code = args.code
    else:
        code = sys.stdin.read()

    res = execute_code_mode(code)
    print(json.dumps(res, indent=2, ensure_ascii=False, default=str))
    return 0 if res["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
