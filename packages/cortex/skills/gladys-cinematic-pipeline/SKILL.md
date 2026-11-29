---
name: gladys-cinematic-pipeline
description: Pipeline de production vidéo IA et cinématiques pour Gladys et le MMO. Pilote ComfyUI et la RTX 3060 (12 Go) sur le LAN (.10:8188) pour le rendu I2V SVD-XT haute vitesse.
inputs:
  cmd: (str) Commande (status, render)
  workflow: (str, optionnel) Chemin vers le workflow JSON ComfyUI
commands:
  run: tools/gladys_cinematic_pipeline.py
---

# Skill Gladys : Pipeline Cinématique Vidéo IA (RTX 3060 LAN)

## Rôle et Contexte
Gladys orchestre la production d'animations vidéo courtes pour son incarnation Lia et les cinématiques du MMO *Scrapaltai* / *Lost Heaven* via l'accélérateur GPU NVIDIA RTX 3060 (12 Go) hébergé sur le poste Teome (`192.168.0.10:8188`).

## Vitesse & Benchmark Validé
- **Sur GTX 1050 Ti (4 Go lowvram)** : 18 heures 41 minutes.
- **Sur RTX 3060 (12 Go)** : **4 minutes 42 secondes (gain de 240x)**.

## Utilisation CLI
```bash
# Vérifier l'état de la VRAM RTX 3060 et de la file d'attente
python3 tools/gladys_cinematic_pipeline.py status

# Lancer un rendu SVD-XT pour animer Lia
python3 tools/gladys_cinematic_pipeline.py render \
  --workflow packages/cortex/compagnon_ui/public/vrm/lia_svd_rtx3060_workflow.json
```
