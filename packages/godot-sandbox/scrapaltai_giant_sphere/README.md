# `scrapaltai_giant_sphere` — Prototype Sphère Géante 3D (Option B)

Bac à sable Godot 4.6 **strictement isolé** (zéro modification sur `packages/prime-client`, `packages/prime-hub`, `scrapaltai_sphere_3d` ou `scrapaltai_world_64km`).

## Dimensions
- **Circonférence** : `128 km` (`128 000 m`)
- **Rayon** : `R = 20 371,83 m` (`128 000 / TAU`)
- **Diamètre** : `D = 40 743,67 m`
- **Projection 360°** : `scrapaltai_planet.jpg` + `13` colonies de `scrapaltai_planet_map.json` étirées sur 360° (longitude × latitude).

## Architecture
- `scripts/planet_math.gd` : constantes sphériques, projection 360° `world (x, z) ↔ UV ↔ unit_dir`, cube sphérifié, `basis_from_up` main droite (`det = +1`).
- `scripts/sphere_origin64.gd` : Floating Origin 64-bit (`origin_x/y/z`) anti-jitter à `R = 20,37 km`.
- `scripts/planet_terrain_sampler.gd` : relief déterministe multi-échelle (image + `FastNoiseLite` 3D sur `unit_dir`, zéro couture) + aplatissement autour des 13 colonies.
- `scripts/cube_sphere_terrain.gd` : 6 faces Cube-Sphere Quadtree CDLOD, ancrage 64-bit par patch, jupes anti-fissures, colliders Jolt dynamiques proches (< 150 m).
- `scripts/spherical_player.gd` : `CharacterBody3D` gravité sphérique (`Mode.WALK` / `Mode.FLIGHT` continu sol ↔ orbite).
- `scripts/main.gd` : atmosphère/ciel progressifs, étoiles, 13 colonies tangentes locales, sonde optionnelle `.246:8787`, HUD de téléportation.

## Lancement & Tests

```bash
# Fenêtre 3D
/home/lbg/.local/bin/godot --path packages/godot-sandbox/scrapaltai_giant_sphere

# Capture écran
/home/lbg/.local/bin/godot --path packages/godot-sandbox/scrapaltai_giant_sphere -- --capture=/tmp/scrapaltai_giant.png

# Selftest headless
/home/lbg/.local/bin/godot --headless --path packages/godot-sandbox/scrapaltai_giant_sphere --script res://tests/test_giant_sphere.gd --quit
```

## Contrôles
- **Déplacement** : `ZQSD` / `WASD` / flèches
- **Sprint** : `Shift` (`28 m/s`) · **Speeder** : `Ctrl` (`180 m/s`)
- **Saut / Monter (vol)** : `Espace` · **Descendre (vol)** : `C`
- **Marche ↔ Vol orbital** : `F`
- **Caméra** : clic gauche ou droit + glisser · **Molette** : zoom
- **HUD** : téléportation directe sur les 13 colonies + paliers d'altitude (`Sol 2m`, `Survol 400m`, `Haute Alt 5km`, `Orbite 35km`).
