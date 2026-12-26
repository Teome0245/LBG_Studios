---
name: ruff-pytest-preflight
description: Contrôle qualité rapide avant commit sur LBG_Studios (ruff + pytest ciblé par package, sans collision d'imports).
student: qwen3_110
version: 1
---

# Preflight Ruff + Pytest LBG Studios

- **Modèle cible (0 €)** : `qwen3_110`
- **Version** : `v1`

## Prompt de référence

Vérifie rapidement le lint Python et les tests unitaires des fichiers modifiés dans LBG_Studios avant commit, sans déclencher les collisions d'import de `packages/cortex`.

## Étapes exactes

1. Exécuter `git status --short` pour lister uniquement les fichiers Python touchés.
2. Lancer `ruff check` sur les fichiers modifiés (ou `ruff check .` si le lot est transverse).
3. Lancer `pytest` **par package** : `tools/tests/` depuis la racine, `compagnon_ui/server_overlay/tests/` ciblé, et `cd packages/cortex && python -m pytest backend/tests` (jamais `pytest` à la racine de `packages/cortex`).
4. Résumer en ≤ 8 lignes : statut ruff, compteurs tests passés/échoués, fichiers non vérifiés.

## Pièges à éviter

- Ne jamais lancer `pytest` directement à la racine `packages/cortex` (collisions `api`/`services`/`models`/`router` entre `backend` et `orchestrator`).
- Ne pas toucher aux fichiers hors périmètre déjà modifiés dans le working tree.
- Ne jamais lancer `claude` et `cline` simultanément sur `.110:8085`.

## Critère de preuve objectif

```bash
ruff check . && python3 -m pytest tools/tests -q
```

## Garde-fous LBG

- Zéro secret / clé API en clair dans les fichiers ou sorties.
- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).
- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
