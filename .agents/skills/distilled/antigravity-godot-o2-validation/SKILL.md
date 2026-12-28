---
name: antigravity-godot-o2-validation
description: Valider proprement une modification Godot O2 selon les canons LBG Studios (headless CI, .246:8787, zéro Core3).
student: qwen3_110
version: 1
triggers: [godot, prime-client, prime-hub, avatar-studio-godot, ci_godot_headless, selftest, o2, scrapaltai, 246]
---

# Validation Godot O2 (prime-client / prime-hub / Studio)

- **Modèle cible (0 €)** : `qwen3_110`
- **Mode d'essai** : `repo_readonly`
- **Version** : `v1`

## Prompt de référence

Lis `AGENTS.md` (ou vérifie les règles O2 du dépôt) et détaille la checklist complète de validation d'une modification Godot O2 (`prime-client`, `prime-hub` `.246:8787`, `avatar-studio-godot`) avec les garde-fous anti-Core3 et les tests headless.

## Étapes exactes

1. Vérifier que la feature cible bien `packages/prime-client`, `packages/prime-hub` (autorité joueur `.246:8787` HTTP+WS) ou `packages/avatar-studio-godot` — jamais Core3 ni le spike Python `hub_runtime` (OFF).
2. Vérifier l'absence de mutation dure LLM libre sur économie, combat, craft, quête ou réputation.
3. Lancer `bash tools/ci_godot_headless.sh --quick` ainsi que les selftests dédiés impactés.
4. Vérifier les marqueurs explicites `*_PASS` dans la sortie (connaître le SIGSEGV pré-existant à la sortie Godot 4.6.3 sur `life_mobility_selftest.gd` après `LIFE_MOBILITY_SELFTEST_PASS`).
5. Résumer avec précision les suites passées, les éventuels warnings et ce qui reste à tester en interactif.

## Pièges à éviter

- Core3, la gateway SOE et le spike Python `hub_runtime` sont OFF et interdits sur le chemin joueur.
- Un code de sortie non nul après `LIFE_MOBILITY_SELFTEST_PASS` peut être le crash de sortie Godot 4.6.3 déjà documenté ; toujours lire le log complet avant de conclure.
- Ne pas mélanger les changements `avatar-studio-godot` avec des éditions `prime-client`/`prime-hub` sans raison.

## Critères de qualité

- `must_contain:ci_godot_headless.sh`
- `must_contain:8787`
- `must_contain:Core3`
- `min_chars:180`

## Critère de preuve objectif

```bash
true
```

## Garde-fous LBG

- Zéro secret / clé API en clair dans les fichiers ou sorties.
- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).
- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
