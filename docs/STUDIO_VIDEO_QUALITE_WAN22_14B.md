# Studio Vidéo « Qualité d'abord » — Wan 2.2 I2V A14B GGUF (0 € local RTX 3060)

**Date** : 2026-12-26  
**Hôtes** : VM `lbg-omarchy` (`.143` — Blender 5.2 headless, FFmpeg, orchestration Python) ↔ PC Windows `.10` (ComfyUI `:8188`, RTX 3060 12 Go + 32 Go RAM, `--lowvram`).

Objectif : produire des vidéos **moins fréquentes mais de qualité cinéma maximale à 0 €** en `1080×1920` `24 fps`, sans dérive d'identité ni morphing, sur des durées de **4 s à 60 s**.

---

## 1. Profil par défaut (`QUALITY_FIRST_PROFILE`)

Défini dans [`tools/gladys_cinematic_pipeline.py`](../tools/gladys_cinematic_pipeline.py) (`recommended_backend: "wan22_14b_gguf"` dès que les poids sont installés) :

| Paramètre | Valeur par défaut | Rôle |
|---|---|---|
| `backend` | `wan22_14b_gguf` | `UnetLoaderGGUF` High-Noise + Low-Noise + `WanImageToVideo` (`wan_2.1_vae`) |
| `width × height` | `544×960` (9:16) | Base native rapide et stable sur 12 Go VRAM |
| `frames` / `fps` | `65` / `16.0` | ~`4,06 s` par segment |
| `steps` / `cfg` / `shift` | `6` (`3+3` `KSamplerAdvanced`) / `1.0` / `5.0` | LoRAs `LightX2V 4-step` (High + Low Noise) |
| `upscale_model` | `4x-UltraSharp.pth` → `1080×1920` | Fallback auto FFmpeg Lanczos uniquement si OOM |
| `target_fps` | `24` (`minterpolate`) | Interpolation `16→24 fps` en une seule passe finale |
| `timeout_s` | `3600.0` (1 h) | Absorbe les segments lents en offload `--lowvram` (ex. `41 min 52 s` mesurés) |
| Post-prod | `libx264 -preset slow -crf 17` + grain subtil | Un seul encodage/grade cinéma à la fin (zéro cumul de bruit) |

---

## 2. Installation 1-clic sur Windows `.10`

Double-cliquer (ou lancer en PowerShell) sur `.10` :

```powershell
A:\LBG_Studios\tools\comfyui_win10\INSTALL_WAN22_14B_GGUF.cmd
```

Script sous-jacent : [`tools/comfyui_win10/install_wan22_14b_gguf.ps1`](../tools/comfyui_win10/install_wan22_14b_gguf.ps1) (reprise `curl.exe -C -`, contrôle d'octets exacts, vérification live `/object_info`, option `-Quant Q4_K_S` pour gagner ~`1,7 Go`).

**5 fichiers téléchargés (~`20,3 Go` dans `E:\ComfyUI_models`)** — `umt5_xxl_fp8_e4m3fn_scaled.safetensors` et `wan_2.1_vae.safetensors` sont réutilisés :

| Dossier | Fichier | Taille |
|---|---|---|
| `unet\` | `wan2.2_i2v_high_noise_14B_Q4_K_M.gguf` | `8,99 Go` |
| `unet\` | `wan2.2_i2v_low_noise_14B_Q4_K_M.gguf` | `8,99 Go` |
| `loras\` | `wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors` | `1,14 Go` |
| `loras\` | `wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors` | `1,14 Go` |
| `upscale_models\` | `4x-UltraSharp.pth` | `0,06 Go` |

*(Si ComfyUI ne voit pas les poids après installation : `C:\Agent_IA\restart_comfyui.cmd`.)*

---

## 3. Keyframes cinéma hors T-pose (Blender 5.2)

Wan 2.2 A14B étant très fidèle à l'image de départ, **ne pas partir d'une T-pose** (sinon le modèle garde les bras tendus).

Script réutilisable sur n'importe quel `.vrm` : [`tools/studio_content_engine/blender_render_cinema_keyframes.py`](../tools/studio_content_engine/blender_render_cinema_keyframes.py)

- Alignement des membres en **espace monde par quaternion sur le vecteur réel `head → child.head`** (contourne l'axe `tail` synthétique `+Z` des exports glTF/VRoid).
- Cycles CPU + denoising OpenImageDenoise + AgX (`1080×1920`, éclairage 3 points + rim cyan/ambre + cyclorama sombre).
- Génère **3 cadrages `9:16`** :
  1. `kf01_natural_fullbody.png` : plein pied naturel (bras descendus, socle néon)
  2. `kf02_portrait_cinema.png` : portrait cinéma `85 mm` (buste léger 3/4)
  3. `kf03_threequarter_hero.png` : plan américain 3/4 héroïque (`58 mm`, main à la hanche)

```bash
blender -b --python tools/studio_content_engine/blender_render_cinema_keyframes.py -- \
  --vrm tools/studio_content_engine/output/vrm_factory/Insp_Androide_Ceramique/Insp_Androide_Ceramique.vrm \
  --out-dir tools/studio_content_engine/output/cinema_keyframes/Insp_Androide_Ceramique \
  --samples 16
```

---

## 4. Commandes prêtes à l'emploi

### Vérifier la disponibilité live
```bash
packages/cortex/.venv/bin/python tools/gladys_cinematic_pipeline.py capabilities
```

### Plan unique héros (`~4 s`, `1080×1920`, `24 fps`)
```bash
packages/cortex/.venv/bin/python -u tools/gladys_cinematic_pipeline.py quality-clip \
  --image transfert_temp/kf_androide_03_threequarter.png \
  --prompt "High-end stylized 3D CGI cinematic portrait..." \
  --output transfert_temp/hero_clip_1080p_24fps.mp4 \
  --timeout-s 3600
```

### Séquence longue résumable (`12 s` continu ou `24–60 s` multi-angles + musique)
```bash
packages/cortex/.venv/bin/python -u tools/gladys_cinematic_pipeline.py quality-sequence \
  --plan tools/studio_content_engine/output/sequences/androide_multishot_24s/plan_multishot_24s.json
```

Fonctionnement de `quality-sequence` :
- **Reprise automatique (`state.json`)** : saute tout segment `*_raw.mp4` déjà rendu (`> 50 Ko` et durée `> 0,5 s`). Si `.10` s'éteint à `00:15`, il suffit de relancer la même commande le lendemain.
- **Chaînage *last-frame* sans micro-gel** : pour `seg >= 2`, extrait la dernière frame brute (`16 fps`, sans grain/grade) et applique `trim=start_frame=1` dans FFmpeg avant concaténation.
- **Multi-angles Blender** : repart d'une keyframe fraîche à chaque nouveau `shot` (0 % de dérive sur toute la durée).
- **Audio optionnel** : champ `"audio_path"` → fondu entrant/sortant AAC `192 kbps`, `-shortest`.

Exemple minimal de plan JSON :
```json
{
  "name": "mon_clip_24s",
  "work_dir": "tools/studio_content_engine/output/sequences/mon_clip_24s",
  "output_mp4": "transfert_temp/mon_clip_24s_1080p_24fps.mp4",
  "audio_path": "chemin/vers/musique.m4a",
  "timeout_s": 3600.0,
  "shots": [
    {
      "id": "shot01_fullbody",
      "start_image": "transfert_temp/kf_01.png",
      "segments": 2,
      "seed": 101,
      "prompts": ["Prompt segment 1...", "Prompt segment 2..."]
    }
  ]
}
```

### Benchmark comparatif reproductible (14B vs 5B)
```bash
packages/cortex/.venv/bin/python -u tools/bench_wan22_14b_vs_5b.py
```

---

## 5. Benchmarks mesurés sur RTX 3060 12 Go (`.10:8188`)

| Test | Moteur / Config | Sortie | Temps mesuré | Constat visuel |
|---|---|---|---|---|
| **Anubis 5B baseline** | `wan22_ti2v` `512×896`, `97f` @ 24 fps, `20 steps` | `368 Ko` | `11 min 52 s` | Propre `< 1,5 s`, puis déformation museau/oreilles et spots du fond |
| **Anubis 5B max HD** | `wan22_ti2v` `704×1280` → `1080p`, `73f`, `28 steps` | `3,0 Mo` | `13 min 15 s` | Net, zéro morphing, mais quasi figé |
| **Anubis 14B** | `wan22_14b_gguf` `544×960` + `4x-UltraSharp`, `65f` @ 16 fps, `6 steps` | `5,1 Mo` | `~30 min` | **Gros bond** : collier doré/fourrure/yeux ultra nets, vrai mouvement sans morphing |
| **Avatar 14B (T-pose)** | `wan22_14b_gguf` + `4x-UltraSharp`, `65f` @ 16 fps, `6 steps` | `4,6 Mo` | `29 min 26 s` | Visage très net mais bloqué en T-pose (d'où le passage aux keyframes Blender) |
| **Avatar 14B (hors T-pose `03_threequarter`)** | `quality-clip` `1080×1920`, `24 fps` (`95f`, `3,96 s`) | `3,6 Mo` | `36 min 16 s` + `1 min 33 s` post-prod | Pose 3/4 impeccable, cheveux vivants, sourire progressif, piqué `4x-UltraSharp` |
| **Test #1 — Plan continu (`12 s`)** | `quality-sequence` 3 segments chaînés `1080×1920` `24 fps` (`287f`, `11,96 s`) | `13 Mo` | `31 min 13 s` + `30 min 30 s` (`seg01` réutilisé) + `4 min 23 s` stitch | Coutures invisibles (`3→4 s`, `7→8 s`), zéro dérive d'identité, clignements naturels |
| **Test #2 — Multi-angles (`24 s` + audio)** | `quality-sequence` 3 angles × 2 segs (`578f`, `24,08 s`, `AAC 44,1 kHz`) | `25 Mo` | `30 min 28 s` + `30 min 25 s` + (×2 réutilisés) + `41 min 52 s` + `28 min 13 s` + `8 min 49 s` stitch | **Meilleur format** : demi-tour profil propre, cut net vers 3/4, gros plan `85 mm` bluffant |

> **Règle d'or** : pour des vidéos longues à tenue irréprochable en 0 € local, utiliser un **montage multi-angles Blender** (1 keyframe fraîche toutes les **8 s** = 2 segments chaînés *last-frame*), assemblé en une passe `16→24 fps` + musique.

---

## 6. Tests unitaires

```bash
packages/cortex/.venv/bin/ruff check tools/gladys_cinematic_pipeline.py tools/bench_wan22_14b_vs_5b.py tools/studio_content_engine/blender_render_cinema_keyframes.py tools/tests/test_studio_video_pipelines.py
packages/cortex/.venv/bin/python -m pytest tools/tests/test_studio_video_pipelines.py -v
```
