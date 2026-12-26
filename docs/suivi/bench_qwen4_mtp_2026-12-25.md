# Benchmark Qwen 4 — Strata (`:8080`) vs `llama.cpp` MTP (`:8086`)

- **Date** : `2026-12-26T11:01:38+00:00`
- **Statut** : `merged_win10_json`
- **Note** : Fusionné depuis `bench_qwen4_mtp_win10.json` (modèle `Qwen4-35B-A3B-UD-IQ3_XXS-00001-of-00002.gguf`).
- **Recommandation** : Profil `:8086` mesuré à 39.25 tok/s (`moe7000_mtp_on`) — relancer Strata pour comparer. Rester sur Qwen 4.

## Test `llama.cpp` cache experts + FA/MTP (`:8086`, profil `moe7000_mtp_on`)

| Prompt | Latence (s) | Tokens | tok/s wall | tok/s moteur | JSON valide |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `discussion` | 7.315 | 103 | 14.08 | 30.24 | - |
| `code_python` | 8.345 | 320 | 38.35 | 41.13 | - |
| `json_tool_call` | 1.997 | 45 | 22.53 | 46.38 | ❌ |

## Sweep profils RTX 3060 (`.10:8086`)

| Profil | Cache MoE (MiB) | FA | MTP | Moy. eval tok/s | JSON |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `moe7000_mtp_on` | 7000 | ✅ | ✅ | 39.25 | ❌ |
| `moe7000_mtp_off` | 7000 | ✅ | ❌ | 34.61 | ❌ |
| `moe8500_mtp_on` | 8500 | ✅ | ✅ | 27.65 | ❌ |

## Commande 1-clic Windows `.10` (port isolé `:8086`)

```cmd
A:\LBG_Studios\tools\BENCH_QWEN4_MTP_WIN10.cmd
```
