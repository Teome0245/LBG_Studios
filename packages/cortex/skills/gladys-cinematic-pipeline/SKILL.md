---
name: gladys-cinematic-pipeline
description: Pipeline de production vidéo IA local 0 € V3 (Wan 2.2 TI2V 5B 24fps 9:16, Vitrine 10s avatar/produit, Wan 2.1 VACE multi-références, LTX-2) sur RTX 3060 12 Go (.10:8188).
inputs:
  cmd: (str) Commande (status, capabilities, generate, showcase-10s, render, export-templates)
  backend: (str, optionnel) auto | wan22_ti2v | wan_vace | ltx2 | svd_xt
  avatar: (str, optionnel) Nom dossier vrm_factory (ex: LBG_Nova_Valkyrie, Lia_NeonEcho)
  preset: (str, optionnel) avatar_boutique | product_fashion | cyber_hero
  prompt: (str, optionnel) Prompt cinématique pour generate
  ref_image: (str, optionnel) Chemin vers thumbnail.png, reference_sheet_4views.png ou photo produit
  ref_video: (str, optionnel) Chemin vers turntable_360_split.mp4
commands:
  run: tools/gladys_cinematic_pipeline.py
---

# Skill Gladys : Pipeline Cinématique Vidéo IA V3 (Wan 2.2 TI2V 5B + Vitrine 10s 9:16 + Wan VACE)

## Prérequis 1-clic sur le PC Windows (.10 RTX 3060 12 Go)
Double-cliquer sur **`A:\LBG_Studios\tools\comfyui_win10\INSTALL_WAN_MODELS.cmd`** pour télécharger avec reprise automatique les poids officiels Comfy-Org (0 custom node requis sur ComfyUI `0.20.1`, export MP4 H.264 natif) :
- **Wan 2.2 TI2V 5B** (`wan2.2_ti2v_5B_fp16.safetensors` chargé en `fp8_e4m3fn` + `wan2.2_vae.safetensors` + `umt5_xxl_fp8_e4m3fn_scaled.safetensors`) → 24 FPS natif, vertical `9:16`.
- **Wan 2.1 VACE 1.3B** (`wan2.1_vace_1.3B_fp16.safetensors` + `wan_2.1_vae.safetensors`) → multi-références 4 vues / micro-sketches 25 s.

## Utilisation CLI
```bash
# 1. Diagnostic live des nœuds ET des poids installés sur ComfyUI .10:8188
python3 tools/gladys_cinematic_pipeline.py capabilities

# 2. Vitrine TikTok/Shorts 10s 9:16 d'un avatar 3D boutique (2x5s enchaînés + assemblage 1080x1920 + file promo)
python3 tools/gladys_cinematic_pipeline.py showcase-10s \
  --avatar LBG_Nova_Valkyrie --preset avatar_boutique --queue-promo

# 3. Vitrine 10s 9:16 sur une photo produit / tenue
python3 tools/gladys_cinematic_pipeline.py showcase-10s \
  --image chemin/vers/photo.png --subject "model wearing cyber streetwear jacket" --preset product_fashion

# 4. Clip multi-références Wan VACE depuis un avatar Blender 360°
python3 tools/gladys_cinematic_pipeline.py generate \
  --backend wan_vace \
  --prompt "Nova Valkyrie walking in a cyberpunk neon corridor, smooth camera" \
  --ref-image tools/studio_content_engine/output/vrm_factory/LBG_Nova_Valkyrie/reference_sheet_4views.png \
  --ref-video tools/studio_content_engine/output/vrm_factory/LBG_Nova_Valkyrie/turntable_360_split.mp4
```

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `python3 tools/gladys_cinematic_pipeline.py capabilities`
- Critères de fin observables : `online: true`, `ready_backends` renseigné (`wan22_ti2v` / `wan_vace`), et MP4 final lisible (`ffprobe` > 0 s, audio conservé sur `v2v`).
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` (jamais le prompt système global).
