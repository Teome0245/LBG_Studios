# Cahier des Charges & Feuille de Route — Avatar Studio 3D v2 (Godot 4.6)

**Date** : 2026-12-14  
**Cible technique** : [`packages/avatar-studio-godot`](../packages/avatar-studio-godot/README.md) (Godot 4.6, `gl_compatibility`, Linux `.143` & Windows `.10` via `A:/LBG_Studios/`)  
**Pilotage** : Gladys (`control_avatar_studio_3d` + `local_coder_run` 0 € sur `.110:8085`)

---

## 1. Objectif, Principes Clean-Room & Socle Existant

Ce document spécifie l'évolution de **`packages/avatar-studio-godot`** vers un studio 3D interactif complet (poses synchronisées multi-acteurs, interactions avec décors/mobilier, personnalisation CAS v2, studio photo/vidéo à keyframes et mode bac à sable IA piloté par Gladys).

### Principes stricts
1. **100 % Clean-Room** : tout le code GDScript/Python est écrit en interne et ne s'appuie que sur nos propres assets (avatars VRM CC0, usine Blender `blender_vrm_factory.py`, props `.glb`, animations `.vrma`/`.bvh`/JSON). Aucune copie de code binaire décompilé ni d'assets tiers propriétaires.
2. **Périmètre Studio O1** : aucune dépendance ni modification du runtime MMO O2 (`packages/prime-hub` / `packages/prime-client`).
3. **Compatibilité garantie** : toutes les features fonctionnent sous renderer `gl_compatibility`, en GUI Linux/Windows ET en mode `--headless` pour la CI automatisée.

### Socle déjà opérationnel dans `packages/avatar-studio-godot/`

| Fichier | Rôle actuel | Lignes |
|---|---|---:|
| [`scripts/vrm_runtime_loader.gd`](../packages/avatar-studio-godot/scripts/vrm_runtime_loader.gd) | Import `.vrm`/`.glb` natif via `GLTFDocument`, normalisation VRM 0.x/1.0/Mixamo, détection `is_vrm0_flipped`, blendshapes, teintes cheveux/tenue | 264 |
| [`scripts/prop_runtime_loader.gd`](../packages/avatar-studio-godot/scripts/prop_runtime_loader.gd) | Chargement `.glb`/`.gltf` + 4 props natifs (`armchair`, `table`, `spotlight`, `plant`), calage AABB `y = 0` | 164 |
| [`scripts/grounded_ik_animator.gd`](../packages/avatar-studio-godot/scripts/grounded_ik_animator.gd) | Solveur IK 2-bones pieds ancrés (95 BPM) + marche biomécanique IK + lip-sync | 430 |
| [`scripts/stage_set_builder.gd`](../packages/avatar-studio-godot/scripts/stage_set_builder.gd) | 8 décors 3D PBR (`villa_terrace`, `lounge_suite`, `library_candle`, `classroom_studio`, `cyber_viking`, etc.) | 463 |
| [`scripts/custom_pose_loader.gd`](../packages/avatar-studio-godot/scripts/custom_pose_loader.gd) | Chargement packs de poses JSON (`res://custom_poses` & `user://custom_poses`) | 68 |
| [`scripts/studio_api_client.gd`](../packages/avatar-studio-godot/scripts/studio_api_client.gd) | Client HTTP `.143:8090` + parseur RIFF WAV + repli disque local | 265 |
| [`scripts/studio_remote_server.gd`](../packages/avatar-studio-godot/scripts/studio_remote_server.gd) | Serveur HTTP/JSON non bloquant (`:8790`) pour pilotage Gladys (`GET /health`, `GET /state`, `POST /command`) | 225 |
| [`scripts/studio_main.gd`](../packages/avatar-studio-godot/scripts/studio_main.gd) | UI dark-glass CAS / Chorégraphe / Tournage multi-acteurs + caméras 3D + dispatch `:8790` | 3 009 |
| [`tests/test_avatar_studio_headless.gd`](../packages/avatar-studio-godot/tests/test_avatar_studio_headless.gd) | Suite CI headless existante (VRM, IK, 8 décors, WAV) | 254 |

---

## 2. Architecture Modulaire & Garde-Fou Anti-Monolithe

```mermaid
flowchart TD
    Gladys["Gladys (control_avatar_studio_3d / local_coder_run)"] -->|HTTP POST :8790| Remote["studio_remote_server.gd"]
    Remote --> Main["studio_main.gd (Orchestrateur mince)"]

    Main --> L1A["Lot 1: pose_sequencer.gd"]
    Main --> L1B["Lot 1: vrma_bvh_importer.gd"]
    Main --> L2A["Lot 2: interaction_slot_manager.gd"]
    Main --> L2B["Lot 2: spring_bone_solver.gd"]
    Main --> L3A["Lot 3: avatar_morph_controller.gd"]
    Main --> L3B["Lot 3: wardrobe_manager.gd"]
    Main --> L4A["Lot 4: camera_director.gd"]
    Main --> L4B["Lot 4: postfx_lighting_manager.gd"]
    Main --> L5A["Lot 5: sandbox_director.gd"]
    Main --> L5B["Lot 5: actor_behavior_controller.gd"]
```

### Règle anti-monolithe (obligatoire pour tous les lots)
- **`studio_main.gd` fait déjà 3 009 lignes : interdiction d'y ajouter de la logique métier.**
- Chaque lot crée **1 à 2 modules autonomes** sous `scripts/` (`class_name`, idéalement **< 350 lignes** chacun, documentés et testables isolément sans UI).
- `studio_main.gd` ne reçoit que des **hooks minimaux** : instanciation du module, branchement dans le dictionnaire de dispatch `:8790` et boutons UI compacts.
- Chaque lot livre son propre **test headless dédié** sous `tests/test_lot<N>_*.gd` exécutable en CI sans carte graphique.

---

## 3. Spécification Détaillée des 5 Lots

### Lot 1 — Poses & Animations Multi-Acteurs
- **Objectif** : enchaîner des poses et animations fluides, synchroniser plusieurs acteurs sur un repère commun et lire des animations standards `.vrma` et `.bvh` à chaud.
- **Modules à créer / étendre** :
  - `scripts/pose_sequencer.gd` (`class_name PoseSequencer`)
  - `scripts/vrma_bvh_importer.gd` (`class_name VrmaBvhImporter`)
  - Extension mineure de `scripts/custom_pose_loader.gd` (support clé `coupled_poses` / `timeline`).
- **Capacités détaillées** :
  - **Séquences synchronisées multi-acteurs** : définition de `coupled_poses` avec ancre commune (`anchor_pos`, `anchor_yaw_deg`) et offsets relatifs par acteur (`actor_a`, `actor_b`, ...).
  - **Crossfade & interpolation douce** : `blend_pose(actor_id, pose_id, duration_s)` avec slerp de quaternions entre la pose courante et la cible (`ease_in_out`).
  - **Contrôle du regard & expressions** : `look_at` ciblant la caméra active, un autre acteur (`actor:<id>`) ou un point `Vector3`, combiné au réglage pondéré des blendshapes faciaux.
  - **Import runtime `.vrma` & `.bvh`** :
    - `.vrma` : lecture via `GLTFDocument` des pistes d'animation humanoïdes et remapping sur les os normalisés de `vrm_runtime_loader.gd`.
    - `.bvh` : parseur pur GDScript (`HIERARCHY` / `MOTION`), conversion Euler→Quaternion et table de correspondance vers les os VRM 0.x / 1.0.
- **Extension API `:8790`** :
  - `load_sequence` (`sequence_id` ou payload JSON)
  - `play_sequence` (`playing`, `loop`, `speed`, `t_start`)
  - `blend_pose` (`actor_id`, `pose`, `duration_s`)
  - `set_actor_look_at` (`actor_id`, `target_type`: `camera|actor|point|none`, `target`)
  - `import_motion` (`path`, `motion_id`, `actor_id`, `autoplay`)
- **DoD & Test headless** :
  - `tests/test_lot1_pose_sequencer.gd` : vérifie l'interpolation quaternion (t=0, t=0.5, t=1.0), la synchronisation d'un couple d'acteurs autour d'une ancre, et le parsing d'un `.bvh` minimal synthétique en mémoire.

---

### Lot 2 — Interactions Décors, Mobilier & Physique Légère
- **Objectif** : ancrer proprement les acteurs sur le mobilier/décors (assises, appuis, points d'interaction) sans collision et animer les éléments souples (mèches, pans de vêtements, accessoires).
- **Modules à créer / étendre** :
  - `scripts/interaction_slot_manager.gd` (`class_name InteractionSlotManager`)
  - `scripts/spring_bone_solver.gd` (`class_name SpringBoneSolver`)
  - Extension de `scripts/prop_runtime_loader.gd` et `scripts/stage_set_builder.gd` pour déclarer des métadonnées de slots sur les props natifs et les 8 décors.
- **Capacités détaillées** :
  - **Registre de slots interactifs** : chaque slot expose `{slot_id, kind: "sit"|"lean"|"stand"|"recline", world_pos, yaw_deg, hand_ik_targets, foot_ik_targets, occupied_by}`.
  - **Occupation multi-acteurs sans collision** : verrouillage atomique d'un slot par un `actor_id` ; refus propre si déjà occupé, libération automatique à la réassignation ou suppression de l'acteur.
  - **Transitions animées** : séquence `walk_to_slot` (marche IK de `grounded_ik_animator.gd` vers l'entrée du slot) suivie d'un alignement doux (`pose_sequencer.gd`) sur la pose associée au slot.
  - **Physique secondaire légère (Spring Bones)** : solveur Verlet/ressort amorti sur CPU (stiffness, damping, gravité, vent optionnel) pour chaînes d'os cheveux/accessoires/tissus, zéro dépendance shader lourde, compatible `gl_compatibility` et `--headless`.
- **Extension API `:8790`** :
  - `list_slots` (retourne slots du décor + props posés + état d'occupation)
  - `assign_actor_slot` (`actor_id`, `slot_id`, `walk`: bool)
  - `release_actor_slot` (`actor_id` ou `slot_id`)
  - `set_spring_physics` (`actor_id`, `enabled`, `stiffness`, `damping`, `wind`)
- **DoD & Test headless** :
  - `tests/test_lot2_slots_and_physics.gd` : vérifie enregistrement de slots, exclusion mutuelle à l'occupation, libération, et convergence/stabilité numérique du `SpringBoneSolver` sur 60 ticks.

---

### Lot 3 — Personnalisation Avancée d'Avatars (CAS v2)
- **Objectif** : dépasser les seules teintes cheveux/tenue actuelles avec morphs détaillés, accessoires modulaires, réglages matériaux PBR et profils CAS v2 persistants.
- **Modules à créer** :
  - `scripts/avatar_morph_controller.gd` (`class_name AvatarMorphController`)
  - `scripts/wardrobe_manager.gd` (`class_name WardrobeManager`)
- **Capacités détaillées** :
  - **Morphs visage & corps** :
    - Introspection automatique des blendshapes `ArrayMesh` du VRM (visage, expressions, morphs morphologiques).
    - Ajustement borné et réversible de proportions d'os (`scale` borné ex. `[0.80, 1.25]` sur tête, épaules, hanches, taille globale) sans casser le solveur IK.
  - **Garde-robe modulaire** :
    - Masquage/affichage sélectif des sous-surfaces/nœuds de tenue du modèle.
    - Attachement d'accessoires `.glb` sur os humanoïdes (`head`, `neck`, `chest`, `leftHand`, `rightHand`, `hips`) avec offset/rotation/échelle mémorisés.
  - **Matériaux PBR** : contrôle par zone (`skin`, `hair`, `outfit`, `accent`) de `albedo_color`, `roughness`, `metallic` et `emission_energy` (néon).
  - **Profils CAS JSON v2** : sauvegarde/chargement complets sous `user://profiles/<name>.cas.json` (VRM source, morphs, échelles d'os, accessoires équipés, matériaux PBR).
- **Extension API `:8790`** :
  - `list_morphs` (`actor_id`)
  - `set_morphs` (`actor_id`, `blendshapes`: dict, `bone_scales`: dict)
  - `equip_item` / `unequip_item` (`actor_id`, `slot`, `asset_path`, `offset`, `scale`)
  - `set_material_params` (`actor_id`, `zone`, `params`)
  - `save_avatar_profile` / `load_avatar_profile` (`actor_id`, `profile_name`)
- **DoD & Test headless** :
  - `tests/test_lot3_cas_v2.gd` : vérifie le bornage strict des `bone_scales`, l'équipement/retrait sur un squelette synthétique, et la sérialisation/désérialisation aller-retour d'un profil CAS v2.

---

### Lot 4 — Studio Photo / Vidéo Avancé
- **Objectif** : transformer la timeline et les 8 presets caméras actuels en un vrai banc de montage photo/vidéo avec keyframes, profondeur de champ, éclairages 3-points et export batch.
- **Modules à créer** :
  - `scripts/camera_director.gd` (`class_name CameraDirector`)
  - `scripts/postfx_lighting_manager.gd` (`class_name PostfxLightingManager`)
- **Capacités détaillées** :
  - **Timeline à keyframes multi-pistes** : keyframes indexées par temps `t` (secondes) pilotant position/rotation/FOV caméra, pose/expression acteur et preset lumière, avec interpolation `step`, `linear`, `ease_in_out` ou `cubic`.
  - **Profondeur de champ (DoF)** : pilotage `CameraAttributesPractical` (activation, distance focale manuelle ou suivi automatique d'un `actor_id`, ouverture/flou).
  - **Presets d'éclairage & post-FX** : `golden_hour`, `neon_club`, `soft_studio`, `candle_noir`, `cyber_rim` (key/fill/rim lights, tonemap, exposition, glow contrôlé compatible `gl_compatibility`).
  - **Export Storyboard JSON v2 & Rendu Batch** : déclenchement de rafales PNG sur une liste de plans (`shot_list`) et compatibilité directe avec Movie Maker `--write-movie --fixed-fps 60`.
- **Extension API `:8790`** :
  - `set_timeline_keyframe` (`t`, `track`, `data`, `easing`)
  - `play_timeline` (`playing`, `t`, `duration_s`, `loop`)
  - `set_dof` (`enabled`, `focus_actor_id` ou `focus_distance`, `blur_amount`)
  - `apply_lighting_preset` (`preset_id`, `intensity`, `key_color`, `rim_color`)
  - `render_shot_list` (`shots`, `output_dir`)
- **DoD & Test headless** :
  - `tests/test_lot4_camera_postfx.gd` : vérifie l'interpolation temporelle des keyframes (`linear` & `ease_in_out`), l'application des presets d'éclairage et la configuration DoF sans erreur en headless.

---

### Lot 5 — Mode Jeu / Bac à Sable IA piloté par Gladys
- **Objectif** : passer du studio statique à un mode bac à sable vivant où plusieurs avatars se déplacent, interagissent avec les slots, changent d'humeur et dialoguent sous la direction haut niveau de Gladys.
- **Modules à créer** :
  - `scripts/sandbox_director.gd` (`class_name SandboxDirector`)
  - `scripts/actor_behavior_controller.gd` (`class_name ActorBehaviorController`)
- **Capacités détaillées** :
  - **Navigation locale & évitement d'obstacles** : déplacement fluide vers cible (point 3D ou slot libre) avec répulsion douce autour des props et des autres acteurs (couplé à l'animation `walk` de `grounded_ik_animator.gd`).
  - **Machine à états d'humeur & routines autonomes** : états `idle`, `stroll`, `interact_slot`, `converse`, `pose_camera` et humeurs (`calm`, `playful`, `focused`, `dramatic`) modulant automatiquement posture, regard et fréquence d'animation.
  - **Dialogues 3D & lip-sync** : bulle de texte HUD/3D au-dessus de l'acteur + lecture audio WAV locale (`studio_api_client.gd`) avec ouverture bouche synchronisée.
  - **Scénarios JSON pilotés par Gladys** : exécution ordonnée d'un script multi-étapes (déplacements, slots, répliques, caméras, attentes) pilotable en une commande via `control_avatar_studio_3d` (`gladys_avatar_studio_control.py`).
- **Extension API `:8790`** :
  - `set_sandbox_mode` (`enabled`, `autonomy_level`)
  - `set_actor_goal` (`actor_id`, `goal`: `move_to|use_slot|follow_actor|look_at_actor|idle`, `params`)
  - `set_actor_mood` (`actor_id`, `mood`)
  - `speak_line` (`actor_id`, `text`, `wav_path`, `duration_s`)
  - `run_scenario` (`scenario_id` ou payload JSON étapes)
- **DoD & Test headless** :
  - `tests/test_lot5_sandbox_director.gd` : vérifie les transitions de machine à états, l'évitement simple entre 2 acteurs/obstacles sur N ticks simulés, et l'avancement déterministe d'un scénario multi-étapes.

---

## 4. Ordre d'Exécution, Dépendances & Risques

| Ordre | Lot | Dépendances | Risques principaux & parades |
|---:|---|---|---|
| **1** | **Lot 1** — Poses & Animations | Socle existant (`vrm_runtime_loader.gd`, `grounded_ik_animator.gd`) | Différences d'axes VRM 0.x vs 1.0 et `.bvh` → normaliser via les noms d'os canoniques de `vrm_runtime_loader.gd` et tester sur `Lia_NeonEcho.vrm` + un VRM 0.x (`Aurora.vrm`). |
| **2** | **Lot 2** — Slots & Spring Physics | Lot 1 (blending de poses) + `prop_runtime_loader.gd` | Explosion numérique du `SpringBoneSolver` si `delta` élevé → clamper `delta <= 0.05` et sous-pas fixe. |
| **3** | **Lot 3** — CAS v2 | Socle `vrm_runtime_loader.gd` | Déformation cassant l'IK → borner `bone_scales` (`0.80–1.25`) et ne jamais scaler les os feuilles des pieds hors tolérance. |
| **4** | **Lot 4** — Studio Photo/Vidéo | Lot 1 (timeline poses) + `stage_set_builder.gd` | Coût GPU DoF/glow sous `gl_compatibility` → garder un mode léger désactivable en 1 flag (`set_dof(enabled=false)`). |
| **5** | **Lot 5** — Bac à Sable IA | Lots 1 + 2 + 4 (poses, slots, caméras) | Deadlock de deux acteurs visant le même slot → verrouillage atomique dans `InteractionSlotManager` + timeout de repli. |

**Critère global de succès** : après chaque lot, `studio_main.gd` reste sous contrôle (< +150 lignes de colle par lot), l'API `:8790` reste rétrocompatible avec `tools/gladys_avatar_studio_control.py`, et **100 % des tests headless passent**.

---

## 5. Protocole de Pilotage Autonome par Gladys (0 €)

Gladys exécute les lots **à 0 € de tokens cloud** en s'appuyant sur `local_coder_run` (`.110:8085`) puis la CI locale :

1. **Lecture ciblée** : lire uniquement la section du lot courant dans `docs/SPEC_AVATAR_STUDIO_3D_V2.md` et les scripts existants concernés (`read_file`).
2. **Contrôle anti-contention** : vérifier que `.110:8085` a `is_processing: false` (géré nativement par `local_coder_run`).
3. **Délégation bornée** : appeler `local_coder_run(engine="claude", mode="accept-edits", target_files=[...])` avec **1 sous-lot de ≤ 3 fichiers à la fois** (modules + tests d'abord, puis hooks `:8790` dans `studio_main.gd`).
4. **Validation obligatoire après chaque sous-lot** (`run_command`) :
   - `godot --headless --path packages/avatar-studio-godot --script res://tests/test_avatar_studio_headless.gd`
   - `godot --headless --path packages/avatar-studio-godot --script res://tests/test_lot<N>_*.gd`
   - `bash tools/ci_godot_headless.sh`
5. **Revue & escalade** : inspecter `git diff --stat` et `git diff`. N'escalader vers `antigravity_run_task` qu'après 2 échecs de validation sur le même bloc.

### Mandats prêts à coller pour Gladys / `local_coder_run`

#### Mandat Lot 1 — Poses & Animations Multi-Acteurs
> Lis `docs/SPEC_AVATAR_STUDIO_3D_V2.md` (section Lot 1) et `packages/avatar-studio-godot/scripts/vrm_runtime_loader.gd`, `custom_pose_loader.gd`, `grounded_ik_animator.gd`.
> Crée `packages/avatar-studio-godot/scripts/pose_sequencer.gd` (`PoseSequencer`) et `packages/avatar-studio-godot/scripts/vrma_bvh_importer.gd` (`VrmaBvhImporter`), étends `custom_pose_loader.gd` pour `coupled_poses`, branche les actions `:8790` (`load_sequence`, `play_sequence`, `blend_pose`, `set_actor_look_at`, `import_motion`) via hooks minimaux dans `studio_main.gd`, et écris `packages/avatar-studio-godot/tests/test_lot1_pose_sequencer.gd`.
> Valide avec les tests headless Godot existant + Lot 1.

#### Mandat Lot 2 — Interactions Décors, Mobilier & Physique Légère
> Lis `docs/SPEC_AVATAR_STUDIO_3D_V2.md` (section Lot 2) et `packages/avatar-studio-godot/scripts/prop_runtime_loader.gd`, `stage_set_builder.gd`.
> Crée `packages/avatar-studio-godot/scripts/interaction_slot_manager.gd` (`InteractionSlotManager`) et `packages/avatar-studio-godot/scripts/spring_bone_solver.gd` (`SpringBoneSolver`), déclare des slots sur les props natifs/décors, ajoute les actions `:8790` (`list_slots`, `assign_actor_slot`, `release_actor_slot`, `set_spring_physics`) via hooks minimaux dans `studio_main.gd`, et écris `packages/avatar-studio-godot/tests/test_lot2_slots_and_physics.gd`.
> Valide avec les tests headless Godot existant + Lot 2.

#### Mandat Lot 3 — Personnalisation Avancée d'Avatars (CAS v2)
> Lis `docs/SPEC_AVATAR_STUDIO_3D_V2.md` (section Lot 3) et `packages/avatar-studio-godot/scripts/vrm_runtime_loader.gd`.
> Crée `packages/avatar-studio-godot/scripts/avatar_morph_controller.gd` (`AvatarMorphController`) et `packages/avatar-studio-godot/scripts/wardrobe_manager.gd` (`WardrobeManager`), branche les actions `:8790` (`list_morphs`, `set_morphs`, `equip_item`, `unequip_item`, `set_material_params`, `save_avatar_profile`, `load_avatar_profile`) via hooks minimaux dans `studio_main.gd`, et écris `packages/avatar-studio-godot/tests/test_lot3_cas_v2.gd`.
> Valide avec les tests headless Godot existant + Lot 3.

#### Mandat Lot 4 — Studio Photo / Vidéo Avancé
> Lis `docs/SPEC_AVATAR_STUDIO_3D_V2.md` (section Lot 4) et `packages/avatar-studio-godot/scripts/stage_set_builder.gd`.
> Crée `packages/avatar-studio-godot/scripts/camera_director.gd` (`CameraDirector`) et `packages/avatar-studio-godot/scripts/postfx_lighting_manager.gd` (`PostfxLightingManager`), branche les actions `:8790` (`set_timeline_keyframe`, `play_timeline`, `set_dof`, `apply_lighting_preset`, `render_shot_list`) via hooks minimaux dans `studio_main.gd`, et écris `packages/avatar-studio-godot/tests/test_lot4_camera_postfx.gd`.
> Valide avec les tests headless Godot existant + Lot 4.

#### Mandat Lot 5 — Mode Jeu / Bac à Sable IA piloté par Gladys
> Lis `docs/SPEC_AVATAR_STUDIO_3D_V2.md` (section Lot 5) et `packages/avatar-studio-godot/scripts/studio_api_client.gd`, `interaction_slot_manager.gd`.
> Crée `packages/avatar-studio-godot/scripts/sandbox_director.gd` (`SandboxDirector`) et `packages/avatar-studio-godot/scripts/actor_behavior_controller.gd` (`ActorBehaviorController`), branche les actions `:8790` (`set_sandbox_mode`, `set_actor_goal`, `set_actor_mood`, `speak_line`, `run_scenario`) via hooks minimaux dans `studio_main.gd` et `tools/gladys_avatar_studio_control.py` si besoin, et écris `packages/avatar-studio-godot/tests/test_lot5_sandbox_director.gd`.
> Valide avec les tests headless Godot existant + Lot 5 + smoke `:8790`.

---

## 6. Commandes de Validation & CI

```bash
# 1. Test headless socle existant
godot --headless --path packages/avatar-studio-godot --script res://tests/test_avatar_studio_headless.gd

# 2. Tests headless des nouveaux lots (au fur et à mesure)
godot --headless --path packages/avatar-studio-godot --script res://tests/test_lot1_pose_sequencer.gd

# 3. CI Godot headless globale du monorepo
bash tools/ci_godot_headless.sh

# 4. Smoke pilotage live Gladys (:8790) quand une instance GUI est ouverte
python3 tools/gladys_avatar_studio_control.py status
```
