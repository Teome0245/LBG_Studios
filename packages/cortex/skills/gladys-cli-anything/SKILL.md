---
name: gladys-cli-anything
description: Pont isolé CLI-Anything / CLI-Hub (.143) pour piloter en `--json` les logiciels desktop open-source (LibreOffice, GIMP, Inkscape, FreeCAD, Audacity...) sans UIA fragile ni pollution des venvs Cortex.
inputs:
  action: status | list | search | install | run
  software: Nom du logiciel cible (ex: libreoffice, gimp, freecad)
  args: Liste d'arguments passés au harness `cli-anything-<software>`
commands:
  status: python3 tools/gladys_cli_anything.py status
  search: python3 tools/gladys_cli_anything.py search <query>
  install: python3 tools/gladys_cli_anything.py install <name>
  run: python3 tools/gladys_cli_anything.py run <software> -- --json ...
---

# Skill Gladys : CLI-Anything Bridge (`.143`)

## Rôle
Permet à Gladys et à Code Mode (`gladys.cli_anything(...)`) de découvrir, installer et automatiser en batch déterministe (`--json`) des logiciels desktop open-source via `cli-hub` dans un environnement isolé (`~/.local/share/lbg-cli-anything-venv`).

## Garde-fous LBG Studios
1. **Pipelines protégés** : `blender` et `comfyui` sont bloqués par défaut pour préserver nos pipelines dédiés (`blender_vrm_worker.py`, `gladys_cinematic_pipeline.py`, `gladys_3d_prop_pipeline.py`).
2. **Documents PC Windows (`.10`)** : continuer d'utiliser `pc_list_dir` / `pc_read_document` / `pc_write_document` (via `Agent_IA` `.10:5005`).
3. **Applications hôtes** : si un harness nécessite le binaire système (ex. `gimp` ou `freecad`), vérifier d'abord `host_apps` via `status`. `libreoffice` est déjà installé et opérationnel sur `.143`.

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `python3 tools/gladys_cli_anything.py status`
- Critères de fin observables : `"ok": true`, `"venv_exists": true`, `"libreoffice"` dans `installed_harnesses` et fichier produit non vide lors d'un `run`.
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` (jamais le prompt système global).
