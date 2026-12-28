---
name: lbg-skill-distill
description: Distille une tâche complexe validée (session, diff ou trace) en un skill réutilisable `.agents/skills/distilled/<slug>/SKILL.md` testable à 0 € sur `gladys_110` (HTTP direct `.110:8085`), `qwen3_110` (`claude -p` `.110:8085`) ou `qwen4_10` (GPU `.10:8085` / `:8080`), avec critères qualité objectifs et injection automatique des skills `accepted` dans Gladys.
---

# lbg-skill-distill — Distillation de tâches validées vers modèles locaux 0 €

Adaptation LBG Studios de `sybil-solutions/skill-distill` (MIT).
Objectif : capturer une recette qui a fonctionné avec un modèle frontier (Antigravity / Claude / Gemini) et produire un `SKILL.md` fiable, vérifié objectivement et **réutilisé automatiquement** par Gladys une fois promu `accepted`.
Priorité : **justesse et qualité vérifiée avant vitesse**. Documentation complète : [`docs/GLADYS_SKILL_DISTILL.md`](../../../docs/GLADYS_SKILL_DISTILL.md).

## Entrées et options

| Paramètre / Option | Description | Défaut |
| :--- | :--- | :--- |
| `slug` | Identifiant sûr (`^[a-z0-9][a-z0-9_-]{1,48}$`) | obligatoire |
| `student` | Cible 0 € : `gladys_110` (HTTP direct `.110:8085`, `cache_prompt: true`, recommandé pour méthode/diagnostic/revue), `qwen3_110` (`claude -p` CLI `.110:8085`, édition de code), ou `qwen4_10` (GPU `.10:8085` / `:8080`) | `qwen3_110` |
| `prompt` | Demande initiale exacte (ne pas demander de lire un fichier si le student n'a pas d'outils) | obligatoire |
| `steps` | Étapes concrètes extraites de la session de référence | obligatoire |
| `triggers` | Mots-clés/expressions déclencheurs pour le matching automatique (`match_skills`) | `[]` |
| `quality_checks` | Règles objectives : `must_contain:<txt>`, `must_not_contain:<txt>`, `min_chars:<N>` | `[]` |
| `trial_mode` | `isolated` (dossier temporaire) ou `repo_readonly` (`--permission-mode plan` + `Read,Glob,Grep`) | `isolated` |
| `verify_cmd` | Commande de preuve objective (utiliser `packages/cortex/.venv/bin/ruff` / `.venv/bin/python`) | optionnel |
| `--wait-slot` | Attente max (s) d'un créneau libre sur `.110:8085` avant un trial live | `0` |
| `--thinking` | Active `enable_thinking` sur `qwen4_10` pour les tâches exigeant plus de raisonnement | `false` |

## Injection automatique dans Gladys

- Seuls les skills au statut **`accepted`** (promus après validation humaine HITL) sont injectés automatiquement :
  - dans `run_gladys_dev_agent` (`gladys_agent_loop.py`, contrôlé par `LBG_GLADYS_INJECT_DISTILLED_SKILLS=1`) ;
  - en préfixe dans `local_coder_run` (`gladys_dev_tools.py`).
- Les skills en `draft` ou `verified` restent invisibles pour le matching par défaut (`--include-verified` pour tester manuellement).

## Protocole en 5 étapes

1. **Vérifier le slot local** avant tout essai live :
   - Pour `gladys_110` / `qwen3_110` : `curl -s http://192.168.0.110:8085/slots` → vérifier `is_processing: false` (ne **jamais** lancer `claude` et `cline` en parallèle).
   - Pour `qwen4_10` : vérifier `GET http://192.168.0.10:5005/strata/status` (`active: true`, `comfyui_busy: false`).
2. **Rédiger le brouillon** (`draft`) via `tools/gladys_skill_distiller.py draft` :
   - Frontmatter YAML `name` / `description` / `student` / `version` / `triggers`.
   - Étapes exactes ordonnées, pièges déjà rencontrés (incluant garde-fou anti-hallucination), `quality_checks` et `verify_cmd`.
   - Garde-fous LBG obligatoires : **zéro secret**, **zéro mutation dure LLM** (économie/combat/craft/quête/réputation), **zéro écriture dans le legacy** (`LBG_IA_MMORPG`, `new_mmo`, Core3).
3. **Essai (`trial`)** :
   - Toujours commencer en `--dry-run` pour vérifier le plan et la commande générée.
   - En mode `--live`, l'essai exécute le student puis `verify_cmd` et `evaluate_quality_checks`.
4. **Comparer, relire et affiner** :
   - Lire la sortie réelle (`show --slug <slug>`). Ne pas se fier uniquement au score automatique : vérifier l'absence de simulation ou de format inventé.
   - Au premier point de dérive, enrichir les étapes / pièges, incrémenter la version et relancer un essai.
5. **Validation humaine (HITL)** :
   - Un skill distillé ne passe à `status: "accepted"` (`promote`) qu'après revue humaine explicite (et ≥ 1 trial réussi, sauf `--force`).

## Commandes CLI

```bash
python3 tools/gladys_skill_distiller.py list
python3 tools/gladys_skill_distiller.py show --slug ruff-pytest-preflight
python3 tools/gladys_skill_distiller.py match --query "preflight ruff pytest" [--include-verified]
python3 tools/gladys_skill_distiller.py draft --slug <slug> --task-name "<titre>" --prompt "<prompt>" --step "<étape 1>" --trigger "<mot-clé>" --quality-check "must_contain:<txt>" --trial-mode repo_readonly --verify-cmd "<cmd>" --student gladys_110
python3 tools/gladys_skill_distiller.py trial --slug <slug> --dry-run
python3 tools/gladys_skill_distiller.py trial --slug <slug> --student gladys_110 --live --wait-slot 90 --timeout 240
python3 tools/gladys_skill_distiller.py promote --slug <slug>
```
