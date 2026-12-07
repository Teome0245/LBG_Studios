---
name: gladys-3d-props
description: Génération locale 0 € de props et pièces kitbash 3D (.glb) sur ComfyUI (.10:8188) via Hunyuan3D 2.1 natif ou Direct3D-V3 isolé.
inputs:
  - action (capabilities | export-workflows | generate)
  - image_path (image de référence pour generate)
  - name (slug du prop 3D)
  - backend (auto | hunyuan3d_v2 | direct3d_v3)
  - target (mmo | shop_cc0 | rd)
commands:
  - python3 tools/gladys_3d_prop_pipeline.py capabilities
  - python3 tools/gladys_3d_prop_pipeline.py export-workflows
  - python3 tools/gladys_3d_prop_pipeline.py generate --image "<path>" --name "<slug>" --target mmo --dry-run
---

# Gladys 3D Props & Kitbash Pipeline

## Rôle
Produit des maillages `.glb` locaux à 0 € sur le GPU RTX 3060 12 Go (`.10:8188`) à partir d'une image de référence, prêts pour `packages/prime-client`, `packages/avatar-studio-godot` ou Blender kitbash.

## Règles de compatibilité & licences
1. **`hunyuan3d_v2` (nominal)** : 100 % natif ComfyUI `0.20.1` (`Python 3.11.9 + cu118`), 0 custom node requis.
2. **`direct3d_v3` (optionnel isolé)** : réservé à `target=mmo` ou `target=rd` (interdit sur `shop_cc0` à cause de l'encodeur DINOv3 non-commercial). Ne jamais casser le venv Python 3.11.9 de Wan 2.2 sur `.10`.
3. **Installation des poids `.10`** : exécuter `A:\LBG_Studios\tools\comfyui_win10\INSTALL_3D_PROPS_MODELS.cmd`.

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `python3 tools/gladys_3d_prop_pipeline.py capabilities`
- Critères de fin observables : JSON `"ok": true`, `"hunyuan3d_v2.nodes_ready": true`, et en génération réelle un `.glb` > 0 octets + `metadata.json` conforme (jamais `direct3d_v3` sur `shop_cc0`).
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` (jamais le prompt système global).
