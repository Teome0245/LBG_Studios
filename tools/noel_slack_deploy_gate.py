#!/usr/bin/env python3
"""CR Slack Gladys & validation de déploiement Prod à distance (Campagne Noël 2026).

- Envoie un CR concis en DM Slack à la fin de chaque étape (`day1_code`, `day1_gpu`,
  `day2_code`, `day2_studio`).
- Si et seulement si tous les lots/tests d'une étape à cible prod sont 100 % au vert,
  enregistre un ticket `pending` (expire sous 72 h) et propose `deploy <id>` / `refuser deploy <id>`.
- N'exécute jamais de commande arbitraire venant de Slack : seules les cibles de
  `DEPLOY_TARGETS` sont autorisées, avec re-check CI obligatoire avant déploiement.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
VENV_PY = REPO_ROOT / "packages" / "cortex" / ".venv" / "bin" / "python"
VENV_RUFF = REPO_ROOT / "packages" / "cortex" / ".venv" / "bin" / "ruff"
GODOT_BIN = Path("/home/lbg/.local/bin/godot")
DEFAULT_APPROVALS_PATH = REPO_ROOT / "logs" / "noel_2026" / "deploy_approvals.json"
DEFAULT_EXPIRY_HOURS = 72


def _py_bin() -> str:
    return str(VENV_PY) if VENV_PY.is_file() else sys.executable


def _ruff_bin() -> str:
    return str(VENV_RUFF) if VENV_RUFF.is_file() else "ruff"


def _godot_bin() -> str:
    return str(GODOT_BIN) if GODOT_BIN.is_file() else "godot"


STAGE_META: dict[str, dict[str, Any]] = {
    "day1_code": {
        "title": "Noël 2026 — Jour 1 Code (Lots 1–3 sur .110)",
        "target": "o1_compagnon_prod",
        "extra_reports": ("docs/suivi/veille_modeles_fin2026.md",),
    },
    "day1_gpu": {
        "title": "Noël 2026 — Jour 1 Bench GPU Qwen 4 MTP (.10:8086)",
        "target": None,
        "extra_reports": ("docs/suivi/bench_qwen4_mtp_2026-12-25.md",),
    },
    "day2_code": {
        "title": "Noël 2026 — Jour 2 Code (Lots 4–5 sur .110 + Godot)",
        "target": "o1_day2_verify_and_worker",
        "extra_reports": (),
    },
    "day2_studio": {
        "title": "Noël 2026 — Jour 2 Studio Dataset Lia (Blender + ComfyUI)",
        "target": None,
        "extra_reports": ("transfert_temp/lia_dataset_v1/manifest.json",),
    },
}


def build_deploy_targets(repo_root: Path = REPO_ROOT) -> dict[str, dict[str, Any]]:
    """Retourne les cibles de déploiement strictement allowlistées."""
    py = _py_bin()
    ruff = _ruff_bin()
    godot = _godot_bin()
    return {
        "o1_compagnon_prod": {
            "label": "Worker .143:8095 + CT .100 (--smoke)",
            "prechecks": [
                [ruff, "check", "."],
                [py, "-m", "pytest", "packages/cortex/compagnon_ui/server_overlay/tests/test_proxmox_snapshot.py"],
                [py, "-m", "pytest", "packages/cortex/backend/tests"],
            ],
            "actions": [
                ["systemctl", "--user", "restart", "lbg-gladys-dev-worker.service"],
                ["bash", str(repo_root / "packages/cortex/infra/scripts/deploy_compagnon_100.sh"), "--smoke"],
            ],
        },
        "o1_day2_verify_and_worker": {
            "label": "Validation CI globale (Ruff + Godot sandbox + tests Lia) + restart worker .143:8095",
            "prechecks": [
                [ruff, "check", "."],
                [
                    godot,
                    "--headless",
                    "--path",
                    str(repo_root / "packages/godot-sandbox/scrapaltai_world_64km"),
                    "--script",
                    "res://tests/test_scrapaltai_64km.gd",
                    "--quit",
                ],
                [py, "-m", "pytest", "tools/tests/test_lia_lora_dataset_builder.py"],
            ],
            "actions": [
                ["systemctl", "--user", "restart", "lbg-gladys-dev-worker.service"],
            ],
        },
    }


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso_now() -> str:
    return _now_utc().isoformat(timespec="seconds")


def _parse_iso(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def load_approvals(approvals_path: Path = DEFAULT_APPROVALS_PATH) -> dict[str, Any]:
    if not approvals_path.is_file():
        return {"version": 1, "approvals": {}}
    try:
        data = json.loads(approvals_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("approvals"), dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"version": 1, "approvals": {}}


def save_approvals(data: dict[str, Any], approvals_path: Path = DEFAULT_APPROVALS_PATH) -> None:
    approvals_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = approvals_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(approvals_path)


def evaluate_queue_green(queue_path: Path | None, rc_queue: int) -> tuple[bool, list[str], dict[str, Any]]:
    """Retourne (all_green, summary_lines, details). Vert uniquement si toutes les tâches sont done+verify_ok."""
    if queue_path is None:
        all_green = rc_queue == 0
        return all_green, [], {"mode": "no_queue", "rc": rc_queue}
    if not queue_path.is_file():
        return False, [f"❌ File introuvable : `{queue_path.name}`"], {"mode": "missing_queue", "rc": rc_queue}
    try:
        data = json.loads(queue_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, [f"❌ File JSON illisible : `{exc}`"], {"mode": "invalid_queue", "rc": rc_queue}

    tasks = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(tasks, list) or not tasks:
        return False, ["❌ Aucune tâche trouvée dans la file."], {"mode": "empty_queue", "rc": rc_queue}

    lines: list[str] = []
    done_ok = 0
    for task in tasks:
        tid = str(task.get("id") or "?")
        status = str(task.get("status") or "unknown")
        verify_ok = task.get("verify_ok")
        is_ok = status == "done" and verify_ok is True
        if is_ok:
            done_ok += 1
            icon = "✅"
        elif status == "pending":
            icon = "⏳"
        else:
            icon = "❌"
        lines.append(f"{icon} `{tid}` — `{status}` (verify_ok={verify_ok})")

    all_green = rc_queue == 0 and done_ok == len(tasks)
    return all_green, lines, {"total": len(tasks), "done_ok": done_ok, "rc": rc_queue}


def _read_report_excerpt(stage: str, repo_root: Path = REPO_ROOT) -> list[str]:
    meta = STAGE_META.get(stage) or {}
    excerpts: list[str] = []
    for rel in meta.get("extra_reports", ()):
        p = repo_root / rel
        if not p.is_file():
            continue
        try:
            if p.suffix == ".json":
                j = json.loads(p.read_text(encoding="utf-8"))
                st = j.get("status", "?")
                refs = j.get("refs_3d_count", 0)
                vars_n = j.get("variations_count", 0)
                fb = j.get("fallback_reason")
                line = f"• Dataset Lia : `{st}` ({refs} vues 3D, {vars_n} variations ComfyUI)"
                if fb:
                    line += f" — fallback `{fb}`"
                excerpts.append(line)
            else:
                txt = p.read_text(encoding="utf-8", errors="replace").strip().splitlines()
                preview = [ln.strip() for ln in txt if ln.strip()][:4]
                if preview:
                    excerpts.append(f"• `{rel}` : " + " | ".join(preview)[:320])
        except Exception:
            continue
    return excerpts


def build_stage_slack_message(
    stage: str,
    *,
    all_green: bool,
    queue_lines: list[str],
    cr_path: Path | None,
    rc: int,
    deploy_id: str | None = None,
    deploy_label: str | None = None,
    repo_root: Path = REPO_ROOT,
) -> str:
    """Construit un CR Slack concis (< 2800 chars, lisible sur mobile)."""
    meta = STAGE_META.get(stage) or {"title": f"Noël 2026 — {stage}"}
    header_badge = "🟢 TOUT AU VERT" if all_green else f"🟠 PARTIEL / ÉCHEC (rc={rc})"
    lines = [
        f"*CR Gladys — {meta['title']}*",
        f"Statut : *{header_badge}*",
    ]
    if queue_lines:
        lines.append("")
        lines.extend(queue_lines)

    excerpts = _read_report_excerpt(stage, repo_root=repo_root)
    if excerpts:
        lines.append("")
        lines.extend(excerpts)

    if cr_path is not None:
        try:
            rel_cr = cr_path.resolve().relative_to(repo_root.resolve())
            lines.append(f"\n📄 CR complet : `{rel_cr}`")
        except ValueError:
            lines.append(f"\n📄 CR complet : `{cr_path}`")

    if deploy_id and deploy_label and all_green:
        lines.extend(
            [
                "",
                f"🚀 *Option Déploiement Prod* (`{deploy_id}` — {deploy_label})",
                f"• Valider : réponds `deploy {deploy_id}`",
                f"• Refuser : réponds `refuser deploy {deploy_id}`",
                f"_(expire sous {DEFAULT_EXPIRY_HOURS}h · re-check CI obligatoire avant déploiement)_",
            ]
        )
    elif (STAGE_META.get(stage) or {}).get("target") and not all_green:
        lines.append("\n⛔ *Déploiement Prod bloqué* (au moins un lot ou test n'est pas au vert).")

    msg = "\n".join(lines).strip()
    return msg[:2800]


def _default_slack_sender() -> tuple[Callable[..., dict[str, Any]], dict[str, Any]]:
    if str(TOOLS_DIR) not in sys.path:
        sys.path.insert(0, str(TOOLS_DIR))
    import gladys_slack_bridge as gsb

    return gsb.slack_api, gsb.load_config()


def _resolve_dm(cfg: dict[str, Any]) -> str:
    dm = str(cfg.get("dm_channel") or "").strip()
    if dm:
        return dm
    if str(TOOLS_DIR) not in sys.path:
        sys.path.insert(0, str(TOOLS_DIR))
    import gladys_slack_bridge as gsb

    return gsb.resolve_dm_channel(cfg)


def notify_stage_slack(
    stage: str,
    *,
    cr_path: Path | None = None,
    queue_path: Path | None = None,
    rc: int = 0,
    approvals_path: Path = DEFAULT_APPROVALS_PATH,
    repo_root: Path = REPO_ROOT,
    dry_run: bool = False,
    slack_fn: Callable[..., dict[str, Any]] | None = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Formate et envoie le CR Slack de fin d'étape, et crée le ticket prod si tout est au vert."""
    if stage not in STAGE_META:
        return {"ok": False, "error": f"stage_inconnu:{stage}"}

    all_green, queue_lines, details = evaluate_queue_green(queue_path, rc)
    target_name = STAGE_META[stage].get("target")
    targets = build_deploy_targets(repo_root=repo_root)
    deploy_id: str | None = None
    deploy_label: str | None = None

    if all_green and target_name and target_name in targets:
        deploy_id = f"deploy_noel_{stage}"
        deploy_label = str(targets[target_name]["label"])

    text = build_stage_slack_message(
        stage,
        all_green=all_green,
        queue_lines=queue_lines,
        cr_path=cr_path,
        rc=rc,
        deploy_id=deploy_id,
        deploy_label=deploy_label,
        repo_root=repo_root,
    )

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "stage": stage,
            "all_green": all_green,
            "deploy_id": deploy_id,
            "details": details,
            "message": text,
        }

    if deploy_id and target_name:
        now = _now_utc()
        data = load_approvals(approvals_path)
        data["approvals"][deploy_id] = {
            "id": deploy_id,
            "stage": stage,
            "target": target_name,
            "label": deploy_label,
            "status": "pending",
            "created_at": now.isoformat(timespec="seconds"),
            "expires_at": (now + timedelta(hours=DEFAULT_EXPIRY_HOURS)).isoformat(timespec="seconds"),
            "cr_path": str(cr_path) if cr_path else "",
        }
        save_approvals(data, approvals_path)

    try:
        if slack_fn is None or cfg is None:
            def_fn, def_cfg = _default_slack_sender()
            slack_fn = slack_fn or def_fn
            cfg = cfg or def_cfg
        bot_token = str(cfg.get("bot_token") or "").strip()
        if not bot_token:
            return {"ok": False, "error": "LBG_SLACK_BOT_TOKEN manquant", "deploy_id": deploy_id, "all_green": all_green}
        dm_channel = _resolve_dm(cfg)
        if not dm_channel:
            return {"ok": False, "error": "dm_channel_introuvable", "deploy_id": deploy_id, "all_green": all_green}
        res = slack_fn("chat.postMessage", bot_token, {"channel": dm_channel, "text": text})
        ok = bool(res.get("ok"))
        return {
            "ok": ok,
            "stage": stage,
            "all_green": all_green,
            "deploy_id": deploy_id,
            "channel": dm_channel,
            "slack_error": "" if ok else str(res.get("error") or "slack_error"),
        }
    except Exception as exc:
        return {
            "ok": False,
            "stage": stage,
            "all_green": all_green,
            "deploy_id": deploy_id,
            "error": f"{type(exc).__name__}: {exc}",
        }


def format_pending_deploys(approvals_path: Path = DEFAULT_APPROVALS_PATH) -> str:
    data = load_approvals(approvals_path)
    items = list((data.get("approvals") or {}).values())
    if not items:
        return "ℹ️ Aucun déploiement prod en attente."
    now = _now_utc()
    lines = ["*Déploiements Prod suivis (Noël 2026)*"]
    for item in sorted(items, key=lambda x: str(x.get("created_at") or ""), reverse=True):
        did = str(item.get("id") or "?")
        st = str(item.get("status") or "?")
        label = str(item.get("label") or item.get("target") or "")
        exp = _parse_iso(str(item.get("expires_at") or ""))
        if st == "pending" and exp is not None and now > exp:
            st = "expired"
        icon = {"pending": "🟡", "deployed": "✅", "rejected": "🚫", "executing": "⏳"}.get(st, "❌")
        lines.append(f"{icon} `{did}` — `{st}` ({label})")
        if st == "pending":
            lines.append(f"   → `deploy {did}` | `refuser deploy {did}`")
    return "\n".join(lines)


def _default_run_cmd(cmd: list[str], *, cwd: Path, timeout_s: int) -> tuple[int, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(cwd)
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return int(proc.returncode), out[-600:]
    except subprocess.TimeoutExpired:
        return 124, f"timeout>{timeout_s}s"
    except Exception as exc:
        return 1, f"{type(exc).__name__}: {exc}"


def approve_and_execute_deploy(
    deploy_id: str,
    *,
    approved_by: str = "",
    approvals_path: Path = DEFAULT_APPROVALS_PATH,
    repo_root: Path = REPO_ROOT,
    run_cmd_fn: Callable[..., tuple[int, str]] | None = None,
) -> dict[str, Any]:
    """Valide un ticket pending, rejoue le pre-check CI obligatoire, puis déploie la cible allowlistée."""
    did = (deploy_id or "").strip()
    data = load_approvals(approvals_path)
    approvals = data["approvals"]
    entry = approvals.get(did)
    if not isinstance(entry, dict):
        return {"ok": False, "status": "not_found", "message": f"❌ Ticket de déploiement introuvable : `{did}`"}

    status = str(entry.get("status") or "")
    if status != "pending":
        return {
            "ok": False,
            "status": f"already_{status}",
            "message": f"⚠️ Ticket `{did}` déjà traité (statut actuel : `{status}`).",
        }

    exp = _parse_iso(str(entry.get("expires_at") or ""))
    if exp is not None and _now_utc() > exp:
        entry["status"] = "expired"
        entry["updated_at"] = _iso_now()
        save_approvals(data, approvals_path)
        return {"ok": False, "status": "expired", "message": f"⌛ Ticket `{did}` expiré (> {DEFAULT_EXPIRY_HOURS}h)."}

    target_name = str(entry.get("target") or "")
    targets = build_deploy_targets(repo_root=repo_root)
    target = targets.get(target_name)
    if not target:
        entry["status"] = "invalid_target"
        entry["updated_at"] = _iso_now()
        save_approvals(data, approvals_path)
        return {"ok": False, "status": "invalid_target", "message": f"❌ Cible non autorisée : `{target_name}`."}

    runner = run_cmd_fn or _default_run_cmd
    entry["status"] = "executing"
    entry["approved_by"] = approved_by
    entry["approved_at"] = _iso_now()
    save_approvals(data, approvals_path)

    for cmd in target["prechecks"]:
        rc, tail = runner(cmd, cwd=repo_root, timeout_s=180)
        if rc != 0:
            entry["status"] = "failed_precheck"
            entry["finished_at"] = _iso_now()
            entry["last_cmd"] = " ".join(cmd)
            entry["last_rc"] = rc
            save_approvals(data, approvals_path)
            return {
                "ok": False,
                "status": "failed_precheck",
                "message": (
                    f"❌ *Pre-check CI échoué* pour `{did}` (aucun déploiement lancé).\n"
                    f"Commande : `{' '.join(cmd)}` (rc={rc})\n```{tail[-350:]}```"
                ),
            }

    for cmd in target["actions"]:
        rc, tail = runner(cmd, cwd=repo_root, timeout_s=300)
        if rc != 0:
            entry["status"] = "deploy_failed"
            entry["finished_at"] = _iso_now()
            entry["last_cmd"] = " ".join(cmd)
            entry["last_rc"] = rc
            save_approvals(data, approvals_path)
            return {
                "ok": False,
                "status": "deploy_failed",
                "message": (
                    f"❌ *Déploiement échoué* pour `{did}`.\n"
                    f"Commande : `{' '.join(cmd)}` (rc={rc})\n```{tail[-350:]}```"
                ),
            }

    entry["status"] = "deployed"
    entry["finished_at"] = _iso_now()
    save_approvals(data, approvals_path)
    return {
        "ok": True,
        "status": "deployed",
        "message": f"✅ *Déploiement Prod réussi* : `{did}` ({target['label']}).",
    }


def reject_deploy(
    deploy_id: str,
    *,
    rejected_by: str = "",
    approvals_path: Path = DEFAULT_APPROVALS_PATH,
) -> dict[str, Any]:
    did = (deploy_id or "").strip()
    data = load_approvals(approvals_path)
    entry = data["approvals"].get(did)
    if not isinstance(entry, dict):
        return {"ok": False, "status": "not_found", "message": f"❌ Ticket introuvable : `{did}`"}
    status = str(entry.get("status") or "")
    if status != "pending":
        return {"ok": False, "status": f"already_{status}", "message": f"⚠️ Ticket `{did}` déjà `{status}`."}
    entry["status"] = "rejected"
    entry["rejected_by"] = rejected_by
    entry["rejected_at"] = _iso_now()
    save_approvals(data, approvals_path)
    return {"ok": True, "status": "rejected", "message": f"🚫 Déploiement `{did}` refusé et annulé."}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gate CR Slack & déploiement Prod Noël 2026.")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_not = sub.add_parser("notify", help="Envoie le CR Slack de fin d'étape.")
    p_not.add_argument("--stage", required=True, choices=sorted(STAGE_META.keys()))
    p_not.add_argument("--cr", default="", help="Chemin du CR Markdown.")
    p_not.add_argument("--queue", default="", help="Chemin de la file JSON claude_queue.")
    p_not.add_argument("--rc", type=int, default=0, help="Code retour de l'étape.")
    p_not.add_argument("--approvals", default=str(DEFAULT_APPROVALS_PATH))
    p_not.add_argument("--dry-run", action="store_true")

    p_list = sub.add_parser("list", help="Affiche les déploiements en attente.")
    p_list.add_argument("--approvals", default=str(DEFAULT_APPROVALS_PATH))

    args = parser.parse_args(argv)
    if args.subcmd == "list":
        print(format_pending_deploys(Path(args.approvals)))
        return 0

    res = notify_stage_slack(
        args.stage,
        cr_path=Path(args.cr) if args.cr else None,
        queue_path=Path(args.queue) if args.queue else None,
        rc=args.rc,
        approvals_path=Path(args.approvals),
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
