#!/usr/bin/env python3
"""Benchmark multi-candidats LLM local (fin 2026) : .110 CPU et .10 GPU RTX 3060.

- Stdlib uniquement.
- Anti-contention obligatoire sur .110:8085 : vérifie `/slots` (`is_processing: false`)
  avant d'envoyer le moindre prompt.
- 4 prompts calibrés (`discussion`, `code_python`, `json_tool_call`, `long_context_debug`)
  avec `enable_thinking: false` pour éviter la saturation du budget tokens.
- Fusionne un rapport JSON Windows .10 (`--merge-win10-json`) dans un rapport Markdown
  unique `docs/suivi/bench_local_llm_2026-12-27.md`.
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REPORT = REPO_ROOT / "docs" / "suivi" / "bench_local_llm_2026-12-27.md"
DEFAULT_WIN10_JSON = REPO_ROOT / "transfert_temp" / "bench_candidates_win10.json"
DEFAULT_110_URL = "http://192.168.0.110:8085"

REFERENCE_QWEN4_MTP = {
    "name": "Qwen4-35B-A3B moe7000_mtp_on (réf. 2026-12-26)",
    "host": ".10:8086",
    "avg_eval_tok_s": 39.25,
    "code_tok_s": 41.13,
    "json_tok_s": 46.38,
    "discussion_tok_s": 30.24,
}

_LONG_LOG_SAMPLE = "\n".join(
    [
        "2026-12-27T21:00:01Z INFO  hub_http: listening on 0.0.0.0:8787 (godot 4.6.3-stable)",
        "2026-12-27T21:00:04Z INFO  hub_db: schema_version=14 ok",
        "2026-12-27T21:01:12Z INFO  hub_demographics: active_npcs=310 elders=42 children=38",
        *[
            f"2026-12-27T21:02:{i:02d}Z DEBUG hub_trails: tick={100 + i} sampled=14 active_routes=8"
            for i in range(10, 42)
        ],
        "2026-12-27T21:03:02Z WARN  worker_143: overlay import probe skipped optional module proxmox_snapshot",
        "2026-12-27T21:03:05Z ERROR compagnon_100: ModuleNotFoundError: No module named 'proxmox_snapshot' in gladys_dev_tools.py:142",
        "2026-12-27T21:03:05Z ERROR compagnon_100: traceback overlay.map missing mapping for proxmox_snapshot.py",
        "2026-12-27T21:03:09Z INFO  healthz: backend=ok orchestrator=ok",
    ]
)

BENCH_PROMPTS: tuple[dict[str, Any], ...] = (
    {
        "name": "discussion",
        "max_tokens": 180,
        "text": "Explique en 3 phrases courtes la différence entre KV-cache réduit et cache d'experts MoE en VRAM.",
    },
    {
        "name": "code_python",
        "max_tokens": 280,
        "text": "Écris une fonction Python pure fibonacci(n) avec mémoïsation et gestion de n < 0 par ValueError.",
    },
    {
        "name": "json_tool_call",
        "max_tokens": 120,
        "text": 'Réponds uniquement en JSON valide: {"tool":"ping","target":"192.168.0.110","timeout_s":2}',
    },
    {
        "name": "long_context_debug",
        "max_tokens": 220,
        "text": (
            "Analyse ce log et donne en 2 phrases maximum la cause racine exacte et le correctif :\n\n"
            + _LONG_LOG_SAMPLE
        ),
    },
)


def validate_json_tool_response(text: str) -> bool:
    """Valide une réponse JSON tool call (tolère les fences markdown ```json ... ```)."""
    raw = (text or "").strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if len(lines) >= 2:
            raw = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:]).strip()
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
    timeout_s: float = 5.0,
) -> tuple[bool, int, Any]:
    headers = {"Accept": "application/json"}
    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return True, int(resp.status), json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        return False, int(exc.code), {"error": str(exc)}
    except Exception as exc:
        return False, 0, {"error": f"{type(exc).__name__}: {exc}"}


def check_llama_slot_free(base_url: str, req_fn: Any = None) -> tuple[bool, str]:
    """Vérifie `/slots` sur llama-server pour ne jamais empiler sur une session active."""
    req = req_fn or _http_json
    ok, code, body = req(f"{base_url.rstrip('/')}/slots", timeout_s=3.0)
    if not ok or code != 200:
        return True, "slots_endpoint_unavailable"
    slots = body if isinstance(body, list) else []
    if not slots:
        return True, "no_slots_reported"
    busy = [s for s in slots if isinstance(s, dict) and bool(s.get("is_processing"))]
    if busy:
        return False, f"busy_slots={len(busy)}"
    return True, "slot_free"


def probe_model_name(base_url: str, req_fn: Any = None) -> str:
    req = req_fn or _http_json
    ok, code, body = req(f"{base_url.rstrip('/')}/v1/models", timeout_s=3.0)
    if ok and code == 200 and isinstance(body, dict):
        items = body.get("data") or body.get("models") or []
        if items and isinstance(items[0], dict):
            return str(items[0].get("id") or items[0].get("name") or "unknown")
    return "unknown"


def run_endpoint_benchmark(
    label: str,
    base_url: str,
    *,
    check_slots: bool = False,
    timeout_s: float = 180.0,
    req_fn: Any = None,
) -> dict[str, Any]:
    req = req_fn or _http_json
    base = base_url.rstrip("/")
    ok_health, code_health, _ = req(f"{base}/health", timeout_s=3.0)
    if not ok_health or code_health != 200:
        return {
            "label": label,
            "base_url": base,
            "ok": False,
            "status": "unreachable",
            "results": [],
        }

    if check_slots:
        free, reason = check_llama_slot_free(base, req_fn=req)
        if not free:
            return {
                "label": label,
                "base_url": base,
                "ok": False,
                "status": f"skipped_busy ({reason})",
                "results": [],
            }

    model_name = probe_model_name(base, req_fn=req)
    results: list[dict[str, Any]] = []
    for p in BENCH_PROMPTS:
        t0 = time.monotonic()
        ok, code, body = req(
            f"{base}/v1/chat/completions",
            method="POST",
            payload={
                "model": model_name if model_name != "unknown" else "local",
                "messages": [{"role": "user", "content": p["text"]}],
                "max_tokens": int(p["max_tokens"]),
                "temperature": 0.2,
                "chat_template_kwargs": {"enable_thinking": False},
            },
            timeout_s=timeout_s,
        )
        elapsed_s = round(time.monotonic() - t0, 3)
        if not ok or code != 200 or not isinstance(body, dict):
            results.append(
                {
                    "prompt": p["name"],
                    "ok": False,
                    "elapsed_s": elapsed_s,
                    "http_code": code,
                    "error": str((body or {}).get("error") if isinstance(body, dict) else body)[:200],
                }
            )
            continue

        choices = body.get("choices") or []
        content = ""
        if choices and isinstance(choices[0], dict):
            content = str((choices[0].get("message") or {}).get("content") or "")
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        timings = body.get("timings") if isinstance(body.get("timings"), dict) else {}

        comp_tokens = int(usage.get("completion_tokens") or timings.get("predicted_n") or 0)
        eval_tok_s = float(timings.get("predicted_per_second") or 0.0)
        if eval_tok_s <= 0 and comp_tokens > 0 and elapsed_s > 0:
            eval_tok_s = comp_tokens / elapsed_s
        prompt_tok_s = float(timings.get("prompt_per_second") or 0.0)

        entry: dict[str, Any] = {
            "prompt": p["name"],
            "ok": True,
            "elapsed_s": elapsed_s,
            "completion_tokens": comp_tokens,
            "eval_tok_s": round(eval_tok_s, 2),
            "prompt_tok_s": round(prompt_tok_s, 2),
        }
        if p["name"] == "json_tool_call":
            entry["json_valid"] = validate_json_tool_response(content)
        if p["name"] == "long_context_debug":
            low = content.lower()
            entry["root_cause_hit"] = "proxmox_snapshot" in low and "overlay.map" in low
        results.append(entry)

    vals = [float(r["eval_tok_s"]) for r in results if r.get("ok") and float(r.get("eval_tok_s") or 0) > 0]
    pvals = [float(r["prompt_tok_s"]) for r in results if r.get("ok") and float(r.get("prompt_tok_s") or 0) > 0]
    return {
        "label": label,
        "base_url": base,
        "model": model_name,
        "ok": any(r.get("ok") for r in results),
        "status": "completed",
        "avg_eval_tok_s": round(sum(vals) / len(vals), 2) if vals else 0.0,
        "avg_prompt_tok_s": round(sum(pvals) / len(pvals), 2) if pvals else 0.0,
        "results": results,
    }


def render_markdown_report(
    runs: list[dict[str, Any]],
    *,
    win10_payload: dict[str, Any] | None = None,
) -> str:
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# Benchmark LLM Local — Fin 2026 (`Qwen4` vs `Agent-Venus` vs `Cascade-3` vs `QEngine`)",
        "",
        f"**Mis à jour** : `{now_str}`  ",
        "**Cibles LAN** : `.10` (RTX 3060 12 Go VRAM + 32 Go RAM, Option 3 boot 0 Go VRAM) · `.110` (CPU-only 29,6 Go RAM, H24)",
        "",
        "## Référence déjà mesurée (baseline `.10`)",
        "",
        f"- **{REFERENCE_QWEN4_MTP['name']}** (`{REFERENCE_QWEN4_MTP['host']}`) : "
        f"**{REFERENCE_QWEN4_MTP['avg_eval_tok_s']} tok/s** moy. "
        f"(code `{REFERENCE_QWEN4_MTP['code_tok_s']}`, JSON `{REFERENCE_QWEN4_MTP['json_tok_s']}`, "
        f"discussion `{REFERENCE_QWEN4_MTP['discussion_tok_s']}`).",
        "",
        "## Résultats mesurés",
        "",
        "| Cible / Candidat | Modèle | Statut | Eval moy. (tok/s) | Prompt moy. (tok/s) | JSON valide | Root-cause log |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]

    for r in runs:
        res_list = r.get("results") or []
        json_res = next((x for x in res_list if x.get("prompt") == "json_tool_call"), None)
        log_res = next((x for x in res_list if x.get("prompt") == "long_context_debug"), None)
        json_cell = "-" if json_res is None else ("OK" if json_res.get("json_valid") else "NON")
        log_cell = "-" if log_res is None else ("OK" if log_res.get("root_cause_hit") else "NON")
        lines.append(
            f"| `{r.get('label')}` | `{r.get('model') or '-'}` | `{r.get('status')}` | "
            f"**{r.get('avg_eval_tok_s', 0.0)}** | {r.get('avg_prompt_tok_s', 0.0)} | {json_cell} | {log_cell} |"
        )

    if win10_payload and isinstance(win10_payload.get("candidates"), list):
        for c in win10_payload["candidates"]:
            c_res = c.get("results") or []
            j_ok = any(x.get("prompt") == "json_tool_call" and x.get("json_valid") for x in c_res)
            l_ok = any(x.get("prompt") == "long_context_debug" and x.get("root_cause_hit") for x in c_res)
            lines.append(
                f"| `.10:{c.get('candidate')}` | `{c.get('model') or '-'}` | `{c.get('status') or 'ok'}` | "
                f"**{c.get('avg_eval_tok_s', 0.0)}** | {c.get('avg_prompt_tok_s', 0.0)} | "
                f"{'OK' if j_ok else '-'} | {'OK' if l_ok else '-'} |"
            )

    lines.extend(
        [
            "",
            "## Détail par prompt",
            "",
        ]
    )
    for r in runs:
        lines.append(f"### {r.get('label')} (`{r.get('base_url')}`)")
        if not r.get("results"):
            lines.append(f"- Statut : `{r.get('status')}`")
            lines.append("")
            continue
        for item in r["results"]:
            if item.get("ok"):
                extra = []
                if "json_valid" in item:
                    extra.append(f"json_valid={item['json_valid']}")
                if "root_cause_hit" in item:
                    extra.append(f"root_cause_hit={item['root_cause_hit']}")
                extra_str = (" · " + ", ".join(extra)) if extra else ""
                lines.append(
                    f"- `{item['prompt']}` : **{item['eval_tok_s']} tok/s** "
                    f"(prompt {item['prompt_tok_s']} tok/s, {item['completion_tokens']} tok en {item['elapsed_s']} s){extra_str}"
                )
            else:
                lines.append(f"- `{item['prompt']}` : échec ({item.get('error') or item.get('http_code')})")
        lines.append("")

    lines.extend(
        [
            "## Lancer les candidats sur Windows `.10` (0 Go VRAM au boot)",
            "",
            "```cmd",
            r"A:\LBG_Studios\tools\llama_win10\BENCH_CANDIDATES_WIN10.cmd",
            "```",
            "",
            "Puis fusionner sur `.143` :",
            "",
            "```bash",
            "python3 tools/bench_local_llm_2026.py --target 110 --merge-win10-json transfert_temp/bench_candidates_win10.json",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark multi-candidats LLM local (fin 2026).")
    parser.add_argument("--target", choices=["110", "10", "both", "none"], default="110")
    parser.add_argument("--url-110", default=DEFAULT_110_URL)
    parser.add_argument("--merge-win10-json", default="")
    parser.add_argument("--out", default=str(DEFAULT_REPORT))
    parser.add_argument("--timeout-s", type=float, default=180.0)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if args.dry_run:
        print(
            json.dumps(
                {
                    "ok": True,
                    "dry_run": True,
                    "target": args.target,
                    "out": args.out,
                    "prompts": [p["name"] for p in BENCH_PROMPTS],
                    "reference": REFERENCE_QWEN4_MTP,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    runs: list[dict[str, Any]] = []
    if args.target in ("110", "both"):
        runs.append(
            run_endpoint_benchmark(
                ".110:8085 (baseline CPU)",
                args.url_110,
                check_slots=True,
                timeout_s=args.timeout_s,
            )
        )
    if args.target in ("10", "both"):
        for lbl, url in (
            (".10:8085 (Qwen4 MTP)", "http://192.168.0.10:8085"),
            (".10:8086 (candidat llama.cpp)", "http://192.168.0.10:8086"),
            (".10:8087 (QEngine RTX)", "http://192.168.0.10:8087"),
        ):
            runs.append(run_endpoint_benchmark(lbl, url, check_slots=False, timeout_s=args.timeout_s))

    win10_payload: dict[str, Any] | None = None
    if args.merge_win10_json:
        p = Path(args.merge_win10_json).expanduser()
        if p.is_file():
            win10_payload = json.loads(p.read_text(encoding="utf-8"))

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_markdown_report(runs, win10_payload=win10_payload), encoding="utf-8")

    print(
        json.dumps(
            {
                "ok": True,
                "out": str(out_path),
                "runs": [
                    {
                        "label": r.get("label"),
                        "status": r.get("status"),
                        "model": r.get("model"),
                        "avg_eval_tok_s": r.get("avg_eval_tok_s", 0.0),
                    }
                    for r in runs
                ],
                "win10_merged": win10_payload is not None,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
