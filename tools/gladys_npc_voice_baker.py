#!/usr/bin/env python3
"""Gladys Voice Baker — Synthèse Vocale 0€ pour Lia et les PNJ du MMO Prime (Godot 4.6).

Utilise edge-tts (0€ Cloud / haute fidélité) et ffmpeg pour :
1. Générer la voix officielle de Lia (Vivienne Neural).
2. Doubler les répliques des PNJ de Scrapaltai / Lost Heaven selon leur archétype.
3. Appliquer des filtres audio DSP (filtre radio/droïde, passe-haut, reverb).
4. Produire des fichiers .ogg légers et leurs métadonnées JSON directement intégrables dans Godot 4.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_AUDIO = REPO_ROOT / ".venv_audio" / "bin" / "python3"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "packages" / "prime-client" / "assets" / "audio" / "voices"

ARCHETYPES: dict[str, dict[str, Any]] = {
    "lia": {
        "voice": "fr-FR-VivienneMultilingualNeural",
        "rate": "+0%",
        "pitch": "+0Hz",
        "dsp": "none",
        "desc": "Incarnation Compagnon officielle Gladys / Lia : chaleureuse et vivante.",
    },
    "tavernier": {
        "voice": "fr-FR-HenriNeural",
        "rate": "-5%",
        "pitch": "-3Hz",
        "dsp": "warm",
        "desc": "Tavernier / Forgeron : voix grave, posée et amicale.",
    },
    "merchant": {
        "voice": "fr-FR-RemyMultilingualNeural",
        "rate": "+5%",
        "pitch": "+2Hz",
        "dsp": "none",
        "desc": "Marchand ambulant : dynamique et commerçant.",
    },
    "quest_giver": {
        "voice": "fr-FR-DeniseNeural",
        "rate": "-3%",
        "pitch": "+0Hz",
        "dsp": "none",
        "desc": "Donneur de quêtes : élocution claire et mystérieuse.",
    },
    "droid_security": {
        "voice": "fr-FR-HenriNeural",
        "rate": "-5%",
        "pitch": "+10Hz",
        "dsp": "radio_droid",
        "desc": "Droïde de sécurité / Garde : voix métallique et filtrée passe-bande.",
    },
    "apprentice": {
        "voice": "fr-FR-EloiseNeural",
        "rate": "+4%",
        "pitch": "+5Hz",
        "dsp": "none",
        "desc": "Apprenti / Jeune éclaireur : curieux et alerte.",
    },
}


def apply_dsp_filters(input_wav: Path, output_ogg: Path, dsp_profile: str) -> bool:
    """Convertit en OGG Vorbis haute compatibilité Godot 4 et applique les filtres DSP."""
    filters = []
    if dsp_profile == "radio_droid":
        # Filtre passe-bande radio + saturation métallique légère
        filters.append("bandpass=frequency=1500:width_type=h:width=1200,volume=1.4,acompressor=threshold=0.1:ratio=5")
    elif dsp_profile == "warm":
        # Bass boost doux pour voix de tavernier/forgeron
        filters.append("bass=g=4:f=120")

    cmd = ["ffmpeg", "-y", "-i", str(input_wav)]
    if filters:
        cmd.extend(["-af", ",".join(filters)])
    cmd.extend(["-c:a", "libvorbis", "-q:a", "4", str(output_ogg)])

    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return res.returncode == 0


async def synthesize_speech(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    temp_wav: Path,
) -> bool:
    """Appelle edge_tts pour générer le stream audio brut."""
    try:
        import edge_tts  # type: ignore

        communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
        await communicate.save(str(temp_wav))
        return True
    except Exception as e:
        sys.stderr.write(f"[Gladys VoiceBaker] Erreur edge-tts: {e}\n")
        return False


def bake_voice(
    dialogue_id: str,
    text: str,
    archetype_key: str = "merchant",
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Génère l'audio .ogg et le manifest .json pour Godot 4."""
    if output_dir is None:
        output_dir = DEFAULT_OUTPUT_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    arch = ARCHETYPES.get(archetype_key, ARCHETYPES["merchant"])
    temp_mp3 = output_dir / f"{dialogue_id}_temp.mp3"
    final_ogg = output_dir / f"{dialogue_id}.ogg"
    manifest_json = output_dir / f"{dialogue_id}.json"

    # 1. Synthèse vocale
    success = asyncio.run(
        synthesize_speech(
            text=text,
            voice=arch["voice"],
            rate=arch["rate"],
            pitch=arch["pitch"],
            temp_wav=temp_mp3,
        )
    )

    if not success or not temp_mp3.exists():
        return {"success": False, "error": "Échec de synthèse vocale."}

    # 2. Conversion & DSP via ffmpeg
    dsp_success = apply_dsp_filters(temp_mp3, final_ogg, arch["dsp"])
    if temp_mp3.exists():
        temp_mp3.unlink()

    if not dsp_success or not final_ogg.exists():
        return {"success": False, "error": "Échec conversion OGG/ffmpeg."}

    # 3. Calcul de la durée via ffprobe
    duration = 0.0
    try:
        probe_cmd = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(final_ogg)
        ]
        duration_res = subprocess.run(probe_cmd, capture_output=True, text=True)
        duration = float(duration_res.stdout.strip())
    except Exception:
        pass

    # 4. Manifest JSON pour Godot 4
    metadata = {
        "dialogue_id": dialogue_id,
        "text": text,
        "archetype": archetype_key,
        "voice": arch["voice"],
        "dsp": arch["dsp"],
        "audio_file": final_ogg.name,
        "duration_seconds": round(duration, 2),
        "godot_resource_path": f"res://assets/audio/voices/{final_ogg.name}",
    }

    with open(manifest_json, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, ensure_ascii=False)

    return {
        "success": True,
        "dialogue_id": dialogue_id,
        "ogg_path": str(final_ogg),
        "manifest_path": str(manifest_json),
        "duration": round(duration, 2),
        "archetype": archetype_key,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Gladys Voice Baker pour PNJ MMO & Lia")
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    # Subcommand: bake
    p_bake = subparsers.add_parser("bake", help="Génère une réplique audio pour un PNJ ou Lia")
    p_bake.add_argument("--id", required=True, help="Identifiant du dialogue (ex: pnj_forgeron_01)")
    p_bake.add_argument("--archetype", choices=list(ARCHETYPES.keys()), default="merchant")
    p_bake.add_argument("--text", required=True, help="Texte de la réplique à synthétiser")
    p_bake.add_argument("--out", type=Path, default=DEFAULT_OUTPUT_DIR, help="Dossier de sortie")

    # Subcommand: list-archetypes
    subparsers.add_parser("list-archetypes", help="Affiche les archétypes vocaux disponibles")

    args = parser.parse_args()

    if args.cmd == "list-archetypes":
        print("=== [Gladys Voice Baker] Archétypes Vocaux Disponibles ===")
        for key, info in ARCHETYPES.items():
            print(f"- **{key}** : {info['desc']} (Voix: {info['voice']}, DSP: {info['dsp']})")
        return 0

    elif args.cmd == "bake":
        print(f"=== [Gladys Voice Baker] Génération de la réplique '{args.id}' [{args.archetype}] ===")
        res = bake_voice(args.id, args.text, args.archetype, args.out)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("success") else 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
