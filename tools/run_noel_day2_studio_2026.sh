#!/usr/bin/env bash
# Campagne autonome Gladys Noël 2026 — Jour 2 Studio (26 décembre 09:00) : Dataset Lia Blender + ComfyUI (avant 13:45).
set -uo pipefail

export PATH="${HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin"
REPO_ROOT="/home/lbg/projects/LBG_Studios"
LOG_DIR="${REPO_ROOT}/logs/noel_2026"
CR_FILE="${REPO_ROOT}/docs/suivi/CR_NOEL_2026_JOUR2.md"
BUILDER="${REPO_ROOT}/tools/studio_content_engine/lia_lora_dataset_builder.py"
OUT_DIR="${REPO_ROOT}/transfert_temp/lia_dataset_v1"
LOCK_FILE="/tmp/lbg_noel2026_day2_studio.lock"
PY_BIN="${REPO_ROOT}/packages/cortex/.venv/bin/python"
[[ -x "${PY_BIN}" ]] || PY_BIN="python3"

DRY_RUN=0
for arg in "$@"; do
  [[ "${arg}" == "--dry-run" ]] && DRY_RUN=1
done

mkdir -p "${LOG_DIR}" "${REPO_ROOT}/docs/suivi"
cd "${REPO_ROOT}" || exit 1

if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "[DRY-RUN] run_noel_day2_studio_2026.sh"
  echo "[DRY-RUN] Builder attendu : ${BUILDER} (existe=$( [[ -f "${BUILDER}" ]] && echo oui || echo non_encore_cree_par_lot5 ))"
  echo "[DRY-RUN] Dossier cible : ${OUT_DIR}"
  echo "[DRY-RUN] CR cible : ${CR_FILE} (non modifié en dry-run)"
  if [[ -f "${BUILDER}" ]]; then
    "${PY_BIN}" "${BUILDER}" --dry-run --out-dir "${OUT_DIR}"
  fi
  "${PY_BIN}" "${REPO_ROOT}/tools/noel_slack_deploy_gate.py" notify \
    --stage day2_studio --cr "${CR_FILE}" --rc 0 --dry-run
  exit 0
fi

exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "[SKIP] Verrou actif ${LOCK_FILE}, build dataset Lia déjà en cours."
  exit 0
fi

TS="$(date -Iseconds)"
LOG_FILE="${LOG_DIR}/day2_studio_$(date +%Y%m%d_%H%M%S).log"
echo "=== [NOEL 2026 JOUR 2 - STUDIO LIA] Démarrage ${TS} ===" | tee -a "${LOG_FILE}"

RC_STUDIO=0
NOTE=""
if [[ -f "${BUILDER}" ]]; then
  timeout 3600 "${PY_BIN}" "${BUILDER}" --full --out-dir "${OUT_DIR}" >>"${LOG_FILE}" 2>&1
  RC_STUDIO=$?
  NOTE="Pipeline exécuté (rc=${RC_STUDIO}), sorties : \`transfert_temp/lia_dataset_v1/\` (\`manifest.json\`, \`contact_sheet.jpg\`)."
else
  RC_STUDIO=2
  NOTE="\`tools/studio_content_engine/lia_lora_dataset_builder.py\` absent (Lot 5 non livré) — rendu ignoré proprement."
  echo "[WARN] ${NOTE}" | tee -a "${LOG_FILE}"
fi

DONE_TS="$(date -Iseconds)"
cat >>"${CR_FILE}" <<MDEOF

## Dataset Cohérent Lia — Blender + ComfyUI (09:00)
- **Fenêtre** : \`${TS}\` → \`${DONE_TS}\`
- **Résultat** : ${NOTE}
- **Journal** : \`${LOG_FILE}\`
MDEOF

STATUS="ok"
SEVERITY="info"
if [[ "${RC_STUDIO}" -ne 0 ]]; then
  STATUS="warning"
  SEVERITY="warning"
fi

"${PY_BIN}" "${REPO_ROOT}/tools/gladys_webhook_emit.py" noel_2026_day2_studio \
  --event "day2_studio_done" \
  --status "${STATUS}" \
  --severity "${SEVERITY}" \
  --no-wake \
  --message "Noël 2026 Jour 2 dataset Lia terminé (rc=${RC_STUDIO})." \
  >>"${LOG_FILE}" 2>&1 || true

"${PY_BIN}" "${REPO_ROOT}/tools/noel_slack_deploy_gate.py" notify \
  --stage day2_studio --cr "${CR_FILE}" --rc "${RC_STUDIO}" \
  >>"${LOG_FILE}" 2>&1 || true

echo "=== [NOEL 2026 JOUR 2 - STUDIO LIA] Fin ${DONE_TS} (rc=${RC_STUDIO}) ===" | tee -a "${LOG_FILE}"
exit 0
