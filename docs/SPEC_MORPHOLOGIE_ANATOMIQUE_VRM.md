# Spécification — Pipeline Morphologie Anatomique Multi-Profils VRM 1.0 / GLB

**Date** : 2026-12-23  
**Périmètre** : Usine Blender 5.2 + MPFB2 (`tools/studio_content_engine/`) · Avatar Studio 3D (`packages/avatar-studio-godot/`) · Export compatible Compagnon (`compagnon-desktop` / Web `.100`) & MMO (`prime-client`)  
**Hors périmètre** : aucune modification runtime O2 (`packages/prime-hub` / `packages/prime-client`)

---

## 1. Rapport d'audit MPFB2 (environnement local Blender 5.2.2 LTS)

### Assets installés (`system_assets_installed: true`)

| Catégorie | Quantité | Détails clés |
|---|---:|---|
| `skins` | 46 | Peaux CC0 haute définition, dont `Saltycowdawg genuine caucasian female with genitals`, `Spreadcore alana caucasian female with genitals skin`, `Bobby 03 young female hairless`, gamme `Toigo` (`bronze`, `freckles`, `ginger`, `makeup`), `Young/Middleage/Old` (`african`/`asian`/`caucasian`, `male`/`female`) |
| `clothes` | 65 | Tenues complètes, tops, pantalons, shorts, bottes, chaussures CC0 |
| `hair` | 35 | Coiffures 3D variées (bobs, queues de cheval, tresses, coupes courtes/longues) |
| `proxymeshes` | 7 | `Female generic`, `Female muscle 13442`, `Female1605`, `Male generic`, `Male muscle 13290`, `Male1591`, `Proxy741` |
| `eyes` / `eyebrows` / `eyelashes` | 2 / 12 / 4 | `Low-poly`, `High-poly` + sourcils/cils alpha |
| `teeth` / `tongue` | 6 / 1 | `Teeth base` + `shape01..05`, `Tongue01` |
| `genitals` (proxymeshes CC0) | **5** | **Résolu (Option 1 & 2)** : pack officiel MakeHuman **100 % CC0** installé via [`install_mpfb_anatomy_cc0_pack.py`](../tools/studio_content_engine/install_mpfb_anatomy_cc0_pack.py) (`Adult female genitalia remapped`, `Adult male genitalia`, `Female generic with simplified genitals fixed`, `Female muscular simplified genitals`, `Simple penis`) — anciens IDs AGPL `85`/`86`/`98`/`982`/`1026` strictement exclus |
| `skins` anatomiques (`with genitals`, CC0) | **8** | 6 peaux officielles CC0 (`Young Caucasian/Asian/African Male/Female with Genitals`) ajoutées aux 2 existantes (`Saltycowdawg…`, `Spreadcore…`) |
| Dossier local extensible | ✅ | [`tools/studio_content_engine/assets/anatomy/`](../tools/studio_content_engine/assets/anatomy/README.md) (`.proxy`, `.mhclo`, `.glb`/`.gltf` sur bone `pelvis`) |
| `bodyparts` / `rigs` / `materials` / `poses` (packs utilisateur) | 0 | Utilisation des rigs standards intégrés MPFB2 |

### Targets MPFB2 natifs (**1 258 fichiers `.target.gz`**, 24 catégories)

Racine : `/home/lbg/.config/blender/5.2/extensions/blender_org/mpfb/data/targets`

| Catégorie | Nb | Catégorie | Nb | Catégorie | Nb |
|---|---:|---|---:|---|---:|
| `macrodetails` | 348 | `cheek` | 16 | `forehead` | 8 |
| `breast` | 228 | `chin` | 15 | `stomach` | 8 |
| `expression` | 102 | `hip` | 14 | `eyebrows` | 6 |
| `eyes` | 68 | `neck` | 20 | `genitals` | 6 |
| `asym` | 62 | `hands` | 22 | `pelvis` | 4 |
| `legs` | 58 | `head` | 27 | `buttocks` | 2 |
| `arms` | 50 | `feet` | 30 | `nose` | 42 |
| `ears` | 44 | `mouth` | 44 | `torso` | 34 |

### Rigs standards MPFB2 disponibles

- `game_engine` : **53 os** (compatible Mixamo / VRMA / VRM 1.0 / `prime-client`).
- `game_engine_with_breast` : **55 os** (ajoute `breast_l` et `breast_r` avec poids pré-calculés dans `weights.game_engine_with_breast.json`).

### Lacunes connues & pistes d'évolution ultérieures

1. **Option 3 — Livré ✅ (subrig secondaire + upgrade existants + shader faux-SSS)** :
   - Os secondaires injectés automatiquement en `studio_hd` (`glute_l`, `glute_r`, `genital_base`, et `genital_tip` masculin) avec poids gaussiens lissés conservatifs (`compute_gaussian_weight`).
   - Mode non destructif **`upgrade_anatomy`** (`blender_vrm_factory.py upgrade --vrm <nom>.vrm` / `POST /api/blender/upgrade_vrm_anatomy`) qui enrichit un `.vrm` existant en `<nom>_hd.vrm` sans écraser l'original.
   - Shader peau léger faux-SSS [`skin_faux_sss.gdshader`](../packages/avatar-studio-godot/shaders/skin_faux_sss.gdshader) + [`skin_shader_manager.gd`](../packages/avatar-studio-godot/scripts/skin_shader_manager.gd) (`5` presets : `realistic_warm`, `soft_porcelain`, `bronze_sun`, `studio_matte`, `glossy_wet`), applicable à chaud sur tous les modèles existants (VRoid/CC0/MPFB2) et compatible `gl_compatibility`.
2. **Piste ultérieure optionnelle** : correctifs de collision / compression capsule ou profil GPU `Forward+` sur `.10` pour SSS screen-space natif.
3. **Déformations de contact** : les SpringBones gèrent l'inertie et la gravité ; des *corrective blendshapes* pilotés par angle d'os et des colliders sphère/capsule viendront en phase ultérieure.

---

## 2. Matrice des 3 profils d'export (`EXPORT_PROFILES`)

Une seule usine Blender MPFB2 produit des assets cohérents adaptés à chaque cible :

| Profil | Cible | Rig MPFB2 | Shape keys corps (`Body_*`) | Corps sous vêtements (`MASK`) | Objectif |
|---|---|---|---:|---|---|
| **`studio_hd`** | Avatar Studio 3D (`packages/avatar-studio-godot`) | `game_engine_with_breast` (**55 os**) | **Oui** (33 morphs runtime exportés dans `.vrm` et `_godot.glb`) | **Conservé intact** (`MASK` retiré sans appliquer) | Gros plans, édition CAS v2 temps réel, physique secondaire `breast_l`/`breast_r` |
| **`companion`** *(défaut rétrocompatible)* | Compagnon Desktop & Web (`compagnon-desktop`, CT `.100`) | `game_engine` (**53 os**) | Non (morphologie bakée dans le mesh) | Masqué (`MASK` appliqué) | Légèreté WebGL / Three-VRM |
| **`mmo_lod`** | Client MMO (`packages/prime-client`) | `game_engine` (**53 os**) | Non (0 shape key corps, morphologie bakée) | Masqué (`MASK` appliqué) | Réduction triangles & FPS multi-joueurs |

Les trois flags dérivés du profil restent surchargeables individuellement via l'API (`use_secondary_rig`, `export_body_shapekeys`, `keep_intact_body_under_clothes`).

---

## 3. Catalogue runtime `STUDIO_HD_RUNTIME_TARGETS` (33 morphs vérifiés)

Tous les chemins ci-dessous sont vérifiés existants sous `LocationService.get_mpfb_data("targets")` :

| Blendshape VRM / GLB | Catégorie Godot | Fichier MPFB2 relatif (`targets/`) |
|---|---|---|
| `Body_Bust_Incr` / `Body_Bust_Decr` | `breast` | `torso/measure-bust-circ-{incr,decr}.target.gz` |
| `Body_BreastDist_Incr` / `Body_BreastDist_Decr` | `breast` | `breast/breast-dist-{incr,decr}.target.gz` |
| `Body_BreastPoint_Incr` / `Body_BreastPoint_Decr` | `breast` | `breast/breast-point-{incr,decr}.target.gz` |
| `Body_BreastHeight_Up` / `Body_BreastHeight_Down` | `breast` | `breast/breast-trans-{up,down}.target.gz` |
| `Body_BreastVolumeVert_Up` / `Body_BreastVolumeVert_Down` | `breast` | `breast/breast-volume-vert-{up,down}.target.gz` |
| `Body_NippleSize_Incr` / `Body_NippleSize_Decr` | `breast` | `breast/nipple-size-{incr,decr}.target.gz` |
| `Body_NipplePoint_Incr` | `breast` | `breast/nipple-point-incr.target.gz` |
| `Body_Waist_Incr` / `Body_Waist_Decr` | `torso` | `torso/measure-waist-circ-{incr,decr}.target.gz` |
| `Body_TorsoPectoral_Incr` | `torso` | `torso/torso-muscle-pectoral-incr.target.gz` |
| `Body_TorsoVShape_Incr` | `torso` | `torso/torso-vshape-incr.target.gz` |
| `Body_TorsoDorsi_Incr` | `torso` | `torso/torso-muscle-dorsi-incr.target.gz` |
| `Body_Hips_Incr` / `Body_Hips_Decr` | `hips_buttocks` | `hip/hip-scale-horiz-{incr,decr}.target.gz` |
| `Body_HipsCirc_Incr` / `Body_HipsCirc_Decr` | `hips_buttocks` | `torso/measure-hips-circ-{incr,decr}.target.gz` |
| `Body_Buttocks_Incr` / `Body_Buttocks_Decr` | `hips_buttocks` | `buttocks/buttocks-volume-{incr,decr}.target.gz` |
| `Body_StomachTone_Incr` / `Body_StomachTone_Decr` | `stomach_pelvis` | `stomach/stomach-tone-{incr,decr}.target.gz` |
| `Body_StomachPregnant_Incr` | `stomach_pelvis` | `stomach/stomach-pregnant-incr.target.gz` |
| `Body_PelvisBulge_Incr` / `Body_PelvisBulge_Decr` | `stomach_pelvis` | `pelvis/bulge-{incr,decr}.target.gz` |
| `Body_PelvisTone_Incr` | `stomach_pelvis` | `pelvis/pelvis-tone-incr.target.gz` |
| `Body_GenitalLength_Incr` | `anatomy` | `genitals/penis-length-incr.target.gz` |
| `Body_GenitalCirc_Incr` | `anatomy` | `genitals/penis-circ-incr.target.gz` |
| `Body_GenitalTesticles_Incr` | `anatomy` | `genitals/penis-testicles-incr.target.gz` |

---

## 4. Pipeline Blender de préservation des shape keys en T-Pose

Ordre strict obligatoire (évite la désindexation MakeHuman et le rejet `modifier_apply` de Blender sur les meshes à shape keys) :

1. Créer le basemesh MPFB2 (`feet_on_ground=False`, `macro["height"]=0.5`) + attacher le rig sélectionné (`game_engine_with_breast` ou `game_engine`).
2. Appliquer les `anatomy_targets` statiques optionnels (résolution sécurisée : refus de tout `..` / chemin absolu hors `targets/`), poids clampés `[0.0, 1.0]`, puis `HumanService.refit(human)`.
3. Exécuter `TargetService.bake_targets(obj)` sur `human` et les vêtements (fige les macros + `anatomy_targets` dans le `Basis` ; repli `shape_key_remove(all=True, apply_mix=True)` si nécessaire).
4. **Si `export_body_shapekeys == True`** : charger sur `human` (AVANT la suppression des helpers) chaque target de `STUDIO_HD_RUNTIME_TARGETS` avec `weight=0.0, name=bs_name`.
5. Retirer le modifier `MASK` `Hide helpers` puis supprimer les groupes `HelperGeometry` / `JointCubes` en Edit Mode (`bpy.ops.mesh.delete(type="VERT")`) sur `human` (préserve 100 % la correspondance 1:1 des shape keys `Body_*` sur les 13 380 sommets corps).
6. Modifiers `MASK` sur `human` : si `keep_intact_body_under_clothes == True`, supprimer le modifier sans l'appliquer ; sinon l'appliquer.
7. Appliquer la T-Pose évaluée via **`_apply_armature_tpose_preserving_shapekeys(obj, rig)`** :
   - Sans shape keys (ou 1 seule clé `Basis`) : chemin classique `modifier_apply(Armature)` + recréation du modifier.
   - Avec plusieurs shape keys : lire les coordonnées T-Pose de `Basis` puis de chaque clé `k` (`k.value = 1.0`, `depsgraph.update()`, `obj.evaluated_get(depsgraph).data.vertices`), supprimer les shape keys et l'ancien modifier `Armature`, réécrire `Basis` + chaque shape key T-Pose (`value = 0.0`), puis recréer le modifier `Armature`.
8. Appliquer le décalage vertical `lift_z` et `stature_scale` simultanément sur `obj.data.vertices` **et** sur chaque `sk.data[i].co` (y compris `Basis`).
9. Exporter `.vrm` (`export_scene.vrm`) et `_godot.glb` (`export_scene.gltf` avec `export_morph=True`).

---

## 5. Interfaces API & CLI

- **CLI `tools/studio_content_engine/blender_vrm_factory.py create`** :
  - `--profile {studio_hd,companion,mmo_lod}` (défaut `companion`)
  - `--cupsize FLOAT` (optionnel `0..1`)
  - `--firmness FLOAT` (optionnel `0..1`)
  - `--anatomy-json PATH_OU_JSON` (dict `{alias_ou_chemin_relatif: poids}`)
- **API Studio `:8090` (`POST /api/blender/create_mpfb`)** :
  - Nouveaux champs optionnels rétrocompatibles sur `BlenderCreateMpfbRequest` : `export_profile`, `cupsize`, `firmness`, `anatomy_targets`, `export_body_shapekeys`, `use_secondary_rig`, `keep_intact_body_under_clothes`.
  - `GET /api/blender/assets` enrichi avec `proxymeshes`, `rigs_supported`, `export_profiles`, `anatomy_runtime_morphs`, `target_categories`.
- **Avatar Studio Godot `:8790`** :
  - `VrmRuntimeLoader.AvatarHandle` expose `morph_meshes` (tous meshes avec blendshapes) et `skin_materials`.
  - `AvatarMorphController.list_morphs` retourne `blendshapes` (liste plate rétrocompatible) + `categories` (`breast`, `torso`, `hips_buttocks`, `stomach_pelvis`, `anatomy`, `face`, `other` — inclut désormais `thigh` dans `hips_buttocks`).
  - `SpringBoneSolver` découvre automatiquement les os secondaires `breast_l`, `breast_r`, `glute_l`, `glute_r`, `genital_base`, `genital_tip` (`chest`, `hips` et `pelvis` restent exclus).
  - **`AnatomyCasPanel` (`packages/avatar-studio-godot/scripts/anatomy_cas_panel.gd`)** : panneau modulaire intégré dans la sidebar CAS (`studio_main.gd`) pilotant `SkinShaderManager` (ON/OFF + 5 presets faux-SSS `gl_compatibility`/`Forward+`) et les 18 sliders `Body_*` en temps réel (+ Reset).

## Finalisation 2026-12-26 (Option PBR Peau, 5 Bases StudioHD & UI Web/Godot)

- **Option PBR peau subtile (`--enhance-skin-pbr` / `enhance_skin_pbr`)** :
  - `generate_subtle_skin_micro_normal_rgba(size=256, seed=42, strength=0.14)` + `_enhance_body_skin_pbr(...)` dans `blender_vrm_worker.py` (normal map tangente tileable `Non-Color` packée + `Roughness=0.44` sans altérer l'albedo ni casser MToon).
  - Exposé dans `blender_vrm_factory.py upgrade --enhance-skin-pbr` et `POST /api/blender/upgrade_vrm_anatomy` (`BlenderUpgradeAnatomyRequest`).
- **5 bases `*_StudioHD.vrm` validées (VRM 1.0, `FLIPPED=0/5`, `18` morphs `Body_*`, zéro écrasement des originaux)** :
  - `Base_FemNeutre_StudioHD.vrm` (`10,5 Mo`, corps intact sans sous-vêtements peints)
  - `Base_MascNeutre_StudioHD.vrm` (`10,5 Mo`, corps intact sans sous-vêtements peints)
  - `Compagnon_StudioHD.vrm` (`16,2 Mo`, `116` os, `enhanced_skin_mats=2`, `spring_bones=61`, `skin_surfs=2`)
  - `Base_Victoria_StudioHD.vrm` (`15,4 Mo`, `165` os, `enhanced_skin_mats=2`, `spring_bones=96`, `skin_surfs=2`)
  - `Marie_StudioHD.vrm` (`17,6 Mo`, `132` os, `enhanced_skin_mats=2`, `spring_bones=77`, `skin_surfs=2`)
- **Web CAS `:8090` (`tools/studio_content_engine/assets/stage3d/avatar_studio_cas.html`)** :
  - Sliders temps réel `Body_*` auto-introspectés et catégorisés dans `#tab-morphology` (+ Reset, persistés dans `exportCustomizationState` / `applySavedCustomization`).
  - Barre **Finition Peau (PBR / Reflets)** réversible (`Origine`, `Chaude`, `Porcelaine`, `Bronze`, `Matte`, `Satinée`) dans `#tab-appearance`.
  - Bloc **Upgrade Anatomique StudioHD** dans `#tab-factory` appelant `POST /api/blender/upgrade_vrm_anatomy` et rechargeant automatiquement le modèle généré.
- **Validations** :
  - `node --check` JS OK + HTTP `200` live `:8090`.
  - `ruff check` OK · `pytest` `16/16 PASS` (`test_mpfb_anatomy_profiles.py` + `test_image_sort_and_vrm_pipeline.py`).
  - Godot headless : `test_anatomy_cas_panel.gd`, `test_option3_skin_and_subrig.gd`, `test_lot3_cas_v2.gd`, `test_lot2_slots_and_physics.gd`, `verify_3_flagship` et `tools/ci_godot_headless.sh --quick` tous **PASS**.

## Audit Trous & Import Win10 OneDrive (2026-12-26)

- **Réparation des trous alpha (`tools/studio_content_engine/repair_vrm_skin_alpha.py`)** :
  - **24/65** modèles `*_hd.vrm` réparés (`19 445 344` px comblés par diffusion multi-échelle + relaxation Laplacienne, `alphaMode = OPAQUE`, reconstruction GLB alignée 4 octets, originaux intacts).
  - Ré-audit complet : **`REAUDIT_HD total=65 ALPHA_HOLE_COUNT=0 NON_OPAQUE_COUNT=0`**.
  - Hook `_repair_body_skin_alpha_holes` intégré dans `_mode_upgrade_anatomy` (`blender_vrm_worker.py`).
  - 5/5 modèles réparés validés dans Godot headless (`DemonHorn_hd`, `Base_DarkShibu_CC0_hd`, `AstralMages_Pack05_Void_Warlock_hd`, `Rebecca_hd`, `Greeny_hd` : `flipped=false`, `skin_surfs=2`).
- **Audit & Import `O:\OneDrive\Pictures\IA\Models` (copie lecture seule → `transfert_temp/win10_models_glb/`)** :
  - Capability `copier_glb_onedrive_vers_studio` ajoutée à `packages/cortex/windows_agent/Agent_IA/executor.py` et exécutée (`9/9` GLB copiés, `0` erreur).
  - **2 modèles riggés prêts au jeu convertis en VRM 1.0 StudioHD** (fix `_find_bone_name_ci` pour suffixes `_\d+` + mapping `mixamorig:*` + `vrm_runtime_loader.gd` `m_body`/`femalepbr`) :
    - `Win10_BaseFemale_StudioHD.vrm` (`8,1 Mo`, `69` os, `18` morphs `Body_*`, `5` os secondaires, `skin_surfs=1`, `flipped=false`, `nan=false`)
    - `Win10_JoseDiazPBR_StudioHD.vrm` (`19,3 Mo`, `232` os, `17` morphs `Body_*`, `5` os secondaires, `enhanced_skin_mats=1`, `skin_surfs=1`, `flipped=false`, `nan=false`)
  - **7 modèles haute densité non convertis auto** (besoin décimation/retopologie préalable) : `female_demon_girl_body_mesh_free.glb` (`307k` tris, non riggé), `free_base_body_female_nude.glb` (`204k` tris, non riggé, `0` texture), `gerl55.glb` (`320k` tris, non riggé), `nude_young_woman_standing.glb` (`500k` tris, non riggé), `velma.glb` (`1,14M` tris, non riggé), `femrefstylized0.glb` (`2,69M` tris, non riggé).
- **Nettoyage sous-vêtements/collants peints (`--clean-garments`, guidé par `Face_00_SKIN`)** :
  - `extract_face_skin_rgb` + `clean_painted_garments_with_face_ref` (`repair_vrm_skin_alpha.py`) : **`50/65` `*_hd.vrm` nettoyés** (`79 527 703` px comblés, `trans=0,0%` et **`painted_garment=0,00%`** sur les `11/11` modèles échantillonnés dont `AstralMages_Pack05_Void_Warlock_hd`, `NeonNeko_hd`, `DemonHorn_hd`, `Base_DarkShibu_CC0_hd`, `Base_Shibu_CC0_hd`, `Rebecca_hd`, `Mia_hd`, `Marie_hd`). Les modèles cyber/androïdes volontaires (`Compagnon`, `Lia_*`, `Insp_Aegis_*`, `Insp_Rusty_*`, `Insp_Androide_*`, `Aurora*`, `Greeny`) sont préservés.
  - Contrôle visuel Cycles (`Void_Warlock_hd`, `NeonNeko_hd` vêtements masqués) : peau uniforme alignée sur le visage, zéro soutien-gorge, culotte ni collant peint.
- **Décimation & conversion `4k_sucubo_nude_-_kranaway.glb` → `Win10_Succubus4K_StudioHD.vrm`** :
  - Pipeline `blender_vrm_worker.py` / `blender_vrm_factory.py` enrichi (`--max-triangles` `COLLAPSE` avec `delimit={'UV'}`, détachement wrappers Sketchfab, pivot rest-pose Y-up→Z-up, calage pieds `Z=0`, mapping `22/22` os Reallusion `b_*`, morphs multi-meshes `sukkub`).
  - Validé : `69 988` tris (depuis `810k`), `221` os (`glute_l/r`, `genital_base`), `18` morphs `Body_*` sur `morph_meshes=6`, `skin_surfs=6`, `spring_bones=33`, `flipped=false`, `nan=false`, `max_z=1,68 m`. Rendu de contrôle face/dos vérifié.
- **Mode « Peau Corps Unie » (1 clic réversible Web CAS + Godot + cuisson `--uniform-skin` / `uniform_body_skin`)** :
  - **Web CAS `:8090` (`avatar_studio_cas.html`)** : toggle `#chk-uniform-body-skin` dans **Visage/Peau**, bouton rapide `#btn-outfit-uniform-skin` dans **Vêtements**, checkbox `#ua-uniform-body-skin` dans **Usine Blender**. Échantillonne automatiquement la teinte médiane du visage (`sampleFaceSkinHex`), génère un `CanvasTexture` `256×256` avec micro-grain discret (`±1..2`), désactive transparence/alphaTest sur la peau corps uniquement (visage intact), persiste dans `exportCustomizationState`/`applySavedCustomization`, 100 % réversible.
  - **Godot Avatar Studio 3D (`skin_shader_manager.gd`, `anatomy_cas_panel.gd`, `studio_main.gd`)** : `set_uniform_body_skin` + `sample_face_skin_color` (compatible avec et sans shader faux-SSS `bronze_sun`, etc.), toggle dans `AnatomyCasPanel`, route `:8790` `set_uniform_body_skin`.
  - **Cuisson `.vrm` (`repair_vrm_skin_alpha.py`, `blender_vrm_worker.py`, `blender_vrm_factory.py`, `avatar_studio_manager.py`)** : `make_uniform_body_skin_rgba` + flags `--uniform-skin` / `--uniform-body-skin` / `BlenderUpgradeAnatomyRequest.uniform_body_skin`.

## Système Anatomique Génital & Digestif Fonctionnel (2026-12-27, v6.3)

- **Module procédural Blender 100 % interne CC0 ([`blender_anatomy_systems.py`](../tools/studio_content_engine/blender_anatomy_systems.py))** :
  - Câblé via `--functional-anatomy` / `functional_anatomy` dans `blender_vrm_worker.py`, `blender_vrm_factory.py` et `avatar_studio_manager.py`.
  - **Os fonctionnels** : `pelvic_floor`, `anal_sphincter`, `stomach_viscera`, `throat_bolus` + F (`genital_base`, `labia_l`, `labia_r`, `vaginal_canal`) / M (`genital_base`, `genital_mid`, `genital_tip`, `scrotum_l`, `scrotum_r`).
  - **Refonte rendu naturel v6.1** (corrigeant teinte cyan Web CAS, sphères flottantes, dérive en pose penchée et shape keys `Anat_*` actifs à `1.0`) :
    - Mesure de `crotch_z` sur la **vraie ligne médiane pelvienne** (`mid_half_x = max(0.016, hip_w * 0.22)` → `0,801 m` F au lieu de `0,734 m`).
    - Textures procédurales empaquetées `Anatomy_Skin_Pelvic_Tex` (`256×256` dégradé peau exacte → ombre chaude → chair rosée → muqueuse) et `Anatomy_Mucosa_Inner_Tex` (`32×32`), avec graphe **`KHR_materials_unlit` exact** (`TEX_IMAGE -> EMISSION -> Mix(Light Path.Is Camera Ray, Transparent, Emission)`) détecté automatiquement sur les bases VRoid (immunisé contre les lumières colorées du sol Web CAS).
    - Géométrie continue conformée par **`BVHTree.FromPolygons`** : F = grille vulvaire en amande (`17×21`, `±4,5 mm` de relief doux) + fossette anale compacte (`10,5 mm` strictement dans le sillon médian) + canaux internes fermés ; M = collerette pubienne soudée + phallus continu dégradé (`0,088 m`) + sac scrotal bilobé unique arrondi en goutte + fossette anale.
    - Transfert des poids de skinning par **`KDTree`** depuis `body_mesh` : bords externes `100 %` verrouillés (`mob = 0.0`) sur `Hips` / `UpperLeg` (zéro dérive en pose penchée / danse).
    - Correctifs critiques : suivi `BMVert` + `bm.verts.index_update()` avant `bm.to_mesh()` et **`kb.value = 0.0`** explicite sur tous les shape keys `Anat_*` créés (`NONZERO_CHECK count=0`).
  - **Morphs génitaux (`Anatomy_Pelvic_*`)** : F (`Anat_Vulva_Open`, `Anat_Vulva_Swelling`, `Anat_Clit_Expose`, `Anat_Anal_Sphincter_Open`) / M (`Anat_Phallus_Erect`, `Anat_Phallus_Length`, `Anat_Phallus_Girth`, `Anat_Scrotum_Hang`, `Anat_Anal_Sphincter_Open`).
  - **Morphs digestifs/respiratoires (`Body`)** : `Anat_Throat_Swallow`, `Anat_Breathing_Chest`, `Anat_Breathing_Belly`, `Anat_Stomach_Full`, `Anat_Belly_Distend`, `Anat_Pelvic_Relax`, `Anat_Anal_Open`.
- **6 bases `*_AnatHD.vrm` validées (sans écraser `*_StudioHD.vrm` ni originaux)** :
  - **`Base_FemNeutre_AnatHD.vrm`** (`69` os, `86` shape keys, `is_unlit=true`, `skin_srgb=[0.976, 0.902, 0.847]`, `NONZERO=0`, `x_avg=-0,000041`, `SK_DELTA` : `0,0054–0,0121`).
  - **`Base_MascNeutre_AnatHD.vrm`** (`70` os, `87` shape keys, `is_unlit=true`, `NONZERO=0`, `x_avg=-0,000001`, `SK_DELTA` : `0,0055–0,1095`).
  - **`Compagnon_AnatHD.vrm`** (`123` os, `86` shape keys, `is_unlit=true`, `skin_srgb=[0.482, 0.725, 0.914]` androïde auto-assorti, `NONZERO=0`, `x_avg=-0,00003`, `SK_DELTA` : `0,0054–0,0120`).
  - **`Marie_AnatHD.vrm`** (`NONZERO=0`, `x_avg=-0,00006`, `SK_DELTA` : `0,0054–0,0121`).
  - **`Base_Victoria_AnatHD.vrm`** (`NONZERO=0`, `x_avg=-0,00014`, `SK_DELTA` : `0,0054–0,0109`).
  - **`Win10_Succubus4K_AnatHD.vrm`** (`228` os, `29` shape keys, `is_unlit=false`, `body_meshes_count=6`, `skin_srgb=[0.741, 0.545, 0.439]`, filtre anti-queue `|y - hips.y| < 0,14` → `back_y=0,140` au lieu de `0,534`, `NONZERO=0`, `x_avg=+0,000021`, `SK_DELTA` : `0,0054–0,0120`).
  - *Note* : `Win10_BaseFemale_StudioHD.vrm` et `Win10_JoseDiazPBR_StudioHD.vrm` nécessitent une normalisation préalable de leur `matrix_world` d'armature Sketchfab (décalage `1–3,8 m`) avant conversion `*_AnatHD.vrm` ; aucune sortie décalée n'est conservée.
  - Planches Cycles validées visuellement (`fem_rest`, `fem_bent` sous `PointLight` cyan au sol, `masc` repos + érection `0.8`, gros-plans symétrie, `Compagnon`/`Marie`/`Base_Victoria`/`Win10_Succubus4K`).
- **Moteur physiologique déterministe Godot ([`avatar_physiology_controller.gd`](../packages/avatar-studio-godot/scripts/avatar_physiology_controller.gd))** :
  - Respiration cyclique thoracique/abdominale, onde de déglutition (`1,2 s`), transfert gastrique → intestinal (`stomach_fill → bowel_load`), onde d'élimination (`2,5 s`), arousal/érection et ouverture pelvienne/anale.
  - Intégré dans `anatomy_cas_panel.gd` (section `PHYSIOLOGIE & DIGESTION`), `avatar_morph_controller.gd` (catégorie `digestive`), `spring_bone_solver.gd`, `vrm_runtime_loader.gd` (`anatomy_skin`) et `studio_main.gd` (`:8790` routes `get_physiology_state`, `set_physiology`, `trigger_ingest`, `trigger_eliminate`).
- **UI Web CAS `:8090` (`avatar_studio_cas.html`)** :
  - Classification `mucosa` → `"anatomy_inner"` (exclu de l'onglet Vêtements et non écrasé en couleur peau unie), `Anatomy_Skin_Pelvic` conservé dans `"skin"`.
  - Catégorie `digestive` + libellés FR pour `Anat_*`, barre temps réel `#physio-live-bar` (`requestAnimationFrame` respiration, boutons `Ingérer / Déglutir`, `Vidange digestive`) et checkbox `#ua-functional-anatomy` dans Usine Blender.
- **Validations** :
  - `ruff check` : `All checks passed!` · `pytest` : **`20/20 PASS`** (`1,25 s`).
  - Godot headless : `test_functional_anatomy_and_physiology.gd` (**PASS** : `FemAnat dig=6 anat=4 spring=9 nan=false`, `MascAnat dig=6 anat=5 spring=11 nan=false`), `test_anatomy_cas_panel.gd`, `test_option3_skin_and_subrig.gd`, `test_lot3_cas_v2.gd` et `tools/ci_godot_headless.sh --quick` (**24 s**) tous **PASS**.

### Extensions v6.3 — Correctifs MToon1/T-Pose, Orifices Interactifs & Sonde 3D (2026-12-27)

- **Correctifs modèles & rendu** :
  - Clonage `MToon1` (`base_color_texture`, `shade_color_factor`, `shading_toony_factor`, `shading_shift_factor`, `parametric_rim_*`) sur `Anatomy_Skin_Pelvic` / `Anatomy_Mucosa_Inner` pour `Base_Victoria_AnatHD.vrm` et `Marie_AnatHD.vrm`.
  - Nettoyage des sous-vêtements peints via `repair_vrm_skin_alpha.py --clean-garments --apply` (`Base_Victoria_AnatHD` : `184 626` px, `Marie_AnatHD` : `2 513 436` px).
  - Cuisson de la pose évaluée debout en T-pose (`blender_vrm_worker.py`) et mapping `*.L/*.R` pour `Win10_BaseFemale_StudioHD.vrm` (`Z=[-0.009, 1.800]`, `18/18` morphs `Body_*`) et `Win10_JoseDiazPBR_StudioHD.vrm` (`12/12` os).
  - Garde anti-orteils asymétriques sur `Win10_Succubus4K_AnatHD.vrm` (`left_toes`/`right_toes` vidés si `|toe_l.z - toe_r.z| > 0.08`).
- **Nouveaux morphs d'orifices & profondeur ([`blender_anatomy_systems.py`](../tools/studio_content_engine/blender_anatomy_systems.py))** — état au repos `0.0` inchangé :
  - Corps (`ANAT_BODY_MORPH_NAMES` `7 → 9`) : `Anat_Anal_Body_Dilate`, `Anat_Pelvic_Depth_Bulge`.
  - Féminin (`ANAT_GENITAL_MORPH_NAMES_F` `4 → 7`) : `Anat_Vaginal_Dilate`, `Anat_Anal_Dilate`, `Anat_Canal_Depth`.
  - Masculin (`ANAT_GENITAL_MORPH_NAMES_M` `5 → 8`) : `Anat_Anal_Dilate`, `Anat_Phallus_Angle_Up`, `Anat_Phallus_Angle_Down`.
  - **6 bases `*_AnatHD.vrm` régénérées & vérifiées en multi-primitives** (`NONZERO=0`, symétrie `|x_avg_anal| ≤ 0,085 mm`) : `Vaginal_Dilate=15,9 mm`, `Anal_Dilate=16,7 mm`, `Canal_Depth=26,9 mm`, `Phallus_Angle=50,1 mm`, `Anal_Body_Dilate=10,7–17,0 mm`, `Pelvic_Depth_Bulge=3,9–13,6 mm`.
- **Web CAS `:8090` ([`avatar_studio_cas.html`](../tools/studio_content_engine/assets/stage3d/avatar_studio_cas.html))** :
  - Isolation hiérarchique des raw bones (`computeBoneScales()` compensant les os enfants directs `hips/spine/chest/neck/shoulders/upperArm/hand/upperLeg/lowerLeg/foot`).
  - Séparation stricte `VrmEditor.bodyMorphs` (curseurs manuels) vs `PhysioLive.liveMorphs` (effets live) + fix `Cycle Test (6s)` (`data-body-morph` + pause live pendant la démo).
  - Section **Intimité & Orifices Interactifs** dans `#physio-live-bar` : cible `none`/`vaginal`/`anal`/`both`, sliders *Excitation / Arousal*, *Profondeur / Dilatation*, *Rythme (BPM 0–120)*, bouton **Vue Dessous / Périnée** (`#btn-cam-perineum`), et **Sonde 3D opaque** (`transparent: false, depthWrite: true`, double unité `ProbeVaginal`/`ProbeAnal` inclinées `-0.12`/`+0.22 rad`, ancrage sur les os `vaginal_canal`/`anal_sphincter`, course réelle `-4,5 cm → +10,5 cm` le long de l'axe, proximité signée `dot(axis)`).
- **Godot Avatar Studio 3D (`:8790`)** :
  - `avatar_morph_controller.gd` : `stomach_full` testé avant `stomach`, morphs d'orifices/dilatation classés dans `anatomy`.
  - `avatar_physiology_controller.gd` : `vaginal_dilate`, `anal_dilate`, `canal_depth`, `rhythm_bpm`, `rhythm_target`, `phallus_angle`, `compute_orifice_contact(...)`, non-écrasement des curseurs manuels (`studio_main.gd` passe `_morph_ctrl` à `step_all`).
  - `anatomy_cas_panel.gd` : libellés français complets `Anat_*` et contrôles orifices/rythme.
  - `launch_studio_windows.cmd` passé en exécutable (`chmod +x`).
- **Validations v6.3** : `node --check` OK · `ruff check` OK · `pytest test_mpfb_anatomy_profiles.py` **`14/14 PASS`** · `test_functional_anatomy_and_physiology.gd` **PASS** (`FemAnat dig=7 anat=9 manual_kept=0.77 contact=0.90`, `MascAnat dig=7 anat=10 manual_kept=0.77 contact=0.61`) · `:8090` live.
