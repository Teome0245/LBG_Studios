---
name: lbg-skill-distill
description: Distille une tâche complexe réussie (session, diff ou trace) en un skill réutilisable `.agents/skills/distilled/<slug>/SKILL.md` testable à 0 € sur Qwen3 `.110:8085` (`claude -p`) ou Qwen4 `.10:8080` (Strata).
---

# lbg-skill-distill — Distillation de tâches validées vers modèles locaux 0 €

Adaptation LBG Studios de `sybil-solutions/skill-distill` (MIT).
Objectif : capturer une recette qui a fonctionné avec un modèle frontier (Antigravity / Claude / Gemini) et produire un `SKILL.md` exécutable de façon fiable et déterministe par nos modèles locaux gratuits (**Qwen3 `.110:8085`** ou **Qwen4 `.10:8080`**).

## Entrées requises

| Paramètre | Description | Défaut |
| :--- | :--- | :--- |
| `slug` | Identifiant sûr (`^[a-z0-9][a-z0-9_-]{1,48}$`) | obligatoire |
| `student` | Cible d'exécution locale : `qwen3_110` ou `qwen4_10` | `qwen3_110` |
| `prompt` | Demande initiale exacte (ne pas la sur-simplifier) | obligatoire |
| `steps` | Étapes concrètes extraites de la session de référence | obligatoire |
| `verify_cmd` | Commande de preuve objective (ex. `ruff check . && pytest ...`) | optionnel mais recommandé |

## Protocole en 5 étapes

1. **Vérifier le slot local** avant tout essai live :
   - Pour `qwen3_110` : `curl -s http://192.168.0.110:8085/slots` → vérifier `is_processing: false` (ne **jamais** lancer `claude` et `cline` en parallèle).
   - Pour `qwen4_10` : vérifier `GET http://192.168.0.10:5005/strata/status` (`active: true`, `comfyui_busy: false`).
2. **Rédiger le brouillon** (`draft`) via `tools/gladys_skill_distiller.py draft` :
   - Frontmatter YAML `name` / `description`.
   - Contexte minimal, étapes exactes ordonnées, pièges déjà rencontrés, critère de preuve objectif (`verify_cmd`).
   - Garde-fous LBG obligatoires : **zéro secret**, **zéro mutation dure LLM** (économie/combat/craft/quête/réputation), **zéro écriture dans le legacy** (`LBG_IA_MMORPG`, `new_mmo`, Core3).
3. **Essai isolé (`trial`)** :
   - Toujours commencer en `--dry-run` pour vérifier le plan et la commande générée.
   - En mode live (`--no-dry-run`), exécution dans un répertoire temporaire isolé (`tempfile.TemporaryDirectory`, nettoyé dans `finally`), puis exécution de `verify_cmd` si présent.
4. **Comparer et affiner** :
   - Si l'essai échoue, identifier le **premier point de dérive** du modèle local, enrichir la section « Pièges à éviter » ou clarifier l'étape dans `SKILL.md`, incrémenter la version et relancer un essai.
5. **Validation humaine (HITL)** :
   - Un skill distillé ne passe à `status: "accepted"` (`promote`) qu'après validation utilisateur (et au moins 1 trial réussi, sauf `--force` explicite).

## Commandes CLI

```bash
python3 tools/gladys_skill_distiller.py list
python3 tools/gladys_skill_distiller.py show --slug ruff-pytest-preflight
python3 tools/gladys_skill_distiller.py draft --slug <slug> --task-name "<titre>" --prompt "<prompt>" --step "<étape 1>" --step "<étape 2>" --verify-cmd "<cmd>" --student qwen3_110
python3 tools/gladys_skill_distiller.py trial --slug <slug> --dry-run
python3 tools/gladys_skill_distiller.py promote --slug <slug>
```
