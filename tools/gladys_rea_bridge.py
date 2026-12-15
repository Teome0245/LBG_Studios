#!/usr/bin/env python3
"""Gladys REA Bridge — Pont lecture seule O1 vers `morluto/rea` (`rea` CLI).

Permet à Gladys d'inspecter statiquement des binaires (ELF, PE, Mach-O, Go, Rust, WASM),
des applications JS/Electron (.asar), des APK, bases SQLite et captures réseau, tout en
bloquant strictement les sous-commandes mutantes, dynamiques ou destructives.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent

_VALID_CMD_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,64}$")

READONLY_COMMANDS: frozenset[str] = frozenset(
    {
        # Diagnostics
        "doctor",
        "providers",
        "capabilities",
        # Inspection statique générale & binaires
        "analyze",
        "inspect",
        "inspect-artifact",
        "inspect-binary-layout",
        "inspect-analysis-view",
        "inspect-evidence-bundle",
        "inspect-pe-resources",
        "inspect-go-binary",
        "inspect-rust-binary",
        "inspect-wasm-artifact",
        "inspect-sqlite-database",
        "inspect-firmware-regions",
        "inspect-macho",
        "inspect-plist",
        "inspect-signature",
        "inspect-keyed-archive",
        "inspect-managed-artifact",
        "inspect-managed-members",
        "inspect-managed-native-boundaries",
        "inspect-android-package",
        "inspect-android-class",
        "inspect-android-method",
        "inspect-dart-aot",
        "inspect-electron-fuses",
        "inspect-electron-page",
        "inspect-evm-interface",
        "inspect-pcap-capture",
        "inspect-packet-capture",
        "inspect-packet-fields",
        "inspect-web-network-capture",
        "inspect-with-objdump",
        "inspect-recorded-crash",
        # JS / Electron / Web statique
        "analyze-javascript-application",
        "compare-application-versions",
        "compare-javascript-export-shapes",
        "compare-source-to-bundle",
        "trace-javascript-semantics",
        "trace-application-feature",
        "trace-web-module-imports",
        "trace-web-source-location",
        # Code / symboles / graphes
        "decompile",
        "function",
        "instructions",
        "search",
        "search-android-classes",
        "xrefs",
        "trace",
        "trace-android-references",
        "trace-native-values",
        "resolve-native-call-targets",
        "address-to-file-offset",
        "demangle-swift",
        "list-architectures",
        "list-objdump-architectures",
        "identify-flutter-build",
        "compare",
        "compare-managed-members",
        "compare-wasm-interfaces",
        "project-android-application-graph",
        "project-apple-application-graph",
        "project-harmony-application-graph",
        "project-managed-application-graph",
        "verify-managed-native-boundaries",
        "evaluate-reconstruction-coverage",
        "build-reconstruction-obligation-ledger",
    }
)

_FORBIDDEN_FLAGS: frozenset[str] = frozenset({"--update", "--mcp", "-o", "--output"})
_MAX_EXTRA_ARGS = 20
_MAX_STDOUT_CHARS = 8000
_MAX_STDERR_CHARS = 1000


def _is_executable_file(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def _resolve_rea_bin() -> list[str] | None:
    """Résout le binaire `rea` local en priorité avant repli sur wrapper/npx."""
    env_bin = (os.environ.get("LBG_REA_BIN") or "").strip()
    if env_bin:
        env_path = Path(env_bin)
        if _is_executable_file(env_path):
            return [str(env_path)]

    which_bin = shutil.which("rea")
    if which_bin:
        return [which_bin]

    mise_shim = Path.home() / ".local" / "share" / "mise" / "shims" / "rea"
    if _is_executable_file(mise_shim):
        return [str(mise_shim)]

    mise_node_root = Path.home() / ".local" / "share" / "mise" / "installs" / "node"
    if mise_node_root.is_dir():
        candidates = sorted(mise_node_root.glob("*/bin/rea"), reverse=True)
        for cand in candidates:
            if _is_executable_file(cand):
                return [str(cand)]

    runner = _REPO_ROOT / "tools" / "rea_runner.sh"
    if _is_executable_file(runner):
        return [str(runner)]

    npx_bin = shutil.which("npx")
    if npx_bin:
        return [npx_bin, "-y", "rea-agents@latest"]

    return None


def list_commands(query: str = "") -> dict[str, Any]:
    """Retourne les sous-commandes REA autorisées en lecture seule."""
    q = (query or "").strip().lower()
    cmds = sorted(c for c in READONLY_COMMANDS if not q or q in c)
    return {
        "ok": True,
        "query": q,
        "count": len(cmds),
        "commands": cmds,
    }


def _extract_json_payload(stdout: str) -> Any | None:
    text = (stdout or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        return None


def _run_subprocess(cmd: list[str], *, timeout_s: int, cwd: Path | None = None) -> dict[str, Any]:
    bounded = max(5, min(int(timeout_s), 180))
    run_cwd = str(cwd or _REPO_ROOT)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=bounded,
            cwd=run_cwd,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "timeout": True,
            "error": f"Timeout REA ({bounded}s) dépassé.",
        }
    except OSError as exc:
        return {
            "ok": False,
            "error": f"Erreur d'exécution REA : {type(exc).__name__}: {exc}",
        }

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    parsed = _extract_json_payload(stdout)
    res: dict[str, Any] = {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
    }
    if parsed is not None:
        res["parsed_json"] = parsed
    elif stdout:
        res["stdout"] = stdout[:_MAX_STDOUT_CHARS]
    if stderr:
        res["stderr"] = stderr[:_MAX_STDERR_CHARS]
    if proc.returncode != 0 and "error" not in res:
        res["error"] = f"REA rc={proc.returncode}: {stderr[-300:] or stdout[-300:]}"
    return res


def get_status(timeout_s: int = 30) -> dict[str, Any]:
    """Vérifie l'état du binaire REA local via `rea doctor --format json`."""
    rea_bin = _resolve_rea_bin()
    if not rea_bin:
        return {"ok": False, "error": "Binaire 'rea' et 'npx' introuvables."}

    raw = _run_subprocess([*rea_bin, "doctor", "--format", "json"], timeout_s=timeout_s)
    if not raw.get("ok") and "parsed_json" not in raw:
        raw["rea_bin"] = rea_bin
        return raw

    data = raw.get("parsed_json")
    if not isinstance(data, dict):
        return {
            "ok": False,
            "rea_bin": rea_bin,
            "error": "Sortie JSON invalide de `rea doctor`.",
            "stdout": raw.get("stdout", ""),
            "stderr": raw.get("stderr", ""),
        }

    identity = data.get("identity") if isinstance(data.get("identity"), dict) else {}
    catalog = identity.get("catalog") if isinstance(identity.get("catalog"), dict) else {}
    counts = catalog.get("counts") if isinstance(catalog.get("counts"), dict) else {}
    scope_checks = data.get("scope_checks") if isinstance(data.get("scope_checks"), list) else []

    node_ok = False
    node_version: str | None = None
    missing_engines: list[str] = []
    for chk in scope_checks:
        if not isinstance(chk, dict):
            continue
        name = str(chk.get("name") or "")
        if name == "node":
            node_ok = bool(chk.get("ok"))
            node_version = str(chk.get("detail") or "") or None
        elif chk.get("classification") == "missing_analysis_engine" and not chk.get("ok"):
            missing_engines.append(name)

    return {
        "ok": True,
        "rea_bin": rea_bin,
        "version": identity.get("cli_package_version"),
        "node_ok": node_ok,
        "node_version": node_version,
        "cli_commands_count": counts.get("cli_commands"),
        "mcp_tools_count": counts.get("mcp_tools"),
        "missing_engines": missing_engines,
        "healthy": bool(data.get("healthy")),
    }


def get_providers(timeout_s: int = 30) -> dict[str, Any]:
    """Liste de manière compacte les providers d'analyse REA disponibles."""
    rea_bin = _resolve_rea_bin()
    if not rea_bin:
        return {"ok": False, "error": "Binaire 'rea' et 'npx' introuvables."}

    raw = _run_subprocess([*rea_bin, "providers", "--format", "json"], timeout_s=timeout_s)
    if not raw.get("ok") and "parsed_json" not in raw:
        raw["rea_bin"] = rea_bin
        return raw

    data = raw.get("parsed_json")
    if not isinstance(data, dict):
        return {
            "ok": False,
            "rea_bin": rea_bin,
            "error": "Sortie JSON invalide de `rea providers`.",
            "stdout": raw.get("stdout", ""),
            "stderr": raw.get("stderr", ""),
        }

    caps = data.get("capabilities") if isinstance(data.get("capabilities"), list) else []
    providers: list[dict[str, Any]] = []
    for cap in caps:
        if not isinstance(cap, dict):
            continue
        prov = cap.get("provider") if isinstance(cap.get("provider"), dict) else {}
        groups = cap.get("groups") if isinstance(cap.get("groups"), list) else []
        avail_ops: list[str] = []
        unavail_ops: list[str] = []
        for grp in groups:
            if not isinstance(grp, dict):
                continue
            ops = [str(op) for op in (grp.get("operations") or []) if isinstance(op, str)]
            if grp.get("available"):
                avail_ops.extend(ops)
            else:
                unavail_ops.extend(ops)
        providers.append(
            {
                "id": prov.get("id"),
                "name": prov.get("name"),
                "available_ops": len(avail_ops),
                "unavailable_ops": len(unavail_ops),
                "available_ops_sample": avail_ops[:12],
            }
        )

    server_id = data.get("server_identity") if isinstance(data.get("server_identity"), dict) else {}
    pkg = server_id.get("package") if isinstance(server_id.get("package"), dict) else {}
    return {
        "ok": True,
        "rea_bin": rea_bin,
        "version": pkg.get("version"),
        "providers_count": len(providers),
        "providers": providers,
    }


def _validate_extra_args(extra_args: list[str] | None) -> tuple[bool, list[str], str]:
    if extra_args is None:
        return True, [], ""
    if not isinstance(extra_args, list):
        return False, [], "extra_args doit être une liste de chaînes."
    if len(extra_args) > _MAX_EXTRA_ARGS:
        return False, [], f"Trop d'arguments supplémentaires (max {_MAX_EXTRA_ARGS})."

    cleaned: list[str] = []
    for raw in extra_args:
        arg = str(raw)
        if "\x00" in arg:
            return False, [], "Argument invalide (octet NUL interdit)."
        low = arg.strip().lower()
        if low in _FORBIDDEN_FLAGS or low.startswith("--output="):
            return False, [], f"Flag interdit en mode lecture seule O1 : {arg}"
        cleaned.append(arg)
    return True, cleaned, ""


def _resolve_target(target: str, workspace: Path | None) -> tuple[bool, str, str]:
    clean = (target or "").strip()
    if not clean:
        return True, "", ""
    if "\x00" in clean:
        return False, "", "Chemin cible invalide (octet NUL interdit)."
    ws = workspace or _REPO_ROOT
    cand = Path(clean)
    if not cand.is_absolute():
        ws_cand = ws / cand
        if ws_cand.exists():
            return True, str(ws_cand.resolve()), ""
    return True, clean, ""


def run_rea(
    command: str,
    target: str = "",
    extra_args: list[str] | None = None,
    token_limit: int = 2500,
    timeout_s: int = 60,
    workspace: Path | None = None,
) -> dict[str, Any]:
    """Exécute une sous-commande REA en lecture seule O1 avec sortie JSON bornée."""
    clean_cmd = (command or "").strip().lower()
    if not clean_cmd or not _VALID_CMD_RE.match(clean_cmd):
        return {
            "ok": False,
            "blocked": True,
            "command": command,
            "error": f"Nom de commande REA invalide : {command!r}",
        }
    if clean_cmd not in READONLY_COMMANDS:
        return {
            "ok": False,
            "blocked": True,
            "command": clean_cmd,
            "error": f"Commande REA non autorisée en mode lecture seule O1 : {clean_cmd}",
        }

    args_ok, clean_args, args_err = _validate_extra_args(extra_args)
    if not args_ok:
        return {
            "ok": False,
            "blocked": True,
            "command": clean_cmd,
            "error": args_err,
        }

    target_ok, resolved_target, target_err = _resolve_target(target, workspace)
    if not target_ok:
        return {
            "ok": False,
            "blocked": True,
            "command": clean_cmd,
            "error": target_err,
        }

    rea_bin = _resolve_rea_bin()
    if not rea_bin:
        return {"ok": False, "command": clean_cmd, "error": "Binaire 'rea' et 'npx' introuvables."}

    cmd: list[str] = [*rea_bin, clean_cmd]
    if resolved_target:
        cmd.append(resolved_target)
    cmd.extend(clean_args)

    has_format = any(a == "--format" or a.startswith("--format=") for a in clean_args)
    if not has_format:
        cmd.extend(["--format", "json"])

    # REA >= 6.7 refuse la combinaison --format json + --token-limit (UNSUPPORTED_OUTPUT_COMBINATION).
    # On garde --format json par défaut et on borne le payload côté Python si besoin.
    _ = token_limit

    res = _run_subprocess(cmd, timeout_s=timeout_s, cwd=workspace or _REPO_ROOT)
    if "parsed_json" in res:
        serialized = json.dumps(res["parsed_json"], ensure_ascii=False)
        max_json_chars = max(1000, min(int(token_limit or 2500) * 6, 32000))
        if len(serialized) > max_json_chars:
            res["truncated"] = True
            res["stdout_preview"] = serialized[:max_json_chars]
            del res["parsed_json"]
    res["command"] = clean_cmd
    if resolved_target:
        res["target"] = resolved_target
    return res


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Pont lecture seule O1 vers morluto/rea pour Gladys.",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_status = sub.add_parser("status", help="Vérifie la santé de REA via `rea doctor`.")
    p_status.add_argument("--timeout", type=int, default=30)

    p_prov = sub.add_parser("providers", help="Liste les providers REA disponibles.")
    p_prov.add_argument("--timeout", type=int, default=30)

    p_cmds = sub.add_parser("commands", help="Liste les sous-commandes lecture seule autorisées.")
    p_cmds.add_argument("--query", default="")

    p_run = sub.add_parser("run", help="Exécute une sous-commande REA lecture seule.")
    p_run.add_argument("command")
    p_run.add_argument("--target", default="")
    p_run.add_argument("--token-limit", type=int, default=2500)
    p_run.add_argument("--timeout", type=int, default=60)

    return parser


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    tail_extra: list[str] = []
    if "--" in raw_argv:
        sep_idx = raw_argv.index("--")
        head_argv = raw_argv[:sep_idx]
        tail_extra = raw_argv[sep_idx + 1 :]
    else:
        head_argv = raw_argv

    parser = _build_parser()
    ns, unknown_extra = parser.parse_known_args(head_argv)
    if ns.subcommand == "status":
        out = get_status(timeout_s=ns.timeout)
    elif ns.subcommand == "providers":
        out = get_providers(timeout_s=ns.timeout)
    elif ns.subcommand == "commands":
        out = list_commands(query=ns.query)
    elif ns.subcommand == "run":
        extra = [*unknown_extra, *tail_extra]
        out = run_rea(
            ns.command,
            target=ns.target,
            extra_args=extra,
            token_limit=ns.token_limit,
            timeout_s=ns.timeout,
        )
    else:
        out = {"ok": False, "error": f"Sous-commande inconnue : {ns.subcommand}"}

    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
