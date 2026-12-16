#!/usr/bin/env python3
"""File d'attente FIFO devant Claude Code CLI (.110:8085, 0 EUR).

Exécute les tâches séquentiellement en mode `--bare` (contexte 32k neuf à
chaque tâche, sans saturation IDE) et attend automatiquement que le slot
`.110:8085` soit libre (`is_processing == false`) pour éviter toute contention.
Utilisable en CLI par l'humain ou pilotable par Gladys (`manage_claude_queue`).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from gladys_webhook_emit import emit_webhook  # noqa: E402

DEFAULT_QUEUE_PATH = REPO_ROOT / "docs" / "claude_queue.json"
DEFAULT_LOG_DIR = REPO_ROOT / "logs" / "claude_queue"
DEFAULT_MESURES_PATH = DEFAULT_LOG_DIR / "mesures.jsonl"
DEFAULT_TASK_TIMEOUT_S = 1800
DEFAULT_VERIFY_TIMEOUT_S = 300
VALID_WIN10_PROFILES = ("coder", "qwen3", "gemma4", "inkling2", "qwen4")
SLOTS_URL = os.environ.get("LBG_CLAUDE_SLOTS_URL", "http://192.168.0.110:8085/slots")
WIN10_OLLAMA_URL = os.environ.get("LBG_WIN10_LLAMA_URL", "http://192.168.0.10:8085/v1/models")
WIN10_AGENT_URL = os.environ.get("LBG_WIN10_AGENT_URL", "http://192.168.0.10:5005")
STRATA_URL = os.environ.get("LBG_STRATA_URL", "http://192.168.0.10:8080")
CLAUDE_SETTINGS = os.path.expanduser("~/.claude/settings.json")
CLAUDE_SETTINGS_WIN10 = os.path.expanduser("~/.claude/settings-win10.json")
CLAUDE_SETTINGS_STRATA = os.path.expanduser("~/.claude/settings-strata.json")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_slot_110(timeout_s: float = 2.0) -> dict[str, Any]:
    """Interroge /slots sur .110:8085 pour savoir si le serveur est libre."""
    try:
        with urllib.request.urlopen(SLOTS_URL, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        if isinstance(data, list) and data:
            slot = data[0]
            return {
                "reachable": True,
                "busy": bool(slot.get("is_processing", False)),
                "n_ctx": slot.get("n_ctx"),
                "prompt_tokens": slot.get("n_prompt_tokens"),
                "processed_tokens": slot.get("n_prompt_tokens_processed"),
            }
        return {"reachable": True, "busy": False}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {"reachable": False, "busy": True, "error": str(exc)}


def load_queue(queue_path: Path = DEFAULT_QUEUE_PATH) -> dict[str, Any]:
    if not queue_path.exists():
        return {"version": 1, "tasks": []}
    return json.loads(queue_path.read_text(encoding="utf-8"))


def save_queue(data: dict[str, Any], queue_path: Path = DEFAULT_QUEUE_PATH) -> None:
    queue_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = queue_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(queue_path)


def wait_for_free_slot(poll_seconds: int = 15, max_wait_seconds: int = 0) -> bool:
    """Attend que le slot .110:8085 soit libre. Retourne True si libre."""
    waited = 0
    while True:
        st = check_slot_110()
        if st.get("reachable") and not st.get("busy"):
            return True
        if max_wait_seconds > 0 and waited >= max_wait_seconds:
            return False
        print(
            f"[{_now_iso()}] Slot .110 occupé/indispo ({st}), nouvelle vérif dans {poll_seconds}s...",
            flush=True,
        )
        time.sleep(poll_seconds)
        waited += poll_seconds


def check_win10_gpu(timeout_s: float = 2.0) -> dict[str, Any]:
    """Vérifie si llama-server GPU (.10:8085) est joignable."""
    try:
        with urllib.request.urlopen(WIN10_OLLAMA_URL, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        models = [m.get("id") or m.get("name", "") for m in (data.get("data") or data.get("models") or [])]
        return {"reachable": True, "busy": False, "backend": "win10", "models_count": len(models), "models": models}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {"reachable": False, "busy": True, "backend": "win10", "error": str(exc)}


def _read_strata_token() -> str:
    env_tok = (os.environ.get("LBG_STRATA_API_KEY") or "").strip()
    if env_tok:
        return env_tok
    cfg_path = Path(CLAUDE_SETTINGS_STRATA)
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            tok = str((data.get("env") or {}).get("ANTHROPIC_AUTH_TOKEN") or "").strip()
            return tok
        except Exception:
            return ""
    return ""


def check_strata_gpu(timeout_s: float = 2.0) -> dict[str, Any]:
    """Vérifie si Strata GPU (.10:8080) est joignable (sans jamais exposer le token)."""
    url = STRATA_URL.rstrip("/") + "/v1/models"
    headers = {"Accept": "application/json"}
    token = _read_strata_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        models = [m.get("id") or m.get("name", "") for m in (data.get("data") or data.get("models") or [])]
        return {"reachable": True, "busy": False, "backend": "strata", "models_count": len(models), "models": models}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {"reachable": False, "busy": True, "backend": "strata", "error": str(exc)}


def switch_win10_profile(profile: str = "coder", timeout_s: float = 45.0) -> dict[str, Any]:
    """Demande à Agent_IA (.10:5005) de basculer llama-server sur le profil souhaité (coder/qwen3/gemma4)."""
    url = WIN10_AGENT_URL.rstrip("/") + "/llama/switch"
    payload = json.dumps({"profile": profile, "wait_s": max(10.0, timeout_s - 5.0)}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {"ok": False, "unreachable_agent": True, "error": str(exc)}


def cmd_switch(args: argparse.Namespace) -> int:
    res = switch_win10_profile(args.profile)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


def _resolve_claude_bin() -> str:
    """Résout le binaire `claude` même sous systemd/cron sans ~/.local/bin dans PATH."""
    env_bin = (os.environ.get("LBG_CLAUDE_BIN") or "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    local_bin = Path.home() / ".local" / "bin" / "claude"
    if local_bin.is_file() and os.access(local_bin, os.X_OK):
        return str(local_bin)
    found = shutil.which("claude")
    return found or "claude"


def _settings_for_backend(backend: str) -> str:
    if backend == "win10":
        return CLAUDE_SETTINGS_WIN10
    if backend == "strata":
        return CLAUDE_SETTINGS_STRATA
    return CLAUDE_SETTINGS


def build_claude_cmd(
    prompt: str,
    allowed_tools: str = "Read,Edit,Write,Glob,Grep,Bash",
    backend: str = "110",
) -> list[str]:
    settings_path = _settings_for_backend(backend)
    return [
        _resolve_claude_bin(),
        "--bare",
        "--strict-mcp-config",
        "--settings",
        settings_path,
        "--permission-mode",
        "acceptEdits",
        "--permission-prompts",
        "none",
        "--allowedTools",
        allowed_tools,
        "--output-format",
        "json",
        "--no-session-persistence",
        "-p",
        prompt,
    ]


def build_tech_lead_review_cmd(prompt: str, backend: str = "110") -> list[str]:
    """Construit la commande Claude CLI en mode Tech Lead lecture seule (aucun droit Edit/Write/Bash)."""
    settings_path = _settings_for_backend(backend)
    return [
        _resolve_claude_bin(),
        "--bare",
        "--strict-mcp-config",
        "--settings",
        settings_path,
        "--permission-mode",
        "plan",
        "--allowedTools",
        "Read,Glob,Grep",
        "--output-format",
        "json",
        "--no-session-persistence",
        "-p",
        prompt,
    ]


def build_tech_lead_review_prompt(
    task: dict[str, Any],
    diff_stat: str,
    diff_excerpt: str,
    verify_summary: str = "",
) -> str:
    """Construit le mandat du relecteur Tech Lead sans droit de modification."""
    title = str(task.get("title") or task.get("id") or "tâche")
    mandate = str(task.get("prompt") or "").strip()[:1500]
    parts = [
        f"RÔLE : Tech Lead sceptique (LECTURE SEULE). Tu n'as AUCUN droit de modifier les fichiers pour '{title}'.",
        f"MANDAT INITIAL :\n{mandate}",
        f"GIT DIFF --STAT :\n{diff_stat.strip() or '(aucun diff)'}",
        f"EXTRAIT GIT DIFF (borné) :\n{diff_excerpt[:12000].strip() or '(aucun diff)'}",
    ]
    if verify_summary.strip():
        parts.append(f"STATUT CI :\n{verify_summary.strip()[:1200]}")
    parts.append(
        "CONSIGNE : vérifie les risques (types/null, sécurité, règles AGENTS.md, régressions, duplication). "
        "Ne modifie rien. Termine OBLIGATOIREMENT par une ligne exacte :\n"
        "VERDICT: VALIDE\nou\nVERDICT: A_REFAIRE\n"
        "suivie de 3 à 6 puces factuelles."
    )
    return "\n\n".join(parts)


def parse_tech_lead_verdict(raw_output: str) -> dict[str, Any]:
    """Extrait le verdict structuré d'une sortie JSON ou texte du Tech Lead."""
    raw = (raw_output or "").strip()
    text = raw
    if raw:
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict) and isinstance(obj.get("result"), str):
                text = obj["result"]
        except Exception:
            for line in reversed(raw.splitlines()):
                line_s = line.strip()
                if line_s.startswith("{") and line_s.endswith("}"):
                    try:
                        obj = json.loads(line_s)
                        if isinstance(obj, dict) and isinstance(obj.get("result"), str):
                            text = obj["result"]
                            break
                    except Exception:
                        continue

    match = re.search(r"VERDICT\s*:\s*(VALID[EÉ]|A_REFAIRE|À_REFAIRE|A\s+REFAIRE)\b", text, flags=re.IGNORECASE)
    if not match:
        return {"verdict": "inconnu", "passed": False, "summary": text[-600:].strip()}
    token = match.group(1).upper().replace("É", "E").replace("À", "A").replace(" ", "_")
    verdict = "valide" if token == "VALIDE" else "a_refaire"
    return {"verdict": verdict, "passed": verdict == "valide", "summary": text[-800:].strip()}


def run_tech_lead_review(
    task: dict[str, Any],
    *,
    backend: str = "110",
    env: dict[str, str],
    timeout_s: int = 300,
    verify_summary: str = "",
) -> dict[str, Any]:
    """Exécute la passe Tech Lead lecture seule sur le diff courant."""
    diff_stat_proc = subprocess.run(
        ["git", "diff", "--stat"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    diff_proc = subprocess.run(
        ["git", "diff"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    review_prompt = build_tech_lead_review_prompt(
        task,
        diff_stat_proc.stdout or "",
        (diff_proc.stdout or "")[:12000],
        verify_summary=verify_summary,
    )
    cmd = build_tech_lead_review_cmd(review_prompt, backend=backend)
    timed_out = False
    stdout_text = ""
    stderr_text = ""
    rc = 1
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=max(30, int(timeout_s)),
            check=False,
        )
        rc = proc.returncode
        stdout_text = proc.stdout or ""
        stderr_text = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        rc = 124
        stdout_text = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr_text = (
            (exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or ""))
            + f"\n[TIMEOUT REVIEW] Dépassement du délai ({timeout_s}s)."
        )

    parsed = parse_tech_lead_verdict(stdout_text)
    ok = (not timed_out) and rc == 0 and bool(parsed["passed"])
    return {
        "ok": ok,
        "verdict": parsed["verdict"],
        "rc": rc,
        "timed_out": timed_out,
        "summary": parsed["summary"],
        "stdout": stdout_text,
        "stderr": stderr_text,
    }


def extract_claude_usage(stdout: str) -> dict[str, Any]:
    """Extrait les compteurs tokens/tours/coût depuis la sortie `--output-format json` de Claude CLI."""
    zero = {"requetes": 0, "entree": 0, "sortie": 0, "cache": 0, "cost_usd": 0.0}
    raw = (stdout or "").strip()
    if not raw:
        return zero

    parsed: dict[str, Any] | None = None
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            parsed = obj
    except Exception:
        for line in reversed(raw.splitlines()):
            line_s = line.strip()
            if not (line_s.startswith("{") and line_s.endswith("}")):
                continue
            try:
                obj = json.loads(line_s)
                if isinstance(obj, dict):
                    parsed = obj
                    break
            except Exception:
                continue

    if not parsed:
        return zero

    usage = parsed.get("usage") if isinstance(parsed.get("usage"), dict) else {}
    in_tok = int(usage.get("input_tokens") or 0)
    out_tok = int(usage.get("output_tokens") or 0)
    cache_tok = int(usage.get("cache_read_input_tokens") or 0) + int(usage.get("cache_creation_input_tokens") or 0)
    num_turns = int(parsed.get("num_turns") or 1)
    cost_usd = float(parsed.get("total_cost_usd") or 0.0)
    return {
        "requetes": max(1, num_turns),
        "entree": in_tok,
        "sortie": out_tok,
        "cache": cache_tok,
        "cost_usd": round(cost_usd, 6),
    }


def append_mesure(record: dict[str, Any], path: Path = DEFAULT_MESURES_PATH) -> None:
    """Ajoute une ligne JSONL de télémétrie (format inspiré d'OpenSource Lab mesures.jsonl)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def summarize_mesures(path: Path = DEFAULT_MESURES_PATH, limit: int = 20) -> dict[str, Any]:
    """Agrège les statistiques de runs depuis `mesures.jsonl`."""
    if not path.is_file():
        return {
            "ok": True,
            "path": str(path),
            "total": 0,
            "ok_count": 0,
            "hors_delai_count": 0,
            "echec_count": 0,
            "total_duree_s": 0.0,
            "tokens": {"entree": 0, "sortie": 0, "cache": 0},
            "by_profile": {},
            "recent": [],
        }

    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            item = json.loads(s)
            if isinstance(item, dict):
                records.append(item)
        except Exception:
            continue

    ok_count = 0
    hors_delai_count = 0
    echec_count = 0
    total_duree = 0.0
    tot_in = 0
    tot_out = 0
    tot_cache = 0
    by_profile: dict[str, dict[str, Any]] = {}

    for rec in records:
        fin = str(rec.get("fin") or "")
        if fin == "ok":
            ok_count += 1
        elif fin == "hors_delai":
            hors_delai_count += 1
        else:
            echec_count += 1
        dur = float(rec.get("duree_s") or 0.0)
        total_duree += dur
        tot_in += int(rec.get("entree") or 0)
        tot_out += int(rec.get("sortie") or 0)
        tot_cache += int(rec.get("cache") or 0)

        key = f"{rec.get('backend', '110')}:{rec.get('profile') or 'default'}"
        bucket = by_profile.setdefault(
            key,
            {"runs": 0, "ok": 0, "hors_delai": 0, "duree_s": 0.0, "entree": 0, "sortie": 0, "cache": 0},
        )
        bucket["runs"] += 1
        if fin == "ok":
            bucket["ok"] += 1
        elif fin == "hors_delai":
            bucket["hors_delai"] += 1
        bucket["duree_s"] = round(bucket["duree_s"] + dur, 2)
        bucket["entree"] += int(rec.get("entree") or 0)
        bucket["sortie"] += int(rec.get("sortie") or 0)
        bucket["cache"] += int(rec.get("cache") or 0)

    safe_limit = max(1, min(int(limit or 20), 200))
    return {
        "ok": True,
        "path": str(path),
        "total": len(records),
        "ok_count": ok_count,
        "hors_delai_count": hors_delai_count,
        "echec_count": echec_count,
        "total_duree_s": round(total_duree, 2),
        "tokens": {"entree": tot_in, "sortie": tot_out, "cache": tot_cache},
        "by_profile": by_profile,
        "recent": records[-safe_limit:],
    }


def build_atomic_prompt(
    piece: str,
    *,
    cotes: str = "",
    ref_images: list[str] | None = None,
    dod: str = "",
    notes_file: str = "NOTES.md",
) -> str:
    """Construit un mandat atomique selon les 3 règles OpenSource Lab (1 pièce, cotes/ref, exécution+NOTES)."""
    parts = [
        f"RÈGLE 1 (UNE SEULE PIÈCE) : réalise uniquement '{piece.strip()}'.",
        f"RÈGLE 2 (MÉTHODE) : lis d'abord `{notes_file}` s'il existe, réfléchis brièvement, écris vite une V1 fonctionnelle puis itère par petites retouches.",
    ]
    if (cotes or "").strip():
        parts.append(f"COTES & CONTRAINTES :\n{cotes.strip()}")
    if ref_images:
        refs = "\n".join(f"- {img}" for img in ref_images if str(img).strip())
        if refs:
            parts.append(f"IMAGES DE RÉFÉRENCE À INSPECTER :\n{refs}")
    if (dod or "").strip():
        parts.append(f"RÈGLE 3 (EXÉCUTION RÉELLE & DoD) : exécute les vérifications suivantes et corrige toute erreur exacte :\n{dod.strip()}")
    parts.append(f"FIN : mets à jour `{notes_file}` en 40 lignes max (fichiers, fonctions utiles, état).")
    return "\n\n".join(parts)


def run_task(
    task: dict[str, Any],
    queue_data: dict[str, Any],
    queue_path: Path,
    dry_run: bool = False,
    backend: str = "110",
    timeout_s: int = DEFAULT_TASK_TIMEOUT_S,
    verify_timeout_s: int = DEFAULT_VERIFY_TIMEOUT_S,
    profile: str = "",
    mesures_path: Path = DEFAULT_MESURES_PATH,
    review_pass: bool = False,
    review_timeout_s: int = 300,
) -> bool:
    tid = str(task["id"])
    DEFAULT_LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_file = DEFAULT_LOG_DIR / f"{tid}.log"

    eff_timeout = max(30, int(task.get("timeout_s") or timeout_s or DEFAULT_TASK_TIMEOUT_S))
    eff_verify_timeout = max(15, int(task.get("verify_timeout_s") or verify_timeout_s or DEFAULT_VERIFY_TIMEOUT_S))
    eff_profile = str(task.get("model_profile") or profile or ("default" if backend == "110" else "coder")).strip()

    cmd = build_claude_cmd(str(task["prompt"]), backend=backend)
    if dry_run:
        print(f"[DRY-RUN] {tid} (timeout={eff_timeout}s) -> {' '.join(cmd[:8])} ... -p <{len(task['prompt'])} chars>")
        return True

    log_file_str = str(log_file.relative_to(REPO_ROOT)) if log_file.is_relative_to(REPO_ROOT) else str(log_file)
    task["status"] = "running"
    task["started_at"] = _now_iso()
    task["log_file"] = log_file_str
    save_queue(queue_data, queue_path)

    env = os.environ.copy()
    local_bin_dir = str(Path.home() / ".local" / "bin")
    cur_path = env.get("PATH", "")
    if local_bin_dir not in cur_path.split(":"):
        env["PATH"] = f"{local_bin_dir}:{cur_path}" if cur_path else local_bin_dir
    env.setdefault("ANTHROPIC_API_KEY", "ollama")

    print(f"[{_now_iso()}] Lancement tâche {tid} (timeout={eff_timeout}s) : {task.get('title', '')}", flush=True)
    t0 = time.monotonic()
    timed_out = False
    stdout_text = ""
    stderr_text = ""
    rc = 1

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=eff_timeout,
            check=False,
        )
        rc = proc.returncode
        stdout_text = proc.stdout or ""
        stderr_text = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        rc = 124
        stdout_text = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr_text = (
            (exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or ""))
            + f"\n[TIMEOUT] Dépassement du délai maximal ({eff_timeout}s)."
        )

    log_text = f"=== CMD ===\n{' '.join(cmd)}\n\n=== RC: {rc} (timeout={timed_out}) ===\n"
    log_text += f"=== STDOUT ===\n{stdout_text}\n\n=== STDERR ===\n{stderr_text}\n"

    verify_ok = not timed_out
    verify_timed_out = False
    verify_summary = ""
    verify_cmd = str(task.get("verify_cmd") or "").strip()
    if not timed_out and rc == 0 and verify_cmd:
        print(f"[{_now_iso()}] Vérification CI ({tid}) : {verify_cmd}", flush=True)
        try:
            vproc = subprocess.run(
                verify_cmd,
                cwd=str(REPO_ROOT),
                env=env,
                shell=True,
                capture_output=True,
                text=True,
                timeout=eff_verify_timeout,
                check=False,
            )
            verify_ok = vproc.returncode == 0
            verify_summary = f"verify_cmd={verify_cmd} rc={vproc.returncode}\n{(vproc.stdout or '')[-500:]}"
            log_text += f"\n=== VERIFY ({verify_cmd}) RC: {vproc.returncode} ===\n"
            log_text += f"{vproc.stdout}\n{vproc.stderr}\n"
        except subprocess.TimeoutExpired as exc:
            verify_ok = False
            verify_timed_out = True
            v_out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            v_err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            verify_summary = f"verify_cmd={verify_cmd} TIMEOUT ({eff_verify_timeout}s)"
            log_text += f"\n=== VERIFY TIMEOUT ({eff_verify_timeout}s) ===\n{v_out}\n{v_err}\n"

    do_review = bool(review_pass or task.get("review_pass", False))
    review_ok = True
    review_timed_out = False
    review_verdict = "skipped"
    review_summary = ""
    if do_review and not timed_out and rc == 0 and verify_ok:
        print(f"[{_now_iso()}] Passe Tech Lead lecture seule ({tid})...", flush=True)
        review_res = run_tech_lead_review(
            task,
            backend=backend,
            env=env,
            timeout_s=review_timeout_s,
            verify_summary=verify_summary,
        )
        review_ok = bool(review_res.get("ok"))
        review_timed_out = bool(review_res.get("timed_out"))
        review_verdict = str(review_res.get("verdict") or "inconnu")
        review_summary = str(review_res.get("summary") or "")
        log_text += (
            f"\n=== TECH LEAD REVIEW (verdict={review_verdict}, rc={review_res.get('rc')}) ===\n"
            f"{review_res.get('stdout', '')}\n{review_res.get('stderr', '')}\n"
        )

    duree_s = round(time.monotonic() - t0, 2)
    log_file.write_text(log_text, encoding="utf-8")

    ok = (not timed_out) and rc == 0 and verify_ok and review_ok
    if timed_out or verify_timed_out or review_timed_out:
        fin = "hors_delai"
    elif ok:
        fin = "ok"
    elif rc == 0 and not verify_ok:
        fin = "echec_verify"
    elif rc == 0 and verify_ok and not review_ok:
        fin = "rejet_tech_lead"
    else:
        fin = "plantage"

    usage_stats = extract_claude_usage(stdout_text)
    append_mesure(
        {
            "task_id": tid,
            "title": task.get("title", ""),
            "backend": backend,
            "profile": eff_profile,
            "duree_s": duree_s,
            "fin": fin,
            "exit_code": rc,
            "verify_ok": verify_ok,
            "review_verdict": review_verdict,
            "requetes": usage_stats["requetes"],
            "entree": usage_stats["entree"],
            "sortie": usage_stats["sortie"],
            "cache": usage_stats["cache"],
            "horodatage": _now_iso(),
        },
        path=mesures_path,
    )

    # Recharge la file depuis le disque pour ne jamais écraser une tâche ajoutée pendant le run.
    latest_data = load_queue(queue_path)
    target_task = next((t for t in latest_data.get("tasks", []) if t.get("id") == tid), None)
    if target_task is None:
        target_task = task
        latest_data.setdefault("tasks", []).append(target_task)
    target_task["status"] = "done" if ok else "failed"
    target_task["finished_at"] = _now_iso()
    target_task["duree_s"] = duree_s
    target_task["fin"] = fin
    target_task["exit_code"] = rc
    target_task["verify_ok"] = verify_ok
    if do_review:
        target_task["review_verdict"] = review_verdict
        target_task["review_summary"] = review_summary
    target_task["log_file"] = log_file_str
    save_queue(latest_data, queue_path)
    emit_webhook(
        "claude_queue",
        {
            "event": "job_done" if ok else "job_failed",
            "status": "ok" if ok else ("timeout" if fin == "hors_delai" else "error"),
            "severity": "info" if ok else "warning",
            "no_wake": True,
            "task_id": tid,
            "backend": backend,
            "profile": eff_profile,
            "duree_s": duree_s,
            "fin": fin,
            "message": f"{tid} ({backend}/{eff_profile}) -> {fin} en {duree_s}s",
        },
    )
    print(f"[{_now_iso()}] Fin tâche {tid} -> {target_task['status']} ({fin}, {duree_s}s, log: {log_file})", flush=True)
    return ok


def cmd_list(args: argparse.Namespace) -> int:
    q = load_queue(Path(args.queue))
    slot = check_slot_110()
    if args.json:
        print(json.dumps({"slot_110": slot, "tasks": q.get("tasks", [])}, indent=2, ensure_ascii=False))
        return 0
    print(f"Slot .110:8085 -> {'OCCUPÉ' if slot.get('busy') else 'LIBRE'} ({slot})")
    for idx, t in enumerate(q.get("tasks", []), 1):
        print(f"  {idx}. [{t.get('status', 'pending'):7}] {t.get('id')} — {t.get('title', '')}")
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    qpath = Path(args.queue)
    q = load_queue(qpath)
    tasks = q.setdefault("tasks", [])
    if any(t.get("id") == args.id for t in tasks):
        print(f"Erreur: id '{args.id}' déjà présent dans la file.", file=sys.stderr)
        return 2
    new_entry: dict[str, Any] = {
        "id": args.id,
        "title": args.title,
        "handoff": args.handoff or "",
        "prompt": args.prompt,
        "verify_cmd": args.verify_cmd or "",
        "status": "pending",
        "added_at": _now_iso(),
    }
    if getattr(args, "timeout", 0):
        new_entry["timeout_s"] = int(args.timeout)
    if getattr(args, "profile", ""):
        new_entry["model_profile"] = str(args.profile).strip()
    if getattr(args, "review", False):
        new_entry["review_pass"] = True
    tasks.append(new_entry)
    save_queue(q, qpath)
    print(f"Tâche '{args.id}' ajoutée à {qpath}.")
    return 0


def cmd_set_status(args: argparse.Namespace) -> int:
    qpath = Path(args.queue)
    q = load_queue(qpath)
    for t in q.get("tasks", []):
        if t.get("id") == args.id:
            t["status"] = args.status
            t["updated_at"] = _now_iso()
            save_queue(q, qpath)
            print(f"Tâche '{args.id}' -> {args.status}.")
            return 0
    print(f"Erreur: id '{args.id}' introuvable.", file=sys.stderr)
    return 2


def cmd_run(args: argparse.Namespace) -> int:
    qpath = Path(args.queue)
    while True:
        q = load_queue(qpath)
        pending = [t for t in q.get("tasks", []) if t.get("status") == "pending"]
        if not pending:
            print("Aucune tâche pending dans la file.")
            return 0
        if not args.dry_run:
            if args.backend == "win10":
                desired_profile = str(pending[0].get("model_profile") or getattr(args, "profile", "auto") or "auto").strip().lower()
                if desired_profile in VALID_WIN10_PROFILES:
                    sw = switch_win10_profile(desired_profile)
                    if sw.get("busy_comfyui"):
                        print(f"ComfyUI actif sur .10 — attente différée ({sw.get('detail')}).", file=sys.stderr)
                        return 3
                    if sw.get("ok"):
                        print(f"[{_now_iso()}] Win10 GPU prêt (profil={desired_profile}, active={sw.get('active_profile') or desired_profile}).", flush=True)
                st = check_win10_gpu()
                if not st.get("reachable"):
                    print(f"Backend win10 indisponible ({st}).", file=sys.stderr)
                    return 3
            elif args.backend == "strata":
                st = check_strata_gpu()
                if not st.get("reachable"):
                    print(f"Backend strata indisponible ({st}).", file=sys.stderr)
                    return 3
            else:
                free = wait_for_free_slot(poll_seconds=args.poll, max_wait_seconds=args.max_wait)
                if not free:
                    print("Timeout d'attente du slot .110:8085.", file=sys.stderr)
                    return 3
        eff_profile = str(pending[0].get("model_profile") or getattr(args, "profile", "") or "").strip()
        ok = run_task(
            pending[0],
            q,
            qpath,
            dry_run=args.dry_run,
            backend=args.backend,
            timeout_s=int(getattr(args, "timeout", DEFAULT_TASK_TIMEOUT_S) or DEFAULT_TASK_TIMEOUT_S),
            profile=eff_profile,
            mesures_path=Path(getattr(args, "mesures", str(DEFAULT_MESURES_PATH))),
            review_pass=bool(getattr(args, "review", False)),
        )
        if not args.all:
            return 0 if ok else 1
        if not ok and args.stop_on_error:
            return 1
        if args.dry_run:
            return 0


def _print_metrics_text(path: Path, limit: int) -> int:
    s = summarize_mesures(path, limit=limit)
    toks = s["tokens"]
    print(
        f"Mesures ({s['path']}) : {s['total']} runs | ok={s['ok_count']} | hors_delai={s['hors_delai_count']} | "
        f"echecs={s['echec_count']} | duree_totale={s['total_duree_s']}s | "
        f"tokens(in={toks['entree']}, out={toks['sortie']}, cache={toks['cache']})"
    )
    for rec in s["recent"]:
        print(
            f"  - [{rec.get('fin', '?'):12}] {rec.get('task_id')} ({rec.get('backend')}:{rec.get('profile')}) "
            f"{rec.get('duree_s', 0)}s in={rec.get('entree', 0)} out={rec.get('sortie', 0)}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="File d'attente FIFO devant Claude Code CLI (.110:8085)")
    p.add_argument("--queue", default=str(DEFAULT_QUEUE_PATH), help="Chemin du fichier JSON de file")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="Affiche la file et l'état du slot .110")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_add = sub.add_parser("add", help="Ajoute une tâche à la file")
    p_add.add_argument("--id", required=True)
    p_add.add_argument("--title", required=True)
    p_add.add_argument("--prompt", required=True)
    p_add.add_argument("--handoff", default="")
    p_add.add_argument("--verify-cmd", default="")
    p_add.add_argument("--timeout", type=int, default=0, help="Timeout dur (s) spécifique à la tâche")
    p_add.add_argument("--profile", default="", help="Profil modèle Win10 optionnel (coder/qwen3/gemma4/inkling2/qwen4)")
    p_add.add_argument("--review", action="store_true", help="Active la passe Tech Lead lecture seule après vérification CI")
    p_add.set_defaults(func=cmd_add)

    p_set = sub.add_parser("set-status", help="Change le statut d'une tâche (pending/done/skipped/failed)")
    p_set.add_argument("--id", required=True)
    p_set.add_argument("--status", required=True, choices=["pending", "done", "skipped", "failed"])
    p_set.set_defaults(func=cmd_set_status)

    p_run = sub.add_parser("run", help="Exécute la prochaine tâche (ou toute la file avec --all)")
    p_run.add_argument("--backend", choices=["110", "win10", "strata"], default="110", help="Backend LLM (.110 CPU H24, win10 :8085 ou strata :8080 RTX 3060 GPU)")
    p_run.add_argument("--profile", choices=["auto", *VALID_WIN10_PROFILES], default="coder", help="Profil modèle Win10 GPU (bascule auto via Agent_IA :5005)")
    p_run.add_argument("--all", action="store_true", help="Enchaîne toutes les tâches pending")
    p_run.add_argument("--poll", type=int, default=15, help="Intervalle (s) de vérification du slot .110")
    p_run.add_argument("--max-wait", type=int, default=0, help="Attente max (s) avant abandon (0=infini)")
    p_run.add_argument("--timeout", type=int, default=DEFAULT_TASK_TIMEOUT_S, help="Timeout dur (s) par tâche (défaut 1800)")
    p_run.add_argument("--mesures", default=str(DEFAULT_MESURES_PATH), help="Chemin du journal JSONL de mesures")
    p_run.add_argument("--stop-on-error", action="store_true", help="Arrête la file si une tâche échoue")
    p_run.add_argument("--review", action="store_true", help="Force la passe Tech Lead lecture seule après CI")
    p_run.add_argument("--dry-run", action="store_true")
    p_run.set_defaults(func=cmd_run)

    p_sw = sub.add_parser("switch", help="Bascule automatiquement le modèle GPU actif sur Windows .10:8085")
    p_sw.add_argument("--profile", required=True, choices=list(VALID_WIN10_PROFILES))
    p_sw.set_defaults(func=cmd_switch)

    p_met = sub.add_parser("metrics", help="Affiche la synthèse de télémétrie logs/claude_queue/mesures.jsonl")
    p_met.add_argument("--mesures", default=str(DEFAULT_MESURES_PATH))
    p_met.add_argument("--limit", type=int, default=20)
    p_met.add_argument("--json", action="store_true")
    p_met.set_defaults(
        func=lambda a: (
            print(json.dumps(summarize_mesures(Path(a.mesures), limit=a.limit), indent=2, ensure_ascii=False))
            or 0
        )
        if a.json
        else _print_metrics_text(Path(a.mesures), a.limit)
    )

    args = p.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
