# Matrice de routage LLM locale (source de vérité)

**Date** : 2026-12-29  
**Statut** : canonique — inventaire ≤12B abliterated (filtre [HF Ollama trending ≤12B](https://huggingface.co/models?num_parameters=min:0,max:12B&apps=ollama&sort=trending))  
**Code** : `orchestrator/team/reason_llm.py` → `reason_route_matrix()`  
**Audit** : `orchestrator/team/ollama_audit.py` (Atlas / admin_infra)  
**Cline** : `docs/cline_local_llm.md`

---

## Principe

Une seule matrice pour **Cursor**, **Cline**, **Team (Atlas, Thémis, …)** et **Pilot** :

1. Le code (`reason_route_matrix`) est la source exécutable.
2. Ce document est la source lisible humaine / agents.
3. L’env prod (`/etc/lbg-ia-mmo.env`) doit coller à la matrice.
4. Atlas alerte si un modèle configuré est **absent** sur l’hôte attendu.

**Ne pas réintroduire `gemma3:4b` sur 111.**

**Team REASON heavy `.110`** : `llama-server :8085/v1`, Ollama `:11434` OFF. Le service expose actuellement
`huihui_ai/qwen3-coder-abliterated:30b`; `LBG_REASON_HEAVY_SINGLE_MODEL` unifie les profils lourds sur ce modèle.
Cette configuration privilégie la disponibilité au détriment de la spécialisation PM/dialogue/forge.
Garde-fous de présentation = maturité **A/B/C** (prompts).
Legacy disque OK : `huihui_ai/qwen3.5-abliterated:9b`, `huihui_ai/Qwen3.8-abliterated:27b`, `qwen2.5:3b`, `llama3.2:3b` — **plus routés**.  
`gemma4:e2b` (censuré) : **retiré** de `.111` (2026-10-01) — remplacé par `huihui_ai/gemma-4-abliterated:e2b`.

Tags **Ollama natifs `huihui_ai/*`** préférés aux pulls `hf.co/HauhauCS/...` (erreurs load Qwen3.5 signalées sur HF).

---

## Remplacement 2026-09-20 (≤12B Uncensored)

| Avant | Après (Ollama) | Équiv. HF trending |
|-------|----------------|--------------------|
| `huihui_ai/Qwen3.8-abliterated:27b` → `:9b` | `huihui_ai/gemma-4-abliterated:12b` | [HauhauCS/Gemma4-12B-QAT-Uncensored…](https://huggingface.co/HauhauCS/Gemma4-12B-QAT-Uncensored-HauhauCS-Balanced) |
| `gemma4:e2b` | `huihui_ai/gemma-4-abliterated:e2b` | [HauhauCS/Gemma-4-E2B-Uncensored…](https://huggingface.co/HauhauCS/Gemma-4-E2B-Uncensored-HauhauCS-Aggressive) |
| `qwen2.5:3b` | `huihui_ai/qwen3.5-abliterated:2B` | HauhauCS/Qwen3.5-2B-Uncensored / MiniCPM5-2B abliterated |
| `llama3.2:3b` | `huihui_ai/qwen3.5-abliterated:0.8B` | petit fast uncensored (pas d’équivalent Llama3.2 fiable en lib Ollama) |

Pull :

```bash
# .111
ollama pull huihui_ai/qwen3.5-abliterated:2B
ollama pull huihui_ai/qwen3.5-abliterated:0.8B
ollama pull huihui_ai/gemma-4-abliterated:e2b
```

Sur `.110`, ne pas lancer `ollama pull` : Ollama est volontairement arrêté; le modèle heavy actif est servi par
`llama-server`. Pour changer ce modèle, ajuster la configuration du serveur et `LBG_REASON_HEAVY_SINGLE_MODEL`.

---

## Inventaire validé

| Hôte | Rôle | Modèles routés |
|------|------|----------------|
| **`.10` Turbo GPU** *(Option 3 : boot 0 Go VRAM — RTX 3060 12 Go + 32 Go DDR4-2667 dual-channel, Ollama OFF, WSL `:2222` OFF)* | **Boot unique** : `LBG-Win10-BootStack` (`boot_win10_stack.ps1`) → `Agent_IA :5005` + `ComfyUI :8188` idle (0 Go VRAM).<br>**Gladys Dev Agent (multi-URL / multi-modèles prioritaire)** : **1) `llama-server :8085/v1`** — profil par défaut **`cascade3`** (`53,28 tok/s` moy. / `55,78` code / `48,44` JSON valid=True, `15,71 Go` RAM, `enable_thinking: true` requis pour `<tool_call>`) via `POST /llama/switch {"profile":"cascade3"}` (`APPLY_CASCADE3_WIN10.cmd`), `qwen4` (`moe7000_mtp_on`, `39,25 tok/s`) conservé en profil explicite de secours (`APPLY_QWEN4_MTP_WIN10.cmd`) ; **2) Strata `.10:8080/v1`** en secours 128K (`Agent_IA :5005` `/strata/status\|start\|stop`, garde-fou `comfyui_busy`, auth Bearer hors Git), circuit-breaker 120 s.<br>**Compagnon & Visio** : `llama-server :8085/v1` retiré du boot quotidien (manuel uniquement si besoin vision/visio GPU) ; fallback H24 auto `.111:11434`. | **`cascade-3-30b-a3b`** (`Nemotron-Labs-Cascade-3-30B-A3B-Q4_0.gguf`, `llama-server :8085` : 32K ctx, `--moe-cache-mib 7000`, `-lm none`, `-fit off`, `FA on` — **`53,28 tok/s`**, `enable_thinking: true` pour tool-calling) ; **`qwen4-35b-a3b-ud-iq3_xxs`** (`llama-server :8085` profil `qwen4` `moe7000_mtp_on` `39–46 tok/s`, ou Strata `:8080` secours 128K `24–33 tok/s`, `enable_thinking: false`) ; `huihui_ai/gemma-4-abliterated:E4b-qat` (`gemma4-e4b-96k:latest`) si lancé manuellement |
| **110** heavy | Team REASON / Claude Code / Cline via `llama-server :8085/v1` (CPU only, slot unique ; Ollama `:11434` OFF, pas de Strata, pas de Compagnon) | Modèle unique actif `huihui_ai/qwen3-coder-abliterated:30b`, partagé entre tous les profils REASON heavy (`LBG_REASON_HEAVY_BASE_URL=http://192.168.0.110:8085/v1` aligné sur CT `.100`) |
| **111** light (NUC) | H24 temps réel **Compagnon / Lia** / RAG / PNJ / Piper TTS (`:8098`) — délestage latence isolé du dev | **`lbg-compagnon-e4b-v1`**, **`huihui_ai/gemma-4-abliterated:E4b-qat`** (causerie/chill & fallback H24 via `LBG_OLLAMA_E4B_HOST=111`), **`nomic-embed-text`** (RAG), **`huihui_ai/qwen3.5-abliterated:2B`** (Clean), **`huihui_ai/qwen3.5-abliterated:0.8B`** (Fast), **`prime-npc:custom`** (PNJ Tier 1), **`lfm3`** (1.7B), **`prime-npc:25m`** (PNJ Tier 2/3 ambiance) |

### Mode Turbo GPU opportuniste (`.10` RTX 3060) & Circuit-Breaker (`local_llm_provider.py` + `gladys_agent_loop.py`)

Déployé sur CT `.100` (`/opt/orchestrateur/.env`), validé par `packages/cortex/compagnon_ui/server_overlay/tests/test_turbo_routing.py` :

| Composant | Variables clés | Comportement |
|-----------|----------------|--------------|
| **Compagnon (`LocalLLMProvider` + `visio_stream.py`)** | `LBG_OLLAMA_TURBO_ENABLED=1`, `LBG_OLLAMA_TURBO_URL=http://192.168.0.10:8085/v1`, `LBG_OLLAMA_TURBO_PROBE_TIMEOUT_S=1.5`, `LBG_OLLAMA_TURBO_CHAT_TIMEOUT_S=45`, `LBG_OLLAMA_TURBO_COOLDOWN_S=120`, `LBG_OLLAMA_E4B_HOST=111` | Détecte automatiquement `/v1` (`llama-server`) vs Ollama : probe `/v1/models` 1,5 s, chat/stream `/v1/chat/completions`, `--sleep-idle-seconds 300` libère la VRAM pour ComfyUI. Sur erreur/timeout : circuit-breaker 120 s et bascule transparente H24 vers `.111:11434`. |
| **Gladys Dev Agent (`gladys_agent_loop.py`)** | `LBG_GLADYS_TURBO_ENABLED=1`, `LBG_GLADYS_TURBO_URL=http://192.168.0.10:8085/v1,http://192.168.0.10:8080/v1`, `LBG_GLADYS_TURBO_MODEL=cascade-3-30b-a3b,qwen4-35b-a3b-ud-iq3_xxs`, `LBG_GLADYS_TURBO_API_KEY` *(hors Git)*, `LBG_GLADYS_TURBO_PROBE_TIMEOUT_S=1.5`, `LBG_GLADYS_TURBO_TURN_TIMEOUT_S=90`, `LBG_GLADYS_TURBO_COOLDOWN_S=120`, `LBG_GLADYS_CASCADE3_THINKING=1` | Sonde `/models` dans l'ordre : **`:8085` (`llama-server` `cascade3` Q4_0, `53,28 tok/s` moy., `enable_thinking: true` requis sur Cascade-3 pour `<tool_call>`) prioritaire**, puis **`:8080` (Strata Qwen4 128K, `24–33 tok/s`, `enable_thinking: false`)** en secours, avec `Authorization: Bearer` ; cooldown uniquement si **toutes** les URLs échouent, fallback transparent H24 vers `.110:8085` (`qwen3-coder-abliterated:30b`). |

> `.110` sans GPU : préférer **E4b/2B/9b** pour l’interactif ; **14B/12b-qat** = batch / patient. Qualité type heavy en PoC → Colab T4 (`LBG_REASON_EPHEMERAL_*`, défaut `qwen3.5-abliterated:9b`).

## Profils REASON

| Profil | Env | Défaut | Hôte |
|--------|-----|--------|------|
| `router` / Clean | `LBG_REASON_MODEL_ROUTER` | `huihui_ai/qwen3.5-abliterated:2B` | 111 |
| `json` / Clean | `LBG_REASON_MODEL_JSON` | `huihui_ai/qwen3.5-abliterated:2B` | 111 |
| `fast` | `LBG_REASON_MODEL_FAST` | `huihui_ai/qwen3.5-abliterated:0.8B` | 111 |
| Profils heavy (`default`, `forge`, `code`, `pm`, `dialogue`, `uncensored`, `chill`) | `LBG_REASON_HEAVY_SINGLE_MODEL` | `huihui_ai/qwen3-coder-abliterated:30b` | 110 · `llama-server :8085/v1` |

`LBG_REASON_HEAVY_SINGLE_MODEL` remplace les variables de modèle individuelles pour ces profils; les profils light restent sur `.111`.

### Dialogue maturité + Prométhée

| Cas | Mécanisme |
|-----|-----------|
| PNJ tous paliers | `LBG_DIALOGUE_LLM_MODEL` = gemma-4 abliterated 12b |
| Présentation soft | `maturity_cap` A/B → `format_maturity_guardrails` (pas de swap modèle) |
| Dual-modèle (legacy) | si `LBG_DIALOGUE_LLM_MODEL_UNCENSORED` posé → option B (C → 2e tag) |
| Agent Team **Prométhée** | rôle `contrarian` → profil REASON `uncensored` |

Failover light → heavy : `LBG_REASON_LIGHT_FAILOVER_HEAVY=1`; si `LBG_REASON_HEAVY_SINGLE_MODEL` est défini, il s’applique aussi au failover.

Ollama thinking (Qwen) : `LBG_REASON_OLLAMA_THINK=false` (défaut) et `LBG_DIALOGUE_LLM_OLLAMA_THINK=false`.

> Avec ≤12B, 9b + e2b (~6.6 + 7.2 Go) peuvent coexister plus facilement qu’avec deux ~18 Go.  
> Garder `OLLAMA_MAX_LOADED_MODELS=1` sur 110 si RAM serrée.

---

## Diffusion

| Canal | Mécanisme |
|-------|-----------|
| Cursor | règle `.cursor/rules/local-llm-route-matrix.mdc` (`alwaysApply`) si présente |
| Cline (VS Code) | `docs/cline_local_llm.md` + snippets `docs/cline/providers.*.json` (**Plan=110:9b** / Act=110:12b ; triage 111) |
| Catalogue outils IDE / second avis | ADR [`0023`](adr/0023-catalogue-outils-ide-second-avis.md) — quels clients ont le droit de pointer la matrice |
| Team / Atlas | run `admin_infra` → champ `route_matrix` + mémoire `team/atlas` |
| Env exemple | `infra/secrets/lbg.env.example` |
| Audit LAN | `bash infra/scripts/audit_ollama_110_lan.sh` |
| Dialogue fast Groq | Atlas `admin_infra` → `dialogue_fast_groq` ; sonde `/v1/llm/probe` (priorité `LBG_DIALOGUE_FAST_MODEL`) |
| Cloud uncensored | OpenRouter Venice/Dolphin — `docs/cloud_uncensored.md` ; `dialogue_target=uncensored` |
| Secours API free | Groq (canon) / OpenRouter / HF — `docs/reason_cloud_free_fallback.md` |
| Comparatif cloud free | Kaggle / Colab / Lightning / APIs vs LAN — `docs/llm_cloud_free_vs_local.md` |
| GPU éphémère (PoC) | `LBG_REASON_EPHEMERAL_*` — Colab T4, défaut `huihui_ai/qwen3.5-abliterated:9b` ; voir `docs/reason_ephemeral_colab.md` |

Toute évolution de modèles **doit** mettre à jour : `reason_route_matrix()`, ce fichier, `lbg.env.example`, **`LBG_DIALOGUE_FAST_MODEL`** (+ `GROQ_MODEL_*` si Groq), et l’env prod 140 via `push_secrets_vm.sh`.
