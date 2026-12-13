# Handoff Claude Code — Lot 5 : Gladys « LLM-First borné » (10 méta-outils + validation 1-clic) & Auto-Ensure `llama-server` Win `.10`

**Cibles** :
- `packages/cortex/compagnon_ui/server_overlay/gladys_agent_loop.py`
- `packages/cortex/compagnon_ui/server_overlay/pending_actions.py`
- `packages/cortex/compagnon_ui/server_overlay/tests/test_gladys_agent.py`
- `packages/cortex/windows_agent/Agent_IA/llama_lifecycle.py` (nouveau, calqué sur `comfyui_lifecycle.py`)
- `packages/cortex/windows_agent/Agent_IA/tests/test_llama_lifecycle.py` (nouveau)

**Règles strictes (contexte 64k `.110:8085`)** :
- Ne **jamais** lire `gladys_dev_tools.py` ni `pending_actions.py` en entier : utiliser les ancres exactes ci-dessous (`Read` avec `offset`/`limit <= 60`).
- **Cascade LLM canonique** (`.agents/rules/local-llm-route-matrix.md`) :
  1. `.10:8085` GPU (opportuniste si allumé, `gemma4-12b-96k` / `gemma4-e4b-96k`),
  2. `.111:11434` H24 par défaut (`huihui_ai/gemma-4-abliterated:E4b-qat`, `think: false`),
  3. `.110:8085` (`qwen3-coder-abliterated:30b`) uniquement si slot libre (`is_processing == false`) et tâche complexe/code.
- **Zéro mutation LLM libre** sur le jeu `prime-hub` (économie/combat/craft/quêtes).
- **Zéro simulation** : interdiction pour Gladys de prétendre exécuter une commande en texte si aucun outil ne la couvre.
- **Ne pas déployer `.100` ni `.10` automatiquement**.

---

## Ancres exactes (ne pas perdre de tours à chercher)

- `packages/cortex/compagnon_ui/server_overlay/gladys_agent_loop.py` :
  - Ligne ~174 : `TOOL_GROUPS`
  - Ligne ~279 : `def select_tools_for_prompt(...)`
  - Ligne ~342 : `GLADYS_DEV_SYSTEM_PROMPT`
  - Ligne ~370 : `async def _is_heavy_slot_busy(...)`
  - Ligne ~437 : `_LIGHT_FALLBACK_CORE_TOOLS`
- `packages/cortex/compagnon_ui/server_overlay/pending_actions.py` :
  - Ligne ~150 : `class PendingAction`
  - Ligne ~299 : `def store_pending_action(...)`
  - Ligne ~842 : `async def execute_pending_action(...)`
- `packages/cortex/windows_agent/Agent_IA/comfyui_lifecycle.py` (modèle court à lire pour `llama_lifecycle.py`).

---

## 3 briques ciblées

### 1. Mode « LLM-First borné » dans `gladys_agent_loop.py`
- Activer un mode configurable par env `LBG_GLADYS_LLM_FIRST` (défaut `"1"`) qui expose par défaut un **catalogue compact de 10 outils/méta-outils max** (`LLM_FIRST_CORE_TOOLS`, incluant lecture repo, diagnostic LAN, `manage_claude_queue`, `win10_run_lbg_script`, `control_avatar_studio_3d`, web search, etc., sans dépasser 10 outils pour ne pas embrouiller les modèles 4B–12B) **sans dépendre uniquement des regex rigides** de `select_tools_for_prompt()`.
- Enrichir `GLADYS_DEV_SYSTEM_PROMPT` avec la règle explicite **« ZÉRO SIMULATION »** :
  - Si un outil existe : l'appeler directement pour toute lecture/diagnostic, ou proposer une validation 1-clic (`pending_actions`) pour toute action d'écriture/installation/déploiement/envoi.
  - Si aucun outil ne couvre la demande : répondre honnêtement quel outil manque, sans jamais simuler une exécution shell en texte.
- Ajouter un garde-fou déterministe `requires_confirmation(tool_name: str, args: dict) -> bool` :
  - Lecture (`status`, `list`, `read`, `health`, `dry_run=True`) → `False` (exécution auto).
  - Écriture / ops sensibles (`deploy`, `install`, `delete`, `send`, `win10_run_lbg_script` avec `dry_run=False`) → `True` (stocke une `PendingAction` via `store_pending_action` et renvoie la carte de validation `Oui / Non` au lieu d'exécuter silencieusement).

### 2. Auto-Ensure `llama-server` sur Windows `.10` (`packages/cortex/windows_agent/Agent_IA/llama_lifecycle.py`)
- Créer `llama_lifecycle.py` (calqué sur `comfyui_lifecycle.py`) avec :
  - `is_llama_reachable(base_url="http://192.168.0.10:8085", timeout_s=2.0) -> bool` (sonde `/v1/models`).
  - `is_comfyui_busy(comfy_url="http://127.0.0.1:8188", timeout_s=2.0) -> bool` (sonde `/queue` → `True` si `queue_running` ou `queue_pending` non vides, anti-OOM RTX 3060 12 Go).
  - `ensure_llama_server(launcher_ps1="C:\\llama_cpp\\start_gemma4_12b_96k.ps1", base_url="http://127.0.0.1:8085", comfy_url="http://127.0.0.1:8188", wait_s=20.0) -> dict` :
    - Si déjà joignable → `{"ok": True, "already_running": True}`.
    - Si ComfyUI occupé → `{"ok": False, "busy_comfyui": True, "detail": "ComfyUI actif sur RTX 3060, démarrage différé"}`.
    - Sinon lance `powershell -NoProfile -ExecutionPolicy Bypass -File <launcher_ps1>` et attend `/v1/models` 200 OK.
- Créer `packages/cortex/windows_agent/Agent_IA/tests/test_llama_lifecycle.py` (4 tests unitaires mockés : déjà up, bloqué si ComfyUI actif, lancement + attente OK, timeout propre).

### 3. Tests unitaires Gladys LLM-First (`test_gladys_agent.py`)
- Ajouter 3 tests rapides dans `packages/cortex/compagnon_ui/server_overlay/tests/test_gladys_agent.py` :
  - `select_tools_for_prompt` en mode `LLM_FIRST` expose `<= 10` outils même sans mot-clé regex rigide.
  - `requires_confirmation` retourne `False` sur lecture/dry-run et `True` sur `win10_run_lbg_script(dry_run=False)` / `deploy`.
  - Présence de la consigne anti-simulation dans `GLADYS_DEV_SYSTEM_PROMPT`.

---

## Validation obligatoire (DoD)
1. `packages/cortex/.venv/bin/ruff check packages/cortex/compagnon_ui/server_overlay/gladys_agent_loop.py packages/cortex/compagnon_ui/server_overlay/tests/test_gladys_agent.py packages/cortex/windows_agent/Agent_IA/llama_lifecycle.py packages/cortex/windows_agent/Agent_IA/tests/test_llama_lifecycle.py` → 0 erreur.
2. `PYTHONPATH=/home/lbg/projects/LBG_Studios packages/cortex/.venv/bin/python -m pytest packages/cortex/compagnon_ui/server_overlay/tests/test_gladys_agent.py packages/cortex/windows_agent/Agent_IA/tests/test_llama_lifecycle.py` → 100 % PASS.
3. Mettre à jour `docs/SESSION_EN_COURS.md` et rappeler les commandes de déploiement `.100` (`deploy_compagnon_100.sh --smoke`) et `.10` (`MAJ_AGENT_IA.cmd`).
