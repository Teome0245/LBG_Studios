#!/usr/bin/env python3
"""Gladys Code AST & Knowledge Graph (Graphify / Blast Radius pour LBG Studios).

Analyse statique de l'arbre syntaxique (AST Python & GDScript) pour :
1. Extraire les symboles (fonctions, classes, routes FastAPI).
2. Détecter le graphe de dépendances et d'imports.
3. Calculer le 'Blast Radius' (zone d'impact en cas de refactoring).
4. Économiser les tokens en injectant un résumé structurel au lieu du code brut.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent


class ASTAnalyzer:
    def __init__(self, root_dir: Path):
        self.root_dir = root_dir
        self.files_map: dict[str, dict[str, Any]] = {}
        self.symbol_to_files: dict[str, set[str]] = {}
        self.import_graph: dict[str, set[str]] = {}

    def scan(self, target_subdirs: list[str] | None = None) -> None:
        """Parcourt les sources Python et GDScript pour construire l'index AST."""
        if not target_subdirs:
            target_subdirs = ["packages/cortex/backend", "packages/cortex/agents"]

        for subdir in target_subdirs:
            base = self.root_dir / subdir
            if not base.exists():
                continue
            for path in base.rglob("*.py"):
                if "__pycache__" in path.parts or ".venv" in path.parts:
                    continue
                self._index_python_file(path)
            for path in base.rglob("*.gd"):
                self._index_gdscript_file(path)

    def _index_python_file(self, path: Path) -> None:
        rel = str(path.relative_to(self.root_dir))
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                content = f.read()
            tree = ast.parse(content, filename=str(path))
        except Exception:
            return

        classes = []
        functions = []
        imports = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                classes.append(node.name)
                self.symbol_to_files.setdefault(node.name, set()).add(rel)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append(node.name)
                self.symbol_to_files.setdefault(node.name, set()).add(rel)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.add(node.module)

        self.files_map[rel] = {
            "type": "python",
            "classes": classes,
            "functions": functions,
            "imports": sorted(list(imports)),
        }
        self.import_graph[rel] = imports

    def _index_gdscript_file(self, path: Path) -> None:
        rel = str(path.relative_to(self.root_dir))
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                content = f.read()
        except Exception:
            return

        classes = re.findall(r"class_name\s+([A-Za-z0-9_]+)", content)
        functions = re.findall(r"func\s+([A-Za-z0-9_]+)\s*\(", content)
        extends = re.findall(r"extends\s+([A-Za-z0-9_\.]+)", content)

        for c in classes:
            self.symbol_to_files.setdefault(c, set()).add(rel)
        for fn in functions:
            self.symbol_to_files.setdefault(fn, set()).add(rel)

        self.files_map[rel] = {
            "type": "gdscript",
            "classes": classes,
            "functions": functions,
            "extends": extends,
        }

    def blast_radius(self, target: str) -> dict[str, Any]:
        """Calcule quels fichiers dépendent directement ou indirectement du symbole ou du fichier."""
        affected_files = set()

        # Si target est un fichier
        if target in self.files_map:
            affected_files.add(target)
            target_stem = Path(target).stem
            # Chercher qui importe ce module ou le nom du fichier
            for fpath, meta in self.files_map.items():
                if fpath == target:
                    continue
                imports = meta.get("imports", [])
                if any(target_stem in imp for imp in imports):
                    affected_files.add(fpath)
            # Chercher qui utilise les classes définies dans ce fichier
            for cls_name in self.files_map[target].get("classes", []):
                for fpath, meta in self.files_map.items():
                    if fpath != target and cls_name in str(meta):
                        affected_files.add(fpath)
        else:
            # Target est un symbole (nom de fonction, classe)
            defined_in = self.symbol_to_files.get(target, set())
            affected_files.update(defined_in)
            for fpath, meta in self.files_map.items():
                if any(target in imp for imp in meta.get("imports", [])):
                    affected_files.add(fpath)

        return {
            "target": target,
            "impact_count": len(affected_files),
            "affected_files": sorted(list(affected_files)),
        }

    def to_mermaid(self, max_nodes: int = 15) -> str:
        """Génère un diagramme Mermaid des dépendances principales."""
        lines = ["graph TD"]
        count = 0
        for fpath, meta in list(self.files_map.items())[:max_nodes]:
            safe_id = re.sub(r"[^A-Za-z0-9_]", "_", fpath)
            fname = Path(fpath).name
            lines.append(f'  {safe_id}["{fname}"]')
            for imp in meta.get("imports", [])[:3]:
                imp_id = re.sub(r"[^A-Za-z0-9_]", "_", imp)
                lines.append(f"  {safe_id} --> {imp_id}")
                count += 1
                if count >= max_nodes * 2:
                    break
        return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Gladys Code AST Knowledge Graph")
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    # Subcommand: scan
    p_scan = subparsers.add_parser("scan", help="Scan et résumé global AST")
    p_scan.add_argument(
        "--dirs", nargs="+", default=["packages/cortex/backend", "packages/cortex/agents"]
    )
    p_scan.add_argument("--json", action="store_true", help="Sortie JSON")

    # Subcommand: impact
    p_impact = subparsers.add_parser(
        "impact", help="Calcul du Blast Radius pour un fichier ou symbole"
    )
    p_impact.add_argument("target", help="Nom du fichier relatif ou du symbole")
    p_impact.add_argument(
        "--dirs", nargs="+", default=["packages/cortex/backend", "packages/cortex/agents"]
    )

    args = parser.parse_args()
    analyzer = ASTAnalyzer(REPO_ROOT)
    analyzer.scan(args.dirs)

    if args.cmd == "scan":
        if args.json:
            print(
                json.dumps(
                    {
                        "total_files": len(analyzer.files_map),
                        "total_symbols": len(analyzer.symbol_to_files),
                        "files": analyzer.files_map,
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
        else:
            print(f"=== [Gladys AST Graph] Scan Terminé ===")
            print(f"Fichiers indexés : {len(analyzer.files_map)}")
            print(f"Symboles uniques : {len(analyzer.symbol_to_files)}")
            print("\nDiagramme Mermaid d'aperçu :")
            print("```mermaid")
            print(analyzer.to_mermaid(10))
            print("```")
    elif args.cmd == "impact":
        res = analyzer.blast_radius(args.target)
        print(f"=== [Gladys Blast Radius] Impact pour '{args.target}' ===")
        print(f"Fichiers potentiellement impactés ({res['impact_count']}) :")
        for f in res["affected_files"]:
            print(f"  - {f}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
