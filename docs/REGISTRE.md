# Registre LBG Studios

**Date** : 2026-12-06 (piliers O1/O2/O3 · G5+ `:8787` · Avatar Studio + Chorégraphe `.143:8090` · Studio Godot 4.6 `packages/avatar-studio-godot/` · Turbo GPU `.10`)  
**Source de vérité** : ce fichier · runtime joueur : [`RUNTIME_GODOT.md`](RUNTIME_GODOT.md).

**Objectif** : trois piliers — **O1 Compagnon** · **O2 MMO (banc d’essai)** · **O3 Joueurs IA** —  
[`OBJECTIVES.md`](../OBJECTIVES.md) · restauration : [`RESTAURATION_PRODUIT.md`](RESTAURATION_PRODUIT.md).  
**Organisme & Architecture globale** : [`ORGANISME_LBG.md`](ORGANISME_LBG.md) (Entité globale **Gladys**, incarnation **Lia**, organes d'action multimodaux `.10`/`.143`/`.140`/`.110`/`.246`).  
**Évolution Gladys 2026** : [`GLADYS_EVOLUTION_2026.md`](GLADYS_EVOLUTION_2026.md) — 4 Piliers opérationnels + extensions 2026-12 : Recherche SearXNG local 0€, Code Mode dynamique (`search_tools`/`run_code_mode` + compression CLI), Usine Props 3D ComfyUI (`gladys-3d-props`), Pont `CLI-Anything` isolé `.143` (`gladys-cli-anything`), Pilotage 3D temps réel `avatar-studio-godot` (`gladys-avatar-studio-3d` `:8790`), Voix PNJ MMO & Lia (`prime-client`), Swarm avec Contradicteur HITL.  
**Distillation de skills Gladys (Qualité & 0 €)** : [`GLADYS_SKILL_DISTILL.md`](GLADYS_SKILL_DISTILL.md) — moteur `tools/gladys_skill_distiller.py` (`qwen3_110`/`gladys_110`/`qwen4_10`, `quality_checks`, `match`), injection auto des playbooks `accepted` dans `gladys_agent_loop.py` & `local_coder_run`, gate HITL `promote`.  
**Outillage Veille Fin 2026 (Sculta 3D · Archify · Fiabilité · Cascade-3)** : [`OUTILLAGE_VEILLE_FIN2026.md`](OUTILLAGE_VEILLE_FIN2026.md) — props Godot sans GPU (`tools/sculta_prop_forge.py`, `forge_3d_prop_sculta`), cartes HTML dépendances [`cortex`](architecture/cortex_dependencies.html) / [`prime-hub`](architecture/prime_hub_dependencies.html), relecture croisée + ledger anti-doublon (`overlay.map` `58` fichiers), profil `cascade3` `.10:8085` (`53,28 tok/s` moy., [`bench_local_llm_2026-12-27.md`](suivi/bench_local_llm_2026-12-27.md)).  
**Avatar Studio CAS, Chorégraphe 3D & Usine Packs 3D CC0** : [`AVATAR_STUDIO_BOUTIQUE_3D.md`](AVATAR_STUDIO_BOUTIQUE_3D.md) · [`SPEC_MORPHOLOGIE_ANATOMIQUE_VRM.md`](SPEC_MORPHOLOGIE_ANATOMIQUE_VRM.md) — Studio unifié WebGL `.143:8090` (CAS + Chorégraphe 3D `226` anims) + application native Godot 4.6 [`packages/avatar-studio-godot/`](../packages/avatar-studio-godot/README.md) (8 décors, caméras posables, IK 95 BPM), Blender 5.2 + 15 pièces kitbash + 6 bases VRoid CC0 + Turntable 360° / Sheet 4 vues AI Consistency, automatisation `pack_launch_builder.py` / `butler` itch.io / cron bi-hebdo / Suite YouTube Gladys 0 € (`gladys-youtube-studio`) & Micro-Sketches 25 s (`micro_sketch_builder.py`).  
**Priorités actuelles** : [`PRIORITES_ACTUELLES.md`](PRIORITES_ACTUELLES.md) (snapshot O1/O2/O3).  
**Focus compagnon** : [`FOCUS_COMPAGNON.md`](FOCUS_COMPAGNON.md) (O1 · D8 avatar bridge) · **Mode Appel Visio Lia (Palier 1, en pause)** : [`VISIO_LIA_PALIER1.md`](VISIO_LIA_PALIER1.md) (`.100:5174/visio`).  
**Session en cours (Cursor ↔ Antigravity)** : [`SESSION_EN_COURS.md`](SESSION_EN_COURS.md).  
**Règles Antigravity** : `../.agents/rules/` (+ global `~/.gemini/GEMINI.md`).  
**Handoff sonde AD (Antigravity)** : [`handoff_antigravity_sonde_ad.md`](handoff_antigravity_sonde_ad.md).  
**Handoff visuel Compagnon (Antigravity)** : [`handoff_antigravity_visuel_compagnon.md`](handoff_antigravity_visuel_compagnon.md).  
**Focus wahou (jeu, archivé)** : [`FOCUS_WAHOU.md`](FOCUS_WAHOU.md).  
**Smoke** : [`SMOKE_LAN.md`](SMOKE_LAN.md).  
**Adressage Freebox** : [`LAN_ADRESSAGE_FREEBOX.md`](LAN_ADRESSAGE_FREEBOX.md).  
**NAS Synology `.51`** : [`NAS_SYNOLOGY_51.md`](NAS_SYNOLOGY_51.md).  
**LLM local** : [`packages/cortex/docs/local_llm_route_matrix.md`](../packages/cortex/docs/local_llm_route_matrix.md) · règle Cursor `local-llm-route-matrix.mdc`.  
**Forge modèles décensurés (PNJ / Compagnon)** : [`packages/cortex/docs/forge_modeles_dialogue_pnj_compagnon.md`](../packages/cortex/docs/forge_modeles_dialogue_pnj_compagnon.md) — pipeline Heretic, Optuna KL, GGUF, Ollama `.110`/`.111`.  
**Compagnon LLM / morale LAB** : [`packages/cortex/docs/compagnon_llm_moral_policy.md`](../packages/cortex/docs/compagnon_llm_moral_policy.md).  
**Spontanéité / évolution initiatives** : [`packages/cortex/docs/spontaneity.md`](../packages/cortex/docs/spontaneity.md).  
**Voix TTS (`voice_local`)** : [`packages/cortex/docs/voice_local.md`](../packages/cortex/docs/voice_local.md) — **Edge** `fr-FR-DeniseNeural` (défaut) + fallback Piper `.111:8098`.  
**System One Laya** (routage intent typé, optionnel) : [`packages/cortex/docs/laya_system_one.md`](../packages/cortex/docs/laya_system_one.md).  
**GPU éphémère Colab** : [`packages/cortex/docs/reason_ephemeral_colab.md`](../packages/cortex/docs/reason_ephemeral_colab.md) · notebooks `packages/cortex/tools/colab/`.  
**LLM secours free** : [`packages/cortex/docs/reason_cloud_free_fallback.md`](../packages/cortex/docs/reason_cloud_free_fallback.md) · comparatif [`llm_cloud_free_vs_local.md`](../packages/cortex/docs/llm_cloud_free_vs_local.md).  
**Canal ops** : Slack + Element backup — [`packages/cortex/docs/ops_notify_slack.md`](../packages/cortex/docs/ops_notify_slack.md) · ADR 0021.  
**Sprint évolution 7j** (Team, L1 auto / L2 Pilot) : [`packages/cortex/docs/team_evolution_sprint.md`](../packages/cortex/docs/team_evolution_sprint.md).  
**Pont Cloud↔LAN** : [`packages/cortex/docs/pont_cloud_local.md`](../packages/cortex/docs/pont_cloud_local.md).  
**NotebookLM (POC poste)** : [`packages/cortex/docs/notebooklm_poste.md`](../packages/cortex/docs/notebooklm_poste.md) · seed `packages/cortex/tools/notebooklm/seed_lbg_docs.sh`.  
**Lore / âme jeu** : [`world/BIBLE_MMO.md`](world/BIBLE_MMO.md) · [`world/INVENTAIRE_PNJ.md`](world/INVENTAIRE_PNJ.md) · [`world/ARBRES_TALENTS_PRECU.md`](world/ARBRES_TALENTS_PRECU.md) · [`world/BOITE_IDEES_GAMEPLAY.md`](world/BOITE_IDEES_GAMEPLAY.md) · maturité A/B/C ([`maturity_content.md`](../packages/cortex/docs/maturity_content.md), V60–V65) · garant runtime **Chœur du monde**.  
**Méthodologie MMO Solo / Anti-Scope Creep** : [`design/METHODOLOGIE_DEV_SOLO_MMO_PRIME.md`](design/METHODOLOGIE_DEV_SOLO_MMO_PRIME.md) — 4 piliers LBG pour briser la malédiction du dev solo (inspiré de Taku @Taku_GD : core loop SWG/T4C, Godot headless léger, joueurs IA O3, Gladys O1).  
**Démographie & Urbanisme Émergent PNJ** : [`design/DEMOGRAPHIE_URBANISME_EMERGENT_SCRAPALTAI.md`](design/DEMOGRAPHIE_URBANISME_EMERGENT_SCRAPALTAI.md) — Base 300 PNJ, croissance de +50/semaine jusqu'au plafond 600, distinction stricte O3 (bots joueurs) vs O2 (résidents), construction émergente sans triche (SWG housing/factories/routes) et observabilité Pilot.
**Feuille de route Simulation de Vie (3 paliers J+0/J+5/J+10)** : [`SIMULATION_VIE_ROADMAP.md`](SIMULATION_VIE_ROADMAP.md) — Palier 1 (2026-12-26) planning universel par phase de vie + mobilité inter-villes ; Palier 2 (2026-12-31) 5 mondes canon & navettes PNJ ; Palier 3 (2027-01-05) évolution sociétale émergente.
**Sphères Géantes 3D Multi-Planètes (PROD `prime-client`)** : [`PLANET_SPHERE_3D.md`](PLANET_SPHERE_3D.md) — 5 mondes du lore (`Scrapaltaï`, `Arvandor`, `Khar'Zuun`, `Mor-Valoth`, `Terre-One`), CDLOD 2 surfaces anti-fissures, Floating Origin 64-bit, soleils/lunes/géante gazeuse/anneau orbital (`[F11]` + ciel `[F10]`), patch `.246:8080`.
**Architecture Stanford Generative Agents PNJ** : [`design/STANFORD_GENERATIVE_NPCS_ARCHITECTURE.md`](design/STANFORD_GENERATIVE_NPCS_ARCHITECTURE.md) — Memory Stream SQLite, Retrieval pondéré de Stanford, cycle de réflexion périodique et déploiement par cohortes.  
**Veille Concurrents & Justification Stratégique** : [`world/VEILLE_CONCURRENTS_PRISM_EPITOME_SPACEMOLT.md`](world/VEILLE_CONCURRENTS_PRISM_EPITOME_SPACEMOLT.md) — Analyse comparative Prism 2033, Epitome, SpaceMolt vs LBG Studios (frugalité locale 0 €, déterminisme SWG/T4C vs gouffre Cloud API).  
**Doctrine technologique / anti-recodage** : [`packages/cortex/docs/adr/0029-doctrine-anti-recodage-rust-pragmatisme.md`](../packages/cortex/docs/adr/0029-doctrine-anti-recodage-rust-pragmatisme.md) — ADR 0029 (Python IA, Godot spatiale, Rust scalpel ciblé sur benchmark).

**Règle** : dépôt **legacy / archive / étagère** = pas de nouvelle feature produit ; correctifs OK.

---

## Chemins et remotes

| Quoi | Chemin / URL |
|------|----------------|
| Monorepo (source de vérité) | GitHub `Teome0245/LBG_Studios` — clones : WSL `/home/sdesh/projects/LBG_Studios` · **éditeur `.143`** `/home/lbg/projects/LBG_Studios` (SMB `A:` depuis `.10`) · sync miroir `packages/cortex/infra/scripts/sync_projects_143.sh` · lab/prod via **git + `deploy_*`** (pas rsync massif) |
| Workspace Cursor | `LBG_Studios.code-workspace` |
| Deploy runtime Cortex | `.140` → **`/opt/LBG_IA_MMO`** (rsync, pas de `git clone`) |
| Env prod | `.140` `/etc/lbg-ia-mmo.env` (depuis `packages/cortex/infra/secrets/lbg.env`) |
| Client Windows | Launchpad ≥2.1.4 (Prime only) → `J:\…` ; hub joueur `.246:8787` ; Godot `J:\swgemu\clients\prime-client` |

### Client Godot (chemins)

| Rôle | Chemin |
|------|--------|
| **Source Git** (dev, ce repo) | `packages/prime-client` |
| **Runtime 140** (`LBG_PRIME_CLIENT_ROOT`, canon **2026-10-14**) | `/opt/LBG_Studios/packages/prime-client` |
| Miroir legacy (sync optionnel) | `/opt/new_mmo/prime-client` — forcer via `LBG_PRIME_ALLOW_LEGACY_NEW_MMO=1` |
| Joueur Windows | `J:\swgemu\clients\prime-client` (sync depuis le package) |

Nouvelles features client → **Git Studios**. Deploy / sondes VM → `LBG_PRIME_CLIENT_ROOT` Studios ; `bash packages/cortex/infra/scripts/sync_prime_client_assets_vm.sh`.

---

## Actif — monorepo `LBG_Studios`

| Package | Rôle | Point d’entrée |
|---------|------|----------------|
| **`packages/cortex`** | Studio : orchestrateur, Team, Pilot, agents | Pilot ops `http://192.168.0.140:8080/` · Compagnon présence `.100:5174` |
| **`packages/compagnon-desktop`** | Tray Electron + overlay VRM/FaceRig + bridge avatar `:8765` (poste `.10`) | `packages/compagnon-desktop` · D8 |
| **`packages/avatar-studio-godot`** | Studio 3D natif Godot 4.6 : Avatar CAS, Chorégraphe 3D, Studio de Tournage (8 décors PBR, caméras posables, IK 95 BPM) & **pont HTTP Gladys `:8790`** | `packages/avatar-studio-godot/launch_studio.sh` · [README](../packages/avatar-studio-godot/README.md) |
| **`packages/prime-hub`** | **Autorité monde** Godot headless G5+ (HTTP+WS) | `http://192.168.0.246:8787/healthz` |
| **`packages/prime-client`** | Jeu : client Godot Prime | Launchpad / Godot → hub `:8787` |
| **`packages/launchpad`** | Lanceur Electron (sources) ≥ 2.1.4 Prime-only | build Windows → `J:\swgemu\dist\` |

Serveurs jeu (runtime) :

| Hôte | Rôle | Accès |
|------|------|-------|
| **`192.168.0.246:8787`** | **Autorité joueur** — `prime-hub` G5+ (HTTP+WS unifiés) | http://192.168.0.246:8787/healthz · [`RUNTIME_GODOT.md`](RUNTIME_GODOT.md) |
| **`192.168.0.246:8080`** | Patches / releases Prime + Launchpad | http://192.168.0.246:8080/patches/prime/manifest.json |
| **`192.168.0.246:8792`** | Core3 comptes **lab** (hors chemin joueur · OFF par ADR 0026) | optionnel `--keep-account-admin` |
| **`192.168.0.245:8792`** | **PreCU** — référence SWG Pre-CU (lecture seule ; souvent éteint) | http://192.168.0.245:8792/ |

**Règle chemin joueur** : features LBG = monorepo + **`.246:8787`** (`prime-hub`). Core3 / PreCU `:8792` = lab / référence, pas le runtime joueur.  
**Règle 245** : modèle le plus proche de l’original Pre-CU pour consulter arbres / craft / datatables. Voir Bible **V4**.

## LAN — hôtes (Atlas / ops)

| IP | Rôle | Notes |
|----|------|-------|
| **`.10`** | Poste Teome | Cursor, ComfyUI `:8188` (Wan 2.2 / Hunyuan3D props), RTX 3060 12 Go (**Mode Turbo GPU opportuniste** Ollama `:11434`), Avatar Studio `:8790`, pilotage humain |
| **`.100`** | Cockpit / Compagnon / API | `:8093` Cockpit · `:3000` API · `:5174` Compagnon présence (layout IDE 3 colonnes + Cockpit Bento) · `:3080` Open WebUI lab |
| **`.110`** | LLM **heavy** (`llama-server`) | **`:8085`** (`llama.cpp` natif, `qwen3-coder-abliterated:30b` 32k ctx, **CPU only**, Ollama OFF pour sanctuariser 29,6 Go RAM) |
| **`.111`** | Ollama **light** (H24) | `:11434` — `qwen3.5-abliterated:2B` / `0.8B` + `gemma-4-abliterated:E4b-qat` (fallback H24 Compagnon) + `prime-npc:custom` (PNJ Tier 1) · **Piper TTS** `:8098` (`voice_local`) |
| **`.140`** | Core Studio | Pilot `:8080`, backend `:8000`, orchestrateur `:8010` |
| **`.141`** | CT `lbg-executor` | poll `/v1/team/wsl/*` — `lbg-lan-executor.service` |
| **`.142`** | — | **IP libérée** (CT `lbg-hands` détruit 2026-10-02) — rôles absorbés par `.143` ; [`migration_hands_142_to_143.md`](migration_hands_142_to_143.md) |
| **`.143`** | VM `lbg-omarchy` | **R720 `.201`** (GTX 1050 Ti passthrough) — éditeur + **mains** `linux_agent` `:5005` + **Avatar Studio CAS `:8090`** + **Studio Godot `:8790`** + **Gladys Dev Worker `:8095`** + Studio Musical `:8099` + SearXNG `:8888` ; [`omarchy_vm_143.md`](../packages/cortex/docs/omarchy_vm_143.md) · [`AVATAR_STUDIO_BOUTIQUE_3D.md`](AVATAR_STUDIO_BOUTIQUE_3D.md) |
| **`.156`** | CT `lbg-ops-watch` | **NUC `.200`** (CT 156, unprivileged Docker) — **Uptime Kuma `:3001`** + **Karakeep `:3000`** (Chrome + Meilisearch + auto-tag `.111:11434`), webhooks 0-LLM → `.100:5174/api/webhooks/{uptime_kuma,karakeep}` |
| **`.200` / `.201`** | Proxmox | `.200` = NUC (hôte CT 111) · `.201` = R720 (CT 100 / 110 / 141 · VM 140 / **143** / 245 / 246) |
| **`.217`** | — | **Ancien VMware ESXi** (historique avant bascule Proxmox VE .200/.201) — **décommissionné, éteint** ; ne pas inventer de rôle |
| **`.51`** | NAS Synology | `N:` = raccourci SMB ; **pas** OneDrive ; uptime irrégulier (~6 mois) |
| **`.245`** | PreCU | lecture seule `:8792` — souvent éteint ; Pilot bureau annote Lab SWG **Éteinte** |
| **`.246`** | Prime | **autorité joueur** `prime-hub` **`:8787`** · patches `:8080` · Core3 `:8792` lab OFF |

LLM : `think: false` (Qwen). `.110` = 32 Go RAM LXC (R720 `.201` 64 Go physiques) **sans GPU** — interactif → 2B/9b ; 12b = batch ; PoC GPU → Colab (`reason_ephemeral_colab.md`).

### Plan d’adressage Freebox (`.254`) — 2026-09-27

Passerelle DHCP : Freebox **`192.168.0.254`** → *Paramètres → Réseau local / DHCP → Baux statiques*.  
Source de vérité MAC/IP projet = **cette table** (sondage ARP + `qm`/`pct config` Proxmox). Checklist UI : [`LAN_ADRESSAGE_FREEBOX.md`](LAN_ADRESSAGE_FREEBOX.md).  
**Contrôle API 2026-10-05** : smoke Freebox — **13/13** hôtes lab OK (sans `.142`) · `settings: true`. Token app `fr.lbg.cortex.freebox` dans secrets locaux.

| IP | Hostname / rôle | MAC (réelle) | IP comment | Freebox bail | Notes |
|----|-----------------|--------------|------------|--------------|-------|
| `.10` | `PC-SDESHAROHES` | `04:7C:16:CD:98:A5` | manuel / bail | **OK** | Poste Teome — agent Windows `:5005` (défaut) |
| `.40` | `PORTABLE-SDS` (Wi-Fi) | `48:E7:DA:34:33:B3` | bail statique | **OK** | AzureWave Wi-Fi — agent `:5005` aussi (orch préfère `.77`) |
| `.77` | `PORTABLE-SDS` (Ethernet) | `00:50:B6:B1:C6:80` | bail statique | **OK** | Ethernet **préféré** ; `desktop_target=portable` |
| `.14` | Freebox Player POP | `DC:00:B0:63:62:7F` | bail | OK (hors projet) | |
| `.22` | `my-Cam` | `D8:EB:97:D7:8D:A4` | bail | OK (hors projet) | |
| `.51` | `NAS_LBG` | `00:11:32:40:BE:2F` | bail | **OK** | Synology |
| `.100` | `lbg-web-100` (CT 100 @ `.201`) | `BC:24:11:88:E2:DD` | **statique Proxmox** | **OK** | Nom Freebox `LBG-Web-100` |
| `.110` | `ollama-110` (CT 110 @ `.201`) | `BC:24:11:6B:B8:54` | **statique Proxmox** | **OK** | Heavy LLM |
| `.111` | `ollama-light` / NUC Ollama 111 (CT 111 @ `.200`) | `BC:24:11:BF:8E:CA` | **statique Proxmox** | **OK** | Light LLM |
| `.140` | `lbg-backend` / VM-Backend (VM 140 @ `.201`) | `BC:24:11:20:7F:81` | guest `.140/24` | **OK** | Core Studio |
| `.141` | `lbg-executor` (CT 141 @ `.201`) | `BC:24:11:59:34:21` | **statique Proxmox** | **OK** | Freebox `lbg-Executor (141)` |
| `.142` | — (ex `lbg-hands`) | `BC:24:11:16:BE:5E` | — | **libéré** | CT détruit — Freebox nettoyé (2026-10-05) |
| `.143` | `lbg-omarchy` (VM 143 @ `.201`) | `BC:24:11:43:00:01` | **NM manuel** `.143/24` | **OK** | Freebox `lbg-omarchy (143)` — mains + éditeur |
| `.156` | `lbg-ops-watch` (CT 156 @ `.200`) | `BC:24:11:0C:D7:A7` | **statique Proxmox** | à ajouter | Uptime Kuma `:3001` + Karakeep `:3000` (webhooks 0-LLM → `.100`) |
| `.200` | `NUC PROXMOX` | `F4:4D:30:67:3F:07` | bail | **OK** | Hôte CT 111 / CT 156 |
| `.201` | `PowerEdge R720 - LAN1` | `C8:1F:66:BD:E4:3D` | bail | **OK** | ARP = `…:3D` (LAN1) |
| `.245` | `lbg-mmo-precu` / VM-MMORPG_PreCU (VM 245) | `00:0C:29:AC:34:C8` | guest `.245/24` | **OK** | PreCU lecture seule — souvent off ; badge bureau **Éteinte** |
| `.246` | `lbg-mmo-prime` / VM-MMORPG_Prime (VM 246) | `BC:24:11:E9:CF:8C` | guest `.246/24` | **OK** | Prime produit |
| `.251` | `TL-SG108E-SW` | `AC:15:A2:02:D0:1D` | bail | **OK** | Switch Garage |

**Plages / convention**

| Plage | Usage |
|-------|--------|
| `.1–.49` | Poste / IoT / Freebox (hors lab sauf `.10`) |
| `.50–.99` | Stockage / lab divers (`.51` NAS) |
| `.100–.149` | **Lab LBG** (front, LLM, core, agents, Omarchy) |
| `.150–.199` | Réserve / essais |
| `.200–.209` | Hyperviseurs Proxmox |
| `.210–.249` | Serveurs jeu / legacy VMware (`.245` PreCU · `.246` Prime) |
| `.250–.254` | Infra réseau (switch, Freebox) |

**Baux Freebox orphelins** encore listés : `.217` (VMWare Port2) — hors lab ; les anciens `.40` `.90` etc. semblent déjà retirés.

## Actif — remotes liés (hors Git monorepo)

| Chemin local | Rôle |
|--------------|------|
| `../Infographiste_IA` | Pipeline assets / LoRA |
| **Cockpit P03** (runtime) | Ops infra LAN — http://192.168.0.100:8093/pilot/#/cockpit (sources `_shelf/LBG_Project_03`) |
| **Orchestrateur UI / Compagnon** | SPA Vue chat produit — http://192.168.0.100:5174/ ; sources **`packages/cortex/compagnon_ui`** ; deploy `packages/cortex/infra/scripts/deploy_compagnon_100.sh` ; API `:3000` |
| **Compagnon Desktop** | Electron tray + avatar — `packages/compagnon-desktop` (poste `.10`) |

## Étagère

| Dépôt | Motif |
|-------|--------|
| `_shelf/LBG_Project_03` | Sources Cockpit / LangGraph — runtime actif sur `.100:8093` ; pas de nouvelles features majeures ici (lien depuis Pilot Ops) |

## Archive / legacy upstream

| Dépôt | Motif |
|-------|--------|
| `_archive/avatar_app` | Bac avatars web Three.js — gelé |
| `_archive/mmmorpg` | Pivot Core3 / sandbox WS gelée |
| `_archive/LBG_IA` | Sources SPA Orchestrateur Vue — runtime `:5174` en **redirect Pilot** (P3) ; API `:3000` active |
| `../LBG_IA_MMORPG` | **Upstream legacy** Cortex (avant extraction) |
| `../new_mmo` | **Upstream legacy** jeu (Core3 + historiques) |

### Composants gelés (ne pas réimporter)

`mmo_server`, `mmmorpg_server`, `web_client`, `pilot_web/mmo`, `lbg_client_godot` 3D phase 0, `avatar_app`.

---

## Matrice

```mermaid
flowchart LR
  subgraph studios["LBG_Studios"]
    CX["packages/cortex"]
    CD["packages/compagnon-desktop"]
    PH["packages/prime-hub"]
    PC["packages/prime-client"]
    LP["packages/launchpad"]
  end
  subgraph linked["Liés"]
    INFO["Infographiste_IA"]
    CK["Cockpit .100:8093"]
    COMP["Compagnon .100:5174"]
  end
  subgraph lan["LAN runtime"]
    H110["Ollama 110 heavy"]
    H111["Ollama 111 light"]
    H140["Core 140"]
    H141["Executor 141"]
    H143["Omarchy+mains 143"]
  end
  subgraph game["Serveurs jeu"]
    P246["Prime hub 246:8787"]
    P245["PreCU 245:8792 lab"]
  end
  subgraph arch["Archive"]
    AVA["avatar_app"]
    MMM["mmmorpg"]
    LIA["LBG_IA"]
  end
  subgraph legacy["Legacy"]
    MMO["LBG_IA_MMORPG"]
    NM["new_mmo"]
  end
  INFO --> PC
  CX -.->|"upstream"| MMO
  PC -.->|"upstream"| NM
  CX --> H140
  CX --> COMP
  CD --> COMP
  H140 --> H110
  H140 --> H111
  H140 --> H141
  H140 --> H143
  PH --> P246
  LP --> P246
  PC --> P246
```

| **`tools/studio_content_engine`** | Générateur autonome de vidéos courtes 9:16 (TikTok, YouTube Shorts, Reels) 100% local (Ollama + Piper TTS + Blender headless + FFmpeg) | `tools/studio_content_engine/README.md` |

---

## Jalons récents (O1 / O2 / O3)

| Date | Jalon | Où |
|------|--------|-----|
| 2026-12-27 | **Pipeline Anatomique VRM 1.0 (`*_StudioHD` / `*_AnatHD`), Physiologie & Orifices Interactifs** : `blender_anatomy_systems.py` (v6.3, 6 bases vérifiées `NONZERO=0`, symétrie `≤ 0,085 mm`), réparation alpha (`24/65` `*_hd.vrm`) & nettoyage sous-vêtements (`50/65`), peau PBR/unie, Web CAS `:8090` (orifices, rythme BPM, sonde 3D opaque `-4,5→+10,5 cm`, isolation os) + Godot `:8790` (`AnatomyCasPanel`, `AvatarPhysiologyController`, `SkinShaderManager`) | [`SPEC_MORPHOLOGIE_ANATOMIQUE_VRM.md`](SPEC_MORPHOLOGIE_ANATOMIQUE_VRM.md) · `tools/studio_content_engine/` · `packages/avatar-studio-godot/` |
| 2026-12-23 | **Synergie Gemini + Claude Code (Option C)** : pont lecture seule `tools/gemini_bridge.py` (API/CLI/fallback `agy` + `yt-dlp`), outil Gladys `gemini_assist` LIVE CT `.100` (`package_sha=3e799f8b07bbe830…`), serveur MCP `gemini-lbg` pour Claude Code interactif (0 surcharge `.110`) | [`GEMINI_CLAUDE_SYNERGY.md`](GEMINI_CLAUDE_SYNERGY.md) · `tools/gemini_bridge.py` · `tools/gemini_mcp_server.py` |
| 2026-12-02 | **Usine Packs Boutique 3D CC0 & Cron Bi-Hebdo** : `pack_launch_builder.py`, 15 pièces kitbash + 6 bases VRoid CC0, `build_avatar_shop_pack` Gladys, CLI `butler` itch.io, file promo auto Shorts/TikTok (`_promo_publish_queue.json`) | [`AVATAR_STUDIO_BOUTIQUE_3D.md`](AVATAR_STUDIO_BOUTIQUE_3D.md) · `tools/studio_content_engine/` |
| 2026-12-01 | **Mode Turbo GPU opportuniste (`.10` RTX 3060)** + circuit-breaker 120 s + fallback H24 `.111`/`.110:8085` (62,8 tok/s sur `gemma-4-abliterated:E4b-qat`, ×11 vs CPU) | [`local_llm_route_matrix.md`](../packages/cortex/docs/local_llm_route_matrix.md) · `server_overlay/` |
| 2026-12-01 | **Avatar Studio CAS v3 (`.143:8090`) & Mocap 3D 49 bones (`RTMW3D-x`)** : éditeur WebGL VRM, Blender 5.2 + MPFB2 + Remix/Kitbash, `video_to_vrma.py` | [`AVATAR_STUDIO_BOUTIQUE_3D.md`](AVATAR_STUDIO_BOUTIQUE_3D.md) · `tools/studio_content_engine/` |
| 2026-11-10 | **Studio Content Engine (0€)** : Pipeline autonome vidéo courte verticale 9:16, lip-sync audio RMS, poses Blender 3D, sous-titres ASS, connecteurs TikTok / YouTube | `tools/studio_content_engine/` · [`SESSION_EN_COURS.md`](SESSION_EN_COURS.md) |
| 2026-10-14 | Canon **O1 Compagnon / O2 MMO banc / O3 Joueurs IA** + règle mutations dures | [`OBJECTIVES.md`](../OBJECTIVES.md) · [`PRIORITES_ACTUELLES.md`](PRIORITES_ACTUELLES.md) |
| 2026-10-14 | **D8** avatar bridge Desktop (SSE `:8765` · VRM overlay · contrat events v1) | [`FOCUS_COMPAGNON.md`](FOCUS_COMPAGNON.md) · [`avatar_presence_events_v1.md`](../packages/cortex/docs/avatar_presence_events_v1.md) |
| 2026-10-13 | Canon docs : autorité joueur `:8787` · packages `prime-hub` / `compagnon-desktop` au registre | ce fichier · [`RESTAURATION_PRODUIT.md`](RESTAURATION_PRODUIT.md) |
| 2026-10-14 | Greffes Mods→Compagnon : Agents live · bus Team · routeur L1/L2 live `:5174` | [`FOCUS_COMPAGNON.md`](FOCUS_COMPAGNON.md) · `compagnon_ui` |
| 2026-10-14 | Unification `LBG_PRIME_CLIENT_ROOT` Studios · toasts HUD · O-DOC-2 clos · plateau polish O2 | [`SESSION_EN_COURS.md`](SESSION_EN_COURS.md) · [`SUJETS_OUVERTS.md`](SUJETS_OUVERTS.md) |
| 2026-10-13 | Clôture backlog nominal (ops/veille/IDE/campus) · smoke LAN 24 OK | [`SESSION_EN_COURS.md`](SESSION_EN_COURS.md) · [`SUJETS_OUVERTS.md`](SUJETS_OUVERTS.md) |
| 2026-10-12 | Plan évolutions 10/10 DONE · World Stream + mémoire relationnelle · feeling Compagnon | [`suivi/PLAN_EVOLUTIONS_STATUS.md`](suivi/PLAN_EVOLUTIONS_STATUS.md) |
| 2026-10-11 | Navmesh `NavigationServer3D` live · L3 smoke LAN `days_ok=3/3` | [`RUNTIME_GODOT.md`](RUNTIME_GODOT.md) |
| 2026-10-07 | **P6 G5+** `prime-hub` live · Core3/spike Python OFF chemin joueur | ADR 0026 · [`RUNTIME_GODOT.md`](RUNTIME_GODOT.md) |
| 2026-08-24 | Recentrage wahou : aboutis archivés, pari 30 s Lost Heaven, mission Team L1 | [`FOCUS_WAHOU.md`](FOCUS_WAHOU.md) |
| 2026-08-18 | Pilot : modules ES + Vite, Three.js npm (`three@0.128`), import map uvicorn | `packages/cortex/pilot_web` |
| 2026-08-18 | Orchestrateur démarrable sans legacy : stub local `hybrid_proactive_agent` | `packages/cortex/orchestrator` |
| 2026-08-18 | Backend : `pydantic-settings`, `response_model` Pilot, `trace_id` E2E | `packages/cortex/backend` |
| 2026-09-20 | LLM secours free (Groq/OpenRouter) + comparatif Colab/Kaggle + smoke notebooks | `packages/cortex/docs/reason_cloud_free_fallback.md` |
| 2026-09-21 | REASON ephemeral câblé sur `.140` + doc PoC Colab/Pinggy | `packages/cortex/docs/reason_ephemeral_colab.md` |
| 2026-09-22 | Laya System One (HTTP) : cascade intent + laya-serve `.111:8097` (LAB) | `packages/cortex/docs/laya_system_one.md` |
