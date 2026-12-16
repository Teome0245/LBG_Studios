#!/usr/bin/env python3
"""Optimiseur batch sécurisé `gltfpack` pour les modèles statiques de `packages/prime-client`.

Garde-fous :
- Cible uniquement `assets/models/*.glb` par défaut (ne touche PAS `assets/animations/*.glb`).
- Préserve les nœuds nommés et extras (`-kn -ke`).
- Si `--verify-godot` est actif, vérifie via `GLTFDocument` headless avant remplacement.
- N'écrase jamais l'original si la taille optimisée n'est pas strictement inférieure.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PRIME_CLIENT_DIR = REPO_ROOT / "packages" / "prime-client"
DEFAULT_MODELS_DIR = PRIME_CLIENT_DIR / "assets" / "models"


def _find_gltfpack() -> str | None:
    local_bin = Path.home() / ".local" / "bin" / "gltfpack"
    if local_bin.is_file():
        return str(local_bin)
    return shutil.which("gltfpack")


def _find_godot_bin() -> str | None:
    candidates = [
        REPO_ROOT / "packages" / "prime-hub" / "tools" / "Godot_v4.6.3-stable_linux.x86_64",
        Path.home() / ".local" / "bin" / "godot",
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return shutil.which("godot")


def verify_glb_with_godot(godot_bin: str, glb_path: Path) -> tuple[bool, str]:
    """Vérifie qu'un `.glb` s'ouvre sans erreur dans Godot `GLTFDocument`."""
    with tempfile.NamedTemporaryFile("w", suffix=".gd", delete=False, encoding="utf-8") as tf:
        tf.write(
            "extends SceneTree\n"
            "func _init() -> void:\n"
            "\tvar doc := GLTFDocument.new()\n"
            "\tvar st := GLTFState.new()\n"
            f'\tvar err: Error = doc.append_from_file("{glb_path.as_posix()}", st)\n'
            '\tprint("GLTF_VERIFY:", err)\n'
            "\tquit(0 if err == OK else 1)\n"
        )
        script_path = Path(tf.name)
    try:
        proc = subprocess.run(
            [godot_bin, "--headless", "--path", str(PRIME_CLIENT_DIR), "--script", str(script_path)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        ok = proc.returncode == 0 and "GLTF_VERIFY:0" in proc.stdout
        return ok, (proc.stdout + proc.stderr).strip()[:400]
    finally:
        script_path.unlink(missing_ok=True)


def optimize_models(
    models_dir: Path = DEFAULT_MODELS_DIR,
    *,
    apply: bool = False,
    verify_godot: bool = False,
) -> dict[str, Any]:
    gltfpack = _find_gltfpack()
    if not gltfpack:
        return {"ok": False, "error": "gltfpack introuvable dans ~/.local/bin ou PATH"}

    godot_bin = _find_godot_bin() if verify_godot else None
    if verify_godot and not godot_bin:
        return {"ok": False, "error": "godot introuvable pour --verify-godot"}

    files = sorted(models_dir.glob("*.glb"))
    results: list[dict[str, Any]] = []
    total_before = 0
    total_after = 0

    with tempfile.TemporaryDirectory(prefix="prime_glb_opt_") as tmp_dir:
        tmp_root = Path(tmp_dir)
        for src in files:
            before = src.stat().st_size
            total_before += before
            dst = tmp_root / src.name
            proc = subprocess.run(
                [gltfpack, "-i", str(src), "-o", str(dst), "-noq", "-kn", "-ke"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode != 0 or not dst.is_file():
                total_after += before
                results.append(
                    {
                        "file": src.name,
                        "status": "error",
                        "before_bytes": before,
                        "after_bytes": before,
                        "detail": (proc.stderr or proc.stdout).strip()[:200],
                    }
                )
                continue

            after = dst.stat().st_size
            if verify_godot and godot_bin:
                v_ok, v_msg = verify_glb_with_godot(godot_bin, dst)
                if not v_ok:
                    total_after += before
                    results.append(
                        {
                            "file": src.name,
                            "status": "rollback_verify_failed",
                            "before_bytes": before,
                            "after_bytes": before,
                            "detail": v_msg,
                        }
                    )
                    continue

            if after >= before:
                total_after += before
                results.append(
                    {
                        "file": src.name,
                        "status": "skipped_no_gain",
                        "before_bytes": before,
                        "after_bytes": before,
                        "candidate_bytes": after,
                    }
                )
                continue

            if apply:
                shutil.copy2(dst, src)
            total_after += after
            saved_pct = round((1.0 - (after / before)) * 100.0, 2) if before else 0.0
            results.append(
                {
                    "file": src.name,
                    "status": "applied" if apply else "dry_run_gain",
                    "before_bytes": before,
                    "after_bytes": after,
                    "saved_pct": saved_pct,
                }
            )

    total_saved_pct = round((1.0 - (total_after / total_before)) * 100.0, 2) if total_before else 0.0
    return {
        "ok": True,
        "apply": apply,
        "verify_godot": verify_godot,
        "files_count": len(files),
        "total_before_bytes": total_before,
        "total_after_bytes": total_after,
        "total_saved_pct": total_saved_pct,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Optimise les modèles .glb statiques de Prime Client via gltfpack.")
    p.add_argument("--models-dir", default=str(DEFAULT_MODELS_DIR))
    p.add_argument("--apply", action="store_true", help="Écrase les .glb optimisés si gain strict et vérif OK")
    p.add_argument("--verify-godot", action="store_true", help="Vérifie chaque .glb via Godot GLTFDocument avant écriture")
    args = p.parse_args(argv)
    res = optimize_models(Path(args.models_dir), apply=args.apply, verify_godot=args.verify_godot)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
