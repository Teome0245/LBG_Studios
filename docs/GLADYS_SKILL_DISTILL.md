# Distillation de skills Gladys (`lbg-skill-distill`) — Qualité & 0 €

Guide canon de l'entraînement procédural de **Gladys / Lia** à partir des méthodes validées d'Antigravity.
Priorité explicite : **justesse et qualité vérifiée avant vitesse**, à **0 €** en local.

Skill associé : [`.agents/skills/lbg-skill-distill/SKILL.md`](../.agents/skills/lbg-skill-distill/SKILL.md).

---

## 1. Architecture de bout en bout

```text
Méthode validée (Antigravity / Claude / Gemini)
        │
        ▼
tools/gladys_skill_distiller.py (stdlib, CLI & module)
        │  draft / trial / evaluate_quality_checks / match_skills / promote
        ▼
.agents/skills/distilled/<slug>/{SKILL.md, manifest.json}
        │  (statut : draft → verified → accepted [HITL])
        ▼
packages/cortex/compagnon_ui/server_overlay/gladys_dev_tools.py
        │  outil `skill_distill` (status|list|show|match|draft|trial|promote)
        │  helper `match_distilled_skills()` (local ou worker .143)
        │  préfixe auto dans `local_coder_run`
        ▼
packages/cortex/compagnon_ui/server_overlay/gladys_agent_loop.py
           injection auto dans `run_gladys_dev_agent` (skills `accepted` uniquement)
           règle 12 (qualité/justesse avant vitesse), `max_turns=8`, `max_tokens=2048`
```

### Variables d'environnement de contrôle

| Variable | Défaut | Effet |
| :--- | :---: | :--- |
| `LBG_GLADYS_INJECT_DISTILLED_SKILLS` | `1` | Active/désactive l'injection automatique des skills `accepted` dans `run_gladys_dev_agent`. |
| `LBG_GLADYS_QUALITY_THINKING` | `0` | Active `chat_template_kwargs.enable_thinking` sur le relais Turbo GPU (`qwen4_10`). |
| `LBG_QWEN4_URL` | auto (`:8085` → `:8080`) | Override explicite de l'endpoint OpenAI-compatible Qwen 4. |

---

## 2. Les 3 students locaux (0 €)

| Student | Transport | Hôte / Modèle | Usage recommandé |
| :--- | :--- | :--- | :--- |
| **`gladys_110`** | HTTP direct (`cache_prompt: true`) | `.110:8085/v1/chat/completions` (`huihui_ai/qwen3-coder-abliterated:30b`) | **Recommandé** pour les playbooks de méthode, diagnostic, revue et checklists (évite l'overhead ~4,7k tokens de `claude -p` sur CPU mono-slot). |
| **`qwen3_110`** | CLI `claude -p --bare --strict-mcp-config` | `.110:8085` (slot CPU unique) | Skills d'édition réelle de code ; `trial_mode="repo_readonly"` force `--permission-mode plan` + `Read,Glob,Grep`. |
| **`qwen4_10`** | HTTP direct (`Authorization: Bearer` Strata) | `.10:8085` (MTP) ou `.10:8080` (Strata) | Essais rapides GPU quand `.10` est actif (`--thinking` optionnel). |

> **Sécurité** : la clé API Strata (`.10`) n'est **jamais** envoyée vers `.110:8085` (`send_auth=(target_student == "qwen4_10")`).

---

## 3. Garde-fous qualité objectifs (`evaluate_quality_checks`)

Chaque skill peut déclarer des règles `quality_checks` évaluées automatiquement (insensible à la casse et aux accents) sur la réponse extraite du student (champ `result` JSON pour `claude -p`, contenu texte brut pour HTTP) :

- `must_contain:<texte>` — le terme ou chemin doit être présent ;
- `must_not_contain:<texte>` — ex. interdire ` ``` ` pour du JSON strict ;
- `min_chars:<N>` — longueur minimale pour rejeter une réponse bâclée.

Un trial ne passe à `passed: true` (et le skill à `status: "verified"`) que si **les 3 conditions** sont réunies :
`student_ok` **ET** `verify_ok != false` **ET** `qc["all_passed"]`.

Seuls les skills **`accepted`** (promus manuellement après revue humaine via `promote`) sont injectés automatiquement dans Gladys.

---

## 4. Inventaire des skills distillés & bilan LIVE `gladys_110`

| Slug | Ver. | Student | Statut | Durée | Score QC | Verdict revue humaine (HITL) |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `ruff-pytest-preflight` | `v3` | `gladys_110` | `verified` | `117,1 s` | `1.0` | **Prêt promo** — `verify_cmd` (`packages/cortex/.venv/bin/ruff check`) `All checks passed!` |
| `antigravity-ct100-overlay-deploy-check` | `v2` | `gladys_110` | `verified` | `165,5 s` | `1.0` | **Prêt promo** — corrigé après v1, format tabulé `overlay.map` exact, zéro hallucination |
| `antigravity-surgical-patch-review` | `v1` | `qwen3_110` (testé `gladys_110`) | `verified` | `191,6 s` | `1.0` | **Prêt promo** — refuse honnêtement d'inventer un `git diff` absent |
| `antigravity-diagnostic-root-cause` | `v1` | `qwen3_110` (testé `gladys_110`) | `verified` | `208,4 s` | `1.0` | **À durcir v2** — a simulé un faux `overlay.map` JSON (prompt demandait de lire le fichier sans outil) |
| `antigravity-godot-o2-validation` | `v1` | `qwen3_110` (testé `gladys_110`) | `verified` | `141,4 s` | `1.0` | **À durcir v2** — a affiché des `✅` sans exécution réelle |
| `antigravity-session-handoff-rigor` | `v1` | `qwen3_110` (testé `gladys_110`) | `verified` | `224,3 s` | `1.0` | **À durcir v2** — a inventé un faux `SESSION_EN_COURS.md` (`2025-04-05`) |
| `qwen4-json-check` | `v2` | `qwen4_10` | `draft` | — | — | Nettoyé (JSON strict sans markdown fences), prêt pour trial dès que `.10` est actif |

---

## 5. Commandes de référence

```bash
# Inventaire et inspection
python3 tools/gladys_skill_distiller.py status
python3 tools/gladys_skill_distiller.py list
python3 tools/gladys_skill_distiller.py show --slug ruff-pytest-preflight

# Tester le matching automatique (ajouter --include-verified avant promotion)
python3 tools/gladys_skill_distiller.py match --query "preflight ruff pytest" --include-verified

# Brouillon avec triggers, règles qualité et mode lecture seule
python3 tools/gladys_skill_distiller.py draft \
  --slug mon-skill \
  --task-name "Titre clair" \
  --prompt "Consigne exacte sans demander de lecture fictive" \
  --step "Étape 1" \
  --pitfall "Piège connu / anti-hallucination" \
  --trigger "mot-cle" \
  --quality-check "must_contain:terme" \
  --trial-mode repo_readonly \
  --verify-cmd "packages/cortex/.venv/bin/ruff check tools/gladys_skill_distiller.py" \
  --student gladys_110

# Essai dry-run puis LIVE séquentiel (attente créneau .110:8085)
python3 tools/gladys_skill_distiller.py trial --slug mon-skill --dry-run
python3 tools/gladys_skill_distiller.py trial --slug mon-skill --student gladys_110 --live --wait-slot 90 --timeout 240

# Promotion HITL après revue de la sortie réelle
python3 tools/gladys_skill_distiller.py promote --slug mon-skill
```

---

## 6. Pièges connus

1. **Venv Python** : `ruff` et `pytest` ne sont pas toujours dans le `PATH` global → toujours référencer `packages/cortex/.venv/bin/ruff` et `packages/cortex/.venv/bin/python -m pytest`.
2. **Mono-slot `.110:8085`** : ne jamais lancer deux trials (ni `claude` + `cline`) en parallèle ; utiliser `--wait-slot 90`.
3. **Prompts HTTP sans outil (`gladys_110`)** : ne jamais demander « lis ce fichier et vérifie » — formuler en **checklist / analyse sur entrées fournies**, avec un piège explicite *« ne jamais simuler un fichier ou un résultat de test non exécuté »*.
4. **Déploiement CT `.100`** : tout nouveau module Python dans `packages/cortex/compagnon_ui/server_overlay/` doit être déclaré dans `overlay.map` avant de redémarrer `.143:8095` et de lancer `deploy_compagnon_100.sh --smoke`.
