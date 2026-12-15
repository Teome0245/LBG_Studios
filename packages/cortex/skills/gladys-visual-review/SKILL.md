---
name: gladys-visual-review
description: Boucle d'auto-critique visuelle pour Blender (.glb) et Godot (Avatar Studio 3D) via captures normalisées et l'outil vision inspect_image.
inputs:
  render_path: (string) Chemin de la capture ou planche de contrôle PNG à évaluer
  ref_path: (string) Chemin optionnel de l'image/maquette de référence (ComfyUI ou concept)
  glb_path: (string) Chemin du fichier .glb à contrôler sous Blender headless
commands:
  blender_check: python3 tools/studio_content_engine/blender_visual_check.py --glb <glb> --out-dir <dir> --dry-run
  godot_vue: godot --headless --path packages/avatar-studio-godot --vue <preset> --snapshot <png>
---

# Skill Gladys : Boucle d'Auto-Critique Visuelle (Blender & Godot)

## Rôle et Contexte
Inspiré du protocole OpenSource Lab (Ép. 12), ce skill interdit à Gladys de livrer un asset 3D ou une scène Godot « à l'aveugle ». L'agent ne bricole pas les caméras : il utilise un harnais de rendu fixe puis inspecte réellement l'image produite via `inspect_image`.

## Procédure d'Exécution en 4 Étapes
1. **Cadrage atomique (1 pièce par session)** :
   - Définir les cotes exactes, les noms d'objets attendus, le budget triangles et (si disponible) l'image maquette de référence (`ref_path`).
2. **Rendu par harnais immuable** :
   - **Blender (`.glb`)** : exécuter sur `.143` :
     `blender --background -P tools/studio_content_engine/blender_visual_check.py -- --glb <ASSET.glb> --out-dir <OUT_DIR> --ref <REF.png>`
     (produit les vues `avant`, `profil`, `face`, `arriere`, la planche `*-contact.png`, `*-compare-*.png` et `visual_report.json`).
   - **Godot (`avatar-studio-godot`)** : utiliser le preset caméra fixe sans HUD :
     `godot --headless --path packages/avatar-studio-godot --vue <preset> --snapshot <OUT.png>`
     (ou `control_avatar_studio_3d(action="capture_snapshot")`).
3. **Inspection visuelle (`inspect_image`) — Minimum 3 passes si défauts** :
   - Appeler `inspect_image(path="<contact_ou_compare.png>", ref_path="<REF.png>")`.
   - Lister explicitement les **3 défauts majeurs** (pièce qui flotte, proportions fausses, normales inversées, zone vide, éclairage trop sombre, cadrage coupé).
   - Corriger le script de construction ou la scène, régénérer et ré-inspecter jusqu'à disparition des défauts majeurs.
4. **Journalisation & Preuve** :
   - Vérifier `visual_report.json` (dimensions, nombre de triangles, `unapplied_scales == []`) avant de valider le livrable.

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `python3 tools/studio_content_engine/blender_visual_check.py --glb test.glb --out-dir /tmp/bvc_dry --dry-run`
- Critères de fin observables : JSON `"ok": true` en dry-run ; en rendu réel, `visual_report.json` présent avec `unapplied_scales == []`, PNG non vides et appel effectif à `inspect_image` confirmant l'absence de défauts bloquants.
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` ou `blender_visual_check.py` (jamais le prompt système global).
