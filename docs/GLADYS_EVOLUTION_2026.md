# Gladys Evolution 2026 — Manuel d'Exploitation & Architecture

> **Auteurs** : Teome & Antigravity (Superviseur) — Organisme LBG Studios  
> **Date** : 2026-12-06  
> **Statut** : Opérationnel & Validé CI (154 tests Cortex backend)

Ce document formalise les 4 nouvelles capacités majeures intégrées à **Gladys** (l'organisme cybernétique global de LBG Studios) et à son incarnation **Lia**, ainsi que les outils de production vocale pour le MMO **Scrapaltai / Lost Heaven** (`prime-client` / `prime-hub`).

---

## 1. Vue d'Ensemble des 4 Piliers

```mermaid
flowchart TD
    G["Organisme Gladys (Cortex .140 / .143)"]
    
    subgraph P1["Pilier 1 : Recherche Souveraine"]
        S["SearXNG Local (:8888)"] -->|"gladys_web_search.py"| G
    end

    subgraph P2["Pilier 2 : Cerveau & Code Mode"]
        CM["Code Mode Exec (:tools/gladys_code_mode.py)"] --> G
        AST["Cartographie AST & Blast Radius"] --> CM
    end

    subgraph P3["Pilier 3 : Doublage Vocal MMO & Lia"]
        VB["Gladys Voice Baker (edge-tts + ffmpeg DSP)"] -->|"OGG Vorbis <50Ko"| PC["prime-client / Godot 4.6"]
    end

    subgraph P4["Pilier 4 : Sécurité & Swarm"]
        DA["Devil's Advocate (Contradicteur HITL)"] -->|"Garde-fous mutations"| G
    end
```

---

## 2. Pilier 1 : Recherche Web Souveraine (0 € Cloud)

Gladys et Lia disposent d'un accès au Web mondial sans dépendre d'abonnements tiers ni d'API propriétaires (Tavily, Serper, etc.).

* **Service Docker** : `gladys-searxng` conteneurisé sur `.143:8888`.
* **Empreinte** : ~140 Mo RAM, 0 % CPU au repos.
* **Pilotage** :
  ```bash
  # Démarrage / Arrêt
  packages/cortex/infra/scripts/start_searxng.sh
  packages/cortex/infra/scripts/stop_searxng.sh
  ```
* **Skill Gladys** : `packages/cortex/skills/gladys-web-search/`
* **Exemple CLI** :
  ```bash
  python3 tools/gladys_web_search.py "Dernières actualités Godot 4.6" --limit 3
  ```

---

## 3. Pilier 2 : Code Mode & Cartographie AST

Inspiré du **Programmatic Tool Calling** : au lieu d'effectuer 10 allers-retours MCP lents et coûteux en contexte, Gladys génère un script Python compact orchestrant ses sondes, lectures et recherches en une seule passe.

* **Exécuteur Code Mode** : [`tools/gladys_code_mode.py`](file:///home/lbg/Projets/LBG_Studios/tools/gladys_code_mode.py)
* **Primitives Namespace `gladys`** :
  * `gladys.search(query, limit)` : Recherche Web via SearXNG.
  * `gladys.probe(host, port)` : Test TCP direct d'un port LAN.
  * `gladys.probe_topology()` : Sonde en 1 passe les 6 machines/services LAN.
  * `gladys.blast_radius(target)` : Calcule le rayon d'impact d'une modification.
  * `gladys.read_text(relative_path)` : Lecture sécurisée d'un fichier du repo.
* **Moteur AST & Blast Radius** : [`tools/gladys_code_ast.py`](file:///home/lbg/Projets/LBG_Studios/tools/gladys_code_ast.py)
  * Indexe 312 fichiers et 2 159 symboles pour cartographier le code et identifier les modules dépendants avant tout refactoring.
* **Skill Gladys** : `packages/cortex/skills/gladys-code-mode/`

---

## 4. Pilier 3 : Doublage Vocal des PNJ MMO & Incarnation Lia

Ce module permet de générer des voix personnalisées haute fidélité pour le MMO (`prime-client`) et pour Lia.

* **Générateur Vocal** : [`tools/gladys_npc_voice_baker.py`](file:///home/lbg/Projets/LBG_Studios/tools/gladys_npc_voice_baker.py)
* **Format produit** : Fichiers `.ogg` Vorbis ultra-légers (<50 Ko pour 8 secondes de dialogue) + manifests `.json` (durée, texte, sous-titres, chemin res:// Godot).
* **Catalogue d'Archétypes** :
  * `lia` : Voix officielle Vivienne Neural (chaleureuse, naturelle).
  * `tavernier` : Voix grave et posée (aubergiste / forgeron).
  * `merchant` : Voix dynamique et avenante (marchand ambulant).
  * `quest_giver` : Élocution claire et mystérieuse.
  * `droid_security` : Voix métallique filtrée DSP passe-bande radio.
  * `apprentice` : Voix vive d'apprenti ou éclaireur.
* **Dossier de sortie Godot** : `packages/prime-client/assets/audio/voices/`
* **Exemple CLI** :
  ```bash
  python3 tools/gladys_npc_voice_baker.py bake \
    --id "npc_forgeron_01" \
    --archetype "tavernier" \
    --text "Mon marteau ne s'arrête jamais, voyageur."
  ```

---

## 5. Pilier 4 : Agent Contradicteur (Devil's Advocate & HITL)

Inspiré du pattern de la salle de marché avec bot contradicteur dédié : avant qu'une action automatisée sensible ne soit exécutée par Gladys, le Contradicteur l'audite pour déceler les risques cachés.

* **Module** : [`tools/gladys_devils_advocate.py`](file:///home/lbg/Projets/LBG_Studios/tools/gladys_devils_advocate.py)
* **Garde-fous vérifiés** :
  1. Respect absolu de l'interdiction de mutations dures non arbitrées (combat, économie, craft, quêtes MMO).
  2. Alerte immédiate si un fichier critique cœur (`config.py`, `main.py`, `prime-hub/`) est touché.
  3. Vérification du Blast Radius AST.
  4. Formulation de questions critiques et exigence d'arbitrage HITL (Human-in-the-Loop) si risque élevé.
* **Skill Gladys** : `packages/cortex/skills/gladys-devils-advocate/`

---

## 7. Extension A : Connecteur d'APIs Publiques Gratuites (0€ Cloud)

Permet d'injecter des données réelles du monde sans clé d'API dans le briefing de Lia et la simulation météo de *Scrapaltai* :
* **Module** : [`tools/gladys_public_apis.py`](file:///home/lbg/Projets/LBG_Studios/tools/gladys_public_apis.py) & skill `gladys-public-apis`.
* **Flux intégrés** :
  * Météo Open-Meteo réelle et projection désertique de Tataouine pour Scrapaltai (`weather --city scrapaltai`).
  * Veille technique officielle Godot Engine RSS (`godot --limit 3`).
  * Télémétrie spatiale ISS en temps réel (`space`).

---

## 8. Extension B : Pipeline Vidéo Cinématique IA (RTX 3060 ComfyUI)

Orchestre la production d'animations vidéo haute fidélité pour Lia et les cinématiques du MMO :
* **Module** : [`tools/gladys_cinematic_pipeline.py`](file:///home/lbg/Projets/LBG_Studios/tools/gladys_cinematic_pipeline.py) & skill `gladys-cinematic-pipeline`.
* **Capacités** :
  * Sondage de la VRAM live sur `.10:8188` (12 Go RTX 3060, ~11.2 Go libres).
  * Soumission de workflows SVD-XT (25 frames en 4m42s) pour la création de teasers et cinématiques.

---

## 9. Extension D : Sentinelle CPU & Safe-Mode Sans GPU

Garantit la résilience de Gladys et Lia en cas de coupure des GPU ou d'indisponibilité des centres neuraux distants :
* **Module** : [`tools/gladys_cpu_sentinel.py`](file:///home/lbg/Projets/LBG_Studios/tools/gladys_cpu_sentinel.py) & skill `gladys-cpu-sentinel`.
* **Mécanique** :
  * Sonde les nœuds neuraux CPU/MoE `.110` (Qwen 30B MoE) et `.111` (0.8B).
  * Bascule automatique en Safe-Mode local déterministe (0.1 ms de latence) en cas de timeout réseau.

---

## 10. Répartition des Charges & Optimisation Proxmox (`lbgr720`)

Pour préserver la réactivité de la station de dev interactive (**VM 143**) :
* **VM 143 (`lbg-omarchy`)** : Sanctuarisée pour le développement interactif, l'IDE, la compilation et les tests.
* **CT 141 (`lbg-executor`)** : Dédié aux batchs lourds en tâche de fond (générations audio/musique, gros calculs d'embeddings).
* **VM 110 (`ollama-110`)** : Inférence LLM locale lourde (Qwen 30B / 14B).
* **VM 246 (`Prime`)** : Serveur de jeu Godot MMO headless (:8787).

---

## 11. Extensions 2026-12 (Veille & Pilotage 3D Temps Réel)

- **Code Mode dynamique & Compression CLI** :
  * [`tools/gladys_code_mode.py`](../tools/gladys_code_mode.py) (`probe_topology()` multi-nœuds, `glob_files()`, `grep_lines()`, `cli_anything()`, `studio_3d()`).
  * `search_tools`, `run_code_mode` et `compress_cli_output()` dans [`gladys_dev_tools.py`](../packages/cortex/compagnon_ui/server_overlay/gladys_dev_tools.py) + hydratation dynamique (`<= 14` outils) dans [`gladys_agent_loop.py`](../packages/cortex/compagnon_ui/server_overlay/gladys_agent_loop.py).
- **Usine Props 3D ComfyUI `.10:8188`** :
  * [`tools/gladys_3d_prop_pipeline.py`](../tools/gladys_3d_prop_pipeline.py) & skill [`gladys-3d-props`](../packages/cortex/skills/gladys-3d-props/SKILL.md) : `Hunyuan3D-2.1` natif (`0` custom node sur Python `3.11.9+cu118`) + template isolé `Direct3D-V3` (`VecShape + Direct3D-V3`) avec garde-fou licence interdisant `target=shop_cc0` (DINOv3 non-commercial).
  * Installeur 1-clic Windows `.10` : [`tools/comfyui_win10/INSTALL_3D_PROPS_MODELS.cmd`](../tools/comfyui_win10/INSTALL_3D_PROPS_MODELS.cmd).
- **LongForm Fact-Check SearXNG & Plan Visuel Hybride GPU** :
  * [`longform_script_builder.py`](../tools/studio_content_engine/longform_script_builder.py) & [`longform_bot.py`](../tools/studio_content_engine/longform_bot.py) : vérification factuelle SearXNG locale avec court-circuit offline + répartition hybride (`<= 5` plans héros Wan 2.2 + scènes Godot 3D + slides) dans `BROUILLON_A_VALIDER.md`.
- **Pont `CLI-Anything` isolé sur `.143`** :
  * [`tools/gladys_cli_anything.py`](../tools/gladys_cli_anything.py) & skill [`gladys-cli-anything`](../packages/cortex/skills/gladys-cli-anything/SKILL.md) : venv isolé `~/.local/share/lbg-cli-anything-venv` (`cli-hub 0.4.1`, `cli-anything-libreoffice` opérationnel), blocage des pipelines protégés (`blender`, `comfyui`).
- **Pilotage 3D temps réel `avatar-studio-godot` (`:8790`)** :
  * Serveur HTTP/JSON embarqué [`studio_remote_server.gd`](../packages/avatar-studio-godot/scripts/studio_remote_server.gd) + [`tools/gladys_avatar_studio_control.py`](../tools/gladys_avatar_studio_control.py) + outil `control_avatar_studio_3d` et skill [`gladys-avatar-studio-3d`](../packages/cortex/skills/gladys-avatar-studio-3d/SKILL.md).
