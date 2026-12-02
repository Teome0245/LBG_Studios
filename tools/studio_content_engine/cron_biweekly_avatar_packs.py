#!/usr/bin/env python3
"""cron_biweekly_avatar_packs.py — Usine Bi-Hebdomadaire de Packs Avatars 3D CC0 (2 packs / semaine).

Déclenché automatiquement 2 fois par semaine (Mardi & Vendredi 10h15 via `lbg-avatar-packs-biweekly.timer`) :
1. Choisit le prochain pack numéroté (Pack #2, #3, #4...) avec un thème unique (8 thèmes variés en rotation).
2. Génère 4 avatars 3D CC0 dans Blender 5.2 (.vrm + _godot.glb + miniatures Cycles + bannière Gumroad 1280x720
   + cover itch.io 630x500 + bundle global ZIP + guide copier-coller + clip promo vertical 15s 30 FPS).
3. Pousse automatiquement le bundle ZIP sur itch.io via le CLI officiel `butler` (chaque pack dans son canal
   `pack-XX` sur le projet catalogue `sdesharches/cyber-fantasy-avatar-pack-1`).
4. Met à jour `PROCHAINS_POSTS_GUMROAD.md` (accessible sur `A:`) pour publication en 60 s sur Gumroad
   (l'API officielle Gumroad étant en lecture seule pour la création de produits).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

import pack_launch_builder as plb  # noqa: E402

logger = logging.getLogger("cron_biweekly_packs")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

STATE_FILE = plb.LAUNCH_ROOT / "_biweekly_state.json"
GUMROAD_QUEUE_MD = plb.LAUNCH_ROOT / "PROCHAINS_POSTS_GUMROAD.md"
PROMO_QUEUE_FILE = plb.LAUNCH_ROOT / "_promo_publish_queue.json"

DEFAULT_ITCH_PROJECT = os.environ.get("LBG_ITCH_PROJECT_SLUG", "sdesharches/cyber-fantasy-avatar-pack-1")
DEFAULT_ITCH_PUBLIC_URL = os.environ.get("LBG_ITCH_PUBLIC_URL", "https://sdesharches.itch.io/cyber-fantasy-avatar-pack-1")
DEFAULT_GUMROAD_PUBLIC_URL = os.environ.get("LBG_GUMROAD_PUBLIC_URL", "https://teome.gumroad.com/l/cyber-fantasy-avatar-pack-1")


def enqueue_promo_video(pack_slug: str, title: str, mp4_path: Path) -> None:
    """Enfile le clip promo 15s pour la prochaine diffusion programmée YouTube Shorts + TikTok."""
    if not mp4_path.is_file():
        return
    queue: list[dict[str, Any]] = []
    if PROMO_QUEUE_FILE.is_file():
        try:
            loaded = json.loads(PROMO_QUEUE_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                queue = loaded
        except Exception:
            pass

    if any(it.get("pack_slug") == pack_slug for it in queue):
        return

    yt_title = f"{title} — 4 Avatars 3D .VRM + Godot 4 (CC0)"
    yt_desc = (
        f"🚀 {title} — 4 Avatars 3D Riggés gratuits / prix libre (.VRM + Godot 4 .GLB, Licence 100% CC0) !\n"
        "• Squelette humanoïde complet + SpringBones\n"
        "• 15 expressions faciales & lip-sync natifs\n"
        "• Prêt pour VSeeFace, Warudo, VRChat/UniVRM, Godot 4 & Unity\n\n"
        f"📥 Télécharger sur itch.io : {DEFAULT_ITCH_PUBLIC_URL}\n"
        f"📥 Télécharger sur Gumroad : {DEFAULT_GUMROAD_PUBLIC_URL}\n\n"
        "#Shorts #vrm #vtuber #godot #gamedev #3davatar #cc0 #lbgstudios"
    )
    tt_caption = (
        f"4 Avatars 3D {title} (.VRM + Godot 4 .GLB) en licence CC0 ! 🚀 "
        f"Lien du pack en bio ({DEFAULT_ITCH_PUBLIC_URL}) "
        "#fyp #vrm #vtuber #godot #gamedev #3davatar #cc0 #blender3d #lbgstudios"
    )
    queue.append({
        "pack_slug": pack_slug,
        "title": yt_title,
        "mp4_path": str(mp4_path.resolve()),
        "youtube_description": yt_desc,
        "youtube_tags": ["shorts", "vrm", "vtuber", "godot", "godot 4", "3d avatar", "gamedev", "cc0", "blender", "lbg studios"],
        "tiktok_caption": tt_caption,
        "status": "pending",
        "queued_at": dt.datetime.now().isoformat(timespec="seconds"),
    })
    PROMO_QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    PROMO_QUEUE_FILE.write_text(json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Clip promo enfilé pour la prochaine diffusion YouTube + TikTok : %s", mp4_path.name)

# 8 packs thématiques complets et distincts (100 % sur bases VRoid CC0 vérifiées)
BIWEEKLY_ROTATION: list[dict[str, Any]] = [
    {
        "slug_base": "DarkSciFi",
        "theme": "dark_scifi",
        "title": "DARK SCI-FI MERCENARY PACK",
        "avatars": plb.PACK_THEME_PRESETS["dark_scifi"]["avatars"],
    },
    {
        "slug_base": "RoyalFantasy",
        "theme": "royal_fantasy",
        "title": "ROYAL FANTASY HEROES PACK",
        "avatars": plb.PACK_THEME_PRESETS["royal_fantasy"]["avatars"],
    },
    {
        "slug_base": "NeonSamurai",
        "theme": "dark_scifi",
        "title": "NEON SAMURAI SQUAD PACK",
        "avatars": [
            {"base_model": "Base_Shibu_CC0.vrm", "suffix": "Kuro_Blade", "label": "KURO BLADE", "sub": "Katana + Scarf · Red", "attachments": ["sword_back", "scarf", "visor", "pauldrons"], "primary_color": "#090D16", "accent_color": "#EF4444"},
            {"base_model": "Base_Vita_CC0.vrm", "suffix": "Sakura_Ronin", "label": "SAKURA RONIN", "sub": "Katana + Horns · Pink", "attachments": ["sword_back", "horns", "cape"], "primary_color": "#1F122B", "accent_color": "#F472B6"},
            {"base_model": "Base_DarkShibu_CC0.vrm", "suffix": "Oni_Shogun", "label": "ONI SHOGUN", "sub": "Horns + Pauldrons · Gold", "attachments": ["horns", "pauldrons", "sword_back", "cape"], "primary_color": "#111827", "accent_color": "#FACC15"},
            {"base_model": "Base_Victoria_CC0.vrm", "suffix": "Kitsune_Shinobi", "label": "KITSUNE SHINOBI", "sub": "Ears + Tail · Cyan", "attachments": ["cat_ears", "tail", "scarf", "sword_back"], "primary_color": "#0F172A", "accent_color": "#22D3EE"},
        ],
    },
    {
        "slug_base": "AstralMages",
        "theme": "royal_fantasy",
        "title": "ASTRAL MAGES ORDER PACK",
        "avatars": [
            {"base_model": "Base_Victoria_CC0.vrm", "suffix": "Celeste_Oracle", "label": "CELESTE ORACLE", "sub": "Staff + Halo · Sky", "attachments": ["staff", "halo", "cape"], "primary_color": "#0F172A", "accent_color": "#38BDF8"},
            {"base_model": "Base_Vita_CC0.vrm", "suffix": "Lumia_Chrono", "label": "LUMIA CHRONO", "sub": "Crown + Drone · Indigo", "attachments": ["crown", "drone", "staff"], "primary_color": "#1E1B4B", "accent_color": "#818CF8"},
            {"base_model": "Base_DarkShibu_CC0.vrm", "suffix": "Void_Warlock", "label": "VOID WARLOCK", "sub": "Horns + Staff · Purple", "attachments": ["horns", "staff", "cape", "pauldrons"], "primary_color": "#09090B", "accent_color": "#A855F7"},
            {"base_model": "Base_Shibu_CC0.vrm", "suffix": "Sol_Arcanist", "label": "SOL ARCANIST", "sub": "Halo + Staff · Amber", "attachments": ["halo", "staff", "scarf", "cape"], "primary_color": "#1C1917", "accent_color": "#F59E0B"},
        ],
    },
    {
        "slug_base": "CyberAngels",
        "theme": "cyber_fantasy",
        "title": "CYBER ANGELS VALKYRIE PACK",
        "avatars": [
            {"base_model": "Base_Vita_CC0.vrm", "suffix": "Aether_Wing", "label": "AETHER WING", "sub": "Wings + Halo · White", "attachments": ["wings", "halo", "crown"], "primary_color": "#1E293B", "accent_color": "#E0F2FE"},
            {"base_model": "Base_Victoria_CC0.vrm", "suffix": "Seraphina_Gold", "label": "SERAPHINA GOLD", "sub": "Wings + Staff · Gold", "attachments": ["wings", "staff", "halo"], "primary_color": "#18181B", "accent_color": "#FBBF24"},
            {"base_model": "Base_DarkShibu_CC0.vrm", "suffix": "Fallen_Valkyrie", "label": "FALLEN VALKYRIE", "sub": "Wings + Horns · Crimson", "attachments": ["wings", "horns", "sword_back"], "primary_color": "#09090B", "accent_color": "#F43F5E"},
            {"base_model": "Base_Shibu_CC0.vrm", "suffix": "Archon_Sentinel", "label": "ARCHON SENTINEL", "sub": "Wings + Visor · Teal", "attachments": ["wings", "visor", "pauldrons", "halo"], "primary_color": "#0F172A", "accent_color": "#14B8A6"},
        ],
    },
    {
        "slug_base": "MechaPilots",
        "theme": "dark_scifi",
        "title": "ORBITAL MECHA PILOTS PACK",
        "avatars": [
            {"base_model": "Base_Vita_CC0.vrm", "suffix": "Echo_01", "label": "ECHO-01 PILOT", "sub": "Jetpack + Visor · Lime", "attachments": ["backpack", "visor", "drone"], "primary_color": "#111827", "accent_color": "#84CC16"},
            {"base_model": "Base_Shibu_CC0.vrm", "suffix": "Titan_02", "label": "TITAN-02 HEAVY", "sub": "Pauldrons + Jetpack · Cyan", "attachments": ["pauldrons", "backpack", "visor", "headset"], "primary_color": "#1E293B", "accent_color": "#06B6D4"},
            {"base_model": "Base_Victoria_CC0.vrm", "suffix": "Valkyr_03", "label": "VALKYR-03 SCOUT", "sub": "Wings + Drone · Pink", "attachments": ["wings", "drone", "visor"], "primary_color": "#1F122B", "accent_color": "#EC4899"},
            {"base_model": "Base_DarkShibu_CC0.vrm", "suffix": "Reaper_04", "label": "REAPER-04 OPS", "sub": "Jetpack + Katana · Orange", "attachments": ["backpack", "sword_back", "scarf", "visor"], "primary_color": "#09090B", "accent_color": "#F97316"},
        ],
    },
    {
        "slug_base": "CrimsonDemons",
        "theme": "royal_fantasy",
        "title": "CRIMSON ABYSS LORDS PACK",
        "avatars": [
            {"base_model": "Base_DarkShibu_CC0.vrm", "suffix": "Lilith_Night", "label": "LILITH NIGHT", "sub": "Horns + Wings · Ruby", "attachments": ["horns", "wings", "tail"], "primary_color": "#09090B", "accent_color": "#E11D48"},
            {"base_model": "Base_Victoria_CC0.vrm", "suffix": "Morgana_Hex", "label": "MORGANA HEX", "sub": "Horns + Staff · Magenta", "attachments": ["horns", "staff", "cape", "tail"], "primary_color": "#1A1025", "accent_color": "#D946EF"},
            {"base_model": "Base_Shibu_CC0.vrm", "suffix": "Dante_Ember", "label": "DANTE EMBER", "sub": "Horns + Katana · Flame", "attachments": ["horns", "sword_back", "pauldrons", "cape"], "primary_color": "#18181B", "accent_color": "#FB923C"},
            {"base_model": "Base_Vita_CC0.vrm", "suffix": "Vesper_Imp", "label": "VESPER IMP", "sub": "Horns + Tail · Violet", "attachments": ["horns", "tail", "scarf", "drone"], "primary_color": "#111827", "accent_color": "#8B5CF6"},
        ],
    },
    {
        "slug_base": "EmeraldRangers",
        "theme": "cyber_fantasy",
        "title": "EMERALD CYBER RANGERS PACK",
        "avatars": [
            {"base_model": "Base_Vita_CC0.vrm", "suffix": "Sylva_Neko", "label": "SYLVA NEKO", "sub": "Cat Ears + Tail · Mint", "attachments": ["cat_ears", "tail", "cape", "visor"], "primary_color": "#064E3B", "accent_color": "#34D399"},
            {"base_model": "Base_Shibu_CC0.vrm", "suffix": "Hawk_Striker", "label": "HAWK STRIKER", "sub": "Wings + Drone · Emerald", "attachments": ["wings", "drone", "scarf"], "primary_color": "#0F172A", "accent_color": "#10B981"},
            {"base_model": "Base_Victoria_CC0.vrm", "suffix": "Flora_Druid", "label": "FLORA DRUID", "sub": "Crown + Staff · Lime", "attachments": ["crown", "staff", "cape"], "primary_color": "#14532D", "accent_color": "#A3E635"},
            {"base_model": "Base_DarkShibu_CC0.vrm", "suffix": "Venom_Scout", "label": "VENOM SCOUT", "sub": "Pauldrons + Katana · Neon", "attachments": ["pauldrons", "sword_back", "visor", "backpack"], "primary_color": "#090D16", "accent_color": "#2DD4BF"},
        ],
    },
]


def _load_state() -> dict[str, Any]:
    if STATE_FILE.is_file():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"next_pack_number": 2, "history": []}


def _save_state(state: dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def _update_gumroad_queue_md(history: list[dict[str, Any]]) -> None:
    lines = [
        "# Packs 3D CC0 Générés Automatiquement — File d'attente Gumroad & Promo",
        "",
        f"Mis à jour le : {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "> Sur **itch.io**, chaque pack est poussé automatiquement via `butler` sur votre projet catalogue.",
        "> Sur **Gumroad** (API création produit non publique), déposez simplement le ZIP + la bannière ci-dessous en 60 secondes.",
        "",
    ]
    for item in reversed(history[-12:]):
        slug = item["pack_slug"]
        win_dir = item.get("windows_path_a", "")
        itch_ok = (item.get("itch_push") or {}).get("ok")
        itch_tag = "✅ Poussé auto sur itch.io" if itch_ok else "⚠️ Push itch.io non effectué"
        lines.extend([
            f"## Pack #{item['pack_number']} — {item['title']} (`{slug}`)",
            f"- **Date** : {item['created_at']} · **itch.io** : {itch_tag}",
            f"- **Dossier `A:`** : `{win_dir}`",
            f"- **Bundle ZIP** : `{item['bundle_zip_name']}` ({item['bundle_zip_mb']} Mo)",
            f"- **Bannière Gumroad** : `{win_dir}banner_gumroad_1280x720.png`",
            f"- **Textes prêts à coller** : `{win_dir}KIT_LANCEMENT_ITCH_GUMROAD.md`",
            f"- **Clip TikTok/Shorts 15s** : `{win_dir}{Path(item['urls']['promo_mp4']).name}`" if item.get("urls", {}).get("promo_mp4") else "- **Clip promo** : non généré",
            "",
        ])
    GUMROAD_QUEUE_MD.write_text("\n".join(lines), encoding="utf-8")


def run_scheduled_pack(
    *,
    dry_run: bool = False,
    render_promo: bool = True,
    push_itch: bool = True,
    itch_project: str = DEFAULT_ITCH_PROJECT,
) -> dict[str, Any]:
    state = _load_state()
    pack_num = int(state.get("next_pack_number", 2))
    rot_idx = (pack_num - 2) % len(BIWEEKLY_ROTATION)
    spec = BIWEEKLY_ROTATION[rot_idx]

    pack_slug = f"{spec['slug_base']}_Pack{pack_num:02d}"
    itch_target = f"{itch_project}:pack-{pack_num:02d}" if push_itch and itch_project else None

    logger.info("=== Bi-Weekly Avatar Pack #%d : %s (itch=%s, promo=%s) ===", pack_num, pack_slug, itch_target, render_promo)

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "pack_number": pack_num,
            "pack_slug": pack_slug,
            "title": spec["title"],
            "itch_target": itch_target,
            "avatars": [a["suffix"] for a in spec["avatars"]],
        }

    res = plb.build_complete_shop_pack(
        pack_name=pack_slug,
        theme=spec["theme"],
        custom_avatars=spec["avatars"],
        render_promo=render_promo,
        itch_target=itch_target,
    )

    entry = {
        "pack_number": pack_num,
        "pack_slug": pack_slug,
        "title": spec["title"],
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
        "windows_path_a": res["windows_path_a"],
        "bundle_zip_name": res["bundle_zip_name"],
        "bundle_zip_mb": res["bundle_zip_mb"],
        "urls": res["urls"],
        "itch_push": res["itch_push"],
    }
    state["next_pack_number"] = pack_num + 1
    state.setdefault("history", []).append(entry)
    _save_state(state)
    _update_gumroad_queue_md(state["history"])

    promo_url = (res.get("urls") or {}).get("promo_mp4")
    if promo_url:
        mp4_file = Path(res["launch_dir"]) / Path(promo_url).name
        enqueue_promo_video(pack_slug, spec["title"], mp4_file)

    logger.info("Pack #%d terminé : %s (ZIP=%.2f Mo, itch=%s)", pack_num, pack_slug, res["bundle_zip_mb"], res.get("itch_push"))
    return res


def main() -> None:
    parser = argparse.ArgumentParser(description="Cron Bi-Hebdomadaire Packs Avatars 3D CC0 (Mardi & Vendredi)")
    parser.add_argument("--dry-run", action="store_true", help="Affiche le prochain pack planifié sans lancer Blender")
    parser.add_argument("--no-promo", action="store_true", help="Ne pas rendre le clip promo 15s")
    parser.add_argument("--no-push", action="store_true", help="Ne pas pousser sur itch.io via butler")
    parser.add_argument("--itch-project", default=DEFAULT_ITCH_PROJECT, help="Slug projet itch.io (ex: sdesharches/cyber-fantasy-avatar-pack-1)")
    args = parser.parse_args()

    out = run_scheduled_pack(
        dry_run=args.dry_run,
        render_promo=not args.no_promo,
        push_itch=not args.no_push,
        itch_project=args.itch_project,
    )
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
