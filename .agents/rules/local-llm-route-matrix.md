---
trigger: model_decision
description: Matrice LLM locale 10 turbo GPU (Strata) / 110 heavy / 111 light, routage Ollama Compagnon et Team — appliquer dès qu’on touche reason_llm, Ollama, Colab, ou modèles compagnon
---

# Matrice LLM locale

Source exécutable : `packages/cortex/orchestrator/team/reason_llm.py` → `reason_route_matrix()`.
Source lisible : `packages/cortex/docs/local_llm_route_matrix.md`.

- **`.10` Turbo GPU opportuniste (RTX 3060 12 Go + 32 Go DDR4-2667 dual-channel, Ollama OFF)** :
  - **Gladys Dev Agent (`LBG_GLADYS_TURBO_*`)** : **Strata `.10:8080/v1`** servant **`qwen4-35b-a3b-ud-iq3_xxs`** (`128K` ctx, `24–33 tok/s` gen, `enable_thinking: false`, auth Bearer via `LBG_GLADYS_TURBO_API_KEY` hors Git, `LBG_GLADYS_TURBO_TURN_TIMEOUT_S=90`, circuit-breaker 120 s), avec fallback H24 automatique sur `.110:8085` (`huihui_ai/qwen3-coder-abliterated:30b`).
  - **Compagnon / Visio (`LBG_OLLAMA_TURBO_*`)** : `llama-server :8085/v1` CUDA (`--sleep-idle-seconds 300`, circuit-breaker 120 s) pour `huihui_ai/gemma-4-abliterated:E4b-qat` (`gemma4-e4b-96k:latest`) quand lancé, avec fallback H24 automatique sur `.111:11434` lorsque Strata occupe la RTX 3060. Installeur 1-clic : `tools/llama_win10/INSTALL_LLAMA_SERVER_WIN10.cmd` ; kit Strata : `tools/TEST_STRATA_QWEN4_WIN10.cmd`.
- **`.110` heavy (CPU only — `llama-server :8085`, Ollama OFF)** : `huihui_ai/qwen3-coder-abliterated:30b` (code/patchs MoE 30B-A3B sur `:8085`, 32k ctx, RAM sanctuarisée 29,6 Go), `huihui_ai/gemma-4-abliterated:12b-qat` (PM/dialogue). Pas de 27B routé. `e2b` retiré.
- **`.111` light (H24)** : `huihui_ai/qwen3.5-abliterated:2B` (router/json / Compagnon LAB), `huihui_ai/qwen3.5-abliterated:0.8B` (fast), `huihui_ai/gemma-4-abliterated:E4b-qat` (causerie/chill & fallback H24 via `LBG_OLLAMA_E4B_HOST=111`), `prime-npc:custom` (PNJ Tier 1 sur `.246:8787`), `lfm3` (1.7B tri-hybride), `prime-npc:25m` (PNJ Tier 2/3 ambiance). Pas de `gemma4:e2b` legacy ni `e2b`.
- **Colab éphémère** : défaut `huihui_ai/qwen3.5-abliterated:9b` (`LBG_REASON_EPHEMERAL_*` / `LBG_COLAB_MODEL`).
- Qwen & LFM3 : `think: false` (`LBG_REASON_OLLAMA_THINK` / `LBG_DIALOGUE_LLM_OLLAMA_THINK` / réflexion — obligatoire pour éviter la saturation du budget tokens par le thinking).
- Ne pas réintroduire `gemma3:4b` ni `gemma4:e2b` (censuré) sur 111. Préférer tags Ollama `huihui_ai/*`.
