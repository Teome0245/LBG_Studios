---
name: gladys-public-apis
description: Connecteur d'APIs publiques gratuites 0€ pour Gladys et Lia. Récupère la météo mondiale et désertique Scrapaltai (Open-Meteo), les actus officielles Godot Engine RSS, et la télémétrie spatiale sans aucune clé d'API.
inputs:
  action: (str) Commande à exécuter (weather, godot, space)
  city: (str, optionnel) Ville/Région pour la météo (paris, lyon, scrapaltai, lost_heaven)
  limit: (int, optionnel) Nombre d'actualités
commands:
  run: tools/gladys_public_apis.py
---

# Skill Gladys : APIs Publiques Gratuites (0€ Cloud)

## Rôle et Contexte
Fournit à Gladys et à son incarnation Lia un flux continu de données réelles sans aucune dépendance d'API propriétaire payante :
- Météo réelle géolocalisée (Open-Meteo) utilisable pour le briefing matinal de Lia ou pour dynamiser les tempêtes de sable de *Scrapaltai*.
- Flux RSS officiel de veille technique Godot Engine.
- Télémétrie spatiale en temps réel.

## Commandes CLI
```bash
# Météo Scrapaltai / Tataouine
python3 tools/gladys_public_apis.py weather --city scrapaltai

# Météo réelle poste
python3 tools/gladys_public_apis.py weather --city paris

# Veille technique Godot Engine
python3 tools/gladys_public_apis.py godot --limit 3
```

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `python3 tools/gladys_public_apis.py weather --city paris`
- Critères de fin observables : code retour `0`, payload exploitable (température/conditions ou flux RSS Godot non vide) sans clé API payante.
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` ou `tools/gladys_public_apis.py` (jamais le prompt système global).
