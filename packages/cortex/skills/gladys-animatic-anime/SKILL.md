---
name: gladys-animatic-anime
description: Chaînage Animatique 3D Godot (Movie Maker) vers Rendu Anime IA (Wan 2.1 VACE Canny sur .10:8188) avec fiche Storyboard & Direction Artistique.
inputs:
  stage: Décor Godot (villa_terrace, lounge_suite, cyber_viking, tech_stage...)
  avatar: Fichier VRM (Lia_NeonEcho.vrm, Compagnon.vrm...)
  preset: cyber_anime | ghibli_warm | noir_neon | viking_epic
  dry_run: Booléen (plan + storyboard sans lancer le rendu GPU)
commands:
  run: python3 tools/studio_content_engine/animatic_to_anime_pipeline.py --stage villa_terrace --preset cyber_anime --dry-run
---

# Skill Gladys : Pipeline Animatique 3D Godot → Rendu Anime IA

## Rôle & Méthode Studio
Sépare le **blocage spatial/mouvement** (animatique 3D propre et déterministe dans `packages/avatar-studio-godot/`) du **rendu artistique** (transfert de style `Wan 2.1 VACE Canny` via `gladys_cinematic_pipeline.py v2v`).

## Commandes CLI
```bash
# Plan + Storyboard DA sans rendu GPU
python3 tools/studio_content_engine/animatic_to_anime_pipeline.py --stage villa_terrace --preset cyber_anime --dry-run

# Pipeline complet (Godot Movie Maker -> Wan VACE .10:8188)
python3 tools/studio_content_engine/animatic_to_anime_pipeline.py --stage cyber_viking --avatar Compagnon.vrm --preset viking_epic --duration 5
```

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `python3 tools/studio_content_engine/animatic_to_anime_pipeline.py --preset cyber_anime --dry-run`
- Critères de fin observables : JSON `"ok": true`, présence de `storyboard_da.md` et en mode réel d'un MP4 `1080×1920` valide (`ffprobe` > 0 s).
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` (jamais le prompt système global).
