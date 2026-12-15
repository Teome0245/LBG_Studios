#!/usr/bin/env python3
"""
gladys_godot_forge.py — Forge Godot 4.6 & Game-Dev pour Gladys (LBG Studios).

Unifie :
- Le pont JSON-RPC stdio vers `Coding-Solo/godot-mcp` (pilotage de projets/scènes Godot),
- L'optimisation de maillages GLB/GLTF via `gltfpack` (meshoptimizer),
- La création et validation de prototypes isolés dans `packages/godot-sandbox/` (Jolt Physics natif 4.6),
- L'installation sécurisée d'addons compatibles Godot 4.6 (`terrain3d`, `limboai`, `effekseer`)
  tout en protégeant strictement O2 prod (`packages/prime-client`, `packages/prime-hub`).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SANDBOX_ROOT = REPO_ROOT / "packages" / "godot-sandbox"
PROTECTED_PROD_DIRS = ("packages/prime-client", "packages/prime-hub")
ADDONS_CACHE_DIR = Path.home() / ".cache" / "lbg-godot-addons"
GODOT_MCP_ENTRY = Path.home() / ".local" / "share" / "lbg-godot-tools" / "godot-mcp" / "build" / "index.js"

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,47}$")

ADDON_CATALOG: dict[str, dict[str, Any]] = {
    "terrain3d": {
        "name": "Terrain3D",
        "repo": "TokisanGames/Terrain3D",
        "version": "v1.1.0-stable",
        "godot_target": "4.6",
        "url": "https://github.com/TokisanGames/Terrain3D/releases/download/v1.1.0-stable/Terrain3D_v1.1.0-stable.zip",
        "addon_subdir": "addons/terrain_3d",
        "description": "Terrains 3D sculptés et peints haute performance (GDExtension).",
    },
    "limboai": {
        "name": "LimboAI",
        "repo": "limbonaut/limboai",
        "version": "v1.8.1",
        "godot_target": "4.6",
        "url": "https://github.com/limbonaut/limboai/releases/download/v1.8.1/limboai+v1.8.1.gdextension-4.6.zip",
        "addon_subdir": "addons/limboai",
        "description": "Arbres de comportement (Behavior Trees) & HSM pour l'IA des PNJ/ennemis (Godot 4.6).",
    },
    "effekseer": {
        "name": "EffekseerForGodot4",
        "repo": "effekseer/EffekseerForGodot4",
        "version": "1.80.5.1",
        "godot_target": "4.6",
        "url": "https://github.com/effekseer/EffekseerForGodot4/releases/download/1.80.5.1/EffekseerForGodot4-180_5_1.zip",
        "addon_subdir": "addons/effekseer",
        "description": "VFX particules, explosions, magie et étincelles via Effekseer.",
    },
}

STACK_CATALOG: dict[str, dict[str, Any]] = {
    "godot": {
        "name": "Godot Engine",
        "kind": "engine",
        "status": "installed",
        "version_target": "4.6.3",
        "note": "Moteur principal déjà installé sur .143.",
    },
    "godot_mcp": {
        "name": "Coding-Solo/godot-mcp",
        "kind": "mcp",
        "status": "installed",
        "repo": "Coding-Solo/godot-mcp",
        "note": "Pilotage stdio MCP (projets, scènes, nœuds, exécution, logs).",
    },
    "terrain3d": {
        "name": "Terrain3D",
        "kind": "addon",
        "status": "installable",
        "repo": ADDON_CATALOG["terrain3d"]["repo"],
        "version": ADDON_CATALOG["terrain3d"]["version"],
    },
    "voxel_tools": {
        "name": "Voxel Tools (godot_voxel)",
        "kind": "custom_engine_module",
        "status": "unsupported_custom_engine",
        "repo": "Zylann/godot_voxel",
        "note": "Non recommandé : impose un binaire Godot recompilé en C++ incompatible avec Godot 4.6.3 officiel et Launchpad.",
    },
    "jolt": {
        "name": "Jolt Physics",
        "kind": "native_4_6",
        "status": "native",
        "note": "Intégré nativement dans Godot 4.6 ; activable via `enable_jolt` (`3d/physics_engine=\"Jolt Physics\"`).",
    },
    "material_maker": {
        "name": "Material Maker",
        "kind": "external_optional",
        "status": "optional_not_installed",
        "repo": "RodZill4/material-maker",
        "note": "Génération procédurale de textures PBR (.ptex) — optionnel hors pack de base.",
    },
    "effekseer": {
        "name": "EffekseerForGodot4",
        "kind": "addon",
        "status": "installable",
        "repo": ADDON_CATALOG["effekseer"]["repo"],
        "version": ADDON_CATALOG["effekseer"]["version"],
    },
    "meshoptimizer": {
        "name": "meshoptimizer (gltfpack)",
        "kind": "cli",
        "status": "installed",
        "repo": "zeux/meshoptimizer",
        "version": "v1.3",
        "note": "Optimisation et compression des maillages .glb/.gltf (`optimize_glb`).",
    },
    "recast": {
        "name": "Recast Navigation (NavigationServer3D)",
        "kind": "native_4_6",
        "status": "native",
        "note": "Intégré nativement dans Godot 4.6 via NavigationServer3D (déjà actif dans prime-hub).",
    },
    "limboai": {
        "name": "LimboAI",
        "kind": "addon",
        "status": "installable",
        "repo": ADDON_CATALOG["limboai"]["repo"],
        "version": ADDON_CATALOG["limboai"]["version"],
        "note": "Version v1.8.1 épinglée pour Godot 4.6 (v1.9.0 cible Godot 4.8).",
    },
}

_MCP_WRITE_TOKENS = ("create", "add", "save", "load", "update", "uid")


def _find_binary(name: str, extra_paths: tuple[Path, ...] = ()) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for candidate in extra_paths:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _resolve_godot_bin() -> str | None:
    env_path = os.environ.get("GODOT_PATH", "").strip()
    if env_path and Path(env_path).is_file():
        return env_path
    return _find_binary(
        "godot",
        (
            Path.home() / ".local" / "bin" / "godot",
            Path("/usr/local/bin/godot"),
            Path("/usr/bin/godot"),
        ),
    )


def _resolve_gltfpack_bin() -> str | None:
    return _find_binary(
        "gltfpack",
        (
            Path.home() / ".local" / "bin" / "gltfpack",
            Path("/usr/local/bin/gltfpack"),
        ),
    )


def _resolve_project_path(raw_project: str) -> Path:
    raw = (raw_project or "").strip()
    if not raw:
        raise ValueError("Chemin de projet requis")
    p = Path(raw)
    if not p.is_absolute():
        repo_candidate = REPO_ROOT / p
        sandbox_candidate = SANDBOX_ROOT / p
        if repo_candidate.exists() or "/" in raw or "\\" in raw:
            p = repo_candidate
        elif sandbox_candidate.exists():
            p = sandbox_candidate
        else:
            p = repo_candidate
    return p.resolve()


def _is_protected_prod_path(path: Path) -> bool:
    resolved = path.resolve()
    for rel in PROTECTED_PROD_DIRS:
        protected = (REPO_ROOT / rel).resolve()
        if resolved == protected or resolved.is_relative_to(protected):
            return True
    return False


def _ensure_not_protected_prod(path: Path, *, allow_prod_mmo: bool = False) -> dict[str, Any] | None:
    if not allow_prod_mmo and _is_protected_prod_path(path):
        return {
            "ok": False,
            "error": (
                f"Accès écriture refusé sur le runtime O2 prod protégé ({path}). "
                "Utilise un projet sous packages/godot-sandbox/."
            ),
            "protected_dirs": list(PROTECTED_PROD_DIRS),
        }
    return None


def _validate_slug(name: str) -> str:
    slug = (name or "").strip()
    if not SLUG_RE.match(slug):
        raise ValueError(
            f"Slug projet invalide '{name}'. Attendu : ^[a-z0-9][a-z0-9_-]{{1,47}}$ (sans '..' ni '/')."
        )
    return slug


def _list_sandbox_projects() -> list[dict[str, Any]]:
    if not SANDBOX_ROOT.is_dir():
        return []
    projects: list[dict[str, Any]] = []
    for entry in sorted(SANDBOX_ROOT.iterdir()):
        if not entry.is_dir():
            continue
        proj_file = entry / "project.godot"
        if not proj_file.is_file():
            continue
        txt = proj_file.read_text(encoding="utf-8", errors="replace")
        has_jolt = 'physics_engine="Jolt Physics"' in txt
        addons_dir = entry / "addons"
        addons = sorted(p.name for p in addons_dir.iterdir() if p.is_dir()) if addons_dir.is_dir() else []
        projects.append(
            {
                "name": entry.name,
                "path": str(entry),
                "jolt_enabled": has_jolt,
                "addons": addons,
            }
        )
    return projects


def forge_status() -> dict[str, Any]:
    godot_bin = _resolve_godot_bin()
    godot_version = ""
    if godot_bin:
        try:
            res = subprocess.run([godot_bin, "--version"], capture_output=True, text=True, timeout=10)
            if res.returncode == 0:
                godot_version = res.stdout.strip().splitlines()[0] if res.stdout.strip() else ""
        except Exception:
            godot_version = ""

    gltfpack_bin = _resolve_gltfpack_bin()
    node_bin = _find_binary("node")
    mcp_ready = GODOT_MCP_ENTRY.is_file() and bool(node_bin) and bool(godot_bin)

    return {
        "ok": True,
        "sandbox_root": str(SANDBOX_ROOT),
        "protected_prod_dirs": list(PROTECTED_PROD_DIRS),
        "tools": {
            "godot": {"ok": bool(godot_bin), "path": godot_bin or "", "version": godot_version},
            "gltfpack": {"ok": bool(gltfpack_bin), "path": gltfpack_bin or ""},
            "node": {"ok": bool(node_bin), "path": node_bin or ""},
            "godot_mcp": {
                "ok": mcp_ready,
                "entry": str(GODOT_MCP_ENTRY),
                "entry_exists": GODOT_MCP_ENTRY.is_file(),
            },
        },
        "sandbox_projects": _list_sandbox_projects(),
        "stack_10": STACK_CATALOG,
    }


def list_addons() -> dict[str, Any]:
    return {
        "ok": True,
        "godot_target": "4.6",
        "installable_addons": ADDON_CATALOG,
        "stack_10": STACK_CATALOG,
    }


def _build_project_godot(name: str, *, physics: str = "jolt") -> str:
    lines = [
        "; Engine configuration file.",
        "; Generated by tools/gladys_godot_forge.py for Godot 4.6",
        "",
        "config_version=5",
        "",
        "[application]",
        "",
        f'config/name="{name}"',
        'run/main_scene="res://scenes/main.tscn"',
        'config/features=PackedStringArray("4.6", "Forward Plus")',
        "",
    ]
    if physics == "jolt":
        lines.extend(
            [
                "[physics]",
                "",
                '3d/physics_engine="Jolt Physics"',
                "",
            ]
        )
    return "\n".join(lines)


def _build_main_tscn() -> str:
    return """[gd_scene load_steps=5 format=3]

[ext_resource type="Script" path="res://scripts/main.gd" id="1_main"]

[sub_resource type="Environment" id="Environment_1"]
background_mode = 1
background_color = Color(0.12, 0.14, 0.18, 1)
ambient_light_source = 2
ambient_light_color = Color(0.55, 0.6, 0.7, 1)

[sub_resource type="BoxShape3D" id="BoxShape3D_ground"]
size = Vector3(40, 1, 40)

[sub_resource type="BoxMesh" id="BoxMesh_ground"]
size = Vector3(40, 1, 40)

[node name="Main" type="Node3D"]
script = ExtResource("1_main")

[node name="WorldEnvironment" type="WorldEnvironment" parent="."]
environment = SubResource("Environment_1")

[node name="DirectionalLight3D" type="DirectionalLight3D" parent="."]
transform = Transform3D(0.866025, -0.353553, 0.353553, 0, 0.707107, 0.707107, -0.5, -0.612372, 0.612372, 0, 8, 0)
shadow_enabled = true

[node name="Camera3D" type="Camera3D" parent="."]
transform = Transform3D(1, 0, 0, 0, 0.906308, 0.422618, 0, -0.422618, 0.906308, 0, 4, 8)
current = true

[node name="Ground" type="StaticBody3D" parent="."]
transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, 0, -0.5, 0)

[node name="CollisionShape3D" type="CollisionShape3D" parent="Ground"]
shape = SubResource("BoxShape3D_ground")

[node name="MeshInstance3D" type="MeshInstance3D" parent="Ground"]
mesh = SubResource("BoxMesh_ground")
"""


def _build_main_gd(slug: str) -> str:
    return f"""extends Node3D


func _ready() -> void:
\tprint("Gladys Godot Sandbox ready: {slug}")
"""


def init_project(
    name: str,
    *,
    physics: str = "jolt",
    template: str = "3d_basic",
    overwrite: bool = False,
    sandbox_root: Path | None = None,
    allow_prod_mmo: bool = False,
) -> dict[str, Any]:
    try:
        slug = _validate_slug(name)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    if physics not in ("jolt", "default"):
        return {"ok": False, "error": f"Physique invalide '{physics}' (attendu : jolt | default)."}
    if template != "3d_basic":
        return {"ok": False, "error": f"Template invalide '{template}' (attendu : 3d_basic)."}

    root = (sandbox_root or SANDBOX_ROOT).resolve()
    project_dir = (root / slug).resolve()
    guard = _ensure_not_protected_prod(project_dir, allow_prod_mmo=allow_prod_mmo)
    if guard:
        return guard

    if project_dir.exists() and any(project_dir.iterdir()) and not overwrite:
        return {
            "ok": False,
            "error": f"Le projet existe déjà et n'est pas vide : {project_dir}. Utilise --overwrite pour écraser.",
        }

    (project_dir / "scenes").mkdir(parents=True, exist_ok=True)
    (project_dir / "scripts").mkdir(parents=True, exist_ok=True)
    (project_dir / "addons").mkdir(parents=True, exist_ok=True)
    (project_dir / "assets").mkdir(parents=True, exist_ok=True)

    written: list[str] = []
    files = {
        project_dir / "project.godot": _build_project_godot(slug, physics=physics),
        project_dir / "scenes" / "main.tscn": _build_main_tscn(),
        project_dir / "scripts" / "main.gd": _build_main_gd(slug),
        project_dir / "README.md": (
            f"# {slug}\n\n"
            f"Prototype Godot 4.6 isolé dans `packages/godot-sandbox/` (physique: `{physics}`).\n"
        ),
    }
    for fpath, content in files.items():
        fpath.write_text(content, encoding="utf-8")
        written.append(str(fpath.relative_to(project_dir)))

    return {
        "ok": True,
        "name": slug,
        "physics": physics,
        "template": template,
        "project_dir": str(project_dir),
        "written": sorted(written),
    }


def _upsert_ini_section_key(text: str, section: str, key: str, value_expr: str) -> str:
    lines = text.splitlines()
    header = f"[{section}]"
    sec_idx = None
    next_sec_idx = len(lines)
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped == header:
            sec_idx = i
        elif sec_idx is not None and stripped.startswith("[") and stripped.endswith("]"):
            next_sec_idx = i
            break

    target_line = f"{key}={value_expr}"
    if sec_idx is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend([header, "", target_line])
        return "\n".join(lines) + "\n"

    key_prefix = f"{key}="
    for j in range(sec_idx + 1, next_sec_idx):
        if lines[j].strip().startswith(key_prefix):
            lines[j] = target_line
            return "\n".join(lines) + "\n"

    insert_at = next_sec_idx
    while insert_at > sec_idx + 1 and not lines[insert_at - 1].strip():
        insert_at -= 1
    lines.insert(insert_at, target_line)
    return "\n".join(lines) + "\n"


def enable_jolt(project: str, *, allow_prod_mmo: bool = False) -> dict[str, Any]:
    try:
        proj_dir = _resolve_project_path(project)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    guard = _ensure_not_protected_prod(proj_dir, allow_prod_mmo=allow_prod_mmo)
    if guard:
        return guard

    proj_file = proj_dir / "project.godot"
    if not proj_file.is_file():
        return {"ok": False, "error": f"project.godot introuvable dans {proj_dir}"}

    original = proj_file.read_text(encoding="utf-8", errors="replace")
    updated = _upsert_ini_section_key(original, "physics", "3d/physics_engine", '"Jolt Physics"')
    changed = updated != original
    if changed:
        proj_file.write_text(updated, encoding="utf-8")

    return {
        "ok": True,
        "project_dir": str(proj_dir),
        "changed": changed,
        "physics_engine": "Jolt Physics",
    }


def _enable_editor_plugin_in_godot(proj_file: Path, plugin_res_path: str) -> bool:
    text = proj_file.read_text(encoding="utf-8", errors="replace")
    m = re.search(r'(?m)^enabled=PackedStringArray\(([^)]*)\)', text)
    if m:
        existing_raw = m.group(1).strip()
        items = [s.strip().strip('"').strip("'") for s in existing_raw.split(",") if s.strip()]
        if plugin_res_path in items:
            return False
        items.append(plugin_res_path)
        formatted = ", ".join(f'"{item}"' for item in items)
        new_text = text[: m.start()] + f"enabled=PackedStringArray({formatted})" + text[m.end() :]
        proj_file.write_text(new_text, encoding="utf-8")
        return True
    new_text = _upsert_ini_section_key(
        text, "editor_plugins", "enabled", f'PackedStringArray("{plugin_res_path}")'
    )
    proj_file.write_text(new_text, encoding="utf-8")
    return True


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            member_path = (dest_resolved / member.filename).resolve()
            if member_path != dest_resolved and not member_path.is_relative_to(dest_resolved):
                raise ValueError(f"Zip-slip détecté dans l'archive : {member.filename}")
        zf.extractall(dest_resolved)


def _locate_extracted_addon_dir(extract_root: Path, expected_subdir: str) -> Path | None:
    direct = extract_root / expected_subdir
    if direct.is_dir():
        return direct
    addon_leaf = Path(expected_subdir).name
    for candidate in extract_root.rglob(addon_leaf):
        if candidate.is_dir() and candidate.parent.name == "addons":
            return candidate
    for candidate in extract_root.rglob("plugin.cfg"):
        return candidate.parent
    return None


def install_addon(
    project: str,
    addon: str,
    *,
    dry_run: bool = False,
    allow_prod_mmo: bool = False,
) -> dict[str, Any]:
    key = (addon or "").strip().lower()
    if key == "voxel_tools":
        return {
            "ok": False,
            "error": (
                "voxel_tools (Zylann/godot_voxel) n'est pas installable comme addon : "
                "il impose un binaire Godot C++ custom incompatible avec Godot 4.6.3 officiel."
            ),
        }
    if key not in ADDON_CATALOG:
        return {
            "ok": False,
            "error": f"Addon inconnu '{addon}'. Disponibles : {', '.join(sorted(ADDON_CATALOG.keys()))}.",
        }

    try:
        proj_dir = _resolve_project_path(project)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    guard = _ensure_not_protected_prod(proj_dir, allow_prod_mmo=allow_prod_mmo)
    if guard:
        return guard

    proj_file = proj_dir / "project.godot"
    if not proj_file.is_file():
        return {"ok": False, "error": f"project.godot introuvable dans {proj_dir}"}

    spec = ADDON_CATALOG[key]
    target_dir = proj_dir / spec["addon_subdir"]
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "addon": key,
            "name": spec["name"],
            "version": spec["version"],
            "godot_target": spec["godot_target"],
            "url": spec["url"],
            "project_dir": str(proj_dir),
            "target_dir": str(target_dir),
        }

    ADDONS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    zip_name = f"{key}_{spec['version']}.zip".replace("/", "_")
    cached_zip = ADDONS_CACHE_DIR / zip_name
    from_cache = cached_zip.is_file() and cached_zip.stat().st_size > 0
    if not from_cache:
        req = urllib.request.Request(
            spec["url"],
            headers={"User-Agent": "LBG-Gladys-Godot-Forge/1.0"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp, cached_zip.open("wb") as out:
            shutil.copyfileobj(resp, out)

    with tempfile.TemporaryDirectory(prefix=f"gladys_{key}_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _safe_extract_zip(cached_zip, tmp_dir)
        found_dir = _locate_extracted_addon_dir(tmp_dir, spec["addon_subdir"])
        if found_dir is None:
            return {
                "ok": False,
                "error": f"Impossible de localiser '{spec['addon_subdir']}' dans l'archive {cached_zip.name}",
            }
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        if target_dir.exists():
            shutil.rmtree(target_dir)
        shutil.copytree(found_dir, target_dir)

    plugin_enabled = False
    plugin_cfg = target_dir / "plugin.cfg"
    if plugin_cfg.is_file():
        res_path = f"res://{spec['addon_subdir'].rstrip('/')}/plugin.cfg"
        plugin_enabled = _enable_editor_plugin_in_godot(proj_file, res_path)

    return {
        "ok": True,
        "addon": key,
        "version": spec["version"],
        "from_cache": from_cache,
        "target_dir": str(target_dir),
        "plugin_cfg_found": plugin_cfg.is_file(),
        "plugin_enabled_updated": plugin_enabled,
    }


def optimize_glb(
    input_path: str,
    *,
    output_path: str | None = None,
    simplify: float = 1.0,
    compress: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    in_p = Path(input_path).expanduser()
    if not in_p.is_absolute():
        in_p = (REPO_ROOT / in_p).resolve()
    else:
        in_p = in_p.resolve()

    if not in_p.is_file():
        return {"ok": False, "error": f"Fichier d'entrée introuvable : {in_p}"}

    if output_path:
        out_p = Path(output_path).expanduser()
        if not out_p.is_absolute():
            out_p = (REPO_ROOT / out_p).resolve()
        else:
            out_p = out_p.resolve()
    else:
        out_p = in_p.with_name(f"{in_p.stem}_opt{in_p.suffix}")

    if not (0.01 <= float(simplify) <= 1.0):
        return {"ok": False, "error": f"Paramètre simplify hors bornes [0.01, 1.0] : {simplify}"}

    gltfpack_bin = _resolve_gltfpack_bin()
    if not gltfpack_bin and not dry_run:
        return {"ok": False, "error": "Binaire gltfpack introuvable dans PATH ou ~/.local/bin/gltfpack"}

    cmd = [gltfpack_bin or "gltfpack", "-i", str(in_p), "-o", str(out_p)]
    if float(simplify) < 1.0:
        cmd.extend(["-si", f"{float(simplify):.4g}"])
    if compress:
        cmd.append("-cc")

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "command": cmd,
            "input": str(in_p),
            "output": str(out_p),
        }

    out_p.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0 or not out_p.is_file():
        return {
            "ok": False,
            "error": f"gltfpack rc={proc.returncode}: {(proc.stderr or proc.stdout).strip()[-400:]}",
            "command": cmd,
        }

    in_bytes = in_p.stat().st_size
    out_bytes = out_p.stat().st_size
    saved_pct = round((1.0 - (out_bytes / in_bytes)) * 100.0, 2) if in_bytes > 0 else 0.0
    return {
        "ok": True,
        "input": str(in_p),
        "output": str(out_p),
        "input_bytes": in_bytes,
        "output_bytes": out_bytes,
        "saved_pct": saved_pct,
        "command": cmd,
    }


def _mcp_exchange(
    second_method: str,
    second_params: dict[str, Any] | None = None,
    *,
    timeout_s: float = 20.0,
) -> dict[str, Any]:
    node_bin = _find_binary("node")
    godot_bin = _resolve_godot_bin()
    if not node_bin:
        return {"ok": False, "error": "Node.js introuvable dans PATH"}
    if not GODOT_MCP_ENTRY.is_file():
        return {"ok": False, "error": f"godot-mcp non compilé : {GODOT_MCP_ENTRY} introuvable"}

    env = os.environ.copy()
    if godot_bin:
        env["GODOT_PATH"] = godot_bin

    proc = subprocess.Popen(
        [node_bin, str(GODOT_MCP_ENTRY)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    debug_lines: list[str] = []
    try:
        assert proc.stdin is not None and proc.stdout is not None

        def _send(obj: dict[str, Any]) -> None:
            proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
            proc.stdin.flush()

        def _read_for_id(expected_id: int) -> dict[str, Any]:
            import select
            import time

            deadline = time.monotonic() + float(timeout_s)
            while time.monotonic() < deadline:
                remaining = max(0.05, deadline - time.monotonic())
                ready, _, _ = select.select([proc.stdout], [], [], remaining)
                if not ready:
                    continue
                line = proc.stdout.readline()
                if not line:
                    break
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    msg = json.loads(stripped)
                except json.JSONDecodeError:
                    debug_lines.append(stripped[:200])
                    continue
                if isinstance(msg, dict) and msg.get("id") == expected_id:
                    return msg
            raise TimeoutError(f"Timeout MCP ({timeout_s}s) en attente de id={expected_id}")

        _send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "gladys-godot-forge", "version": "1.0.0"},
                },
            }
        )
        init_resp = _read_for_id(1)
        if "error" in init_resp:
            return {"ok": False, "error": f"MCP initialize error: {init_resp['error']}"}

        _send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        _send(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": second_method,
                "params": second_params or {},
            }
        )
        resp = _read_for_id(2)
        if "error" in resp:
            return {"ok": False, "error": f"MCP {second_method} error: {resp['error']}", "debug": debug_lines}
        return {"ok": True, "result": resp.get("result") or {}, "debug": debug_lines}
    except Exception as exc:
        stderr_tail = ""
        try:
            proc.terminate()
            _, err = proc.communicate(timeout=2)
            stderr_tail = (err or "").strip()[-400:]
        except Exception:
            pass
        return {"ok": False, "error": f"Erreur pont godot-mcp : {exc}", "stderr_tail": stderr_tail, "debug": debug_lines}
    finally:
        try:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        except Exception:
            pass
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()


def mcp_tools(timeout_s: float = 15.0) -> dict[str, Any]:
    res = _mcp_exchange("tools/list", {}, timeout_s=timeout_s)
    if not res.get("ok"):
        return res
    raw_tools = (res.get("result") or {}).get("tools") or []
    compact = [
        {
            "name": t.get("name", ""),
            "description": (t.get("description") or "")[:180],
            "required": ((t.get("inputSchema") or {}).get("required") or []),
        }
        for t in raw_tools
        if isinstance(t, dict)
    ]
    return {"ok": True, "count": len(compact), "tools": compact}


def mcp_call(
    tool: str,
    arguments: dict[str, Any] | None = None,
    *,
    timeout_s: float = 45.0,
    allow_prod_mmo: bool = False,
) -> dict[str, Any]:
    tool_name = (tool or "").strip()
    if not tool_name:
        return {"ok": False, "error": "Nom d'outil MCP requis (--tool)"}
    args = dict(arguments or {})

    is_write_tool = any(tok in tool_name.lower() for tok in _MCP_WRITE_TOKENS)
    if is_write_tool and not allow_prod_mmo:
        for path_key in ("projectPath", "project_path", "scenePath", "filePath", "path"):
            val = args.get(path_key)
            if isinstance(val, str) and val.strip():
                candidate = Path(val.strip())
                if not candidate.is_absolute():
                    candidate = (REPO_ROOT / candidate).resolve()
                guard = _ensure_not_protected_prod(candidate, allow_prod_mmo=allow_prod_mmo)
                if guard:
                    return guard

    res = _mcp_exchange("tools/call", {"name": tool_name, "arguments": args}, timeout_s=timeout_s)
    if not res.get("ok"):
        return res
    payload = res.get("result") or {}
    return {
        "ok": not bool(payload.get("isError", False)),
        "tool": tool_name,
        "is_error": bool(payload.get("isError", False)),
        "result": payload,
    }


def validate_project(project: str, *, timeout_s: float = 25.0) -> dict[str, Any]:
    godot_bin = _resolve_godot_bin()
    if not godot_bin:
        return {"ok": False, "error": "Binaire godot introuvable"}
    try:
        proj_dir = _resolve_project_path(project)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    if not (proj_dir / "project.godot").is_file():
        return {"ok": False, "error": f"project.godot introuvable dans {proj_dir}"}

    proc = subprocess.run(
        [godot_bin, "--headless", "--path", str(proj_dir), "--quit-after", "2"],
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    combined = f"{proc.stdout}\n{proc.stderr}"
    has_err = any(marker in combined for marker in ("SCRIPT ERROR", "Parse Error", "ERROR: Failed to load"))
    return {
        "ok": proc.returncode == 0 and not has_err,
        "project_dir": str(proj_dir),
        "returncode": proc.returncode,
        "has_script_or_parse_error": has_err,
        "stdout_tail": proc.stdout.strip()[-600:],
        "stderr_tail": proc.stderr.strip()[-600:],
    }


def run_forge_action(
    action: str = "status",
    params: dict[str, Any] | None = None,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    act = (action or "status").strip().lower()
    p = dict(params or {})
    dr = bool(dry_run or p.get("dry_run", False))

    if act == "status":
        return forge_status()
    if act == "list_addons":
        return list_addons()
    if act == "init_project":
        return init_project(
            str(p.get("name") or ""),
            physics=str(p.get("physics") or "jolt"),
            template=str(p.get("template") or "3d_basic"),
            overwrite=bool(p.get("overwrite", False)),
        )
    if act == "enable_jolt":
        return enable_jolt(str(p.get("project") or p.get("project_path") or ""))
    if act == "install_addon":
        return install_addon(
            str(p.get("project") or p.get("project_path") or ""),
            str(p.get("addon") or ""),
            dry_run=dr,
        )
    if act == "optimize_glb":
        return optimize_glb(
            str(p.get("input") or p.get("input_path") or ""),
            output_path=str(p["output"]) if p.get("output") else None,
            simplify=float(p.get("simplify", 1.0)),
            compress=bool(p.get("compress", False)),
            dry_run=dr,
        )
    if act == "mcp_tools":
        return mcp_tools(timeout_s=float(p.get("timeout", 15.0)))
    if act == "mcp_call":
        raw_args = p.get("arguments") if p.get("arguments") is not None else p.get("args")
        if isinstance(raw_args, str):
            raw_args = json.loads(raw_args) if raw_args.strip() else {}
        return mcp_call(
            str(p.get("tool") or ""),
            raw_args if isinstance(raw_args, dict) else {},
            timeout_s=float(p.get("timeout", 45.0)),
        )
    if act == "validate_project":
        return validate_project(
            str(p.get("project") or p.get("project_path") or ""),
            timeout_s=float(p.get("timeout", 25.0)),
        )
    return {"ok": False, "error": f"Action inconnue : {action}"}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gladys Godot Game-Dev Forge (LBG Studios)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="État Godot, gltfpack, godot-mcp et sandbox")
    sub.add_parser("list_addons", help="Catalogue des 10 briques et addons compatibles Godot 4.6")

    p_init = sub.add_parser("init_project", help="Créer un nouveau projet dans packages/godot-sandbox/")
    p_init.add_argument("--name", required=True)
    p_init.add_argument("--physics", default="jolt", choices=["jolt", "default"])
    p_init.add_argument("--template", default="3d_basic")
    p_init.add_argument("--overwrite", action="store_true")

    p_jolt = sub.add_parser("enable_jolt", help="Activer Jolt Physics dans un project.godot")
    p_jolt.add_argument("--project", required=True)

    p_addon = sub.add_parser("install_addon", help="Installer Terrain3D / LimboAI / Effekseer")
    p_addon.add_argument("--project", required=True)
    p_addon.add_argument("--addon", required=True)
    p_addon.add_argument("--dry-run", action="store_true")

    p_opt = sub.add_parser("optimize_glb", help="Optimiser/compresser un .glb/.gltf via gltfpack")
    p_opt.add_argument("--input", required=True)
    p_opt.add_argument("--output", default=None)
    p_opt.add_argument("--simplify", type=float, default=1.0)
    p_opt.add_argument("--compress", action="store_true")
    p_opt.add_argument("--dry-run", action="store_true")

    p_tools = sub.add_parser("mcp_tools", help="Lister les outils de Coding-Solo/godot-mcp")
    p_tools.add_argument("--timeout", type=float, default=15.0)

    p_call = sub.add_parser("mcp_call", help="Appeler un outil godot-mcp via JSON-RPC stdio")
    p_call.add_argument("--tool", required=True)
    p_call.add_argument("--args-json", default="{}")
    p_call.add_argument("--timeout", type=float, default=45.0)

    p_val = sub.add_parser("validate_project", help="Valider un projet Godot en headless")
    p_val.add_argument("--project", required=True)
    p_val.add_argument("--timeout", type=float, default=25.0)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.cmd == "status":
        res = forge_status()
    elif args.cmd == "list_addons":
        res = list_addons()
    elif args.cmd == "init_project":
        res = init_project(
            args.name,
            physics=args.physics,
            template=args.template,
            overwrite=args.overwrite,
        )
    elif args.cmd == "enable_jolt":
        res = enable_jolt(args.project)
    elif args.cmd == "install_addon":
        res = install_addon(args.project, args.addon, dry_run=args.dry_run)
    elif args.cmd == "optimize_glb":
        res = optimize_glb(
            args.input,
            output_path=args.output,
            simplify=args.simplify,
            compress=args.compress,
            dry_run=args.dry_run,
        )
    elif args.cmd == "mcp_tools":
        res = mcp_tools(timeout_s=args.timeout)
    elif args.cmd == "mcp_call":
        try:
            parsed_args = json.loads(args.args_json) if args.args_json.strip() else {}
        except json.JSONDecodeError as exc:
            print(json.dumps({"ok": False, "error": f"--args-json invalide : {exc}"}, ensure_ascii=False))
            return 2
        res = mcp_call(args.tool, parsed_args, timeout_s=args.timeout)
    elif args.cmd == "validate_project":
        res = validate_project(args.project, timeout_s=args.timeout)
    else:
        res = {"ok": False, "error": f"Commande inconnue: {args.cmd}"}

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
