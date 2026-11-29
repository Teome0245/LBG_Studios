#!/usr/bin/env bash
# Arrêt du conteneur SearXNG local Gladys
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SEARXNG_DIR="$(cd "${SCRIPT_DIR}/../searxng" && pwd)"

echo "=== [Gladys] Arrêt de SearXNG ==="
cd "${SEARXNG_DIR}"
docker compose down
echo "=== [Gladys] SearXNG arrêté ==="
