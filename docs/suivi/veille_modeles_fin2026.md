# Radar Veille Modèles IA — Fin 2026

**Mis à jour** : `2026-12-25 23:42 UTC`  
**Cibles LAN** : `.10` (RTX 3060 12 Go VRAM + 32 Go RAM) · `.111` (NUC CPU léger H24)

| Type | Dépôt HF | Statut | Licence | MàJ | Téléchargements | Fit LAN | Usage visé |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| `image` | `black-forest-labs/flux-3-image-klein` | `found` | `other` | `2026-11-19` | 129793 | .10 (12 Go VRAM — candidat direct ComfyUI :8188) | Images / Dataset Lia (.10:8188) |
| `tts` | `fishaudio/drama-3` | `found` | `other` | `2026-12-22` | 191173 | .10 ou .111 (à tester selon taille weights/ONNX) | Voix expressive Lia (remplaçant Piper ?) |
| `tts` | `software-mansion/Reverb-TTS` | `found` | `cc-by-nc-4.0` | `2026-12-03` | 24842 | .10 ou .111 (à tester selon taille weights/ONNX) | TTS temps réel local |
| `stt` | `Reson8/Rumble-2-Flash` | `found` | `apache-2.0` | `2026-11-19` | 3702 | .10 ou .111 (à tester selon taille weights/ONNX) | STT réactif Compagnon |
| `video` | `Wan-AI/Wan2.2-I2V-A14B` | `found` | `apache-2.0` | `2025-08-07` | 10356 | .10 (quant GGUF/FP8 recommandé, 12 Go VRAM serrés) | Successeur Wan 2.1 VACE (.10:8188) |
| `llm` | `unsloth/Qwen4-35B-A3B-GGUF` | `found` | `apache-2.0` | `2026-12-09` | 44439967 | .10 (32 Go RAM + 12 Go VRAM via --cpu-moe) | Référence GGUF Qwen 4 (.10) |
| `llm` | `mistralai/NemoChonk-Nano-95B-A7B-Preview` | `found` | `other` | `2026-12-21` | 47052 | .10/.110 hors Q4 (95B-A7B ≈ 50+ Go RAM en Q4 ; tester uniquement IQ2_XXS ou attendre déclinaison ≤35B) | Mistral 5 Nano 95B-A7B officiel (veille taille ≤35B / IQ2) |
| `llm` | `grokked-it/Mistral-5-Nano-95B-A7B-Preview-abliterated-GGUF` | `found` | `other` | `2026-12-19` | 58362 | .10/.110 hors Q4 (95B-A7B ≈ 50+ Go RAM en Q4 ; tester uniquement IQ2_XXS ou attendre déclinaison ≤35B) | Mistral 5 Nano ablitéré GGUF (test faisabilité RAM .10/.110) |
| `llm` | `antirez/mistral-5-nano-gguf` | `found` | `other` | `2026-12-18` | 68491 | .10/.110 hors Q4 (95B-A7B ≈ 50+ Go RAM en Q4 ; tester uniquement IQ2_XXS ou attendre déclinaison ≤35B) | Mistral 5 Nano GGUF communautaire (antirez) |
| `llm` | `mistralai/NemoChonk-Flash-422B-A24B-Preview` | `found` | `other` | `2026-12-18` | 10702 | Hors portée LAN actuel (422B MoE — référence veille uniquement) | Mistral 5 Flash 422B-A24B (référence frontier open-weight) |

## Fichiers notables détectés

- **black-forest-labs/flux-3-image-klein** : `ae.safetensors`, `model.safetensors`, `text_encoder/model-00001-of-00002.safetensors`, `text_encoder/model-00002-of-00002.safetensors`, `transformer/diffusion_pytorch_model-00001-of-00002.safetensors`, `transformer/diffusion_pytorch_model-00002-of-00002.safetensors`
- **fishaudio/drama-3** : `model-00001-of-00015.safetensors`, `model-00002-of-00015.safetensors`, `model-00003-of-00015.safetensors`, `model-00004-of-00015.safetensors`, `model-00005-of-00015.safetensors`, `model-00006-of-00015.safetensors`
- **software-mansion/Reverb-TTS** : `model/runntime/int4/model.safetensors`, `model/runntime/int8/model.safetensors`, `model/safetensors/fp16/model.safetensors`, `model/safetensors/fp32/model.safetensors`, `model/safetensors/int4/model.safetensors`, `model/safetensors/int8/model.safetensors`
- **Reson8/Rumble-2-Flash** : `ctc/ctc_head.safetensors`, `model.safetensors`
- **Wan-AI/Wan2.2-I2V-A14B** : `high_noise_model/diffusion_pytorch_model-00001-of-00006.safetensors`, `high_noise_model/diffusion_pytorch_model-00002-of-00006.safetensors`, `high_noise_model/diffusion_pytorch_model-00003-of-00006.safetensors`, `high_noise_model/diffusion_pytorch_model-00004-of-00006.safetensors`, `high_noise_model/diffusion_pytorch_model-00005-of-00006.safetensors`, `high_noise_model/diffusion_pytorch_model-00006-of-00006.safetensors`
- **unsloth/Qwen4-35B-A3B-GGUF** : `BF16/Qwen4-35B-A3B-BF16-00001-of-00003.gguf`, `BF16/Qwen4-35B-A3B-BF16-00002-of-00003.gguf`, `BF16/Qwen4-35B-A3B-BF16-00003-of-00003.gguf`, `MTP/dflash-Qwen4-35B-A3B-Q4_K_M.gguf`, `MTP/dflash-Qwen4-35B-A3B-Q8_0.gguf`, `MTP/mtp-Qwen4-35B-A3B-BF16.gguf`
- **mistralai/NemoChonk-Nano-95B-A7B-Preview** : `consolidated-00001-of-00004.safetensors`, `consolidated-00002-of-00004.safetensors`, `consolidated-00003-of-00004.safetensors`, `consolidated-00004-of-00004.safetensors`
- **grokked-it/Mistral-5-Nano-95B-A7B-Preview-abliterated-GGUF** : `Mistral-5-Nano-95B-A7B-abliterated-IQ3_M.gguf`, `Mistral-5-Nano-95B-A7B-abliterated-MXFP4-Q8_0.gguf`, `mmproj-Mistral-5-Nano-95B-A7B-F16.gguf`
- **antirez/mistral-5-nano-gguf** : `NemoChonk-Nano-95B-A7B-Preview-Q8_0-IQ2_XXS-Q2_K.gguf`, `NemoChonk-Nano-95B-A7B-Preview-Q8_0-MXFP4-Q2_K.gguf`, `NemoChonk-Nano-95B-A7B-Preview-Q8_0-MXFP4.gguf`, `NemoChonk-Nano-95B-A7B-Preview-Q8_0-Q2_K.gguf`
- **mistralai/NemoChonk-Flash-422B-A24B-Preview** : `consolidated-00001-of-00013.safetensors`, `consolidated-00002-of-00013.safetensors`, `consolidated-00003-of-00013.safetensors`, `consolidated-00004-of-00013.safetensors`, `consolidated-00005-of-00013.safetensors`, `consolidated-00006-of-00013.safetensors`
