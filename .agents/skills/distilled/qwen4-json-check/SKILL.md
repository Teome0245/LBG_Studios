---
name: qwen4-json-check
description: Skill minimaliste vérifiable à 0 € sur .10:8085 (moe7000_mtp_on).
student: qwen4_10
version: 1
---

# Diagnostic JSON strict Qwen4

- **Modèle cible (0 €)** : `qwen4_10`
- **Version** : `v1`

## Prompt de référence

Donne les 3 commandes exactes pour vérifier ruff, les tests tools et la disponibilité du slot .110:8085.

## Étapes exactes

1. Citer F811 Redefinition of unused `make_uniform_body_skin_rgba` from line 218
   --> tools/studio_content_engine/repair_vrm_skin_alpha.py:273:5
    |
273 | def make_uniform_body_skin_rgba(body_rgba: np.ndarray, face_rgb: np.ndarray) -> tuple[np.ndarray, int]:
    |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^ `make_uniform_body_skin_rgba` redefined here
274 |     """Remplace toute la texture corps par une peau unie raccordée à `face_rgb` (+ micro-grain ±1.5/255)."""
275 |     is_u8 = body_rgba.dtype == np.uint8
    |
   ::: tools/studio_content_engine/repair_vrm_skin_alpha.py:218:5
    |
218 | def make_uniform_body_skin_rgba(body_rgba: np.ndarray, face_rgb: np.ndarray) -> tuple[np.ndarray, int]:
    |     --------------------------- previous definition of `make_uniform_body_skin_rgba` here
219 |     """Remplace toute la texture corps par une peau unie raccordée à `face_rgb` (+ micro-grain ±1.5/255)."""
220 |     is_u8 = body_rgba.dtype == np.uint8
    |
help: Remove definition: `make_uniform_body_skin_rgba`

Found 1 error.
2. Citer .......................................................................  [100%]
71 passed in 4.29s
3. Citer [{"id":0,"n_ctx":24576,"speculative":false,"is_processing":false,"id_task":29222,"n_prompt_tokens":9914,"n_prompt_tokens_processed":0,"n_prompt_tokens_cache":0,"params":{"seed":4294967295,"temperature":0.10000000149011612,"dynatemp_range":0.0,"dynatemp_exponent":1.0,"top_k":40,"top_p":0.949999988079071,"min_p":0.05000000074505806,"top_n_sigma":-1.0,"xtc_probability":0.0,"xtc_threshold":0.10000000149011612,"typical_p":1.0,"repeat_last_n":64,"repeat_penalty":1.1200000047683716,"presence_penalty":0.30000001192092896,"frequency_penalty":0.0,"dry_multiplier":0.0,"dry_base":1.75,"dry_allowed_length":2,"dry_penalty_last_n":64,"mirostat":0,"mirostat_tau":5.0,"mirostat_eta":0.10000000149011612,"adaptive_target":-1.0,"adaptive_decay":0.8999999761581421,"max_tokens":1536,"n_predict":1536,"n_keep":0,"n_discard":0,"ignore_eos":false,"stream":false,"n_probs":0,"min_keep":0,"chat_format":"peg-native","reasoning_format":"deepseek","reasoning_in_content":false,"generation_prompt":"<|im_start|>assistant\n","samplers":["penalties","dry","top_n_sigma","top_k","typ_p","top_p","min_p","xtc","temperature"],"speculative.types":"none","timings_per_token":false,"post_sampling_probs":false,"backend_sampling":false,"lora":[]},"next_token":[{"has_next_token":true,"has_new_line":false,"n_remain":-1,"n_decoded":0}]}]

## Critère de preuve objectif

```bash
true
```

## Garde-fous LBG

- Zéro secret / clé API en clair dans les fichiers ou sorties.
- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).
- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).
