# Handoff Claude Code — `prime-hub` : Démographie 300 PNJ, Urbanisme Émergent & Routes Procédurales

**Cible** : `packages/prime-hub/` (runtime Godot 4.6 headless `.246:8787`, **O2 MMO**).  
**Référence design** : `docs/design/DEMOGRAPHIE_URBANISME_EMERGENT_SCRAPALTAI.md` + `packages/prime-hub/data/life/generative_cohorts.json`.  
**Règles strictes** :
- **Budget contexte 32k** (`.110:8085`) : ne **jamais** lire `hub_http.gd` (82 Ko), `npc_registry.json` (60 Ko) ni `hub_sim.gd` (36 Ko) en entier — utiliser `Grep` + `Read` ciblé (`offset`/`limit`, max 80 lignes par lecture).
  - Schéma déjà connu de `data/npc_registry.json` (ne pas le lire !) : `{"schema_version": 1, "npcs": [{"id": "npc:...", "name": "...", "role": "guard|...", "race_id": "race:...", "zone": "Lost Heaven — ...", "faction": "..."}]}` (71 entrées).
  - Schéma déjà connu de `data/life/generative_cohorts.json` : `active_phase`, `demographic_target: 300`, `growth_rate_game_days: 7`, `growth_rate_npcs_per_period: 10`, `phases["4"].settlements` (8 colonies : `lost_heaven`, `mos_eisley`, `outpost_zalem`, `outpost_ksar`, `anchor_ridge`, `moisture_farm`, `canyon_camp`, `nomad_red_wind`), `life_cycle_milestone` (`anchor_npcs_exempt_from_random_death`: 4 ancres), `urbanism_and_construction_rules` (`ephemeral`: `camp_fire`, `nomad_tent`, `trail_marker`; `permanent`: `adobe_house`, `craft_workshop`, `merchant_stall`, `harvester_outpost`; `maintenance_decay_hours_in_game: 72`).
- **Zéro mutation LLM libre** sur économie / constructions / inventaire (`OBJECTIVES.md`) : toute construction passe par une vérification déterministe (ressources/crédits/blueprint) + SQLite.
- **Uniquement `packages/prime-hub/`** (pas Core3, pas de spike Python, pas de legacy).
- **Exécuter la CI après chaque lot** : `bash tools/ci_godot_headless.sh`.
- **Ne pas déployer sur `.246` automatiquement** : s'arrêter une fois la CI verte et livrer le récap + commande de déploiement (`packages/cortex/infra/scripts/deploy_prime_hub_246.sh`).

---

## Diagnostic déjà établi (ne pas refaire)

Aujourd'hui sur `.246:8787` (Jour in-game `164`, `time_dilation = 16.0`) :
1. `hub_generative_memory.gd` avance `active_phase` jusqu'à `4` (`advance_phase_by_day`), mais cela ne contrôle que la mémoire Stanford — **aucun PNJ supplémentaire n'est spawné**.
2. `hub_sim.gd:_ensure_hub_npcs()` (lignes ~462–507) ne spawn que les **31 PNJ** de `life/triplons.json` + **8 PNJ** fixes (`HUB_NPCS`) = **39 PNJ constants**.
3. `data/npc_registry.json` contient déjà **71 PNJ** sur plusieurs colonies (`lost_heaven`, `outpost_zalem`, `outpost_ksar`, `anchor_ridge`, `moisture_farm`, `canyon_camp`, `nomad_red_wind`, `mos_eisley`), mais les ~32 autres ne sont jamais instanciés, et le pool dynamique jusqu'à **300 PNJ** (`generative_cohorts.json`) n'existe pas.
4. `hub_housing_cities.gd:deploy_structure()` n'est appelé que par les bots joueurs IA (`hub_bot_autonomy.gd:859`), jamais par les PNJ résidents.
5. Aucun module de **pistes/routes procédurales** tracées par le passage des PNJ/caravanes n'existe encore (`hub_paths.gd` est uniquement un helper de chemins fichiers JSON).

---

## Plan en 3 lots atomiques (faire dans l'ordre, valider CI entre chaque lot)

### Lot 1 — Démographie planétaire 71 → 300 PNJ + Tick LOD + Cycle de vie
- **Créer** `packages/prime-hub/scripts/hub_demographics.gd` (`class_name HubDemographics`, `extends RefCounted`) :
  - Lit `data/life/generative_cohorts.json`, `data/npc_registry.json` et `data/scrapaltai_zones.json`.
  - Calcule la cible courante selon `game_day` (`Phase 1: 10`, `Phase 2: 20`, `Phase 3: 30`, `Phase 4: min(300, 30 + int((game_day - 28) / 7) * 10)` — donc au J164 ≈ 220 PNJ, au J189 = 300 PNJ).
  - Spawne d'abord les PNJ manquants de `npc_registry.json` (71 au total), puis complète jusqu'à la cible avec des citoyens procéduraux déterministes (`npc:colonist_001`…) répartis sur les 8 colonies (`settlements`) avec rôle (`artisan`, `fermier`, `prospecteur`, `garde`, `nomade`, `marchand`), `settlement_id`, et enregistrement dans `npc_lifecycle` (`hub_generative_memory.gd:register_npc_lifecycle`).
  - **Tick LOD obligatoire** : les PNJ hors rayon joueur actif (> 250 m d'un joueur connecté) ne tournent pas chaque tick physique — uniquement en basse fréquence (`lod_remote = true`, mise à jour horaire/cycle de travail) pour garder CPU/RAM bas.
  - À partir de J189 (ou population >= 300), active le tick journalier `npc_lifecycle` (vieillissement `apprentice -> maturity -> elder`, mortalité naturelle > 1200j hors 4 PNJ ancres, renouvellement/dynastie + navette colons tous les 112j).
  - Persiste la table/registre des colons générés dans SQLite (`hub_db.gd`) pour survivre aux redémarrages.
- **Brancher** dans `hub_sim.gd` (init + changement de jour `world_clock.game_day > old_day` + tick basse fréquence) et dans `/healthz` (`demographics: {active_npcs, target_npcs, by_settlement, phase, lifecycle_active}`).
- **Test** : créer `packages/prime-hub/tools/demographics_selftest.gd` (vérifie montée J1→J164→J189=300, répartition 8 colonies, LOD actif, persistance SQLite, 4 ancres protégées).

### Lot 2 — Urbanisme émergent PNJ (constructions déterministes)
- **Créer** `packages/prime-hub/scripts/hub_urbanism.gd` (ou étendre `hub_housing_cities.gd` proprement) :
  - Lit `urbanism_and_construction_rules` de `generative_cohorts.json` :
    - Éphémères : `camp_fire`, `nomad_tent`, `trail_marker` (decay 72h in-game sans entretien).
    - Pérennes : `adobe_house`, `craft_workshop`, `merchant_stall`, `harvester_outpost` (vérification déterministe de ressources/crédits cumulés par le travail du PNJ — **zéro ressource hallucinée**).
  - À chaque journée in-game (ou palier de population par colonie), les PNJ éligibles avec stock/crédits suffisants appellent `housing_cities.deploy_structure(...)` près de leur colonie (espacement anti-chevauchement respecté) et paient la maintenance.
  - Persister les structures déployées dans SQLite (`hub_db.gd` : table `world_structures`) pour qu'elles survivent au redémarrage de `.246`.
- **Exposer** en lecture sur `hub_http.gd` : `GET /v1/world/urbanism` (structures par colonie, types, propriétaires, état maintenance).
- **Test** : ajouter une assertion dans `packages/prime-hub/tools/demographics_selftest.gd` (ou `urbanism_selftest.gd`) vérifiant la construction déterministe, le refus si stock insuffisant, le decay 72h des structures éphémères, et la persistance SQLite.

### Lot 3 — Routes & Pistes procédurales tracées par le passage
- **Créer** `packages/prime-hub/scripts/hub_trails.gd` (`class_name HubTrails`, `extends RefCounted`) :
  - Enregistre le passage des PNJ, caravanes (`hub_caravan.gd`) et bots sur une grille spatiale grossière (cellules 25 m × 25 m ou segments entre colonies/POIs).
  - Incrémente `wear` (tassement du sable) à chaque traversée, avec léger `decay` lors des tempêtes de sable (`event:lh_sandstorm`).
  - Classe automatiquement les tronçons : `unmarked` (< 10), `footpath` (10–49), `caravan_track` (50–199), `packed_road` (>= 200).
  - Initialise/amorce les axes historiques entre les 8 colonies selon l'âge du monde (`game_day`) + persistance SQLite (`world_trails`).
- **Exposer** sur `hub_http.gd` :
  - `GET /v1/world/trails` (segments/cellules actifs avec niveau de tassement et coordonnées XZ, prêt pour `prime-client` et Pilot Topologie).
  - `GET /v1/world/demographics` (résumé unifié population par colonie + structures + pistes).
- **Test** : compléter le selftest (incrément passage → transition `footpath` → `packed_road`, érosion tempête, persistance SQLite, format JSON `/v1/world/trails`).

---

## Critères de fin (DoD)
1. `bash tools/ci_godot_headless.sh` → **100 % PASS** (tous les anciens selftests + nouveaux selftests).
2. `git status` propre (pas de fichiers `.sqlite3` / temporaires modifiés dans `packages/prime-hub/data/`).
3. Mettre à jour `docs/SESSION_EN_COURS.md` avec les fichiers modifiés et résultats CI.
4. Ne pas déployer `.246` sans feu vert ; indiquer la commande prête : `bash packages/cortex/infra/scripts/deploy_prime_hub_246.sh`.
