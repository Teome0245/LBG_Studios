# Feuille de route — Simulation de vie, Mobilité & Évolution sociétale (`prime-hub`)

**Source de vérité** : ce fichier · runtime : `packages/prime-hub` (`.246:8787`).  
**Règle canon** : toutes les règles d'économie, de démographie, de migration et de gouvernance restent **100 % déterministes en GDScript** (`OBJECTIVES.md`). Le LLM n'intervient que pour raconter, dialoguer et formuler les rumeurs.

---

## Calendrier de déploiement (intervalle 5 jours IRL)

| Palier | Date cible | Statut | Périmètre |
|---|---|---|---|
| **Palier 1 (J+0)** | **2026-12-26** | **En cours / Livré** | Planning universel par phase de vie (`child` / `apprentice` / `maturity` / `elder` dédoublé + loisir majoritaire) + Mobilité inter-villes entre les 8 colonies de Scrapaltaï (`HubIntercityMobility`) |
| **Palier 2 (J+5)** | **2026-12-31** | Planifié | Alignement serveur `hub_galaxy_planets.gd` & `hub_travel_shuttle.gd` sur les **5 mondes canon** (`Scrapaltaï`, `Arvandor`, `Khar'Zuun`, `Mor-Valoth`, `Terre-One`) + voyages inter-planètes de PNJ sur rotations réelles de navettes |
| **Palier 3 (J+10)** | **2027-01-05** | Planifié | Évolution sociétale émergente : stocks & prospérité par colonie, paliers *avant-poste → bourg → cité*, décisions périodiques des offices d'Anciens, chronique historique persistée SQLite |

---

## Palier 1 — 2026-12-26 (J+0)

### 1. Planning universel par phase de vie (`hub_demographics.gd` + `hub_life.gd`)
- **4 phases canoniques** (`_stage_for_age`) :
  - `child` (`< 90 j`) : **jamais au travail**, alterne jeu/apprentissage (`child_play`, ~60 %) et repos (~40 %).
  - `apprentice` (`90..239 j`) & `maturity` (`240..959 j`) : planning actif complet pondéré par l'heure du jour (`06h–20h` ≈ 60 % travail / 25 % loisir / 15 % repos ; nuit ≈ 15 % travail / 20 % loisir / 65 % repos).
  - `elder` (`>= 960 j`, retraite/mort naturelle à `1200 j`) : **dédoublé automatiquement par un binôme actif** (`understudy_npc_id` ↔ `mentor_npc_id`, priorité même colonie & même rôle) et basculé sur un **temps loisir majoritaire** (~65 % loisir/transmission, ~25 % repos, ~10 % supervision légère).
- **Pyramide des âges réaliste** : nouveaux colons répartis déterministement (~10 % `child`, 20 % `apprentice`, 58 % `maturity`, 12 % `elder`). Migration douce sur bases SQLite existantes (promotion déterministe de ~10 % des résidents non-ancres en aînés fondateurs si aucun présent après J300).
- **Rétrocompatibilité** : les 31 PNJ historiques (`triplons.json`) et la caravane (`hub_caravan.gd`) conservent leurs règles dédiées.

### 2. Mobilité inter-villes Scrapaltaï (`hub_intercity_mobility.gd`)
- **Graphe des 8 colonies** issu de `HubTrails.COLONY_LINKS` + `HubDemographics.SETTLEMENT_ANCHORS` (BFS plus court chemin).
- **Quota léger** : `MAX_ACTIVE_TRAVELERS = 16` PNJ actifs (non-ancres, non-triplons, non-caravane), vitesses `12..18 m/s`.
- **Types de trajets** : `trade_run`, `courier`, `seasonal_migration` (appelle `relocate_colonist` + persiste en SQLite), `patrol`.
- **Effets monde** : trace réelle dans `HubTrails` tous les `25 m`, dépôt d'une rumeur dans `HubWiki` à l'arrivée.
- **Observabilité** : champs `life.by_stage`, `life.residents_scheduled`, `life.elder_mentored`, `mobility` dans `/healthz` et `/v1/world/demographics`, route détaillée `GET /v1/world/mobility`.

---

## Palier 2 — 2026-12-31 (J+5 IRL) — À venir
- Remplacer les anciens noms SWG (`Tatooine/Naboo/Endor/Dathomir/Corellia`) dans `hub_galaxy_planets.gd` et `hub_travel_shuttle.gd` par les 5 mondes canon (`Scrapaltaï`, `Arvandor`, `Khar'Zuun`, `Mor-Valoth`, `Terre-One`).
- Embarquer des PNJ (diplomates, négociants, colons) sur les rotations de navettes réelles (`boarding → takeoff → in_orbit → landing`).
- Séjour macro hors-monde puis retour avec rumeurs et cargaisons inter-planétaires.

---

## Palier 3 — 2027-01-05 (J+10 IRL) — À venir
- Stocks locaux par colonie (eau, ferraille, vivres, énergie) alimentés par la production résidente et les flux inter-villes/planètes.
- Croissance asymétrique (*avant-poste → bourg → cité*) débloquant de nouveaux bâtiments dans `hub_urbanism.gd` et orientant les migrations.
- Décisions périodiques déterministes des offices d'Anciens (taxes caravanes, défense vs commerce, festivals, alliances/rivalités) + chronique historique SQLite consultable en jeu et résumée par Lia.
