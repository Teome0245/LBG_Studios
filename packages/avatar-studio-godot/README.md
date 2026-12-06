# LBG Avatar & Choreo Studio 3D (Godot 4.6)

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
│   ├── grounded_ik_animator.gd          # Solveur IK 2-bones pieds ancrés (95 BPM) + marche walk
│   ├── stage_set_builder.gd             # 8 décors 3D PBR (plateau, lumières, particules)
│   ├── studio_api_client.gd             # Client HTTP .143:8090 + parseur RIFF WAV + fallback local
│   └── studio_main.gd                   # UI dark-glass CAS / Chorégraphe / Studio de tournage
├── tests/
│   └── test_avatar_studio_headless.gd   # Test CI headless (chargement VRM, IK, 8 décors, WAV)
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

### Options CLI & Movie Maker
- `--mode cas|choreo`
- `--stage <id>` (`cyber_viking`, `tech_stage`, `cyber_concert`, `mmo_bridge`, `villa_terrace`, `lounge_suite`, `library_candle`, `classroom_studio`)
- `--avatar <fichier.vrm>`
- `--time <secondes>` · `--play` · `--snapshot <sortie.png>`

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
