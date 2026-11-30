"""avatar_studio_manager.py — Gestionnaire d'Avatars Virtuels & Mise en Scène Studio.

Fournit l'API et la logique pour :
1. Charger, créer, dupliquer ("jouer avec la génétique") et sauvegarder les profils d'avatars (façon CAS Les Sims).
2. Attribuer des voix neurales (Edge TTS) distinctes avec personnalisation de pitch et débit.
3. Générer des samples audio de test de voix instantanés.
4. Préparer des mises en scène multi-avatars (Solo ou Duo Lia + Kaelen / Nyx) pour les vidéos longues et clips.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import sys
from pathlib import Path
from typing import Any

import httpx

CURRENT_DIR = Path(__file__).resolve().parent
ROSTER_FILE = CURRENT_DIR / "config" / "avatars_roster.json"
AVATARS_DIR = CURRENT_DIR / "assets" / "avatars"
ACCESSORIES_DIR = CURRENT_DIR / "assets" / "accessories"

logger = logging.getLogger("avatar_studio")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


FRENCH_NEURAL_VOICES = {
    "fr-FR-VivienneMultilingualNeural": {
        "label": "Vivienne (Lia)",
        "gender": "female",
        "style": "Dynamique, jeune femme pétillante, tonique et expressif",
    },
    "fr-FR-HenriNeural": {
        "label": "Henri (Kaelen)",
        "gender": "male",
        "style": "Grave, posé, rassurant, style ingénieur / documentaire",
    },
    "fr-FR-RemyMultilingualNeural": {
        "label": "Rémy",
        "gender": "male",
        "style": "Jeune homme moderne, dynamique, style YouTuber tech",
    },
    "fr-FR-DeniseNeural": {
        "label": "Denise (Nyx)",
        "gender": "female",
        "style": "Précise, professionnelle, mature, style journaliste / experte",
    },
    "fr-FR-EloiseNeural": {
        "label": "Éloïse (Mia)",
        "gender": "female",
        "style": "Douce, mélodieuse, émotionnelle, parfaite pour le chant",
    },
    "fr-FR-LucienMultilingualNeural": {
        "label": "Lucien",
        "gender": "male",
        "style": "Neutre, clair, fluide, idéal pour tutoriels et explications pas à pas",
    },
}

STUDIO_SETS = {
    "tech_stage": {
        "name": "Plateau TV Tech News",
        "description": "Plateau moderne avec grand écran LED 16:9, pupitre néon et éclairage studio bleu/cyan",
        "primary_color": "#00E5FF",
        "accent_color": "#FF007F",
    },
    "homelab_datacenter": {
        "name": "Datacenter & Homelab R720",
        "description": "Salle serveur avec baies 19\", LEDs d'activité clignotantes et ambiance ingénierie sombre",
        "primary_color": "#00FF66",
        "accent_color": "#0088FF",
    },
    "cyber_concert": {
        "name": "Scène de Concert Cyberpunk",
        "description": "Scène musicale avec volumétrie lumineuse, stroboscopes et retour scène géant",
        "primary_color": "#FF0055",
        "accent_color": "#9900FF",
    },
    "mmo_bridge": {
        "name": "Passerelle Spatiale & Hub MMO",
        "description": "Cockpit futuriste et passerelle de commandement pour les démos jeu et simulation",
        "primary_color": "#3399FF",
        "accent_color": "#FFCC00",
    },
}


def load_avatars_roster() -> list[dict[str, Any]]:
    """Charge le roster officiel des avatars depuis le fichier JSON."""
    if not ROSTER_FILE.exists():
        logger.warning("Fichier de roster introuvable : %s", ROSTER_FILE)
        return []
    try:
        with open(ROSTER_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get("avatars", [])
    except Exception as e:
        logger.error("Erreur lecture roster avatars : %s", e)
        return []


def save_avatars_roster(avatars: list[dict[str, Any]]) -> bool:
    """Sauvegarde le roster des avatars dans le fichier JSON."""
    try:
        ROSTER_FILE.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": "1.0",
            "description": "Roster officiel des avatars virtuels LBG Studios (Studio Content Engine & Compagnon)",
            "avatars": avatars,
        }
        with open(ROSTER_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        return True
    except Exception as e:
        logger.error("Erreur sauvegarde roster avatars : %s", e)
        return False


def get_avatar_by_id(avatar_id: str) -> dict[str, Any] | None:
    """Récupère la configuration d'un avatar par son ID."""
    avatars = load_avatars_roster()
    for av in avatars:
        if av.get("id") == avatar_id:
            return av
    return None


def clone_avatar_with_genetics(source_avatar_id: str, new_name: str, new_id: str | None = None) -> dict[str, Any] | None:
    """Duplique un avatar avec variation génétique (comme 'Jouer avec la génétique' dans Les Sims)."""
    source = get_avatar_by_id(source_avatar_id)
    if not source:
        return None

    gen_id = new_id or f"{source_avatar_id}_twin_{random.randint(100, 999)}"
    cloned = json.loads(json.dumps(source))  # Deep copy
    cloned["id"] = gen_id
    cloned["name"] = new_name
    cloned["role"] = f"Variant de {source['name']}"

    # Variation de taille (± 4%)
    h = cloned.get("appearance", {}).get("height_scale", 1.0)
    cloned["appearance"]["height_scale"] = round(h * random.uniform(0.96, 1.04), 2)

    # Variation de teintes (yeux, cheveux)
    hair_palettes = ["#00E5FF", "#9B59B6", "#FF4081", "#E67E22", "#2ECC71", "#F1C40F", "#E74C3C"]
    eyes_palettes = ["#00FFCC", "#3498DB", "#E91E63", "#F39C12", "#1ABC9C", "#9B59B6"]
    cloned["appearance"]["hair_color"] = random.choice(hair_palettes)
    cloned["appearance"]["eyes_color"] = random.choice(eyes_palettes)

    # Variation légère de tonalité de voix
    current_pitch = cloned.get("voice", {}).get("pitch", "+0Hz")
    try:
        val = int(current_pitch.replace("Hz", "").replace("+", ""))
        cloned["voice"]["pitch"] = f"{val + random.randint(-2, 2):+d}Hz"
    except Exception:
        cloned["voice"]["pitch"] = "+0Hz"

    avatars = load_avatars_roster()
    avatars.append(cloned)
    save_avatars_roster(avatars)
    logger.info("Nouvel avatar génétique créé avec succès : %s (ID: %s)", new_name, gen_id)
    return cloned


async def generate_voice_sample(voice_id: str, pitch: str = "+0Hz", rate: str = "+0%", out_path: Path | None = None) -> Path:
    """Génère un extrait audio de test pour une voix donnée via Edge-TTS."""
    import edge_tts

    sample_text = (
        "Bonjour ! Je suis prêt pour le prochain tournage sur le plateau LBG Studios. "
        "Tout le matériel est calibré et opérationnel."
    )
    target_path = out_path or (CURRENT_DIR / "output" / f"sample_{voice_id}.mp3")
    target_path.parent.mkdir(parents=True, exist_ok=True)

    comm = edge_tts.Communicate(sample_text, voice_id, pitch=pitch, rate=rate)
    await comm.save(str(target_path))
    return target_path


def list_available_vrm_models() -> list[str]:
    """Liste tous les modèles .vrm disponibles dans le dossier assets."""
    if not AVATARS_DIR.exists():
        return []
    return sorted([f.name for f in AVATARS_DIR.glob("*.vrm")])


def list_available_accessories() -> list[str]:
    """Liste tous les accessoires .glb disponibles dans le dossier assets."""
    if not ACCESSORIES_DIR.exists():
        return []
    return sorted([f.stem for f in ACCESSORIES_DIR.glob("*.glb")])


if __name__ == "__main__":
    roster = load_avatars_roster()
    print(f"=== ROSTER ACTUEL ({len(roster)} avatars) ===")
    for a in roster:
        print(f"- [{a['id']}] {a['name']} ({a['role']}) — Modèle: {a['vrm_model']} | Voix: {a['voice']['voice_id']}")

    print("\n=== MODÈLES VRM DISPONIBLES ===")
    for m in list_available_vrm_models():
        print(f"  * {m}")

    print("\n=== ACCESSOIRES 3D DISPONIBLES ===")
    for acc in list_available_accessories():
        print(f"  * {acc}")
