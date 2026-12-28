---
name: qwen4-json-check
description: Générer un objet JSON strict et valide sur .10:8085 (moe7000_mtp_on) sans blocs markdown ni texte superflu.
student: qwen4_10
version: 2
triggers: [json strict, sortie json, schema json, qwen4 json]
---

# Diagnostic JSON strict Qwen4

- **Modèle cible (0 €)** : `qwen4_10`
- **Mode d'essai** : `isolated`
- **Version** : `v2`

## Prompt de référence

Retourne uniquement un objet JSON valide (sans markdown fences) contenant exactement les clés `ruff_cmd`, `tools_pytest_cmd`, `slot_110_cmd` pour vérifier LBG_Studios.

## Étapes exactes

1. Produire uniquement un objet JSON brut commençant par `{` et finissant par `}` (aucun ```json, aucun texte avant ou après).
2. Utiliser exactement les clés `ruff_cmd`, `tools_pytest_cmd` et `slot_110_cmd`.
3. Renseigner les commandes exactes : `ruff check .`, `python3 -m pytest tools/tests -q`, `curl -s http://192.168.0.110:8085/slots`.

## Pièges à éviter

- Ne jamais entourer la réponse de backticks markdown (```json ... ```), ce qui casse le parsing strict.
- Ne jamais inventer des chemins ou des ports différents de `.110:8085`.

## Critères de qualité

- `must_contain:ruff_cmd`
- `must_contain:tools_pytest_cmd`
- `must_contain:slot_110_cmd`
- `must_not_contain:````

## Critère de preuve objectif

```bash
true
```

## Garde-fous LBG

- Zéro secret / clé API en clair dans les fichiers ou sorties.
- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).
- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
