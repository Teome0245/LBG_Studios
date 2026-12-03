---
name: gladys-cinematic-pipeline
description: Pipeline de production vidéo IA multi-backend (Wan VACE multi-références, LTX-2 vidéo+audio natif, fallback SVD-XT) sur RTX 3060 12 Go (.10:8188). Alternative 100 % locale 0 € à MAGI-2 / Seedance 2.5.
inputs:
  cmd: (str) Commande (status, capabilities, generate, render, export-templates)
  backend: (str, optionnel) auto | wan_vace | ltx2 | svd_xt
  prompt: (str, optionnel) Prompt cinématique pour generate
  ref_image: (str, optionnel) Chemin vers reference_sheet_4views.png ou miniature
  ref_video: (str, optionnel) Chemin vers turntable_360_split.mp4
commands:
  run: tools/gladys_cinematic_pipeline.py
---

# Skill Gladys : Pipeline Cinématique Vidéo IA V2 (Wan VACE + LTX-2 sur RTX 3060)

## Rôle et Contexte
Gladys orchestre la production de clips vidéo IA cohérents à **0 €** sur la RTX 3060 (12 Go, `192.168.0.10:8188`) :
- **Wan 2.1/2.2 VACE (`wan_vace`)** : multi-références d'images et de vidéos (alimenté directement par les `reference_sheet_4views.png` et `turntable_360_split.mp4` de l'Usine Blender) — alternative locale gratuite à MAGI-2 / Seedance 2.5.
- **LTX-2 / LTX-Video (`ltx2`)** : génération vidéo + audio synchronisé optimisée pour 12 Go VRAM.
- **SVD-XT (`svd_xt`)** : fallback historique.

## Utilisation CLI
```bash
# Diagnostic live des moteurs installés sur ComfyUI .10:8188 + guide d'installation si manquant
python3 tools/gladys_cinematic_pipeline.py capabilities

# Générer un clip multi-références Wan VACE depuis un avatar Blender 360°
python3 tools/gladys_cinematic_pipeline.py generate \
  --backend wan_vace \
  --prompt "Nova Valkyrie walking in a cyberpunk neon corridor, smooth camera" \
  --ref-image tools/studio_content_engine/output/vrm_factory/LBG_Nova_Valkyrie/reference_sheet_4views.png \
  --ref-video tools/studio_content_engine/output/vrm_factory/LBG_Nova_Valkyrie/turntable_360_split.mp4
```
