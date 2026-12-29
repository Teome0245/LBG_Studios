#!/usr/bin/env python3
"""Générateur déterministe de cartes de dépendances HTML interactives (style Archify).

Produit des fichiers HTML autonomes hors-ligne (zéro CDN) à partir de l'analyse statique
réelle :
- `packages/cortex` : AST Python (`import` / `from ... import`, résolution interne).
- `packages/prime-hub` : GDScript (`class_name`, `extends`, `preload`, `load`, refs classes).

Détecte les cycles (algorithme de Tarjan / SCC), les hotspots (fan-in / fan-out) et
les modules orphelins. Écrit également `docs/architecture/monorepo_dependency_summary.json`.
"""

from __future__ import annotations

import argparse
import ast
import html
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = REPO_ROOT / "docs" / "architecture"

_SKIP_DIRS = {".venv", "__pycache__", "node_modules", ".godot", ".git", "dist", "build", ".pytest_cache"}
_GD_CLASS_NAME_RE = re.compile(r"^\s*class_name\s+([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE)
_GD_EXTENDS_RE = re.compile(r"^\s*extends\s+([A-Za-z_][A-Za-z0-9_]*|\"res://[^\"]+\")", re.MULTILINE)
_GD_PRELOAD_RE = re.compile(r"""(?:preload|load)\s*\(\s*["'](res://[^"']+\.gd)["']\s*\)""")
_GD_COMMENT_RE = re.compile(r"#.*$", re.MULTILINE)
_GD_STRING_RE = re.compile(r'"""[\s\S]*?"""|"[^"\\]*(?:\\.[^"\\]*)*"|\'[^\'\\]*(?:\\.[^\'\\]*)*\'')


def _is_test_path(rel_path: str) -> bool:
    low = rel_path.lower()
    parts = Path(low).parts
    name = parts[-1] if parts else ""
    return (
        "tests" in parts
        or "test" in parts
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name.endswith("_selftest.gd")
        or name.endswith("_test.gd")
    )


def _count_loc(text: str) -> int:
    return sum(1 for ln in text.splitlines() if ln.strip())


def find_cycles_tarjan(nodes: list[str], edges: list[tuple[str, str]]) -> list[list[str]]:
    """Algorithme de Tarjan (composantes fortement connexes) retournant tous les cycles."""
    adj: dict[str, list[str]] = defaultdict(list)
    node_set = set(nodes)
    self_loops: set[str] = set()
    for src, dst in edges:
        if src not in node_set or dst not in node_set:
            continue
        if src == dst:
            self_loops.add(src)
        else:
            adj[src].append(dst)

    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []

    # Version itérative pour éviter toute RecursionError sur grands graphes
    for start in sorted(node_set):
        if start in indices:
            continue
        call_stack: list[tuple[str, int]] = [(start, 0)]
        indices[start] = lowlink[start] = index_counter
        index_counter += 1
        stack.append(start)
        on_stack.add(start)

        while call_stack:
            v, ni = call_stack[-1]
            neighbors = adj.get(v, [])
            if ni < len(neighbors):
                call_stack[-1] = (v, ni + 1)
                w = neighbors[ni]
                if w not in indices:
                    indices[w] = lowlink[w] = index_counter
                    index_counter += 1
                    stack.append(w)
                    on_stack.add(w)
                    call_stack.append((w, 0))
                elif w in on_stack:
                    lowlink[v] = min(lowlink[v], indices[w])
            else:
                call_stack.pop()
                if call_stack:
                    parent = call_stack[-1][0]
                    lowlink[parent] = min(lowlink[parent], lowlink[v])
                if lowlink[v] == indices[v]:
                    comp: list[str] = []
                    while True:
                        w = stack.pop()
                        on_stack.remove(w)
                        comp.append(w)
                        if w == v:
                            break
                    if len(comp) >= 2:
                        sccs.append(sorted(comp))

    for sl in sorted(self_loops):
        sccs.append([sl])
    sccs.sort(key=lambda c: (-len(c), c[0]))
    return sccs


def _classify_cortex_group(rel_path: str) -> str:
    parts = Path(rel_path).parts
    if not parts:
        return "other"
    if parts[0] == "backend":
        return "backend"
    if parts[0] == "orchestrator":
        return "orchestrator"
    if parts[0] == "agents":
        return "agents"
    if parts[0] == "compagnon_ui":
        if len(parts) > 1 and parts[1] == "server_overlay":
            return "server_overlay"
        return "compagnon_ui"
    if parts[0] in ("infra", "scripts", "tools"):
        return "infra_tools"
    return "other"


def _module_keys_for_py(rel_path: str) -> list[str]:
    p = Path(rel_path)
    no_ext = p.with_suffix("")
    parts = list(no_ext.parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    if not parts:
        return []
    keys = [".".join(parts)]
    # Alias Overlay / backend.src.services.*
    if len(parts) >= 3 and parts[0] == "compagnon_ui" and parts[1] == "server_overlay":
        sub = ".".join(parts[2:])
        keys.append(sub)
        keys.append(f"src.services.{sub}")
        keys.append(f"src.routers.{sub}")
        keys.append(f"src.providers.{sub}")
    # Alias package top-level (ex. backend/api/foo.py -> api.foo non ambigu si unique)
    if len(parts) >= 2 and parts[0] in ("backend", "orchestrator", "agents"):
        keys.append(".".join(parts[1:]))
    return keys


def scan_python_package(root_dir: Path, *, include_tests: bool = False) -> dict[str, Any]:
    """Analyse statiquement un package Python via `ast`."""
    root = root_dir.resolve()
    py_files: list[Path] = []
    for p in sorted(root.rglob("*.py")):
        if any(part in _SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        rel = p.relative_to(root).as_posix()
        if not include_tests and _is_test_path(rel):
            continue
        py_files.append(p)

    node_records: dict[str, dict[str, Any]] = {}
    alias_to_ids: dict[str, set[str]] = defaultdict(set)
    file_texts: dict[str, str] = {}

    for p in py_files:
        rel = p.relative_to(root).as_posix()
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        file_texts[rel] = text
        group = _classify_cortex_group(rel)
        node_records[rel] = {
            "id": rel,
            "label": p.stem if p.name != "__init__.py" else f"{p.parent.name}/__init__",
            "path": rel,
            "group": group,
            "loc": _count_loc(text),
            "symbols": [],
        }
        for key in _module_keys_for_py(rel):
            alias_to_ids[key].add(rel)

    def _resolve_py_target(src_rel: str, mod_name: str, level: int) -> str | None:
        src_parts = Path(src_rel).parts
        if level > 0:
            base_dir_parts = list(src_parts[:-1])
            up = level - 1
            if up > 0:
                base_dir_parts = base_dir_parts[:-up] if up <= len(base_dir_parts) else []
            cand = ".".join(base_dir_parts + ([mod_name] if mod_name else []))
            matches = alias_to_ids.get(cand)
            if matches:
                return sorted(matches)[0]
        if not mod_name:
            return None
        matches = alias_to_ids.get(mod_name)
        if matches:
            if len(matches) == 1:
                return next(iter(matches))
            # Préférer un module du même groupe
            src_group = node_records[src_rel]["group"]
            same_grp = [m for m in matches if node_records[m]["group"] == src_group]
            if len(same_grp) == 1:
                return same_grp[0]
            if same_grp:
                return sorted(same_grp)[0]
            return sorted(matches)[0]
        return None

    edges_set: set[tuple[str, str]] = set()
    edge_kind: dict[tuple[str, str], str] = {}

    for src_rel, text in file_texts.items():
        try:
            tree = ast.parse(text, filename=src_rel)
        except SyntaxError:
            continue
        top_defs = [
            n.name for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        node_records[src_rel]["symbols"] = top_defs[:12]

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    dst = _resolve_py_target(src_rel, alias.name, 0)
                    if dst and dst != src_rel:
                        edges_set.add((src_rel, dst))
                        edge_kind[(src_rel, dst)] = "import"
            elif isinstance(node, ast.ImportFrom):
                base_mod = node.module or ""
                dst = _resolve_py_target(src_rel, base_mod, node.level)
                if dst and dst != src_rel:
                    edges_set.add((src_rel, dst))
                    edge_kind[(src_rel, dst)] = "from_import"
                else:
                    # Essayer `<module>.<alias>` (ex. `from src.services import morning_briefing`)
                    for alias in node.names:
                        if alias.name == "*":
                            continue
                        full = f"{base_mod}.{alias.name}" if base_mod else alias.name
                        dst2 = _resolve_py_target(src_rel, full, node.level)
                        if dst2 and dst2 != src_rel:
                            edges_set.add((src_rel, dst2))
                            edge_kind[(src_rel, dst2)] = "from_import"

    return _finalize_graph(
        title="packages/cortex — Dépendances Python",
        subtitle="Analyse AST statique (backend, orchestrator, agents, server_overlay)",
        root_label="packages/cortex",
        node_records=node_records,
        edges_set=edges_set,
        edge_kind=edge_kind,
    )


def _classify_prime_hub_group(rel_path: str) -> str:
    low = rel_path.lower()
    if "adapters/" in low:
        return "adapters"
    if any(k in low for k in ("http", "auth", "agent_api", "ws", "net", "sync")):
        return "network_api"
    if any(k in low for k in ("db", "store", "paths", "sim", "catalog", "collision", "nav")):
        return "core"
    if any(k in low for k in ("life", "demographics", "mobility", "trails", "wiki", "dialogue", "bot", "caravan", "housing", "events")):
        return "world_life"
    if any(k in low for k in ("combat", "craft", "economy", "bounty", "jedi", "faction", "gcw", "harvester", "ham", "defeat", "cloning", "creature", "droid", "bio", "escort", "hunt", "galaxy", "blueprint")):
        return "gameplay"
    return "other"


def scan_gdscript_package(root_dir: Path, *, include_tests: bool = False) -> dict[str, Any]:
    """Analyse statiquement un projet Godot GDScript (`class_name`, `extends`, `preload`, `load`, refs)."""
    root = root_dir.resolve()
    gd_files: list[Path] = []
    for p in sorted(root.rglob("*.gd")):
        if any(part in _SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        rel = p.relative_to(root).as_posix()
        if not include_tests and _is_test_path(rel):
            continue
        gd_files.append(p)

    node_records: dict[str, dict[str, Any]] = {}
    class_to_id: dict[str, str] = {}
    file_texts: dict[str, str] = {}

    for p in gd_files:
        rel = p.relative_to(root).as_posix()
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        file_texts[rel] = text
        cm = _GD_CLASS_NAME_RE.search(text)
        cls_name = cm.group(1) if cm else ""
        if cls_name:
            class_to_id[cls_name] = rel
        node_records[rel] = {
            "id": rel,
            "label": cls_name or p.stem,
            "path": rel,
            "group": _classify_prime_hub_group(rel),
            "loc": _count_loc(text),
            "symbols": [cls_name] if cls_name else [],
        }

    cls_names = sorted(class_to_id.keys(), key=len, reverse=True)
    cls_pattern = re.compile(r"\b(" + "|".join(re.escape(c) for c in cls_names) + r")\b") if cls_names else None

    edges_set: set[tuple[str, str]] = set()
    edge_kind: dict[tuple[str, str], str] = {}

    for src_rel, text in file_texts.items():
        # 1. preload/load("res://...")
        for m in _GD_PRELOAD_RE.finditer(text):
            target_rel = m.group(1).removeprefix("res://")
            if target_rel in node_records and target_rel != src_rel:
                edges_set.add((src_rel, target_rel))
                edge_kind[(src_rel, target_rel)] = "preload"

        # 2. extends Foo ou "res://..."
        for m in _GD_EXTENDS_RE.finditer(text):
            ext = m.group(1).strip('"')
            if ext.startswith("res://"):
                target_rel = ext.removeprefix("res://")
                if target_rel in node_records and target_rel != src_rel:
                    edges_set.add((src_rel, target_rel))
                    edge_kind[(src_rel, target_rel)] = "extends"
            elif ext in class_to_id and class_to_id[ext] != src_rel:
                dst = class_to_id[ext]
                edges_set.add((src_rel, dst))
                edge_kind[(src_rel, dst)] = "extends"

        # 3. Références aux class_name déclarées dans le code (hors commentaires et strings)
        if cls_pattern is not None:
            stripped = _GD_COMMENT_RE.sub("", _GD_STRING_RE.sub('""', text))
            for m in cls_pattern.finditer(stripped):
                dst = class_to_id[m.group(1)]
                if dst != src_rel and (src_rel, dst) not in edges_set:
                    edges_set.add((src_rel, dst))
                    edge_kind[(src_rel, dst)] = "class_ref"

    return _finalize_graph(
        title="packages/prime-hub — Dépendances GDScript",
        subtitle="Analyse statique (class_name, extends, preload/load, références Hub*)",
        root_label="packages/prime-hub",
        node_records=node_records,
        edges_set=edges_set,
        edge_kind=edge_kind,
    )


def _finalize_graph(
    *,
    title: str,
    subtitle: str,
    root_label: str,
    node_records: dict[str, dict[str, Any]],
    edges_set: set[tuple[str, str]],
    edge_kind: dict[tuple[str, str], str],
) -> dict[str, Any]:
    node_ids = sorted(node_records.keys())
    edges = sorted(edges_set)
    fan_in: Counter[str] = Counter()
    fan_out: Counter[str] = Counter()
    for s, d in edges:
        fan_out[s] += 1
        fan_in[d] += 1

    cycles = find_cycles_tarjan(node_ids, edges)
    cycle_nodes = {n for c in cycles for n in c}

    nodes_out: list[dict[str, Any]] = []
    groups_counter: Counter[str] = Counter()
    for nid in node_ids:
        rec = node_records[nid]
        groups_counter[rec["group"]] += 1
        nodes_out.append(
            {
                **rec,
                "fan_in": fan_in[nid],
                "fan_out": fan_out[nid],
                "degree": fan_in[nid] + fan_out[nid],
                "in_cycle": nid in cycle_nodes,
            }
        )

    edges_out = [
        {"source": s, "target": d, "kind": edge_kind.get((s, d), "dep")}
        for s, d in edges
    ]

    hotspots = sorted(
        nodes_out,
        key=lambda n: (-n["fan_in"], -n["fan_out"], -n["loc"], n["id"]),
    )[:15]
    orphans = [n["id"] for n in nodes_out if n["degree"] == 0]

    return {
        "title": title,
        "subtitle": subtitle,
        "root": root_label,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "stats": {
            "node_count": len(nodes_out),
            "edge_count": len(edges_out),
            "cycle_count": len(cycles),
            "cycle_node_count": len(cycle_nodes),
            "orphan_count": len(orphans),
            "max_fan_in": max((n["fan_in"] for n in nodes_out), default=0),
            "max_fan_out": max((n["fan_out"] for n in nodes_out), default=0),
            "total_loc": sum(n["loc"] for n in nodes_out),
            "groups": dict(sorted(groups_counter.items())),
        },
        "nodes": nodes_out,
        "edges": edges_out,
        "cycles": cycles,
        "hotspots": [
            {
                "id": h["id"],
                "label": h["label"],
                "group": h["group"],
                "fan_in": h["fan_in"],
                "fan_out": h["fan_out"],
                "loc": h["loc"],
                "in_cycle": h["in_cycle"],
            }
            for h in hotspots
        ],
        "orphans": orphans[:50],
    }


_HTML_TEMPLATE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>__TITLE__</title>
<style>
  :root {
    --bg: #0b101b;
    --panel: #111827;
    --panel-2: #172133;
    --border: #263248;
    --text: #e6edf7;
    --muted: #8ea0bb;
    --accent: #38bdf8;
    --danger: #f87171;
    --warn: #fbbf24;
    --ok: #34d399;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; height: 100%; background: var(--bg); color: var(--text); font-family: Inter, system-ui, -apple-system, sans-serif; }
  .app { display: grid; grid-template-columns: 310px 1fr 330px; grid-template-rows: 58px 1fr; height: 100vh; overflow: hidden; }
  header { grid-column: 1 / -1; display: flex; align-items: center; justify-content: space-between; padding: 0 18px; background: var(--panel); border-bottom: 1px solid var(--border); }
  .brand h1 { font-size: 15px; margin: 0; font-weight: 700; letter-spacing: .2px; }
  .brand p { font-size: 11px; margin: 2px 0 0; color: var(--muted); }
  .header-actions { display: flex; gap: 8px; align-items: center; }
  button, .pill { background: var(--panel-2); color: var(--text); border: 1px solid var(--border); border-radius: 8px; padding: 6px 10px; font-size: 12px; cursor: pointer; }
  button:hover, .pill:hover { border-color: var(--accent); }
  button.active, .pill.active { background: rgba(56,189,248,.16); border-color: var(--accent); color: #e0f2fe; }
  aside { background: var(--panel); border-right: 1px solid var(--border); padding: 14px; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; }
  aside.right { border-right: none; border-left: 1px solid var(--border); }
  .search { width: 100%; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--border); background: #0d1422; color: var(--text); font-size: 12px; }
  .kpis { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; }
  .kpi { background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px; padding: 8px 10px; }
  .kpi .v { font-size: 18px; font-weight: 700; }
  .kpi .k { font-size: 10px; color: var(--muted); text-transform: uppercase; letter-spacing: .4px; }
  .kpi.bad .v { color: var(--danger); }
  .pills { display: flex; flex-wrap: wrap; gap: 6px; }
  .pill { padding: 4px 8px; font-size: 11px; display: inline-flex; align-items: center; gap: 5px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
  .section-title { font-size: 11px; text-transform: uppercase; letter-spacing: .6px; color: var(--muted); margin: 4px 0 6px; font-weight: 600; }
  .list { display: flex; flex-direction: column; gap: 5px; }
  .item { background: var(--panel-2); border: 1px solid var(--border); border-radius: 8px; padding: 7px 9px; font-size: 12px; cursor: pointer; }
  .item:hover { border-color: var(--accent); }
  .item .meta { font-size: 10px; color: var(--muted); margin-top: 2px; }
  .item.cycle { border-left: 3px solid var(--danger); }
  main { position: relative; overflow: hidden; background: radial-gradient(circle at 30% 25%, #111c30 0%, #0b101b 70%); }
  canvas { width: 100%; height: 100%; display: block; cursor: grab; }
  canvas:active { cursor: grabbing; }
  .overlay-hint { position: absolute; bottom: 12px; left: 12px; font-size: 11px; color: var(--muted); background: rgba(17,24,39,.82); border: 1px solid var(--border); padding: 6px 10px; border-radius: 8px; pointer-events: none; }
  .tabs { display: flex; gap: 6px; }
  .badge { display: inline-block; padding: 2px 6px; border-radius: 999px; font-size: 10px; background: rgba(148,163,184,.18); color: var(--text); }
  .badge.danger { background: rgba(248,113,113,.22); color: #fecaca; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; word-break: break-all; }
  .dep-row { padding: 4px 6px; border-radius: 6px; background: #0d1422; font-size: 11px; cursor: pointer; margin-bottom: 4px; border: 1px solid transparent; }
  .dep-row:hover { border-color: var(--accent); }
  @media (max-width: 1100px) { .app { grid-template-columns: 240px 1fr; } aside.right { display: none; } }
</style>
</head>
<body>
<div class="app">
  <header>
    <div class="brand">
      <h1>__TITLE__</h1>
      <p>__SUBTITLE__ — généré le __GENERATED_AT__</p>
    </div>
    <div class="header-actions">
      <button id="btn-cycles">Cycles / Hotspots</button>
      <button id="btn-reset">Recentrer</button>
      <button id="btn-export">Exporter JSON</button>
    </div>
  </header>

  <aside>
    <input id="search" class="search" type="search" placeholder="Filtrer un module, chemin ou symbole..."/>
    <div class="kpis" id="kpis"></div>
    <div>
      <div class="section-title">Couches / Groupes</div>
      <div class="pills" id="group-pills"></div>
    </div>
    <div>
      <div class="section-title">Top Hotspots (Fan-in)</div>
      <div class="list" id="hotspots-list"></div>
    </div>
  </aside>

  <main>
    <canvas id="graph"></canvas>
    <div class="overlay-hint">Molette : zoom · Glisser le fond : déplacer · Clic nœud : inspecter · Double-clic fond : recentrer</div>
  </main>

  <aside class="right">
    <div class="tabs">
      <button id="tab-inspect" class="active">Inspecteur</button>
      <button id="tab-diag">Diagnostic</button>
    </div>
    <div id="panel-inspect"></div>
    <div id="panel-diag" style="display:none"></div>
  </aside>
</div>

<script type="application/json" id="graph-data">__JSON_DATA__</script>
<script>
(() => {
  const DATA = JSON.parse(document.getElementById("graph-data").textContent);
  const PALETTE = {
    backend: "#38bdf8", orchestrator: "#a78bfa", agents: "#34d399",
    server_overlay: "#fbbf24", compagnon_ui: "#fb923c", infra_tools: "#94a3b8",
    core: "#38bdf8", world_life: "#34d399", gameplay: "#f472b6",
    network_api: "#fbbf24", adapters: "#a78bfa", other: "#94a3b8"
  };

  const state = {
    search: "",
    activeGroups: new Set(Object.keys(DATA.stats.groups || {})),
    onlyFocus: false,
    selected: null,
    camX: 0, camY: 0, zoom: 1,
    dragging: false, dragX: 0, dragY: 0, moved: false
  };

  const nodes = DATA.nodes.map((n, i) => ({ ...n, idx: i, x: 0, y: 0, vx: 0, vy: 0, r: Math.max(5, Math.min(20, 5 + Math.sqrt(n.fan_in + n.fan_out) * 1.9)) }));
  const nodeById = new Map(nodes.map(n => [n.id, n]));
  const edges = DATA.edges.filter(e => nodeById.has(e.source) && nodeById.has(e.target));
  const incoming = new Map(nodes.map(n => [n.id, []]));
  const outgoing = new Map(nodes.map(n => [n.id, []]));
  for (const e of edges) {
    outgoing.get(e.source).push(e.target);
    incoming.get(e.target).push(e.source);
  }

  // Placement initial groupé en anneaux concentriques déterministes
  const groups = Object.keys(DATA.stats.groups || {}).sort();
  const groupAngle = new Map(groups.map((g, i) => [g, (i / Math.max(1, groups.length)) * Math.PI * 2]));
  const groupBuckets = new Map(groups.map(g => [g, []]));
  for (const n of nodes) groupBuckets.get(n.group).push(n);
  const clusterDist = Math.max(180, Math.sqrt(nodes.length) * 30);
  for (const g of groups) {
    const bucket = groupBuckets.get(g);
    bucket.sort((a, b) => (b.fan_in + b.fan_out) - (a.fan_in + a.fan_out));
    const a = groupAngle.get(g);
    const cx = groups.length > 1 ? Math.cos(a) * clusterDist : 0;
    const cy = groups.length > 1 ? Math.sin(a) * clusterDist : 0;
    bucket.forEach((n, idx) => {
      const ring = Math.sqrt(idx + 1) * 26;
      const theta = idx * 2.3999632;
      n.x = cx + Math.cos(theta) * ring;
      n.y = cy + Math.sin(theta) * ring;
    });
  }

  // Quelques itérations légères de répulsion/attraction
  const runLayout = () => {
    const steps = nodes.length > 350 ? 25 : 80;
    for (let s = 0; s < steps; s++) {
      for (const n of nodes) { n.vx *= 0.6; n.vy *= 0.6; }
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        const cap = Math.min(nodes.length, i + 70);
        for (let j = i + 1; j < cap; j++) {
          const b = nodes[j];
          const dx = b.x - a.x, dy = b.y - a.y;
          const d2 = dx * dx + dy * dy + 16;
          if (d2 > 28000) continue;
          const f = 900 / d2;
          a.vx -= dx * f; a.vy -= dy * f;
          b.vx += dx * f; b.vy += dy * f;
        }
      }
      for (const e of edges) {
        const a = nodeById.get(e.source), b = nodeById.get(e.target);
        const dx = b.x - a.x, dy = b.y - a.y;
        const dist = Math.sqrt(dx * dx + dy * dy) || 1;
        const target = a.group === b.group ? 68 : 175;
        const f = (dist - target) * 0.012;
        const fx = (dx / dist) * f, fy = (dy / dist) * f;
        a.vx += fx; a.vy += fy; b.vx -= fx; b.vy -= fy;
      }
      for (const n of nodes) {
        n.x += Math.max(-18, Math.min(18, n.vx));
        n.y += Math.max(-18, Math.min(18, n.vy));
      }
    }
  };
  runLayout();

  // UI KPIs & filtres
  const kpisEl = document.getElementById("kpis");
  const s = DATA.stats;
  kpisEl.innerHTML = [
    ["Modules", s.node_count, ""],
    ["Dépendances", s.edge_count, ""],
    ["Cycles", s.cycle_count, s.cycle_count > 0 ? "bad" : ""],
    ["Orphelins", s.orphan_count, ""],
    ["Max Fan-in", s.max_fan_in, ""],
    ["Lignes (LOC)", s.total_loc.toLocaleString("fr-FR"), ""],
  ].map(([k, v, cls]) => `<div class="kpi ${cls}"><div class="v">${v}</div><div class="k">${k}</div></div>`).join("");

  const pillsEl = document.getElementById("group-pills");
  for (const g of groups) {
    const b = document.createElement("button");
    b.className = "pill active";
    b.innerHTML = `<span class="dot" style="background:${PALETTE[g] || "#94a3b8"}"></span>${g} (${DATA.stats.groups[g]})`;
    b.onclick = () => {
      if (state.activeGroups.has(g)) { state.activeGroups.delete(g); b.classList.remove("active"); }
      else { state.activeGroups.add(g); b.classList.add("active"); }
      draw();
    };
    pillsEl.appendChild(b);
  }

  const hotEl = document.getElementById("hotspots-list");
  DATA.hotspots.slice(0, 12).forEach(h => {
    const d = document.createElement("div");
    d.className = "item" + (h.in_cycle ? " cycle" : "");
    d.innerHTML = `<strong>${h.label}</strong> <span class="badge">${h.group}</span><div class="meta">in:${h.fan_in} · out:${h.fan_out} · ${h.loc} LOC</div>`;
    d.onclick = () => focusNode(h.id);
    hotEl.appendChild(d);
  });

  const diagEl = document.getElementById("panel-diag");
  diagEl.innerHTML = `<div class="section-title">Cycles détectés (${DATA.cycles.length})</div>` +
    (DATA.cycles.length ? DATA.cycles.slice(0, 20).map(c => `<div class="item cycle"><span class="badge danger">${c.length} nœuds</span><div class="mono" style="margin-top:4px">${c.slice(0, 6).join(" ↔ ")}${c.length > 6 ? " …" : ""}</div></div>`).join("") : `<div class="item">Aucun cycle détecté.</div>`) +
    `<div class="section-title" style="margin-top:12px">Modules orphelins (${s.orphan_count})</div>` +
    (DATA.orphans.length ? DATA.orphans.slice(0, 20).map(id => `<div class="dep-row mono" data-nid="${id}">${id}</div>`).join("") : `<div class="item">Aucun orphelin.</div>`);
  diagEl.querySelectorAll("[data-nid]").forEach(el => { el.onclick = () => focusNode(el.dataset.nid); });

  const inspectEl = document.getElementById("panel-inspect");
  const renderInspector = () => {
    const n = state.selected ? nodeById.get(state.selected) : null;
    if (!n) {
      inspectEl.innerHTML = `<div class="item"><div class="meta">Sélectionnez un module sur le graphe ou dans la liste des hotspots pour afficher ses dépendances entrantes et sortantes.</div></div>`;
      return;
    }
    const ins = incoming.get(n.id) || [];
    const outs = outgoing.get(n.id) || [];
    inspectEl.innerHTML = `
      <div class="item ${n.in_cycle ? "cycle" : ""}">
        <div style="font-size:14px;font-weight:700">${n.label}</div>
        <div class="mono" style="color:var(--muted);margin-top:4px">${n.path}</div>
        <div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap">
          <span class="badge">${n.group}</span>
          <span class="badge">${n.loc} LOC</span>
          <span class="badge">in:${n.fan_in}</span>
          <span class="badge">out:${n.fan_out}</span>
          ${n.in_cycle ? '<span class="badge danger">CYCLE</span>' : ""}
        </div>
      </div>
      <div class="section-title" style="margin-top:10px">Dépend de (${outs.length})</div>
      ${outs.length ? outs.map(id => `<div class="dep-row mono" data-nid="${id}">${id}</div>`).join("") : '<div class="meta">Aucune dépendance interne</div>'}
      <div class="section-title" style="margin-top:10px">Utilisé par (${ins.length})</div>
      ${ins.length ? ins.map(id => `<div class="dep-row mono" data-nid="${id}">${id}</div>`).join("") : '<div class="meta">Aucun dépendant interne</div>'}
    `;
    inspectEl.querySelectorAll("[data-nid]").forEach(el => { el.onclick = () => focusNode(el.dataset.nid); });
  };

  const tabI = document.getElementById("tab-inspect");
  const tabD = document.getElementById("tab-diag");
  tabI.onclick = () => { tabI.classList.add("active"); tabD.classList.remove("active"); inspectEl.style.display = "block"; diagEl.style.display = "none"; };
  tabD.onclick = () => { tabD.classList.add("active"); tabI.classList.remove("active"); diagEl.style.display = "block"; inspectEl.style.display = "none"; };

  const canvas = document.getElementById("graph");
  const ctx = canvas.getContext("2d");

  const isVisible = n => {
    if (!state.activeGroups.has(n.group)) return false;
    if (state.onlyFocus && !n.in_cycle && n.fan_in < 3 && n.fan_out < 5) return false;
    if (state.search) {
      const q = state.search;
      if (!n.id.toLowerCase().includes(q) && !n.label.toLowerCase().includes(q) && !(n.symbols || []).some(sym => sym.toLowerCase().includes(q))) return false;
    }
    return true;
  };

  const fitView = () => {
    const w = canvas.clientWidth || 800, h = canvas.clientHeight || 600;
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const n of nodes) {
      minX = Math.min(minX, n.x); maxX = Math.max(maxX, n.x);
      minY = Math.min(minY, n.y); maxY = Math.max(maxY, n.y);
    }
    const spanX = Math.max(120, maxX - minX + 120), spanY = Math.max(120, maxY - minY + 120);
    state.zoom = Math.min(1.6, Math.min(w / spanX, h / spanY));
    state.camX = -(minX + maxX) / 2;
    state.camY = -(minY + maxY) / 2;
  };

  const focusNode = id => {
    const n = nodeById.get(id);
    if (!n) return;
    state.selected = id;
    state.camX = -n.x;
    state.camY = -n.y;
    if (state.zoom < 0.8) state.zoom = 1.1;
    tabI.click();
    renderInspector();
    draw();
  };

  const draw = () => {
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth || 800, h = canvas.clientHeight || 600;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    ctx.save();
    ctx.translate(w / 2, h / 2);
    ctx.scale(state.zoom, state.zoom);
    ctx.translate(state.camX, state.camY);

    const vis = new Set(nodes.filter(isVisible).map(n => n.id));
    const sel = state.selected;
    const rel = new Set();
    if (sel) {
      rel.add(sel);
      for (const id of incoming.get(sel) || []) rel.add(id);
      for (const id of outgoing.get(sel) || []) rel.add(id);
    }

    // Arêtes
    for (const e of edges) {
      if (!vis.has(e.source) || !vis.has(e.target)) continue;
      const a = nodeById.get(e.source), b = nodeById.get(e.target);
      const active = sel && (e.source === sel || e.target === sel);
      if (sel && !active) {
        ctx.strokeStyle = "rgba(100,116,139,0.06)";
        ctx.lineWidth = 0.7;
      } else if (active) {
        ctx.strokeStyle = e.source === sel ? "rgba(56,189,248,0.88)" : "rgba(52,211,153,0.88)";
        ctx.lineWidth = 1.8 / Math.max(0.5, state.zoom * 0.7);
      } else {
        ctx.strokeStyle = (a.in_cycle && b.in_cycle) ? "rgba(248,113,113,0.45)" : "rgba(148,163,184,0.18)";
        ctx.lineWidth = 0.9;
      }
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
    }

    // Nœuds
    const showLabels = state.zoom >= 0.72 || nodes.length <= 90 || !!sel;
    for (const n of nodes) {
      if (!vis.has(n.id)) continue;
      const dim = sel && !rel.has(n.id);
      ctx.globalAlpha = dim ? 0.16 : 1;
      ctx.beginPath();
      ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
      ctx.fillStyle = PALETTE[n.group] || "#94a3b8";
      ctx.fill();
      if (n.id === sel || n.in_cycle) {
        ctx.lineWidth = n.id === sel ? 2.8 : 1.8;
        ctx.strokeStyle = n.id === sel ? "#ffffff" : "#f87171";
        ctx.stroke();
      }
      if (showLabels && (!dim || n.id === sel || n.fan_in >= 4)) {
        ctx.font = `${n.id === sel ? "bold " : ""}${Math.max(9, 11 / Math.max(0.75, state.zoom * 0.85))}px system-ui, sans-serif`;
        ctx.fillStyle = "#e6edf7";
        ctx.fillText(n.label, n.x + n.r + 4, n.y + 3);
      }
    }
    ctx.globalAlpha = 1;
    ctx.restore();
  };

  const screenToWorld = (sx, sy) => {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    return { x: (sx - w / 2) / state.zoom - state.camX, y: (sy - h / 2) / state.zoom - state.camY };
  };

  canvas.addEventListener("wheel", e => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.15 : 0.87;
    state.zoom = Math.max(0.18, Math.min(4.5, state.zoom * factor));
    draw();
  }, { passive: false });

  canvas.addEventListener("mousedown", e => {
    state.dragging = true; state.moved = false; state.dragX = e.clientX; state.dragY = e.clientY;
  });
  window.addEventListener("mousemove", e => {
    if (!state.dragging) return;
    const dx = e.clientX - state.dragX, dy = e.clientY - state.dragY;
    if (Math.abs(dx) + Math.abs(dy) > 3) state.moved = true;
    state.camX += dx / state.zoom; state.camY += dy / state.zoom;
    state.dragX = e.clientX; state.dragY = e.clientY;
    draw();
  });
  window.addEventListener("mouseup", e => {
    if (!state.dragging) return;
    state.dragging = false;
    if (!state.moved) {
      const rect = canvas.getBoundingClientRect();
      const pt = screenToWorld(e.clientX - rect.left, e.clientY - rect.top);
      let best = null, bestD = Infinity;
      for (const n of nodes) {
        if (!isVisible(n)) continue;
        const d = Math.hypot(n.x - pt.x, n.y - pt.y);
        if (d <= n.r + 6 && d < bestD) { best = n; bestD = d; }
      }
      state.selected = best ? best.id : null;
      renderInspector();
      draw();
    }
  });
  canvas.addEventListener("dblclick", () => { fitView(); draw(); });

  document.getElementById("search").addEventListener("input", e => { state.search = e.target.value.trim().toLowerCase(); draw(); });
  document.getElementById("btn-reset").onclick = () => { state.selected = null; fitView(); renderInspector(); draw(); };
  document.getElementById("btn-cycles").onclick = e => { state.onlyFocus = !state.onlyFocus; e.target.classList.toggle("active", state.onlyFocus); draw(); };
  document.getElementById("btn-export").onclick = () => {
    const blob = new Blob([JSON.stringify(DATA, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = DATA.root.replace(/[^a-z0-9_-]+/gi, "_") + "_dependencies.json";
    a.click();
  };
  window.addEventListener("resize", draw);

  fitView();
  renderInspector();
  draw();
})();
</script>
</body>
</html>
"""


def render_html_map(graph: dict[str, Any]) -> str:
    safe_json = json.dumps(graph, ensure_ascii=False).replace("</", "<\\/")
    return (
        _HTML_TEMPLATE.replace("__TITLE__", html.escape(graph["title"]))
        .replace("__SUBTITLE__", html.escape(graph["subtitle"]))
        .replace("__GENERATED_AT__", html.escape(graph["generated_at"]))
        .replace("__JSON_DATA__", safe_json)
    )


def generate_all_maps(
    *,
    repo_root: Path = REPO_ROOT,
    out_dir: Path = DEFAULT_OUT_DIR,
    include_tests: bool = False,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    cortex_graph = scan_python_package(repo_root / "packages" / "cortex", include_tests=include_tests)
    prime_hub_graph = scan_gdscript_package(repo_root / "packages" / "prime-hub", include_tests=include_tests)

    cortex_html = out_dir / "cortex_dependencies.html"
    prime_html = out_dir / "prime_hub_dependencies.html"
    summary_json = out_dir / "monorepo_dependency_summary.json"

    cortex_html.write_text(render_html_map(cortex_graph), encoding="utf-8")
    prime_html.write_text(render_html_map(prime_hub_graph), encoding="utf-8")

    summary = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "cortex": {
            "html": str(cortex_html.relative_to(repo_root)) if cortex_html.is_relative_to(repo_root) else str(cortex_html),
            "stats": cortex_graph["stats"],
            "top_hotspots": cortex_graph["hotspots"][:5],
            "cycles_preview": cortex_graph["cycles"][:5],
        },
        "prime_hub": {
            "html": str(prime_html.relative_to(repo_root)) if prime_html.is_relative_to(repo_root) else str(prime_html),
            "stats": prime_hub_graph["stats"],
            "top_hotspots": prime_hub_graph["hotspots"][:5],
            "cycles_preview": prime_hub_graph["cycles"][:5],
        },
    }
    summary_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"ok": True, "summary_path": str(summary_json), "summary": summary}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Génère les cartes HTML interactives Archify pour cortex et prime-hub.")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--include-tests", action="store_true")
    args = parser.parse_args(argv)

    res = generate_all_maps(out_dir=Path(args.out_dir), include_tests=args.include_tests)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
