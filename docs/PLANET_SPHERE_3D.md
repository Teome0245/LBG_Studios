# Sphères Géantes 3D Multi-Planètes (Option B) — `prime-client`

**Statut** : **PROD LIVE** sur `packages/prime-client` (patch `.246:8080`, `version=2026-12-26T08:31:13Z`, `360` fichiers).  
**Code principal** : [`packages/prime-client/scripts/planet_sphere/`](../packages/prime-client/scripts/planet_sphere/)  
**Bac à sable initial** : [`packages/godot-sandbox/scrapaltai_giant_sphere/`](../packages/godot-sandbox/scrapaltai_giant_sphere/) (lancement rapide Win `.10` : `LANCER_WIN10.cmd`).

---

## 1. Architecture technique

L'exploration planétaire sépare strictement **l'autorité serveur** (`prime-hub` `.246:8787`, coordonnées de surface `(x, z)` et navmesh local `NavigationServer3D` plat en repère tangent) du **rendu sphérique client** Godot 4.6 (`gl_compatibility` + `Jolt Physics`).

| Module | Rôle |
|---|---|
| `planet_catalog.gd` | Catalogue canon des 5 planètes du lore ([`docs/lore/planets/`](lore/planets/scrapaltai.md)), dimensions, gravité, biomes, sites, soleils, lunes, géante gazeuse et anneau orbital. |
| `planet_math.gd` | Constantes sphériques, projection 360° `(x, z) ↔ UV ↔ unit_dir`, cube sphérifié, `basis_from_up` main droite (`det == +1`). |
| `sphere_origin64.gd` | **Floating Origin 64-bit** (`origin_x/y/z`, recentrage à `500 m`) — soustraction en `float` double précision avant cast `Vector3` pour éliminer le jitter `float32` au-delà de 20 km. |
| `planet_terrain_sampler.gd` | Relief et couleurs déterministes 3D (`FastNoiseLite` sur `unit_dir`, zéro couture polaire), océans plats (`Arvandor`, `Terre-One`), plateaux aplanis autour des colonies (`320 m → 650 m`). |
| `cube_sphere_terrain.gd` | **Cube-Sphere Quadtree CDLOD** 6 faces (`MAX_DEPTH=9`, `PATCH_RES=12`, `SPLIT_FACTOR=1.15`, `MERGE_FACTOR=1.55`), **2 surfaces** : terrain avec `normal_texture` triplanaire (surface 0) + jupes descendantes `CULL_DISABLED` ≥ 12 m anti-fissures (surface 1). Colliders Jolt générés dynamiquement `< 150 m` (`depth >= 8`). |
| `celestial_sky_system.gd` | Soleils (simples/binaires, halos additifs, lumières optionnelles), lunes éclairées (phases solaires, cratères bruit, orbite lente), géante gazeuse à anneaux (`Tana-Prime`), anneau de chantiers orbitaux (`Terre-One`), 4 planètes sœurs lointaines et champ d'étoiles. Réutilisé dans `WorldGround3D` (`local_sky_only=true`, `spawn_lights=false`, `sky_dist=900 m`). |
| `spherical_player.gd` | `CharacterBody3D` à gravité sphérique radiale (`Mode.WALK` / `Mode.FLIGHT` continu sol ↔ orbite). |
| `planet_sphere_explorer_3d.gd` | Vue `SubViewport` isolée (`own_world_3d=true`, `UPDATE_DISABLED` quand fermé → zéro coût CPU/GPU en jeu normal), HUD des 5 mondes, paliers d'altitude (`Sol 2m`, `400m`, `5km`, `Orbite 35km`) et téléportation vers les sites. |

---

## 2. Les 5 planètes du lore & systèmes célestes

| Planète | Biome | `C` (km) | `R` (km) | `D` (km) | Gravité | Sites | Astres |
|---|---|---:|---:|---:|---:|---:|---|
| **Scrapaltaï** | `desert_scrap` (`scrapaltai_planet.jpg`) | `128` | `20,37` | `40,74` | `18,0` | `13` | Soleil binaire **`Tatoo I` + `Tatoo II`** · 2 lunes (`Séléné-Ferraille`, `Aube-Cendre`) |
| **Arvandor** | `emerald_ocean` (océan plat) | `128` | `20,37` | `40,74` | `18,0` | `4` | `Sol-Arvandor` · lune `Nacre` |
| **Khar'Zuun** | `titan_canopy` | `80` | `12,73` | `25,46` | `15,2` | `4` | `Étoile-Sylve` · lune `Vespera` · **géante gazeuse à anneaux `Tana-Prime`** |
| **Mor-Valoth** | `crimson_badlands` | `112` | `17,83` | `35,65` | `19,2` | `4` | `Naine-Écarlate` · 2 lunes (`Cendre I`, `Cendre II`) |
| **Terre-One** | `temperate_naval` (océan plat) | `144` | `22,92` | `45,84` | `18,0` | `4` | `Helios-One` · lune `Forge-Luna` · **anneau de chantiers orbitaux** |

---

## 3. Intégration `prime-client` (Vue 3D Unifiée) & contrôles

Tout est recentré dans **une seule vue 3D unifiée** (`WorldGround3D`, **`[F10]`**) afin de conserver l'avatar VRM `Compagnon.vrm`, Lost Heaven 3D, les PNJ VRM et le HUD MMO sans mélange de vues :
- **`[F10]`** (`world_ground_3d.gd`) : vue 3D unifiée avec vraie **sphère géante CDLOD** ancrée tangentiellement sous Lost Heaven (remplace l'ancien plan plat blanc surexposé, `tonemap_exposure = 0.78`), pixels d'icônes UI filtrés sur `scrapaltai_planet.jpg` (vrai désert ocre/terracotta, zéro tache verte), **2 soleils binaires et 2 lunes** visibles dans le ciel.
- **`[F11]`** ou bouton **`🪐 Planètes 3D [F11]`** : active `[F10]` si besoin et ouvre le **panneau compact** intégré pour changer parmi les **5 planètes**, activer le **vol orbital** (`Espace` monter, `C` descendre), sauter aux paliers (`Sol / 400m / 5km / Orbite 35km`) ou aux colonies/sites.
- **`[F8]`** : bascule directement le **Vol Orbital 3D unifié** dans `[F10]` (l'ancienne scène isolée `SpaceFlightLayer` n'est plus instanciée au démarrage ; `packages/prime-client/scripts/swg_space_flight_3d.gd` est conservé en réserve pour réutiliser cockpit PVKK, répartiteur Tri-Voie, dogfight et saut hyperspatial directement au-dessus des 5 sphères).
- **Orientation PNJ (VRM 0.x vs VRM 1.0)** : `_vrm_is_vrm1()` inspecte l'entête JSON binaire du `.vrm` (`VRMC_vrm` = VRM 1.0 → `180°`, VRM 0.x → `0°`) pour que **tous** les avatars marchent dans le bon sens.

---

## 4. CI & déploiement prod

```bash
# Selftest isolé multi-planètes (inclus dans --quick et mode complet)
bash tools/ci_godot_headless.sh --quick

# Ou directement :
/home/lbg/.local/bin/godot --headless --path packages/prime-client -s res://tools/planet_sphere_selftest.gd

# Publication patch client prod sur .246:8080
bash packages/prime-client/tools/deploy_prime_client_patch_246.sh
```

**Dernier résultat CI** : `PLANET_SPHERE_SELFTEST_PASS (unified WorldGround3D, planets=5, sc=339/39, desert_ok, vrm_0x_1x_ok)` + suite `--quick` 100 % PASS (`19 s`).

---

## 5. Bac à sable isolé (historique)

```bash
# Linux (.143)
/home/lbg/.local/bin/godot --path packages/godot-sandbox/scrapaltai_giant_sphere

# Windows (.10 via Samba)
A:\LBG_Studios\packages\godot-sandbox\scrapaltai_giant_sphere\LANCER_WIN10.cmd
```
