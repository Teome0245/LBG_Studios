# Studio Content Engine V3.5 — Usine Autonome Vidéo (YouTube + TikTok), Micro-Sketches 25s & Boutique Avatars 3D CC0

Pipeline de production et publication 3D **100 % local** (zéro abonnement Cloud récurrent) propulsé par **Lia** (`Compagnon.vrm` sous Three-VRM WebGL déterministe à `30.00 FPS`) et **Blender 5.2 LTS** (Avatar Studio CAS `.143:8090` + Usine de Packs Boutique CC0), couvrant l'ensemble de l'écosystème **LBG Studios** (O1 Compagnon/Gladys, O2 MMO Prime Godot 4.6 SWG+T4C, O3 Joueurs IA, Hardware & Self-Hosting).

---

## 1. Cadencement Automatique & Budget Quota API YouTube (`10 000 u/jour`)

Les 4 timers utilisateur `systemd` (`~/.config/systemd/user/`) orchestrent la chaîne `@LBG-p8k`, le compte TikTok et la boutique itch.io/Gumroad en parallèle sans jamais dépasser le plafond gratuit de **10 000 unités/jour** de YouTube Data API v3 (reset à 09h00 CET) :

| Timer `systemd` | Fréquence & Horaires | Format produit | Cibles de diffusion | Coût Quota YouTube |
|---|---|---|---|---|
| `lbg-content-daily.timer` | **5× / jour** (`09h30, 12h15, 15h30, 18h30, 21h15`) | Shorts 9:16 (`1080×1920`, 30 FPS) : consomme en priorité la file promo packs (`_promo_publish_queue.json`), puis alterne `stage3d` (Tech/MMO parlés) et `music3d` (Clips chorégraphiés) | **YouTube Shorts + TikTok en `//`** (avec retry Playwright auto) | `5 × 1 600 = 8 000 u` |
| `lbg-longform-weekly.timer` | **3× / semaine** (`Mar, Jeu, Dim à 16h30`) | Vidéos Longues 16:9 (`1920×1080`, 7–10 min, style `@KiaraIAFR` + Lia 3D) + Miniature `1280×720` + Chapitres | **YouTube Long-Form** | `1 600 + 50 = 1 650 u` *(jours dédiés → total `9 650 u`)* |
| `lbg-music-weekly.timer` | **1× / semaine** (`Samedi à 13h45`) | **1 Clip Musical Original inédit** : Master `60s` 16:9 complet + **2 Shorts `30s`** (*Part 1* & *Part 2*) | **YouTube 16:9** (Samedi) + **2 Shorts YouTube/TikTok** dans la file | `1 600 + 50 = 1 650 u` *(Samedi → total `9 650 u`)* |
| `lbg-avatar-packs-biweekly.timer` | **2× / semaine** (`Mar & Ven à 10h15`) | **1 Pack Boutique 3D CC0** (4 avatars `.vrm` + `_godot.glb`, miniatures Cycles, bannière `1280×720`, cover itch `630×500`, bundle ZIP, clip promo 15 s) | **itch.io** (push auto `butler`) + `PROCHAINS_POSTS_GUMROAD.md` + file promo Shorts/TikTok | `0 u` *(clip promo absorbé par un slot `lbg-content-daily`)* |

Vérifier l'état des planificateurs :
```bash
systemctl --user list-timers --no-pager | grep lbg-
```

---

## 2. Formats & Briques Techniques

### A. Shorts Verticaux 9:16 (`stage3d` & `music3d`)
- **Rendu déterministe `30.00 FPS` zéro saccade** ([stage3d_compositor.py](stage3d_compositor.py) + [assets/stage3d/render_stage3d.html](assets/stage3d/render_stage3d.html)) : horloge virtuelle verrouillée (`1/30 s`) streamant chaque frame JPEG sur WebSocket vers `ffmpeg -f image2pipe`.
- **`stage3d` (Shorts Tech / MMO parlés)** : gestuelle mocap `.vrma` sémantique (`select_semantic_tech_motion`), sous-titres karaoké courts (2–3 mots pop néon en zone sûre), voix de Lia + nappe synthwave discrète (`-17.5 dB`) + égaliseur 24 bandes.
- **`music3d` (Clips Musicaux / Chorégraphies 3D)** : micro cyber 3D en main, chorégraphies mocap `.vrma` (Maraschino, Bellydance, Hip-Hop, danses natives SWG Poplock/Moonwalk, Capoeira) sur nos masters originaux et sur `custom_music_tracks.json`.
- **TikTok en parallèle garanti** ([cron_daily_publisher.py](cron_daily_publisher.py)) : inspection du statut JSON de `content_bot.py --youtube --tiktok`, traçabilité `tiktok_status` dans `topics_backlog.json` et **second essai automatique direct** via Playwright headless (`tiktok_playwright_direct.py`, `tiktok_cookies.txt`) en cas d'échec réseau initial.

### B. Vidéos Longues 16:9 (`4 à 15 min` — Style Kiara + Lia 3D)
- **Plateau TV / Ingénierie 16:9** ([longform_bot.py](longform_bot.py) + [assets/stage3d/render_longform_16x9.html](assets/stage3d/render_longform_16x9.html)) :
  - Barre supérieure de progression des chapitres en temps réel.
  - Alternance **Plateau Hero** (intro/conclusion) et **Split-Screen 1/3 Lia 3D + 2/3 Slides Techniques Animées** (`comparison` 2 colonnes, `diagram` flux d'architecture, `terminal` bash colorisé, `benchmarks` barres animées).
  - Génération automatique de la **miniature HD `1280×720`** (`thumbnail_1280x720.png`) et de `youtube_description.txt` avec **horodatages exacts des chapitres** (`00:00`, `00:42`…).
- **Sources Officielles (E-E-A-T) & Transparence Matérielle** ([longform_script_builder.py](longform_script_builder.py)) :
  - Chaque épisode cite ses sources vérifiées (`📚 SOURCES OFFICIELLES & DOCUMENTATION TECHNIQUE` : ArXiv Qwen3 MoE, Dell PowerEdge R720 Technical Guide, Godot Engine 4.6 Docs, Proxmox VE Docs, SQLite WAL, RFC Stalwart Mail).
  - Transparence sur les coûts réels du Homelab (ex. Épisode 2 : investissement initial du **Dell PowerEdge R720 reconditionné ~150 €** + électricité vs ~960 €/an de SaaS Cloud).
  - Calibrage à **7–10 minutes** sur les guides techniques (`longform_backlog.json`) pour maximiser le *Watchtime* et l'éligibilité aux coupures *mid-roll* (≥ 8 min).

### C. Usine Musicale Originale Hebdomadaire (`cron_weekly_original_clip.py`)
- Appelle `tools/studio_music_generator_v3.py` via `.venv_audio/bin/python` pour générer chaque semaine un morceau inédit de `60 s` (instrumental MusicGen + paroles originales Ollama + chant Lia mixé).
- Publie le clip complet `60 s` en 16:9 avec miniature `1280×720` sur YouTube et injecte automatiquement **2 extraits verticaux de `30 s`** dans `custom_music_tracks.json` et `topics_backlog.json`.

### D. Prononciation & Phonétique TTS (`voice_engine.py`)
- Table `PHONETIC_ORAL_RULES` corrigeant les pièges phonétiques de `fr-FR-VivienneMultilingualNeural` uniquement dans le flux audio envoyé au TTS (sans altérer le texte affiché à l'écran) :
  - `0€` / `0 €/mois` / `zéro euro(s)` → `« zéro centime (par mois) »` (élimine le hiatus *« héro euros »*),
  - `150€` → `« 150 euros »`,
  - Francisation orale de `MoE` (`M O E`), `VRAM` (`vé-rame`), `CPU`, `GPU`, `PCIe`, `WAL`, `4x4`, `P2P`, `homelab`, `self-hosting`.

### E. Exécution Hybride GPU `.10` ↔ `.143` (& Upgrade R720 prévu 3–4 déc. 2026)
- Si le PC Windows `.10` est allumé **et** inactif depuis ≥ 3 minutes (`LBG_WIN10_MIN_IDLE_SEC=180`), rendu GPU matériel invisible (`chrome --headless=new --use-angle=d3d11`).
- Sinon, repli automatique transparent sur `.143` (`Xvfb` + Chromium WebGL + FFmpeg — qui passera en accélération matérielle NVENC/WebGL H24 lors du montage de la GTX 1050 Ti sur le R720 `.201`).

### F. Avatar Studio CAS (`.143:8090`), Usine Blender 5.2 & Packs Boutique CC0
- **Guide canonique détaillé** : [`docs/AVATAR_STUDIO_BOUTIQUE_3D.md`](../../docs/AVATAR_STUDIO_BOUTIQUE_3D.md).
- **Avatar Studio CAS** ([avatar_studio_manager.py](avatar_studio_manager.py) + [assets/stage3d/avatar_studio_cas.html](assets/stage3d/avatar_studio_cas.html), service `lbg-avatar-studio.service` sur `.143:8090`) : éditeur WebGL VRM façon *Créer un Sim*, import `.vrm` VRoid Studio, 4 décors 3D PBR, onglet `🪄 Usine Blender` et galerie `🛍️ Packs Boutique Prêts à Vendre`.
- **Usine Blender VRM 5.2** ([blender_vrm_factory.py](blender_vrm_factory.py) + [blender_vrm_worker.py](blender_vrm_worker.py)) : génération MPFB2 CC0, conversion GLB/FBX → VRM 1.0, mode **Remix / Kitbash 15 pièces** (`horns`, `halo`, `cat_ears`, `visor`, `headset`, `wings`, `pauldrons`, `cape`, `backpack`, `sword_back`, `tail`, `crown`, `drone`, `staff`, `scarf`) sur 6 bases VRoid CC0/Commercial propres + miniatures Cycles `768×960` + mode **`turntable_360`** (vidéo split-screen `1280×720` plein pied + gros plan visage & Character Sheet 4 vues `FRONT/RIGHT/BACK/LEFT` inclus au ZIP boutique pour cohérence vidéo IA).
- **Packs Boutique & Cron Bi-Hebdomadaire** ([pack_launch_builder.py](pack_launch_builder.py) + [cron_biweekly_avatar_packs.py](cron_biweekly_avatar_packs.py)) : génère 2 packs/semaine (rotation 8 thèmes CC0), pousse sur itch.io via `butler`, alimente `PROCHAINS_POSTS_GUMROAD.md` et enfile les clips promo 15 s dans `_promo_publish_queue.json` (diffusés automatiquement par `cron_daily_publisher.py`).
- **Mocap 3D natif** ([video_to_vrma.py](video_to_vrma.py)) : `RTMW3D-x` (`Wholebody3d`, 133 keypoints 3D CPU 0 €) → solveur anatomique v2 → `.bvh` → `.vrma` 49 bones (corps + 30 bones doigts).

### G. Suite YouTube Gladys 0 €, Micro-Sketches 25s Sans Dialogue & Pipeline Cinématique V2
- **Suite YouTube Locale (`youtube_outliers_packaging.py` + skill `gladys-youtube-studio`)** :
  - `scan` (`/yt-viral`) : repère les vidéos outliers (≥ ×3 la médiane) via `yt-dlp --flat-playlist`.
  - `bend` : adapte un outlier à la niche LBG via Gladys Turbo `.10` (`format: json`, `think: false`) avec Triforce complète (Titre, Miniature ≤ 5–6 mots sans doublon, Hook < 15 s, Open Loops, Commentaire épinglé).
  - `hooks` / `score-hook` : **21 formules de hooks éprouvées** + scorer `/100` (grade `A+`→`C`, durée orale) intégré à `BROUILLON_A_VALIDER.md`.
  - `retention` (`/yt-retention`) : analyse d'un export CSV YouTube Studio (Hook Hold à 30 s + décrochages ≥ 4,5 pts).
  - `plan` (`/yt-plan`) : génère un planning 4 semaines réaliste (`output/PLANNING_4_SEMAINES.md`).
- **Usine à Micro-Sketches 25s sans dialogue (`micro_sketch_builder.py`)** :
  - 4 presets FR prêts (`scrapaltai_campfire`, `cyber_forge_katana`, `wrong_loot_box`, `lia_server_3am`) + mode `--concept` généré par Gladys Turbo `.10`.
  - Produit 8 plans verticaux `9:16` (~25 s, 0 dialogue, hook visuel `0:00` + twist final + cues SFX + titre/description FR avec lien boutique) et exporte **8 workflows ComfyUI RTX 3060 12 Go** (`wan_vace` multi-réf ou `ltx2` vidéo+audio) reliés aux `reference_sheet_4views.png` & `turntable_360_split.mp4` Blender.
- **Pipeline Cinématique V2 (`tools/gladys_cinematic_pipeline.py`)** : détection live `/object_info` des moteurs (`wan_vace`, `wan_phantom`, `ltx2`, `svd_xt`) sur `.10:8188`, upload multipart des références et templates JSON calibrés 12 Go VRAM.

---

## 3. Commandes Manuelles Rapides

### Générer et publier un Short 3D (YouTube Shorts + TikTok)
```bash
packages/cortex/.venv/bin/python tools/studio_content_engine/content_bot.py \
  --style stage3d --topic "Mon sujet Tech ou MMO" --youtube --tiktok
```

### Générer un Clip Musical 3D court
```bash
packages/cortex/.venv/bin/python tools/studio_content_engine/content_bot.py \
  --style music3d --music-preset nexura_drop_highlight --youtube --tiktok
```

### Vidéo Longue 16:9 — Mode Brouillon Humain (par défaut) puis Rendu
```bash
# Étape 1 : génère script_long.json + BROUILLON_A_VALIDER.md
packages/cortex/.venv/bin/python tools/studio_content_engine/longform_bot.py \
  --topic "visite guidée de notre infrastructure Gladys" --minutes 8

# Étape 2 : rendu HD 16:9 + miniature + publication YouTube
packages/cortex/.venv/bin/python tools/studio_content_engine/longform_bot.py \
  --render tools/studio_content_engine/output/long_xxx --youtube
```

### Vidéo Longue 16:9 — Mode `--auto` de bout en bout
```bash
packages/cortex/.venv/bin/python tools/studio_content_engine/longform_bot.py \
  --topic "Mon sujet IA locale" --minutes 8 --auto --youtube
```

### Lancer manuellement un nouveau Clip Musical Original (1 Long 60s + 2 Shorts 30s)
```bash
packages/cortex/.venv/bin/python tools/studio_content_engine/cron_weekly_original_clip.py --genre electro_cyber
```

### Générer un Pack Boutique 3D CC0 complet (+ clip promo + push itch.io)
```bash
packages/cortex/.venv/bin/python tools/studio_content_engine/pack_launch_builder.py \
  --name DarkSciFi_Pack2 --theme dark_scifi --render-promo \
  --itch-target sdesharches/cyber-fantasy-avatar-pack-1:pack-02
```

### Simuler le prochain run du Cron Bi-Hebdomadaire Avatars (2 packs / semaine)
```bash
packages/cortex/.venv/bin/python tools/studio_content_engine/cron_biweekly_avatar_packs.py --dry-run
```

### Générer / Affiner la variante 3D `Lia_NeonEcho.vrm` (textures UV 3D + Blender 5.2 + planche Cycles 4 vues)
```bash
packages/cortex/.venv/bin/python tools/studio_content_engine/lia_neon_echo_textures.py
blender --background --python tools/studio_content_engine/blender_build_lia_neon_echo.py -- \
  --source tools/studio_content_engine/assets/avatars/Compagnon.vrm \
  --textures-dir tools/studio_content_engine/output/vrm_factory/Lia_NeonEcho/textures \
  --out-dir tools/studio_content_engine/output/vrm_factory/Lia_NeonEcho \
  --head-scale 0.85 --render-sheet --samples 12
```

### Générer un Turntable 360° Split-Screen + Sheet 4 vues (AI Video Consistency 0 €)
```bash
packages/cortex/.venv/bin/python tools/studio_content_engine/blender_vrm_factory.py \
  turntable --vrm LBG_Nova_Valkyrie.vrm --frames 24 --samples 8 --fps 8
```

### Suite YouTube Gladys (Outliers, 21 Hooks, Rétention, Planning) & Micro-Sketch 25s
```bash
# Scanner les outliers x3 + générer 3 hooks scorés par Gladys Turbo .10
python3 tools/studio_content_engine/youtube_outliers_packaging.py scan --min-mult 3.0
python3 tools/studio_content_engine/youtube_outliers_packaging.py hooks --topic "Mon sujet" --count 3
python3 tools/studio_content_engine/youtube_outliers_packaging.py plan --hours-per-week 4 --weeks 4

# Générer un Micro-Sketch 25s sans dialogue (titre FR + 8 workflows ComfyUI Wan VACE/LTX-2)
python3 tools/studio_content_engine/micro_sketch_builder.py --preset scrapaltai_campfire --backend wan_vace
```

---

## 4. Spécifications d'Export

| Format | Résolution | Framerate | Vidéo | Audio |
|---|---|---|---|---|
| **Shorts / TikTok (9:16)** | `1080 × 1920` | `30.00 FPS` constant | H.264 High (`CRF 18`, `yuv420p`, `+faststart`) | AAC LC `192–256 kb/s`, `44.1 kHz` stéréo |
| **Long-Form & Clips 16:9** | `1920 × 1080` + Miniature `1280 × 720` | `30.00 FPS` constant | H.264 High (`CRF 19`, `yuv420p`, `+faststart`) | AAC LC `192 kb/s`, `44.1 kHz` stéréo |
