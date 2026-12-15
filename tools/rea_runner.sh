#!/usr/bin/env bash
# tools/rea_runner.sh — Wrapper universel REA (Reverse Engineer Anything)
# Usage:
#   tools/rea_runner.sh                 -> Lance le serveur MCP stdio
#   tools/rea_runner.sh <command> ...   -> Lance une sous-commande REA (ex: analyze-javascript-application ...)

set -euo pipefail

resolve_rea_bin() {
    if [ -n "${LBG_REA_BIN:-}" ] && [ -x "${LBG_REA_BIN}" ]; then
        printf '%s\n' "${LBG_REA_BIN}"
        return 0
    fi
    if command -v rea >/dev/null 2>&1; then
        command -v rea
        return 0
    fi
    if [ -x "$HOME/.local/share/mise/shims/rea" ]; then
        printf '%s\n' "$HOME/.local/share/mise/shims/rea"
        return 0
    fi
    local candidate
    for candidate in "$HOME/.local/share/mise/installs/node"/*/bin/rea; do
        if [ -x "$candidate" ]; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    return 1
}

if REA_BIN="$(resolve_rea_bin)"; then
    if [ $# -eq 0 ]; then
        exec "$REA_BIN" --mcp
    else
        exec "$REA_BIN" "$@"
    fi
fi

if ! command -v npx >/dev/null 2>&1; then
    echo "[!] Erreur : 'rea' et 'npx' sont introuvables. Veuillez installer Node.js / rea-agents." >&2
    exit 1
fi

if [ $# -eq 0 ]; then
    exec npx -y rea-agents@latest --mcp
else
    exec npx -y rea-agents@latest "$@"
fi
