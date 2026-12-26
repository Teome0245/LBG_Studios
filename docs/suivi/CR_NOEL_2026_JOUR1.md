# CR Campagne Autonome Noël 2026 — Jour 1 (25 décembre)

- **Exécution code (.110)** : `2026-12-24T14:00:34+01:00` → `2026-12-24T16:01:06+01:00`
- **Code retour queue** : `0` · **Radar HF** : `2`
- **Journal** : `/home/lbg/projects/LBG_Studios/logs/noel_2026/day1_code_20261224_140034.log`

## Statut des lots (Jour 1)
- **noel26_lot1_proxmox_snapshot** : `failed` (verify_ok=False, exit=124)
- **noel26_lot2_bench_qwen4_mtp** : `failed` (verify_ok=False, exit=124)
- **noel26_lot3_veille_et_mujoco** : `failed` (verify_ok=False, exit=124)

## État Git (`git status --short`)
```
 M docs/SESSION_EN_COURS.md
 M docs/SUJETS_OUVERTS.md
 M docs/claude_queue_noel_day1.json
 M packages/avatar-studio-godot/scripts/avatar_morph_controller.gd
 M packages/avatar-studio-godot/scripts/spring_bone_solver.gd
 M packages/avatar-studio-godot/scripts/vrm_runtime_loader.gd
 M packages/avatar-studio-godot/tests/test_lot3_cas_v2.gd
 M packages/prime-hub/data/world_suggestions.jsonl
 M tools/gladys_cinematic_pipeline.py
 M tools/studio_content_engine/avatar_studio_manager.py
 M tools/studio_content_engine/blender_vrm_factory.py
 M tools/studio_content_engine/blender_vrm_worker.py
 M tools/studio_content_engine/longform_backlog.json
 M tools/studio_content_engine/topics_backlog.json
 M tools/tests/test_studio_video_pipelines.py
?? docs/SPEC_MORPHOLOGIE_ANATOMIQUE_VRM.md
?? tools/bench_wan22_14b_vs_5b.py
?? tools/comfyui_win10/INSTALL_WAN22_14B_GGUF.cmd
?? tools/comfyui_win10/install_wan22_14b_gguf.ps1
?? tools/llama_win10/bench_qwen4_mtp_win10.ps1
?? tools/studio_content_engine/tests/test_mpfb_anatomy_profiles.py
```

## Suites automatiques
- Bench GPU `.10` (08:30) : section ajoutée ci-dessous par `run_noel_day1_gpu_2026.sh`.
- **Aucun déploiement prod** effectué (`.100`, `.246`, Strata `.10:8080` intacts).

## Bench GPU Qwen 4 MTP (.10 — 08:30)
- **Fenêtre** : `2026-12-24T20:30:34+01:00` → `2026-12-24T20:34:36+01:00`
- **Résultat** : Runner exécuté (rc=0), rapport : `docs/suivi/bench_qwen4_mtp_2026-12-25.md`.
- **Journal** : `/home/lbg/projects/LBG_Studios/logs/noel_2026/day1_gpu_20261224_203034.log`
