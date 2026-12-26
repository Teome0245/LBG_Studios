# Avatar Studio CAS, Chorégraphe 3D, Usine Blender VRM 5.2 & Packs Boutique 3D CC0

**Date** : 2026-12-06  
**Hôte** : VM `lbg-omarchy` (`.143`) — service permanent `lbg-avatar-studio.service` sur **`http://192.168.0.143:8090/`** + application native Godot 4.6 (`packages/avatar-studio-godot/`)  
**Pilotage IA** : Gladys Dev Agent (`.100` → worker `.143:8095`) via `gladys_dev_tools.py`

---

## 1. Vue d'ensemble de la chaîne 3D (0 € local)

```mermaid
flowchart LR
  B["6 Bases VRoid CC0/Commercial\n(54 bones + 15 expressions)"] --> W["Blender 5.2 Headless\nblender_vrm_worker.py"]
  K["15 Pièces Kitbash Riggées\n+ Swap coiffure + MPFB2"] --> W
  W --> OUT["Avatar Individuel\n.vrm + _godot.glb + thumbnail Cycles\n+ FICHE_BOUTIQUE.md + LICENCE.txt + ZIP"]
  OUT --> PACK["pack_launch_builder.py\n4 Avatars + Bannière 1280×720\n+ Cover itch 630×500 + _ALL.zip\n+ Clip Promo 15s 30 FPS"]
  PACK --> ITCH["Push auto itch.io\n(butler CLI)"]
  PACK --> GUM["PROCHAINS_POSTS_GUMROAD.md\n(copier-coller 60 s)"]
  PACK --> PROMO["_promo_publish_queue.json\n→ YouTube Shorts + TikTok"]
```

---

## 2. Avatar Studio CAS & Chorégraphe 3D (`http://192.168.0.143:8090/`)

Interface WebGL Three-VRM fusionnée combinant **Avatar Studio CAS** (`#cas`, inspiré de *Créer un Sim*) et **Chorégraphe 3D & Séquenceur Multi-Pistes** (`#choreo`, avec redirection automatique de l'ancien `.140/choreographer.html` vers `http://192.168.0.143:8090/#choreo`), accessible depuis Pilot (`.140:8080`).

- **Code** : `tools/studio_content_engine/avatar_studio_manager.py` + `tools/studio_content_engine/assets/stage3d/avatar_studio_cas.html` + `tools/studio_content_engine/assets/stage3d/choreo_sequencer_module.js`
- **Service** : `systemctl --user status lbg-avatar-studio.service` (pare-feu UFW ouvert LAN sur `8090/tcp`)
- **Capacités UI** :
  - Switch 1-clic **`🎨 Avatar Studio (CAS)` ↔ `🎬 Chorégraphe 3D`**, caméra orbitale 360° libre, tourniquet auto, **5 plateaux 3D PBR** (`cyber_viking`, *Tech News*, *Datacenter R720*, *Concert Cyberpunk*, *Passerelle Spatiale*).
  - **Catalogue & Timeline Chorégraphe** : `226` animations (VRMA, Mocap 3D, Danses SWG, `Aeysa Viking Live (IK 95 BPM)`), timeline 3 pistes (Mouvements / Caméras / Expressions), analyseur FFT, lip-sync audio live, capture PNG / WebM et persistance dans `config/active_choreography.json`.
  - **Roster persistant** (`config/avatars_roster.json`) : Lia, Kaelen, Nyx, Mia + clonage génétique ±5 % + test vocal Edge TTS & lip-sync live.
  - **Import / Édition `.VRM`** : import direct VRoid Studio (`POST /api/vrm/upload`), inspection licence/bones/expressions (`GET /api/vrm/info/{filename}`), morphologie, teintes/recoloration canvas et export binaire (`POST /api/vrm/export`).
  - **Onglet `🪄 Usine Blender`** : génération MPFB2 CC0, conversion Tripo3D/GLB/FBX → VRM 1.0, **Remix / Kitbash sur base VRM**, et galerie visuelle **`🛍️ Packs Boutique Prêts à Vendre`**.
  - **Section `Clips Mocap 3D`** : prévisualisation directe des animations `.vrma` 49 bones issues de `video_to_vrma.py`.

### Endpoints API principaux (`.143:8090`)

| Méthode | Route | Rôle |
|---------|-------|------|
| `GET` | `/api/roster` / `POST /api/roster/save` | Lecture / persistance du roster Studio |
| `GET` | `/api/choreo/manifest` · `/api/choreo/tracks` · `/api/choreo/audio_aeysa` | Catalogue animations, pistes audio & piste Aeysa WAV |
| `GET`/`POST` | `/api/choreo/sequence` (alias `/api/load_sequence`, `/api/save_sequence`) | Lecture / sauvegarde `config/active_choreography.json` |
| `POST` | `/api/vrm/upload` · `GET /api/vrm/info/{file}` · `DELETE /api/vrm/{file}` | Gestion des bases `.vrm` (avec protection du roster `403`) |
| `POST` | `/api/vrm/export` | Export binaire `.vrm` recoloré / morphé |
| `POST` | `/api/blender/create_mpfb` | Génération personnage CC0 complet via Blender 5.2 + MPFB2 |
| `POST` | `/api/blender/convert_upload` · `/api/blender/convert_path` | Auto-rig 52 bones GLB/FBX/Tripo3D → `.vrm` + `_godot.glb` |
| `POST` | `/api/blender/remix_vrm` | Remix / Kitbash 15 pièces + swap coiffure sur base `.vrm` |
| `POST` | `/api/blender/build_pack` | Génération complète d'un Pack Boutique (4 avatars + visuels + ZIP + promo + butler) |
| `GET` | `/api/blender/packs` · `/pack/{stem}/{thumb,zip,godot,fiche}` | Galerie et téléchargements des packs individuels |
| `GET` | `/api/blender/launch/{pack_slug}/{filename}` | Téléchargement des kits de lancement (`banner_gumroad_1280x720.png`, `cover_itch_630x500.png`, `_ALL.zip`, `.mp4`, guide) |

### Application native Godot 4.6 (`packages/avatar-studio-godot/`)

Déclinaison native multi-plateforme (Linux `.143` + Windows `.10`) connectée en live à `.143:8090` avec fallback disque local :
- Chargement `.vrm`/`.glb` natif (`GLTFDocument` sans addons, gestion VRM 0.x inversés `is_vrm0_flipped` & VRM 1.0), solveur IK 2-bones `95 BPM` + marche `walk`.
- **8 décors PBR**, **caméras 3D posables** sur plateau avec frustum et bascule 1-clic, déplacement libre `ZQSD`/`WASD`, timeline 3 pistes, profils Interactive CAS, mode cinéma (`H`) et export `--write-movie`.
- Voir la fiche détaillée : [`packages/avatar-studio-godot/README.md`](../packages/avatar-studio-godot/README.md).

---

## 3. Bases VRoid CC0 & Catalogue Kitbash (15 pièces)

### Bases officielles installées (`tools/studio_content_engine/assets/avatars/`)
- **4 bases 100 % CC0 (commercial libre)** : `Base_Vita_CC0.vrm`, `Base_Shibu_CC0.vrm`, `Base_Victoria_CC0.vrm`, `Base_DarkShibu_CC0.vrm` (54 bones, 14–15 expressions faciales & lip-sync natifs).
- **2 bases neutres VRoid (Commercial Allow)** : `Base_FemNeutre_VRoid.vrm`, `Base_MascNeutre_VRoid.vrm`.
- **Variante Lia additionnelle (`Lia_NeonEcho.vrm`)** : modèle androïde idol cyber blanc nacré / châssis sombre chromé / néons magenta & cyan / chevelure holographique quadrillée + visière cristalline & ear-pods 3D (`54` bones, `18` expressions + lip-sync, `15` SpringBones). Disponible dans Avatar Studio CAS (`.143:8090`), Compagnon Web (`.100:5174`, tiroir `⚙` → `Lia · Neon Echo`) et Compagnon Desktop (`overlay/vrm/Lia_NeonEcho.vrm`) sans remplacer l'original `Compagnon.vrm`. Régénérable à la demande via `lia_neon_echo_textures.py` + `blender_build_lia_neon_echo.py`.

### Catalogue des 15 pièces kitbash riggées (`blender_vrm_worker.py`)
Calibrées automatiquement sur les repères anatomiques réels du maillage (`_measure_avatar_landmarks`) et skinnées sur le squelette VRM (compatible VRM 0.x et VRM 1.0) :
- **Tête** : `horns`, `halo`, `cat_ears`, `visor`, `headset`, `crown`
- **Épaules / Cou** : `pauldrons`, `scarf`, `drone`
- **Dos / Torse** : `wings`, `cape`, `backpack`, `sword_back`, `staff`
- **Bassin** : `tail`

Chaque export individuel génère : `{stem}.vrm`, `{stem}_godot.glb`, `thumbnail.png` (`768×960` Cycles CPU headless avec socle néon), `FICHE_BOUTIQUE.md`, `LICENCE.txt` et l'archive `{stem}_BOOTH_PACK.zip`.

---

## 4. Usine Automatique de Packs Boutique & Diffusion Bi-Hebdomadaire

### A. Générateur de pack complet (`tools/studio_content_engine/pack_launch_builder.py`)
Thèmes pré-configurés CC0 : `cyber_fantasy`, `dark_scifi`, `royal_fantasy` (ou liste custom d'avatars).

```bash
# Générer un pack complet + clip promo 15s + push itch.io
packages/cortex/.venv/bin/python tools/studio_content_engine/pack_launch_builder.py \
  --name DarkSciFi_Pack2 \
  --theme dark_scifi \
  --render-promo \
  --itch-target sdesharches/cyber-fantasy-avatar-pack-1:pack-02
```

### B. Cron bi-hebdomadaire (`tools/studio_content_engine/cron_biweekly_avatar_packs.py`)
- **Timer systemd user** : `lbg-avatar-packs-biweekly.timer` — **Mardi & Vendredi à 10h15** (2 packs/semaine).
- **Rotation automatique de 8 thèmes CC0** : *Dark Sci-Fi Mercenary*, *Royal Fantasy Heroes*, *Neon Samurai Squad*, *Astral Mages Order*, *Cyber Angels Valkyrie*, *Orbital Mecha Pilots*, *Crimson Abyss Lords*, *Emerald Cyber Rangers*.
- **Publication itch.io** : CLI officiel `butler` (`~/.local/bin/butler`, credentials `~/.config/itch/butler_creds` `chmod 600`) poussant chaque bundle sur son canal `pack-XX`.
- **File Gumroad** : mise à jour de `tools/studio_content_engine/output/vrm_factory/PROCHAINS_POSTS_GUMROAD.md` (copier-coller sans balises HTML, prêt en 60 s).
- **Promo auto YouTube Shorts + TikTok** : ajoute le clip promo vertical 15 s (1080×1920, 30.00 FPS) dans `output/vrm_factory/_promo_publish_queue.json`, consommé en priorité par `cron_daily_publisher.py` au créneau suivant (ex. 12h15).

```bash
# Vérifier le prochain pack planifié sans rien exécuter
packages/cortex/.venv/bin/python tools/studio_content_engine/cron_biweekly_avatar_packs.py --dry-run
```

---

## 5. Outils exposés à Gladys (`gladys_dev_tools.py`)

Déployés sur CT `.100` (`orchestrateur-backend`) et exécutés sur la VM `.143` via `lbg-gladys-dev-worker.service` (`:8095`, timeout worker 500 s pour les tâches 3D) :
- `create_vrm_avatar_blender` : génération MPFB2 CC0 → `.vrm` + `_godot.glb` + fiche boutique.
- `convert_3d_to_vrm_blender` : conversion GLB/FBX/Tripo3D → `.vrm` 1.0 auto-riggé.
- `remix_vrm_avatar_blender` : kitbash 15 pièces + échange de coiffure sur base `.vrm`.
- `build_avatar_shop_pack` : création complète d'un Pack Boutique 4 avatars (+ clip promo + push `butler` optionnels).
- `render_vrm_turntable_360` : rendu Blender 5.2 dual-caméra **turntable 360° split-screen** (`1280×720` plein pied + gros plan visage) + **Character Sheet 4 vues** (`FRONT/RIGHT/BACK/LEFT`), exposé sur `.143:8090` (`POST /api/blender/turntable_360`, `GET /api/blender/pack/{stem}/turntable`, `/sheet`) et inclus automatiquement dans `{stem}_BOOTH_PACK.zip`.
- `cinematic_video_pipeline` : pilotage ComfyUI RTX 3060 (`.10:8188`) multi-backend (`wan22_14b_gguf` recommandé par défaut, `wan22_ti2v`, `wan_vace`, `ltx2`, `svd_xt`) — guide complet : [`STUDIO_VIDEO_QUALITE_WAN22_14B.md`](STUDIO_VIDEO_QUALITE_WAN22_14B.md).
  - **Profil studio « Qualité d'abord » (`quality-clip` & `quality-sequence`)** : `Wan 2.2 I2V A14B GGUF Q4_K_M` + LoRAs `LightX2V 4-step` (`6 steps` `CFG 1.0`, `544×960` @ `16 fps`) + `4x-UltraSharp` → `1080×1920` interpolé `16→24 fps` (`minterpolate`), timeout par défaut **`3600 s`**. `quality-sequence` ajoute les séquences longues résumables (`state.json`, chaînage *last-frame* `trim=start_frame=1`, multi-angles Blender et audio AAC).
  - **Keyframes cinéma hors T-pose** : `tools/studio_content_engine/blender_render_cinema_keyframes.py` (Blender 5.2 Cycles CPU + OIDN, pose monde par quaternion `head → child.head`, 3 cadrages `9:16` : plein pied naturel, portrait `85 mm`, plan américain 3/4 héroïque).
- `youtube_outliers_packaging` : suite YouTube 0 € (`scan`, `bend`, `audit`, `hooks`, `score_hook`, `retention`, `plan`).
- `generate_micro_sketch_25s` : générateur de micro-sketches viraux 25 s sans dialogue (titres FR, 8 plans `9:16` + twist + SFX + 8 workflows ComfyUI reliés aux assets 360°).
- `lock_file` / `unlock_file` / `list_locked_files` : système File Lock protégeant les fichiers validés contre toute réécriture accidentelle.
- `video_to_vrma` : Mocap 3D natif (`RTMW3D-x` / `Wholebody3d` 49 bones) vidéo → `.bvh` → `.vrma`.
