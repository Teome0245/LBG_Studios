---
name: ruff-pytest-preflight
description: Contrôle qualité avant commit sur LBG_Studios (ruff + pytest ciblé par package via venv cortex, sans collision d'imports).
student: gladys_110
version: 3
triggers: [ruff, pytest, preflight, avant commit, lint python, tests unitaires, ci locale]
---

# Preflight Ruff + Pytest LBG Studios

- **Modèle cible (0 €)** : `gladys_110`
- **Mode d'essai** : `repo_readonly`
- **Version** : `v3`

## Prompt de référence

Explique la procédure exacte de preflight Python (lint + tests par package) sur LBG_Studios avant commit, en utilisant le venv `packages/cortex/.venv` et sans déclencher les collisions d'import de `packages/cortex`.

## Étapes exactes

1. Exécuter `git status --short` pour identifier uniquement les fichiers Python modifiés et ne jamais toucher aux fichiers hors périmètre.
2. Lancer `packages/cortex/.venv/bin/ruff check` sur les fichiers modifiés (ou `packages/cortex/.venv/bin/ruff check .` si le lot est transverse) — `ruff` n'est pas forcément dans le PATH système.
3. Lancer `pytest` strictement par package avec le venv cortex : `packages/cortex/.venv/bin/python -m pytest tools/tests -q`, `packages/cortex/.venv/bin/python -m pytest packages/cortex/compagnon_ui/server_overlay/tests/<test>.py -q`, et `cd packages/cortex && .venv/bin/python -m pytest backend/tests -q` (ne JAMAIS lancer `pytest` directement à la racine de `packages/cortex`).
4. Résumer factuellement en ≤ 8 lignes sans inventer de compteurs : statut ruff, compteurs passés/échoués exacts issus des sorties réelles, fichiers ou suites non vérifiés.

## Pièges à éviter

- Ne jamais supposer que `ruff` ou `pytest` sont installés dans le PATH global : utiliser `packages/cortex/.venv/bin/ruff` et `packages/cortex/.venv/bin/python -m pytest`.
- Ne jamais lancer `pytest` directement à la racine `packages/cortex` (collisions top-level `api`/`services`/`models`/`router` entre `backend` et `orchestrator`).
- Ne jamais annoncer un test comme vert (`✅`) sans l'avoir réellement exécuté via un outil.
- Ne pas modifier ni revert les fichiers déjà modifiés dans le working tree hors du mandat.
- Ne jamais lancer `claude` et `cline` simultanément sur `.110:8085` (slot CPU unique).

## Critères de qualité

- `must_contain:ruff`
- `must_contain:pytest`
- `must_contain:packages/cortex/.venv`
- `must_contain:backend/tests`
- `min_chars:160`

## Critère de preuve objectif

```bash
packages/cortex/.venv/bin/ruff check tools/gladys_skill_distiller.py
```

## Garde-fous LBG

- Zéro secret / clé API en clair dans les fichiers ou sorties.
- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).
- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
