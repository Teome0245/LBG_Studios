---
name: antigravity-session-handoff-rigor
description: Démarrer et clôturer proprement une session technique LBG Studios avec continuité documentaire factuelle.
student: qwen3_110
version: 1
triggers: [handoff, session_en_cours, priorites, cadrage, reprise session, bilan session, continuer]
---

# Rigueur Session & Handoff (Cursor ↔ Antigravity ↔ Gladys)

- **Modèle cible (0 €)** : `qwen3_110`
- **Mode d'essai** : `repo_readonly`
- **Version** : `v1`

## Prompt de référence

Lis les premières lignes de `docs/SESSION_EN_COURS.md` et vérifie la présence de `docs/PRIORITES_ACTUELLES.md`. Décris exactement le protocole de démarrage et de clôture de session technique LBG Studios sans écraser les travaux parallèles.

## Étapes exactes

1. Au démarrage : lire `docs/SESSION_EN_COURS.md`, puis `docs/PRIORITES_ACTUELLES.md` si l'objectif n'est pas clair, et tout handoff `docs/handoff_antigravity_*.md` cité.
2. Vérifier l'état du working tree (`git status --short`) pour respecter les fichiers déjà modifiés par une autre session.
3. Cadrer l'intervention en ≤ 8 lignes : objectif, contraintes O1/O2/O3, fichiers cibles, prochain pas.
4. Avant de quitter ou changer de sujet : mettre à jour `docs/SESSION_EN_COURS.md` de façon factuelle (date, fichiers touchés, preuves CI exactes, bloquants, 3 prochaines actions).

## Pièges à éviter

- Ne jamais réécrire ou supprimer l'historique existant de `docs/SESSION_EN_COURS.md` : ajouter une entrée concise en tête de section.
- Ne jamais mélanger deux handoffs distincts dans la même session sans demande explicite.
- Ne jamais annoncer un test ou un déploiement comme fait sans preuve vérifiée.

## Critères de qualité

- `must_contain:SESSION_EN_COURS.md`
- `must_contain:PRIORITES_ACTUELLES.md`
- `min_chars:160`

## Critère de preuve objectif

```bash
true
```

## Garde-fous LBG

- Zéro secret / clé API en clair dans les fichiers ou sorties.
- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).
- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
