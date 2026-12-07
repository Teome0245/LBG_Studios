#!/usr/bin/env python3
"""micro_sketch_builder.py — Usine à Micro-Sketches Viraux 25s (0 dialogue, 8 plans + twist + SFX).

Inspiré du format viral international (Dark Skuls / Shorts 25s muets + SFX + twist final) :
- Audience mondiale sans barrière de langue (0 voix-off obligatoire, 100 % narration visuelle & SFX).
- 8 plans rythmés (2,5 à 3,5 s chacun = 25 s total) verrouillant l'identité d'un avatar LBG Studios
  via son `reference_sheet_4views.png` et son `turntable_360_split.mp4` (Usine Blender 0 €).
- Exporte :
  1. `storyboard.json` (8 plans, timings, caméras, prompts visuels EN, cues SFX, titre/description globaux)
  2. `STORYBOARD.md` (fiche production prête à valider)
  3. `comfyui_shots/shot_01..08.json` (workflows Wan VACE multi-réf ou LTX-2 vidéo+audio calibrés RTX 3060 12 Go)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

CURRENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = CURRENT_DIR.parent.parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

from gladys_cinematic_pipeline import (
    build_ltx2_av_workflow,
    build_wan_vace_multiref_workflow,
    generate_cinematic_clip,
)
from youtube_outliers_packaging import DEFAULT_SHOP_CTA, _call_gladys_json

VRM_FACTORY_DIR = CURRENT_DIR / "output" / "vrm_factory"
SKETCH_OUT_DIR = CURRENT_DIR / "output" / "micro_sketches"

PRESET_MICRO_SKETCHES: dict[str, dict[str, Any]] = {
    "scrapaltai_campfire": {
        "title": "Elle a activé la MAUVAISE relique du désert... 🔥🤖",
        "avatar_stem": "LBG_Nova_Valkyrie",
        "aesthetic": "1980s dark sci-fi fantasy 35mm film grain, practical night campfire lighting, deep starry desert sky, expressive physical comedy, rich sound effects, no dialogue",
        "hashtags": "#SciFi #DarkFantasy #Animation3D #IAVideo #Shorts",
        "shots": [
            {"id": 1, "start_s": 0.0, "dur_s": 3.0, "beat": "Visual Hook (Stumble)", "camera": "low tracking shot", "visual": "Nova Valkyrie trips over a glowing cyan metallic relic half-buried in night desert sand beside a crackling campfire, dramatic dust puff", "sfx": "sand crunch, sharp metallic clang, comic stumble thud, crackling fire"},
            {"id": 2, "start_s": 3.0, "dur_s": 3.0, "beat": "Discovery", "camera": "medium close-up", "visual": "She picks up the ornate glowing cube, tilts her visor suspiciously and shakes it hard near her ear", "sfx": "curious mechanical rattle, rising hum"},
            {"id": 3, "start_s": 6.0, "dur_s": 3.0, "beat": "POV Reveal", "camera": "inside-relic POV wide lens", "visual": "Inside the dark metallic chamber, a tiny grumpy neon-orange holographic gremlin drone wakes up furious with glowing angry eyes", "sfx": "grumpy electronic growl, angry servo whine"},
            {"id": 4, "start_s": 9.0, "dur_s": 3.0, "beat": "Escalation (Zap)", "camera": "medium action shot", "visual": "The tiny drone shoots a comical tiny electric spark at her boot; Nova hops on one foot clutching her foot in exaggerated shock", "sfx": "zap spark, comic cartoon yelp, metallic bounce"},
            {"id": 5, "start_s": 12.0, "dur_s": 3.0, "beat": "Impulsive Counter-Move", "camera": "over-the-shoulder quick pan", "visual": "Annoyed, Nova winds up and casually tosses the glowing cube straight into the roaring desert campfire", "sfx": "whoosh throw, heavy thump into embers"},
            {"id": 6, "start_s": 15.0, "dur_s": 4.0, "beat": "Climax Explosion", "camera": "wide dramatic shot", "visual": "The campfire erupts in a massive cartoon-cinematic plume of orange fire and cyan sparks launching the furious tiny drone sky-high", "sfx": "deep fire woosh boom, frantic high-pitched drone shriek"},
            {"id": 7, "start_s": 19.0, "dur_s": 3.0, "beat": "Aftermath Escape", "camera": "wide locked shot", "visual": "Smoke clears around the calm campfire as the smoking tiny drone scrambles furiously away into the dark desert dunes", "sfx": "fading frantic footsteps/whirring in sand, gentle night wind"},
            {"id": 8, "start_s": 22.0, "dur_s": 3.0, "beat": "Punchline Smile (Replay Loop)", "camera": "warm firelit close-up", "visual": "Nova dusts off her gloves, looks straight into the lens with a radiant mischievous victory smile under glowing firelight", "sfx": "soft fire crackle, subtle cheeky synth chime"},
        ],
    },
    "cyber_forge_katana": {
        "title": "N'achète JAMAIS un katana cyber en promo... ⚡🗡️",
        "avatar_stem": "LBG_Kael_Ronin",
        "aesthetic": "Neon cyberpunk rain alley 35mm cinema, wet reflections, deadpan physical comedy, crisp mechanical foley, no dialogue",
        "hashtags": "#Cyberpunk #SciFi #Avatar3D #Shorts #IAVideo",
        "shots": [
            {"id": 1, "start_s": 0.0, "dur_s": 3.0, "beat": "Visual Hook", "camera": "dramatic low hero shot", "visual": "Kael Ronin stands heroically in a neon rain alley and presses the ignition button on his sleek cyber katana", "sfx": "rain hiss, dramatic sword draw click"},
            {"id": 2, "start_s": 3.0, "dur_s": 3.0, "beat": "Failure Gag", "camera": "close-up on hilt", "visual": "Instead of a lethal plasma blade, the katana sputters weakly like a dying lighter with one sad tiny spark", "sfx": "weak sputtering lighter flick, sad power-down beep"},
            {"id": 3, "start_s": 6.0, "dur_s": 3.0, "beat": "Confusion", "camera": "medium close-up", "visual": "Kael stares deadpan at the hilt, smacks the side of it twice like a broken TV remote", "sfx": "two hollow metallic slaps, glitch buzz"},
            {"id": 4, "start_s": 9.0, "dur_s": 3.0, "beat": "Sudden Overcharge", "camera": "fast zoom-in", "visual": "The hilt suddenly glows blinding crimson and vibrates violently out of control in his hands", "sfx": "rapid turbine spin-up, frantic warning alarm"},
            {"id": 5, "start_s": 12.0, "dur_s": 3.5, "beat": "Chaos Spin", "camera": "wide kinetic shot", "visual": "A giant rainbow disco laser blade bursts out, spinning Kael like a helicopter across the puddles", "sfx": "loud laser hum, water splashes, comic swoosh"},
            {"id": 6, "start_s": 15.5, "dur_s": 3.5, "beat": "Precision Accident", "camera": "medium shot", "visual": "The wild beam accidentally slices a street vending machine cleanly in half, dropping a single steaming ramen cup", "sfx": "clean laser slice, metallic clatter, cheerful vending chime"},
            {"id": 7, "start_s": 19.0, "dur_s": 3.0, "beat": "Deadpan Catch", "camera": "close-up", "visual": "Kael catches the hot ramen cup effortlessly as the katana fizzles out completely with a puff of smoke", "sfx": "cup catch pop, tiny smoke hiss"},
            {"id": 8, "start_s": 22.0, "dur_s": 3.0, "beat": "Punchline", "camera": "portrait close-up", "visual": "Kael nods approvingly at the camera and raises chopsticks over the steaming ramen in neon rain", "sfx": "warm synth chord, rain ambience"},
        ],
    },
    "wrong_loot_box": {
        "title": "Il a ouvert le MAUVAIS coffre du donjon... 💀📦",
        "avatar_stem": "LBG_Shade_Demon",
        "aesthetic": "Dark fantasy torchlit dungeon 35mm film aesthetic, rich shadows, expressive slapstick timing, cinematic foley, no dialogue",
        "hashtags": "#DarkFantasy #RPG #MMO #Shorts #IAVideo",
        "shots": [
            {"id": 1, "start_s": 0.0, "dur_s": 3.0, "beat": "Visual Hook", "camera": "tracking close shot", "visual": "Shade Demon spots a huge golden treasure chest glowing ominously in the center of a dark stone dungeon", "sfx": "echoing footsteps, mystical golden hum"},
            {"id": 2, "start_s": 3.0, "dur_s": 3.0, "beat": "Suspicious Check", "camera": "medium shot", "visual": "He rubs his hands greedily, taps the chest lid cautiously with one claw, nothing happens", "sfx": "hollow wooden knock, tense silence"},
            {"id": 3, "start_s": 6.0, "dur_s": 3.0, "beat": "Reveal Twist", "camera": "POV inside chest", "visual": "He flings the lid open — the chest sprouts tiny furious eyes and chattering golden teeth, snapping straight at his horns", "sfx": "creak open, sudden monster chomp snap"},
            {"id": 4, "start_s": 9.0, "dur_s": 3.0, "beat": "Reaction", "camera": "close-up", "visual": "Shade Demon leaps backward in shock, his neon-magenta eyes wide as the tiny mimic hops angrily toward him", "sfx": "startled gasp, angry wooden hopping thuds"},
            {"id": 5, "start_s": 12.0, "dur_s": 3.0, "beat": "Smart Trick", "camera": "medium action shot", "visual": "Thinking fast, he tosses a shiny copper coin into a dark corner; the mimic immediately chases it like an excited puppy", "sfx": "coin flip ping, frantic little claws skittering"},
            {"id": 6, "start_s": 15.0, "dur_s": 3.5, "beat": "Table Turn", "camera": "wide dungeon shot", "visual": "While distracted, Shade Demon flips a giant iron cauldron over the mimic and sits calmly right on top of it", "sfx": "heavy iron clang, muffled angry rattling inside"},
            {"id": 7, "start_s": 18.5, "dur_s": 3.5, "beat": "Real Loot", "camera": "medium shot", "visual": "A tiny legendary glowing gem rolls out from under the rim right next to his boot", "sfx": "magical crystal chime, sparkling shimmer"},
            {"id": 8, "start_s": 22.0, "dur_s": 3.0, "beat": "Punchline Loop", "camera": "torchlit close-up", "visual": "Shade Demon holds up the glowing gem and winks slyly at the camera while the cauldron shakes beneath him", "sfx": "comic metallic rattle, triumphant dark synth hit"},
        ],
    },
    "lia_server_3am": {
        "title": "Une IA répare un serveur Homelab à 3h du matin 😅🖥️",
        "avatar_stem": "Compagnon",
        "aesthetic": "Sleek dark homelab server room with cyan & amber LEDs, 35mm cinematic bokeh, visual slapstick sci-fi comedy, tactile tech SFX, no dialogue",
        "hashtags": "#Homelab #IALocale #SciFi #Avatar3D #Shorts",
        "shots": [
            {"id": 1, "start_s": 0.0, "dur_s": 3.0, "beat": "Visual Hook", "camera": "dramatic push-in", "visual": "At 3 AM in a glowing dark server room, an old rack server starts flashing bright red warning LEDs and rattling violently", "sfx": "loud jet-engine server fan whine, urgent red alert beep"},
            {"id": 2, "start_s": 3.0, "dur_s": 3.0, "beat": "Hero Entrance", "camera": "medium shot", "visual": "Lia walks in half-sleepy holding a glowing holographic coffee mug, squinting at the screaming server rack", "sfx": "soft footsteps, exasperated sigh, jet fan roar"},
            {"id": 3, "start_s": 6.0, "dur_s": 3.0, "beat": "Hologram Typing", "camera": "over-the-shoulder", "visual": "She summons a floating cyan terminal hologram and types furiously with sparks flying from the rack", "sfx": "fast holographic keystrokes, electric pop"},
            {"id": 4, "start_s": 9.0, "dur_s": 3.0, "beat": "Plot Twist", "camera": "tight close-up", "visual": "The holographic console flashes '99.98% SWAP FULL' — the server blows her hair straight back with hot exhaust wind", "sfx": "comic error buzzer, wind tunnel gust"},
            {"id": 5, "start_s": 12.0, "dur_s": 3.0, "beat": "Percussive Maintenance", "camera": "side medium shot", "visual": "Deadpan, Lia sets her mug down and gives the top of the steel server chassis one firm gentle tap with her fist", "sfx": "single solid metallic thump"},
            {"id": 6, "start_s": 15.0, "dur_s": 4.0, "beat": "Instant Miracle", "camera": "rack close-up", "visual": "All red alarms instantaneously turn calm emerald green; the jet fan drops to a peaceful whisper and reads '74.8 tok/s · 0€'", "sfx": "satisfying power-down hum, crisp success chime"},
            {"id": 7, "start_s": 19.0, "dur_s": 3.0, "beat": "Victory Sip", "camera": "medium portrait", "visual": "Lia raises her holographic mug triumphantly and takes a relaxed sip in calm cyan light", "sfx": "peaceful server purr, warm synth pad"},
            {"id": 8, "start_s": 22.0, "dur_s": 3.0, "beat": "Punchline Loop", "camera": "close-up face", "visual": "She winks playfully at the camera — right behind her, ONE tiny LED blinks yellow once as she freezes comically", "sfx": "single tiny yellow beep, comic vinyl stop"},
        ],
    },
    "invisible_bug_duel": {
        "title": "Lia affronte un BUG INVISIBLE dans le serveur... 🐛⚡",
        "avatar_stem": "Compagnon",
        "aesthetic": "Cyberpunk server studio 35mm cinema, expressive physical slapstick anime timing, crisp tech foley, no dialogue",
        "hashtags": "#AnimationIA #Homelab #Comedy #Shorts #Avatar3D",
        "shots": [
            {"id": 1, "start_s": 0.0, "dur_s": 3.0, "beat": "Visual Hook (Freeze)", "camera": "dramatic push-in", "visual": "Lia stands ready to demo her 3D hologram, suddenly the hologram freezes mid-air with a loud red glitch spark", "sfx": "sudden digital glitch buzz, sharp stop"},
            {"id": 2, "start_s": 3.0, "dur_s": 3.0, "beat": "Phantom Foe", "camera": "medium action shot", "visual": "She squints into empty air like facing an invisible martial arts opponent and takes a dramatic fighting stance", "sfx": "martial arts cloth whoosh, tense synth pulse"},
            {"id": 3, "start_s": 6.0, "dur_s": 3.0, "beat": "Shadow Boxing", "camera": "orbiting dynamic shot", "visual": "Lia throws rapid stylized anime air-punches and dodges invisible laser beams around the server rack", "sfx": "fast anime punch whooshes, comedic miss pings"},
            {"id": 4, "start_s": 9.0, "dur_s": 3.0, "beat": "Counterattack", "camera": "low angle hero shot", "visual": "An invisible force knocks her holographic visor sideways; she glares fiercely and charges a glowing cyan palm strike", "sfx": "visor clack, rising energy charge hum"},
            {"id": 5, "start_s": 12.0, "dur_s": 3.0, "beat": "Finishing Move", "camera": "wide explosive shot", "visual": "She unleashes a dramatic anime energy wave straight toward the base of the rack, blowing papers everywhere", "sfx": "thunderous bass impact, fluttering papers"},
            {"id": 6, "start_s": 15.0, "dur_s": 4.0, "beat": "Reveal Twist", "camera": "low floor close-up", "visual": "Smoke clears — she looks down and spots an unplugged glowing Ethernet cable lying innocently beside her boot", "sfx": "record scratch, gentle comedic cricket chirp"},
            {"id": 7, "start_s": 19.0, "dur_s": 3.0, "beat": "Deadpan Fix", "camera": "tight close-up", "visual": "Without breaking eye contact with the camera, Lia casually clicks the Ethernet cable back into the switch", "sfx": "crisp RJ45 click, instant happy boot chime"},
            {"id": 8, "start_s": 22.0, "dur_s": 3.0, "beat": "Punchline Loop", "camera": "portrait close-up", "visual": "Everything lights up calm emerald green as Lia gives a triumphant peace sign with a sheepish grin", "sfx": "warm synth chord, playful ding"},
        ],
    },
}


def _safe_slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_\-]+", "_", (text or "").strip().lower()).strip("_")
    return s[:48] or "micro_sketch"


def _find_avatar_refs(avatar_stem: str) -> dict[str, str | None]:
    """Localise automatiquement la sheet 4 vues, le turntable 360° et la miniature Blender de l'avatar."""
    pack_dir = VRM_FACTORY_DIR / avatar_stem
    sheet = pack_dir / "reference_sheet_4views.png"
    turntable = pack_dir / "turntable_360_split.mp4"
    thumb = pack_dir / "thumbnail.png"
    return {
        "pack_dir": str(pack_dir) if pack_dir.is_dir() else None,
        "sheet_4views": str(sheet) if sheet.is_file() else None,
        "turntable_360": str(turntable) if turntable.is_file() else None,
        "thumbnail": str(thumb) if thumb.is_file() else None,
    }


def _generate_custom_sketch_with_gladys(concept: str, avatar_stem: str) -> dict[str, Any]:
    """Demande à Gladys Turbo (.10) d'écrire un storyboard 25s muet (8 plans + twist + SFX)."""
    system = (
        "Tu es Gladys, réalisatrice Shorts IA chez LBG Studios. Crée un micro-sketch viral de 25 secondes "
        "SANS DIALOGUE (audience mondiale EN/FR), structuré en EXACTEMENT 8 plans de 3 secondes avec un hook visuel "
        "choc à 0:00 et un twist comique à la fin qui force le replay. Rédige les prompts visuels et SFX en ANGLAIS "
        "(meilleure qualité sur Wan VACE / LTX-2). Réponds UNIQUEMENT en JSON valide."
    )
    prompt = (
        f"Avatar principal : {avatar_stem}.\n"
        f"Concept : {concept}.\n"
        'Retourne un JSON : {"title": "...(titre en FRANÇAIS viral <55 car + emoji)", "aesthetic": "...", '
        '"hashtags": "#SciFi #Animation3D #Shorts #IAVideo", '
        '"shots": [{"id": 1, "start_s": 0.0, "dur_s": 3.0, "beat": "...", "camera": "...", "visual": "...", "sfx": "..."}, ...8 objets...]}'
    )
    gen = _call_gladys_json(prompt, system, timeout_s=45.0)
    if gen and isinstance(gen.get("shots"), list) and len(gen["shots"]) >= 6:
        shots = []
        t = 0.0
        for i, sh in enumerate(gen["shots"][:8], start=1):
            dur = float(sh.get("dur_s") or 3.0)
            shots.append({
                "id": i,
                "start_s": round(t, 1),
                "dur_s": round(dur, 1),
                "beat": str(sh.get("beat") or f"Beat {i}"),
                "camera": str(sh.get("camera") or "cinematic medium shot"),
                "visual": str(sh.get("visual") or concept),
                "sfx": str(sh.get("sfx") or "cinematic foley ambience"),
            })
            t += dur
        return {
            "title": str(gen.get("title") or f"{avatar_stem}: The Unexpected Twist...")[:70],
            "avatar_stem": avatar_stem,
            "aesthetic": str(gen.get("aesthetic") or "35mm cinematic sci-fi dark fantasy lighting, expressive physical comedy, rich foley, no dialogue"),
            "hashtags": str(gen.get("hashtags") or "#SciFiComedy #DarkFantasy #3DAvatar #Shorts #AIVideo"),
            "shots": shots,
            "llm_source": gen.get("_llm_source", "gladys_local"),
        }

    # Fallback propre basé sur le preset scrapaltai_campfire adapté
    base = json.loads(json.dumps(PRESET_MICRO_SKETCHES["scrapaltai_campfire"]))
    base["avatar_stem"] = avatar_stem
    base["title"] = f"{concept[:48].strip()}... 🔥"
    base["llm_source"] = "preset_fallback"
    return base


def build_micro_sketch(
    preset: str | None = None,
    concept: str | None = None,
    avatar_stem: str | None = None,
    backend: str = "wan_vace",
    submit_comfyui: bool = False,
) -> dict[str, Any]:
    """Construit le dossier complet de production d'un micro-sketch 25s (storyboard + 8 workflows ComfyUI RTX 3060)."""
    if concept and concept.strip():
        av = avatar_stem or "LBG_Nova_Valkyrie"
        sketch = _generate_custom_sketch_with_gladys(concept.strip(), av)
        slug = _safe_slug(f"{av}_{concept[:28]}")
    else:
        key = preset if preset in PRESET_MICRO_SKETCHES else "scrapaltai_campfire"
        sketch = json.loads(json.dumps(PRESET_MICRO_SKETCHES[key]))
        if avatar_stem:
            sketch["avatar_stem"] = avatar_stem
        sketch["llm_source"] = f"preset:{key}"
        slug = _safe_slug(f"{key}_{sketch['avatar_stem']}")

    av_stem = str(sketch["avatar_stem"])
    refs = _find_avatar_refs(av_stem)
    ref_img_name = Path(refs["sheet_4views"]).name if refs["sheet_4views"] else (
        Path(refs["thumbnail"]).name if refs["thumbnail"] else "reference_sheet_4views.png"
    )
    ref_vid_name = Path(refs["turntable_360"]).name if refs["turntable_360"] else None

    out_dir = SKETCH_OUT_DIR / slug
    shots_dir = out_dir / "comfyui_shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    aesthetic = str(sketch["aesthetic"])
    total_dur = round(sum(float(s["dur_s"]) for s in sketch["shots"]), 1)

    workflow_files: list[str] = []
    comfy_submissions: list[dict[str, Any]] = []

    for sh in sketch["shots"]:
        idx = int(sh["id"])
        frames_count = max(33, min(81, int(round(float(sh["dur_s"]) * 16)) | 1))
        full_prompt = (
            f"{sh['camera']}. {sh['visual']}. "
            f"Style: {aesthetic}. "
            f"Sound design: {sh['sfx']}. "
            f"Keep character identity and left/right asymmetric details strictly identical to reference."
        )
        sh["full_prompt"] = full_prompt

        if backend == "ltx2":
            wf = build_ltx2_av_workflow(
                prompt=full_prompt,
                start_image_name=ref_img_name,
                width=512,
                height=768,
                frames=max(49, int(round(float(sh["dur_s"]) * 24)) | 1),
                seed=1000 + idx * 17,
                filename_prefix=f"{slug}_shot{idx:02d}",
            )
        else:
            wf = build_wan_vace_multiref_workflow(
                prompt=full_prompt,
                ref_image_name=ref_img_name,
                ref_video_name=ref_vid_name,
                width=480,
                height=832,
                frames=frames_count,
                seed=1000 + idx * 17,
                filename_prefix=f"{slug}_shot{idx:02d}",
            )
        wf_path = shots_dir / f"shot_{idx:02d}_{backend}.json"
        wf_path.write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")
        workflow_files.append(str(wf_path))

        if submit_comfyui:
            sub_res = generate_cinematic_clip(
                prompt=full_prompt,
                backend=backend,
                ref_image=Path(refs["sheet_4views"]) if refs["sheet_4views"] else None,
                ref_video=Path(refs["turntable_360"]) if refs["turntable_360"] else None,
                width=480 if backend == "wan_vace" else 512,
                height=832 if backend == "wan_vace" else 768,
                frames=frames_count,
                seed=1000 + idx * 17,
                dry_run=False,
            )
            comfy_submissions.append({"shot_id": idx, **sub_res})

    description = (
        f"{DEFAULT_SHOP_CTA}\n\n"
        f"{sketch['title']}\n"
        f"Micro-sketch visuel 25s sans dialogue avec {av_stem} (Avatar 3D CC0 + pipeline IA local 0 € LBG Studios).\n\n"
        f"{sketch['hashtags']}"
    )

    payload = {
        "ok": True,
        "slug": slug,
        "title": sketch["title"],
        "avatar_stem": av_stem,
        "backend": backend,
        "total_duration_s": total_dur,
        "shot_count": len(sketch["shots"]),
        "dialogue": False,
        "llm_source": sketch.get("llm_source"),
        "aesthetic": aesthetic,
        "hashtags": sketch["hashtags"],
        "youtube_description": description,
        "avatar_references": refs,
        "shots": sketch["shots"],
        "workflow_files": workflow_files,
        "comfyui_submissions": comfy_submissions,
    }

    sb_json = out_dir / "storyboard.json"
    sb_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        f"# Micro-Sketch 25s (0 Dialogue / Global) — {sketch['title']}",
        "",
        f"- **Avatar** : `{av_stem}`",
        f"- **Durée totale** : `{total_dur} s` ({len(sketch['shots'])} plans verticaux `9:16`)",
        f"- **Backend ComfyUI RTX 3060** : `{backend}` (`{len(workflow_files)}` workflows JSON prêts dans `comfyui_shots/`)",
        f"- **Sheet 4 vues Blender** : `{refs['sheet_4views'] or 'à générer via blender_vrm_factory.py turntable'}`",
        f"- **Turntable 360° Blender** : `{refs['turntable_360'] or 'à générer via blender_vrm_factory.py turntable'}`",
        "",
        "## Découpage Plan par Plan (8 Plans + Twist + SFX)",
        "",
    ]
    for sh in sketch["shots"]:
        md.append(f"### Plan {sh['id']} — `{sh['start_s']}s → {round(sh['start_s'] + sh['dur_s'], 1)}s` · {sh['beat']} (`{sh['camera']}`)")
        md.append(f"- **Visuel** : {sh['visual']}")
        md.append(f"- **SFX** : {sh['sfx']}")
        md.append("")
    md.extend([
        "## Description YouTube Shorts / TikTok (Audience Globale + Boutique)",
        "```text",
        description,
        "```",
    ])
    sb_md = out_dir / "STORYBOARD.md"
    sb_md.write_text("\n".join(md), encoding="utf-8")

    payload["storyboard_json"] = str(sb_json)
    payload["storyboard_md"] = str(sb_md)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Générateur de Micro-Sketches 25s sans dialogue (8 plans + twist + SFX)")
    parser.add_argument("--preset", choices=list(PRESET_MICRO_SKETCHES.keys()), default=None)
    parser.add_argument("--concept", default="", help="Concept libre généré par Gladys Turbo .10")
    parser.add_argument("--avatar", default=None, help="Nom de l'avatar (ex: LBG_Nova_Valkyrie, LBG_Shade_Demon, Compagnon)")
    parser.add_argument("--backend", choices=["wan_vace", "ltx2"], default="wan_vace")
    parser.add_argument("--submit-comfyui", action="store_true", help="Soumet directement les 8 plans à ComfyUI .10:8188")
    parser.add_argument("--list-presets", action="store_true")

    args = parser.parse_args()
    if args.list_presets:
        print(json.dumps({"ok": True, "presets": list(PRESET_MICRO_SKETCHES.keys())}, indent=2))
        return 0

    res = build_micro_sketch(
        preset=args.preset,
        concept=args.concept or None,
        avatar_stem=args.avatar,
        backend=args.backend,
        submit_comfyui=args.submit_comfyui,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
