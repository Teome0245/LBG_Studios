"""pack_launch_builder.py — Usine Automatique de Packs Boutique 3D (LBG Studios / Gladys).

Enchaîne en 1 seul appel :
1. Génération de 2 à 4 avatars 3D via Blender 5.2 (`blender_vrm_factory.remix_vrm_character`)
   → `.vrm`, `_godot.glb`, `thumbnail.png`, `FICHE_BOUTIQUE.md`, `LICENCE.txt`, ZIP individuels.
2. Composition des visuels boutique HD :
   - `banner_gumroad_1280x720.png` (Gumroad / YouTube / Twitter)
   - `cover_itch_630x500.png` (cover officielle itch.io)
3. Empaquetage du bundle global `{pack_slug}_ALL.zip`.
4. Rédaction de `KIT_LANCEMENT_ITCH_GUMROAD.md` (texte propre sans balises HTML pour itch.io,
   Markdown pour Gumroad, tags SEO, posts TikTok/Shorts & Reddit).
5. (Optionnel) Rendu d'un clip promo vertical 15 s (1080×1920, 30.00 FPS strict) du personnage
   vedette via `stage3d_compositor.py`.
6. (Optionnel) Push officiel vers itch.io via `butler push` si `itch_target` (ex: `sdesharches/mon-pack:assets`)
   est fourni et que `butler` est authentifié.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

import blender_vrm_factory as factory  # noqa: E402

logger = logging.getLogger("pack_launch_builder")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

LAUNCH_ROOT = factory.FACTORY_OUT_DIR

# Thèmes pré-configurés 100 % sur bases CC0 vérifiées (zéro bug, commercial OK)
PACK_THEME_PRESETS: dict[str, dict[str, Any]] = {
    "cyber_fantasy": {
        "title": "CYBER-FANTASY AVATAR PACK",
        "subtitle": "4 Rigged 3D Avatars (.VRM + Godot 4 .GLB) · 15 Expressions & Lip-Sync · SpringBones",
        "tags": ["vrm", "vtuber", "3d-assets", "godot", "anime", "character", "cyberpunk", "fantasy", "cc0", "glb"],
        "avatars": [
            {
                "base_model": "Base_Vita_CC0.vrm",
                "suffix": "Nova_Valkyrie",
                "label": "NOVA VALKYRIE",
                "sub": "Cyber Wings · Cyan",
                "attachments": ["wings", "halo", "visor", "sword_back"],
                "primary_color": "#111827",
                "accent_color": "#00E5FF",
            },
            {
                "base_model": "Base_Shibu_CC0.vrm",
                "suffix": "Kael_Ronin",
                "label": "KAEL RONIN",
                "sub": "Katana + Drone · Gold",
                "attachments": ["pauldrons", "sword_back", "scarf", "drone"],
                "primary_color": "#18181B",
                "accent_color": "#F59E0B",
            },
            {
                "base_model": "Base_Victoria_CC0.vrm",
                "suffix": "Lyra_Archmage",
                "label": "LYRA ARCHMAGE",
                "sub": "Arcane Staff · Violet",
                "attachments": ["crown", "cape", "staff", "halo"],
                "primary_color": "#1E1B4B",
                "accent_color": "#C084FC",
            },
            {
                "base_model": "Base_DarkShibu_CC0.vrm",
                "suffix": "Shade_Demon",
                "label": "SHADE DEMON",
                "sub": "Horns & Tail · Crimson",
                "attachments": ["horns", "tail", "pauldrons", "cape"],
                "primary_color": "#111827",
                "accent_color": "#F43F5E",
            },
        ],
    },
    "dark_scifi": {
        "title": "DARK SCI-FI MERCENARY PACK",
        "subtitle": "4 Tactical Cyber 3D Avatars (.VRM + Godot 4 .GLB) · 100% CC0 Commercial",
        "tags": ["vrm", "vtuber", "scifi", "cyberpunk", "godot", "3d-assets", "character", "mecha", "cc0", "glb"],
        "avatars": [
            {
                "base_model": "Base_DarkShibu_CC0.vrm",
                "suffix": "Zero_Assassin",
                "label": "ZERO ASSASSIN",
                "sub": "Visor + Katana · Emerald",
                "attachments": ["visor", "sword_back", "scarf", "pauldrons"],
                "primary_color": "#0F172A",
                "accent_color": "#10B981",
            },
            {
                "base_model": "Base_Vita_CC0.vrm",
                "suffix": "Vega_Pilot",
                "label": "VEGA PILOT",
                "sub": "Jetpack + Drone · Cyan",
                "attachments": ["backpack", "drone", "visor", "headset"],
                "primary_color": "#1E293B",
                "accent_color": "#38BDF8",
            },
            {
                "base_model": "Base_Shibu_CC0.vrm",
                "suffix": "Orion_Striker",
                "label": "ORION STRIKER",
                "sub": "Cyber Wings · Orange",
                "attachments": ["wings", "pauldrons", "visor", "backpack"],
                "primary_color": "#18181B",
                "accent_color": "#FB923C",
            },
            {
                "base_model": "Base_Victoria_CC0.vrm",
                "suffix": "Nyx_Operator",
                "label": "NYX OPERATOR",
                "sub": "Cat Ears + Drone · Magenta",
                "attachments": ["cat_ears", "drone", "cape", "visor"],
                "primary_color": "#1E1B4B",
                "accent_color": "#EC4899",
            },
        ],
    },
    "royal_fantasy": {
        "title": "ROYAL FANTASY HEROES PACK",
        "subtitle": "4 Anime RPG Heroes (.VRM + Godot 4 .GLB) · Ready for Godot, Unity & VTubing",
        "tags": ["vrm", "vtuber", "fantasy", "rpg", "godot", "3d-assets", "anime", "character", "cc0", "glb"],
        "avatars": [
            {
                "base_model": "Base_Victoria_CC0.vrm",
                "suffix": "Aurelia_Queen",
                "label": "AURELIA QUEEN",
                "sub": "Crown + Cape · Gold",
                "attachments": ["crown", "cape", "staff"],
                "primary_color": "#1E293B",
                "accent_color": "#FBBF24",
            },
            {
                "base_model": "Base_Vita_CC0.vrm",
                "suffix": "Seraph_Angel",
                "label": "SERAPH ANGEL",
                "sub": "Wings + Halo · Ice Blue",
                "attachments": ["wings", "halo", "staff"],
                "primary_color": "#0F172A",
                "accent_color": "#67E8F9",
            },
            {
                "base_model": "Base_Shibu_CC0.vrm",
                "suffix": "Kitsune_Blade",
                "label": "KITSUNE BLADE",
                "sub": "Ears + Tail + Blade · Coral",
                "attachments": ["cat_ears", "tail", "sword_back", "scarf"],
                "primary_color": "#1F2937",
                "accent_color": "#FB7185",
            },
            {
                "base_model": "Base_DarkShibu_CC0.vrm",
                "suffix": "Malakor_Lord",
                "label": "MALAKOR LORD",
                "sub": "Horns + Crown · Violet",
                "attachments": ["horns", "cape", "pauldrons", "sword_back"],
                "primary_color": "#111827",
                "accent_color": "#A855F7",
            },
        ],
    },
}


def _safe_slug(raw: str, fallback: str = "LBG_Pack") -> str:
    clean = re.sub(r"[^A-Za-z0-9_-]+", "_", (raw or "").strip()).strip("_")
    return clean or fallback


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = (hex_color or "#00E5FF").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except Exception:
        return (0, 229, 255)


def _find_font(bold: bool = True) -> str | None:
    candidates = [
        "/usr/share/fonts/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/gsfonts/NimbusSans-Bold.otf" if bold else "/usr/share/fonts/gsfonts/NimbusSans-Regular.otf",
        "/usr/share/fonts/gsfonts/NimbusSansNarrow-Bold.otf",
    ]
    for p in candidates:
        if Path(p).is_file():
            return p
    return None


def _load_font(path: str | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if path:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def render_pack_banner(
    title: str,
    subtitle: str,
    cards: list[dict[str, Any]],
    out_path: Path,
    *,
    width: int = 1280,
    height: int = 720,
    compact: bool = False,
) -> Path:
    """Compose une bannière HD (1280x720 Gumroad ou 630x500 itch.io) avec les miniatures du pack."""
    font_bold = _find_font(True)
    font_reg = _find_font(False) or font_bold

    img = Image.new("RGBA", (width, height), (7, 11, 22, 255))
    draw = ImageDraw.Draw(img)

    for y in range(height):
        t = y / max(1, height - 1)
        draw.line([(0, y), (width, y)], fill=(int(8 + 10 * t), int(13 + 14 * t), int(28 + 20 * t), 255))

    grid_step = 36 if not compact else 24
    for x in range(0, width, grid_step):
        draw.line([(x, 0), (x, height)], fill=(0, 229, 255, 14), width=1)
    for y in range(0, height, grid_step):
        draw.line([(0, y), (width, y)], fill=(0, 229, 255, 14), width=1)

    draw.rectangle([0, 0, width, 4], fill=(0, 229, 255, 255))

    n_cards = max(1, min(4, len(cards)))
    pad_x = 34 if not compact else 16
    top_h = 112 if not compact else 82
    bot_h = 68 if not compact else 50
    gap = 18 if not compact else 8
    card_w = (width - 2 * pad_x - (n_cards - 1) * gap) // n_cards
    card_h = height - top_h - bot_h

    f_kicker = _load_font(font_bold, 16 if not compact else 11)
    f_title = _load_font(font_bold, 36 if not compact else 20)
    f_sub = _load_font(font_reg, 17 if not compact else 10)
    f_name = _load_font(font_bold, 17 if not compact else 10)
    f_tag = _load_font(font_reg, 13 if not compact else 9)
    f_badge = _load_font(font_bold, 15 if not compact else 10)

    draw.text((pad_x, 16 if not compact else 10), "LBG STUDIOS · 3D AVATAR FACTORY · 100% CC0 COMMERCIAL", font=f_kicker, fill=(0, 229, 255, 255))
    draw.text((pad_x, 38 if not compact else 25), title.upper()[:42], font=f_title, fill=(248, 250, 252, 255))
    draw.text((pad_x, 82 if not compact else 52), subtitle[:88], font=f_sub, fill=(148, 163, 184, 255))

    for i, c in enumerate(cards[:n_cards]):
        col = _hex_to_rgb(c.get("accent_color", "#00E5FF"))
        cx = pad_x + i * (card_w + gap)
        cy = top_h

        glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.rounded_rectangle([cx - 3, cy - 3, cx + card_w + 3, cy + card_h + 3], radius=14, outline=(*col, 150), width=4)
        glow = glow.filter(ImageFilter.GaussianBlur(5))
        img = Image.alpha_composite(img, glow)
        draw = ImageDraw.Draw(img)

        draw.rounded_rectangle([cx, cy, cx + card_w, cy + card_h], radius=12, fill=(12, 18, 32, 240), outline=(*col, 220), width=2)

        thumb_p = Path(c["thumb_path"]) if c.get("thumb_path") else None
        if thumb_p and thumb_p.is_file():
            th = Image.open(thumb_p).convert("RGBA")
            inner_w = card_w - 8
            inner_h = card_h - (54 if not compact else 34)
            tw, th_h = th.size
            scale = max(inner_w / tw, inner_h / th_h)
            nw, nh = int(tw * scale), int(th_h * scale)
            th_r = th.resize((nw, nh), Image.Resampling.LANCZOS)
            left = max(0, (nw - inner_w) // 2)
            top = max(0, int((nh - inner_h) * 0.25))
            crop = th_r.crop((left, top, left + inner_w, top + inner_h))
            img.paste(crop, (cx + 4, cy + 4), crop)
            draw = ImageDraw.Draw(img)

        bar_h = 50 if not compact else 30
        by = cy + card_h - bar_h
        draw.rectangle([cx + 2, by, cx + card_w - 2, cy + card_h - 2], fill=(9, 14, 26, 235))
        draw.line([(cx + 2, by), (cx + card_w - 2, by)], fill=(*col, 220), width=2)
        draw.text((cx + 10, by + (7 if not compact else 4)), str(c.get("label", c["name"]))[:20], font=f_name, fill=(248, 250, 252, 255))
        sub_txt = str(c.get("sub", ""))
        if compact and "·" in sub_txt:
            sub_txt = sub_txt.split("·")[0].strip()
        draw.text((cx + 10, by + (28 if not compact else 16)), sub_txt[:26], font=f_tag, fill=(*col, 255))

    badges = ["VRM · VSeeFace / Warudo", "Godot 4 / Unity .GLB", "CC0 Commercial OK", "LBG Studios"]
    bx = pad_x
    by_foot = height - bot_h + (18 if not compact else 14)
    for btxt in badges:
        bbox = draw.textbbox((0, 0), btxt, font=f_badge)
        bw = (bbox[2] - bbox[0]) + (24 if not compact else 12)
        bh = (bbox[3] - bbox[1]) + (14 if not compact else 8)
        if bx + bw > width - pad_x:
            break
        draw.rounded_rectangle([bx, by_foot, bx + bw, by_foot + bh], radius=8, fill=(15, 23, 42, 230), outline=(0, 229, 255, 160), width=1)
        draw.text((bx + (12 if not compact else 6), by_foot + (6 if not compact else 3)), btxt, font=f_badge, fill=(224, 242, 254, 255))
        bx += bw + (12 if not compact else 6)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "PNG", optimize=True)
    return out_path


def _write_launch_guide(
    launch_dir: Path,
    pack_slug: str,
    title: str,
    tags: list[str],
    results: list[dict[str, Any]],
    bundle_zip: Path,
    promo_mp4: Path | None,
) -> Path:
    """Écrit le kit copier-coller itch.io (texte propre sans balises HTML) + Gumroad + TikTok/Reddit."""
    bullets = "\n".join(
        f"• {r['label']} — {', '.join(r.get('parts') or [])} ({r.get('bones', 0)} bones · {round(r.get('triangles', 0)/1000, 1)}k tris)"
        for r in results
    )
    guide = f"""# Kit de Lancement — {title} ({pack_slug})

## Fichiers générés
- Bundle complet : `{bundle_zip.name}` ({round(bundle_zip.stat().st_size / (1024 * 1024), 2)} Mo)
- Cover itch.io : `cover_itch_630x500.png`
- Bannière Gumroad : `banner_gumroad_1280x720.png`
{f"- Clip promo 15s (1080x1920 30 FPS) : `{promo_mp4.name}`" if promo_mp4 and promo_mp4.is_file() else "- Clip promo : non généré (passer render_promo=True)"}

---

## 1. Champs itch.io (prêt à copier-coller, sans balises)

- **Title** : `{title} — {len(results)} Rigged Avatars (.VRM + Godot 4 .GLB)`
- **Project URL** : `{pack_slug.lower().replace("_", "-")}`
- **Short description** : `{len(results)} rigged 3D avatars ready for VTubing (.VRM) & Godot 4 / Unity (.GLB) — 15 expressions, lip-sync, SpringBones, 100% CC0.`
- **Classification** : `Assets` · **Kind** : `Downloadable` · **File type** : `Graphical assets`
- **Tags** : `{", ".join(tags[:10])}`

### Description (coller tel quel dans Details)

{title} — {len(results)} Rigged 3D Avatars (CC0)

Ready-to-use 3D humanoid avatars built for VTubing, streaming, Godot 4, Unity, and indie games.
Every character comes in both .VRM and .GLB (Godot 4 ready) formats with full humanoid rigs, 15 facial expressions (lip-sync ready), and SpringBones physics.

Included Characters ({len(results)}):
{bullets}

Compatibility:
• VTubing & Streaming: VSeeFace, Warudo, VMagicMirror, Luppet, Three-VRM (WebGL), VRChat (UniVRM)
• Game Engines: Godot 4.x (_godot.glb direct drag & drop), Unity, Unreal Engine, Blender

License — 100% CC0 Public Domain
Built on official CC0 VRoid base models + original 3D kitbash attachments by LBG Studios.
Free for personal & commercial projects, games, streaming, and videos — attribution appreciated (LBG Studios) but not required.

---

Version Française :
Pack de {len(results)} avatars 3D riggés prêts pour le VTubing (.VRM) et Godot 4 / Unity (.GLB) : squelettes complets, SpringBones, 15 expressions faciales & lip-sync natifs. Licence 100 % CC0 (usage commercial libre).

### Download & Install Instructions
Unzip {bundle_zip.name}. Load any .vrm directly into VSeeFace / Warudo / Three-VRM, or drag & drop _godot.glb into your Godot 4 / Unity project.

---

## 2. Légende TikTok / YouTube Shorts
{len(results)} avatars 3D riggés (.VRM + Godot 4 .GLB) en licence CC0 ! 🚀
Prêts pour le VTubing (VSeeFace, Warudo) et vos jeux Godot / Unity avec 15 expressions & lip-sync.
👇 Lien du pack en bio / description !
#vrm #vtuber #godot #gamedev #3davatar #indiedev #blender3d #lbgstudios
"""
    out = launch_dir / "KIT_LANCEMENT_ITCH_GUMROAD.md"
    out.write_text(guide, encoding="utf-8")
    return out


def _render_promo_video_15s(hero_vrm: str, title: str, launch_dir: Path, pack_slug: str) -> Path | None:
    """Rend un clip promo vertical 15s (1080x1920, 30.00 FPS strict) du personnage vedette."""
    import stage3d_compositor as sc

    work_dir = launch_dir / "_work_promo"
    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = launch_dir / f"promo_{pack_slug.lower()}_15s.mp4"

    preset = {
        "id": f"promo_{pack_slug.lower()}",
        "title": f"{title} — .VRM + GODOT 4 (CC0)",
        "category": "Pack 3D CC0 · Lien en bio",
        "audio_rel": "audio/lia_cyberpunk_song_30s_master.wav",
        "vrm_model": hero_vrm,
        "start_offset_sec": 0.0,
        "duration_sec": 15.0,
        "bpm": 128,
        "palette": "cyan_rose",
        "motions": [
            {"dur": 2.5, "file": "Female Dance Pose.vrma", "label": f"{Path(hero_vrm).stem} · CC0", "cam": "push_in", "exp": "idol", "exp_label": "Avatars .VRM + Godot"},
            {"dur": 4.5, "file": "Dancing Maraschino Step.vrma", "label": "Vue 360° Kitbash 3D", "cam": "drone_orbit", "exp": "diva", "exp_label": "SpringBones Natifs"},
            {"dur": 5.0, "file": "samba.vrma", "label": "15 Expressions + Lip-Sync", "cam": "front_arc", "exp": "climax", "exp_label": "VSeeFace · Godot 4"},
            {"dur": 3.0, "pose": "fingerHeart", "label": "Lien du Pack en bio", "cam": "bust", "exp": "cta_joy", "exp_label": "LBG Studios · CC0"},
        ],
    }

    try:
        timeline, master_wav, dur = sc.build_music_timeline_and_audio(work_dir, preset)
        timeline["badge_left"] = "PACK CC0"
        timeline["badge_right"] = "VRM + GODOT 4 .GLB"
        timeline["footer_left"] = "PACK 3D · LIEN EN BIO"
        timeline["mic_visible"] = False

        (work_dir / "stage_timeline.json").write_text(json.dumps(timeline, ensure_ascii=False), encoding="utf-8")
        shutil.copy2(sc.STAGE_HTML_TEMPLATE, work_dir / "render_stage3d.html")

        srv, port = sc._start_stage_http_server(work_dir)
        try:
            if not sc._try_render_on_win10_gpu(port, dur, master_wav, out_mp4):
                sc._render_on_local_143_deterministic(port, dur, work_dir, master_wav, out_mp4)
        finally:
            srv.shutdown()
            srv.server_close()
        return out_mp4 if out_mp4.is_file() else None
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def push_pack_to_itch_butler(bundle_zip: Path, itch_target: str) -> dict[str, Any]:
    """Pousse le ZIP sur un projet itch.io existant via le CLI officiel `butler`."""
    butler_bin = shutil.which("butler") or str(Path.home() / ".local" / "bin" / "butler")
    if not Path(butler_bin).is_file():
        return {
            "ok": False,
            "skipped": True,
            "reason": "CLI officiel `butler` non installé sur .143 (installer butler + `butler login` une fois pour activer l'upload auto itch.io).",
        }
    cmd = [butler_bin, "push", str(bundle_zip), itch_target]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
    if proc.returncode != 0:
        return {
            "ok": False,
            "error": (proc.stderr or proc.stdout or f"butler rc={proc.returncode}")[-400:],
        }
    return {"ok": True, "target": itch_target, "stdout": proc.stdout[-400:]}


def build_complete_shop_pack(
    pack_name: str,
    theme: str = "dark_scifi",
    custom_avatars: list[dict[str, Any]] | None = None,
    render_promo: bool = False,
    itch_target: str | None = None,
) -> dict[str, Any]:
    """Pipeline complet : génère les avatars Blender, bannières HD, bundle ZIP, guide itch/Gumroad, clip promo 15s (opt) et push butler (opt)."""
    pack_slug = _safe_slug(pack_name, "LBG_Pack")
    preset = PACK_THEME_PRESETS.get(theme.strip().lower(), PACK_THEME_PRESETS["dark_scifi"])
    title = preset["title"]
    subtitle = preset["subtitle"]
    tags = list(preset["tags"])
    specs = custom_avatars if custom_avatars else preset["avatars"]

    launch_dir = LAUNCH_ROOT / f"_LAUNCH_{pack_slug}"
    launch_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    for idx, sp in enumerate(specs[:4], start=1):
        suffix = _safe_slug(sp.get("suffix") or sp.get("name") or f"Hero_{idx}")
        av_name = f"{pack_slug}_{suffix}"
        res = factory.remix_vrm_character(
            base_model=sp.get("base_model", "Base_Vita_CC0.vrm"),
            name=av_name,
            attachments=list(sp.get("attachments") or ["wings", "visor"]),
            primary_color=sp.get("primary_color", "#111827"),
            accent_color=sp.get("accent_color", "#00E5FF"),
            swap_hair_model=sp.get("swap_hair_model") or None,
            render_thumb=True,
        )
        res["label"] = sp.get("label") or suffix.replace("_", " ").upper()
        res["sub"] = sp.get("sub") or " · ".join(res.get("parts") or [])
        res["accent_color"] = sp.get("accent_color", "#00E5FF")
        results.append(res)

    banner_path = render_pack_banner(
        title=f"{title} ({pack_slug})",
        subtitle=subtitle,
        cards=results,
        out_path=launch_dir / "banner_gumroad_1280x720.png",
        width=1280,
        height=720,
        compact=False,
    )
    cover_path = render_pack_banner(
        title=title,
        subtitle=subtitle,
        cards=results,
        out_path=launch_dir / "cover_itch_630x500.png",
        width=630,
        height=500,
        compact=True,
    )

    bundle_zip = launch_dir / f"{pack_slug}_ALL{len(results)}.zip"
    with zipfile.ZipFile(bundle_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.write(banner_path, arcname=f"{pack_slug}/PREVIEW_BANNER.png")
        for r in results:
            pdir = Path(r["pack_dir"])
            stem = r["name"]
            for fname in (f"{stem}.vrm", f"{stem}_godot.glb", "thumbnail.png", "FICHE_BOUTIQUE.md", "LICENCE.txt"):
                fp = pdir / fname
                if fp.is_file():
                    zf.write(fp, arcname=f"{pack_slug}/{stem}/{fname}")

    promo_mp4: Path | None = None
    if render_promo and results:
        promo_mp4 = _render_promo_video_15s(results[0]["vrm_filename"], title, launch_dir, pack_slug)

    guide_path = _write_launch_guide(launch_dir, pack_slug, title, tags, results, bundle_zip, promo_mp4)

    itch_push = None
    if itch_target and itch_target.strip():
        itch_push = push_pack_to_itch_butler(bundle_zip, itch_target.strip())

    return {
        "ok": True,
        "pack_slug": pack_slug,
        "theme": theme,
        "launch_dir": str(launch_dir),
        "windows_path_a": f"A:\\LBG_Studios\\tools\\studio_content_engine\\output\\vrm_factory\\_LAUNCH_{pack_slug}\\",
        "avatars_count": len(results),
        "avatars": [
            {
                "name": r["name"],
                "vrm_filename": r["vrm_filename"],
                "bones": r["bones"],
                "triangles": r["triangles"],
                "parts": r["parts"],
            }
            for r in results
        ],
        "bundle_zip_name": bundle_zip.name,
        "bundle_zip_mb": round(bundle_zip.stat().st_size / (1024 * 1024), 2),
        "urls": {
            "bundle_zip": f"/api/blender/launch/{pack_slug}/{bundle_zip.name}",
            "banner_gumroad": f"/api/blender/launch/{pack_slug}/banner_gumroad_1280x720.png",
            "cover_itch": f"/api/blender/launch/{pack_slug}/cover_itch_630x500.png",
            "guide_md": f"/api/blender/launch/{pack_slug}/KIT_LANCEMENT_ITCH_GUMROAD.md",
            "promo_mp4": f"/api/blender/launch/{pack_slug}/{promo_mp4.name}" if promo_mp4 else None,
        },
        "guide_path": str(guide_path),
        "itch_push": itch_push,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Générateur automatique de Packs Boutique 3D (LBG Studios)")
    parser.add_argument("--name", required=True, help="Nom du pack (ex: DarkSciFi_Pack2)")
    parser.add_argument("--theme", default="dark_scifi", choices=list(PACK_THEME_PRESETS.keys()))
    parser.add_argument("--promo", action="store_true", help="Rendre aussi le clip promo vertical 15s (1080x1920 30 FPS)")
    parser.add_argument("--itch-target", default="", help="Optionnel : cible butler (ex: sdesharches/mon-pack:assets)")
    args = parser.parse_args()

    res = build_complete_shop_pack(
        pack_name=args.name,
        theme=args.theme,
        render_promo=args.promo,
        itch_target=args.itch_target or None,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
