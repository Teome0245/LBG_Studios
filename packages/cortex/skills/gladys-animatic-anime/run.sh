#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../../.." && pwd)"

exec python3 "${REPO_ROOT}/tools/studio_content_engine/animatic_to_anime_pipeline.py" "$@"
