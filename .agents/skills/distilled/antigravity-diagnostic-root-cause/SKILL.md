---
name: antigravity-diagnostic-root-cause
description: Remonter à la vraie cause racine d'un bug ou d'une régression sur LBG_Studios avant tout correctif.
student: qwen3_110
version: 1
triggers: [cause racine, root cause, diagnostic, bug, erreur, regression, pourquoi, casse, echec, crash]
---

# Diagnostic Cause Racine (Méthode Antigravity)

- **Modèle cible (0 €)** : `qwen3_110`
- **Mode d'essai** : `repo_readonly`
- **Version** : `v1`

## Prompt de référence

Décris et applique la méthode de diagnostic cause racine LBG_Studios en inspectant réellement `packages/cortex/compagnon_ui/server_overlay/overlay.map` et `tools/gladys_skill_distiller.py` (mode lecture seule) : comment identifier une panne d'import ou de régression sans pansement ?

## Étapes exactes

1. Reproduire ou localiser exactement le symptôme (log, traceback, code HTTP, fichier et ligne précise) sans jamais supposer.
2. Lire les fichiers source réellement concernés (`Read` / `Grep` / `Glob`) avant de formuler la moindre hypothèse.
3. Remonter à la cause racine (import manquant, contrat API/JSON désaligné, chemin, `overlay.map` incomplet, divergence `.143` vs `.100` vs `.246`) au lieu de masquer le symptôme par un `try/except` silencieux.
4. Vérifier les effets de bord et dépendances croisées (tests unitaires impactés, modules listés dans `overlay.map`, workers distants).
5. Proposer un plan de correction minimal et chirurgical avec une commande de preuve objective avant/après.

## Pièges à éviter

- Ne jamais inventer un nom de fichier, de fonction ou de route sans l'avoir lu dans le dépôt.
- Toujours vérifier si un module ajouté dans `packages/cortex/compagnon_ui/server_overlay/` est bien inscrit dans `overlay.map` (sinon crash d'import sur CT `.100`).
- Ne jamais appliquer un pansement silencieux qui cache l'erreur d'origine.

## Critères de qualité

- `must_contain:cause racine`
- `must_contain:overlay.map`
- `min_chars:200`

## Critère de preuve objectif

```bash
true
```

## Garde-fous LBG

- Zéro secret / clé API en clair dans les fichiers ou sorties.
- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).
- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
