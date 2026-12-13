# Local LLM Bench Matrix

## Objectif

Comparer les modèles locaux LBG sur les usages prioritaires :
- raisonnement
- code
- routage agentique
- JSON / actions structurées

Corpus courant : `docs/local_llm_bench_prompts.json` (`v1`, cas minimaux reproductibles LBG).

Runner : `infra/scripts/run_local_llm_bench.py`.

Exemple :

```bash
python infra/scripts/run_local_llm_bench.py \
  --base-url http://192.168.0.111:11434 \
  --model huihui_ai/qwen3.5-abliterated:2B \
  --repeats 3 --pause-s 1 \
  --output tmp/local_llm_bench/qwen2b.json
```

Le rapport contient la sonde `/v1/models`, la latence totale, les tokens
d'entrée/sortie et le débit de sortie estimé. Les serveurs qui n'exposent pas
`usage` gardent le débit à zéro plutôt que d'inventer une mesure.

### Premier relevé `.111`

Le 10/12/2026, `huihui_ai/qwen3.5-abliterated:2B` a répondu aux 4 prompts
du corpus en mode séquentiel (`max_tokens=96`, une répétition) :

| prompt | latence totale | débit sortie |
|---|---:|---:|
| router-001 | 12,750 s | 7,529 tok/s |
| json-001 | 9,249 s | 10,380 tok/s |
| reason-001 | 8,873 s | 10,819 tok/s |
| code-001 | 9,211 s | 10,422 tok/s |

Les réponses ont été reçues (`4/4`). Ce relevé mesure la performance, pas la
qualité fonctionnelle; le plafond de 96 tokens tronque volontairement les
réponses longues.

## Dimensions de score

- `latency_s`: temps total de réponse
- `json_valid`: sortie JSON exploitable sans réparation
- `instruction_following`: suit bien la consigne demandée
- `reasoning_quality`: qualité du raisonnement utile
- `code_quality`: qualité du code ou du patch proposé
- `router_discipline`: bon choix d'outil / découpage d'action / prudence

## Barème conseillé

- `0`: inutilisable
- `1`: très faible
- `2`: limite
- `3`: acceptable
- `4`: bon
- `5`: très bon

## Matrice à remplir

| model | host | quant | usage | latency_s | json_valid | instruction_following | reasoning_quality | code_quality | router_discipline | notes |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---|
| gemma4:e2b | 110 | q4 | reason |  |  |  |  |  |  |  |
| gemma4:e2b | 110 | q4 | json_actions |  |  |  |  |  |  |  |
| gemma4:12b | 110 | q4 | code |  |  |  |  |  |  |  |
| gemma4:26b | 110 | q4 | deep_reason |  |  |  |  |  |  |  |
| qwen-14b-instruct | 110 | q4 | code |  |  |  |  |  |  |  |

## Règles de lecture

- on ne compare que des prompts identiques
- on note séparément la qualité et la latence
- la conformité JSON est éliminatoire pour les actions structurées
- les notes doivent pointer vers un exemple utile, pas une impression vague
- le profil `router/json` doit rester plus léger que `code/deep` sauf preuve contraire au bench
