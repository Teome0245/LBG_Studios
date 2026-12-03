#!/usr/bin/env python3
"""bench_gemma4_turbo_10.py — Benchmark comparatif Ollama RTX 3060 12 Go (.10:11434).

Compare `huihui_ai/gemma-4-abliterated:E4b-qat` (actuel Turbo GPU) avec `gemma4:12b`
(ou `huihui_ai/gemma-4-abliterated:12b`) sur :
- VRAM réelle occupée (`/api/ps`, critique pour une RTX 3060 12 Go)
- Débit prompt eval & génération (tok/s)
- Latence totale
- Précision JSON / raisonnement technique (tool-calling Gladys)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from typing import Any

OLLAMA_URL = "http://192.168.0.10:11434"
DEFAULT_MODELS = [
    "huihui_ai/gemma-4-abliterated:E4b-qat",
    "huihui_ai/gemma-4-abliterated:12b",
    "gemma4:12b",
]

TEST_PROMPT = (
    "Tu es Gladys (LBG Studios). Réponds UNIQUEMENT en JSON valide avec les clés "
    '{"tool": "render_vrm_turntable_360", "args": {"vrm_model": "LBG_Nova_Valkyrie.vrm", "frames": 24}, "reason": "..."} '
    "pour lancer un turntable 360° sur Nova Valkyrie."
)


def _get_json(url: str, timeout: float = 5.0) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _list_models(base_url: str) -> list[str]:
    data = _get_json(f"{base_url}/api/tags", timeout=5.0)
    return [m["name"] for m in data.get("models", [])]


def _pull_model(base_url: str, model: str) -> bool:
    print(f"[Bench] Pull de '{model}' sur {base_url} (streaming)...", flush=True)
    req = urllib.request.Request(
        f"{base_url}/api/pull",
        data=json.dumps({"name": model, "stream": True}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    last_status = ""
    try:
        with urllib.request.urlopen(req, timeout=900.0) as resp:
            for raw in resp:
                line = raw.decode("utf-8", errors="ignore").strip()
                if not line:
                    continue
                ev = json.loads(line)
                if ev.get("error"):
                    print(f"[Bench] Erreur pull {model}: {ev['error']}", flush=True)
                    return False
                st = str(ev.get("status") or "")
                if st != last_status:
                    print(f"  -> {st}", flush=True)
                    last_status = st
        return True
    except Exception as exc:
        print(f"[Bench] Exception pull {model}: {exc}", flush=True)
        return False


def benchmark_model(base_url: str, model: str) -> dict[str, Any]:
    t0 = time.perf_counter()
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": TEST_PROMPT}],
        "stream": False,
        "keep_alive": "2m",
        "options": {"temperature": 0.1, "num_ctx": 8192},
    }
    req = urllib.request.Request(
        f"{base_url}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return {"model": model, "ok": False, "error": str(exc)}

    wall_s = round(time.perf_counter() - t0, 2)
    eval_count = int(data.get("eval_count") or 0)
    eval_ns = int(data.get("eval_duration") or 1)
    prompt_count = int(data.get("prompt_eval_count") or 0)
    prompt_ns = int(data.get("prompt_eval_duration") or 1)
    gen_tps = round(eval_count / (eval_ns / 1e9), 1) if eval_count else 0.0
    prompt_tps = round(prompt_count / (prompt_ns / 1e9), 1) if prompt_count else 0.0
    content = str(data.get("message", {}).get("content") or "").strip()

    json_valid = False
    try:
        start = content.find("{")
        end = content.rfind("}")
        if start != -1 and end > start:
            obj = json.loads(content[start : end + 1])
            json_valid = isinstance(obj, dict) and obj.get("tool") == "render_vrm_turntable_360"
    except Exception:
        json_valid = False

    vram_gb = None
    total_gb = None
    try:
        ps = _get_json(f"{base_url}/api/ps", timeout=5.0)
        for m in ps.get("models", []):
            if m.get("name") == model or m.get("model") == model:
                vram_gb = round(int(m.get("size_vram") or 0) / (1024**3), 2)
                total_gb = round(int(m.get("size") or 0) / (1024**3), 2)
    except Exception:
        pass

    return {
        "model": model,
        "ok": True,
        "wall_s": wall_s,
        "gen_tok_s": gen_tps,
        "prompt_tok_s": prompt_tps,
        "eval_tokens": eval_count,
        "vram_gb": vram_gb,
        "total_size_gb": total_gb,
        "vram_fit_100pct": (vram_gb is not None and total_gb is not None and vram_gb >= total_gb * 0.95),
        "json_tool_valid": json_valid,
        "sample_preview": content[:180],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark Gemma 4 E4B vs 12B sur RTX 3060 12 Go (.10)")
    parser.add_argument("--url", default=OLLAMA_URL)
    parser.add_argument("--pull", action="store_true", help="Pull aussi huihui_ai/gemma-4-abliterated:12b (fallback gemma4:12b) avant bench")
    parser.add_argument("--models", nargs="*", default=None)
    args = parser.parse_args()

    installed = _list_models(args.url)
    targets = list(args.models) if args.models else [m for m in DEFAULT_MODELS if m in installed]

    if args.pull:
        for cand in ("huihui_ai/gemma-4-abliterated:12b", "gemma4:12b"):
            if cand in installed:
                if cand not in targets:
                    targets.append(cand)
                break
            if _pull_model(args.url, cand):
                targets.append(cand)
                break

    if not targets:
        print(json.dumps({"ok": False, "error": "Aucun modèle cible installé sur .10", "installed": installed}, indent=2))
        return 1

    results = [benchmark_model(args.url, m) for m in targets]
    print(json.dumps({"ok": True, "ollama_url": args.url, "installed_models": installed, "results": results}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
