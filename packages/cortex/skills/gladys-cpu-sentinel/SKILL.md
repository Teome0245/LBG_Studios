---
name: gladys-cpu-sentinel
description: Sentinelle d'inférence CPU et Safe-Mode pour Gladys et Lia. Assure la continuité de service sans GPU en s'appuyant sur les modèles MoE légers (.110 / .111) et une bascule déterministe autonome.
inputs:
  action: (str) Commande (status, ask)
  prompt: (str, optionnel) Requête à adresser
  light: (bool, optionnel) Forcer le passage sur le nœud léger 0.8B
commands:
  run: tools/gladys_cpu_sentinel.py
---

# Skill Gladys : Sentinelle CPU & Safe-Mode Sans GPU (0€ Cloud)

## Rôle et Contexte
Garantit que Gladys et Lia ne tombent jamais dans le silence, même si les GPU sont monopolisés par des rendus vidéo 3D/SVD ou éteints.
Le skill interroge les modèles MoE CPU / quantifiés (`.110` Qwen 30B MoE ou `.111` 0.8B) et bascule sur un mode sentinelle déterministe local en cas de rupture de réseau.

## Utilisation CLI
```bash
# Vérifier l'état des centres neuraux CPU
python3 tools/gladys_cpu_sentinel.py status

# Poser une question rapide à Gladys en mode CPU léger
python3 tools/gladys_cpu_sentinel.py ask "Rapport d'état des organes vitaux" --light
```

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `python3 tools/gladys_cpu_sentinel.py status`
- Critères de fin observables : code retour `0`, réponse JSON/texte lisible indiquant l'état des nœuds CPU locaux (`.110` / `.111`) et l'absence de timeout silencieux.
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` ou `tools/gladys_cpu_sentinel.py` (jamais le prompt système global).
