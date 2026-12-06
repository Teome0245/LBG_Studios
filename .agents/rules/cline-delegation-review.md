---
trigger: always_on
description: Protocole de délégation locale automatique (Claude Code priorité, Cline backup, Gladys .10 GPU, Antigravity superviseur frugal)
---

# Protocole de Cocréation & Économie de Tokens (Automatique à chaque session)

Ce protocole s'applique **automatiquement dès l'ouverture de chaque nouvelle conversation**, afin d'économiser les tokens cloud et de préparer le pilotage par Gladys.

## 1. Hiérarchie d'exécution (du plus économe au plus coûteux)

1. **Claude Code CLI (`claude -p`) — Priorité n°1 pour le code (0 €, `.110:8085`, `huihui_ai/qwen3-coder-abliterated:30b`, config `~/.claude/settings.json`)** :
   - Avant d'appeler `.110:8085`, vérifier que le slot est libre (`curl -s http://192.168.0.110:8085/slots` → `is_processing: false`) pour ne jamais empiler sur une session IDE en cours.
   - Déléguer **par défaut** toute tâche de code non triviale (édition multi-fichiers, refactor, nouveaux modules/tests, exploration lourde) en mode léger sans surcharge MCP :
     `ANTHROPIC_API_KEY=ollama claude --bare --strict-mcp-config --settings ~/.claude/settings.json --permission-mode acceptEdits --permission-prompts none --allowedTools "Read,Edit,Write,Glob,Grep" --output-format json --no-session-persistence -p "<mandat précis + fichiers cibles + critères>"`
     (ou `--permission-mode plan --allowedTools "Read,Glob,Grep"` pour analyse/revue en lecture seule).
   - Exceptions : micro-edits triviaux (1–5 lignes sur un fichier déjà lu) où l'appel CLI serait contre-productif.

2. **Cline CLI (`cline`) — Second recours (0 €, même backend `.110:8085`)** :
   - Utiliser si Claude Code échoue ou si explicitement demandé (`cline --json -c /home/lbg/projects/LBG_Studios --auto-approve true "<mandat>"`).
   - **Règle anti-contention obligatoire** : NE JAMAIS lancer `claude` et `cline` simultanément (`.110:8085` est un serveur CPU mono-slot lourd).

3. **Gladys (`.100:5174` / `.10:8085` RTX 3060 Turbo GPU / `.111` H24 / Slack DM) — Orchestratrice cible & travail parallèle** :
   - **Parallélisable avec `.110:8085`** car elle tourne sur `.10:8085` GPU ou `.111`.
   - À solliciter (`python3 tools/gladys_relay_cli.py relay --task "..."` ou `POST http://192.168.0.100:5174/api/ask`) pour tâches ops LAN, PC Windows `.10`, Studio 3D/ComfyUI, veille/recherches et tâches de fond.
   - **Direction cible** : Gladys pilote via `local_coder_run` (`claude -p` prioritaire, `cline` secours à 0 €) et n'escalade vers `antigravity_run_task` (`agy -p`) qu'en cas de blocage, d'architecture critique ou de revue finale.

4. **Antigravity — Superviseur frugal & gatekeeper** :
   - Cadrage court du mandat → délégation locale → inspection `git diff` → revue critique (robustesse, null/types, sécurité, canons `AGENTS.md` O1/O2/O3, zéro mutation LLM libre) → CI locale (`ruff check`, `pytest backend/tests`, `tools/ci_godot_headless.sh`) → résumé bref.


