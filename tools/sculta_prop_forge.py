#!/usr/bin/env python3
"""Sculta 3D Prop Forge — Génération locale 0 € (sans GPU) de props .glb pour Godot.

Encapsule `npx -y sculta-3d` (moteur pure-Rust/WASM ~0.8 Mo, syntaxe Sculta-Pipe,
booléens CSG manifold stricts, rendu PNG multi-vues sans GPU et export GLB).
Validation optionnelle dans Godot 4.6 headless (`GLTFDocument` + `GLTFState`).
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
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = REPO_ROOT / "tools" / "studio_content_engine" / "output" / "sculta_props"
PRIME_CLIENT_MODELS_DIR = REPO_ROOT / "packages" / "prime-client" / "assets" / "models"
DEFAULT_GODOT_BIN = shutil.which("godot") or str(Path.home() / ".local" / "bin" / "godot")

_SLUG_RE = re.compile(r"[^a-zA-Z0-9_-]+")

PRESETS: dict[str, dict[str, str]] = {
    "sci_fi_crate": {
        "description": "Caisse industrielle Scrapaltaï biseautée avec nervures latérales, couvercle renforcé et voyant ambre.",
        "script": """
# Caisse industrielle Lost Heaven / Scrapaltai (Z-up, metres)
base_plinth = box(1.24, 0.84, 0.08) | align_z0(0) | bevel(top_rim, 0.02, segs=2) | mat("dark_steel", color=(0.18, 0.21, 0.25), metallic=0.85, roughness=0.35)
body_core = box(1.10, 0.72, 0.56) | align_z0(0.08) | bevel(vertical, 0.04, segs=2) | bevel(top_rim, 0.02, segs=2) | mat("alloy_sand", color=(0.62, 0.54, 0.40), metallic=0.30, roughness=0.58)
rib_front_l = box(0.08, 0.06, 0.48) | move(-0.34, -0.36, 0.36) | bevel(vertical, 0.015, segs=1) | mat("dark_steel", color=(0.20, 0.24, 0.29), metallic=0.85, roughness=0.35)
rib_front_r = box(0.08, 0.06, 0.48) | move(0.34, -0.36, 0.36) | bevel(vertical, 0.015, segs=1) | mat("dark_steel", color=(0.20, 0.24, 0.29), metallic=0.85, roughness=0.35)
rib_back_l = box(0.08, 0.06, 0.48) | move(-0.34, 0.36, 0.36) | bevel(vertical, 0.015, segs=1) | mat("dark_steel", color=(0.20, 0.24, 0.29), metallic=0.85, roughness=0.35)
rib_back_r = box(0.08, 0.06, 0.48) | move(0.34, 0.36, 0.36) | bevel(vertical, 0.015, segs=1) | mat("dark_steel", color=(0.20, 0.24, 0.29), metallic=0.85, roughness=0.35)
lid_cap = box(1.18, 0.80, 0.09) | align_z0(0.64) | bevel(top_rim, 0.025, segs=2) | bevel(vertical, 0.03, segs=2) | mat("dark_steel", color=(0.22, 0.26, 0.31), metallic=0.85, roughness=0.32)
latch_front = box(0.24, 0.06, 0.10) | move(0, -0.38, 0.61) | bevel(top_rim, 0.01, segs=1) | mat("hazard_orange", color=(0.88, 0.42, 0.10), metallic=0.20, roughness=0.45)
status_strip = box(0.36, 0.02, 0.04) | move(0, -0.37, 0.46) | mat("beacon_amber", color=(1.0, 0.62, 0.14), emissive=(1.0, 0.48, 0.06), roughness=0.2)
""".strip(),
    },
    "colony_beacon": {
        "description": "Balise relais de colonie Scrapaltaï avec socle octogonal, mât nervuré, antennes et noyau lumineux cyan.",
        "script": """
# Balise relais de colonie Scrapaltai (Z-up, metres)
foot_plate = cyl(0.56, 0.10, segs=8) | align_z0(0) | bevel(top_rim, 0.02, segs=2) | mat("dark_steel", color=(0.17, 0.20, 0.24), metallic=0.88, roughness=0.36)
pedestal = cone(0.42, 0.24, 0.46, segs=8) | align_z0(0.10) | mat("weathered_iron", color=(0.35, 0.34, 0.32), metallic=0.65, roughness=0.52)
collar_low = cyl(0.27, 0.08, segs=16) | align_z0(0.56) | bevel(top_rim, 0.015, segs=1) | mat("hazard_orange", color=(0.86, 0.40, 0.10), metallic=0.18, roughness=0.48)
mast = cyl(0.11, 1.35, segs=16) | align_z0(0.64) | mat("brushed_steel", color=(0.56, 0.60, 0.66), metallic=0.90, roughness=0.28)
fin_n = box(0.05, 0.26, 0.48) | move(0, 0.18, 1.05) | bevel(top_rim, 0.01, segs=1) | mat("dark_steel", color=(0.20, 0.24, 0.28), metallic=0.85, roughness=0.35)
fin_s = box(0.05, 0.26, 0.48) | move(0, -0.18, 1.05) | bevel(top_rim, 0.01, segs=1) | mat("dark_steel", color=(0.20, 0.24, 0.28), metallic=0.85, roughness=0.35)
fin_e = box(0.26, 0.05, 0.48) | move(0.18, 0, 1.05) | bevel(top_rim, 0.01, segs=1) | mat("dark_steel", color=(0.20, 0.24, 0.28), metallic=0.85, roughness=0.35)
fin_w = box(0.26, 0.05, 0.48) | move(-0.18, 0, 1.05) | bevel(top_rim, 0.01, segs=1) | mat("dark_steel", color=(0.20, 0.24, 0.28), metallic=0.85, roughness=0.35)
beacon_ring_bot = cyl(0.24, 0.07, segs=16) | align_z0(1.99) | bevel(top_rim, 0.015, segs=1) | mat("dark_steel", color=(0.18, 0.22, 0.26), metallic=0.88, roughness=0.32)
beacon_core = cyl(0.16, 0.34, segs=16) | align_z0(2.06) | mat("relay_cyan", color=(0.20, 0.85, 1.0), emissive=(0.15, 0.78, 1.0), roughness=0.18)
beacon_ring_top = cyl(0.24, 0.07, segs=16) | align_z0(2.40) | bevel(top_rim, 0.015, segs=1) | mat("dark_steel", color=(0.18, 0.22, 0.26), metallic=0.88, roughness=0.32)
spire = cone(0.05, 0.012, 0.52, segs=12) | align_z0(2.47) | mat("brushed_steel", color=(0.68, 0.72, 0.76), metallic=0.92, roughness=0.22)
""".strip(),
    },
    "terminal_pedestal": {
        "description": "Borne terminal modulaire avec pied biseauté, console inclinée, écran émissif émeraude et clavier intégré.",
        "script": """
# Borne terminal modulaire (Z-up, metres)
foot = box(0.76, 0.62, 0.08) | align_z0(0) | bevel(top_rim, 0.02, segs=2) | mat("dark_steel", color=(0.16, 0.19, 0.23), metallic=0.85, roughness=0.36)
column = box(0.46, 0.36, 0.92) | align_z0(0.08) | bevel(vertical, 0.03, segs=2) | mat("chassis_slate", color=(0.28, 0.32, 0.38), metallic=0.55, roughness=0.46)
side_trim_l = box(0.05, 0.42, 0.78) | move(-0.24, 0, 0.50) | bevel(vertical, 0.01, segs=1) | mat("hazard_orange", color=(0.82, 0.39, 0.12), metallic=0.20, roughness=0.48)
side_trim_r = box(0.05, 0.42, 0.78) | move(0.24, 0, 0.50) | bevel(vertical, 0.01, segs=1) | mat("hazard_orange", color=(0.82, 0.39, 0.12), metallic=0.20, roughness=0.48)
desk_tray = box(0.68, 0.44, 0.08) | bevel(top_rim, 0.015, segs=2) | rot(18, 0, 0) | move(0, -0.06, 0.99) | mat("dark_steel", color=(0.18, 0.22, 0.27), metallic=0.85, roughness=0.34)
keyboard_pad = box(0.50, 0.20, 0.03) | rot(18, 0, 0) | move(0, -0.10, 1.03) | mat("key_deck", color=(0.10, 0.12, 0.15), metallic=0.40, roughness=0.60)
neck_post = box(0.24, 0.12, 0.22) | align_z0(0.96) | move(0, 0.10, 0) | mat("dark_steel", color=(0.20, 0.24, 0.29), metallic=0.85, roughness=0.35)
screen_frame = box(0.68, 0.10, 0.44) | bevel(vertical, 0.02, segs=2) | bevel(top_rim, 0.02, segs=2) | rot(-16, 0, 0) | move(0, 0.10, 1.28) | mat("dark_steel", color=(0.17, 0.20, 0.24), metallic=0.85, roughness=0.33)
screen_glass = box(0.56, 0.02, 0.32) | rot(-16, 0, 0) | move(0, 0.045, 1.264) | mat("ui_emerald", color=(0.10, 0.82, 0.62), emissive=(0.06, 0.68, 0.48), roughness=0.14)
""".strip(),
    },
}

_GODOT_VALIDATE_SCRIPT = """extends SceneTree

func _init() -> void:
\tvar args := OS.get_cmdline_user_args()
\tif args.is_empty():
\t\tprint(JSON.stringify({"ok": false, "error": "missing_glb_path"}))
\t\tquit(2)
\t\treturn
\tvar glb_path := args[0]
\tvar doc := GLTFDocument.new()
\tvar state := GLTFState.new()
\tvar err := doc.append_from_file(glb_path, state)
\tif err != OK:
\t\tprint(JSON.stringify({"ok": false, "error": "append_from_file_failed", "code": err}))
\t\tquit(1)
\t\treturn
\tvar root := doc.generate_scene(state)
\tif root == null:
\t\tprint(JSON.stringify({"ok": false, "error": "generate_scene_null"}))
\t\tquit(1)
\t\treturn
\tvar mesh_count := 0
\tvar vertex_count := 0
\tvar nan_count := 0
\tvar has_aabb := false
\tvar combined := AABB()
\tvar stack: Array[Node] = [root]
\twhile not stack.is_empty():
\t\tvar node: Node = stack.pop_back()
\t\tfor c in node.get_children():
\t\t\tstack.append(c)
\t\tvar resolved_mesh: Mesh = null
\t\tif node is MeshInstance3D:
\t\t\tresolved_mesh = (node as MeshInstance3D).mesh
\t\telif node is ImporterMeshInstance3D:
\t\t\tvar imp := (node as ImporterMeshInstance3D).mesh
\t\t\tif imp != null:
\t\t\t\tresolved_mesh = imp.get_mesh()
\t\tif resolved_mesh != null:
\t\t\tmesh_count += 1
\t\t\tvar local_aabb := resolved_mesh.get_aabb()
\t\t\tvar xf := Transform3D.IDENTITY
\t\t\tvar cur: Node = node
\t\t\twhile cur != null and cur != root:
\t\t\t\tif cur is Node3D:
\t\t\t\t\txf = (cur as Node3D).transform * xf
\t\t\t\tcur = cur.get_parent()
\t\t\tvar world_aabb := xf * local_aabb
\t\t\tif not has_aabb:
\t\t\t\tcombined = world_aabb
\t\t\t\thas_aabb = true
\t\t\telse:
\t\t\t\tcombined = combined.merge(world_aabb)
\t\t\tfor s in range(resolved_mesh.get_surface_count()):
\t\t\t\tvar arrays := resolved_mesh.surface_get_arrays(s)
\t\t\t\tif arrays.size() > Mesh.ARRAY_VERTEX and arrays[Mesh.ARRAY_VERTEX] != null:
\t\t\t\t\tvar verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
\t\t\t\t\tvertex_count += verts.size()
\t\t\t\t\tfor v in verts:
\t\t\t\t\t\tif not is_finite(v.x) or not is_finite(v.y) or not is_finite(v.z):
\t\t\t\t\t\t\tnan_count += 1
\troot.free()
\tvar finite_aabb := has_aabb and is_finite(combined.position.x) and is_finite(combined.position.y) and is_finite(combined.position.z) and is_finite(combined.size.x) and is_finite(combined.size.y) and is_finite(combined.size.z)
\tvar non_empty := finite_aabb and combined.size.length() > 0.001
\tvar ok := mesh_count >= 1 and vertex_count > 0 and nan_count == 0 and non_empty
\tprint(JSON.stringify({
\t\t"ok": ok,
\t\t"mesh_count": mesh_count,
\t\t"vertex_count": vertex_count,
\t\t"nan_count": nan_count,
\t\t"aabb_min": [combined.position.x, combined.position.y, combined.position.z],
\t\t"aabb_size": [combined.size.x, combined.size.y, combined.size.z],
\t\t"finite_aabb": finite_aabb,
\t}))
\tquit(0 if ok else 1)
"""


def sanitize_slug(value: str, default: str = "prop") -> str:
    cleaned = _SLUG_RE.sub("_", (value or "").strip()).strip("_-").lower()
    if not cleaned:
        return default
    if ".." in cleaned or "/" in cleaned or "\\" in cleaned:
        raise ValueError(f"Identifiant de prop invalide : {value!r}")
    return cleaned[:64]


def resolve_safe_path(base_dir: Path, filename: str) -> Path:
    base = base_dir.resolve()
    target = (base / filename).resolve()
    if base != target and base not in target.parents:
        raise ValueError(f"Chemin hors du répertoire autorisé : {filename!r}")
    return target


def build_sculta_eval_cmd(
    *,
    script_path: Path,
    glb_out: Path,
    render_out: Path | None = None,
    draw_out: Path | None = None,
    view: str = "quad",
    size: int = 768,
    strict: bool = True,
    pivot: str = "base",
    critique: bool = False,
) -> list[str]:
    cmd = [
        "npx",
        "-y",
        "sculta-3d",
        "eval",
        "--scene",
        "--strict" if strict else "--no-strict",
        "--pivot",
        pivot,
        "--out",
        str(glb_out),
        "--json",
    ]
    if critique:
        cmd.append("--critique")
    if render_out is not None:
        cmd.extend(["--render", str(render_out), "--view", view, "--size", str(int(size))])
    if draw_out is not None:
        cmd.extend(["--draw", str(draw_out)])
    cmd.append(str(script_path))
    return cmd


def _parse_last_json(stdout: str) -> dict[str, Any]:
    lines = [ln.strip() for ln in (stdout or "").splitlines() if ln.strip()]
    for ln in reversed(lines):
        if ln.startswith("{") and ln.endswith("}"):
            try:
                parsed = json.loads(ln)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue
    return {}


def list_presets() -> dict[str, Any]:
    return {
        "ok": True,
        "count": len(PRESETS),
        "presets": [
            {"name": name, "description": meta["description"]}
            for name, meta in sorted(PRESETS.items())
        ],
    }


def validate_glb_with_godot(
    glb_path: Path,
    *,
    godot_bin: str | None = None,
    timeout_s: int = 45,
) -> dict[str, Any]:
    bin_path = godot_bin or DEFAULT_GODOT_BIN
    if not bin_path or not Path(bin_path).is_file():
        return {"ok": False, "error": f"Binaire Godot introuvable ({bin_path})."}
    if not glb_path.is_file():
        return {"ok": False, "error": f"GLB introuvable ({glb_path})."}

    with tempfile.NamedTemporaryFile("w", suffix=".gd", delete=False, encoding="utf-8") as tmp:
        tmp.write(_GODOT_VALIDATE_SCRIPT)
        gd_path = Path(tmp.name)
    try:
        proc = subprocess.run(
            [bin_path, "--headless", "--script", str(gd_path), "--", str(glb_path.resolve())],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        parsed = _parse_last_json(proc.stdout)
        if not parsed:
            return {
                "ok": False,
                "exit_code": proc.returncode,
                "error": "Sortie JSON Godot absente",
                "stdout_tail": (proc.stdout or "")[-400:],
                "stderr_tail": (proc.stderr or "")[-400:],
            }
        parsed["exit_code"] = proc.returncode
        return parsed
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Timeout validation Godot ({timeout_s} s)."}
    finally:
        try:
            gd_path.unlink(missing_ok=True)
        except OSError:
            pass


def inspect_glb(file_path: str | Path, *, timeout_s: int = 45) -> dict[str, Any]:
    target = Path(file_path).expanduser().resolve()
    if not target.is_file():
        return {"ok": False, "error": f"Fichier introuvable : {target}"}
    if not shutil.which("npx"):
        return {"ok": False, "error": "npx introuvable dans le PATH."}
    proc = subprocess.run(
        ["npx", "-y", "sculta-3d", "inspect", "--json", str(target)],
        capture_output=True,
        text=True,
        timeout=timeout_s,
        check=False,
    )
    parsed = _parse_last_json(proc.stdout)
    return {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "file": str(target),
        "inspect": parsed if parsed else (proc.stdout or "").strip()[:1000],
        "stderr": (proc.stderr or "").strip()[:400],
    }


def build_prop(
    *,
    preset: str = "",
    script_path: str | Path | None = None,
    name: str = "",
    out_dir: Path = DEFAULT_OUT_DIR,
    view: str = "quad",
    size: int = 768,
    strict: bool = True,
    pivot: str = "base",
    critique: bool = False,
    render_preview: bool = True,
    emit_svg: bool = False,
    validate_godot: bool = False,
    install_prime_client: bool = False,
    timeout_s: int = 90,
) -> dict[str, Any]:
    if not shutil.which("npx"):
        return {"ok": False, "error": "npx introuvable dans le PATH."}
    if bool(preset) == bool(script_path):
        return {"ok": False, "error": "Spécifier exactement l'un de `preset` ou `script_path`."}

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    if preset:
        key = preset.strip().lower()
        if key not in PRESETS:
            return {
                "ok": False,
                "error": f"Preset inconnu : {preset!r}. Disponibles : {', '.join(sorted(PRESETS))}",
            }
        slug = sanitize_slug(name or key, default=key)
        sculta_file = resolve_safe_path(out_root, f"{slug}.sculta")
        sculta_file.write_text(PRESETS[key]["script"] + "\n", encoding="utf-8")
    else:
        src = Path(str(script_path)).expanduser().resolve()
        if not src.is_file():
            return {"ok": False, "error": f"Script Sculta introuvable : {src}"}
        slug = sanitize_slug(name or src.stem, default="custom_prop")
        sculta_file = src

    glb_out = resolve_safe_path(out_root, f"{slug}.glb")
    png_out = resolve_safe_path(out_root, f"{slug}.png") if render_preview else None
    svg_out = resolve_safe_path(out_root, f"{slug}.svg") if emit_svg else None

    cmd = build_sculta_eval_cmd(
        script_path=sculta_file,
        glb_out=glb_out,
        render_out=png_out,
        draw_out=svg_out,
        view=view,
        size=size,
        strict=strict,
        pivot=pivot,
        critique=critique,
    )
    env = dict(os.environ)
    env.setdefault("NO_COLOR", "1")
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Timeout sculta-3d ({timeout_s} s).", "cmd": cmd}

    parsed = _parse_last_json(proc.stdout)
    ok = proc.returncode == 0 and glb_out.is_file() and glb_out.stat().st_size > 0
    result: dict[str, Any] = {
        "ok": ok,
        "exit_code": proc.returncode,
        "name": slug,
        "preset": preset or None,
        "script": str(sculta_file),
        "glb": str(glb_out) if glb_out.is_file() else None,
        "glb_bytes": glb_out.stat().st_size if glb_out.is_file() else 0,
        "png": str(png_out) if (png_out and png_out.is_file()) else None,
        "svg": str(svg_out) if (svg_out and svg_out.is_file()) else None,
        "sculta": parsed if parsed else None,
    }
    if not ok:
        result["error"] = (parsed.get("error") if parsed else None) or (proc.stderr or proc.stdout).strip()[:500]
        return result

    if validate_godot:
        gv = validate_glb_with_godot(glb_out)
        result["godot_validation"] = gv
        if not gv.get("ok"):
            result["ok"] = False
            result["error"] = f"Validation Godot échouée : {gv.get('error') or gv}"
            return result

    if install_prime_client:
        PRIME_CLIENT_MODELS_DIR.mkdir(parents=True, exist_ok=True)
        dest = resolve_safe_path(PRIME_CLIENT_MODELS_DIR, f"{slug}.glb")
        shutil.copy2(glb_out, dest)
        result["installed_prime_client"] = str(dest)

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Forge de props 3D Sculta (Rust/WASM) pour Godot.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list-presets", help="Lister les presets Sculta intégrés.")

    p_build = sub.add_parser("build", help="Compiler un preset ou script .sculta vers .glb/.png/.svg.")
    src_group = p_build.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--preset", choices=sorted(PRESETS), help="Nom du preset intégré.")
    src_group.add_argument("--script", help="Chemin vers un script .sculta personnalisé.")
    p_build.add_argument("--name", default="", help="Nom de sortie (slug).")
    p_build.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR), help="Répertoire de sortie.")
    p_build.add_argument("--view", default="quad", choices=["quad", "front", "back", "right", "left", "top", "iso"])
    p_build.add_argument("--size", type=int, default=768)
    p_build.add_argument("--no-strict", action="store_true")
    p_build.add_argument("--no-render", action="store_true")
    p_build.add_argument("--draw-svg", action="store_true")
    p_build.add_argument("--critique", action="store_true")
    p_build.add_argument("--pivot", default="base", choices=["origin", "center", "base"])
    p_build.add_argument("--validate-godot", action="store_true")
    p_build.add_argument("--install-prime-client", action="store_true")
    p_build.add_argument("--timeout-s", type=int, default=90)

    p_insp = sub.add_parser("inspect", help="Inspecter un fichier .glb via sculta-3d.")
    p_insp.add_argument("--file", required=True, help="Chemin du fichier .glb.")
    p_insp.add_argument("--timeout-s", type=int, default=45)

    args = parser.parse_args(argv)
    if args.command == "list-presets":
        res = list_presets()
    elif args.command == "build":
        res = build_prop(
            preset=args.preset or "",
            script_path=args.script,
            name=args.name,
            out_dir=Path(args.out_dir),
            view=args.view,
            size=args.size,
            strict=not args.no_strict,
            pivot=args.pivot,
            critique=args.critique,
            render_preview=not args.no_render,
            emit_svg=args.draw_svg,
            validate_godot=args.validate_godot,
            install_prime_client=args.install_prime_client,
            timeout_s=args.timeout_s,
        )
    else:
        res = inspect_glb(args.file, timeout_s=args.timeout_s)

    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
