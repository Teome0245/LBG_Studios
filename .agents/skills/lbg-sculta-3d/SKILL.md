---
name: lbg-sculta-3d
description: Génère des props 3D hard-surface (.glb) sans GPU pour Godot (prime-client) avec Sculta (sculta-3d WASM / sculta-mcp), syntaxe Sculta-Pipe déclarative, booléens CSG manifold stricts et validation Godot headless.
---

# Sculta 3D Prop Forge (`lbg-sculta-3d`)

Alternative ultra-légère à Blender headless pour produire des props hard-surface et prototypes rapides (`.glb`) destinés à `packages/prime-client/assets/models/`.

## Quand utiliser ce skill
- Caisses, bornes, balises, piliers, consoles, barrières, pièces mécaniques ou architecturales.
- Itération rapide par agent (0 GPU, binaire pure-Rust/WASM ~0,8 Mo via `npx -y sculta-3d`).
- **Ne pas utiliser** pour des personnages organiques, VRM, rigging ou animations (rester sur Blender + MPFB2).

## Outil repo recommandé
```bash
# Lister les presets Scrapaltaï / Lost Heaven
python3 tools/sculta_prop_forge.py list-presets

# Générer un prop + preview PNG quad + validation Godot 4.6 headless
python3 tools/sculta_prop_forge.py build --preset colony_beacon --validate-godot

# Générer depuis un script custom (.sculta)
python3 tools/sculta_prop_forge.py build --script mon_prop.sculta --name mon_prop --draw-svg --validate-godot

# Installer un GLB validé dans prime-client (explicite / HITL côté Gladys)
python3 tools/sculta_prop_forge.py build --preset sci_fi_crate --validate-godot --install-prime-client

# Inspecter un GLB existant
python3 tools/sculta_prop_forge.py inspect --file tools/studio_content_engine/output/sculta_props/colony_beacon.glb
```

Sortie par défaut : `tools/studio_content_engine/output/sculta_props/`.

## Syntaxe Sculta-Pipe essentielle (Z-up, mètres)
- Primitives : `box(sx, sy, sz)`, `cyl(r, h, segs=32)`, `cone(r0, r1, h, segs=32)`, `sphere(r)`, `torus(R, r)`, `pipe(ro, ri, h)`, `revolve(...)`, `extrude2d(...)`.
- Opérations en pipe (`|`) : `bevel(top_rim|vertical|all, w, segs=2)`, `shell(t)`, `add(b)`, `cut(b)`, `intersect(b)`, `move(x, y, z)`, `rot(rx, ry, rz)`, `align_z0(z)`, `on(base)`, `mat("name", color=(r,g,b), metallic=..., roughness=..., emissive=...)`.
- Flags obligatoires pour Godot : `--scene --strict --pivot base` (exporte toutes les pièces nommées avec géométrie *manifold* étanche et pivot au sol).
- Consulter la doc intégrée : `npx -y sculta-3d spec --topic patterns` (ou `deform`, `curves`, `uv`, `scene`, `stdlib`).
- **Piège fréquent** : `at=(x,y,z)` est un argument de primitive/CSG (`add`/`cut`), **pas** un opérateur après `|` — utiliser `| move(x, y, z)`.

## Configuration MCP optionnelle (sessions interactives uniquement)
Ne **jamais** l'injecter dans les runs auto `claude -p --bare --strict-mcp-config` sur `.110:8085`.

```json
{
  "mcpServers": {
    "sculta": {
      "command": "npx",
      "args": ["-y", "-p", "sculta-3d", "sculta-mcp", "--root", "/home/lbg/projects/LBG_Studios"]
    }
  }
}
```
Outils exposés : `eval`, `inspect`, `tx`, `export`.
