---
name: gladys-avatar-studio-3d
description: Pilotage complet temps réel de scènes 3D dans packages/avatar-studio-godot/ (:8790 sur .143 ou .10) sans vol de souris : décors, avatars VRM, déplacements, poses, caméras 3D et captures PNG.
inputs:
  action: status | batch | set_stage | load_avatar | set_transform | set_pose | set_expression | set_tints | set_camera_preset | set_camera_orbit | place_camera | select_camera | set_hud | set_playing | capture_snapshot
  params: Paramètres JSON de la commande
commands:
  status: python3 tools/gladys_avatar_studio_control.py status
  scene: python3 tools/gladys_avatar_studio_control.py scene --stage villa_terrace --avatar Lia_NeonEcho.vrm --pose idolPose --cam bust
  snapshot: python3 tools/gladys_avatar_studio_control.py snapshot --stage villa_terrace --avatar Lia_NeonEcho.vrm --out /tmp/lia_villa.png
---

# Skill Gladys : Pilotage Complet de Scènes 3D (`avatar-studio-godot`)

## Rôle
Permet à Gladys (et à Code Mode `gladys.studio_3d(...)`) de mettre en scène des avatars VRM dans nos 8 décors 3D PBR (`cyber_viking`, `tech_stage`, `cyber_concert`, `mmo_bridge`, `villa_terrace`, `lounge_suite`, `library_candle`, `classroom_studio`) en temps réel via HTTP `:8790`, ou via capture ponctuelle headless/Vulkan si aucune fenêtre Studio n'est ouverte.

## Exemples
```bash
# État live du studio (.143 ou .10)
python3 tools/gladys_avatar_studio_control.py status

# Mise en scène complète en 1 batch
python3 tools/gladys_avatar_studio_control.py scene \
  --stage villa_terrace --avatar Lia_NeonEcho.vrm \
  --x 0.8 --z -0.4 --yaw 25 --pose idolPose --exp idol \
  --place-cam "CAM GLADYS" --hud off --snapshot /tmp/villa_lia.png
```
