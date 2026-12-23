# Handoff Gladys — Campagne Autonome Noël 2026 (25 & 26 décembre)

**Cible d'exécution** : `claude_queue_runner.py` sur `.110:8085` (0 €, contexte neuf 32k `--bare` par lot) + fenêtres GPU/Studio `.10`/`.143`.  
**Mode** : 100 % autonome sans présence humaine (aucun déploiement prod automatique).  
**Workspace canonique** : `/home/lbg/projects/LBG_Studios`  
**Règles strictes** :
- **INTERDIT** de déployer sur CT `.100`, de publier un patch `.246:8080`, de modifier Strata prod `.10:8080`, ou d'éditer `packages/prime-client` / `packages/prime-hub`.
- **INTERDIT** de lire `gladys_dev_tools.py` ou `gladys_agent_loop.py` en entier : utiliser `Grep` + `Read` ciblé (`offset`/`limit <= 80` lignes) aux ancres ci-dessous.
- **Zéro secret** en dur ou dans Git. Tout token passe par variable d'environnement.
- Valider systématiquement avec la `verify_cmd` du lot avant de conclure.

---

## Jour 1 — Vendredi 25 décembre 2026 (`docs/claude_queue_noel_day1.json`)

### Lot 1 — `noel26_lot1_proxmox_snapshot` (Outil Gladys `proxmox_snapshot`)

**Objectif** : ajouter un outil REST Proxmox allowlisté (`list`, `create`, `rollback`, jamais `delete`/`destroy`) utilisable par Gladys avec garde-fou HITL obligatoire sur mutation et dégradation propre si le token API n'est pas configuré.

**Fichiers à créer / modifier** :
1. **Créer `packages/cortex/compagnon_ui/server_overlay/proxmox_snapshot.py`** :
   - Client HTTPS léger (`urllib.request` ou `httpx`, pas de nouvelle dépendance externe) vers `{LBG_PROXMOX_API_URL}/api2/json/nodes/{node}/{kind}/{vmid}/snapshot`.
   - Auth : `Authorization: PVEAPIToken={LBG_PROXMOX_TOKEN_ID}={LBG_PROXMOX_TOKEN_SECRET}`.
   - Env lues dynamiquement à l'appel : `LBG_PROXMOX_API_URL` (défaut vide), `LBG_PROXMOX_TOKEN_ID`, `LBG_PROXMOX_TOKEN_SECRET`, `LBG_PROXMOX_ALLOWED_NODES` (défaut `"lbgr720,nuc"`), `LBG_PROXMOX_VERIFY_SSL` (défaut `"0"` pour certificat LAN auto-signé).
   - Validations strictes :
     * `action` ∈ `{"list", "create", "rollback"}` (sinon `error: "invalid_action"`).
     * `kind` ∈ `{"lxc", "qemu"}` (défaut `"lxc"`).
     * `node` dans l'allowlist `LBG_PROXMOX_ALLOWED_NODES` (sinon `error: "node_not_allowed"`).
     * `vmid` : regex `^\d{2,5}$`.
     * `snapname` (requis pour `create`/`rollback`) : regex `^[a-zA-Z0-9_-]{2,40}$`.
     * Si env manquante (`url`, `token_id` ou `token_secret`) et `dry_run=False` → retourner `{"ok": False, "configured": False, "error": "proxmox_token_not_configured"}` sans exception.
     * Si `dry_run=True` → valider les paramètres et retourner `{"ok": True, "dry_run": True, "action": ..., "node": ..., "kind": ..., "vmid": ..., "snapname": ...}` sans appel réseau.
   - Exposer une fonction synchrone testable `proxmox_snapshot_request(...)` (avec paramètre `http_fn` injectable ou monkeypatchable) et un wrapper async `proxmox_snapshot(...)`.
2. **Modifier `packages/cortex/compagnon_ui/server_overlay/gladys_dev_tools.py`** (lire uniquement aux ancres ci-dessous) :
   - Importer `proxmox_snapshot` depuis `.proxmox_snapshot` (fallback import direct si chargé hors package, cohérent avec les imports voisins).
   - Ligne ~428 (`TOOL_CATEGORIES`) : ajouter `"proxmox_snapshot": "local_coder"` (ou `"infra"` si la catégorie existe, sinon `"local_coder"`).
   - Ligne ~3098 (`TOOL_DISPATCH`) : ajouter `"proxmox_snapshot": proxmox_snapshot`.
   - Ligne ~3904 (fin de `OPENAI_TOOLS_SCHEMA`, avant `]`) : ajouter le schéma compact JSON (`action` enum `["list","create","rollback"]`, `node`, `vmid`, `kind`, `snapname`, `description`, `dry_run`).
   - Ligne ~4013 (`req_timeout`) : inclure `"proxmox_snapshot"` dans le timeout `30.0`.
3. **Modifier `packages/cortex/compagnon_ui/server_overlay/gladys_agent_loop.py`** (lire uniquement aux ancres) :
   - Ligne ~414 (`TOOL_GROUPS["local_coder"]`) ou créer une entrée `"proxmox_ops"` dans `TOOL_GROUPS` contenant `("proxmox_snapshot", "read_file", "search_tools")` et ajouter `"proxmox_snapshot"` dans `"local_coder"` (sans toucher au prompt système sauf si nécessaire).
   - Ligne ~540 (`requires_confirmation`) : ajouter la règle HITL obligatoire :
     ```python
     if name == "proxmox_snapshot":
         return act in ("create", "rollback") and not bool(args.get("dry_run", False))
     ```
4. **Créer `packages/cortex/compagnon_ui/server_overlay/tests/test_proxmox_snapshot.py`** :
   - 100 % mocké (zéro appel réseau réel).
   - Tester : env absente → `proxmox_token_not_configured`, node hors allowlist → refusé, `vmid` invalide → refusé, `snapname` invalide → refusé, `action="delete"` → refusé, `dry_run=True` OK, `list`/`create`/`rollback` mockés OK (bon header `PVEAPIToken`), `requires_confirmation("proxmox_snapshot", ...)` → `False` pour `list` ou `dry_run=True`, `True` pour `create`/`rollback`.

**DoD / `verify_cmd`** :
- `ruff check` vert sur les 4 fichiers.
- `pytest` vert sur `test_proxmox_snapshot.py` et `packages/cortex/backend/tests`.

---

### Lot 2 — `noel26_lot2_bench_qwen4_mtp` (Bench Qwen 4 `moe-cache` + `draft-mtp`)

**Objectif** : préparer un bench isolé `:8086` sur Windows `.10` (cache experts VRAM `7000 MiB` + `--spec-type draft-mtp`) et un runner `.143` résilient (baseline Strata `:8080` + garde-fou `.10` offline + rapport comparatif Markdown).

**Fichiers à créer** :
1. **Créer `tools/llama_win10/bench_qwen4_mtp_win10.ps1`** :
   - Paramètres : `-ModelPath ""`, `-ModelsDir "E:\llama_models\qwen4"`, `-LlamaServerPath "C:\llama_cpp\llama-server.exe"`, `-Port 8086`, `-MoeCacheMiB 7000`, `-CtxSize 49152`, `-OutJson "A:\LBG_Studios\transfert_temp\bench_qwen4_mtp_win10.json"`, `-DryRun`.
   - Auto-détecte un GGUF Qwen4 (`*IQ3_XXS*.gguf`, sinon `*IQ2_XS*.gguf`, sinon premier `*.gguf`) sous `-ModelsDir` si `-ModelPath` est vide.
   - Construit la commande `llama-server.exe` isolée sur `-Port` (ne touche JAMAIS `:8080` Strata) :
     `--cpu-moe --moe-cache-mib <MoeCacheMiB> --moe-cache-cpu-share 0.9 -lm none -c <CtxSize> -ub 256 -np 1 -fit off -ctk q8_0 -ctv q8_0 --jinja --spec-type draft-mtp --spec-draft-n-max 2 --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0`
   - En `-DryRun`, affiche la ligne de commande et écrit un JSON `{dry_run: true, args: [...]}` puis quitte `0`.
   - En exécution réelle, démarre `llama-server.exe`, attend `/health`, envoie 3 prompts (`discussion`, `code_python`, `json_tool_call`) sur `/v1/chat/completions` (`enable_thinking: false`), mesure `tok/s`, `latency_s`, validité JSON, écrit `-OutJson`, et **arrête systématiquement le processus dans un bloc `finally`**.
2. **Créer `tools/BENCH_QWEN4_MTP_WIN10.cmd`** :
   - Wrapper 1-clic appelant `powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0llama_win10\bench_qwen4_mtp_win10.ps1" %*`.
3. **Créer `tools/bench_qwen4_mtp_runner.py`** (stdlib `urllib`/`argparse`/`json`/`pathlib`, zéro dépendance externe) :
   - Flags : `--dry-run`, `--agent-url http://192.168.0.10:5005`, `--strata-url http://192.168.0.10:8080`, `--report docs/suivi/bench_qwen4_mtp_2026-12-25.md`.
   - Lit `LBG_GLADYS_TURBO_API_KEY` depuis env ou `~/.config/lbg/gladys_dev_worker.env` (sans jamais l'écrire dans le rapport).
   - Expose des fonctions pures testables : `build_llama_mtp_args(...)`, `validate_json_tool_response(...)`, `render_markdown_report(...)`.
   - En `--dry-run` : affiche le plan et la commande générée, quitte `0` sans requête réseau ni écriture de rapport.
   - En exécution réelle :
     * Sonde `:5005/healthz`, `/strata/status`, `/llama/status` (timeout `3.0 s`).
     * Si `.10` injoignable → écrit le rapport avec statut `win10_offline` + instructions 1-clic `A:\LBG_Studios\tools\BENCH_QWEN4_MTP_WIN10.cmd` et quitte `0`.
     * Si ComfyUI occupé → écrit le rapport avec statut `deferred_comfyui_busy` et quitte `0`.
     * Si Strata déjà actif ou démarrable (`POST /strata/start`) → exécute les 3 prompts baseline sur `:8080/v1/chat/completions` (`enable_thinking: false`), note `tok/s`, puis stoppe Strata dans `finally` **seulement si ce script l'a démarré**.
     * Si `approval_gate_active` est `false` sur `:5005`, tente `run_lbg_script` sur `BENCH_QWEN4_MTP_WIN10.cmd` et agrège le JSON produit ; sinon consigne la commande 1-clic manuelle.
     * Écrit le rapport comparatif Markdown dans `--report` (défaut `docs/suivi/bench_qwen4_mtp_2026-12-25.md`).
4. **Créer `tools/tests/test_bench_qwen4_mtp.py`** :
   - Teste `build_llama_mtp_args` (présence `--moe-cache-mib 7000`, `--spec-type draft-mtp`, port `8086`), `validate_json_tool_response`, `render_markdown_report`, scénario mock `win10_offline` (exit 0 + rapport écrit), et `--dry-run` sans réseau ni secret exposé.

**DoD / `verify_cmd`** :
- `ruff check` vert, `pytest test_bench_qwen4_mtp.py` vert, `bench_qwen4_mtp_runner.py --dry-run` exit 0.

---

### Lot 3 — `noel26_lot3_veille_et_mujoco` (Radar HF 2026 + Section MuJoCo O4)

**Objectif** : script d'audit léger de 6 dépôts HuggingFace repérés en veille + ajout concis d'une section MuJoCo dans la fiche O4 ESP32.

**Fichiers à créer / modifier** :
1. **Créer `tools/veille_hf_radar_2026.py`** (stdlib uniquement : `urllib`, `json`, `argparse`, `datetime`, `pathlib`) :
   - Liste `TRACKED_MODELS` :
     * `("image", "black-forest-labs/flux-3-image-klein", "Images / Dataset Lia (.10:8188)")`
     * `("tts", "fishaudio/drama-3", "Voix expressive Lia (remplaçant Piper ?)")`
     * `("tts", "software-mansion/Reverb-TTS", "TTS temps réel local")`
     * `("stt", "Reson8/Rumble-2-Flash", "STT réactif Compagnon")`
     * `("video", "Wan-AI/Wan2.2-I2V-A14B", "Successeur Wan 2.1 VACE (.10:8188)")`
     * `("llm", "unsloth/Qwen4-35B-A3B-GGUF", "Référence GGUF Qwen 4 (.10)")`
   - Interroge `https://huggingface.co/api/models/{repo_id}` (timeout `10 s`, tolère `404`/`401`/timeout sans crash).
   - Extrait : statut (`found`/`not_found`/`gated_or_auth`/`error`), `license` (depuis `cardData`/`tags`), `downloads`, `lastModified`, fichiers GGUF/safetensors notables, et estimation de compatibilité `.10` (12 Go VRAM) / `.111` (CPU léger) via fonction pure `estimate_hw_fit(...)`.
   - Flags : `--dry-run` (affiche les modèles et quitte `0` sans réseau), `--out docs/suivi/veille_modeles_fin2026.md`.
2. **Modifier `docs/O4_MATERIEL_MINIBOT_ESP32.md`** :
   - Ajouter à la fin une section concise `## Simulation MuJoCo (avant achat / impression 3D)` :
     * Installation Python (`pip install mujoco` dans un venv dédié).
     * Matrice d'utilité : Config A/B (vérif butées/couples, optionnel) vs Config C bipède/quadrupède / équilibrage dynamique (recommandé avant achat/impression).
     * Checklist *sim-to-real gap* (centre de masse réel, moment d'inertie, jeu d'engrenage `2–3°`, couple moteur variable, interrupteur sécurisé en cas de chute).
3. **Créer `tools/tests/test_veille_hf_radar_2026.py`** :
   - Mock des réponses HF `200`, `404`, `401`, `URLError`/`TimeoutError`, test `estimate_hw_fit`, test génération Markdown et `--dry-run`.

**DoD / `verify_cmd`** :
- `ruff check` vert, `pytest test_veille_hf_radar_2026.py` vert, `veille_hf_radar_2026.py --dry-run` exit 0.

---

## Jour 2 — Samedi 26 décembre 2026 (`docs/claude_queue_noel_day2.json`)

### Lot 4 — `noel26_lot4_scrapaltai_64km_3d` (Prototype Scrapaltaï 3D `64 × 64 km` Option A)

**Isolation stricte** : tout créer dans `packages/godot-sandbox/scrapaltai_world_64km/`. **Ne jamais toucher** `packages/prime-client` ni `packages/prime-hub`.

**Assets à copier** :
- Depuis `packages/godot-sandbox/scrapaltai_sphere_3d/assets/` copier `scrapaltai_planet.jpg` et `scrapaltai_planet_map.json` vers `packages/godot-sandbox/scrapaltai_world_64km/assets/`.

**Fichiers à créer dans `packages/godot-sandbox/scrapaltai_world_64km/`** :
1. `project.godot` : Godot 4.6, `run/main_scene="res://scenes/main.tscn"`, compatibilité `gl_compatibility` (plus léger/universel headless & GPU).
2. `scripts/floating_origin.gd` (`class_name FloatingOrigin`, `extends RefCounted`) :
   - `const WORLD_MIN := -32000.0`, `const WORLD_MAX := 32000.0`, `const RECENTER_THRESHOLD := 2000.0`.
   - Maintient `origin_offset: Vector3` (multiple entier de `RECENTER_THRESHOLD` ou exact sur X/Z).
   - Méthodes : `world_to_local(world_pos: Vector3) -> Vector3`, `local_to_world(local_pos: Vector3) -> Vector3`, `maybe_recenter(local_focus: Vector3) -> Vector3` (retourne le delta appliqué si `abs(local_focus.x) > 2000` ou `abs(local_focus.z) > 2000`, sinon `Vector3.ZERO`).
3. `scripts/terrain_chunk_manager.gd` (`class_name TerrainChunkManager`, `extends Node3D`) :
   - `const CHUNK_SIZE := 512.0`, `const ACTIVE_RADIUS := 3` (chunks détaillés autour du focus), `const LOD_RADIUS := 6` (chunks basse résolution).
   - `sample_height(wx: float, wz: float) -> float` : hauteur déterministe dérivée de `FastNoiseLite` (+ teinte optionnelle lue depuis `Image` de `scrapaltai_planet.jpg` chargée sans crash en headless).
   - `update_focus(world_focus: Vector3, origin: FloatingOrigin) -> void` : charge/décharge proprement les chunks dans les bornes `[-32000, +32000]`, met à jour leurs positions locales, expose `get_active_chunk_count() -> int` et `get_total_chunk_count() -> int`.
4. `scripts/orbital_transition.gd` (`class_name OrbitalTransition`, `extends Node3D`) :
   - `const ORBIT_START_ALT := 2500.0`, `const ORBIT_FULL_ALT := 5500.0`.
   - Construit une sphère 3D de Scrapaltaï (`SphereMesh`) texturée `scrapaltai_planet.jpg` si dispo.
   - `evaluate(altitude_m: float) -> Dictionary` retourne `{"blend": float 0..1, "mode": "surface"|"transition"|"orbit"}` et ajuste la visibilité du globe et du terrain.
5. `scripts/main.gd` (`extends Node3D`) + `scenes/main.tscn` :
   - Lit `res://assets/scrapaltai_planet_map.json` et place des balises (`MeshInstance3D` + `Label3D`) pour toutes les colonies (`settlements`) aux vraies coordonnées `(x, z)` (Lost Heaven `4749, -737`, etc.).
   - Caméra libre (ZQSD/flèches + E/A altitude) + HUD minimaliste avec boutons téléportation colonies, bouton vue orbitale, et label affichant `coords logiques`, `origin_offset`, `chunks actifs`, `mode orbital`.
   - Gère proprement le lancement `--headless` (pas de crash réseau ou audio).
6. `tests/test_scrapaltai_64km.gd` (`extends SceneTree`) :
   - Vérifie les constantes `WORLD_MIN = -32000` / `WORLD_MAX = 32000` (portée `64 000 m`).
   - Vérifie `FloatingOrigin` : aller-retour `local_to_world(world_to_local(p))` < `0.01 m` sur des coordonnées extrêmes (`31500, 0, -31000`) et déclenchement du recentrage au-delà de `2000 m`.
   - Vérifie `TerrainChunkManager` sur Lost Heaven `(4749, 0, -737)` puis une autre colonie (ex. `(-16000, 0, 12000)`) : chunks actifs > 0, anciens chunks libérés.
   - Vérifie `OrbitalTransition.evaluate` à `100 m` (`surface`), `4000 m` (`transition`), `8000 m` (`orbit`).
   - Vérifie que `scrapaltai_planet_map.json` se charge avec `>= 2` colonies.
   - Imprime `SCRAPALTAI_64KM_SELFTEST_PASS` et appelle `quit(0)` (ou `quit(1)` sur échec).

**DoD / `verify_cmd`** :
- `/home/lbg/.local/bin/godot --headless --path packages/godot-sandbox/scrapaltai_world_64km --script res://tests/test_scrapaltai_64km.gd --quit` → exit 0 et `SCRAPALTAI_64KM_SELFTEST_PASS`.

---

### Lot 5 — `noel26_lot5_lia_dataset_pipeline` (Pipeline Dataset Cohérent “Lia” pour futur LoRA)

**Objectif** : construire un pipeline autonome Blender `.143` (12 vues propres depuis `Lia_Compagnon_v2.vrm`) → ComfyUI `.10:8188` (variations cohérentes img2img si Strata OFF et ComfyUI prêt, sinon fallback `render_only` propre) → planche contact + `manifest.json` dans `transfert_temp/lia_dataset_v1/`.

**Références utiles (lire ciblé uniquement)** :
- `tools/gladys_cinematic_pipeline.py` : fonctions `upload_media_to_comfyui` (ligne 338), `trigger_workflow` (ligne 1043), `wait_for_comfyui_video` (ligne 1087).
- Modèle source : `packages/compagnon-desktop/overlay/vrm/Lia_Compagnon_v2.vrm`.

**Fichiers à créer** :
1. **Créer `tools/studio_content_engine/lia_lora_dataset_builder.py`** :
   - CLI : `--dry-run`, `--render-only`, `--full`, `--out-dir transfert_temp/lia_dataset_v1`, `--vrm packages/compagnon-desktop/overlay/vrm/Lia_Compagnon_v2.vrm`, `--agent-url http://192.168.0.10:5005`, `--comfy-url http://192.168.0.10:8188`, `--max-variations 16`.
   - `SHOT_SPECS` : 12 vues structurées (`front_close`, `three_quarter_left`, `three_quarter_right`, `profile_left`, `profile_right`, `back_three_quarter`, `bust_studio`, `full_body_front`, `full_body_34`, `warm_light`, `neon_cyan_light`, `high_angle_portrait`).
   - `build_blender_render_script(vrm_path, out_dir, shots)` : génère un script Python `bpy` autonome (`768×768` PNG, EEVEE/Workbench fallback propre, caméra cadrée auto sur bbox du mesh importé, import glTF/VRM).
   - `check_strata_and_comfyui(agent_url, comfy_url)` :
     * Si `GET {agent_url}/strata/status` retourne `active: true` → retourne `{"can_use_comfy": False, "reason": "strata_active_gpu_busy"}`.
     * Si `GET {comfy_url}/object_info` est injoignable ou sans `CheckpointLoaderSimple` / `LoadImage` → retourne `{"can_use_comfy": False, "reason": "comfyui_unavailable_or_missing_nodes"}`.
     * Sinon sélectionne le premier checkpoint compatible et retourne `{"can_use_comfy": True, "checkpoint": ...}`.
   - `build_comfy_img2img_workflow(image_name, prompt, checkpoint, seed, denoise=0.45)` : graphe API ComfyUI standard (`LoadImage`, `CheckpointLoaderSimple`, `CLIPTextEncode`, `VAEEncode`, `KSampler`, `VAEDecode`, `SaveImage`) — JSON pur, facilement testable.
   - `build_contact_sheet(image_paths, out_path, cols=4, cell_size=256)` : Pillow (création grille + labels courts, écrit `contact_sheet.jpg`).
   - `write_manifest(...)` : écrit `manifest.json` (`status: "ready_for_human_curation"` ou `"dry_run"`, `mode`, `refs_3d_count`, `variations_count`, `fallback_reason`, `contact_sheet`, `images`).
   - En `--dry-run` : vérifie l'existence du VRM, affiche les 12 shots + le plan ComfyUI, **sans lancer Blender ni ComfyUI ni écrire dans `transfert_temp/`**.
2. **Créer `tools/tests/test_lia_lora_dataset_builder.py`** :
   - Teste `SHOT_SPECS` (12 vues), `build_blender_render_script`, `build_comfy_img2img_workflow` (denoise borné `0.38–0.52`), `check_strata_and_comfyui` (mock Strata actif → blocage, mock ComfyUI offline → fallback `render_only`, mock OK → checkpoint détecté), `build_contact_sheet` sur 4 PNG synthétiques `tmp_path` Pillow, et CLI `--dry-run`.

**DoD / `verify_cmd`** :
- `ruff check` vert, `pytest test_lia_lora_dataset_builder.py` vert, `lia_lora_dataset_builder.py --dry-run` exit 0.
