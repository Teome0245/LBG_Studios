# Radar Veille Modèles IA — Fin 2026

**Mis à jour** : `2026-12-27 22:15 UTC`  
**Cibles LAN** : `.10` (RTX 3060 12 Go VRAM + 32 Go RAM) · `.111` (NUC CPU léger H24)

| Type | Dépôt HF | Statut | Licence | MàJ | Téléchargements | Fit LAN | Usage visé |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| `image` | `black-forest-labs/flux-3-image-klein` | `found` | `other` | `2026-11-19` | 128628 | .10 (12 Go VRAM — candidat direct ComfyUI :8188) | Images / Dataset Lia (.10:8188) |
| `tts` | `fishaudio/drama-3` | `found` | `other` | `2026-12-22` | 190876 | .10 ou .111 (à tester selon taille weights/ONNX) | Voix expressive Lia (remplaçant Piper ?) |
| `tts` | `software-mansion/Reverb-TTS` | `found` | `cc-by-nc-4.0` | `2026-12-03` | 24355 | .10 ou .111 (à tester selon taille weights/ONNX) | TTS temps réel local |
| `stt` | `Reson8/Rumble-2-Flash` | `found` | `apache-2.0` | `2026-11-19` | 3505 | .10 ou .111 (à tester selon taille weights/ONNX) | STT réactif Compagnon |
| `video` | `Wan-AI/Wan2.2-I2V-A14B` | `found` | `apache-2.0` | `2025-08-07` | 10459 | .10 (quant GGUF/FP8 recommandé, 12 Go VRAM serrés) | Successeur Wan 2.1 VACE (.10:8188) |
| `llm` | `unsloth/Qwen4-35B-A3B-GGUF` | `found` | `apache-2.0` | `2026-12-09` | 46486217 | .10 (32 Go RAM + 12 Go VRAM via --cpu-moe) | Référence GGUF Qwen 4 (.10) |
| `llm` | `bartowski/Agent-Venus-35BA3B-GGUF` | `found` | `apache-2.0` | `2026-12-24` | 82837 | .10 (IQ2_XS 23,6 Go / IQ1_M 21,8 Go via --cpu-moe ; .110 très serré) | Agentique/code/vision basé Qwen4 (.10 IQ2_XS 23,6 Go) |
| `llm` | `bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF` | `found` | `other` | `2026-12-21` | 121296 | .10 & .110 (Q4_0 18,3 Go / IQ3_XS 19,1 Go, KV-cache très léger) | Debug long contexte / faible KV-cache (.10/.110 Q4_0 18,3 Go) |
| `llm` | `bpx03/Qwen4-35B-A3B-KF4-DenseINT8-QEngine` | `found` | `inconnue` | `2026-12-15` | 2355 | .10 (mode small-VRAM 12 Go + streaming SSD, 46 Go ; 64 Go RAM rec.) | Checkpoint QEngine v2.7.1 RTX (.10 small-VRAM 12 Go, 46 Go SSD) |
| `llm` | `mistralai/NemoChonk-Nano-95B-A7B-Preview` | `found` | `other` | `2026-12-21` | 52407 | .10/.110 hors Q4 (95B-A7B ≈ 50+ Go RAM en Q4 ; tester uniquement IQ2_XXS ou attendre déclinaison ≤35B) | Mistral 5 Nano 95B-A7B officiel (veille taille ≤35B / IQ2) |
| `llm` | `grokked-it/Mistral-5-Nano-95B-A7B-Preview-abliterated-GGUF` | `found` | `other` | `2026-12-19` | 74446 | .10/.110 hors Q4 (95B-A7B ≈ 50+ Go RAM en Q4 ; tester uniquement IQ2_XXS ou attendre déclinaison ≤35B) | Mistral 5 Nano ablitéré GGUF (test faisabilité RAM .10/.110) |
| `llm` | `antirez/mistral-5-nano-gguf` | `found` | `other` | `2026-12-26` | 89775 | .10/.110 hors Q4 (95B-A7B ≈ 50+ Go RAM en Q4 ; tester uniquement IQ2_XXS ou attendre déclinaison ≤35B) | Mistral 5 Nano GGUF communautaire (antirez) |
| `llm` | `mistralai/NemoChonk-Flash-422B-A24B-Preview` | `found` | `other` | `2026-12-18` | 12088 | Hors portée LAN actuel (422B MoE — référence veille uniquement) | Mistral 5 Flash 422B-A24B (référence frontier open-weight) |

## Fichiers notables détectés

- **black-forest-labs/flux-3-image-klein** : `ae.safetensors`, `model.safetensors`, `text_encoder/model-00001-of-00002.safetensors`, `text_encoder/model-00002-of-00002.safetensors`, `transformer/diffusion_pytorch_model-00001-of-00002.safetensors`, `transformer/diffusion_pytorch_model-00002-of-00002.safetensors`
- **fishaudio/drama-3** : `model-00001-of-00015.safetensors`, `model-00002-of-00015.safetensors`, `model-00003-of-00015.safetensors`, `model-00004-of-00015.safetensors`, `model-00005-of-00015.safetensors`, `model-00006-of-00015.safetensors`
- **software-mansion/Reverb-TTS** : `model/runntime/int4/model.safetensors`, `model/runntime/int8/model.safetensors`, `model/safetensors/fp16/model.safetensors`, `model/safetensors/fp32/model.safetensors`, `model/safetensors/int4/model.safetensors`, `model/safetensors/int8/model.safetensors`
- **Reson8/Rumble-2-Flash** : `ctc/ctc_head.safetensors`, `model.safetensors`
- **Wan-AI/Wan2.2-I2V-A14B** : `high_noise_model/diffusion_pytorch_model-00001-of-00006.safetensors`, `high_noise_model/diffusion_pytorch_model-00002-of-00006.safetensors`, `high_noise_model/diffusion_pytorch_model-00003-of-00006.safetensors`, `high_noise_model/diffusion_pytorch_model-00004-of-00006.safetensors`, `high_noise_model/diffusion_pytorch_model-00005-of-00006.safetensors`, `high_noise_model/diffusion_pytorch_model-00006-of-00006.safetensors`
- **unsloth/Qwen4-35B-A3B-GGUF** : `BF16/Qwen4-35B-A3B-BF16-00001-of-00003.gguf`, `BF16/Qwen4-35B-A3B-BF16-00002-of-00003.gguf`, `BF16/Qwen4-35B-A3B-BF16-00003-of-00003.gguf`, `MTP/dflash-Qwen4-35B-A3B-Q4_K_M.gguf`, `MTP/dflash-Qwen4-35B-A3B-Q8_0.gguf`, `MTP/mtp-Qwen4-35B-A3B-BF16.gguf`
- **bartowski/Agent-Venus-35BA3B-GGUF** : `Agent-Venus-35BA3B-IQ1_M.gguf`, `Agent-Venus-35BA3B-IQ2_M.gguf`, `Agent-Venus-35BA3B-IQ2_S.gguf`, `Agent-Venus-35BA3B-IQ2_XS.gguf`, `Agent-Venus-35BA3B-IQ3_M.gguf`, `Agent-Venus-35BA3B-IQ3_XS.gguf`
- **bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF** : `Nemotron-Labs-Cascade-3-30B-A3B-IQ2_XXS.gguf`, `Nemotron-Labs-Cascade-3-30B-A3B-IQ3_M.gguf`, `Nemotron-Labs-Cascade-3-30B-A3B-IQ3_XS.gguf`, `Nemotron-Labs-Cascade-3-30B-A3B-Q3_K_L.gguf`, `Nemotron-Labs-Cascade-3-30B-A3B-Q3_K_M.gguf`, `Nemotron-Labs-Cascade-3-30B-A3B-Q3_K_S.gguf`
- **bpx03/Qwen4-35B-A3B-KF4-DenseINT8-QEngine** : `base.safetensors`, `experts-00.safetensors`, `experts-01.safetensors`, `experts-02.safetensors`, `experts-03.safetensors`, `experts-04.safetensors`
- **mistralai/NemoChonk-Nano-95B-A7B-Preview** : `consolidated-00001-of-00004.safetensors`, `consolidated-00002-of-00004.safetensors`, `consolidated-00003-of-00004.safetensors`, `consolidated-00004-of-00004.safetensors`
- **grokked-it/Mistral-5-Nano-95B-A7B-Preview-abliterated-GGUF** : `Mistral-5-Nano-95B-A7B-abliterated-IQ3_M.gguf`, `Mistral-5-Nano-95B-A7B-abliterated-MXFP4-Q8_0.gguf`, `mmproj-Mistral-5-Nano-95B-A7B-F16.gguf`
- **antirez/mistral-5-nano-gguf** : `NemoChonk-Nano-95B-A7B-Preview-Q8_0-IQ2_XXS-Q2_K.gguf`, `NemoChonk-Nano-95B-A7B-Preview-Q8_0-MXFP4-Q2_K.gguf`, `NemoChonk-Nano-95B-A7B-Preview-Q8_0-MXFP4.gguf`, `NemoChonk-Nano-95B-A7B-Preview-Q8_0-Q2_K.gguf`, `NemoChonk-Nano-95B-A7B-Preview-Q8_0-TQ2-TQ2_5-block.gguf`
- **mistralai/NemoChonk-Flash-422B-A24B-Preview** : `consolidated-00001-of-00013.safetensors`, `consolidated-00002-of-00013.safetensors`, `consolidated-00003-of-00013.safetensors`, `consolidated-00004-of-00013.safetensors`, `consolidated-00005-of-00013.safetensors`, `consolidated-00006-of-00013.safetensors`
