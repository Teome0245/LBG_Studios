# Handoff Claude Code — Gladys autonome sur Win `.10`, anti-contention `.110` et pilotage file Claude Code

**Cible** : `packages/cortex/compagnon_ui/server_overlay/` + `tools/claude_queue_runner.py`.  
**Règles strictes** :
- **Budget contexte 32k** (`.110:8085`) : ne **jamais** lire `gladys_dev_tools.py` ou `core.py` en entier — utiliser `Grep` + `Read` ciblé (`offset`/`limit`).
- **Sécurité Windows `.10`** : aucune exécution shell arbitraire non filtrée ; uniquement des scripts `.ps1`/`.cmd` présents dans `A:\LBG_Studios\tools\` (allowlist stricte, refus de `..`, `;`, `&`, `|`, `$()`).
- **Tests obligatoires** : `PYTHONPATH=/home/lbg/projects/LBG_Studios packages/cortex/.venv/bin/python -m pytest packages/cortex/compagnon_ui/server_overlay/tests/test_gladys_agent.py` + `ruff check packages/cortex/compagnon_ui/server_overlay/ tools/claude_queue_runner.py`.
- **Ne pas déployer `.100` automatiquement** : livrer le récap + commande `bash packages/cortex/infra/scripts/deploy_compagnon_100.sh --smoke`.

---

## Lot Unique (3 petites briques ciblées)

### 1. Fallback automatique hors `.110:8085` quand le slot est occupé
- Repérer dans `packages/cortex/compagnon_ui/server_overlay/` où Gladys appelle le modèle `technical_reasoning` / `.110:8085`.
- Ajouter un helper court `is_slot_110_busy(timeout_s: float = 0.8) -> bool` qui interroge `GET http://192.168.0.110:8085/slots` et renvoie `True` si `is_processing == True`.
- Si `is_slot_110_busy()` est vrai, basculer automatiquement sur le modèle rapide GPU `.10` / `.111` (`gemma4-e4b-96k` ou `huihui_ai/gemma-4-abliterated:E4b-qat`) au lieu d'attendre et timeout derrière Claude Code.

### 2. Outil `win10_run_lbg_script` dans `gladys_dev_tools.py`
- Ajouter l'outil `win10_run_lbg_script(script_name: str, args: list[str] | None = None, dry_run: bool = False)` dans `gladys_dev_tools.py` (déclaration schéma + exécution).
- Valider strictement que `script_name` correspond à un nom de fichier simple (`^[A-Za-z0-9_.-]+\.(ps1|cmd)$`) existant dans `tools/` du repo.
- Appeler `Agent_IA` (`http://192.168.0.10:5005/execute` ou `admin_peer :5006` si action dispo) et retourner un statut clair (y compris un message honnête si `approval_gate_active` bloque l'exécution, sans jamais simuler un succès).
- Ne **jamais** mentir ou simuler dans le prompt système/outil.

### 3. Outil `manage_claude_queue` dans `gladys_dev_tools.py`
- Brancher Gladys sur `tools/claude_queue_runner.py` (`docs/claude_queue.json`) avec les actions :
  - `status` / `list` : retourne l'état de la file (`pending`, `running`, `done`, `failed`) et l'état du slot `.110:8085`.
  - `add` : empile une nouvelle tâche (`id`, `title`, `handoff`, `prompt`, `verify_cmd`) dans `docs/claude_queue.json`.
  - `run_next` : déclenche l'exécution en arrière-plan de la prochaine tâche `pending` uniquement si le slot `.110` est libre.
- Ajouter 3 tests unitaires rapides dans `packages/cortex/compagnon_ui/server_overlay/tests/test_gladys_agent.py` (mock HTTP `.110/slots`, validation allowlist `win10_run_lbg_script`, ajout/lecture `manage_claude_queue`).

---

## Critères de fin (DoD)
1. `ruff check packages/cortex/compagnon_ui/server_overlay/ tools/claude_queue_runner.py` → 0 erreur.
2. `PYTHONPATH=/home/lbg/projects/LBG_Studios packages/cortex/.venv/bin/python -m pytest packages/cortex/compagnon_ui/server_overlay/tests/test_gladys_agent.py` → 100 % PASS.
3. Mettre à jour `docs/SESSION_EN_COURS.md` et rappeler `bash packages/cortex/infra/scripts/deploy_compagnon_100.sh --smoke`.
