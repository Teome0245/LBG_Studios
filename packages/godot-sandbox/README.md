# `packages/godot-sandbox/` — Bac à sable Game-Dev Gladys

Espace dédié aux prototypes et jeux Godot 4.6 créés ou pilotés par **Gladys** (`tools/gladys_godot_forge.py` et outil `godot_game_forge`), isolé du runtime MMO O2 prod (`packages/prime-client`, `packages/prime-hub`).

## Commandes rapides

```bash
# État de la forge (Godot, gltfpack, godot-mcp, projets sandbox)
python3 tools/gladys_godot_forge.py status

# Créer un projet 3D avec Jolt Physics activé
python3 tools/gladys_godot_forge.py init_project --name mon_proto --physics jolt

# Installer un addon compatible Godot 4.6 (terrain3d, limboai, effekseer)
python3 tools/gladys_godot_forge.py install_addon --project packages/godot-sandbox/mon_proto --addon limboai

# Valider sans fenêtre
python3 tools/gladys_godot_forge.py validate_project --project packages/godot-sandbox/mon_proto
```
