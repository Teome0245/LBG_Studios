#!/usr/bin/env bash
# Démarrage du moteur SearXNG local Gladys pour LBG Studios
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SEARXNG_DIR="$(cd "${SCRIPT_DIR}/../searxng" && pwd)"

echo "=== [Gladys] Démarrage de SearXNG (Recherche Locale Souveraine) ==="
cd "${SEARXNG_DIR}"
docker compose up -d

echo "=== [Gladys] Vérification disponibilité http://127.0.0.1:8888 ==="
for i in {1..15}; do
  if curl -sf "http://127.0.0.1:8888/healthz" >/dev/null 2>&1 || curl -sf "http://127.0.0.1:8888/" >/dev/null 2>&1; then
    echo "=== [Gladys] SearXNG est opérationnel sur http://127.0.0.1:8888 ==="
    exit 0
  fi
  sleep 1
done

echo "=== [Gladys] SearXNG a démarré mais met du temps à répondre. Vérifier 'docker logs gladys-searxng' ==="
