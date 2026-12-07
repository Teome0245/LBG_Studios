# Packs de poses JSON externes (`custom_poses/*.json`)

Chaque fichier `.json` placé dans ce dossier (ou dans `user://custom_poses/`) est chargé automatiquement par `CustomPoseLoader` au démarrage du Studio (et à chaud via le bouton **🔄 Recharger Poses JSON** ou `POST /command {"action":"reload_custom_poses"}`).

## Schéma minimal (< 30 lignes)

- `id` : identifiant unique de la pose (utilisable dans `set_pose`, les storyboards et la sidebar).
- `label` : texte du bouton dans la sidebar.
- `root_offset` : `[x, y, z]` en mètres (ex. `[0.0, -0.40, 0.0]` pour une pose basse/assise).
- `use_grounded_legs_ik` : `true` pour verrouiller automatiquement les pieds au sol (IK 2-bones).
- `bones` : dictionnaire `nom_os -> [rx, ry, rz]` en degrés (repère VRM 1.0 ; la symétrie VRM 0.x est gérée automatiquement par `GroundedIKAnimator`).
  - Os disponibles : `hips`, `spine`, `chest`, `upperChest`, `neck`, `head`, `leftShoulder`, `leftUpperArm`, `leftLowerArm`, `leftHand`, `rightShoulder`, `rightUpperArm`, `rightLowerArm`, `rightHand`, `leftUpperLeg`, `leftLowerLeg`, `leftFoot`, `rightUpperLeg`, `rightLowerLeg`, `rightFoot`.
- `oscillation` *(optionnel)* : `{ "freq": 2.5, "bones": { "head": [0, 4, 0] } }` pour animer doucement certains os en boucle.
- Un fichier peut aussi regrouper plusieurs poses via `{ "poses": [ {...}, {...} ] }`.
