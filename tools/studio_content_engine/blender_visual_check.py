#!/usr/bin/env python3
"""Harness visuel immuable pour Blender (inspiré d'OpenSource Lab Ép. 12 `vue.py`).

Fonctions pure-Python importables sans `bpy` (cadrage caméra, planche comparative
référence/modèle, planche contact 2x2, rapport `visual_report.json` et `--dry-run`).
Lorsque lancé sous `blender --background -P tools/studio_content_engine/blender_visual_check.py -- ...`,
importe un `.glb`, calcule les statistiques maillage (objets, dimensions, triangles,
échelles non appliquées), rend les vues orthographiques/3/4 demandées et assemble les
planches PNG prêtes pour `inspect_image`.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import bpy  # type: ignore
    from mathutils import Vector  # type: ignore
except ImportError:  # pragma: no cover - mode pure-Python hors Blender
    bpy = None
    Vector = None

STANDARD_VIEWS: dict[str, dict[str, Any]] = {
    "avant": {
        "label": "Trois-quarts avant",
        "direction": (0.72, 0.72, 0.42),
        "ortho": False,
    },
    "arriere": {
        "label": "Trois-quarts arrière",
        "direction": (-0.72, -0.72, 0.42),
        "ortho": False,
    },
    "profil": {
        "label": "Profil gauche (ortho)",
        "direction": (-1.0, 0.0, 0.02),
        "ortho": True,
    },
    "face": {
        "label": "Face avant (ortho)",
        "direction": (0.0, 1.0, 0.02),
        "ortho": True,
    },
    "dessus": {
        "label": "Dessus (ortho)",
        "direction": (0.0, -0.02, 1.0),
        "ortho": True,
    },
    "cote": {
        "label": "Trois-quarts côté",
        "direction": (1.0, 0.15, 0.25),
        "ortho": False,
    },
}


def parse_check_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse les arguments CLI, en ignorant les flags Blender avant `--`."""
    raw = list(sys.argv[1:] if argv is None else argv)
    if "--" in raw:
        raw = raw[raw.index("--") + 1 :]

    parser = argparse.ArgumentParser(description="Harness visuel fixe Blender pour contrôle .glb")
    parser.add_argument("--glb", required=True, help="Chemin du fichier .glb/.gltf à contrôler")
    parser.add_argument("--out-dir", required=True, help="Dossier de sortie des PNG et du visual_report.json")
    parser.add_argument("--ref", default="", help="Image maquette de référence optionnelle (pour comparaison haut/bas)")
    parser.add_argument(
        "--views",
        default="avant,profil,face,arriere",
        help="Liste CSV des vues parmi: avant,arriere,profil,face,dessus,cote",
    )
    parser.add_argument("--res", default="960x540", help="Résolution LxH (défaut 960x540)")
    parser.add_argument("--samples", type=int, default=16, help="Échantillons Cycles/EEVEE (défaut 16)")
    parser.add_argument(
        "--engine",
        default="CYCLES",
        choices=["CYCLES", "BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"],
        help="Moteur de rendu Blender",
    )
    parser.add_argument("--dry-run", action="store_true", help="Planifie les vues sans lancer Blender")
    return parser.parse_args(raw)


def _parse_resolution(res_str: str) -> tuple[int, int]:
    parts = (res_str or "960x540").lower().split("x")
    if len(parts) != 2:
        raise ValueError(f"Résolution invalide '{res_str}', format attendu LxH (ex: 960x540)")
    w, h = int(parts[0]), int(parts[1])
    if w < 64 or h < 64:
        raise ValueError(f"Résolution trop petite : {w}x{h}")
    return w, h


def _parse_views_list(views_csv: str) -> list[str]:
    items = [v.strip().lower() for v in (views_csv or "").split(",") if v.strip()]
    if not items:
        return ["avant", "profil", "face", "arriere"]
    unknown = [v for v in items if v not in STANDARD_VIEWS]
    if unknown:
        raise ValueError(f"Vues inconnues {unknown}. Autorisées : {list(STANDARD_VIEWS.keys())}")
    return list(dict.fromkeys(items))


def compute_camera_framing(
    bbox_min: tuple[float, float, float],
    bbox_max: tuple[float, float, float],
    view_name: str,
    fov_deg: float = 35.0,
    fill_ratio: float = 0.72,
) -> dict[str, Any]:
    """Calcule la position et le zoom caméra pour que le modèle remplisse ~72 % du cadre."""
    if view_name not in STANDARD_VIEWS:
        raise ValueError(f"Vue inconnue '{view_name}'. Autorisées : {list(STANDARD_VIEWS.keys())}")

    cx = (float(bbox_min[0]) + float(bbox_max[0])) * 0.5
    cy = (float(bbox_min[1]) + float(bbox_max[1])) * 0.5
    cz = (float(bbox_min[2]) + float(bbox_max[2])) * 0.5
    dx = max(0.05, float(bbox_max[0]) - float(bbox_min[0]))
    dy = max(0.05, float(bbox_max[1]) - float(bbox_min[1]))
    dz = max(0.05, float(bbox_max[2]) - float(bbox_min[2]))

    radius = max(0.25, 0.5 * math.sqrt(dx * dx + dy * dy + dz * dz))
    spec = STANDARD_VIEWS[view_name]
    vx, vy, vz = (float(c) for c in spec["direction"])
    norm = math.sqrt(vx * vx + vy * vy + vz * vz) or 1.0
    ux, uy, uz = vx / norm, vy / norm, vz / norm

    safe_fill = max(0.35, min(float(fill_ratio), 0.95))
    half_fov_rad = math.radians(max(10.0, min(float(fov_deg), 85.0)) * 0.5)
    distance = (radius / math.sin(half_fov_rad)) / safe_fill
    ortho_scale = (2.0 * radius) / safe_fill

    return {
        "view": view_name,
        "label": spec["label"],
        "ortho": bool(spec["ortho"]),
        "center": [round(cx, 4), round(cy, 4), round(cz, 4)],
        "target": [round(cx, 4), round(cy, 4), round(cz, 4)],
        "dimensions": [round(dx, 4), round(dy, 4), round(dz, 4)],
        "radius": round(radius, 4),
        "distance": round(distance, 4),
        "ortho_scale": round(ortho_scale, 4),
        "fov_deg": float(fov_deg),
        "location": [
            round(cx + ux * distance, 4),
            round(cy + uy * distance, 4),
            round(cz + uz * distance, 4),
        ],
    }


def compose_comparison_sheet(
    render_path: Path,
    ref_path: Path,
    out_path: Path,
    label_top: str = "REFERENCE",
    label_bottom: str = "MODELE",
) -> dict[str, Any]:
    """Empile verticalement l'image de référence (haut) et le rendu (bas) à largeur identique."""
    try:
        from PIL import Image, ImageDraw  # type: ignore
    except ImportError:
        return {"ok": False, "reason": "pillow_unavailable", "out_path": str(out_path)}

    if not render_path.is_file() or not ref_path.is_file():
        return {
            "ok": False,
            "reason": "missing_input",
            "render_exists": render_path.is_file(),
            "ref_exists": ref_path.is_file(),
        }

    with Image.open(ref_path) as im_ref, Image.open(render_path) as im_ren:
        target_w = max(im_ref.width, im_ren.width, 640)
        ref_h = max(1, int(round(im_ref.height * (target_w / max(1, im_ref.width)))))
        ren_h = max(1, int(round(im_ren.height * (target_w / max(1, im_ren.width)))))
        top = im_ref.convert("RGB").resize((target_w, ref_h), Image.Resampling.LANCZOS)
        bottom = im_ren.convert("RGB").resize((target_w, ren_h), Image.Resampling.LANCZOS)

        sep = 4
        canvas = Image.new("RGB", (target_w, ref_h + sep + ren_h), (18, 24, 38))
        canvas.paste(top, (0, 0))
        canvas.paste(bottom, (0, ref_h + sep))

        draw = ImageDraw.Draw(canvas)
        draw.rectangle([(8, 8), (16 + len(label_top) * 7, 28)], fill=(12, 16, 26))
        draw.text((12, 12), label_top, fill=(245, 195, 90))
        draw.rectangle([(8, ref_h + sep + 8), (16 + len(label_bottom) * 7, ref_h + sep + 28)], fill=(12, 16, 26))
        draw.text((12, ref_h + sep + 12), label_bottom, fill=(110, 235, 195))

        out_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(out_path, format="PNG")
        return {
            "ok": True,
            "out_path": str(out_path),
            "width": canvas.width,
            "height": canvas.height,
        }


def compose_contact_sheet(view_paths: list[Path], out_path: Path, cols: int = 2) -> dict[str, Any]:
    """Assemble une grille de contrôle (par défaut 2x2) à partir des vues rendues."""
    try:
        from PIL import Image, ImageDraw  # type: ignore
    except ImportError:
        return {"ok": False, "reason": "pillow_unavailable", "out_path": str(out_path)}

    valid = [p for p in view_paths if p.is_file()]
    if not valid:
        return {"ok": False, "reason": "no_views_available"}

    safe_cols = max(1, int(cols or 2))
    rows = math.ceil(len(valid) / safe_cols)
    cell_w, cell_h = 480, 270
    pad = 8
    canvas = Image.new(
        "RGB",
        (safe_cols * cell_w + (safe_cols + 1) * pad, rows * cell_h + (rows + 1) * pad),
        (14, 18, 28),
    )
    draw = ImageDraw.Draw(canvas)

    for idx, p in enumerate(valid):
        r, c = divmod(idx, safe_cols)
        x = pad + c * (cell_w + pad)
        y = pad + r * (cell_h + pad)
        with Image.open(p) as im:
            tile = im.convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
            canvas.paste(tile, (x, y))
        draw.rectangle([(x + 6, y + 6), (x + 14 + len(p.stem) * 7, y + 26)], fill=(10, 14, 24))
        draw.text((x + 10, y + 10), p.stem, fill=(230, 240, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")
    return {
        "ok": True,
        "out_path": str(out_path),
        "count": len(valid),
        "width": canvas.width,
        "height": canvas.height,
    }


def build_visual_report(
    glb_path: Path,
    out_dir: Path,
    rendered_views: list[dict[str, Any]],
    stats: dict[str, Any],
    comparison_sheets: list[str] | None = None,
    contact_sheet: str = "",
) -> dict[str, Any]:
    """Construit et sauvegarde atomiquement `visual_report.json` dans `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "ok": True,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "glb_path": str(glb_path),
        "out_dir": str(out_dir),
        "stats": stats,
        "views": rendered_views,
        "comparison_sheets": list(comparison_sheets or []),
        "contact_sheet": contact_sheet,
    }
    report_path = out_dir / "visual_report.json"
    tmp_path = out_dir / "visual_report.json.tmp"
    tmp_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(report_path)
    report["report_path"] = str(report_path)
    return report


def _render_in_blender(args: argparse.Namespace) -> dict[str, Any]:  # pragma: no cover
    if bpy is None:
        raise RuntimeError("bpy indisponible : exécuter via `blender --background -P ...`")

    glb_path = Path(args.glb).expanduser().resolve()
    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if not glb_path.is_file():
        return {"ok": False, "error": "glb_not_found", "glb_path": str(glb_path)}

    width, height = _parse_resolution(args.res)
    views = _parse_views_list(args.views)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))

    mesh_objs = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    all_objs = [obj.name for obj in bpy.context.scene.objects]
    if not mesh_objs:
        return {"ok": False, "error": "no_mesh_in_glb", "glb_path": str(glb_path), "objects": all_objs}

    min_co = [float("inf"), float("inf"), float("inf")]
    max_co = [float("-inf"), float("-inf"), float("-inf")]
    total_triangles = 0
    unapplied_scales: list[str] = []

    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj in mesh_objs:
        sx, sy, sz = obj.scale
        if abs(sx - 1.0) > 1e-3 or abs(sy - 1.0) > 1e-3 or abs(sz - 1.0) > 1e-3:
            unapplied_scales.append(obj.name)
        for corner in obj.bound_box:
            world_pt = obj.matrix_world @ Vector(corner)
            for idx in range(3):
                min_co[idx] = min(min_co[idx], float(world_pt[idx]))
                max_co[idx] = max(max_co[idx], float(world_pt[idx]))
        eval_obj = obj.evaluated_get(depsgraph)
        mesh_eval = eval_obj.to_mesh()
        if mesh_eval is not None:
            mesh_eval.calc_loop_triangles()
            total_triangles += len(mesh_eval.loop_triangles)
            eval_obj.to_mesh_clear()

    scene = bpy.context.scene
    scene.render.engine = args.engine
    if args.engine == "CYCLES":
        scene.cycles.device = "CPU"
        scene.cycles.samples = max(4, int(args.samples or 16))
        scene.cycles.use_denoising = True
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.image_settings.file_format = "PNG"

    world = bpy.data.worlds.new("VisualCheckWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.04, 0.06, 0.11, 1.0)
        bg.inputs[1].default_value = 1.0

    def _add_sun(name: str, rot_deg: tuple[float, float, float], energy: float, color: tuple[float, float, float]) -> None:
        ldata = bpy.data.lights.new(name=name, type="SUN")
        ldata.energy = energy
        ldata.color = color
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        lobj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        scene.collection.objects.link(lobj)

    _add_sun("KeySun", (48.0, 12.0, -35.0), 3.2, (1.0, 0.96, 0.90))
    _add_sun("FillSun", (60.0, -15.0, 130.0), 1.4, (0.72, 0.85, 1.0))
    _add_sun("RimSun", (25.0, 0.0, 170.0), 1.8, (0.95, 0.80, 1.0))

    cam_data = bpy.data.cameras.new("VisualCheckCam")
    cam_data.sensor_fit = "VERTICAL"
    cam_obj = bpy.data.objects.new("VisualCheckCam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    rendered_views: list[dict[str, Any]] = []
    view_paths: list[Path] = []
    comparison_sheets: list[str] = []
    ref_path = Path(args.ref).expanduser().resolve() if args.ref else None

    for vname in views:
        framing = compute_camera_framing(tuple(min_co), tuple(max_co), vname)  # type: ignore[arg-type]
        cam_data.type = "ORTHO" if framing["ortho"] else "PERSP"
        cam_data.lens_unit = "FOV"
        cam_data.angle = math.radians(framing["fov_deg"])
        cam_data.ortho_scale = framing["ortho_scale"]
        cam_data.clip_start = 0.05
        cam_data.clip_end = max(500.0, framing["distance"] * 6.0)

        cam_obj.location = Vector(framing["location"])
        direction = Vector(framing["target"]) - cam_obj.location
        cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

        out_png = out_dir / f"{glb_path.stem}-{vname}.png"
        scene.render.filepath = str(out_png)
        bpy.ops.render.render(write_still=True)
        view_paths.append(out_png)
        rendered_views.append({"view": vname, "path": str(out_png), "framing": framing})

        if ref_path and ref_path.is_file() and vname == views[0]:
            cmp_path = out_dir / f"{glb_path.stem}-compare-{vname}.png"
            cmp_res = compose_comparison_sheet(out_png, ref_path, cmp_path)
            if cmp_res.get("ok"):
                comparison_sheets.append(str(cmp_path))

    contact_path = out_dir / f"{glb_path.stem}-contact.png"
    contact_res = compose_contact_sheet(view_paths, contact_path)
    if not contact_res.get("ok") and contact_res.get("reason") == "pillow_unavailable":
        py_venv = Path(__file__).resolve().parents[2] / "packages" / "cortex" / ".venv" / "bin" / "python"
        py_bin = str(py_venv) if py_venv.is_file() else "python3"
        import subprocess

        helper_code = (
            "import json, sys; from pathlib import Path; "
            f"sys.path.insert(0, {str(Path(__file__).resolve().parent)!r}); "
            "import blender_visual_check as bvc; "
            "cfg = json.loads(sys.argv[1]); "
            "cmp_out = []; "
            "\nif cfg.get('ref') and cfg.get('first_view'):\n"
            "  r = bvc.compose_comparison_sheet(Path(cfg['first_view']), Path(cfg['ref']), Path(cfg['cmp_out']));\n"
            "  if r.get('ok'): cmp_out.append(cfg['cmp_out']);\n"
            "c = bvc.compose_contact_sheet([Path(p) for p in cfg['views']], Path(cfg['contact']));\n"
            "print(json.dumps({'cmp': cmp_out, 'contact': c}))"
        )
        cfg = {
            "views": [str(p) for p in view_paths],
            "contact": str(contact_path),
            "ref": str(ref_path) if (ref_path and ref_path.is_file()) else "",
            "first_view": str(view_paths[0]) if view_paths else "",
            "cmp_out": str(out_dir / f"{glb_path.stem}-compare-{views[0]}.png") if views else "",
        }
        try:
            sub = subprocess.run([py_bin, "-c", helper_code, json.dumps(cfg)], capture_output=True, text=True, timeout=30, check=False)
            if sub.returncode == 0 and sub.stdout.strip():
                parsed = json.loads(sub.stdout.strip().splitlines()[-1])
                if parsed.get("contact", {}).get("ok"):
                    contact_res = parsed["contact"]
                for cp in parsed.get("cmp") or []:
                    if cp not in comparison_sheets:
                        comparison_sheets.append(cp)
        except Exception:
            pass
    contact_str = str(contact_path) if contact_res.get("ok") else ""

    stats = {
        "objects": all_objs,
        "mesh_count": len(mesh_objs),
        "triangles": total_triangles,
        "bbox_min": [round(x, 4) for x in min_co],
        "bbox_max": [round(x, 4) for x in max_co],
        "dimensions": [round(max_co[i] - min_co[i], 4) for i in range(3)],
        "unapplied_scales": unapplied_scales,
    }
    return build_visual_report(
        glb_path=glb_path,
        out_dir=out_dir,
        rendered_views=rendered_views,
        stats=stats,
        comparison_sheets=comparison_sheets,
        contact_sheet=contact_str,
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_check_args(argv)
    glb_path = Path(args.glb)
    out_dir = Path(args.out_dir)
    width, height = _parse_resolution(args.res)
    views = _parse_views_list(args.views)

    if args.dry_run or bpy is None:
        sample_framing = [
            compute_camera_framing((-1.0, -1.0, 0.0), (1.0, 1.0, 2.0), v)
            for v in views
        ]
        plan = {
            "ok": True,
            "dry_run": True,
            "bpy_available": bpy is not None,
            "glb_path": str(glb_path),
            "out_dir": str(out_dir),
            "ref_path": args.ref or "",
            "resolution": [width, height],
            "samples": int(args.samples),
            "engine": args.engine,
            "views": sample_framing,
            "blender_cmd": (
                f"blender --background -P tools/studio_content_engine/blender_visual_check.py -- "
                f"--glb {glb_path} --out-dir {out_dir} --views {','.join(views)}"
            ),
        }
        print(json.dumps(plan, indent=2, ensure_ascii=False))
        return 0 if args.dry_run else 2

    report = _render_in_blender(args)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
