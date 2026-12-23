# Sujets ouverts — LBG Studios

**Mis à jour** : 2026-12-21  
**Rôle** : liste des sujets **pas encore traités** (hors tickets déjà `done`).  
**Pas** un plan d’exécution détaillé — juste le backlog explicite.  
Quand un sujet est clos : le déplacer en § Clos (avec date) ou le supprimer.

Canon session : [`SESSION_EN_COURS.md`](SESSION_EN_COURS.md) · priorités : [`PRIORITES_ACTUELLES.md`](PRIORITES_ACTUELLES.md) · présence : [`PLAN_PRESENCE_ZONE_ENTRAINEMENT.md`](PLAN_PRESENCE_ZONE_ENTRAINEMENT.md) § *Clôture de fil* · plan évolutions : [`PLAN_PROPOSITIONS_EVOLUTIONS.md`](PLAN_PROPOSITIONS_EVOLUTIONS.md) · suivi : [`suivi/PLAN_EVOLUTIONS_STATUS.md`](suivi/PLAN_EVOLUTIONS_STATUS.md) · Cline : [`../packages/cortex/docs/cline/CLI_SECOND_AVIS.md`](../packages/cortex/docs/cline/CLI_SECOND_AVIS.md)

---

## Ouverts

### Campagne autonome Noël 2026 (programmée — 25 & 26 décembre)

- **O1-O2-CAMPAGNE-NOEL-2026** *(planifiée, timers `systemd --user` actifs sur `.143`)* : 5 lots exécutés automatiquement par Gladys / `claude_queue_runner.py` (zéro déploiement prod) — `proxmox_snapshot`, bench Qwen 4 `moe-cache` + `draft-mtp` (`:8086`), radar HF fin 2026 + section MuJoCo O4, prototype sandbox Scrapaltaï 3D `64 × 64 km`, et pipeline dataset cohérent Lia (Blender + ComfyUI). Handoff maître : [`handoff_gladys_noel_2026.md`](handoff_gladys_noel_2026.md) · relecture prévue le **27 décembre**.

### Plan de route Veille Vidéos (2026-12-15 — O1 → O2 → Studio → O4)

_O1-VEILLE-CTX-TECHLEAD-STRATA, O2-PRIME-FEELING-AUDIO-GLB et O1-STUDIO-GAME2REAL-REMOTION clos le 2026-12-16._

- **O4-INCARNATION-PHYSIQUE** *(Lots 1–4 simulés livrés — 0 € matériel engagé)* : approche **top-down Sim-to-Real** dans [`packages/o4-humanoid-sim/`](../packages/o4-humanoid-sim/README.md) (MuJoCo 4.2.0, `full_c` LBG-H1 1,35 m / 34,5 kg / 23 DoF + `mini_b` 19 DoF + `torso_a` 11 DoF ; **Lot 2** marche ARS `2,09 m` / `6` appuis alternés sans chute ; **Lot 3** outil Gladys `o4_humanoid_control` + webhook 0-LLM `o4_humanoid` ; **Lot 4** URDF + STL binaires mm + BOM CSV + `decision_dossier.md`). Spec & résultats : [`O4_HUMANOID_SIM_SPEC.md`](O4_HUMANOID_SIM_SPEC.md) · Fiche matériel ESP32 réserve : [`O4_MATERIEL_MINIBOT_ESP32.md`](O4_MATERIEL_MINIBOT_ESP32.md). Reste : déployer overlay CT `.100` (optionnel) et trancher le palier matériel (`torso_a` ~427 € / `mini_b` ~1 157 € / `full_c` allégé ~5,5–6,5 k€).

### O1 — Automatisation & Résilience Gladys au reboot *(semaine prochaine — 2026-12-21+)*

_O1-GLADYS-REBOOT-AUTORUN clos le 2026-12-21._

### O1 — Studio Content & Incarnation Lia (Garde-robe Modulaire)

_O-LIA-WARDROBE clos le 2026-12-16._

### O1 — Feeling Compagnon / présence

- **O-VISIO-LIA** *(en pause / prototype Palier 1 déployé sur `.100:5174/visio`)* : Mode Appel Visio Lia 100 % local (streaming SSE `/api/visio/stream` + découpage phrases TTS + VAD/barge-in + suivi regard webcam VRM + snapshots Vision). À reprendre plus tard : verrouiller le maintien VRAM sur Ollama `.10` (éviter le reload `21–32 s` entre deux tours alors que la génération chaude est `< 1 s`), calibrer les seuils micro/barge-in sur essai réel, et évaluer un éventuel Palier 2 full-duplex audio natif. Fiche complète : [`VISIO_LIA_PALIER1.md`](VISIO_LIA_PALIER1.md).
_O-FEEL-1, O-FEEL-2 et O-FEEL-3 clos._


### O1 — Mains code / coûts LLM

- **O-HW-R720-MOE** *(en réserve / plus tard)* : Piste architecture **MoE** (`Qwen3-30B-A3B` / `Qwen3-Coder-30B-A3B`) + offload hybride RAM/VRAM (`llama.cpp --override-tensor`) sur le **PowerEdge R720 (`.201` / `.110`)** — soit en RAM DDR3 ECC étendue seule, soit couplée à un petit GPU PCIe ≤75 W type Tesla P4 8 Go sans câble d'alim Dell. Voir [`llm_cloud_free_vs_local.md`](../packages/cortex/docs/llm_cloud_free_vs_local.md).


### O1 — Autonomie Campus / CI / desktop

_Aucun sujet ouvert en attente — O-CAMP-1, O-CAMP-2 et O-D7-1 clos (2026-10-13)._  
_D8 avatar bridge : **préparé** (code + contrat) — smoke adaptateur externe Mate/liqu = suite optionnelle._


### O2 — Jeu / pont Studio↔Monde

_Aucun sujet ouvert en attente — O-JEUX-1..3 clos (2026-10-13, retrait pont SOE P4 et autorité Godot G5+ actés)._


### Ops (suites du fil gaps A–F2 / L3 — fil **clos** 2026-10-12)

_O-OPS-1 et O-OPS-2 clos (2026-10-13). O-OPS-3 = seau F3 O2 découpé en tickets polish nommés ci-dessous._

### O2 — Polish gameplay hub (ex O-OPS-3 / F3)

_Aucun sujet ouvert — O-JEUX-ESCORT / SHOW / HOTBAR clos 2026-10-14._

### O1 — Suite veille évolution (batch TikTok — fil **clos** 2026-10-12)

_Aucun sujet ouvert en attente — O-VEIL-1, O-VEIL-2, O-VEIL-3 et O-VEIL-4 clos (2026-10-13)._

### Docs — suites fil priorités (PR #4 mergée — fil **clos** 2026-10-12)

_Aucun sujet ouvert — O-DOC-1 / O-DOC-ALIGN / O-DOC-2 clos._

### O2 — Polish UX client (suite légère)

_Aucun sujet ouvert — O-UX-DND clos 2026-10-14._

---

## Clos (récents)

| ID | Sujet | Clos |
|----|--------|------|
| O1-GLADYS-REBOOT-AUTORUN | Boot propre Win `.10` (Option 3 : 0 Go VRAM), Strata à la demande & matrice LLM | **2026-12-21** · `boot_win10_stack.ps1` (`LBG-Win10-BootStack`), `start_strata.ps1` (`UD-IQ3_XXS 128K`), `stop_strata.ps1`, nettoyage doublons logon, sondes parallèles `< 0,9 s` + routes `/strata/status\|start\|stop` (`25/25` tests), fix `LBG_REASON_HEAVY_BASE_URL` `.110:8085/v1` sur CT `.100` · validé LIVE avant & après reboot réel de `.10` |
| O-LIA-WARDROBE | Garde-robe modulaire techwear Lia (`WardrobeManager` + presets CAS v2) | **2026-12-16** · 6 pièces primitives carbone/cyan (`cyber_visor`, `tech_collar`, `shoulder_rig`, `holo_wrist`, `utility_belt`, `studio_headset`) + 4 presets (`android_raw` Drop 21h30, `techwear_cyber`, `studio_engineer`, `stealth_night`) + commandes `list_wardrobe_presets` / `apply_wardrobe_preset` dans `studio_main.gd` · `test_lot3_cas_v2.gd` & `ci_godot_headless.sh --quick` **PASS** |
| O1-VEILLE-CTX-TECHLEAD-STRATA | Compaction 58 %, Tech Lead lecture seule & Strata `.10:8080` LIVE CT `.100` | **2026-12-16** · `gladys_agent_loop.py` + `claude_queue_runner.py` (`--review`, `--backend strata`) + kit Win `.10` (`install_strata_qwen4_win10.ps1`, `TEST_STRATA_QWEN4_WIN10.cmd`) · CT `.100` déployé atomiquement (`package_sha=b86692caeadd26f9…`) sur Strata `.10:8080` (`qwen4-35b-a3b-ud-iq3_xxs`, smoke LIVE `26,89 s`) |
| O2-PRIME-FEELING-AUDIO-GLB | Traces sable, 5 surfaces, 8 WAV procéduraux, GLB `-33 %` & 4 archétypes 3D | **2026-12-16** · `world_ground_3d.gd`, `client_net_world.gd`, `swg_audio_synthesizer.gd`, `prime_o2_feeling_selftest.gd` (CI headless 2 s) + 8 WAV + 5 GLB `gltfpack -noq` (`-33,17 %`) · publié LIVE `.246:8080` (`2026-12-16T14:13:50Z`, `351` fichiers) |
| O1-STUDIO-GAME2REAL-REMOTION | Pipeline Wan 2.1 VACE FLF + Studio Remotion piloté `.246:8787` | **2026-12-16** · `game_to_real_pipeline.py` (rendu `.10:8188` `morph_vace_raw.mp4`) + `remotion_studio/` + `remotion_director.py` (rendu `1080×1920` `570 Ko`, revue Tech Lead `.110` `VERDICT: VALIDE`) |
| O-DOC-PILLARS | Canon O1 Compagnon / O2 MMO banc / O3 Joueurs IA | **2026-10-14** · [`OBJECTIVES.md`](../OBJECTIVES.md) + [`PRIORITES_ACTUELLES.md`](PRIORITES_ACTUELLES.md) · règle mutations dures · README / REGISTRE / AGENTS alignés |
| O-D8-AVATAR | Avatar bridge Desktop (SSE loopback + VRM) | **2026-10-14** · `avatar_bridge.js` `:8765` · overlay `vrm`/`face` · contrat [`avatar_presence_events_v1.md`](../packages/cortex/docs/avatar_presence_events_v1.md) · adapters `.10` — **préparé** (smoke Mate/liqu optionnel) |
| O-UX-DND | Inventaire drag & drop & Quêtes des villages (Zalem & Ksar) | **2026-10-14** · Drag & drop natif Godot 4 (`InventorySlotBtn`, `HotbarSlotBtn`), swap de slots, stacking automatique (même id), assignation vers Hotbar slot 3 (objet rapide), feedback toast + préservation clic utilisation directe · 4 quêtes de villages (`zalem_patrouille_route`, `zalem_pieces_relais`, `ksar_source_oasis`, `ksar_herbes_sables`) + dialogues / suggestions complétés pour Capitaine Vael, Soren Kray, Ancien Nadir et Miran Sael · tests headless Godot 100% verts. |
| O-CTX-HYGIENE | Fil hygiène contexte / monde (A1–A3 · B1 · C1–C2 · D1) | **2026-10-14** · journal + Respire + Studio Brain · prefs monde · nameplates + activité `status`/`activity` · `cost` craft/use · live `:5174` + `:8787` · [`FOCUS_COMPAGNON.md`](FOCUS_COMPAGNON.md) |
| O-DOC-2 | Review Bugbot formelle snapshot priorités (optionnel) | **2026-10-14** · review manuelle du fil jugée suffisante au plateau · Bugbot hors quota à l’époque · pas de rejeu outillé requis |
| O-OPS-ROOT | Unification `LBG_PRIME_CLIENT_ROOT` → Studios sur 140 | **2026-10-14** · env `/opt/LBG_Studios/packages/prime-client` · sync assets canon + miroir legacy · resolver Team déjà Studios-first |
| O-UX-TOAST | Toasts HUD dédiés (ne pas écraser `StateLabel`) | **2026-10-14** · `ToastPanel` bas-centre · feedback hotbar / inventaire 2,5 s |
| O-JEUX-HOTBAR | Hotbar slots 2/3/4/9 (craft / objet / emote / compagnon) | **2026-10-14** · `POST /v1/inventory/use` · `/v1/companion/escort` · craft kit · emotes `/v1/say` · inventaire clic utilisable · selftest OK |
| O-JEUX-SHOW | Show live La Perle + formation Talen (P2c) | **2026-10-14** · `hub_show.gd` cycle idle/live/encore · tip gated live · `POST /v1/show/train` · artiste scène · selftest OK |
| O-JEUX-ESCORT | Escorte civil `lh_escort_gate_clinic` | **2026-10-14** · `hub_escort.gd` live `:8787` · follow + fail 40 m/8 s · dropoff serveur · `GET /v1/quests/escort` 200 · selftest + smoke OK |
| O-JEUX-BOTS-POI | Locomotion bots IA (anti-stuck + linger) & 2 POI factions (Avant-poste Zalem & Ksar Nomade) | **2026-10-13** · déblocage boucle stuck 6→12 ticks `hub_sim.gd` · calage carte planétaire Ctrl+M · PNJ Milice, Artisans, Désert, Soins répartis · flip_h et walk bobbing client · live `.246:8787` 10/10 bots mobiles |
| O-DOC-ALIGN | Alignement docs périmées (registre / restauration / RUNTIME suite / smoke / README) | **2026-10-13** · canon G5+ `:8787` · packages `prime-hub` / `compagnon-desktop` · P3 Rang 2 vert · suite RUNTIME scindée fait/ouvert |
| O-VEIL-4 | Fiabiliser chemin LLM veille | **2026-10-13** · format `json` natif Ollama dans `reason_llm.py` + calcul dynamique timeout/tokens selon `n_input` dans `evolution_veille_workflow.py` · tests 5/5 |
| O-OPS-2 | Agrégat métriques 7j Fleet | **2026-10-13** · agrégat glissant 7j `metrics_7d` et `metrics.rolling_7d` dans `team/fleet.py` (taux succès, jobs/team 7j, stabilité LAN) · DoD plan gaps 100% OK |
| O-VEIL-3 | Doc mapping **Agentic RAG** → bus Team / mémoire Compagnon | **2026-10-13** · doc [`agentic_rag_mapping.md`](../packages/cortex/docs/agentic_rag_mapping.md) · mapping conceptuel sur bus SQLite Team + mémoires Compagnon · zéro framework tiers |
| O-DOC-1 | Harmoniser `OBJECTIVES.md` entrée Compagnon | **2026-10-13** · entrée canonique fixée à `:5174` (présence) et Desktop Electron · Pilot `:8080` clarifié cockpit ops |
| O-JEUX-3 | Nettoyage restes P4 / docs SOE | **2026-10-13** · jalon P4 clos dans `PLAN_MMO_O2.md` et `PRIORITES_ACTUELLES.md` · autorité exclusive Godot headless G5+ (`:8787`) |
| O-VEIL-1 | Spike **DeepSeek Harness** `.10` → go/no-go `dsh_headless` | **2026-10-13** · ADR 0028 · NO-GO formel pour `dsh_headless` Team (OpenCode nominal, saturation CPU .110) · .10 exploratoire libre |
| O-VEIL-2 | Spike **VoiceStudio** (ou équiv.) TTS/ASR LAN Compagnon | **2026-10-13** · ADR 0028 · maintien de la stack nominale Edge TTS + Piper LAN (.111:8098) · pas de surcharge GPU lourde |
| O-OPS-1 | Smoke LAN surfaces si reprise ops | **2026-10-13** · `tools/smoke_lan_surfaces.sh --functional` 100% vert (24 OK, 1 WARN, 0 KO) · Godot G5+ `:8787` intégré, Core3 legacy offline toléré |
| O-CAMP-1 | Rejouer tickets plan encore ouverts / faux « done » | **2026-10-13** · audit suivi_plan_evolutions.py 10/10 tickets DONE, plan_complete: true, zéro faux done |
| O-CAMP-2 | Deploy lab overlay Compagnon / orch si drift | **2026-10-13** · CT 100 overlay f346979 à jour, deploy 140 Pilot OK (HTTP 200 /) et orch :8010/healthz OK |
| O-D7-1 | Sync worker **`.143`** Présence Agents D7 | **2026-10-13** · `LBG_SESSION_ISLAND_ENABLED=1`, EnvironmentFile systemd, socket Unix actif `/run/user/1000/lbg-presence-agents.sock`, live :5005/session/status OK |
| O-IDE-1 | Smoke **live** Team avec `ide_cli_app=cline` (E4b-qat) | **2026-10-13** · pipeline Orch:8010 → worker:5005 → cline → Ollama:11434 prouvé bout-en-bout |
| O-IDE-2 | Perf Ollama **`.110`** pour Cline (diagnostic CPU) | **2026-10-13** · mesuré `size_vram: 0` (CPU pur, >350s timeout) · consigné dans `CLI_SECOND_AVIS.md` |
| O-IDE-3 | Décision ADR : **OpenCode nominal vs Cline défaut** | **2026-10-13** · OpenCode confirmé nominal Team (vélocité/stabilité) · Cline second avis 0 € local · ADR 0025 amendé |
| O-FEEL-3 | Polish boucle C1/C2 présence (retour terrain) | **2026-10-12** · `presence_report.py` + `presence_brief.py` · regex fil long naturelle · persona ciblé dynamique (ex: Lia) · anti-ops offline causerie · smoke live 5174 PASS |
| O-REA-1 | Intégration MCP **REA** (Reverse Engineer Anything) | **2026-10-12** · `.cursor/mcp.json` + `.agents/mcp_config.json` configurés · doc [`OUTILS_DEV_MCP.md`](OUTILS_DEV_MCP.md) |
| O-FEEL-1 | **A2 — C2 collègues** (rejeu humain) | **2026-10-12** · rejeu 7 tours `smoke_rejeu_humain_d6_5174.sh` C1/C2/PLAN/GO **PASS** (`rejeu-humain-d6-3fa2fffd`) |
| O-FEEL-2 | Feeling C2 rejeu humain périodique | **2026-10-12** · pas de template ops à l'ouverture, greeting + follow naturels |
| O-CI-1 | Ticket **5.2** Ruff + tests headless Godot CI | **2026-10-12** · `ruff.toml` 100% vert · `tools/ci_godot_headless.sh` sim/nav/db 18/18 en 3s · Plan d'évolutions 10/10 DONE |
| O-JEUX-2 | Ticket **3.2** Mémoire relationnelle jeu ↔ bureau | **2026-10-12** · `relation_memory.py` `:8787` · bloc prompt in-game Teome · tests 6/6 · package CT100 |
| O-PRIO-0 | Fil priorités actuelles + PR #4 (`PRIORITES_ACTUELLES.md`) | **2026-10-12** · mergée · suites optionnelles = `O-DOC-1..2` |
| O-VEIL-0 | Fil veille batch 8 pistes + workflow Team `evolution_veille` + Lyra ON | **2026-10-12** · mission `4c28ada8-…` done · API `POST /v1/team/evolution/lead` · suites = `O-VEIL-1..4` |
| O-GAPS-1 | Fil gaps agentiques A–F2 + revue 7j + soft-links Fleet | **2026-10-12** · pilote live · revue **GO** · Vulcan↔Vex / Hermès↔Tess · doc alignée |
| O-JEUX-1 | Ticket **3.1** Live World Stream Hub → Compagnon | **2026-10-12** · `world_stream.py` `:8787` · tests 7/7 · greeting enrichi · package CT100 |
| O-L3-1 | Mission L3 smoke LAN `days_ok` → 3 | **2026-10-11** · `status=done` · `tools/status_l3_smoke_lan_mission.sh` |
| O-DESK-1 | Desktop portable notepad (O6 plan présence) | **2026-10-12** · worker `.77` · allowlist |
| O-HUB-1 | P5b telegraph boss + B3/B4 presence dials | **2026-10-08** · smokes hub |
| O-D65-1 | D6.5 greeting / sticky go-ahead / plan→Campus | **2026-10-08** · V9/V10 live `:5174` |
| O-IDE-4 | Aligner doc « Cline CLI absent » dans plan évolutions | **2026-10-12** · pointeur `CLI_SECOND_AVIS.md` |

---

## Règle d’usage

1. Ajouter ici dès qu’un sujet est identifié mais **pas** démarré (ou pas `done`).  
2. Ne pas dupliquer le détail technique déjà dans ADR / leçons / tickets plan — **lien + une ligne**.  
3. Session en cours = focus immédiat ; **ce fichier** = reste à traiter.  
4. Fil gaps/L3 **clos** : suites ops = `O-OPS-1..3` seulement. Fil veille batch **clos** : suites = `O-VEIL-1..4`. Fil priorités PR #4 **clos** : suites optionnelles = `O-DOC-1..2`. Plan d'évolutions 10/10 **DONE**. Feeling O-FEEL-1/2 **DONE**. Suite recommandée : **O-FEEL-3** ou **O-IDE-1..3** (Cline).
