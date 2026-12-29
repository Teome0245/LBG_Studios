---
trigger: model_decision
description: Matrice LLM locale 10 turbo GPU (Strata) / 110 heavy / 111 light, routage Ollama Compagnon et Team — appliquer dès qu’on touche reason_llm, Ollama, Colab, ou modèles compagnon
---

# Matrice LLM locale

Source exécutable : `packages/cortex/orchestrator/team/reason_llm.py` → `reason_route_matrix()`.
Source lisible : `packages/cortex/docs/local_llm_route_matrix.md`.

- **`.10` Turbo GPU opportuniste — Option 3 : boot 0 Go VRAM (RTX 3060 12 Go + 32 Go DDR4-2667 dual-channel, Ollama OFF, WSL `:2222` OFF)** :
  - **Boot propre unique** : tâche `LBG-Win10-BootStack` (`boot_win10_stack.ps1`) → `Agent_IA :5005` (session interactive) + `ComfyUI :8188` (idle, 0 Go VRAM). Zéro LLM lancé au boot, doublons `HKCU\Run` / `shell:startup` / `LBG-LlamaServer-*` nettoyés.
  - **Gladys Dev Agent (`LBG_GLADYS_TURBO_*`)** : liste prioritaire `LBG_GLADYS_TURBO_URL=http://192.168.0.10:8085/v1,http://192.168.0.10:8080/v1` et `LBG_GLADYS_TURBO_MODEL=cascade-3-30b-a3b,qwen4-35b-a3b-ud-iq3_xxs` : **1) `llama-server :8085/v1`** — profil par défaut **`cascade3`** (`Nemotron-Labs-Cascade-3-30B-A3B-Q4_0.gguf`, 32K ctx, `--moe-cache-mib 7000`, `-lm none`, `-fit off`, `FA on`, **`53,28 tok/s` moy. / `55,78` code / `55,64` discussion / `48,44` JSON valid=True / `74,09` prompt**, `15,71 Go` RAM, à la demande via `POST /llama/switch {"profile":"cascade3"}` / `APPLY_CASCADE3_WIN10.cmd`, `qwen4` `moe7000_mtp_on` conservé en profil explicite de secours), **2) Strata `.10:8080/v1`** en secours 128K (`qwen4-35b-a3b-ud-iq3_xxs`, `24–33 tok/s`, auth Bearer via `LBG_GLADYS_TURBO_API_KEY` hors Git, `GET /strata/status`, `POST /strata/start|stop`, garde-fou `comfyui_busy`), `enable_thinking: false`, `LBG_GLADYS_TURBO_TURN_TIMEOUT_S=90`, circuit-breaker 120 s (uniquement si les deux échouent), fallback H24 automatique sur `.110:8085` (`huihui_ai/qwen3-coder-abliterated:30b`).
  - **Compagnon / Visio (`LBG_OLLAMA_TURBO_*`)** : `llama-server :8085/v1` retiré du boot quotidien (manuel uniquement via `start_gemma4_12b_96k.ps1` si besoin vision/visio GPU) ; fallback H24 automatique sur `.111:11434`.
- **`.110` heavy (CPU only — `llama-server :8085/v1`, Ollama OFF, pas de Strata, pas de Compagnon)** : `huihui_ai/qwen3-coder-abliterated:30b` (code/patchs MoE 30B-A3B sur `:8085`, RAM sanctuarisée 29,6 Go, slot unique partagé Claude Code / Cline / Team REASON). Ne pas y migrer le Compagnon ni Strata tant qu'aucun GPU n'est ajouté sur le R720.
- **`.111` light (NUC H24 — Ollama `:11434` + Piper `:8098`)** : **Compagnon / Lia H24** (`lbg-compagnon-e4b-v1`, `huihui_ai/gemma-4-abliterated:E4b-qat`, `LBG_OLLAMA_E4B_HOST=111`), RAG (`nomic-embed-text`), `huihui_ai/qwen3.5-abliterated:2B` (router/json), `huihui_ai/qwen3.5-abliterated:0.8B` (fast), `prime-npc:custom` (PNJ Tier 1 sur `.246:8787`), `lfm3` (1.7B tri-hybride), `prime-npc:25m` (PNJ Tier 2/3 ambiance). Pas de `gemma4:e2b` legacy ni `e2b`.
- **Colab éphémère** : défaut `huihui_ai/qwen3.5-abliterated:9b` (`LBG_REASON_EPHEMERAL_*` / `LBG_COLAB_MODEL`).
- Qwen & LFM3 : `think: false` (`LBG_REASON_OLLAMA_THINK` / `LBG_DIALOGUE_LLM_OLLAMA_THINK` / réflexion — obligatoire pour éviter la saturation du budget tokens par le thinking).
- Ne pas réintroduire `gemma3:4b` ni `gemma4:e2b` (censuré) sur 111. Préférer tags Ollama `huihui_ai/*`.
