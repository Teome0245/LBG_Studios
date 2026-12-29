# Outillage Veille Fin 2026 — Sculta 3D · Archify · Fiabilité Gladys · Cascade-3

**Date** : 2026-12-29  
**Statut** : livré & LIVE (CT `.100` `1.0.0+54b2af7` · `.10:8085` `cascade3` · worker `.143:8095`)  
**Liens** : [`REGISTRE.md`](REGISTRE.md) · [`local_llm_route_matrix.md`](../packages/cortex/docs/local_llm_route_matrix.md) · [`bench_local_llm_2026-12-27.md`](suivi/bench_local_llm_2026-12-27.md)

---

## 1. Props 3D Godot sans GPU — Sculta (`sculta-3d` WASM)

Génération locale 0 € de props hard-surface (`.glb`) avec CSG booléen *manifold* strict, rendu quad PNG sans GPU et validation Godot 4.6.3 headless (`GLTFDocument` + `ImporterMeshInstance3D`).

- **CLI** : [`tools/sculta_prop_forge.py`](../tools/sculta_prop_forge.py)
  - `python3 tools/sculta_prop_forge.py list-presets`
  - `python3 tools/sculta_prop_forge.py build --preset colony_beacon --validate-godot`
  - `python3 tools/sculta_prop_forge.py inspect --file <prop.glb>`
- **Presets validés** : `colony_beacon` (`48 Ko`, 12 meshes), `sci_fi_crate` (`43 Ko`, 9 meshes), `terminal_pedestal` (`38 Ko`, 9 meshes). Sortie : `tools/studio_content_engine/output/sculta_props/`.
- **Skill** : [`.agents/skills/lbg-sculta-3d/SKILL.md`](../.agents/skills/lbg-sculta-3d/SKILL.md) (inclut config `sculta-mcp` optionnelle pour sessions interactives uniquement).
- **Outil Gladys** : `forge_3d_prop_sculta` (groupe dédié `sculta_3d`, validation HITL uniquement si `install_prime_client=true`).

## 2. Cartographie interactive du monorepo — Archify

Génération déterministe (AST Python + GDScript `class_name`/`extends`/`preload`/`load`/refs + détection de cycles Tarjan) de cartes HTML autonomes hors-ligne (zéro CDN).

- **Générateur** : [`tools/generate_archify_maps.py`](../tools/generate_archify_maps.py) (`--include-tests` optionnel).
- **Sorties** :
  - [`docs/architecture/cortex_dependencies.html`](architecture/cortex_dependencies.html) — `475` modules, `543` arêtes, `113 787` LOC, **`5` cycles** détectés (`orchestrator/team`, `server_overlay`, `introspection`).
  - [`docs/architecture/prime_hub_dependencies.html`](architecture/prime_hub_dependencies.html) — `64` modules, `115` arêtes, `20 271` LOC, **`0` cycle**.
  - [`docs/architecture/monorepo_dependency_summary.json`](architecture/monorepo_dependency_summary.json) — résumé métriques machine.

## 3. Fiabilité agents Gladys O1 (Niveaux 3–5 Vibeworker)

- **Niveau 3 — Escalade bornée** : règle 11 ajoutée au prompt système de `gladys_agent_loop.py` (ne rien inventer ni décider seul hors skills / mutations dures).
- **Niveau 4 — Relecture croisée (`cross_review_output`)** : [`gladys_cross_review.py`](../packages/cortex/compagnon_ui/server_overlay/gladys_cross_review.py)
  - Passe 1 déterministe 0 € (secrets, SQL/shell destructifs, mutations dures métier, chemins legacy, fichiers critiques).
  - Passe 2 par un 2ᵉ modèle local **distinct** du producteur (`.10:8085`/`.10:8080`, `.110:8085`, `.111:11434`), avec dégradation propre si indisponible.
- **Niveau 5 — Liste de suivi anti-doublons (`action_ledger`)** : [`gladys_action_ledger.py`](../packages/cortex/compagnon_ui/server_overlay/gladys_action_ledger.py)
  - Stockage JSON atomique hors Git (`~/.config/lbg/gladys_action_ledger.json`, `fcntl.flock` + `.tmp` + `os.replace`).
  - Actions : `status`, `list`, `claim` (anti-doublon / `cooldown_s` / reprise `in_progress` obsolète), `complete`, `fail`, `skip`, `reset` (**HITL obligatoire**).
- **Packaging CT `.100`** : les 2 modules sont déclarés dans `overlay.map` (`58` fichiers, `51` outils Gladys).

## 4. LLM local `.10` / `.110` — `Cascade-3` · `Agent-Venus` · `QEngine`

- **Radar HuggingFace** : [`tools/veille_hf_radar_2026.py`](../tools/veille_hf_radar_2026.py) (`13` dépôts dans [`docs/suivi/veille_modeles_fin2026.md`](suivi/veille_modeles_fin2026.md)).
- **Benchmarks** :
  - Runner `.143` : [`tools/bench_local_llm_2026.py`](../tools/bench_local_llm_2026.py) (contrôle `/slots` anti-contention, 4 prompts, `--merge-win10-json`).
  - Kit Windows `.10` ASCII pur : [`BENCH_CANDIDATES_WIN10.cmd`](../tools/llama_win10/BENCH_CANDIDATES_WIN10.cmd) / [`bench_candidates_win10.ps1`](../tools/llama_win10/bench_candidates_win10.ps1) (`curl.exe -L -C -`, garde-fou `Get-PSDrive`, `-lm none -fit off`, suivi RAM, logs `stdout`/`stderr`, détection crash immédiate).
- **Résultats mesurés** ([`bench_local_llm_2026-12-27.md`](suivi/bench_local_llm_2026-12-27.md)) :
  - **`Cascade-3-30B-A3B-Q4_0` (`.10:8086`)** : **`53,28 tok/s`** moy. (`code 55,78`, `discussion 55,64`, `JSON 48,44` OK, `prompt 74,09`, RAM `15,71 Go`, **`+35,7 %`** vs Qwen4 MTP `39,25 tok/s`).
  - `Qwen3-Coder-30B` (`.110:8085`, CPU H24) : **`3,72 tok/s`** moy.
- **Profil par défaut `.10:8085` (Option 3 : 0 Go VRAM au boot conservée)** :
  - Kit 1-clic sans retéléchargement : [`APPLY_CASCADE3_WIN10.cmd`](../tools/llama_win10/APPLY_CASCADE3_WIN10.cmd) / [`APPLY_CASCADE3_WIN10.ps1`](../tools/llama_win10/APPLY_CASCADE3_WIN10.ps1).
  - Bascule API : `POST http://192.168.0.10:5005/llama/switch {"profile":"cascade3"}` (`wait_s` défaut `240 s`, max `360 s`, `qwen4` conservé en secours explicite).
  - **Spécificité tool-calling Nemotron-H** : `enable_thinking: true` est requis sur `cascade-3`/`nemotron` pour émettre `<tool_call>` (géré par `_should_enable_turbo_thinking()` dans `gladys_agent_loop.py`, désactivable via `LBG_GLADYS_CASCADE3_THINKING=0`).
  - **Smoke E2E LIVE validé** : CT `.100` → `.10:8085` (`cascade-3-30b-a3b`) → worker `.143:8095` en **`9,53 s`** (`forge_3d_prop_sculta` + `action_ledger`).
