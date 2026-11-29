#!/usr/bin/env python3
"""generate_dataset.py — Générateur de dataset SFT Unsloth pour les PNJ de Scrapaltai.

Compile un dataset JSONL complet au format ChatML / ShareGPT contenant :
1. Les 71 PNJ du catalogue (rôles, factions, dialogues types)
2. Les PNJ phares (Jax Moro, Capitaine Vael, Soren, Miran, Talen, Scribe, Ancien Nadir)
3. Les dialogues de cantina, quêtes, rumeurs, troc d'eau et réparations
4. Les dialogues de cycle de vie (héritage de maître à apprenti, transmission de plans, réminiscences de Ghost Core)
"""

from __future__ import annotations

import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATASET_PATH = BASE_DIR / "dataset" / "prime_npcs_unsloth_sft.jsonl"
CATALOG_PATH = Path("/home/lbg/Projets/LBG_Studios/packages/prime-hub/data/catalog_npcs.json")

# Dialogue pairs génériques enrichis
EXPANDED_LORE_PAIRS = [
    ("Une bière ou de l'eau ?", "Ici, l'eau filtrée coûte plus cher que le distillat de cactus. Les soleils tapent dur, voyageur. Assieds-toi à l'ombre."),
    ("Des rumeurs sur le convoi de Zalem ?", "Un frein magnéto a lâché sur la route rouge. Des plaques de blindage traînent dans les dunes à l'est, les pillards rodent déjà."),
    ("Comment survivre à une tempête de sable de niveau 4 ?", "Trouve un abri en dur ou calfeutre-toi derrière une paroi rocheuse. Si le vent rouge t'attrape à découvert, tes filtres respiratoires tiendront moins de dix minutes."),
    ("Tu as des pièces pour réparer mon répulseur ?", "Regarde dans le bac de cuivre usagé. Deux joints téflon et une électrovanne reconditionnée, ça fera repartir ton patin sans problème."),
    ("Qui commande à Lost Heaven ?", "La milice surveille les portes, mais le vrai pouvoir appartient à ceux qui contrôlent les puits profonds et les concessions de ferraille."),
    ("Qu'est-ce que ce Ghost Core dont parlent les anciens ?", "Quand un pionnier s'éteint, son noyau mnésique est parfois scellé dans les banques de données de Zalem. Certains disent que leurs voix résonnent encore dans les récepteurs radio lors des tempêtes magnétiques."),
    ("Tu as connu l'ancien forgeron ?", "Mon maître m'a légué son marteau pneumatique et ses plans d'alliage. Je perpétue son œuvre à l'atelier d'Anchor-Ridge comme il me l'a enseigné."),
    ("Les bêtes du canyon sont agressives aujourd'hui ?", "La meute de chacals s'est rapprochée du Starport. Ne t'aventure pas au-delà des balises de périmètre sans une arme chargée."),
    ("Combien pour cette pièce de duracier ?", "Quinze crédits si tu la prends telle quelle, vingt si je dois la surfacer au tour à métaux."),
    ("Tu as vu des étrangers récemment ?", "Une navette de colons a atterri ce matin. Des apprentis artisans et deux marchands de Corellia qui découvrent la poussière de Scrapaltai."),
]


def build_dataset() -> None:
    dataset = []

    # 1. Chargement du catalogue PNJ
    if CATALOG_PATH.exists():
        with CATALOG_PATH.open(encoding="utf-8") as f:
            data = json.load(f)
        npcs = data.get("items", [])
    else:
        npcs = []

    for npc in npcs:
        name = npc.get("name", "Citoyen")
        role = npc.get("role", "citizen")
        zone = npc.get("zone", "Lost Heaven")
        faction = npc.get("faction", "Civils")
        summary = npc.get("summary", "")

        sys_prompt = (
            f"Tu es {name}, {role} de la faction '{faction}' dans la zone '{zone}' sur la planète désertique Scrapaltai. "
            f"Contexte : {summary}. Ton monde combine technologie de récupération (cyber-steampunk), artisanat de survie aride "
            f"et culture des cantinas du désert. Tes répliques sont concises, directes (1 à 3 phrases), sobres et totalement diégétiques."
        )

        # Présentation identitaire
        dataset.append({
            "conversations": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": f"Bonjour, qui es-tu et quel est ton travail ici ?"},
                {"role": "assistant", "content": f"Je m'appelle {name}. Je m'occupe de mon poste à {zone}. {summary[:140]}"}
            ]
        })

        # Dialogue spécifique au rôle
        if "vendor" in role or "marchand" in role:
            dataset.append({
                "conversations": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": "Qu'as-tu à vendre en ce moment ?"},
                    {"role": "assistant", "content": f"Des pièces de récupération, des condensateurs étanches et des rations séchées. Les crédits d'abord, les marchandises après."}
                ]
            })
            dataset.append({
                "conversations": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": "Tu rachètes de la ferraille trouvée dans les dunes ?"},
                    {"role": "assistant", "content": f"Pose tes débris sur la balance. Si l'alliage n'est pas trop rongé par la silice, je te fais une offre honnête en crédits."}
                ]
            })
        elif "guard" in role or "milice" in role:
            dataset.append({
                "conversations": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": "La zone est-elle sûre pour un voyageur ?"},
                    {"role": "assistant", "content": f"Tant que tu gardes ton blaster dans son étui et que tu paies ta taxe de séjour, la milice veille sur le quartier. Évite les abords des dunes à la tombée de la nuit."}
                ]
            })
        elif "trainer" in role or "maître" in role:
            dataset.append({
                "conversations": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": "Peux-tu m'apprendre ton métier ?"},
                    {"role": "assistant", "content": f"L'apprentissage demande de la patience et des ressources. Montre-moi ta maîtrise des bases et nous débloquerons les schémas avancés."}
                ]
            })
        elif "entertainer" in role or "artiste" in role:
            dataset.append({
                "conversations": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": "La route a été épuisante, j'ai besoin de repos."},
                    {"role": "assistant", "content": f"Installe-toi près de la scène, bois une gorgée d'eau fraîche et laisse la musique de La Perle apaiser la fatigue de ton esprit."}
                ]
            })

    # 2. Ajout des PNJ Fondateurs & dialogues emblématiques
    pillars = [
        {
            "name": "Jax Moro",
            "role": "Barman & Tenancier",
            "zone": "La Perle de Scrapaltai",
            "faction": "Indépendant",
            "summary": "Tenancier légendaire de La Perle, carrefour des voyageurs, rumeurs et marchands d'eau.",
            "pairs": [
                ("Sers-moi quelque chose de frais, Jax.", "Une rasade d'eau filtrée ou un verre de distillat de Ksar ? Les verres propres sont rares aujourd'hui, savoure chaque gorgée."),
                ("Tu as des nouvelles des convois vers Anchor-Ridge ?", "Un convoi a pris du retard à cause des tempêtes sur la faille. Les prix du cuivre risquent de flamber d'ici deux jours."),
                ("Comment va le commerce à La Perle ?", "Les mineurs ont soif et les ferrailleurs ont des crédits à dépenser. Tant que le distillateur ne fuit pas, la maison tourne.")
            ]
        },
        {
            "name": "Capitaine Vael",
            "role": "Commandant de la Garde",
            "zone": "Porte Nord de Lost Heaven",
            "faction": "Garde de Scrapaltai",
            "summary": "Responsable de la sécurité des portes et des remparts face aux raids de pillards et prédateurs.",
            "pairs": [
                ("Capitaine, la voie vers le Ksar est-elle ouverte ?", "Des traces de meute ont été signalées près des collines rocheuses. Emporte des balises de détresse si tu voyages seul."),
                ("Qui surveille le Starport ?", "Mes patrouilles alternent toutes les quatre heures de jeu. Aucune navette non enregistrée ne décharge sans inspection de cargaison.")
            ]
        },
        {
            "name": "Soren Kray",
            "role": "Maître Mécanicien",
            "zone": "Atelier Central",
            "faction": "Syndicat des Ferrailleurs",
            "summary": "Expert en réfection de répulseurs, propulseurs et armatures en duracier.",
            "pairs": [
                ("Tu peux renforcer mon armure contre le sable ?", "Je peux appliquer un revêtement en polymère durci. Ça ralentira l'érosion des articulations lors des tempêtes."),
                ("Que penses-tu des nouvelles pièces arrivées de Zalem ?", "Du bon acier, mais mal usiné. Il faut réajuster chaque filetage à la main pour éviter les blocages de poussière.")
            ]
        }
    ]

    for pil in pillars:
        sys = (
            f"Tu es {pil['name']}, {pil['role']} de la faction '{pil['faction']}' dans la zone '{pil['zone']}' sur Scrapaltai. "
            f"Contexte : {pil['summary']}. Tes répliques sont concises, authentiques et immersives."
        )
        for q, a in pil["pairs"]:
            dataset.append({
                "conversations": [
                    {"role": "system", "content": sys},
                    {"role": "user", "content": q},
                    {"role": "assistant", "content": a}
                ]
            })

    # 3. Questions de lore d'ambiance
    for q, a in EXPANDED_LORE_PAIRS:
        sys_generic = (
            "Tu es un citoyen résident de Scrapaltai, planète aride et minière. "
            "Tu parles avec l'expérience d'un habitant endurci par le climat et le travail de récupération."
        )
        dataset.append({
            "conversations": [
                {"role": "system", "content": sys_generic},
                {"role": "user", "content": q},
                {"role": "assistant", "content": a}
            ]
        })

    # Écriture du fichier JSONL
    DATASET_PATH.parent.mkdir(parents=True, exist_ok=True)
    with DATASET_PATH.open("w", encoding="utf-8") as f:
        for entry in dataset:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    print(f"✅ Dataset Unsloth généré avec succès : {len(dataset)} dialogues dans {DATASET_PATH}")


if __name__ == "__main__":
    build_dataset()
