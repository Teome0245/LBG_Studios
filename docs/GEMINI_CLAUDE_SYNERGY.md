# Synergie Gemini + Claude Code (Option C) — LBG Studios

**Mis à jour** : 2026-12-23  
**Statut** : **LIVE** sur worker `.143:8095`, CT `.100` (`version=1.0.0+cbae4a6`, `package_sha=3e799f8b07bbe830…`) et MCP `gemini-lbg` (`~/.claude.json`).

## Objectif & architecture

Combiner les forces des deux écosystèmes sans surcharger le slot CPU `.110:8085` ni dépenser de tokens cloud inutiles :

- **Gemini (lecture seule)** : recherche Google avec grounding, analyse directe de vidéos/Shorts YouTube, grand contexte et second avis technique critique via [`tools/gemini_bridge.py`](../tools/gemini_bridge.py).
- **Claude Code local (0 €)** : implémentation et édition de code via `local_coder_run` / `manage_claude_queue` (`claude -p --bare --strict-mcp-config` sur `.110:8085`).

```text
Utilisateur / Slack / UI .100
        │
        ▼
  Gladys (route_turn + gladys_agent_loop)
   ├─► gemini_assist (lecture seule, sans confirm) ──► tools/gemini_bridge.py
   │       ├─ 1. gemini_api (x-goog-api-key, grounding, YouTube fileData)
   │       ├─ 2. gemini_cli (--approval-mode plan --skip-trust)
   │       └─ 3. fallback antigravity_cli (agy -p --mode plan --disable-slash-commands)
   │          (+ yt-dlp métadonnées / sous-titres FR/EN VTT si pas de clé API)
   └─► local_coder_run (claude -p 0 € sur .110:8085, --bare --strict-mcp-config)

Session Claude Code interactive (.143)
   └─► MCP stdio "gemini-lbg" (tools/gemini_mcp_server.py) ──► tools/gemini_bridge.py
```

## Chaîne des backends (`backend="auto"`)

| Priorité | Backend | Conditions | Capacités |
|---|---|---|---|
| 1 | `gemini_api` | `GEMINI_API_KEY` ou `GOOGLE_API_KEY` (env ou `~/.config/lbg/gemini.env`) | REST `generateContent` (clé en header `x-goog-api-key`), `google_search` grounding, YouTube multimodal natif (`fileData`) |
| 2 | `gemini_cli` | Binaire `gemini` (résolu depuis `mise` directement) + auth OAuth | Lecture seule stricte (`--approval-mode plan --skip-trust`) |
| 3 | `antigravity_cli` | Fallback auto si `gemini_cli` retourne code `41` (non auth) | Lecture seule stricte (`agy -p --mode plan --disable-slash-commands`) |

Pour **YouTube** (`analyze_youtube`) sans clé API : extraction via `yt-dlp --skip-download --print-json --write-auto-subs --sub-lang fr,en --sub-format vtt`, nettoyage VTT puis envoi au backend disponible. Si aucun backend n’est authentifié, les métadonnées et l’extrait de transcription restent retournés.

## Option A — Outil Gladys `gemini_assist`

- **Fichiers** :
  - `packages/cortex/compagnon_ui/server_overlay/gladys_dev_tools.py` (`gemini_assist`, `TOOL_DISPATCH`, `OPENAI_TOOLS_SCHEMA`, timeout distant `max(90, timeout_s + 30)`).
  - `packages/cortex/compagnon_ui/server_overlay/gladys_agent_loop.py` (groupe `gemini_collab`, règle système `9`, sans confirmation car lecture seule).
  - `packages/cortex/compagnon_ui/server_overlay/route_turn.py` (routage automatique `dev_agent` sur triggers Gemini et URLs YouTube).
- **Actions** : `status` | `ask` | `analyze_youtube` | `second_opinion`.
- **Exemples de requêtes à Gladys** :
  - `https://www.youtube.com/shorts/km7V-LZlr40 analyse cette vidéo`
  - `demande un second avis à gemini avant de coder avec claude`

## Option B — Serveur MCP `gemini-lbg` (Claude Code interactif)

- **Script** : [`tools/gemini_mcp_server.py`](../tools/gemini_mcp_server.py) (`FastMCP("gemini-lbg")`, logs uniquement sur `stderr` pour ne pas corrompre JSON-RPC stdio).
- **Enregistrement** : clé `mcpServers.gemini-lbg` dans `~/.claude.json` (backup `0600` : `~/.claude.json.bak-pre-gemini-mcp`), utilisant `packages/cortex/.venv/bin/python`.
- **4 outils exposés** : `gemini_status`, `gemini_ask`, `gemini_analyze_youtube`, `gemini_second_opinion`.
- **Zéro impact sur l’automatisation `.110`** : `local_coder_run` et `claude_queue_runner.py` conservent `--bare --strict-mcp-config`.

## Sécurité & garde-fous

- **Lecture seule** : `--approval-mode plan` (`gemini`) et `--mode plan --disable-slash-commands` (`agy`).
- **URL YouTube stricte** : accepte uniquement `youtube.com/(watch?v=|shorts/|embed/|live/)` et `youtu.be/`.
- **Contexte fichiers borné** : max 3 fichiers dans le workspace, path traversal bloqué, blocage `.env`, `*.key`, `*.pem`, `*secret*`, `*token*`, `*credential*`, `oauth*`, `id_rsa*` (40 000 chars texte / 4 Mo image).
- **Secrets & timeouts** : clé API jamais en query string, masquage regex (`AIza...`, `sk-...`, `Bearer ...`, `xox...`), timeout borné `10..300 s` avec `proc.kill()` + `await proc.wait()`.

## Configuration optionnelle

Par défaut, le fallback `antigravity_cli` fonctionne sans configuration supplémentaire. Pour activer l’API directe Gemini et l’analyse YouTube multimodale native, créer `~/.config/lbg/gemini.env` (permissions `0600`, hors Git) :

```bash
GEMINI_API_KEY=...
LBG_GEMINI_MODEL=gemini-2.5-flash
```

Ou lancer `gemini` une fois en interactif sur `.143` pour l’authentification OAuth.

## Diagnostic & tests

```bash
# Statut CLI du pont
packages/cortex/.venv/bin/python tools/gemini_bridge.py status

# Tests unitaires bridge + MCP
packages/cortex/.venv/bin/python -m pytest tools/tests/test_gemini_bridge_and_mcp.py -q

# Tests unitaires Gladys overlay + routage
packages/cortex/.venv/bin/python -m pytest \
  packages/cortex/compagnon_ui/server_overlay/tests/test_gemini_assist_tool.py \
  packages/cortex/compagnon_ui/server_overlay/tests/test_local_coder_tool.py \
  packages/cortex/compagnon_ui/server_overlay/tests/test_gladys_agent.py \
  packages/cortex/compagnon_ui/server_overlay/tests/test_route_turn.py -q

# Lint
packages/cortex/.venv/bin/ruff check tools/gemini_bridge.py tools/gemini_mcp_server.py \
  packages/cortex/compagnon_ui/server_overlay/gladys_dev_tools.py \
  packages/cortex/compagnon_ui/server_overlay/gladys_agent_loop.py \
  packages/cortex/compagnon_ui/server_overlay/route_turn.py
```
