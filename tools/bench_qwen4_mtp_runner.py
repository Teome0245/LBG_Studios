#!/usr/bin/env python3
"""Runner .143 pour le benchmark Qwen 4 (baseline Strata :8080 vs llama.cpp MTP :8086 sur .10).

- Stdlib uniquement.
- Dégradation propre si Windows .10 est offline ou si ComfyUI occupe le GPU.
- Vérifie que Strata est réellement prêt (`/v1/models` HTTP 200) avant d'envoyer les prompts
  (évite les faux résultats `0.002 s / 0 tok/s`).
- Supporte `--merge-win10-json` pour fusionner un rapport `:8086` déjà produit sur .10.
- Ne modifie jamais la config Strata prod et n'écrit jamais la clé Bearer dans le rapport.
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_AGENT_URL = "http://192.168.0.10:5005"
DEFAULT_STRATA_URL = "http://192.168.0.10:8080"
DEFAULT_REPORT = REPO_ROOT / "docs" / "suivi" / "bench_qwen4_mtp_2026-12-25.md"
DEFAULT_WIN10_JSON = REPO_ROOT / "transfert_temp" / "bench_qwen4_mtp_win10.json"
ONE_CLICK_CMD = r"A:\LBG_Studios\tools\BENCH_QWEN4_MTP_WIN10.cmd"

BENCH_PROMPTS: tuple[dict[str, Any], ...] = (
    {
        "name": "discussion",
        "max_tokens": 200,
        "text": "Explique en 3 phrases courtes l'intérêt d'un cache d'experts MoE en VRAM.",
    },
    {
        "name": "code_python",
        "max_tokens": 320,
        "text": "Écris une fonction Python pure fibonacci(n) avec mémoïsation et gestion n < 0.",
    },
    {
        "name": "json_tool_call",
        "max_tokens": 160,
        "text": 'Réponds uniquement en JSON valide: {"tool":"ping","target":"192.168.0.110","timeout_s":2}',
    },
)


def load_strata_token() -> str:
    env_tok = (os.getenv("LBG_GLADYS_TURBO_API_KEY") or "").strip()
    if env_tok:
        return env_tok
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


def build_llama_mtp_args(
    model_path: str,
    *,
    port: int = 8086,
    moe_cache_mib: int = 7000,
    ctx_size: int = 49152,
    batch_size: int = 512,
    ubatch_size: int = 512,
    flash_attn: bool = True,
    use_mtp: bool = True,
    threads: int = 10,
) -> list[str]:
    args = [
        "-m",
        model_path,
        "--cpu-moe",
        "--moe-cache-mib",
        str(moe_cache_mib),
        "--moe-cache-cpu-share",
        "0.9",
        "-lm",
        "none",
        "-c",
        str(ctx_size),
        "-b",
        str(batch_size),
        "-ub",
        str(ubatch_size),
        "-np",
        "1",
        "-fit",
        "off",
        "-ctk",
        "q8_0",
        "-ctv",
        "q8_0",
        "-t",
        str(threads),
        "--jinja",
    ]
    if flash_attn:
        args.extend(["-fa", "on"])
    if use_mtp:
        args.extend(["--spec-type", "draft-mtp", "--spec-draft-n-max", "2"])
    args.extend(
        [
            "--temp",
            "1.0",
            "--top-p",
            "0.95",
            "--top-k",
            "20",
            "--min-p",
            "0",
            "--port",
            str(port),
        ]
    )
    return args


def validate_json_tool_response(text: str) -> bool:
    raw = (text or "").strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if len(lines) >= 2:
            raw = "\n".join(lines[1:-1] if lines[-1].startswith("```") else lines[1:]).strip()
    try:
        parsed = json.loads(raw)
        return isinstance(parsed, dict) and "tool" in parsed
    except (json.JSONDecodeError, ValueError):
        return False


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout_s: float = 3.0,
) -> tuple[bool, int, Any]:
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return True, int(resp.status), json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        return False, int(exc.code), {"error": str(exc)}
    except Exception as exc:
        return False, 0, {"error": f"{type(exc).__name__}: {exc}"}


def _wait_strata_ready(
    strata_url: str,
    token: str,
    req_fn: Any = None,
    *,
    timeout_s: float = 60.0,
    poll_s: float = 2.0,
) -> tuple[bool, str]:
    """Attend que Strata réponde HTTP 200 sur `/v1/models` avant de lancer les prompts."""
    req = req_fn or _http_json
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    deadline = time.monotonic() + max(1.0, float(timeout_s))
    url = f"{strata_url.rstrip('/')}/v1/models"

    while True:
        ok, code, body = req(url, headers=headers, timeout_s=5.0)
        if ok and code == 200 and isinstance(body, dict):
            items = body.get("data") or body.get("models") or []
            if items and isinstance(items[0], dict):
                return True, str(items[0].get("id") or items[0].get("name") or "qwen4-35b-a3b-ud-iq3_xxs")
            return True, "qwen4-35b-a3b-ud-iq3_xxs"
        if time.monotonic() >= deadline:
            return False, ""
        time.sleep(max(0.0, poll_s))


def _avg_tok_s(results: list[dict[str, Any]]) -> float:
    vals = [
        float(r.get("eval_tok_s") or r.get("tok_s") or 0.0)
        for r in results
        if isinstance(r, dict) and float(r.get("eval_tok_s") or r.get("tok_s") or 0.0) > 0
    ]
    return round(sum(vals) / len(vals), 2) if vals else 0.0


def _compute_recommendation(summary: dict[str, Any]) -> str:
    strata_avg = _avg_tok_s(summary.get("strata_results") or [])
    mtp_avg = _avg_tok_s(summary.get("mtp_results") or [])
    rec_prof = summary.get("recommended_profile") or ""
    if strata_avg > 0 and mtp_avg > 0:
        ratio = round(mtp_avg / strata_avg, 2)
        if ratio >= 1.15:
            return (
                f"Adopter `llama.cpp` `:8086` (profil `{rec_prof or 'default'}`, {mtp_avg} tok/s vs {strata_avg} tok/s Strata, "
                f"gain ×{ratio}). Rester sur Qwen 4 (ne pas migrer vers Muse Glimmer 1.5)."
            )
        if ratio <= 0.85:
            return (
                f"Conserver Strata prod `:8080` ({strata_avg} tok/s vs {mtp_avg} tok/s MTP, ratio ×{ratio}). "
                "Rester sur Qwen 4 (ne pas migrer vers Muse Glimmer 1.5)."
            )
        return (
            f"Performances proches (Strata {strata_avg} tok/s vs MTP {mtp_avg} tok/s, ratio ×{ratio}). "
            "Privilégier la stabilité Strata prod `:8080` et rester sur Qwen 4."
        )
    if mtp_avg > 0:
        return f"Profil `:8086` mesuré à {mtp_avg} tok/s (`{rec_prof or 'default'}`) — relancer Strata pour comparer. Rester sur Qwen 4."
    if strata_avg > 0:
        return f"Baseline Strata `:8080` mesurée à {strata_avg} tok/s — lancer `{ONE_CLICK_CMD} -SweepProfiles` sur `.10` pour comparer."
    return "Aucune mesure moteur valide — vérifier que Strata `:8080` ou `:8086` répond et rester sur Qwen 4 (pas Glimmer 1.5)."


def render_markdown_report(summary: dict[str, Any]) -> str:
    now_str = str(summary.get("timestamp") or datetime.now(timezone.utc).isoformat(timespec="seconds"))
    status = str(summary.get("status") or "unknown")
    lines = [
        "# Benchmark Qwen 4 — Strata (`:8080`) vs `llama.cpp` MTP (`:8086`)",
        "",
        f"- **Date** : `{now_str}`",
        f"- **Statut** : `{status}`",
    ]
    note = summary.get("note")
    if note:
        lines.append(f"- **Note** : {note}")

    rec = summary.get("recommendation") or _compute_recommendation(summary)
    lines.append(f"- **Recommandation** : {rec}")

    strata_res = summary.get("strata_results") or []
    if strata_res:
        lines.extend(
            [
                "",
                "## Baseline Strata prod (`:8080`, `enable_thinking: false`)",
                "",
                "| Prompt | Latence (s) | Tokens | tok/s wall | tok/s moteur | JSON valide |",
                "| :--- | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        for r in strata_res:
            jv = "-" if r.get("json_valid") is None else ("✅" if r.get("json_valid") else "❌")
            eval_ts = r.get("eval_tok_s") if r.get("eval_tok_s") is not None else r.get("tok_s", 0)
            lines.append(
                f"| `{r.get('name')}` | {r.get('latency_s', 0)} | {r.get('completion_tokens', 0)} | {r.get('tok_s', 0)} | {eval_ts} | {jv} |"
            )

    mtp_res = summary.get("mtp_results") or []
    if mtp_res:
        rec_prof = summary.get("recommended_profile") or "default"
        lines.extend(
            [
                "",
                f"## Test `llama.cpp` cache experts + FA/MTP (`:8086`, profil `{rec_prof}`)",
                "",
                "| Prompt | Latence (s) | Tokens | tok/s wall | tok/s moteur | JSON valide |",
                "| :--- | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        for r in mtp_res:
            jv = "-" if r.get("json_valid") is None else ("✅" if r.get("json_valid") else "❌")
            eval_ts = r.get("eval_tok_s") if r.get("eval_tok_s") is not None else r.get("tok_s", 0)
            lines.append(
                f"| `{r.get('name')}` | {r.get('latency_s', 0)} | {r.get('completion_tokens', 0)} | {r.get('tok_s', 0)} | {eval_ts} | {jv} |"
            )

    profiles = summary.get("mtp_profiles") or []
    if profiles:
        lines.extend(
            [
                "",
                "## Sweep profils RTX 3060 (`.10:8086`)",
                "",
                "| Profil | Cache MoE (MiB) | FA | MTP | Moy. eval tok/s | JSON |",
                "| :--- | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        for pr in profiles:
            lines.append(
                f"| `{pr.get('name')}` | {pr.get('moe_cache_mib')} | "
                f"{'✅' if pr.get('flash_attn') else '❌'} | {'✅' if pr.get('use_mtp') else '❌'} | "
                f"{pr.get('avg_eval_tok_s', 0)} | {'✅' if pr.get('json_valid') else '❌'} |"
            )

    lines.extend(
        [
            "",
            "## Commande 1-clic Windows `.10` (port isolé `:8086`)",
            "",
            "```cmd",
            ONE_CLICK_CMD,
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def _run_strata_prompts(strata_url: str, token: str, model_id: str, req_fn: Any = None) -> list[dict[str, Any]]:
    req = req_fn or _http_json
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    results: list[dict[str, Any]] = []
    for p in BENCH_PROMPTS:
        body = {
            "model": model_id,
            "messages": [{"role": "user", "content": p["text"]}],
            "max_tokens": p["max_tokens"],
            "temperature": 0.2,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        t0 = time.monotonic()
        ok, code, resp = req(
            f"{strata_url}/v1/chat/completions",
            method="POST",
            payload=body,
            headers=headers,
            timeout_s=120.0,
        )
        elapsed = round(time.monotonic() - t0, 3)
        if not ok or not isinstance(resp, dict):
            results.append(
                {
                    "name": p["name"],
                    "latency_s": elapsed,
                    "completion_tokens": 0,
                    "tok_s": 0.0,
                    "eval_tok_s": 0.0,
                    "json_valid": False if p["name"] == "json_tool_call" else None,
                    "error": f"HTTP {code}",
                }
            )
            continue
        choices = resp.get("choices") or []
        content = str(((choices[0].get("message") or {}).get("content")) or "") if choices else ""
        usage = resp.get("usage") or {}
        timings = resp.get("timings") if isinstance(resp.get("timings"), dict) else {}
        comp_tokens = int(usage.get("completion_tokens") or 0)
        tok_s = round(comp_tokens / elapsed, 2) if elapsed > 0 and comp_tokens > 0 else 0.0
        eval_tok_s = round(float(timings.get("predicted_per_second")), 2) if timings.get("predicted_per_second") else tok_s
        jv = validate_json_tool_response(content) if p["name"] == "json_tool_call" else None
        results.append(
            {
                "name": p["name"],
                "latency_s": elapsed,
                "completion_tokens": comp_tokens,
                "tok_s": tok_s,
                "eval_tok_s": eval_tok_s,
                "json_valid": jv,
            }
        )
    return results


def merge_win10_json(
    win10_json_path: Path,
    *,
    report_path: Path = DEFAULT_REPORT,
    strata_results: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Fusionne un JSON `:8086` déjà généré sur `.10` dans le rapport Markdown."""
    if not win10_json_path.is_file():
        return {"ok": False, "error": f"Fichier Win10 introuvable : {win10_json_path}"}
    data = json.loads(win10_json_path.read_text(encoding="utf-8-sig"))
    mtp_results = data.get("results") if isinstance(data.get("results"), list) else []
    mtp_profiles = data.get("profiles") if isinstance(data.get("profiles"), list) else []
    summary: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "merged_win10_json",
        "note": f"Fusionné depuis `{win10_json_path.name}` (modèle `{data.get('model', '?')}`).",
        "strata_results": strata_results or [],
        "mtp_results": mtp_results,
        "mtp_profiles": mtp_profiles,
        "recommended_profile": data.get("recommended_profile") or "",
    }
    summary["recommendation"] = _compute_recommendation(summary)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_markdown_report(summary), encoding="utf-8")
    return {"ok": True, "report": str(report_path), "summary": summary}


def run_benchmark(
    *,
    agent_url: str = DEFAULT_AGENT_URL,
    strata_url: str = DEFAULT_STRATA_URL,
    report_path: Path = DEFAULT_REPORT,
    http_fn: Any = None,
    ready_timeout_s: float = 60.0,
) -> dict[str, Any]:
    req = http_fn or _http_json
    agent_base = agent_url.rstrip("/")
    strata_base = strata_url.rstrip("/")
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")

    ok_h, _, health = req(f"{agent_base}/healthz", timeout_s=3.0)
    if not ok_h:
        summary = {
            "timestamp": ts,
            "status": "win10_offline",
            "note": f"Windows .10 ({agent_base}) injoignable. Lancer manuellement `{ONE_CLICK_CMD}`.",
            "strata_results": [],
            "mtp_results": [],
        }
        summary["recommendation"] = _compute_recommendation(summary)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(render_markdown_report(summary), encoding="utf-8")
        return summary

    _, _, strata_st = req(f"{agent_base}/strata/status", timeout_s=10.0)
    if isinstance(strata_st, dict) and strata_st.get("comfyui_busy"):
        summary = {
            "timestamp": ts,
            "status": "deferred_comfyui_busy",
            "note": "ComfyUI occupe la RTX 3060 sur .10 — bench différé proprement.",
            "strata_results": [],
            "mtp_results": [],
        }
        summary["recommendation"] = _compute_recommendation(summary)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(render_markdown_report(summary), encoding="utf-8")
        return summary

    was_active = bool(isinstance(strata_st, dict) and strata_st.get("active"))
    started_by_us = False
    strata_results: list[dict[str, Any]] = []
    mtp_results: list[dict[str, Any]] = []
    mtp_profiles: list[dict[str, Any]] = []
    recommended_profile = ""
    note = ""
    status = "ok"

    try:
        if not was_active:
            ok_start, _, start_res = req(f"{agent_base}/strata/start", method="POST", payload={"wait_s": 240}, timeout_s=260.0)
            if ok_start and isinstance(start_res, dict) and start_res.get("ok"):
                started_by_us = True
            else:
                status = "strata_start_failed"
                note = "Impossible de démarrer Strata :8080 automatiquement."
        if status == "ok":
            token = load_strata_token()
            ready, model_id = _wait_strata_ready(strata_base, token, req, timeout_s=ready_timeout_s)
            if not ready:
                status = "strata_not_ready"
                note = "Strata :8080 n'a pas répondu HTTP 200 sur /v1/models (vérifier clé Bearer et chargement modèle)."
            else:
                strata_results = _run_strata_prompts(strata_base, token, model_id, req_fn=req)
    finally:
        if started_by_us:
            req(f"{agent_base}/strata/stop", method="POST", payload={}, timeout_s=30.0)

    desktop_info = health.get("desktop") if isinstance(health, dict) else {}
    approval_gate = bool(isinstance(desktop_info, dict) and desktop_info.get("approval_gate_active", True))
    if approval_gate:
        note = (note + " " if note else "") + (
            f"approval_gate_active=true sur .10 :5005 — lancer `{ONE_CLICK_CMD}` pour la passe `:8086` MTP."
        )
    else:
        ok_exec, _, _ = req(
            f"{agent_base}/execute",
            method="POST",
            payload={"action": "run_lbg_script", "params": {"script": ONE_CLICK_CMD, "args": []}},
            timeout_s=360.0,
        )
        if not ok_exec:
            note = (note + " " if note else "") + f"Exécution auto `:8086` refusée — lancer `{ONE_CLICK_CMD}`."
        elif DEFAULT_WIN10_JSON.is_file():
            try:
                parsed = json.loads(DEFAULT_WIN10_JSON.read_text(encoding="utf-8-sig"))
                mtp_results = parsed.get("results") or []
                mtp_profiles = parsed.get("profiles") or []
                recommended_profile = str(parsed.get("recommended_profile") or "")
            except Exception:
                pass

    summary = {
        "timestamp": ts,
        "status": status,
        "note": note.strip(),
        "strata_results": strata_results,
        "mtp_results": mtp_results,
        "mtp_profiles": mtp_profiles,
        "recommended_profile": recommended_profile,
    }
    summary["recommendation"] = _compute_recommendation(summary)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_markdown_report(summary), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bench Qwen 4 Strata (:8080) vs llama.cpp MTP (:8086).")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--agent-url", default=DEFAULT_AGENT_URL)
    parser.add_argument("--strata-url", default=DEFAULT_STRATA_URL)
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--merge-win10-json", default="", help="Fusionne un rapport JSON :8086 produit sur .10.")
    args = parser.parse_args(argv)

    if args.merge_win10_json:
        res = merge_win10_json(Path(args.merge_win10_json), report_path=Path(args.report))
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("ok") else 1

    if args.dry_run:
        sample_args = build_llama_mtp_args(r"E:\llama_models\qwen4\Qwen4-35B-A3B-UD-IQ3_XXS.gguf")
        print(
            json.dumps(
                {
                    "ok": True,
                    "dry_run": True,
                    "agent_url": args.agent_url,
                    "strata_url": args.strata_url,
                    "report": args.report,
                    "llama_mtp_args": sample_args,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    res = run_benchmark(
        agent_url=args.agent_url,
        strata_url=args.strata_url,
        report_path=Path(args.report),
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
