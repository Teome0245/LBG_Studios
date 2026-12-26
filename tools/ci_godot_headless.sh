#!/usr/bin/env bash
# tools/ci_godot_headless.sh — Runner de tests headless Godot pour prime-hub & prime-client
#
# Options :
#   (sans argument)        : Exécute la suite complète des 20 tests
#   --quick                : Exécute les 4 tests critiques (sim, nav, db, client modulaire) en <10s
#   --module <script_res>  : Exécute un seul selftest (ex. res://tools/sim_selftest.gd ou sim_selftest.gd)
#
# Aucun réseau LAN requis.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
PRIME_HUB_DIR="${REPO_ROOT}/packages/prime-hub"
PRIME_CLIENT_DIR="${REPO_ROOT}/packages/prime-client"

# Recherche du binaire Godot headless
GODOT_BIN="${GODOT_BIN:-}"
if [[ -z "${GODOT_BIN}" ]]; then
  if [[ -x "${PRIME_HUB_DIR}/tools/Godot_v4.6.3-stable_linux.x86_64" ]]; then
    GODOT_BIN="${PRIME_HUB_DIR}/tools/Godot_v4.6.3-stable_linux.x86_64"
  elif [[ -x "${PRIME_HUB_DIR}/tools/godot" ]]; then
    GODOT_BIN="${PRIME_HUB_DIR}/tools/godot"
  elif command -v godot >/dev/null 2>&1; then
    GODOT_BIN="$(command -v godot)"
  else
    echo "[-] ERREUR: Binaire Godot introuvable." >&2
    echo "    Spécifiez GODOT_BIN=/chemin/vers/godot ou installez Godot 4.6 headless." >&2
    exit 1
  fi
fi

MODE="full"
TARGET_MODULE=""

if [[ $# -gt 0 ]]; then
  case "$1" in
    --quick|-q)
      MODE="quick"
      ;;
    --module|-m)
      MODE="module"
      if [[ $# -lt 2 ]]; then
        echo "[-] ERREUR: --module requiert un nom de script (ex. sim_selftest.gd)" >&2
        exit 1
      fi
      TARGET_MODULE="$2"
      ;;
    --help|-h)
      echo "Usage: $0 [--quick | --module <nom_script> | --help]"
      exit 0
      ;;
    *)
      echo "[-] Option inconnue: $1" >&2
      exit 1
      ;;
  esac
fi

echo "============================================================"
echo "  CI Godot Headless — Mode: ${MODE} (Ticket 5.2 / Outillage)"
echo "  Binaire : ${GODOT_BIN}"
echo "============================================================"

START_TS=$(date +%s)
FAILED=0

run_test() {
  local name="$1"
  local script_res="$2"
  echo ""
  echo "--- [TEST] ${name} (${script_res}) ---"
  local t0=$(date +%s)
  if "${GODOT_BIN}" --headless --path "${PRIME_HUB_DIR}" -s "${script_res}"; then
    local dt=$(( $(date +%s) - t0 ))
    echo "[+] PASS: ${name} (en ${dt}s)"
  else
    local dt=$(( $(date +%s) - t0 ))
    echo "[-] FAIL: ${name} (en ${dt}s)" >&2
    FAILED=$((FAILED + 1))
  fi
}

run_client_test() {
  local name="$1"
  local script_res="$2"
  echo ""
  echo "--- [TEST] ${name} (${script_res}) ---"
  local t0=$(date +%s)
  if "${GODOT_BIN}" --headless --path "${PRIME_CLIENT_DIR}" -s "${script_res}"; then
    local dt=$(( $(date +%s) - t0 ))
    echo "[+] PASS: ${name} (en ${dt}s)"
  else
    local dt=$(( $(date +%s) - t0 ))
    echo "[-] FAIL: ${name} (en ${dt}s)" >&2
    FAILED=$((FAILED + 1))
  fi
}

if [[ "${MODE}" == "module" ]]; then
  # Normalisation du chemin res://
  script_clean="${TARGET_MODULE#res://}"
  script_clean="${script_clean#tools/}"
  script_res="res://tools/${script_clean}"

  if [[ -f "${PRIME_HUB_DIR}/tools/${script_clean}" ]]; then
    run_test "Module Hub ciblé : ${script_clean}" "${script_res}"
  elif [[ -f "${PRIME_CLIENT_DIR}/tools/${script_clean}" ]]; then
    run_client_test "Module Client ciblé : ${script_clean}" "${script_res}"
  else
    echo "[-] ERREUR: Script introuvable dans prime-hub/tools ni prime-client/tools: ${script_clean}" >&2
    exit 1
  fi

elif [[ "${MODE}" == "quick" ]]; then
  run_test "Simulateur HubSim (combat, présence, ticks)" "res://tools/sim_selftest.gd"
  run_test "Navigation 3D (NavigationServer3D, navmesh)" "res://tools/nav_selftest.gd"
  run_test "Persistance & Économie (SQLite WAL, auth, state)" "res://tools/db_selftest.gd"
  run_test "Planning Universel & Mobilité Inter-Villes (Palier 1)" "res://tools/life_mobility_selftest.gd"
  run_client_test "Client Prime modulaire & Inventaire DnD" "res://tools/client_modular_selftest.gd"
  run_client_test "World Terrain Builder & Scatter Procédural" "res://tools/terrain_builder_selftest.gd"
  run_client_test "Feeling O2 (Traces sable, Surfaces, SFX, Bâtiments 3D, GLB)" "res://tools/prime_o2_feeling_selftest.gd"
  run_client_test "Sphères Géantes 3D Multi-Planètes (5 mondes, astres, CDLOD)" "res://tools/planet_sphere_selftest.gd"

else
  run_test "Simulateur HubSim (combat, présence, ticks)" "res://tools/sim_selftest.gd"
  run_test "Navigation 3D (NavigationServer3D, navmesh)" "res://tools/nav_selftest.gd"
  run_test "Bâtiments CAO & Portes découpées (HubBlueprintBuilder)" "res://tools/building_cad_selftest.gd"
  run_test "Persistance & Économie (SQLite WAL, auth, state)" "res://tools/db_selftest.gd"
  run_test "Contrat Joueurs IA & Adaptateur Universel (O3 AgentEnvironmentAdapter)" "res://tools/agent_adapter_selftest.gd"
  run_test "Propagation des Rumeurs & Wiki Hub (O3 Ticket 2.2)" "res://tools/rumor_propagation_selftest.gd"
  run_test "Météo Dynamique & Repli Bâtiments (HubEvents, Sandstorm, Abri)" "res://tools/weather_storm_selftest.gd"
  run_test "Cycle Jour/Nuit Circadien & Lanternes (O2 Ticket 2.1)" "res://tools/day_night_selftest.gd"
  run_test "Escorte Tactique & Binômes IA (O3 Ticket 3.1)" "res://tools/tactical_escort_selftest.gd"
  run_test "Métier Récupérateur & Établis Mécatroniques (O2 Ticket 2.2)" "res://tools/crafting_schematics_selftest.gd"
  run_test "Économie de Troc P2P & Négociations IA (O3 Ticket 3.2)" "res://tools/barter_trade_selftest.gd"
  run_test "Arbres de Compétences SWG Pre-CU 4x4 & Skill Points (O2 Ticket 4.1)" "res://tools/precu_skills_tree_selftest.gd"
  run_test "Prospection Dynamique Survey Tool & Spawns 1..1000 (O2 Ticket 4.2)" "res://tools/survey_resources_selftest.gd"
  run_test "Artisanat Pondéré & Phase d'Expérimentation Pre-CU (O2 Ticket 4.3)" "res://tools/craft_experimentation_selftest.gd"
  run_test "Boucle HAM, Wounds Medcenter & Battle Fatigue Cantina (O2 Ticket 4.4)" "res://tools/ham_cantina_medcenter_selftest.gd"
  run_test "Extracteurs de Terrain Harvesters & Autonomie O3 (O2/O3 Ticket 4.5)" "res://tools/harvesters_outpost_selftest.gd"
  run_test "Faune, Métier Scout & Creature Handler Pre-CU (O2/O3 Ticket 4)" "res://tools/creatures_scout_selftest.gd"
  run_test "Commerce, Vendeurs Joueurs & Usines de Production (O2/O3 Ticket 3)" "res://tools/vendors_factories_selftest.gd"
  run_test "Housing Libre, Décoration & Villes de Joueurs (O2/O3 Ticket 2)" "res://tools/housing_cities_selftest.gd"
  run_test "Combat Tactique SWG : HAM, Postures & Combos (O2 Ticket 1)" "res://tools/swg_combat_selftest.gd"
  run_test "Factions GCW & Nids de Créatures SWG Pre-CU (O2/O3)" "res://tools/swg_factions_lairs_selftest.gd"
  run_test "Autonomie Flotte IA SWG Pre-CU & Prise de Décision (O3)" "res://tools/bot_autonomy_swg_selftest.gd"
  run_test "Achèvement SWG Pre-CU (Jedi, Bounties, Travel, Bases, Clonage) & JTL" "res://tools/swg_complete_features_selftest.gd"
  run_test "Attributs Libres (FOR/DEX/END/INT/SAG) & Karma (T4C / La 4ème Prophétie)" "res://tools/t4c_attributes_selftest.gd"
  run_test "Dialogue par Mots-Clés (T4C) & Extension Territoriale Scrapaltai" "res://tools/t4c_dialogue_selftest.gd"
  run_test "Mémoire Stanford Generative Agents & Réflexion PNJ (O2/O3 Smallville)" "res://tools/generative_memory_selftest.gd"
  run_test "Démographie hebdomadaire jusqu'à 600 PNJ, Tick LOD & Cycle de Vie (O2)" "res://tools/demographics_selftest.gd"
  run_test "Urbanisme Émergent PNJ & Maintenance Déterministe (O2)" "res://tools/urbanism_selftest.gd"
  run_test "Pistes & Routes Procédurales & Érosion Tempête (O2)" "res://tools/trails_selftest.gd"
  run_test "Planning Universel & Mobilité Inter-Villes (Palier 1)" "res://tools/life_mobility_selftest.gd"
  run_client_test "Client Prime modulaire & Inventaire DnD" "res://tools/client_modular_selftest.gd"
  run_client_test "World Terrain Builder & Scatter Procédural" "res://tools/terrain_builder_selftest.gd"
  run_client_test "Feeling O2 (Traces sable, Surfaces, SFX, Bâtiments 3D, GLB)" "res://tools/prime_o2_feeling_selftest.gd"
  run_client_test "Sphères Géantes 3D Multi-Planètes (5 mondes, astres, CDLOD)" "res://tools/planet_sphere_selftest.gd"
fi

TOTAL_DURATION=$(( $(date +%s) - START_TS ))

echo ""
echo "============================================================"
if [[ ${FAILED} -eq 0 ]]; then
  echo "[OK] Tous les tests headless Godot ont réussi en ${TOTAL_DURATION}s."
  echo "============================================================"
  exit 0
else
  echo "[FAIL] ${FAILED} test(s) en échec (durée totale : ${TOTAL_DURATION}s)." >&2
  echo "============================================================"
  exit 1
fi
