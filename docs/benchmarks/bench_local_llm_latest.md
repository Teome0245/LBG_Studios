# Benchmark LLM Locaux LBG Studios

- **Date** : 2026-12-07 10:21:24 (baselines `.110`/`.10` : 09:51:50 ; `qwen4_110` : 10:21:24)
- **Protocole** : `speed_fr` (synthèse 5 phrases), `code_exec` (4 tests unitaires `sort_semver`), `json_tool` (JSON strict)

| Cible | Modèle | Statut | Prefill (tok/s) | Gen (tok/s) | Latence FR | Code (`/4`) | JSON strict |
|---|---|---|---|---|---|---|---|
| `110` | `huihui_ai/qwen3-coder-abliterated:30b` | OK | 17.4 | 13.0 | 19.36s | 4/4 | OK |
| `qwen4_110` | `qwen4-35b-a3b-uncensored:iq2_xs` | OK | 5.9 | 8.2 | 36.01s | 0/4 | OK |
| `10` | `gemma4-e4b-96k:latest` | OK | 522.6 | 61.5 | 76.8s | 0/4 | KO |
