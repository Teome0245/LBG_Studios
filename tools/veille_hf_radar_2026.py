#!/usr/bin/env python3
"""Radar HuggingFace léger (fin 2026) pour les 6 modèles repérés en veille.

- Stdlib uniquement (urllib/json/argparse).
- Tolérant aux erreurs HTTP 404/401/403 et timeouts (aucun crash).
- Estime la compatibilité matérielle Win .10 (RTX 3060 12 Go VRAM) vs NUC .111 (CPU léger).
"""

from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / "docs" / "suivi" / "veille_modeles_fin2026.md"

TRACKED_MODELS: tuple[tuple[str, str, str], ...] = (
    ("image", "black-forest-labs/flux-3-image-klein", "Images / Dataset Lia (.10:8188)"),
    ("tts", "fishaudio/drama-3", "Voix expressive Lia (remplaçant Piper ?)"),
    ("tts", "software-mansion/Reverb-TTS", "TTS temps réel local"),
    ("stt", "Reson8/Rumble-2-Flash", "STT réactif Compagnon"),
    ("video", "Wan-AI/Wan2.2-I2V-A14B", "Successeur Wan 2.1 VACE (.10:8188)"),
    ("llm", "unsloth/Qwen4-35B-A3B-GGUF", "Référence GGUF Qwen 4 (.10)"),
    ("llm", "bartowski/Agent-Venus-35BA3B-GGUF", "Agentique/code/vision basé Qwen4 (.10 IQ2_XS 23,6 Go)"),
    ("llm", "bartowski/Nemotron-Labs-Cascade-3-30B-A3B-GGUF", "Debug long contexte / faible KV-cache (.10/.110 Q4_0 18,3 Go)"),
    ("llm", "bpx03/Qwen4-35B-A3B-KF4-DenseINT8-QEngine", "Checkpoint QEngine v2.7.1 RTX (.10 small-VRAM 12 Go, 46 Go SSD)"),
    ("llm", "mistralai/NemoChonk-Nano-95B-A7B-Preview", "Mistral 5 Nano 95B-A7B officiel (veille taille ≤35B / IQ2)"),
    ("llm", "grokked-it/Mistral-5-Nano-95B-A7B-Preview-abliterated-GGUF", "Mistral 5 Nano ablitéré GGUF (test faisabilité RAM .10/.110)"),
    ("llm", "antirez/mistral-5-nano-gguf", "Mistral 5 Nano GGUF communautaire (antirez)"),
    ("llm", "mistralai/NemoChonk-Flash-422B-A24B-Preview", "Mistral 5 Flash 422B-A24B (référence frontier open-weight)"),
)


def estimate_hw_fit(kind: str, repo_id: str, siblings: list[dict[str, Any]] | None = None) -> str:
    """Estime la compatibilité LAN (.10 RTX 3060 12 Go / .111 CPU léger) de façon déterministe."""
    low = repo_id.lower()
    gguf_files = [
        str(s.get("rfilename") or "")
        for s in (siblings or [])
        if str(s.get("rfilename") or "").lower().endswith(".gguf")
    ]
    if "agent-venus-35ba3b" in low:
        return ".10 (IQ2_XS 23,6 Go / IQ1_M 21,8 Go via --cpu-moe ; .110 très serré)"
    if "cascade-3-30b-a3b" in low:
        return ".10 & .110 (Q4_0 18,3 Go / IQ3_XS 19,1 Go, KV-cache très léger)"
    if "qengine" in low:
        return ".10 (mode small-VRAM 12 Go + streaming SSD, 46 Go ; 64 Go RAM rec.)"
    if "qwen4-35b-a3b" in low:
        return ".10 (32 Go RAM + 12 Go VRAM via --cpu-moe)"
    if "nemochonk-nano" in low or "mistral-5-nano" in low or "95b-a7b" in low:
        return ".10/.110 hors Q4 (95B-A7B ≈ 50+ Go RAM en Q4 ; tester uniquement IQ2_XXS ou attendre déclinaison ≤35B)"
    if "nemochonk-flash" in low or "422b" in low:
        return "Hors portée LAN actuel (422B MoE — référence veille uniquement)"
    if "wan2.2-i2v-a14b" in low:
        return ".10 (quant GGUF/FP8 recommandé, 12 Go VRAM serrés)"
    if "flux-3-image-klein" in low:
        return ".10 (12 Go VRAM — candidat direct ComfyUI :8188)"
    if kind in ("tts", "stt"):
        return ".10 ou .111 (à tester selon taille weights/ONNX)"
    if gguf_files:
        return f".10 ({len(gguf_files)} GGUF détectés)"
    return ".10 (vérifier taille safetensors / quantification)"


def _default_fetch_json(url: str, timeout_s: float = 10.0) -> tuple[int, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "LBG-Veille-Radar/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return int(resp.status), json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        return int(exc.code), {"error": str(exc)}
    except Exception as exc:
        return 0, {"error": f"{type(exc).__name__}: {exc}"}


def _extract_license(payload: dict[str, Any]) -> str:
    card = payload.get("cardData")
    if isinstance(card, dict) and card.get("license"):
        return str(card["license"])
    for tag in payload.get("tags") or []:
        if isinstance(tag, str) and tag.startswith("license:"):
            return tag.split(":", 1)[1]
    return "inconnue"


def inspect_model(
    kind: str,
    repo_id: str,
    usage: str,
    *,
    fetch_fn: Callable[[str, float], tuple[int, Any]] | None = None,
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    fetcher = fetch_fn or _default_fetch_json
    url = f"https://huggingface.co/api/models/{repo_id}"
    code, payload = fetcher(url, timeout_s)

    if code == 200 and isinstance(payload, dict):
        siblings = payload.get("siblings") if isinstance(payload.get("siblings"), list) else []
        notable = [
            str(s.get("rfilename") or "")
            for s in siblings
            if str(s.get("rfilename") or "").lower().endswith((".gguf", ".safetensors", ".onnx"))
        ][:6]
        return {
            "kind": kind,
            "repo_id": repo_id,
            "usage": usage,
            "status": "found",
            "license": _extract_license(payload),
            "downloads": int(payload.get("downloads") or 0),
            "last_modified": str(payload.get("lastModified") or "")[:10],
            "notable_files": notable,
            "hw_fit": estimate_hw_fit(kind, repo_id, siblings),
        }
    if code == 404:
        status = "not_found"
    elif code in (401, 403):
        status = "gated_or_auth"
    else:
        status = "error"
    return {
        "kind": kind,
        "repo_id": repo_id,
        "usage": usage,
        "status": status,
        "license": "-",
        "downloads": 0,
        "last_modified": "-",
        "notable_files": [],
        "hw_fit": estimate_hw_fit(kind, repo_id, []),
        "error": payload.get("error") if isinstance(payload, dict) else f"HTTP {code}",
    }


def render_markdown(entries: list[dict[str, Any]]) -> str:
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# Radar Veille Modèles IA — Fin 2026",
        "",
        f"**Mis à jour** : `{now_str}`  ",
        "**Cibles LAN** : `.10` (RTX 3060 12 Go VRAM + 32 Go RAM) · `.111` (NUC CPU léger H24)",
        "",
        "| Type | Dépôt HF | Statut | Licence | MàJ | Téléchargements | Fit LAN | Usage visé |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- |",
    ]
    for e in entries:
        lines.append(
            f"| `{e['kind']}` | `{e['repo_id']}` | `{e['status']}` | `{e['license']}` | "
            f"`{e['last_modified']}` | {e['downloads']} | {e['hw_fit']} | {e['usage']} |"
        )
    lines.append("")
    notes = [e for e in entries if e.get("notable_files")]
    if notes:
        lines.append("## Fichiers notables détectés")
        lines.append("")
        for e in notes:
            files_str = ", ".join(f"`{f}`" for f in e["notable_files"])
            lines.append(f"- **{e['repo_id']}** : {files_str}")
        lines.append("")
    return "\n".join(lines)


def run_radar(
    *,
    out_path: Path = DEFAULT_OUT,
    fetch_fn: Callable[[str, float], tuple[int, Any]] | None = None,
) -> list[dict[str, Any]]:
    entries = [inspect_model(k, r, u, fetch_fn=fetch_fn) for k, r, u in TRACKED_MODELS]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_markdown(entries), encoding="utf-8")
    return entries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Radar HuggingFace fin 2026.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)

    if args.dry_run:
        print(
            json.dumps(
                {
                    "ok": True,
                    "dry_run": True,
                    "out": args.out,
                    "models": [{"kind": k, "repo_id": r, "usage": u} for k, r, u in TRACKED_MODELS],
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    entries = run_radar(out_path=Path(args.out))
    print(json.dumps({"ok": True, "out": args.out, "count": len(entries)}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
