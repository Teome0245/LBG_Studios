---
name: gladys-mmo-npc-voice
description: Générateur vocal et sound design 0€ pour les PNJ du MMO Prime (Godot 4.6) et l'incarnation Lia. Produit des fichiers OGG Vorbis légers (~40 Ko) et manifests JSON directement exploitables par le moteur Godot.
inputs:
  id: (str) Identifiant unique du dialogue
  archetype: (str) Archétype vocal (lia, tavernier, merchant, quest_giver, droid_security, apprentice)
  text: (str) Réplique textuelle à doubler
commands:
  run: tools/gladys_npc_voice_baker.py
---

# Skill Gladys : Doublage Vocal PNJ MMO & Lia (0€ Cloud)

## Rôle et Contexte
Ce skill permet à Gladys de sonoriser l'univers du MMO (*Scrapaltai* / *Lost Heaven*) et de donner une voix haute fidélité à son incarnation **Lia** sans dépendre d'abonnements cloud tiers.
Les répliques sont synthétisées via `edge-tts` (haute fidélité neurale), filtrées par DSP (`ffmpeg` pour les effets radio/droïde ou reverb) et exportées en `.ogg` optimisé pour Godot 4.6.

## Archétypes Disponibles
- **lia** : Voix officielle du compagnon (Vivienne Neural), vivante et naturelle.
- **tavernier** : Voix grave, posée et chaleureuse pour les aubergistes et forgerons.
- **merchant** : Voix dynamique et commerçante pour les marchands ambulants.
- **quest_giver** : Élocution claire et mystérieuse pour les donneurs de quêtes.
- **droid_security** : Voix métallique avec filtre radio DSP passe-bande.
- **apprentice** : Voix vive et curieuse pour les apprentis et éclaireurs.

## Utilisation CLI
```bash
# Génération d'une réplique PNJ
python3 tools/gladys_npc_voice_baker.py bake \
  --id "pnj_forgeron_01" \
  --archetype "tavernier" \
  --text "Mon marteau ne s'arrête jamais, même quand le vent de sable souffle."
```
Les fichiers générés sont automatiquement déposés dans `packages/prime-client/assets/audio/voices/` avec leur manifest `.json` de sous-titres et durée.

## Preuve & Critères de Validation (DoD)
- Commande de vérification exécutable : `python3 tools/gladys_npc_voice_baker.py --help` (puis `ffprobe` / vérification taille `.ogg` + `.json` générés lors d'un `bake`).
- Critères de fin observables : fichier `.ogg` non vide (> 1 Ko, codec Vorbis valide via `ffprobe`) et manifest `.json` correspondant présent.
- Règle d'amélioration continue : en cas d'échec ou de dérive, corriger ce `SKILL.md` ou `tools/gladys_npc_voice_baker.py` (jamais le prompt système global).
