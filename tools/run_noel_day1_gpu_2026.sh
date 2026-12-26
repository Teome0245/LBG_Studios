#!/usr/bin/env bash
# Campagne autonome Gladys Noël 2026 — Jour 1 GPU (25 décembre 08:30) : Bench Qwen 4 MTP (.10, avant 10:15).
set -uo pipefail

export PATH="${HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin"
REPO_ROOT="/home/lbg/projects/LBG_Studios"
LOG_DIR="${REPO_ROOT}/logs/noel_2026"
CR_FILE="${REPO_ROOT}/docs/suivi/CR_NOEL_2026_JOUR1.md"
REPORT_FILE="${REPO_ROOT}/docs/suivi/bench_qwen4_mtp_2026-12-25.md"
RUNNER="${REPO_ROOT}/tools/bench_qwen4_mtp_runner.py"
LOCK_FILE="/tmp/lbg_noel2026_day1_gpu.lock"
PY_BIN="${REPO_ROOT}/packages/cortex/.venv/bin/python"
[[ -x "${PY_BIN}" ]] || PY_BIN="python3"

DRY_RUN=0
for arg in "$@"; do
  [[ "${arg}" == "--dry-run" ]] && DRY_RUN=1
done

mkdir -p "${LOG_DIR}" "${REPO_ROOT}/docs/suivi"
cd "${REPO_ROOT}" || exit 1

if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "[DRY-RUN] run_noel_day1_gpu_2026.sh"
  echo "[DRY-RUN] Runner attendu : ${RUNNER} (existe=$( [[ -f "${RUNNER}" ]] && echo oui || echo non_encore_cree_par_lot2 ))"
  echo "[DRY-RUN] Rapport cible : ${REPORT_FILE}"
  echo "[DRY-RUN] CR cible : ${CR_FILE} (non modifié en dry-run)"
  if [[ -f "${RUNNER}" ]]; then
    "${PY_BIN}" "${RUNNER}" --dry-run
  fi
  "${PY_BIN}" "${REPO_ROOT}/tools/noel_slack_deploy_gate.py" notify \
    --stage day1_gpu --cr "${CR_FILE}" --rc 0 --dry-run
  "${PY_BIN}" "${REPO_ROOT}/tools/noel_slack_deploy_gate.py" notify \
    --stage day1_code --cr "${CR_FILE}" --queue "${REPO_ROOT}/docs/claude_queue_noel_day1.json" --rc 0 --dry-run
  exit 0
fi

exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "[SKIP] Verrou actif ${LOCK_FILE}, bench GPU déjà en cours."
  exit 0
fi

TS="$(date -Iseconds)"
LOG_FILE="${LOG_DIR}/day1_gpu_$(date +%Y%m%d_%H%M%S).log"
echo "=== [NOEL 2026 JOUR 1 - GPU] Démarrage ${TS} ===" | tee -a "${LOG_FILE}"

RC_BENCH=0
NOTE=""
if [[ -f "${RUNNER}" ]]; then
  timeout 1200 "${PY_BIN}" "${RUNNER}" --report "${REPORT_FILE}" >>"${LOG_FILE}" 2>&1
  RC_BENCH=$?
  NOTE="Runner exécuté (rc=${RC_BENCH}), rapport : \`docs/suivi/bench_qwen4_mtp_2026-12-25.md\`."
else
  RC_BENCH=2
  NOTE="\`tools/bench_qwen4_mtp_runner.py\` absent (Lot 2 non livré) — bench GPU ignoré proprement."
  echo "[WARN] ${NOTE}" | tee -a "${LOG_FILE}"
fi

DONE_TS="$(date -Iseconds)"
cat >>"${CR_FILE}" <<MDEOF

## Bench GPU Qwen 4 MTP (.10 — 08:30)
- **Fenêtre** : \`${TS}\` → \`${DONE_TS}\`
- **Résultat** : ${NOTE}
- **Journal** : \`${LOG_FILE}\`
MDEOF

STATUS="ok"
SEVERITY="info"
if [[ "${RC_BENCH}" -ne 0 ]]; then
  STATUS="warning"
  SEVERITY="warning"
fi

"${PY_BIN}" "${REPO_ROOT}/tools/gladys_webhook_emit.py" noel_2026_day1_gpu \
  --event "day1_gpu_done" \
  --status "${STATUS}" \
  --severity "${SEVERITY}" \
  --no-wake \
  --message "Noël 2026 Jour 1 bench GPU terminé (rc=${RC_BENCH})." \
  >>"${LOG_FILE}" 2>&1 || true

"${PY_BIN}" "${REPO_ROOT}/tools/noel_slack_deploy_gate.py" notify \
  --stage day1_gpu --cr "${CR_FILE}" --rc "${RC_BENCH}" \
  >>"${LOG_FILE}" 2>&1 || true

"${PY_BIN}" "${REPO_ROOT}/tools/noel_slack_deploy_gate.py" notify \
  --stage day1_code --cr "${CR_FILE}" --queue "${REPO_ROOT}/docs/claude_queue_noel_day1.json" --rc 0 \
  >>"${LOG_FILE}" 2>&1 || true

echo "=== [NOEL 2026 JOUR 1 - GPU] Fin ${DONE_TS} (rc=${RC_BENCH}) ===" | tee -a "${LOG_FILE}"
exit 0
