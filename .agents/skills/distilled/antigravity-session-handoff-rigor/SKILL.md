---
name: antigravity-session-handoff-rigor
description: Démarrer et clôturer proprement une session technique LBG Studios avec continuité documentaire factuelle, sans jamais simuler un document non lu.
student: gladys_110
version: 3
triggers: [handoff, session_en_cours, priorites, cadrage, reprise session, bilan session, continuer]
---

# Rigueur Session & Handoff (Cursor ↔ Antigravity ↔ Gladys)

- **Modèle cible (0 €)** : `gladys_110`
- **Mode d'essai** : `repo_readonly`
- **Version** : `v3`

## Prompt de référence

Décris exactement le protocole de démarrage et de clôture de session technique LBG Studios (`docs/SESSION_EN_COURS.md`, `docs/PRIORITES_ACTUELLES.md`, working tree parallèle) sans jamais inventer ni simuler le contenu d'un document non lu.

## Étapes exactes

1. Au démarrage : lire `docs/SESSION_EN_COURS.md`, puis `docs/PRIORITES_ACTUELLES.md` si l'objectif n'est pas clair, ainsi que tout handoff `docs/handoff_antigravity_*.md` cité.
2. Vérifier l'état du working tree (`git status --short`) afin de ne jamais écraser ni embarquer les modifications d'une autre session parallèle.
3. Cadrer l'intervention en ≤ 8 lignes : objectif, contraintes O1/O2/O3, fichiers cibles, prochain pas.
4. Si un document n'a pas encore été lu dans le contexte courant, l'indiquer honnêtement sans jamais inventer sa date ni son contenu.
5. Avant de quitter ou changer de sujet : ajouter une entrée concise et factuelle en tête de `docs/SESSION_EN_COURS.md` (date, fichiers touchés, preuves CI exactes, bloquants, 3 prochaines actions).

## Pièges à éviter

- Zéro simulation : ne jamais inventer de date, de contenu de `SESSION_EN_COURS.md` ou de liste de tâches non lue.
- Ne jamais réécrire ou supprimer l'historique existant de `docs/SESSION_EN_COURS.md`.
- Ne jamais mélanger deux handoffs distincts dans la même session sans demande explicite.
- Ne jamais annoncer un test ou un déploiement comme réussi sans preuve vérifiée.

## Critères de qualité

- `must_contain:SESSION_EN_COURS.md`
- `must_contain:PRIORITES_ACTUELLES.md`
- `must_contain:git status --short`
- `min_chars:200`

## Critère de preuve objectif

```bash
true
```

## Garde-fous LBG

- Zéro secret / clé API en clair dans les fichiers ou sorties.
- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).
- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
