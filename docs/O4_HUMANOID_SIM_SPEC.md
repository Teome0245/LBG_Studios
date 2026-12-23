# O4 — Spécification Humanoïde Simulé (`LBG-H1` / Top-Down Sim-to-Real)

**Mis à jour** : 2026-12-23  
**Statut** : Lots 1, 2, 3 et 4 livrés & validés (`packages/o4-humanoid-sim/` + pont Gladys prêt à déployer) — **0 € matériel engagé**  
**Ticket lié** : [`SUJETS_OUVERTS.md`](SUJETS_OUVERTS.md) → `O4-INCARNATION-PHYSIQUE`  
**Référence matériel réserve** : [`O4_MATERIEL_MINIBOT_ESP32.md`](O4_MATERIEL_MINIBOT_ESP32.md)

## 1. Philosophie : Top-Down Sim-to-Real

Avant d'acheter la moindre pièce physique, on simule **le modèle le plus ambitieux (`full_c`)** dans **MuJoCo 4.2.0** afin de :
1. Mesurer les **vrais couples (N·m)** crête et RMS articulation par articulation.
2. Valider la stabilité posturale, les amplitudes de mouvement et le contrat logiciel (`HAL` + HTTP bridge).
3. Arbitrer objectivement **où « trancher » dans le coût matériel** (`full_c` → `mini_b` → `torso_a`) sans jamais réécrire le contrôleur ni le futur pont Gladys.

## 2. Architecture `packages/o4-humanoid-sim/`

Package isolé (venv Python 3.11 dédié `packages/o4-humanoid-sim/.venv`, aucune modification sur `packages/cortex/`, `packages/prime-client/` ou `packages/prime-hub/`).

| Module | Rôle |
| :--- | :--- |
| `src/o4_sim/profiles.py` | 3 profils paramétriques (`full_c` 23 DoF, `mini_b` 19 DoF, `torso_a` 11 DoF), masses, classes d'actionneurs et `estimate_bom_comparison()` |
| `src/o4_sim/mjcf_builder.py` | Générateur MJCF XML paramétrique (bassin calculé exactement, friction pieds `1.2`, capteurs IMU/touch, 4 caméras dont `head_cam`, jalon de calibration cyan) |
| `src/o4_sim/controller.py` | Contrôleur PD articulaire saturé, transitions `smoothstep` continues (sans saut à la sortie des gestes), stabilisation posturale active IMU (`ankle_pitch/roll`, `hip_pitch/roll`), poses (`stand`, `ready_arms`, `squat`) et gestes (`wave_right`, `look_around`) |
| `src/o4_sim/hal.py` | Couche d'abstraction `SimHumanoidHAL` (interface identique au futur hardware) + `TorqueProfiler` + détection de chute |
| `src/o4_sim/renderer.py` | Rendu offscreen `EGL` (fallback `OSMesa`) + planche contact 2×2 (`showcase_sheet.png`) |
| `src/o4_sim/demo_runner.py` | Scénario complet 8 s (`stand` → `wave_right` → `squat` → `stand`), export MJCF, PNG 2×2 et rapports `torque_bom_report.{json,md}` |
| `src/o4_sim/bridge_server.py` | Serveur HTTP stdlib (`127.0.0.1:8099` par défaut) : `/health`, `/state`, `/report`, `/pose`, `/gesture`, `/look_at` |

## 3. Résultats mesurés — Premier run `full_c` (`LBG-H1`)

Scénario : `stand` (2,0 s) → `wave_right` (2,5 s) → `squat` (2,0 s) → `stand` (1,5 s), total `8,0 s` simulées (`timestep = 2 ms`, intégrateur `implicitfast`).

- **Masse totale simulée** : `34,53 kg` (cible `34,0 kg`)
- **Chute détectée** : **NON** (`ever_fallen = False`)
- **Hauteur bassin min / nominale** : `0,6363 m` / `0,732 m`
- **Inclinaison max (roll/pitch)** : `0,0128 rad` (~`0,73°`)
- **Utilisation couple max** : `26,1 %` (**0 pas saturé** sur les 23 articulations)

### Couples clés mesurés (N·m)

| Articulation | Actionneur cible | Crête (N·m) | RMS (N·m) | Limite (N·m) | Util. (%) |
| :--- | :--- | ---: | ---: | ---: | ---: |
| `right_ankle_pitch` | QDD-45 Ankle | 11,74 | 4,48 | 45,0 | 26,1 % |
| `left_ankle_pitch` | QDD-45 Ankle | 11,56 | 4,38 | 45,0 | 25,7 % |
| `left_knee_pitch` | AK80-64 / QDD-120 | 20,87 | 9,37 | 120,0 | 17,4 % |
| `right_shoulder_pitch` | AK10-9 / QDD-36 | 5,95 | 1,88 | 36,0 | 16,5 % |
| `right_shoulder_roll` | AK10-9 / QDD-36 | 5,61 | 1,39 | 36,0 | 15,6 % |
| `waist_yaw` | AK60-6 / QDD-60 | 7,05 | 1,27 | 60,0 | 11,8 % |
| `right_elbow_pitch` | QDD-24 Arm | 2,79 | 1,03 | 24,0 | 11,6 % |
| `left_hip_pitch` | AK80-64 / QDD-120 | 5,25 | 1,58 | 120,0 | 4,4 % |

> En statique/squat, les marges sont très confortables ; pour la marche dynamique et la récupération de poussée (Lot 2), conserver ≥ 2,5× à 4× de marge sur hanches/genoux/chevilles.

## 4. Comparatif BOM (où trancher avant achat)

| Profil | DoF | Taille | Masse | Base | Total estimé | Économie vs `full_c` |
| :--- | ---: | ---: | ---: | :--- | ---: | ---: |
| `full_c` (LBG-H1) | 23 | 1,35 m | 34,0 kg | Bipède libre | **7 860 €** | — |
| `mini_b` (Tranché #1) | 19 | 0,58 m | 3,8 kg | Bipède libre | **1 157 €** | −6 703 € (**−85,3 %**) |
| `torso_a` (Tranché #2) | 11 | 0,48 m | 2,2 kg | Socle fixe | **427 €** | −7 433 € (**−94,6 %**) |

## 5. Vérification

```bash
# Tests (9/9 PASS)
PYTHONPATH=packages/o4-humanoid-sim/src \
  packages/o4-humanoid-sim/.venv/bin/pytest packages/o4-humanoid-sim/tests -v

# Démo + rendus EGL + rapport BOM
MUJOCO_GL=egl PYTHONPATH=packages/o4-humanoid-sim/src \
  packages/o4-humanoid-sim/.venv/bin/python -m o4_sim.demo_runner \
  --profile full_c --out packages/o4-humanoid-sim/artifacts
```

## 6. Lot 2 — Marche Dynamique RL (`full_c_walk_policy.npz`)

- **Nouveaux modules** : `src/o4_sim/locomotion.py` (CPG bipède 2 phases + résiduel linéaire pure NumPy), `src/o4_sim/rl_env.py` (`HumanoidWalkEnv` 50 Hz), `src/o4_sim/train_walk_rl.py` (ARS multi-cœur `.143` + `ppo-torch` GPU `.10`), `scripts/train_rl_win10.ps1`.
- **Entraînement ARS `.143` (8 cœurs, `70,05 s`)** : `it=00` `fallen=True` → `it=20` **`dist=2,067 m`, `speed=0,331 m/s`, `fallen=False`**.
- **Validation démo `walk` (8,5 s : `1,0 s stand` → `6,0 s walk` → `1,5 s stop`)** :
  - **`dist_x = 2,0914 m`**, **`avg_vx = 0,246 m/s`**, **`alt_steps = 6`**, **`ever_fallen = False`**, **`max_tilt = 0,0847 rad` (~`4,9°`)**, **`max_util = 85,4 %`**, **0 saturation**.
  - Planche de suivi caméra : `packages/o4-humanoid-sim/artifacts/walk_sheet.png`.
- **Enseignement Sim-to-Real majeur** (Statique Lot 1 vs Marche Lot 2) :
  - `knee_pitch` : `20,87` → **`102,45 N·m`** (×4,9, **`SF = 1,17×`** critique)
  - `hip_pitch` : `5,25` → **`73,67 N·m`** (×14,0, **`SF = 1,63×`** critique)
  - `ankle_pitch` : `11,74` → **`32,45 N·m`** (×2,8, **`SF = 1,39×`** critique)
  - `ankle_roll` : `1,53` → **`22,73 N·m`** (×14,9, **`SF = 1,54×`** critique)
  - `11 / 23` articulations ont **`SF ≥ 4,0×`** (bras, `hip_yaw`, `waist_yaw`, cou) → candidats directs pour baisser le budget.

## 7. Lot 3 — Pont Gladys (`.100:5174` / `.143`) ↔ Bridge O4 (`:8099`)

- **`bridge_server.py`** : routes ajoutées `POST /walk`, `POST /stop`, `GET /snapshot.png`, + émetteur webhook 0-LLM best-effort (`--webhook` → `/api/webhooks/o4_humanoid` sur `fall_detected` / `torque_saturation`).
- **`packages/cortex/compagnon_ui/server_overlay/`** :
  - `webhook_spool.py` : classification déterministe 0-LLM `o4_humanoid` (`fall_detected` → `critical`/`wake_gladys`, `torque_saturation` → `warning`/`notify_slack`, `walk_done`/`pose_applied`/`training_done` → `info`/`log_only`).
  - `gladys_dev_tools.py` : outil `o4_humanoid_control` (`health`, `status`, `report`, `pose`, `gesture`, `look_at`, `walk`, `stop`) vers `LBG_O4_BRIDGE_URL`.
  - `gladys_agent_loop.py` & `route_turn.py` : groupe `robotics_o4`, regex `_ROBOTICS_O4_RE`, `requires_confirmation = False`.
- **Tests** : `test_o4_humanoid_bridge.py` + non-régression overlay **49/49 PASS** (déploiement live CT `.100` non lancé automatiquement).

## 8. Lot 4 — Arbitrage budgétaire & Exports CAO/BOM

- **Nouveau module** : `src/o4_sim/cad_exporter.py` (export **URDF**, **STL binaires étanches en mm** et **BOM CSV** ligne par ligne pour les 3 profils).
- **Sorties générées** (`packages/o4-humanoid-sim/artifacts/cad/`, gitignoré) :
  - `cad/{full_c,mini_b,torso_a}/<profil>.urdf` + `meshes/*.stl` + `bom_<profil>.csv`
  - `cad/decision_dossier.{md,json}` (matrice complète Statique vs Marche + SF dynamique + 3 options concrètes : `torso_a` ~427 €, `mini_b` ~1 157 €, `full_c` allégé ~5 500–6 500 €).
- **Tests** : `pytest packages/o4-humanoid-sim/tests -v` → **`16/16 PASS`**.
