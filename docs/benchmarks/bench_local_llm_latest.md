# Benchmark LLM Locaux LBG Studios

- **Date** : 2026-12-15 00:45:53
- **Protocole** : `speed_fr` (synthèse 5 phrases), `code_exec` (4 tests unitaires `sort_semver`), `json_tool` (JSON strict)

| Cible | Modèle | Statut | Prefill (tok/s) | Gen (tok/s) | Latence FR | Code (`/4`) | JSON strict |
|---|---|---|---|---|---|---|---|
| `110` | `huihui_ai/qwen3-coder-abliterated:30b` | OK | 3.8 | 6.3 | 45.1s | 4/4 | OK |
| `inkling2_10` | `huihui_ai/inkling-2-mini-abliterated` | OK | 29.6 | 22.4 | 8.16s | 0/4 | KO |
