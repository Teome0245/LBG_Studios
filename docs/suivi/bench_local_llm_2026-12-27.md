# Benchmark LLM Local — Fin 2026 (`Qwen4` vs `Agent-Venus` vs `Cascade-3` vs `QEngine`)

**Mis à jour** : `2026-12-28 19:00 UTC`  
**Cibles LAN** : `.10` (RTX 3060 12 Go VRAM + 32 Go RAM, Option 3 boot 0 Go VRAM) · `.110` (CPU-only 29,6 Go RAM, H24)

## Référence déjà mesurée (baseline `.10`)

- **Qwen4-35B-A3B moe7000_mtp_on (réf. 2026-12-26)** (`.10:8086`) : **39.25 tok/s** moy. (code `41.13`, JSON `46.38`, discussion `30.24`).

## Résultats mesurés

| Cible / Candidat | Modèle | Statut | Eval moy. (tok/s) | Prompt moy. (tok/s) | JSON valide | Root-cause log |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `.110:8085 (baseline CPU)` | `huihui_ai/qwen3-coder-abliterated:30b` | `completed` | **3.72** | 10.95 | OK | NON |
| `.10:cascade3` | `Nemotron-Labs-Cascade-3-30B-A3B-Q4_0.gguf` | `completed` | **53.28** | 74.09 | OK | - |

## Détail par prompt

### .110:8085 (baseline CPU) (`http://192.168.0.110:8085`)
- `discussion` : **5.23 tok/s** (prompt 2.12 tok/s, 140 tok en 42.902 s)
- `code_python` : **3.27 tok/s** (prompt 4.51 tok/s, 280 tok en 92.378 s)
- `json_tool_call` : **2.34 tok/s** (prompt 4.69 tok/s, 27 tok en 19.738 s) · json_valid=True
- `long_context_debug` : **4.04 tok/s** (prompt 32.49 tok/s, 82 tok en 68.243 s) · root_cause_hit=False

### .10:8086 — cascade3 (`Nemotron-Labs-Cascade-3-30B-A3B-Q4_0.gguf`)
- Flags : `-ngl 99 --cpu-moe --moe-cache-mib 7000 --moe-cache-cpu-share 0.9 -lm none -fit off -c 32768 -b 512 -ub 512 -np 1 -fa on -t 14 --jinja`
- Chargement : ~`185 s` · RAM hôte `llama-server` : **`15.71 Go`** · Gain vs Qwen4 MTP (`39.25 tok/s`) : **`+35.7 %`**
- `discussion` : **55.64 tok/s** (prompt 37.67 tok/s, 3.423 s)
- `code_python` : **55.78 tok/s** (prompt 110.82 tok/s, 5.331 s)
- `json_tool_call` : **48.44 tok/s** (prompt 73.78 tok/s, 1.472 s) · json_valid=True

## Lancer les candidats sur Windows `.10` (0 Go VRAM au boot)

```cmd
A:\LBG_Studios\tools\llama_win10\BENCH_CANDIDATES_WIN10.cmd
```

Puis fusionner sur `.143` :

```bash
python3 tools/bench_local_llm_2026.py --target 110 --merge-win10-json transfert_temp/bench_candidates_win10.json
```
