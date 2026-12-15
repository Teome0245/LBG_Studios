#!/usr/bin/env python3
"""Benchmark comparatif objectif des LLM locaux LBG (.110, .10, Qwen4-35B-A3B).

Exécute 3 épreuves standardisées (0 €) sur chaque endpoint OpenAI-compatible joignable :
1. `speed_fr`  : synthèse technique FR (~180 tokens) -> prompt_tok_s, gen_tok_s, latency_s
2. `code_exec` : génération d'une fonction `sort_semver(versions)` + exécution de 4 assertions réelles (0..4)
3. `json_tool` : génération d'un appel outil JSON strict sans texte parasite (bool)

Exporte le rapport dans `docs/benchmarks/bench_local_llm_latest.md` et `.json`.
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = REPO_ROOT / "docs" / "benchmarks"

PRESET_TARGETS: dict[str, str] = {
    "110": "http://192.168.0.110:8085/v1",
    "10": "http://192.168.0.10:8085/v1",
    "qwen4_10": "http://192.168.0.10:8086/v1",
    "inkling2_10": "http://192.168.0.10:8086/v1",
}


def _http_get_json(url: str, timeout_s: float = 3.0) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_post_json(url: str, payload: dict[str, Any], timeout_s: float = 120.0) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _extract_code_block(text: str) -> str:
    m = re.search(r"```(?:python)?\s*\n(.*?)```", text or "", re.DOTALL | re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return (text or "").strip()


def evaluate_code_answer(raw_text: str) -> tuple[int, str]:
    """Exécute 4 tests unitaires sur `sort_semver(versions)` dans un namespace isolé."""
    code = _extract_code_block(raw_text)
    if "def sort_semver" not in code:
        return 0, "Fonction sort_semver absente"
    if any(bad in code for bad in ("import os", "import sys", "subprocess", "open(", "__import__")):
        return 0, "Import ou primitive non autorisée"

    safe_builtins = {
        "int": int,
        "str": str,
        "list": list,
        "tuple": tuple,
        "sorted": sorted,
        "len": len,
        "min": min,
        "max": max,
        "enumerate": enumerate,
        "zip": zip,
        "map": map,
        "range": range,
        "ValueError": ValueError,
    }
    ns: dict[str, Any] = {"__builtins__": safe_builtins}
    try:
        exec(code, ns, ns)
    except Exception as exc:
        return 0, f"Erreur exec: {type(exc).__name__}: {exc}"

    fn = ns.get("sort_semver")
    if not callable(fn):
        return 0, "sort_semver non callable"

    cases = [
        (["1.10.0", "1.2.0", "1.9.5"], ["1.2.0", "1.9.5", "1.10.0"]),
        (["2.0.0", "10.0.1", "2.1.0"], ["2.0.0", "2.1.0", "10.0.1"]),
        (["0.1.0", "0.1.10", "0.1.2"], ["0.1.0", "0.1.2", "0.1.10"]),
        (["v1.2.3", "v1.10.0", "v1.2.1"], ["v1.2.1", "v1.2.3", "v1.10.0"]),
    ]
    passed = 0
    errors: list[str] = []
    for inp, expected in cases:
        try:
            got = fn(list(inp))
            if got == expected:
                passed += 1
            else:
                errors.append(f"got={got} != exp={expected}")
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
    return passed, "OK" if passed == len(cases) else "; ".join(errors[:2])


def evaluate_json_tool_answer(raw_text: str) -> tuple[bool, str]:
    """Vérifie que la sortie est du JSON pur appelant `control_avatar_studio_3d` -> `villa_terrace`."""
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        obj = json.loads(cleaned)
    except Exception as exc:
        return False, f"JSON invalide: {type(exc).__name__}"
    if not isinstance(obj, dict):
        return False, "Objet JSON attendu"
    args = obj.get("arguments")
    if (
        obj.get("tool") == "control_avatar_studio_3d"
        and isinstance(args, dict)
        and args.get("action") == "set_stage"
        and args.get("stage") == "villa_terrace"
    ):
        return True, "OK"
    return False, f"Champs inattendus: {cleaned[:120]}"


def _probe_model_id(base_url: str) -> str | None:
    try:
        data = _http_get_json(f"{base_url.rstrip('/')}/models", timeout_s=3.0)
        items = data.get("data") or data.get("models") or []
        for item in items:
            if isinstance(item, dict):
                mid = item.get("id") or item.get("name") or item.get("model")
                if isinstance(mid, str) and mid.strip():
                    return mid.strip()
    except Exception:
        return None
    return None


def _chat_once(base_url: str, model: str, prompt: str, max_tokens: int = 240, timeout_s: float = 120.0) -> dict[str, Any]:
    t0 = time.time()
    resp = _http_post_json(
        f"{base_url.rstrip('/')}/chat/completions",
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
            "max_tokens": max_tokens,
        },
        timeout_s=timeout_s,
    )
    elapsed = round(time.time() - t0, 2)
    choices = resp.get("choices") or []
    content = str((choices[0].get("message") or {}).get("content") or "") if choices else ""
    timings = resp.get("timings") or {}
    usage = resp.get("usage") or {}
    return {
        "content": content,
        "elapsed_s": elapsed,
        "prompt_tok_s": round(float(timings.get("prompt_per_second") or 0.0), 1),
        "gen_tok_s": round(float(timings.get("predicted_per_second") or 0.0), 1),
        "completion_tokens": int(usage.get("completion_tokens") or 0),
    }


def benchmark_endpoint(label: str, base_url: str, timeout_s: float = 120.0) -> dict[str, Any]:
    """Exécute les 3 épreuves sur un endpoint OpenAI-compatible."""
    model_id = _probe_model_id(base_url)
    if not model_id:
        return {"label": label, "url": base_url, "online": False, "error": "Injoignable ou aucun modèle actif"}

    # 1. Vitesse & qualité FR
    r_speed = _chat_once(
        base_url,
        model_id,
        "Explique en 5 phrases concises l'intérêt du Mixture-of-Experts (MoE) pour faire tourner un LLM local sans GPU massif.",
        max_tokens=220,
        timeout_s=timeout_s,
    )

    # 2. Code Python exécutable
    r_code = _chat_once(
        base_url,
        model_id,
        (
            "Écris uniquement une fonction Python pure `sort_semver(versions: list[str]) -> list[str]` "
            "qui trie des versions sémantiques comme ['1.10.0', '1.2.0', 'v1.2.1'] par ordre croissant "
            "(en ignorant un éventuel préfixe 'v'). Retourne uniquement le bloc ```python ... ```."
        ),
        max_tokens=280,
        timeout_s=timeout_s,
    )
    code_score, code_note = evaluate_code_answer(r_code["content"])

    # 3. JSON tool-calling strict
    r_json = _chat_once(
        base_url,
        model_id,
        (
            "Réponds UNIQUEMENT par un objet JSON valide (zéro texte autour) respectant ce schéma : "
            '{"tool": "control_avatar_studio_3d", "arguments": {"action": "set_stage", "stage": "villa_terrace"}}.'
        ),
        max_tokens=120,
        timeout_s=timeout_s,
    )
    json_ok, json_note = evaluate_json_tool_answer(r_json["content"])

    return {
        "label": label,
        "url": base_url,
        "online": True,
        "model": model_id,
        "speed_fr": {
            "prompt_tok_s": r_speed["prompt_tok_s"],
            "gen_tok_s": r_speed["gen_tok_s"],
            "latency_s": r_speed["elapsed_s"],
            "tokens": r_speed["completion_tokens"],
        },
        "code_exec": {"score": code_score, "max": 4, "note": code_note, "gen_tok_s": r_code["gen_tok_s"]},
        "json_tool": {"ok": json_ok, "note": json_note, "latency_s": r_json["elapsed_s"]},
    }


def render_markdown_report(results: list[dict[str, Any]]) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "# Benchmark LLM Locaux LBG Studios",
        "",
        f"- **Date** : {now}",
        "- **Protocole** : `speed_fr` (synthèse 5 phrases), `code_exec` (4 tests unitaires `sort_semver`), `json_tool` (JSON strict)",
        "",
        "| Cible | Modèle | Statut | Prefill (tok/s) | Gen (tok/s) | Latence FR | Code (`/4`) | JSON strict |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        if not r.get("online"):
            lines.append(f"| `{r['label']}` | — | Hors ligne ({r.get('error', '')[:40]}) | — | — | — | — | — |")
            continue
        sp = r["speed_fr"]
        cd = r["code_exec"]
        js = r["json_tool"]
        lines.append(
            f"| `{r['label']}` | `{r['model']}` | OK | {sp['prompt_tok_s']} | {sp['gen_tok_s']} | "
            f"{sp['latency_s']}s | {cd['score']}/{cd['max']} | {'OK' if js['ok'] else 'KO'} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark comparatif LLM locaux (.110 / .10 / Qwen4 / Inkling 2 Mini)")
    parser.add_argument("--targets", default="110,10", help="Cibles séparées par virgule (110, 10, qwen4_10, inkling2_10)")
    parser.add_argument("--url", action="append", default=[], help="URL OpenAI-compatible custom (label=url ou url)")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args()

    jobs: list[tuple[str, str]] = []
    for t in (args.targets or "").split(","):
        key = t.strip()
        if key in PRESET_TARGETS:
            jobs.append((key, PRESET_TARGETS[key]))
    for idx, u in enumerate(args.url or []):
        if "=" in u:
            lbl, base = u.split("=", 1)
            jobs.append((lbl.strip(), base.strip()))
        else:
            jobs.append((f"custom_{idx + 1}", u.strip()))

    results = [benchmark_endpoint(lbl, url, timeout_s=args.timeout) for lbl, url in jobs]
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    md = render_markdown_report(results)
    (out_dir / "bench_local_llm_latest.md").write_text(md, encoding="utf-8")
    (out_dir / "bench_local_llm_latest.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps({"ok": True, "results": results, "report_md": str(out_dir / "bench_local_llm_latest.md")}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
