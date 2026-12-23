# O4 — Prototype Humanoïde Simulé (`packages/o4-humanoid-sim`)

Bac à sable isolé pour la démarche **top-down Sim-to-Real** : on simule d'abord le format complet le plus ambitieux (`full_c` : « LBG-H1 », ~1,35 m, ~34 kg, 23 DoF, actionneurs QDD brushless) dans **MuJoCo**, on mesure les couples crête/RMS réels en N·m, puis on compare avec des versions « tranchées » (`mini_b`, `torso_a`) avant tout achat matériel.

## Installation (venv isolé Python 3.11)

```bash
uv venv --python 3.11 packages/o4-humanoid-sim/.venv
uv pip install --python packages/o4-humanoid-sim/.venv/bin/python mujoco numpy pillow pytest
```

## Lancer la démo & générer les rapports

```bash
MUJOCO_GL=egl PYTHONPATH=packages/o4-humanoid-sim/src \
  packages/o4-humanoid-sim/.venv/bin/python -m o4_sim.demo_runner \
  --profile full_c \
  --out packages/o4-humanoid-sim/artifacts
```

Sorties générées dans `packages/o4-humanoid-sim/artifacts/` (ignoré par Git) :
- `showcase_sheet.png` — planche 2×2 (`Stand`, `Wave Right`, `Squat`, `Head Cam`)
- `torque_bom_report.json` — données structurées de stabilité, couples par articulation et BOM comparative
- `torque_bom_report.md` — rapport lisible prêt à comparer

## Serveur Bridge HTTP (HAL abstrait pour futur branchement Gladys)

```bash
PYTHONPATH=packages/o4-humanoid-sim/src \
  packages/o4-humanoid-sim/.venv/bin/python -m o4_sim.bridge_server \
  --profile full_c --host 127.0.0.1 --port 8099
```

Endpoints :
- `GET /health`
- `GET /state`
- `GET /report`
- `POST /pose` (`{"pose": "stand" | "squat" | "ready_arms"}`)
- `POST /gesture` (`{"gesture": "wave_right" | "look_around"}`)
- `POST /look_at` (`{"yaw": 0.2, "pitch": -0.1}`)
- `POST /walk` (`{"vx": 0.35, "yaw_rate": 0.0, "step_s": 1.0}`)
- `POST /stop` (`{"step_s": 0.6}`)
- `GET /snapshot.png` (rendu PNG `studio_iso`)

Option `--webhook` pour émettre vers `.100:5174/api/webhooks/o4_humanoid` en cas de chute ou saturation couple.

## Marche dynamique RL (Lot 2) & Export CAO/BOM (Lot 4)

```bash
# Entraîner la marche bipède (ARS multi-cœur sur .143)
PYTHONPATH=packages/o4-humanoid-sim/src \
  packages/o4-humanoid-sim/.venv/bin/python -m o4_sim.train_walk_rl \
  --profile full_c --algo ars --iterations 20 --pop 16 --horizon-s 6.0

# Démo marche + planche tracking 2x2
MUJOCO_GL=egl PYTHONPATH=packages/o4-humanoid-sim/src \
  packages/o4-humanoid-sim/.venv/bin/python -m o4_sim.demo_runner \
  --profile full_c --scenario walk --out packages/o4-humanoid-sim/artifacts

# Export URDF + STL binaires (mm) + BOM CSV + dossier d'arbitrage
PYTHONPATH=packages/o4-humanoid-sim/src \
  packages/o4-humanoid-sim/.venv/bin/python -m o4_sim.cad_exporter \
  --all-profiles \
  --static-report packages/o4-humanoid-sim/artifacts/torque_bom_report.json \
  --walk-report packages/o4-humanoid-sim/artifacts/walk_torque_report.json \
  --out packages/o4-humanoid-sim/artifacts/cad
```

Entraînement GPU RTX 3060 sur Windows `.10` : `scripts/train_rl_win10.ps1` (`--algo ppo-torch`).

## Tests

```bash
packages/o4-humanoid-sim/.venv/bin/pytest packages/o4-humanoid-sim/tests -v
```
