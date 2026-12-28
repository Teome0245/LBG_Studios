---
name: antigravity-godot-o2-validation
description: Valider une modification Godot O2 et diagnostiquer proprement la CI GitHub Actions Godot Headless (HubDb shutdown_shared, VRM gitignorés, zéro Core3).
student: gladys_110
version: 2
triggers: [godot, prime-client, prime-hub, avatar-studio-godot, ci_godot_headless, selftest, o2, scrapaltai, 246, github actions, godot headless, core dumped, shutdown_shared]
---

# Validation Godot O2 & CI GitHub Actions (prime-client / prime-hub / Studio)

- **Modèle cible (0 €)** : `gladys_110`
- **Mode d'essai** : `repo_readonly`
- **Version** : `v2`

## Prompt de référence

Détaille la checklist rigoureuse de validation Godot O2 (`prime-client`, `prime-hub` `.246:8787`, `avatar-studio-godot`) et la méthode exacte de diagnostic/correction d'un échec CI GitHub Actions `Godot Headless`. Ne simule aucune exécution de commande ni aucun résultat de test non exécuté.

## Étapes exactes

1. Vérifier la conformité O2 : la feature cible bien `packages/prime-client`, `packages/prime-hub` (autorité joueur `.246:8787` HTTP+WS) ou `packages/avatar-studio-godot` — jamais Core3 ni le spike Python `hub_runtime` (OFF), et zéro mutation dure LLM sur économie, combat, craft, quête ou réputation.
2. Pour un échec CI GitHub Actions `Godot Headless`, toujours lire d'abord les logs exacts avant toute hypothèse : `gh run list --workflow="Godot Headless" -L 3` puis `gh run view <id> --log-failed`.
3. Vérifier les 2 pièges récurrents CI Godot Headless : (a) crash `Aborted (core dumped)` ou `SIGSEGV` avec `WARNING: A Thread object is being destroyed` → un script appelle indirectement `HubDbScript.get_shared()` sans appeler `HubDbScript.shutdown_shared()` avant `quit()` (toujours fermer `HubDbScript.shutdown_shared()` dans le nettoyage) ; (b) échec sur un fichier `.vrm` en CI `ubuntu-latest` alors que ça passe sur `.143` → les `.vrm` lourds sont gitignorés (aucun `.vrm` suivi dans Git), donc tester la logique GLB/VRM avec des mini-fichiers synthétiques `/tmp/` supprimés ensuite et conditionner les checks disque à `FileAccess.file_exists(...)`.
4. Valider localement avec `bash tools/ci_godot_headless.sh --quick` puis `bash tools/ci_godot_headless.sh` complet avant push, et vérifier ensuite que le run GitHub Actions repasse au vert.

## Pièges à éviter

- Zéro simulation : ne jamais écrire « test passé » ou « ✅ vérifié » sans sortie réelle d'outil.
- Ne jamais qualifier un crash `~Thread` / `Aborted (core dumped)` de « bug Godot pré-existant » sans vérifier `HubDbScript.shutdown_shared()`.
- Core3, la gateway SOE et le spike Python `hub_runtime` sont OFF et interdits sur le chemin joueur.
- Ne pas mélanger les changements `avatar-studio-godot` avec des éditions `prime-client`/`prime-hub` sans raison.

## Critères de qualité

- `must_contain:ci_godot_headless.sh`
- `must_contain:8787`
- `must_contain:Core3`
- `must_contain:shutdown_shared`
- `must_contain:FileAccess.file_exists`
- `must_contain:gh run view`
- `min_chars:260`

## Critère de preuve objectif

```bash
true
```

## Garde-fous LBG

- Zéro secret / clé API en clair dans les fichiers ou sorties.
- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).
- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
