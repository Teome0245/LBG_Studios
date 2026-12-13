# Handoff Claude Code — Lot 4 : Gladys autonome (Win `.10`, anti-contention `.110`, file Claude Code) + fix `t4c_dialogue_selftest`

**Cibles** :
- `packages/cortex/compagnon_ui/server_overlay/local_llm_provider.py`
- `packages/cortex/compagnon_ui/server_overlay/gladys_dev_tools.py`
- `packages/cortex/compagnon_ui/server_overlay/tests/test_gladys_agent.py`
- `packages/prime-hub/scripts/hub_dialogue.gd` (ou `packages/prime-hub/tools/t4c_dialogue_selftest.gd`)

**Règles strictes (contexte 64k `.110:8085`)** :
- Ne **jamais** lire `gladys_dev_tools.py` (3000 lignes) en entier : utilise **directement les ancres exactes** ci-dessous (`Read` avec `offset`/`limit <= 60`).
- **Sécurité Windows `.10`** : uniquement des scripts `^[A-Za-z0-9_.-]+\.(ps1|cmd)$` présents dans `tools/` du repo (refus strict de `..`, `/`, `\`, `;`, `&`, `|`, `$`, `` ` ``). Jamais de simulation de succès.
- **Ne pas déployer `.100` ni `.246` automatiquement** : s'arrêter une fois tous les tests au vert.

---

## Ancres exactes (ne pas perdre de tours à chercher)

- `packages/cortex/compagnon_ui/server_overlay/local_llm_provider.py` :
  - Ligne ~117 : `def _heavy_base_url()`
  - Ligne ~233 : `def base_url_for_model()`
  - Ligne ~299 : `async def _execute_generate()`
- `packages/cortex/compagnon_ui/server_overlay/gladys_dev_tools.py` :
  - Ligne ~412 : dictionnaire catégories (`"control_avatar_studio_3d": "studio_3d"`)
  - Ligne ~1163 : `async def control_avatar_studio_3d(...)` (modèle exact à suivre)
  - Ligne ~2179 : table dispatch outils (`"control_avatar_studio_3d": control_avatar_studio_3d`)
  - Ligne ~2557 : schémas OpenAI/Anthropic (`"name": "control_avatar_studio_3d"`)
  - Ligne ~2918 : formateur de réponse (`elif tool_name == "control_avatar_studio_3d":`)

---

## 4 petites briques à implémenter dans l'ordre

### 1. Anti-contention `.110:8085` dans `local_llm_provider.py`
- Ajouter `def is_slot_110_busy(timeout_s: float = 0.8) -> bool` qui fait un `GET http://192.168.0.110:8085/slots` (URL configurable via env `LBG_CLAUDE_SLOTS_URL`) et renvoie `True` si `isinstance(data, list) and data and bool(data[0].get("is_processing", False))`, sinon `False` (y compris sur erreur réseau).
- Dans `base_url_for_model` / `_execute_generate`, quand l'hôte ciblé est `.110:8085` et que `is_slot_110_busy()` retourne `True`, basculer vers `_turbo_base_url()` si dispo (hors cooldown) sinon `self.base_url` (`.111` light) pour éviter d'attendre derrière Claude Code.

### 2. Outil `win10_run_lbg_script` dans `gladys_dev_tools.py`
- Ajouter `async def win10_run_lbg_script(script_name: str, args: list[str] | None = None, dry_run: bool = False) -> dict[str, Any]` :
  - Valide `re.fullmatch(r"[A-Za-z0-9_.-]+\.(ps1|cmd)", script_name)` ET que `(REPO_ROOT / "tools" / script_name).is_file()`.
  - Refuse tout argument contenant `;`, `&`, `|`, `` ` ``, `$`, `\n`, `\r`.
  - Si `dry_run=True`, renvoie `{"ok": True, "dry_run": True, "win_path": f"A:\\LBG_Studios\\tools\\{script_name}", "args": clean_args}`.
  - Sinon sonde `http://192.168.0.10:5005/healthz` puis tente l'appel via `Agent_IA` (`http://192.168.0.10:5005/execute`) ; si `approval_gate_active` ou action non supportée, retourne honnêtement `{"ok": False, "requires_manual_or_approval": True, "win_path": ..., "detail": ...}` (jamais de succès simulé).
- Enregistrer dans catégories (~412), dispatch (~2179), schéma (~2557) et formateur (~2918).

### 3. Outil `manage_claude_queue` dans `gladys_dev_tools.py`
- Ajouter `async def manage_claude_queue(action: str = "list", task_id: str = "", title: str = "", prompt: str = "", handoff: str = "", verify_cmd: str = "", backend: str = "110") -> dict[str, Any]` :
  - `list` / `status` : lit `docs/claude_queue.json` et appelle `is_slot_110_busy()` ; retourne la liste + statut du slot.
  - `add` : valide `task_id`, `title`, `prompt` non vides et ajoute une tâche `pending` via `tools/claude_queue_runner.py` (`load_queue`/`save_queue`).
  - `run_next` : refuse si `backend == "110"` et `is_slot_110_busy()`, sinon lance `python3 tools/claude_queue_runner.py run --backend <backend>` en arrière-plan (`subprocess.Popen`, `start_new_session=True`, log dans `logs/claude_queue_runner.out`) et retourne le PID.
- Enregistrer dans catégories (~412), dispatch (~2179), schéma (~2557) et formateur (~2918).
- Ajouter 3 tests unitaires rapides dans `packages/cortex/compagnon_ui/server_overlay/tests/test_gladys_agent.py` (mock `is_slot_110_busy`, validation allowlist/refus injection `win10_run_lbg_script`, `list` + `add` sur `manage_claude_queue` dans un fichier temporaire).

### 4. Fix rapide `t4c_dialogue_selftest.gd` (hors-ligne / headless)
- Lire `packages/prime-hub/scripts/hub_dialogue.gd` autour de `_pick_reply` (max 60 lignes) et `packages/prime-hub/tools/t4c_dialogue_selftest.gd` :
  - Pourquoi `npc:armurier_kane` (avec `"text": "bonjour"`) retourne une chaîne vide ou bloque sur réseau pendant le selftest headless.
  - Corriger pour que `bash tools/ci_godot_headless.sh --module t4c_dialogue_selftest.gd` passe en < 5 s sans dépendre d'Ollama LAN.

---

## Validation obligatoire (DoD)
1. `packages/cortex/.venv/bin/ruff check packages/cortex/compagnon_ui/server_overlay/gladys_dev_tools.py packages/cortex/compagnon_ui/server_overlay/local_llm_provider.py packages/cortex/compagnon_ui/server_overlay/tests/test_gladys_agent.py` → 0 erreur.
2. `PYTHONPATH=/home/lbg/projects/LBG_Studios packages/cortex/.venv/bin/python -m pytest packages/cortex/compagnon_ui/server_overlay/tests/test_gladys_agent.py` → 100 % PASS.
3. `timeout 20 bash tools/ci_godot_headless.sh --module t4c_dialogue_selftest.gd` → PASS.
4. Ne pas déployer `.100` ni `.246` ; livrer le récap court.
