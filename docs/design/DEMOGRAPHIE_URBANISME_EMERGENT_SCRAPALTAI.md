# Démographie Planétaire & Urbanisme Émergent de Scrapaltaï

**Date** : 2026-11-26  
**Auteurs** : Équipe LBG Studios & Antigravity  
**Statut** : Canon O2/O3 — Conception & Feuille de Route  
**Alignement** : Règle d'or LBG (`OBJECTIVES.md`), `METHODOLOGIE_DEV_SOLO_MMO_PRIME.md`.

---

## 1. Distinction Fondamentale : Joueurs IA (O3) vs PNJ Résidents (O2)

Une clarification essentielle régit l'écosystème de simulation :

- **Les 10 Bots Joueurs IA (O3)** :
  - **Ce sont des joueurs** : ils ont un compte, un inventaire joueur, une présence volatile (`login`/`logout`), et des objectifs de session (chasser, progresser dans l'arbre SWG, commercer avec des humains, quitter le jeu).
  - Ils ne sont **pas des résidents fixes** et ne font pas partie du recensement urbain des colonies.
- **Les PNJ Résidents (O2)** :
  - **Ce sont les citoyens permanents de la planète Scrapaltaï**.
  - Ils incarnent le tissu social, commercial, agricole et artisanal des villes, villages et avant-postes.
  - Ils ne déconnectent pas : ils dorment, travaillent, patrouillent, bâtissent, voyagent en caravane et vieillissent dans le monde.

---

## 2. Démographie Cible & Plafond Initial à 600 PNJ

### Calendrier en « Temps de Jeu » (Dilatation Circadienne $\times 16$)
Le monde de Scrapaltaï tourne avec une accélération de simulation calibrée :  
$$\mathbf{1\text{ jour en jeu (24h in-game)}} = \mathbf{90\text{ minutes réelles (1h 30 min)}} \quad (\text{soit } 16\text{ jours de jeu par jour IRL})$$

Les étapes de croissance démographique sont indexées sur les **jours de jeu** (`game_day`), permettant une progression organique et dynamique :

| Phase | Période en Jeu | Durée Réelle IRL ($\times 16$) | Population Cible | Périmètre & Colonies |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 1 (Pilote)** | **14 jours de jeu** (2 semaines in-game) | **21 heures réelles** | **10 PNJ** | Les 10 PNJ pilotes de Lost Heaven (La Perle, clinique, atelier, missions). |
| **Phase 2** | **+7 jours de jeu** (1 semaine in-game) | **+10h 30 min réelles** | **20 PNJ** | Expansion vers l'Oasis du Ksar Nomade, les mines d'Anchor-Ridge et fermes d'humidité. |
| **Phase 3** | **+7 jours de jeu** (1 semaine in-game) | **+10h 30 min réelles** | **30 PNJ** | Artisans, artistes de scène, ferrailleurs Jawas et milice de Mos Eisley. |
| **Phase 4 (Continue)** | **+112 jours de jeu / semaine réelle** | **7 jours réels** | **+50 PNJ/semaine** | Croissance graduelle après le palier initial de 300. |
| **Plafond démographique** | Jusqu'à 6 semaines de croissance après le palier 300 | 6 semaines réelles | **600 PNJ actifs maximum** | Pas de nouvelle génération lorsque la population cible est pleine ; une place libérée peut être remplacée. |
| **Jalon Cycle de Vie** | **Jour 189 de jeu** | ~11,8 jours réels depuis J1 | **300 PNJ** | Activation du cycle de vie, indépendante de la croissance ultérieure vers 600. |

Le calendrier de croissance commence au premier sync après le déploiement de cette règle et son jour de départ est persisté dans `meta` SQLite. Le plafond de 600 porte sur les PNJ résidents, pas les joueurs IA ; les PNJ au repos restent comptés. Un décès — y compris la vieillesse naturelle des résidents persistés au-delà de 1 200 jours de jeu — ou un départ explicite libère un slot et désactive la ligne dans `world_colonists` ; la génération peut ensuite produire un remplaçant, sans dépasser la cible hebdomadaire ni le plafond. Les quatre titulaires d'ancrage et leurs successeurs élus restent protégés.

`GET /healthz` et `GET /v1/world/demographics` exposent `active_npcs`, `target_npcs`, `population_cap`, `growth_start_game_day`, `growth_rate_game_days` et `growth_rate_npcs_per_period`.

### Mesure de charge requise pour monter au-delà de 300
1. **Tick LOD (Level of Detail)** :
   - Un PNJ situé à l'autre bout de la planète (ex: mine d'Anchor-Ridge) sans joueur humain à proximité ne simule pas de physique 3D à 60 Hz.
   - Les PNJ éloignés sont mis à jour à basse fréquence (environ une fois par seconde au tick actuel), tandis que les PNJ proches restent mis à jour à chaque tick.
   - Seuls les PNJ dans la sphère d'action immédiate des joueurs sont interpolés en temps réel.
2. **Frugalité Mémoire** :
   - L'estimation historique de **15 à 20 Mo pour 300 PNJ** n'est pas un benchmark et ne permet pas de déduire le coût à 600.
   - Le plafond logiciel de 600 est une limite de population, pas une garantie de capacité matérielle. Avant de le remplir, mesurer RAM, CPU et durée des ticks à 300, 400, 500 puis 600 PNJ.

---

## 3. Urbanisme Émergent : Les PNJ Façonnent le Monde (Règle d'Or 0 € Triche)

Les PNJ ne sont pas de simples statues de dialogue : ils construisent et transforment Scrapaltaï.  
**Règle d'or d'acier : ZÉRO ressource créée par hallucination LLM.**

```mermaid
flowchart TD
    subgraph Boucle_Deterministe_Godot_SQLite [Moteur Godot 4.6 & SQLite]
        MAT[Récolte ou Troc : Ferraille, Silice, Eau, Duracier] --> RECIPE[Apprentissage Recette / Blueprint SWG]
        RECIPE --> CHECK{Ressources Suffisantes en Stock ?}
        CHECK -- Non --> WAIT[Continuer le Troc ou la Récolte]
        CHECK -- Oui --> BUILD[Érection de la Structure: deploy_structure]
        BUILD --> MAINT[Prélèvement Quotidien de Maintenance]
    end

    subgraph LLM_Stanford_Generative [Cerveau Stanford Local]
        MEMORY[Memory Stream: Pénurie d'eau / Besoin d'abri] --> REFLECT[Réflexion d'ordre supérieur]
        REFLECT --> INTENT[Intention: Ériger un camp ou un atelier]
        INTENT -.->|Soumet l'action au Moteur| CHECK
    end
```

### Types de Constructions :
1. **Structures Éphémères (Nomades & Éclaireurs)** :
   - Feux de camp, tentes en toile de dune, balises de chemin.
   - *Règle de decay* : disparaissent au bout de 48h à 72h si non entretenues.
2. **Structures Pérennes (Artisans & Colons)** :
   - Dômes d'argile adobe, ateliers d'assemblage mécatronique, échoppes de troc, extracteurs d'humidité (*vaporateurs GX-8*).
   - *Règle de maintenance* : financées par les bénéfices réels du PNJ sur ses ventes aux joueurs et aux bots. Si la caisse est vide, le bâtiment s'érode sous le vent de sable.
3. **Pistes & Routes Procédurales** :
   - Plus les PNJ et caravanes empruntent un tracé entre deux avant-postes (`hub_paths.gd`), plus la densité de passage tasse le sable. Une piste praticable se dessine naturellement dans le paysage.

---

## 4. Jalon Majeur : Le Cycle de Vie Complet, Dynasties & Réincarnation (Palier 300 PNJ)

Dès que la population atteint son seuil d'équilibre démographique planétaire (~300 PNJ, prévu vers le Jour 189 in-game / ~11,8 jours réels), le système active le **Cycle de Vie Dynamique** pérennisé dans la table SQLite `npc_lifecycle` :

### 4.1. Espérance de Vie Moyenne & Stades Circadiens
- **Espérance de Vie Moyenne** : **1440 jours in-game** (~90 jours réels / ~3 mois IRL).
- **Titulaires des fonctions d'ancrage** : Jax Moro, Capitaine Vael, Soren et Nadir ont une longévité de **11 520 jours in-game** (8 × 1 440, soit ~720 jours réels à ×16). Cette longévité suit la fonction : l'élu qui prend la relève en bénéficie à son tour.
- **Dernier quart de fonction** : à **8 640 jours** (75 % de la durée), le système désigne déterministement un élu parmi les PNJ actifs de sa colonie, en privilégiant le rôle correspondant. L'élu porte le titre « élu — mentorat » pendant la période partagée. À 11 520 jours, il devient titulaire, reçoit l'âge de départ d'un nouveau cycle de fonction et le prédécesseur devient ancien titulaire.
- **Titres canoniques** : Jax Moro — **Le Barman** ; Vael — **Commandant de la Milice** ; Soren — **Maître Mécanicien** ; Nadir conserve **Ancien**.
- Les quatre fonctions sont persistées dans SQLite (`anchor_offices`), y compris le titulaire, l'élu, le mentorat et les jours de transition. Au redémarrage, les titres et l'âge de fonction sont réappliqués aux entités.
- **Les 3 Stades de Vie** :
  1. *Apprenti & Formé (`apprentice`)* : Jours 0 à 240 in-game (~15 jours réels). Le jeune citoyen suit un mentor, apprend les métiers et les blueprints SWG.
  2. *Maturité & Maîtrise (`maturity`)* : Jours 240 à 1120 in-game (~55 jours réels). Exploitation active d'ateliers, fermes d'humidité, comptoirs ou patrouilles.
  3. *Aîné & Sagesse (`elder`)* : Jours 1120 à 1440 in-game (~20 jours réels). Retrait de l'artisanat lourd, fréquentation de La Perle, transmission des savoirs et contes.

### 4.2. Mortalité Réelle & Causes de Décès
- *Mort Naturelle de Vieillesse* : Fin de cycle paisible au-delà de 75 jours IRL (~1200 jours in-game).
- *Aléas et Cataclysmes du Désert* : Tempêtes de sable cataclysmiques (`sandstorm`), attaques de meutes de bêtes (Krayt/chacals), pénurie prolongée d'eau ou effondrement minier.
- *Morts Violentes / Combats* : PNJ tué lors d'une rixe ou d'un conflit par un autre PNJ ou par un joueur humain (règlements de compte, trahisons, embuscades).

### 4.3. Naissances, Dynasties & Flux Migratoire
- *Naissances locales (Dynasties)* : Familles établies dans les fermes et maisons en adobe ; transmission du nom de lignée (`lineage_id`) et incrément de génération (`generation`).
- *Navettes de Colons* : Débarquements réguliers au Starport de Lost Heaven tous les **112 jours in-game** (~7 jours réels) pour apporter du sang neuf, de nouveaux colons et des technologies rares.

### 4.4. Transmission Déterministe d'Héritage
- *Transmission des biens physiques* : L'atelier, les outils et les stocks de ferraille sont légués à l'apprenti désigné (`heir_npc_id`).
- *Héritage des secrets de fabrication* : Les plans de craft et 50% de la réputation de faction sont automatiquement transférés.
- *Transmission Mnésique (Le Maître à l'Élève)* : 70% des réflexions et mémoires clés sont injectées dans le Memory Stream de l'apprenti avec la mention :
  > *« Enseignement hérité de [Maître] : [Réflexion clé] »*

### 4.5. Réincarnation Cyber-Mnésique (« Ghost Core » de Scrapaltaï)
- *Le Noyau Mnésique Scellé* : Au décès, le flux Stanford du PNJ est archivé sous un identifiant unique `ghost_[npc_id]_[jour]`.
- *Réceptacles de Réincarnation* : Ce Ghost Core peut être réactivé dans un clone de colon, un droïde protocolaire ou un vagabond amnésique.
- *Rétention Mémorielle & Entropie (70%)* : L'hôte conserve **70% des réflexions antérieures** sous forme de réminiscences :
  > *« Réminiscence d'une vie antérieure (Ghost Core [Défunt]) : [Souvenir d'acier/dunes] »*
- *Légère dérive de personnalité* : Trait plus froid, nostalgie du désert et fragments de quêtes inachevées.

---

## 5. Observabilité Live : Suivi sur Pilot Topologie (`http://192.168.0.140:8080/#/topology`)

L'évolution de la population et des bâtisses sera visible directement depuis le panneau **Pilot Topologie** :
- **Compteur Démographique Live** : nombre de résidents actifs par colonie (Lost Heaven, Mos Eisley, Zalem, Ksar, Anchor-Ridge).
- **Cartographie des Chantiers** : nouvelles tentes, ateliers et routes en cours d'érection.
- **Journal des Réflexions Stanford** : les 10 dernières pensées d'ordre supérieur ayant déclenché un projet de construction ou une alliance.

## 6. Implémentation prime-hub

Le runtime Godot expose les compteurs démographiques dans `GET /healthz` et `GET /v1/world/demographics`. Les réponses incluent la population active et cible, la répartition par colonie, l'état du cycle de vie, les fonctions d'ancrage et les indicateurs urbanisme/pistes. `GET /v1/world/urbanism` et `GET /v1/world/trails` donnent les détails dédiés.

Les élus sont persistés avec leur fonction afin que le mentorat et la succession survivent aux redémarrages. La migration SQLite ajoute les colonnes manquantes aux bases existantes. Selftests ciblés : `demographics_selftest.gd`, `urbanism_selftest.gd` et `trails_selftest.gd`.

État vérifié sur le hub live : 310 résidents recensés au jour de jeu 211, répartis sur huit colonies, cycle de vie actif et quatre fonctions d'ancrage configurées. La croissance est ancrée à 310 au jour 211 ; la première hausse de cible de 50 est attendue au jour 323. La rotation des titulaires ne commence qu'au jour 8 640 de leur cycle de fonction.
