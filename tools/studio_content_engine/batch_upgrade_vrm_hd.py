"""batch_upgrade_vrm_hd.py — Backup + upgrade non destructif `*_hd.vrm` de tous les avatars Studio.

Sauvegarde d'abord l'intégralité des originaux dans `assets/avatars/_backup_pre_hd_20261225/`
(sous-dossier non scanné par `avatar_studio_manager.py`, donc zéro doublon UI),
puis génère `<nom>_hd.vrm` via `blender_vrm_worker.py` (`mode="upgrade_anatomy"`)
en préservant intégralement chaque fichier source.

Usage :
  python3 batch_upgrade_vrm_hd.py --dry-run
  python3 batch_upgrade_vrm_hd.py --apply --workers 3
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CURRENT_DIR = Path(__file__).resolve().parent
AVATARS_DIR = CURRENT_DIR / "assets" / "avatars"
DEFAULT_BACKUP_DIR = AVATARS_DIR / "_backup_pre_hd_20261225"
DEFAULT_REPORT_PATH = CURRENT_DIR / "output" / "batch_upgrade_hd_report.json"
WORKER_SCRIPT = CURRENT_DIR / "blender_vrm_worker.py"

MALE_HINTS: tuple[str, ...] = (
    "masc",
    "male",
    "kael",
    "dante",
    "orion",
    "malakor",
    "titan",
    "saiyan",
    "kuro",
    "oni",
    "sol_",
    "void_",
    "archon",
    "reaper",
    "zero_",
    "aegis",
    "bot",
    "droid",
)


def infer_is_male(stem: str) -> bool:
    """Heuristique simple sur le nom d'avatar (utile si `--pelvic-chain` est activé)."""
    low = (stem or "").strip().lower()
    if "female" in low or "femneutre" in low:
        return False
    return any(tok in low for tok in MALE_HINTS)


def discover_source_vrms(avatars_dir: Path = AVATARS_DIR) -> list[Path]:
    """Liste les `.vrm` sources de premier niveau en excluant tout `*_hd.vrm`."""
    if not avatars_dir.is_dir():
        return []
    out: list[Path] = []
    for p in sorted(avatars_dir.glob("*.vrm")):
        if not p.is_file():
            continue
        if p.stem.lower().endswith("_hd"):
            continue
        out.append(p)
    return out


def backup_originals(sources: list[Path], backup_dir: Path = DEFAULT_BACKUP_DIR) -> dict[str, Any]:
    """Sauvegarde idempotente de tous les originaux avec manifeste JSON."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    skipped = 0
    total_bytes = 0
    files_manifest: list[dict[str, Any]] = []

    for src in sources:
        dest = backup_dir / src.name
        src_size = src.stat().st_size
        if dest.is_file() and dest.stat().st_size == src_size:
            skipped += 1
        else:
            shutil.copy2(src, dest)
            copied += 1
        total_bytes += src_size
        files_manifest.append({"filename": src.name, "size_bytes": src_size})

    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "backup_dir": str(backup_dir),
        "count": len(sources),
        "copied": copied,
        "skipped_already_backed_up": skipped,
        "total_bytes": total_bytes,
        "files": files_manifest,
    }
    manifest_path = backup_dir / "backup_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def _find_blender() -> str:
    found = shutil.which("blender")
    if found:
        return found
    for cand in ("/usr/bin/blender", "/usr/local/bin/blender"):
        if Path(cand).is_file():
            return cand
    raise FileNotFoundError("Binaire Blender introuvable")


def _is_valid_glb_vrm(path: Path) -> bool:
    if not path.is_file():
        return False
    if path.stat().st_size <= 1024:
        return False
    with path.open("rb") as fh:
        return fh.read(4) == b"glTF"


def _upgrade_one(
    blender_bin: str,
    src: Path,
    out_vrm: Path,
    *,
    is_male: bool,
    add_pelvic_chain: bool,
    add_breast_if_missing: bool,
    timeout_s: int,
) -> dict[str, Any]:
    t0 = time.time()
    tmp_out = out_vrm.with_suffix(".vrm.tmp")
    if tmp_out.exists():
        tmp_out.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"lbg_hd_{src.stem[:20]}_") as td:
        td_path = Path(td)
        job_json = td_path / "job.json"
        res_json = td_path / "result.json"
        job = {
            "mode": "upgrade_anatomy",
            "source_path": str(src),
            "name": out_vrm.stem,
            "author": "LBG Studios",
            "is_male": is_male,
            "add_pelvic_chain": add_pelvic_chain,
            "add_breast_if_missing": add_breast_if_missing,
            "out_vrm": str(tmp_out),
            "out_glb": None,
            "result_json": str(res_json),
        }
        job_json.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        try:
            proc = subprocess.run(
                [blender_bin, "--background", "--python", str(WORKER_SCRIPT), "--", str(job_json)],
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
        except subprocess.TimeoutExpired:
            tmp_out.unlink(missing_ok=True)
            return {
                "source": src.name,
                "output": out_vrm.name,
                "status": "failed",
                "duration_s": round(time.time() - t0, 2),
                "error": f"timeout>{timeout_s}s",
            }

        if not res_json.is_file():
            tmp_out.unlink(missing_ok=True)
            return {
                "source": src.name,
                "output": out_vrm.name,
                "status": "failed",
                "duration_s": round(time.time() - t0, 2),
                "error": f"no_result_json rc={proc.returncode} stderr={proc.stderr[-300:]}",
            }

        data = json.loads(res_json.read_text(encoding="utf-8"))
        if not data.get("ok") or not _is_valid_glb_vrm(tmp_out):
            tmp_out.unlink(missing_ok=True)
            return {
                "source": src.name,
                "output": out_vrm.name,
                "status": "failed",
                "duration_s": round(time.time() - t0, 2),
                "error": str(data.get("error") or "fichier VRM produit invalide"),
            }

        tmp_out.replace(out_vrm)
        return {
            "source": src.name,
            "output": out_vrm.name,
            "status": "ok",
            "duration_s": round(time.time() - t0, 2),
            "is_male": is_male,
            "bones": data.get("bones", 0),
            "added_secondary_bones": data.get("added_secondary_bones", []),
            "shapekeys_count": data.get("shapekeys_count", 0),
            "triangles": data.get("triangles", 0),
            "size_bytes": out_vrm.stat().st_size,
        }


def run_batch_upgrade(
    *,
    avatars_dir: Path = AVATARS_DIR,
    backup_dir: Path = DEFAULT_BACKUP_DIR,
    report_path: Path = DEFAULT_REPORT_PATH,
    apply: bool = False,
    workers: int = 3,
    force: bool = False,
    add_pelvic_chain: bool = False,
    add_breast_if_missing: bool = True,
    limit: int = 0,
    timeout_s: int = 180,
) -> dict[str, Any]:
    """Exécute ou simule le batch d'upgrade `*_hd.vrm` avec backup préalable obligatoire."""
    t_start = time.time()
    sources = discover_source_vrms(avatars_dir)
    if limit > 0:
        sources = sources[:limit]

    if not apply:
        plan = [
            {
                "source": s.name,
                "output": f"{s.stem}_hd.vrm",
                "is_male": infer_is_male(s.stem),
                "exists": (avatars_dir / f"{s.stem}_hd.vrm").is_file(),
            }
            for s in sources
        ]
        return {
            "ok": True,
            "apply": False,
            "total": len(sources),
            "avatars_dir": str(avatars_dir),
            "backup_dir": str(backup_dir),
            "plan": plan,
        }

    backup_info = backup_originals(sources, backup_dir)
    blender_bin = _find_blender()

    results: list[dict[str, Any]] = []
    todo: list[tuple[Path, Path]] = []
    for src in sources:
        out_vrm = avatars_dir / f"{src.stem}_hd.vrm"
        if out_vrm.is_file() and not force and _is_valid_glb_vrm(out_vrm):
            results.append({
                "source": src.name,
                "output": out_vrm.name,
                "status": "skipped",
                "duration_s": 0.0,
                "size_bytes": out_vrm.stat().st_size,
            })
        else:
            todo.append((src, out_vrm))

    if todo:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futs = {
                pool.submit(
                    _upgrade_one,
                    blender_bin,
                    src,
                    out_vrm,
                    is_male=infer_is_male(src.stem),
                    add_pelvic_chain=add_pelvic_chain,
                    add_breast_if_missing=add_breast_if_missing,
                    timeout_s=timeout_s,
                ): src
                for src, out_vrm in todo
            }
            for fut in as_completed(futs):
                rec = fut.result()
                results.append(rec)
                print(
                    f"[batch_hd] {rec['status'].upper():7s} {rec['source']} -> {rec['output']} "
                    f"({rec['duration_s']}s) {rec.get('added_secondary_bones') or rec.get('error', '')}",
                    flush=True,
                )

    results.sort(key=lambda r: r["source"].lower())
    ok_count = sum(1 for r in results if r["status"] == "ok")
    skip_count = sum(1 for r in results if r["status"] == "skipped")
    fail_count = sum(1 for r in results if r["status"] == "failed")

    report = {
        "ok": fail_count == 0,
        "apply": True,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "duration_s": round(time.time() - t_start, 2),
        "total": len(sources),
        "ok_count": ok_count,
        "skipped_count": skip_count,
        "failed_count": fail_count,
        "backup": {
            "backup_dir": backup_info["backup_dir"],
            "count": backup_info["count"],
            "total_bytes": backup_info["total_bytes"],
        },
        "results": results,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch upgrade non destructif *_hd.vrm des avatars Studio")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Affiche le plan sans rien modifier (défaut)")
    mode.add_argument("--apply", action="store_true", help="Sauvegarde les originaux puis génère les *_hd.vrm")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--pelvic-chain", action="store_true")
    parser.add_argument("--no-breast", action="store_true")
    parser.add_argument("--avatars-dir", type=Path, default=AVATARS_DIR)
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    parser.add_argument("--report-path", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()

    res = run_batch_upgrade(
        avatars_dir=args.avatars_dir,
        backup_dir=args.backup_dir,
        report_path=args.report_path,
        apply=bool(args.apply),
        workers=args.workers,
        force=bool(args.force),
        add_pelvic_chain=bool(args.pelvic_chain),
        add_breast_if_missing=not bool(args.no_breast),
        limit=args.limit,
        timeout_s=args.timeout,
    )
    print(
        json.dumps(
            {
                k: v
                for k, v in res.items()
                if k not in ("plan", "results")
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    if not res["apply"]:
        print(f"Dry-run: {res['total']} modèles sources trouvés.")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
