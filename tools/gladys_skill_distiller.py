#!/usr/bin/env python3
"""Moteur déterministe de distillation de skills LBG (adaptation `sybil-solutions/skill-distill`).

- Stdlib uniquement (100 % testable hors ligne).
- Stockage : `.agents/skills/distilled/<slug>/SKILL.md` + `manifest.json`.
- Cibles locales 0 € :
  * `qwen3_110` : `claude -p --bare --strict-mcp-config` sur `.110:8085` (slot unique).
  * `qwen4_10`  : API OpenAI-compatible Strata `.10:8080/v1/chat/completions` (`enable_thinking: false`).
- Garde-fous : anti path-traversal sur `slug`, redaction secrets, `dry_run=True` par défaut sur `trial`,
  et promotion vers `accepted` réservée aux skills ayant au moins 1 trial réussi (sauf `force=True`).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILLS_DIR = REPO_ROOT / ".agents" / "skills" / "distilled"
DEFAULT_CLAUDE_SETTINGS = Path.home() / ".claude" / "settings.json"
DEFAULT_SLOTS_110_URL = "http://192.168.0.110:8085/slots"
DEFAULT_QWEN4_8085_URL = "http://192.168.0.10:8085"
DEFAULT_STRATA_URL = "http://192.168.0.10:8080"


def resolve_qwen4_endpoint(preferred_url: str = "") -> str:
    """Résout l'endpoint OpenAI-compatible Qwen 4 (priorité : param > env > :8085 MTP > :8080 Strata)."""
    explicit = (preferred_url or os.getenv("LBG_QWEN4_URL") or "").strip().rstrip("/")
    if explicit:
        return explicit[:-3] if explicit.endswith("/v1") else explicit
    for base in (DEFAULT_QWEN4_8085_URL, DEFAULT_STRATA_URL):
        try:
            req = urllib.request.Request(f"{base}/v1/models", headers={"Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                if 200 <= getattr(resp, "status", 200) < 300:
                    return base
        except Exception:
            continue
    return DEFAULT_QWEN4_8085_URL

VALID_STUDENTS = ("qwen3_110", "qwen4_10")
VALID_STATUSES = ("draft", "verified", "accepted")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,48}$")

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-+/=]{12,}"),
    re.compile(r"(?i)((?:api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?)([^\s'\",;]{8,})"),
    re.compile(r"\b(sk-[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_\-]{20,}|xox[baprs]-[A-Za-z0-9\-]{10,})\b"),
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def redact_secrets(text: str) -> str:
    out = str(text or "")
    out = _SECRET_PATTERNS[0].sub(r"\1[REDACTED]", out)
    out = _SECRET_PATTERNS[1].sub(r"\1[REDACTED]", out)
    out = _SECRET_PATTERNS[2].sub("[REDACTED]", out)
    return out


def validate_slug(slug: str) -> str:
    clean = (slug or "").strip().lower()
    if not _SLUG_RE.match(clean):
        raise ValueError(
            f"Slug invalide '{slug}' : attendu 2-49 caractères [a-z0-9_-] commençant par alphanumérique."
        )
    return clean


def _resolve_skill_dir(slug: str, skills_dir: Path | None = None) -> tuple[str, Path]:
    clean = validate_slug(slug)
    base = (skills_dir or DEFAULT_SKILLS_DIR).resolve()
    target = (base / clean).resolve()
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise ValueError(f"Chemin skill hors répertoire autorisé : {slug}") from exc
    return clean, target


def _load_strata_api_key() -> str:
    key = (os.getenv("LBG_GLADYS_TURBO_API_KEY") or "").strip()
    if key:
        return key
    env_file = Path.home() / ".config" / "lbg" / "gladys_dev_worker.env"
    if env_file.is_file():
        try:
            for raw in env_file.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == "LBG_GLADYS_TURBO_API_KEY":
                    return v.strip().strip('"').strip("'")
        except OSError:
            pass
    return ""


def check_qwen3_110_slot(url: str = DEFAULT_SLOTS_110_URL, timeout_s: float = 2.5) -> dict[str, Any]:
    """Sonde le slot unique `.110:8085/slots` avant un tir live `claude -p`."""
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        if isinstance(data, list) and data:
            busy = bool(data[0].get("is_processing"))
            return {"reachable": True, "slot_free": not busy, "is_processing": busy}
        return {"reachable": True, "slot_free": True, "is_processing": False}
    except Exception as exc:
        return {"reachable": False, "slot_free": False, "error": f"{type(exc).__name__}: {exc}"}


def render_skill_markdown(
    *,
    slug: str,
    task_name: str,
    description: str,
    student: str,
    prompt: str,
    steps: list[str],
    pitfalls: list[str] | None = None,
    verify_cmd: str = "",
    version: int = 1,
) -> str:
    safe_task = redact_secrets(task_name.strip() or slug)
    safe_desc = redact_secrets(description.strip() or f"Recette distillée pour {safe_task} ({student}).")
    safe_prompt = redact_secrets(prompt.strip())
    clean_steps = [redact_secrets(s.strip()) for s in steps if s and s.strip()]
    clean_pitfalls = [redact_secrets(p.strip()) for p in (pitfalls or []) if p and p.strip()]
    safe_verify = redact_secrets(verify_cmd.strip())

    lines = [
        "---",
        f"name: {slug}",
        f"description: {safe_desc}",
        f"student: {student}",
        f"version: {version}",
        "---",
        "",
        f"# {safe_task}",
        "",
        f"- **Modèle cible (0 €)** : `{student}`",
        f"- **Version** : `v{version}`",
        "",
        "## Prompt de référence",
        "",
        safe_prompt,
        "",
        "## Étapes exactes",
        "",
    ]
    if clean_steps:
        for idx, st in enumerate(clean_steps, start=1):
            lines.append(f"{idx}. {st}")
    else:
        lines.append("1. Lire les fichiers cibles avant toute édition et appliquer le changement minimal.")
    lines.append("")

    if clean_pitfalls:
        lines.extend(["## Pièges à éviter", ""])
        for pf in clean_pitfalls:
            lines.append(f"- {pf}")
        lines.append("")

    lines.extend(["## Critère de preuve objectif", ""])
    if safe_verify:
        lines.extend(["```bash", safe_verify, "```", ""])
    else:
        lines.append("Fournir une preuve vérifiable (`ruff check`, tests ciblés ou `git diff` propre).")
        lines.append("")

    lines.extend(
        [
            "## Garde-fous LBG",
            "",
            "- Zéro secret / clé API en clair dans les fichiers ou sorties.",
            "- Zéro mutation dure LLM libre (économie, combat, craft, quête, réputation).",
            "- Aucune nouvelle feature dans les dépôts legacy (`LBG_IA_MMORPG`, `new_mmo`, Core3).",
            "",
        ]
    )
    return "\n".join(lines)


def draft_skill(
    *,
    slug: str,
    task_name: str,
    prompt: str,
    steps: list[str] | None = None,
    pitfalls: list[str] | None = None,
    verify_cmd: str = "",
    student: str = "qwen3_110",
    description: str = "",
    skills_dir: Path | None = None,
) -> dict[str, Any]:
    """Crée ou met à jour (version +1) un skill distillé et son manifest.json."""
    clean_slug, target_dir = _resolve_skill_dir(slug, skills_dir)
    target_student = (student or "qwen3_110").strip().lower()
    if target_student not in VALID_STUDENTS:
        return {"ok": False, "error": f"Student invalide '{student}' (attendu: {', '.join(VALID_STUDENTS)})."}
    clean_prompt = redact_secrets((prompt or "").strip())
    if not clean_prompt:
        return {"ok": False, "error": "Le champ 'prompt' est requis pour distiller un skill."}

    clean_steps = [redact_secrets(s.strip()) for s in (steps or []) if s and s.strip()]
    clean_pitfalls = [redact_secrets(p.strip()) for p in (pitfalls or []) if p and p.strip()]
    clean_verify = redact_secrets((verify_cmd or "").strip())
    clean_name = redact_secrets((task_name or clean_slug).strip())

    manifest_path = target_dir / "manifest.json"
    prev_manifest: dict[str, Any] = {}
    if manifest_path.is_file():
        try:
            prev_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            prev_manifest = {}

    version = int(prev_manifest.get("version") or 0) + 1
    now = _now_iso()
    target_dir.mkdir(parents=True, exist_ok=True)

    skill_md = render_skill_markdown(
        slug=clean_slug,
        task_name=clean_name,
        description=description,
        student=target_student,
        prompt=clean_prompt,
        steps=clean_steps,
        pitfalls=clean_pitfalls,
        verify_cmd=clean_verify,
        version=version,
    )
    skill_path = target_dir / "SKILL.md"
    skill_path.write_text(skill_md, encoding="utf-8")

    manifest: dict[str, Any] = {
        "slug": clean_slug,
        "task_name": clean_name,
        "description": redact_secrets(description.strip() or f"Recette distillée pour {clean_name}."),
        "student": target_student,
        "prompt": clean_prompt,
        "steps": clean_steps,
        "pitfalls": clean_pitfalls,
        "verify_cmd": clean_verify,
        "version": version,
        "status": "draft",
        "trials": prev_manifest.get("trials") if isinstance(prev_manifest.get("trials"), list) else [],
        "created_at": str(prev_manifest.get("created_at") or now),
        "updated_at": now,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "ok": True,
        "slug": clean_slug,
        "version": version,
        "status": "draft",
        "student": target_student,
        "skill_path": str(skill_path),
        "manifest_path": str(manifest_path),
    }


def list_skills(*, skills_dir: Path | None = None) -> dict[str, Any]:
    base = (skills_dir or DEFAULT_SKILLS_DIR).resolve()
    items: list[dict[str, Any]] = []
    if base.is_dir():
        for entry in sorted(base.iterdir()):
            if not entry.is_dir():
                continue
            mf = entry / "manifest.json"
            if not mf.is_file():
                continue
            try:
                data = json.loads(mf.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            trials = data.get("trials") if isinstance(data.get("trials"), list) else []
            items.append(
                {
                    "slug": data.get("slug") or entry.name,
                    "task_name": data.get("task_name") or entry.name,
                    "student": data.get("student") or "qwen3_110",
                    "version": int(data.get("version") or 1),
                    "status": data.get("status") or "draft",
                    "trials_count": len(trials),
                    "passed_trials": sum(1 for t in trials if isinstance(t, dict) and t.get("passed")),
                    "updated_at": data.get("updated_at") or "",
                }
            )
    return {"ok": True, "skills_dir": str(base), "count": len(items), "skills": items}


def show_skill(slug: str, *, skills_dir: Path | None = None) -> dict[str, Any]:
    clean_slug, target_dir = _resolve_skill_dir(slug, skills_dir)
    mf = target_dir / "manifest.json"
    sf = target_dir / "SKILL.md"
    if not mf.is_file() or not sf.is_file():
        return {"ok": False, "error": f"Skill distillé introuvable : '{clean_slug}'."}
    manifest = json.loads(mf.read_text(encoding="utf-8"))
    content = sf.read_text(encoding="utf-8")
    return {
        "ok": True,
        "slug": clean_slug,
        "skill_path": str(sf),
        "manifest_path": str(mf),
        "manifest": manifest,
        "skill_markdown": content,
    }


def build_student_command(
    student: str,
    prompt: str,
    skill_path: Path,
    workdir: Path,
    *,
    strata_url: str = DEFAULT_STRATA_URL,
    model_name: str = "qwen4-35b-a3b-ud-iq3_xxs",
) -> dict[str, Any]:
    """Construit la commande (`qwen3_110`) ou le payload HTTP (`qwen4_10`) pour exécuter un trial."""
    target = (student or "qwen3_110").strip().lower()
    if target not in VALID_STUDENTS:
        raise ValueError(f"Student invalide '{student}' (attendu: {', '.join(VALID_STUDENTS)}).")

    skill_text = skill_path.read_text(encoding="utf-8") if skill_path.is_file() else ""
    combined_prompt = (
        f"Applique strictement le skill suivant :\n\n{skill_text}\n\n"
        f"---\nMANDAT À EXÉCUTER (répertoire : {workdir}) :\n{prompt.strip()}"
    )

    if target == "qwen3_110":
        claude_bin = shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude")
        cmd = [
            claude_bin,
            "--bare",
            "--strict-mcp-config",
            "--settings",
            str(DEFAULT_CLAUDE_SETTINGS),
            "--permission-mode",
            "acceptEdits",
            "--permission-prompts",
            "none",
            "--allowedTools",
            "Read,Edit,Write,Glob,Grep",
            "--output-format",
            "json",
            "--no-session-persistence",
            "-p",
            combined_prompt,
        ]
        return {"student": target, "transport": "cli", "cmd": cmd, "cwd": str(workdir)}

    endpoint = f"{strata_url.rstrip('/')}/v1/chat/completions"
    payload = {
        "model": model_name,
        "messages": [
            {
                "role": "system",
                "content": "Tu es un exécutant technique LBG Studios. Suis exactement le SKILL.md fourni et réponds en français concis.",
            },
            {"role": "user", "content": combined_prompt},
        ],
        "temperature": 0.1,
        "max_tokens": 1200,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    return {"student": target, "transport": "http", "url": endpoint, "payload": payload}


def _call_strata_http(url: str, payload: dict[str, Any], *, timeout_s: int = 120) -> tuple[bool, str]:
    api_key = _load_strata_api_key()
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
        choices = body.get("choices") or []
        content = str(((choices[0].get("message") or {}).get("content")) or "") if choices else ""
        return True, redact_secrets(content[:800])
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}: {redact_secrets(str(exc))}"
    except Exception as exc:
        return False, redact_secrets(f"{type(exc).__name__}: {exc}")


def run_trial(
    slug: str,
    *,
    dry_run: bool = True,
    student: str | None = None,
    endpoint: str = "",
    max_timeout_s: int = 300,
    skills_dir: Path | None = None,
    check_slot_live: bool = False,
) -> dict[str, Any]:
    """Lance (ou simule en `dry_run=True`) un essai isolé du skill sur `qwen3_110` ou `qwen4_10`."""
    loaded = show_skill(slug, skills_dir=skills_dir)
    if not loaded.get("ok"):
        return loaded

    manifest = loaded["manifest"]
    clean_slug = loaded["slug"]
    skill_path = Path(loaded["skill_path"])
    manifest_path = Path(loaded["manifest_path"])
    target_student = (student or manifest.get("student") or "qwen3_110").strip().lower()
    if target_student not in VALID_STUDENTS:
        return {"ok": False, "error": f"Student invalide '{target_student}'."}

    resolved_qwen4_url = resolve_qwen4_endpoint(endpoint) if (target_student == "qwen4_10" and not dry_run) else (endpoint.strip().rstrip("/") or DEFAULT_QWEN4_8085_URL)

    slot_info: dict[str, Any] | None = None
    if target_student == "qwen3_110" and (check_slot_live or not dry_run):
        slot_info = check_qwen3_110_slot()

    if dry_run:
        with tempfile.TemporaryDirectory(prefix=f"lbg_distill_dry_{clean_slug}_") as tmp:
            plan = build_student_command(
                target_student,
                str(manifest.get("prompt") or ""),
                skill_path,
                Path(tmp),
                strata_url=resolved_qwen4_url,
            )
        # Redacter tout éventuel secret dans le plan affiché
        if "payload" in plan:
            plan["payload_preview_chars"] = len(json.dumps(plan["payload"]))
        return {
            "ok": True,
            "dry_run": True,
            "slug": clean_slug,
            "student": target_student,
            "verify_cmd": manifest.get("verify_cmd") or "",
            "slot_status": slot_info,
            "execution_plan": plan,
        }

    if target_student == "qwen3_110" and slot_info and not slot_info.get("slot_free", False):
        return {
            "ok": False,
            "slug": clean_slug,
            "student": target_student,
            "error": "Slot .110:8085 occupé ou injoignable — trial différé pour éviter toute contention.",
            "slot_status": slot_info,
        }

    t0 = time.monotonic()
    student_ok = False
    student_note = ""
    verify_ok: bool | None = None
    verify_note = ""

    with tempfile.TemporaryDirectory(prefix=f"lbg_distill_trial_{clean_slug}_") as tmp:
        workdir = Path(tmp)
        plan = build_student_command(
            target_student,
            str(manifest.get("prompt") or ""),
            skill_path,
            workdir,
            strata_url=resolved_qwen4_url,
        )
        if plan["transport"] == "cli":
            env = dict(os.environ)
            env.setdefault("ANTHROPIC_API_KEY", "ollama")
            try:
                proc = subprocess.run(
                    plan["cmd"],
                    cwd=str(workdir),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=max(30, min(int(max_timeout_s), 900)),
                    check=False,
                )
                student_ok = proc.returncode == 0
                raw_out = (proc.stdout or proc.stderr or "").strip()
                student_note = redact_secrets(raw_out[:500])
            except subprocess.TimeoutExpired:
                student_ok = False
                student_note = f"Timeout claude -p ({max_timeout_s}s)"
        else:
            student_ok, student_note = _call_strata_http(
                plan["url"],
                plan["payload"],
                timeout_s=max(30, min(int(max_timeout_s), 300)),
            )

        verify_cmd = str(manifest.get("verify_cmd") or "").strip()
        if student_ok and verify_cmd:
            try:
                vproc = subprocess.run(
                    verify_cmd,
                    shell=True,
                    cwd=str(workdir),
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=False,
                )
                verify_ok = vproc.returncode == 0
                verify_note = redact_secrets(((vproc.stdout or "") + "\n" + (vproc.stderr or "")).strip()[:400])
            except subprocess.TimeoutExpired:
                verify_ok = False
                verify_note = "Timeout verify_cmd (120s)"

    duration_s = round(time.monotonic() - t0, 2)
    passed = bool(student_ok and (verify_ok is not False))

    trial_record = {
        "timestamp": _now_iso(),
        "version": int(manifest.get("version") or 1),
        "student": target_student,
        "passed": passed,
        "student_ok": student_ok,
        "verify_ok": verify_ok,
        "duration_s": duration_s,
        "notes": student_note[:240],
        "verify_notes": verify_note[:240],
    }
    trials = manifest.get("trials") if isinstance(manifest.get("trials"), list) else []
    trials.append(trial_record)
    manifest["trials"] = trials[-20:]
    if passed and manifest.get("status") == "draft":
        manifest["status"] = "verified"
    manifest["updated_at"] = _now_iso()
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "ok": True,
        "dry_run": False,
        "slug": clean_slug,
        "student": target_student,
        "passed": passed,
        "status": manifest["status"],
        "trial": trial_record,
    }


def promote_skill(slug: str, *, force: bool = False, skills_dir: Path | None = None) -> dict[str, Any]:
    """Passe un skill distillé à `status: accepted` (après >=1 trial réussi, sauf force=True)."""
    loaded = show_skill(slug, skills_dir=skills_dir)
    if not loaded.get("ok"):
        return loaded
    manifest = loaded["manifest"]
    manifest_path = Path(loaded["manifest_path"])
    trials = manifest.get("trials") if isinstance(manifest.get("trials"), list) else []
    passed_count = sum(1 for t in trials if isinstance(t, dict) and t.get("passed"))

    if passed_count == 0 and not force:
        return {
            "ok": False,
            "slug": loaded["slug"],
            "error": "Aucun trial réussi enregistré : lance un trial ou utilise force=True après revue humaine.",
        }

    manifest["status"] = "accepted"
    manifest["updated_at"] = _now_iso()
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "ok": True,
        "slug": loaded["slug"],
        "status": "accepted",
        "passed_trials": passed_count,
    }


def status_summary(*, skills_dir: Path | None = None) -> dict[str, Any]:
    listing = list_skills(skills_dir=skills_dir)
    skills = listing["skills"]
    by_status = {s: 0 for s in VALID_STATUSES}
    for it in skills:
        st = str(it.get("status") or "draft")
        by_status[st] = by_status.get(st, 0) + 1
    return {
        "ok": True,
        "skills_dir": listing["skills_dir"],
        "total_skills": len(skills),
        "by_status": by_status,
        "students": list(VALID_STUDENTS),
        "slot_110": check_qwen3_110_slot(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Distillation de skills LBG vers modèles locaux 0 €.")
    parser.add_argument("--skills-dir", default=str(DEFAULT_SKILLS_DIR))
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status")
    sub.add_parser("list")

    p_show = sub.add_parser("show")
    p_show.add_argument("--slug", required=True)

    p_draft = sub.add_parser("draft")
    p_draft.add_argument("--slug", required=True)
    p_draft.add_argument("--task-name", default="")
    p_draft.add_argument("--description", default="")
    p_draft.add_argument("--prompt", required=True)
    p_draft.add_argument("--step", action="append", default=[])
    p_draft.add_argument("--pitfall", action="append", default=[])
    p_draft.add_argument("--verify-cmd", default="")
    p_draft.add_argument("--student", choices=list(VALID_STUDENTS), default="qwen3_110")

    p_trial = sub.add_parser("trial")
    p_trial.add_argument("--slug", required=True)
    p_trial.add_argument("--student", choices=list(VALID_STUDENTS), default=None)
    p_trial.add_argument("--endpoint", default="", help="Endpoint HTTP custom pour qwen4_10 (défaut: auto :8085 puis :8080).")
    p_trial.add_argument("--dry-run", action="store_true", default=False)
    p_trial.add_argument("--live", action="store_true", help="Exécute réellement le trial (sinon dry-run).")
    p_trial.add_argument("--timeout", type=int, default=300)

    p_prom = sub.add_parser("promote")
    p_prom.add_argument("--slug", required=True)
    p_prom.add_argument("--force", action="store_true")

    args = parser.parse_args(argv)
    sdir = Path(args.skills_dir)

    try:
        if args.cmd == "status":
            res = status_summary(skills_dir=sdir)
        elif args.cmd == "list":
            res = list_skills(skills_dir=sdir)
        elif args.cmd == "show":
            res = show_skill(args.slug, skills_dir=sdir)
        elif args.cmd == "draft":
            res = draft_skill(
                slug=args.slug,
                task_name=args.task_name or args.slug,
                description=args.description,
                prompt=args.prompt,
                steps=args.step,
                pitfalls=args.pitfall,
                verify_cmd=args.verify_cmd,
                student=args.student,
                skills_dir=sdir,
            )
        elif args.cmd == "trial":
            is_dry = not bool(args.live) or bool(args.dry_run)
            res = run_trial(
                args.slug,
                dry_run=is_dry,
                student=args.student,
                endpoint=args.endpoint,
                max_timeout_s=args.timeout,
                skills_dir=sdir,
            )
        elif args.cmd == "promote":
            res = promote_skill(args.slug, force=bool(args.force), skills_dir=sdir)
        else:
            res = {"ok": False, "error": f"Commande inconnue : {args.cmd}"}
    except ValueError as exc:
        res = {"ok": False, "error": str(exc)}

    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
