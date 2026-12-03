#!/usr/bin/env bash
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
if [[ "${1:-}" == "micro-sketch" ]]; then
  shift
  exec python3 "${REPO_ROOT}/tools/studio_content_engine/micro_sketch_builder.py" "$@"
fi
exec python3 "${REPO_ROOT}/tools/studio_content_engine/youtube_outliers_packaging.py" "$@"
