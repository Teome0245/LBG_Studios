---
name: antigravity-ct100-overlay-deploy-check
description: Vérifier qu'un lot `server_overlay` est prêt pour CT `.100` et worker `.143:8095` sans casser les imports.
student: gladys_110
version: 2
triggers: [overlay.map, ct 100, ct.100, deploy_compagnon, server_overlay, deploiement compagnon, deploie gladys, worker 143]
---

# Contrôle Pré-Déploiement CT .100 & Worker .143

- **Modèle cible (0 €)** : `gladys_110`
- **Mode d'essai** : `repo_readonly`
- **Version** : `v2`

## Prompt de référence

Détaille la checklist exacte avant redémarrage du worker `.143:8095` et déploiement CT `.100` via `deploy_compagnon_100.sh --smoke` pour un lot touchant `gladys_dev_tools.py` et `gladys_agent_loop.py`. Ne simule aucune lecture de fichier ni aucun résultat de test non exécuté.

## Étapes exactes

1. Lire `packages/cortex/compagnon_ui/server_overlay/overlay.map` (format réel tabulé `<source>\t<cible relative à /opt/orchestrateur>`, ex. `gladys_dev_tools.py\tbackend/src/services/gladys_dev_tools.py`) et vérifier que chaque module local importé par `server_overlay` y figure bien.
2. Lancer `packages/cortex/.venv/bin/ruff check` puis les suites ciblées : `packages/cortex/.venv/bin/python -m pytest packages/cortex/compagnon_ui/server_overlay/tests/ -q` et `cd packages/cortex && .venv/bin/python -m pytest backend/tests -q`.
3. Contrôler qu'aucun import `src.services.*` ne manque côté conteneur `.100` (piège vécu : `proxmox_snapshot.py` oublié dans `overlay.map` cassait les imports).
4. Prévoir le redémarrage du worker distant `.143:8095` puis demander une validation humaine (HITL) explicite avant de lancer `deploy_compagnon_100.sh --smoke`.
5. Après déploiement, vérifier `/health` sur `.143:8095` et un smoke test fonctionnel de l'endpoint CT `.100`.

## Pièges à éviter

- Zéro hallucination : ne jamais inventer le contenu de `overlay.map` ni écrire « aucune erreur » si la commande n'a pas été exécutée.
- Tout nouveau fichier `.py` ajouté dans `server_overlay/` mais absent de `overlay.map` provoquera un `ImportError` en production sur CT `.100`.
- Ne jamais déployer CT `.100` automatiquement sans accord explicite de Stève (gate HITL obligatoire).
- Ne jamais confondre l'environnement `/app` du conteneur `.100` avec le workspace sur `.143:8095`.

## Critères de qualité

- `must_contain:overlay.map`
- `must_contain:backend/src/services/`
- `must_contain:deploy_compagnon_100`
- `must_contain:8095`
- `min_chars:200`

## Critère de preuve objectif

```bash
true
```

## Garde-fous LBG

- Zéro secret / clé API en clair dans les fichiers ou sorties.
- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).
- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
