#!/usr/bin/env bash
# Campagne autonome Gladys Noël 2026 — Jour 2 (26 décembre 02:00) : Lots 4 & 5 sur .110 + Godot .143.
set -uo pipefail

export PATH="${HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin"
REPO_ROOT="/home/lbg/projects/LBG_Studios"
QUEUE_FILE="${REPO_ROOT}/docs/claude_queue_noel_day2.json"
LOG_DIR="${REPO_ROOT}/logs/noel_2026"
CR_FILE="${REPO_ROOT}/docs/suivi/CR_NOEL_2026_JOUR2.md"
LOCK_FILE="/tmp/lbg_noel2026_day2_code.lock"
PY_BIN="${REPO_ROOT}/packages/cortex/.venv/bin/python"
[[ -x "${PY_BIN}" ]] || PY_BIN="python3"

DRY_RUN=0
for arg in "$@"; do
  [[ "${arg}" == "--dry-run" ]] && DRY_RUN=1
done

mkdir -p "${LOG_DIR}" "${REPO_ROOT}/docs/suivi"
cd "${REPO_ROOT}" || exit 1

if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "[DRY-RUN] run_noel_day2_2026.sh — queue: ${QUEUE_FILE}"
  "${PY_BIN}" "${REPO_ROOT}/tools/claude_queue_runner.py" --queue "${QUEUE_FILE}" list
  "${PY_BIN}" "${REPO_ROOT}/tools/claude_queue_runner.py" --queue "${QUEUE_FILE}" run --backend 110 --all --review --dry-run
  echo "[DRY-RUN] CR cible : ${CR_FILE} (non modifié en dry-run)"
  "${PY_BIN}" "${REPO_ROOT}/tools/noel_slack_deploy_gate.py" notify \
    --stage day2_code --cr "${CR_FILE}" --queue "${QUEUE_FILE}" --rc 0 --dry-run
  exit 0
fi

exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "[SKIP] Verrou actif ${LOCK_FILE}, exécution déjà en cours."
  exit 0
fi

TS="$(date -Iseconds)"
LOG_FILE="${LOG_DIR}/day2_code_$(date +%Y%m%d_%H%M%S).log"
echo "=== [NOEL 2026 JOUR 2 - CODE] Démarrage ${TS} ===" | tee -a "${LOG_FILE}"

"${PY_BIN}" "${REPO_ROOT}/tools/claude_queue_runner.py" \
  --queue "${QUEUE_FILE}" \
  run --backend 110 --all --review --timeout 2700 \
  >>"${LOG_FILE}" 2>&1
RC_QUEUE=$?

RC_GODOT=2
GODOT_NOTE="Projet sandbox non encore créé."
if [[ -f "${REPO_ROOT}/packages/godot-sandbox/scrapaltai_world_64km/tests/test_scrapaltai_64km.gd" ]]; then
  echo "--- Selftest Godot Scrapaltaï 64x64km ---" | tee -a "${LOG_FILE}"
  timeout 60 /home/lbg/.local/bin/godot --headless \
    --path "${REPO_ROOT}/packages/godot-sandbox/scrapaltai_world_64km" \
    --script res://tests/test_scrapaltai_64km.gd --quit \
    >>"${LOG_FILE}" 2>&1
  RC_GODOT=$?
  GODOT_NOTE="Selftest exécuté (rc=${RC_GODOT})."
fi

QUEUE_SUMMARY="$("${PY_BIN}" - <<PYEOF
import json
from pathlib import Path
p = Path("${QUEUE_FILE}")
d = json.loads(p.read_text(encoding="utf-8"))
lines = []
for t in d.get("tasks", []):
    lines.append(f"- **{t.get('id')}** : \`{t.get('status')}\` (verify_ok={t.get('verify_ok')}, exit={t.get('exit_code')})")
print("\n".join(lines))
PYEOF
)"
GIT_SHORT="$(git status --short | head -n 40)"
DONE_TS="$(date -Iseconds)"

cat >"${CR_FILE}" <<MDEOF
# CR Campagne Autonome Noël 2026 — Jour 2 (26 décembre)

- **Exécution code (.110)** : \`${TS}\` → \`${DONE_TS}\`
- **Code retour queue** : \`${RC_QUEUE}\` · **Godot 64×64km** : \`${RC_GODOT}\` (${GODOT_NOTE})
- **Journal** : \`${LOG_FILE}\`

## Statut des lots (Jour 2)
${QUEUE_SUMMARY}

## État Git (\`git status --short\`)
\`\`\`
${GIT_SHORT}
\`\`\`

## Suites automatiques
- Dataset Lia Blender + ComfyUI (09:00) : section ajoutée ci-dessous par \`run_noel_day2_studio_2026.sh\`.
- **Aucun déploiement prod** effectué (\`.100\`, \`.246\`, \`prime-client\`, \`prime-hub\` intacts).
MDEOF

STATUS="ok"
SEVERITY="info"
if [[ "${RC_QUEUE}" -ne 0 ]]; then
  STATUS="warning"
  SEVERITY="warning"
fi

"${PY_BIN}" "${REPO_ROOT}/tools/gladys_webhook_emit.py" noel_2026_day2 \
  --event "day2_code_done" \
  --status "${STATUS}" \
  --severity "${SEVERITY}" \
  --no-wake \
  --message "Noël 2026 Jour 2 code terminé (rc_queue=${RC_QUEUE}, rc_godot=${RC_GODOT}). CR: docs/suivi/CR_NOEL_2026_JOUR2.md" \
  >>"${LOG_FILE}" 2>&1 || true

"${PY_BIN}" "${REPO_ROOT}/tools/noel_slack_deploy_gate.py" notify \
  --stage day2_code --cr "${CR_FILE}" --queue "${QUEUE_FILE}" --rc "${RC_QUEUE}" \
  >>"${LOG_FILE}" 2>&1 || true

echo "=== [NOEL 2026 JOUR 2 - CODE] Fin ${DONE_TS} (rc_queue=${RC_QUEUE}, rc_godot=${RC_GODOT}) ===" | tee -a "${LOG_FILE}"
exit 0
