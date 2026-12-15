---
name: gladys-godot-forge
description: Forge Game-Dev Godot 4.6 pour Gladys (godot-mcp, gltfpack/meshoptimizer, Jolt Physics natif, NavigationServer3D Recast, addons Terrain3D/LimboAI/Effekseer) dans le bac à sable isolé packages/godot-sandbox/.
inputs:
  action: status | list_addons | init_project | enable_jolt | install_addon | optimize_glb | mcp_tools | mcp_call | validate_project
  params: Paramètres JSON de la commande (name, project, addon, input, output, simplify, compress, tool, arguments)
  dry_run: (boolean) Prévisualisation sans téléchargement ni écriture réseau
commands:
  status: python3 tools/gladys_godot_forge.py status
  init: python3 tools/gladys_godot_forge.py init_project --name mon_proto --physics jolt
  addons: python3 tools/gladys_godot_forge.py list_addons
  optimize: python3 tools/gladys_godot_forge.py optimize_glb --input model.glb --simplify 0.5 --compress
  mcp_tools: python3 tools/gladys_godot_forge.py mcp_tools
  validate: python3 tools/gladys_godot_forge.py validate_project --project packages/godot-sandbox/starter_jolt
---

# Skill Gladys : Forge Game-Dev Godot 4.6 (`godot-sandbox`)

## Rôle et Contexte
Donne à Gladys la stack complète de prototypage jeu vidéo Godot 4.6 (issue des 10 dépôts open-source) tout en isolant strictement les prototypes dans `packages/godot-sandbox/` et en interdisant toute écriture sur le runtime O2 prod (`packages/prime-client`, `packages/prime-hub`).

## Les 10 Briques (État sous Godot 4.6.3)

| Brique | Rôle | Statut LBG | Usage Gladys |
| :--- | :--- | :--- | :--- |
| **Godot 4.6.3** | Moteur 2D/3D | Installé (`.143`) | `validate_project` / headless |
| **Coding-Solo/godot-mcp** | Pilotage scènes/nœuds/logs via MCP | Installé localement | `mcp_tools`, `mcp_call` |
| **Jolt Physics** | Physique 3D haute perf | Natif Godot 4.6 | `init_project --physics jolt` / `enable_jolt` |
| **Recast (`NavigationServer3D`)** | Pathfinding & navmesh | Natif Godot 4.6 | Utilisé en GDScript (déjà actif O2) |
| **meshoptimizer (`gltfpack`)** | Optimisation & compression `.glb` | Installé (`v1.3`) | `optimize_glb` |
| **Terrain3D** | Terrains 3D sculptés | Addon `v1.1.0-stable` | `install_addon --addon terrain3d` |
| **LimboAI** | Behavior Trees & HSM IA | Addon `v1.8.1` (épinglé 4.6) | `install_addon --addon limboai` |
| **EffekseerForGodot4** | VFX particules & magie | Addon `1.80.5.1` | `install_addon --addon effekseer` |
| **Material Maker** | Textures PBR procédurales | Optionnel non installé | Hors pack de base |
| **Voxel Tools (`godot_voxel`)** | Voxels destructibles | **Non recommandé** | Exige un moteur C++ recompilé (incompatible Godot 4.6 officiel & Launchpad) |

## Règles d'Isolation O2 Prod
- Créer et modifier les prototypes uniquement sous `packages/godot-sandbox/<slug>/`.
- Ne jamais cibler `packages/prime-client` ni `packages/prime-hub` en écriture (`init_project`, `enable_jolt`, `install_addon`, `mcp_call` d'édition sont bloqués automatiquement).
- Pour LimboAI, toujours conserver `v1.8.1` (`gdextension-4.6`), jamais `v1.9.0` (Godot 4.8).

## Commandes CLI / Intégration Gladys
- Outil Gladys : `godot_game_forge(action="...", params={...})`
- Code Mode : `gladys.godot_forge(action="...", params={...})`
- CLI directe : `python3 tools/gladys_godot_forge.py <sous-commande>`

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable :
  ```bash
  python3 tools/gladys_godot_forge.py status && \
  python3 tools/gladys_godot_forge.py mcp_tools && \
  python3 tools/gladys_godot_forge.py validate_project --project packages/godot-sandbox/starter_jolt
  ```
- Critères de fin observables : `godot.ok == true`, `gltfpack.ok == true`, `godot_mcp.ok == true`, `mcp_tools.count >= 5`, `validate_project.ok == true` et code retour `0`.
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` ou `tools/gladys_godot_forge.py` (jamais le prompt système global).
