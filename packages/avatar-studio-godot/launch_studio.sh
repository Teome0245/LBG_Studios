#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GODOT_BIN="${GODOT_BIN:-/home/lbg/.local/bin/godot}"
if ! command -v "$GODOT_BIN" >/dev/null 2>&1; then
  GODOT_BIN="$(command -v godot)"
fi

# Astuce Movie Maker natif (rendu 60 FPS sans perte) :
#   $GODOT_BIN --path "$SCRIPT_DIR" --rendering-driver vulkan --write-movie /tmp/lia_godot.avi --fixed-fps 60 -- --mode choreo --stage cyber_viking --play
exec "$GODOT_BIN" --path "$SCRIPT_DIR" -- "$@"
