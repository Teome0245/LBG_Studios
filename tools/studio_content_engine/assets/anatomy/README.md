# Assets Anatomiques Locaux (`tools/studio_content_engine/assets/anatomy/`)

Ce dossier extensible est scanné automatiquement par `blender_vrm_worker.py` (`list_mpfb_assets`, `body_proxy`, `anatomy_attachment`).

## Formats supportés

| Format | Utilisation | Chargement Blender |
|---|---|---|
| `.proxy` (+ `.obj`) | Topologie corps complète de remplacement (`body_proxy`) | `HumanService.add_mhclo_asset(..., asset_type="Proxymeshes")` + copie matériau `Body_00_SKIN` + transfert des 33 shape keys `Body_*` en `studio_hd` |
| `.mhclo` (+ `.obj` / `.mhmat`) | Pièce riggée attachée (`anatomy_attachment`) | `HumanService.add_mhclo_asset(..., asset_type="Clothes")` |
| `.glb` / `.gltf` | Accessoire / pièce custom (`anatomy_attachment`) | Import glTF + parentage sur l'os `pelvis` + matériau `Body_00_SKIN` si manquant |

## Règle de licence stricte
- **Uniquement CC0** (ex. pack officiel MakeHuman installé via `install_mpfb_anatomy_cc0_pack.py`) ou **assets maison LBG Studios**.
- **Aucun asset AGPL** (les anciens proxies MakeHuman IDs `85`, `86`, `98`, `982`, `1026` sont exclus).
