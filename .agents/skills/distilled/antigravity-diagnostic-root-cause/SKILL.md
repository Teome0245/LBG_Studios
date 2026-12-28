---
name: antigravity-diagnostic-root-cause
description: Remonter à la vraie cause racine d'un bug, d'un crash CI ou d'une erreur d'import sur LBG_Studios sans jamais simuler de fichier non lu.
student: gladys_110
version: 3
triggers: [cause racine, root cause, diagnostic, bug, erreur, regression, pourquoi, casse, echec, crash]
---

# Diagnostic Cause Racine (Méthode Antigravity)

- **Modèle cible (0 €)** : `gladys_110`
- **Mode d'essai** : `repo_readonly`
- **Version** : `v3`

## Prompt de référence

Décris la méthodologie Antigravity de diagnostic cause racine pour une panne ou un échec CI/import sur LBG_Studios (`overlay.map`, GitHub Actions, workers `.143`/`.100`/`.246`) sans jamais simuler un contenu de fichier ou de log non fourni.

## Étapes exactes

1. Localiser exactement le symptôme avant toute hypothèse : traceback, code HTTP, fichier/ligne, ou pour une panne CI GitHub Actions exécuter `gh run view <id> --log-failed`.
2. Lire réellement les fichiers source concernés avec un outil de lecture ; si aucun fichier/log n'est fourni, le signaler explicitement et demander les éléments manquants au lieu d'inventer.
3. Remonter à la cause racine (module absent de `overlay.map` au format tabulé `<source>\t<cible>`, thread SQLite `HubDbScript.shutdown_shared()` manquant, asset gitignoré absent en CI, divergence `.143` vs `.100` vs `.246`) au lieu d'appliquer un pansement silencieux.
4. Vérifier les effets de bord et dépendances croisées (tests unitaires impactés, workers distants, règles O1/O2/O3).
5. Proposer un correctif minimal et chirurgical accompagné d'une commande de preuve objective avant/après.

## Pièges à éviter

- Zéro hallucination : ne jamais inventer de fichier, JSON, route ou log qui n'a pas été réellement lu.
- Ne jamais confondre le format réel tabulé de `packages/cortex/compagnon_ui/server_overlay/overlay.map` (`<source>\t<cible>`) avec du JSON ou du JS.
- Ne jamais masquer un bug avec un `try/except` silencieux.

## Critères de qualité

- `must_contain:cause racine`
- `must_contain:overlay.map`
- `must_contain:gh run view`
- `must_contain:tabule`
- `min_chars:220`

## Critère de preuve objectif

```bash
true
```

## Garde-fous LBG

- Zéro secret / clé API en clair dans les fichiers ou sorties.
- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).
- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
