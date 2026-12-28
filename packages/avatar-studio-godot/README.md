# LBG Avatar & Choreo Studio 3D (Godot 4.6)

> **Feuille de route v2 (5 lots)** : [`docs/SPEC_AVATAR_STUDIO_3D_V2.md`](../../docs/SPEC_AVATAR_STUDIO_3D_V2.md) — cahier des charges modulaire et mandats prêts à déléguer à Gladys / `local_coder_run`.

Application native **Godot 4.6** dédiée à l'édition **Avatar CAS**, à la **chorégraphie multi-pistes** et au **Studio de Tournage** avec caméras 3D posables sur plateau. Connectée en live au serveur **`http://192.168.0.143:8090`** avec repli automatique sur disque local (Linux `.143` et Windows `.10` via partage `A:/LBG_Studios/`).

---

## 1. Architecture

```text
packages/avatar-studio-godot/
├── project.godot                        # Projet Godot 4.6 (gl_compatibility, 1440×900)
├── scenes/
│   └── studio_main.tscn                 # Scène principale (Control racine → studio_main.gd)
├── scripts/
│   ├── vrm_runtime_loader.gd            # Import natif .vrm/.glb via GLTFDocument (sans addons)
│   ├── prop_runtime_loader.gd           # Chargement props .glb/.gltf + 4 props studio natifs (fauteuil, table, spot, plante)
│   ├── grounded_ik_animator.gd          # Solveur IK 2-bones pieds ancrés (95 BPM) + marche biomécanique IK
│   ├── stage_set_builder.gd             # 8 décors 3D PBR (plateau, lumières, particules)
│   ├── studio_api_client.gd             # Client HTTP .143:8090 + parseur RIFF WAV + fallback local
│   ├── studio_remote_server.gd          # Serveur HTTP/JSON non bloquant (:8790) pour pilotage Gladys
│   ├── skin_shader_manager.gd           # Shader peau faux-SSS (5 presets) + peau corps unie
│   ├── anatomy_cas_panel.gd             # Panneau CAS modulaire (morphs Body_*/Anat_*, physiologie & orifices)
│   ├── avatar_physiology_controller.gd  # Respiration, déglutition, digestion, dilatation/rythme & contact 3D
│   └── studio_main.gd                   # UI dark-glass CAS / Chorégraphe / Studio de tournage multi-acteurs + props + API :8790
├── shaders/
│   └── skin_faux_sss.gdshader           # Shader peau faux-SSS compatible gl_compatibility / Forward+
├── tests/
│   ├── test_avatar_studio_headless.gd   # Test CI headless (chargement VRM, IK, 8 décors, WAV)
│   └── test_functional_anatomy_and_physiology.gd # Test headless morphs Anat_*, cycles digestifs, rythme & contact 3D
├── launch_studio.sh                     # Lanceur Linux (.143)
└── launch_studio_windows.cmd            # Lanceur Windows (.10)
```

---

## 2. Fonctionnalités principales

- **Import `.vrm` / `.glb` sans addon** (`vrm_runtime_loader.gd`) : normalisation automatique des os VRM 0.x (`J_Bip_*`), VRM 1.0 et `mixamorig_*`, détection fiable `is_vrm0_flipped` (orientation face caméra et symétrie locale X/Z sur les modèles VRoid inversés tels que `Aurora.vrm`, `Anna.vrm`, `Greeny.vrm`), micro 3D néon `CyberMic3D` sur `rightHand`, contrôle blendshapes faciaux (`ArrayMesh`) et teintes CAS séparées cheveux / tenue.
- **Solveur IK 2-bones pieds ancrés & marche** (`grounded_ik_animator.gd`) : poses `aeysaSinging` (95,0 BPM, `t0 = 0,316 s`), `cyberGroove`, `idolPose`, `idle` et `walk`, calculées dans le repère du slot plateau avec levée de talon en pivot avant-pied et lip-sync facial.
- **8 décors 3D PBR** (`stage_set_builder.gd`) :
  - `cyber_viking`, `tech_stage`, `cyber_concert`, `mmo_bridge`
  - `villa_terrace` (Terrasse Villa), `lounge_suite` (Salon Lounge), `library_candle` (Bibliothèque clair-obscur avec bougie animée), `classroom_studio` (Bureau / Studio clair).
- **Studio de tournage & CAS** (`studio_main.gd`) :
  - **Caméras 3D posables** (`🎥 Poser Cam` / `🎥 Poser ici`) : boîtier cinéma 3D, objectif, voyant REC, trépied, frustum filaire cyan, étiquette `CAM N`, bascule 1-clic vers vue caméra ou vue libre, masquage auto lors des captures PNG et persistance JSON.
  - **Déplacement libre sur plateau** : `Z/Q/S/D` (`W/A/S/D`) ou flèches directionnelles avec marche animée, sliders `Pos X / Z / Angle Y`, boutons `🔄 +180°`, `⌖ Centrer`, toggle `🎯 Caméra suit Avatar`.
  - **Interactive CAS & Chorégraphe** : `4` profils 1-clic (*Lia · Villa/Lounge/Biblio/Viking*), `Save / Load / Reset` JSON, réglage luminosité Cheveux & Tenue, `Auto Caméra (Orbite)`, `Auto Pose IK`, timeline 3 pistes (`Mouvements`, `Caméras`, `Expressions`), **8 presets caméras**, et mode cinéma sans HUD (`H`, sortie `Echap`).

---

## 3. Lancement, CLI & Tests

### Linux (`.143`)
```bash
./packages/avatar-studio-godot/launch_studio.sh --mode choreo
```

### Windows (`.10`)
Double-cliquer sur [launch_studio_windows.cmd](file:///home/lbg/projects/LBG_Studios/packages/avatar-studio-godot/launch_studio_windows.cmd) (lance `--mode cas --stage villa_terrace --avatar Lia_NeonEcho.vrm`).
En PowerShell **non-Administrateur** (lecteur réseau `A:` mappé en session utilisateur) :
```bat
cmd /c A:\LBG_Studios\packages\avatar-studio-godot\launch_studio_windows.cmd --avatar Base_FemNeutre_AnatHD.vrm
```

- **Options CLI & Movie Maker**
  - `--mode cas|choreo`
  - `--stage <id>` (`cyber_viking`, `tech_stage`, `cyber_concert`, `mmo_bridge`, `villa_terrace`, `lounge_suite`, `library_candle`, `classroom_studio`)
  - `--avatar <fichier.vrm>`
  - `--time <secondes>` · `--play` · `--snapshot <sortie.png>` · `--storyboard <fichier.json>`
  - `--control-port <port>` (défaut `8790`) · `--no-control-server`

---

## 4. Pilotage temps réel Gladys (HTTP `:8790`)

Le Studio expose un serveur HTTP/JSON non bloquant (`studio_remote_server.gd`, auth optionnelle via `LBG_STUDIO_TOKEN`) permettant à Gladys et à Code Mode de piloter la scène 3D sans vol de souris (`.143:8790` ou `.10:8790`) :

- **Endpoints** : `GET /health`, `GET /state`, `POST /command`
- **Actions supportées** : `batch`, `set_mode`, `set_stage`, `load_avatar`, `add_actor`, `select_actor`, `remove_actor`, `clear_extra_actors`, `spawn_prop`, `transform_prop`, `remove_prop`, `clear_props`, `sit_on_prop`, `set_lighting`, `load_storyboard`, `clear_storyboard`, `set_transform` (`x`, `z`, `yaw_deg`), `set_pose`, `set_expression`, `set_tints`, `set_skin_shader`, `set_uniform_body_skin`, `get_physiology_state`, `set_physiology`, `trigger_ingest`, `trigger_eliminate`, `set_camera_preset`, `set_camera_orbit`, `place_camera`, `select_camera`, `clear_cameras`, `apply_profile`, `set_hud`, `set_playing`, `save_preset`, `load_preset`, `reset`, `capture_snapshot`.
- **Outil Gladys** : `control_avatar_studio_3d` (skill [`gladys-avatar-studio-3d`](../cortex/skills/gladys-avatar-studio-3d/SKILL.md)) ou `gladys.studio_3d(...)` en Code Mode.

```bash
# État live du studio (.143 ou .10)
python3 tools/gladys_avatar_studio_control.py status

# Mise en scène complète en 1 batch + capture PNG
python3 tools/gladys_avatar_studio_control.py scene \
  --stage villa_terrace --avatar Lia_NeonEcho.vrm \
  --x 1.2 --z -0.5 --yaw 30 --pose idolPose --exp idol \
  --place-cam "CAM GLADYS" --hud off --snapshot /tmp/villa_lia.png

# Capture ponctuelle headless/Vulkan si aucune GUI n'est ouverte
python3 tools/gladys_avatar_studio_control.py snapshot --stage villa_terrace --out /tmp/villa_lia.png
```

Exemple d'export vidéo Movie Maker 60 FPS :
```bash
godot --path packages/avatar-studio-godot --rendering-driver vulkan \
  --write-movie /tmp/lia_godot.avi --fixed-fps 60 -- \
  --mode choreo --stage cyber_viking --play
```

### Test headless CI
```bash
cd packages/avatar-studio-godot
godot --headless --script res://tests/test_avatar_studio_headless.gd
```
