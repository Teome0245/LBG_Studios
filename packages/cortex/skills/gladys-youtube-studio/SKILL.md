---
name: gladys-youtube-studio
description: Suite YouTube 100 % locale (0 € Cloud) pour Gladys : chasse aux outliers x3 (/yt-viral), 21 formules de hooks + scorer (/yt-script), audit packaging Triforce (/yt-package), analyse rétention CSV (/yt-retention), planning mensuel (/yt-plan) et micro-sketches 25s sans dialogue (8 plans + twist + SFX + ComfyUI Wan VACE/LTX-2).
inputs:
  cmd: (str) scan | bend | audit | hooks | score-hook | retention | plan | micro-sketch
commands:
  run: tools/studio_content_engine/youtube_outliers_packaging.py
  micro_sketch: tools/studio_content_engine/micro_sketch_builder.py
---

# Skill Gladys : YouTube Studio & Micro-Sketches 25s (0 € Local)

Adaptation native et 100 % locale (via Gladys Turbo GPU `.10` + `yt-dlp`) des méthodes *youtube-agent-skill* (MIT) et du format viral international 25 s sans dialogue.

## Commandes CLI rapides
```bash
# 1. Lister les 21 formules de hooks ou générer 3 hooks scorés par Gladys
python3 tools/studio_content_engine/youtube_outliers_packaging.py hooks --topic "Serveur IA local à 150€" --count 3

# 2. Scorer un hook existant (/100 + durée orale estimée)
python3 tools/studio_content_engine/youtube_outliers_packaging.py score-hook --hook "..."

# 3. Analyser un export CSV de rétention YouTube Studio (/yt-retention)
python3 tools/studio_content_engine/youtube_outliers_packaging.py retention --csv export_retention.csv

# 4. Générer un planning éditorial réaliste sur 4 semaines (/yt-plan)
python3 tools/studio_content_engine/youtube_outliers_packaging.py plan --hours-per-week 4 --weeks 4

# 5. Produire un Micro-Sketch viral 25s sans dialogue (8 plans + 8 workflows Wan VACE/LTX-2)
python3 tools/studio_content_engine/micro_sketch_builder.py --preset scrapaltai_campfire --backend wan_vace
```

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `python3 tools/studio_content_engine/youtube_outliers_packaging.py score-hook --hook "0 € cloud : voici la mesure réelle."`
- Critères de fin observables : JSON valide avec score `/100`, grade et `storyboard_md` + 8 workflows JSON créés sur `micro_sketch_builder.py`.
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` (jamais le prompt système global).
