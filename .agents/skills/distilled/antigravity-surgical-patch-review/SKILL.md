---
name: antigravity-surgical-patch-review
description: Auditer un patch ou module LBG_Studios : robustesse, sécurité, canons O1/O2/O3, zéro mutation dure LLM et CI.
student: qwen3_110
version: 1
triggers: [revue, review, git diff, audit code, patch, securite, qualite, refactor, gatekeeper]
---

# Revue Critique & Gatekeeper Patch (Méthode Antigravity)

- **Modèle cible (0 €)** : `qwen3_110`
- **Mode d'essai** : `repo_readonly`
- **Version** : `v1`

## Prompt de référence

Effectue une revue critique de qualité (lecture seule) des garde-fous de sécurité et des canons LBG dans `tools/gladys_skill_distiller.py` et `AGENTS.md`. Fournis une checklist concrète et les points de contrôle obligatoires avant validation d'un patch.

## Étapes exactes

1. Inspecter le `git diff` complet (et les fichiers modifiés) pour vérifier qu'aucun fichier hors périmètre n'est altéré.
2. Contrôler la robustesse : gestion des `None`, types, chemins absolus/relatifs, timeouts et erreurs explicites (pas de `except` avalant silencieusement des bugs critiques).
3. Contrôler la sécurité : zéro secret ou clé API en clair, protection anti path-traversal sur les noms/slugs/chemins, redaction des logs, validation des entrées utilisateur.
4. Vérifier les canons LBG (`AGENTS.md` et `.agents/rules/lbg-studios.md`) : priorité O1 → O2 → O3, zéro mutation dure LLM libre (économie/combat/craft/quête/réputation), zéro nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
5. Exiger des preuves de validation CI locale (`ruff check`, `pytest` ciblé par package, `ci_godot_headless.sh` si Godot) et un résumé concis.

## Pièges à éviter

- Ne jamais approuver un patch qui introduit du code dans `LBG_IA_MMORPG`, `new_mmo`, `_archive/` ou Core3.
- Ne jamais laisser un secret, token ou `.env` entrer dans un fichier suivi par Git ou une sortie tool.
- Ne jamais lancer `claude` et `cline` simultanément sur `.110:8085` lors d'une délégation `local_coder_run`.

## Critères de qualité

- `must_contain:git diff`
- `must_contain:secret`
- `must_contain:legacy`
- `min_chars:200`

## Critère de preuve objectif

```bash
true
```

## Garde-fous LBG

- Zéro secret / clé API en clair dans les fichiers ou sorties.
- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).
- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
