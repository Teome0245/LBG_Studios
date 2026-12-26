---
name: lbg-cinetic-motion
description: Grammaire motion-design Cinetic v3 pour enrichir `tools/studio_content_engine/remotion_studio/` (Cut for momentum, ResolutionCut, AdvancingMatte, KineticType, palette `ink` paramétrique) avec `claude -p` local 0 €.
---

# lbg-cinetic-motion — Patterns Cinetic v3 dans Remotion Studio

Adaptation locale de `Leonxlnx/cinetic` (MIT) ciblée sur `tools/studio_content_engine/remotion_studio/`.

## Principes directeurs (*Cut for momentum*)

1. **Action dès la frame 0** : les 2 premières secondes (0–60 f @ 30 fps) montrent déjà une transformation nette (pas de fond vide statique).
2. **Lisibilité sans le son** : chaque phrase clé est portée par `KineticType` avec 1–2 mots accentués par la couleur `ink`.
3. **Transitions physiques** :
   - `ResolutionCut` : fondu/échelle + grille de pixels entre deux actes (6–10 frames).
   - `AdvancingMatte` : révélation directionnelle avec liseré lumineux `ink`.
   - `BeatPulseGrid` : grille de fond pulsant doucement sur le `bpm`.
4. **Source éditable** : changer `--ink cyan|amber|coral|emerald` ou un champ JSON re-génère le film sans retoucher la logique d'animation.

## Commandes

```bash
python3 tools/studio_content_engine/remotion_director.py --template cinetic --ink coral --fetch-live --format portrait --dry-run
cd tools/studio_content_engine/remotion_studio && npx tsc --noEmit
npx remotion still src/index.ts CineticShowcasePortrait /home/lbg/projects/LBG_Studios/transfert_temp/cinetic_preview.png --frame=90 --props=cinetic_props.example.json
```
