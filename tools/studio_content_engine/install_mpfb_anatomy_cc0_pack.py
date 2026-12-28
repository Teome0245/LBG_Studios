"""install_mpfb_anatomy_cc0_pack.py — Installe le pack officiel MakeHuman 100 % CC0.

Télécharge uniquement les 5 proxies anatomiques et 6 peaux anatomiques CC0 audités
depuis files.makehumancommunity.org dans le dossier user_data MPFB2 de Blender 5.2,
normalise les chemins internes `.proxy` (`obj_file`) et `.mhmat` (`diffuseTexture`),
et écrit le manifeste `packs/lbg_anatomy_cc0.json`.

Garde-fou licence : tout asset dont la licence n'est pas exactement `CC0` est refusé
(exclusion stricte des anciens proxies AGPL 85, 86, 98, 982, 1026).

Usage :
  python3 install_mpfb_anatomy_cc0_pack.py --dry-run
  python3 install_mpfb_anatomy_cc0_pack.py --apply
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ASSETS_JSON_URL = "https://files.makehumancommunity.org/sites/default/files/assets.json"
DEFAULT_MPFB_USER_DATA = Path("/home/lbg/.config/blender/5.2/extensions/.user/blender_org/mpfb/data")

# Catalogue curaté 100 % CC0 (audité le 2026-12-25 dans assets.json)
ASSETS_CC0_CATALOG: tuple[dict[str, str], ...] = (
    # 5 proxies anatomiques CC0
    {
        "asset_id": "735",
        "kind": "proxy",
        "slug": "adult_male_genitalia",
        "title": "Adult Male Genitalia",
        "expected_license": "CC0",
    },
    {
        "asset_id": "880",
        "kind": "proxy",
        "slug": "adult_female_genitalia_remapped",
        "title": "Adult female genitalia remapped",
        "expected_license": "CC0",
    },
    {
        "asset_id": "3396",
        "kind": "proxy",
        "slug": "female_generic_with_simplified_genitals_fixed",
        "title": "Female generic with simplified genitals (fixed)",
        "expected_license": "CC0",
    },
    {
        "asset_id": "318",
        "kind": "proxy",
        "slug": "female_muscular_simplified_genitals",
        "title": "Female muscular with simplified genitals",
        "expected_license": "CC0",
    },
    {
        "asset_id": "1376",
        "kind": "proxy",
        "slug": "simple_penis",
        "title": "Simple penis",
        "expected_license": "CC0",
    },
    # 6 peaux anatomiques CC0
    {
        "asset_id": "87",
        "kind": "skin",
        "slug": "young_caucasian_female_with_genitals",
        "title": "Young Caucasian Female with Genitals",
        "expected_license": "CC0",
    },
    {
        "asset_id": "89",
        "kind": "skin",
        "slug": "young_caucasian_male_with_genitals",
        "title": "Young Caucasian Male with Genitals",
        "expected_license": "CC0",
    },
    {
        "asset_id": "91",
        "kind": "skin",
        "slug": "young_asian_female_with_genitals",
        "title": "Young Asian Female with Genitals",
        "expected_license": "CC0",
    },
    {
        "asset_id": "92",
        "kind": "skin",
        "slug": "young_asian_male_with_genitals",
        "title": "Young Asian Male with Genitals",
        "expected_license": "CC0",
    },
    {
        "asset_id": "93",
        "kind": "skin",
        "slug": "young_african_female_with_genitals",
        "title": "Young African Female with Genitals",
        "expected_license": "CC0",
    },
    {
        "asset_id": "94",
        "kind": "skin",
        "slug": "young_african_male_with_genitals",
        "title": "Young African Male with Genitals",
        "expected_license": "CC0",
    },
)

FORBIDDEN_AGPL_IDS = frozenset({"85", "86", "98", "982", "1026"})
_USER_AGENT = "LBG-Studios-MPFB-CC0/1.0"


def assert_cc0_license(asset_id: str, meta: dict[str, Any]) -> None:
    """Vérifie strictement que l'asset est sous licence CC0 et hors liste AGPL exclue."""
    if str(asset_id) in FORBIDDEN_AGPL_IDS:
        raise ValueError(f"Asset {asset_id} interdit (liste AGPL exclue)")
    lic = str(meta.get("license") or "").strip().upper()
    if lic != "CC0":
        raise ValueError(f"Asset {asset_id} ({meta.get('title')}) refusé : licence={lic!r} != 'CC0'")


def normalize_proxy_text(content: str, local_obj_filename: str, display_name: str | None = None) -> str:
    """Réécrit la référence `obj_file` d'un `.proxy` pour pointer vers le `.obj` local."""
    lines = content.splitlines()
    found_obj = False
    found_name = False
    out: list[str] = []
    for line in lines:
        if re.match(r"^\s*obj_file\s+", line):
            out.append(f"obj_file {local_obj_filename}")
            found_obj = True
        elif display_name and re.match(r"^\s*name\s+", line):
            out.append(f"name {display_name}")
            found_name = True
        else:
            out.append(line)
    if not found_obj:
        out.append(f"obj_file {local_obj_filename}")
    if display_name and not found_name:
        out.insert(0, f"name {display_name}")
    return "\n".join(out) + "\n"


def normalize_mhmat_text(content: str, local_diffuse_filename: str, display_name: str | None = None) -> str:
    """Réécrit la référence `diffuseTexture` d'un `.mhmat` pour pointer vers le `.png` local."""
    lines = content.splitlines()
    found_diff = False
    found_name = False
    out: list[str] = []
    for line in lines:
        if re.match(r"^\s*diffuseTexture\s+", line):
            out.append(f"diffuseTexture {local_diffuse_filename}")
            found_diff = True
        elif display_name and re.match(r"^\s*name\s+", line):
            out.append(f"name {display_name}")
            found_name = True
        else:
            out.append(line)
    if not found_diff:
        out.append(f"diffuseTexture {local_diffuse_filename}")
    if display_name and not found_name:
        out.insert(0, f"name {display_name}")
    return "\n".join(out) + "\n"


def _download_bytes(url: str, timeout: int = 30) -> bytes:
    """Télécharge une ressource en privilégiant HTTPS avec repli HTTP sur files.makehumancommunity.org."""
    candidates: list[str] = []
    if url.startswith("http://"):
        candidates.append("https://" + url[len("http://") :])
        candidates.append(url)
    else:
        candidates.append(url)

    last_err: Exception | None = None
    for cand in candidates:
        try:
            req = urllib.request.Request(cand, headers={"User-Agent": _USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
                if not data:
                    raise RuntimeError(f"Réponse vide depuis {cand}")
                return data
        except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
            last_err = exc
    raise RuntimeError(f"Échec téléchargement {url} : {last_err}")


def fetch_assets_catalog(url: str = ASSETS_JSON_URL, timeout: int = 30) -> dict[str, Any]:
    raw = _download_bytes(url, timeout=timeout)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    if not isinstance(data, dict):
        raise ValueError("Format assets.json inattendu")
    return data


def _target_filename(entry_slug: str, role: str, url: str) -> str:
    ext = Path(url.split("?", 1)[0]).suffix.lower()
    if role == "file":
        return f"{entry_slug}{ext or '.proxy'}"
    if role == "obj_file":
        return f"{entry_slug}{ext or '.obj'}"
    if role == "mhmat":
        return f"{entry_slug}{ext or '.mhmat'}"
    if role == "diffuse":
        return f"{entry_slug}_diffuse{ext or '.png'}"
    if role == "thumb":
        return f"{entry_slug}{ext or '.thumb'}"
    return f"{entry_slug}_{role}{ext}"


def install_cc0_pack(
    user_data_dir: Path = DEFAULT_MPFB_USER_DATA,
    *,
    apply: bool = False,
    catalog_data: dict[str, Any] | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Installe (ou simule en dry-run) les 11 assets CC0 dans le dossier user_data MPFB2."""
    if catalog_data is None:
        catalog_data = fetch_assets_catalog(timeout=timeout)

    installed: list[dict[str, Any]] = []
    manifest_assets: dict[str, list[str]] = {}
    errors: list[dict[str, str]] = []

    for item in ASSETS_CC0_CATALOG:
        aid = item["asset_id"]
        kind = item["kind"]
        slug = item["slug"]
        subdir = "proxymeshes" if kind == "proxy" else "skins"
        meta = catalog_data.get(aid)
        if not isinstance(meta, dict):
            errors.append({"asset_id": aid, "slug": slug, "error": "Introuvable dans assets.json"})
            continue

        assert_cc0_license(aid, meta)

        files_map = meta.get("files") or {}
        required_roles = ("file", "obj_file") if kind == "proxy" else ("mhmat", "diffuse")
        optional_roles = ("thumb",)
        chosen_roles = [r for r in (*required_roles, *optional_roles) if r in files_map]
        missing_roles = [r for r in required_roles if r not in files_map]
        if missing_roles:
            errors.append({"asset_id": aid, "slug": slug, "error": f"Rôles manquants: {missing_roles}"})
            continue

        dest_dir = user_data_dir / subdir / slug
        record: dict[str, Any] = {
            "asset_id": aid,
            "kind": kind,
            "slug": slug,
            "title": str(meta.get("title") or item["title"]),
            "license": "CC0",
            "dest_dir": str(dest_dir),
            "files": [],
        }

        if not apply:
            record["files"] = [_target_filename(slug, r, str(files_map[r])) for r in chosen_roles]
            installed.append(record)
            continue

        dest_dir.mkdir(parents=True, exist_ok=True)
        local_paths: dict[str, Path] = {}
        try:
            for role in chosen_roles:
                url = str(files_map[role])
                fname = _target_filename(slug, role, url)
                fpath = dest_dir / fname
                blob = _download_bytes(url, timeout=timeout)
                fpath.write_bytes(blob)
                local_paths[role] = fpath
                record["files"].append(fname)

            display_title = str(meta.get("title") or item["title"])
            if kind == "proxy":
                proxy_path = local_paths["file"]
                obj_name = local_paths["obj_file"].name
                norm = normalize_proxy_text(
                    proxy_path.read_text(encoding="utf-8", errors="replace"),
                    obj_name,
                    display_name=display_title,
                )
                proxy_path.write_text(norm, encoding="utf-8")
            else:
                mhmat_path = local_paths["mhmat"]
                diff_name = local_paths["diffuse"].name
                norm = normalize_mhmat_text(
                    mhmat_path.read_text(encoding="utf-8", errors="replace"),
                    diff_name,
                    display_name=display_title,
                )
                mhmat_path.write_text(norm, encoding="utf-8")

            manifest_assets[f"{subdir}/{slug}"] = sorted(record["files"])
            installed.append(record)
        except Exception as exc:
            errors.append({"asset_id": aid, "slug": slug, "error": str(exc)})

    manifest_path = user_data_dir / "packs" / "lbg_anatomy_cc0.json"
    if apply and manifest_assets:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_payload = {
            "name": "lbg_anatomy_cc0",
            "license": "CC0",
            "source": ASSETS_JSON_URL,
            "assets": manifest_assets,
        }
        manifest_path.write_text(json.dumps(manifest_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "ok": len(errors) == 0,
        "apply": apply,
        "user_data_dir": str(user_data_dir),
        "manifest_path": str(manifest_path) if apply else None,
        "installed_count": len(installed),
        "proxies_count": sum(1 for x in installed if x["kind"] == "proxy"),
        "skins_count": sum(1 for x in installed if x["kind"] == "skin"),
        "installed": installed,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Installe le pack anatomique MakeHuman 100 % CC0 dans MPFB2")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Simule l'installation sans écrire (défaut)")
    mode.add_argument("--apply", action="store_true", help="Télécharge et installe réellement les assets CC0")
    parser.add_argument("--user-data-dir", type=Path, default=DEFAULT_MPFB_USER_DATA)
    parser.add_argument("--timeout", type=int, default=30)
    args = parser.parse_args()

    res = install_cc0_pack(
        user_data_dir=args.user_data_dir,
        apply=bool(args.apply),
        timeout=args.timeout,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
