#!/usr/bin/env python3
"""Outillage Studio pour la voix expressive locale de Lia via Mimvox (`tarpetos/mimvox`).

- Stdlib uniquement (+ ffmpeg optionnel pour --prepare-reference).
- Sonde Mimvox LAN (`:8765`), prépare un clip de référence normalisé (mono 24 kHz PCM16),
  et génère un échantillon vocal de Lia avec balises expressives `[sigh]`, `[laugh]`, `[whisper]`.
- Repli propre sur Piper LAN (`.111:8098`) si `--allow-fallback-piper` est activé
  (les balises expressives sont automatiquement retirées pour Piper).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_MIMVOX_URL = os.getenv("LBG_MIMVOX_URL", "http://192.168.0.10:8765").rstrip("/")
DEFAULT_PIPER_URL = os.getenv("LBG_PIPER_URL", "http://192.168.0.111:8098").rstrip("/")
DEFAULT_VOICE = os.getenv("LBG_MIMVOX_VOICE", "Lia")
MIMVOX_VERSION = "v0.13.3"

DEMO_LIA_TEXT = (
    "Bonjour Teome ! [sigh] J'ai vérifié le studio cette nuit, tout est prêt. "
    "[laugh] Scrapaltaï tourne comme une horloge. "
    "[whisper] Et si on lançait le prochain prototype maintenant ?"
)

_EXPRESSIVE_RE = re.compile(r"\[(?:laugh|sigh|whisper|gasp|chuckle|snicker)\]", re.IGNORECASE)
_WS_RE = re.compile(r"\s+")


def strip_expressive_tags(text: str) -> str:
    return _WS_RE.sub(" ", _EXPRESSIVE_RE.sub(" ", str(text or ""))).strip()


def _auth_headers(api_key: str = "") -> dict[str, str]:
    tok = (api_key or os.getenv("LBG_MIMVOX_API_KEY") or "").strip()
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def check_mimvox(
    *,
    mimvox_url: str = DEFAULT_MIMVOX_URL,
    piper_url: str = DEFAULT_PIPER_URL,
    api_key: str = "",
    timeout_s: float = 3.0,
) -> dict[str, Any]:
    """Vérifie la dispo de Mimvox (:8765), Piper (.111:8098) et ffmpeg."""
    base = mimvox_url.rstrip("/")
    mimvox_ok = False
    mimvox_status = 0
    mimvox_err = ""
    try:
        req = urllib.request.Request(f"{base}/openapi.json", headers=_auth_headers(api_key))
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            mimvox_status = int(resp.status)
            mimvox_ok = 200 <= mimvox_status < 300
    except urllib.error.HTTPError as exc:
        mimvox_status = int(exc.code)
        mimvox_err = str(exc)
    except Exception as exc:
        mimvox_err = f"{type(exc).__name__}: {exc}"

    piper_ok = False
    try:
        with urllib.request.urlopen(f"{piper_url.rstrip('/')}/healthz", timeout=timeout_s) as resp:
            piper_ok = 200 <= int(resp.status) < 300
    except Exception:
        piper_ok = False

    return {
        "ok": True,
        "mimvox_url": base,
        "mimvox_reachable": mimvox_ok,
        "mimvox_status": mimvox_status,
        "mimvox_error": mimvox_err,
        "piper_url": piper_url.rstrip("/"),
        "piper_reachable": piper_ok,
        "ffmpeg_available": shutil.which("ffmpeg") is not None,
        "install_hints": {
            "windows_10_rtx3060": rf"A:\LBG_Studios\tools\studio_content_engine\INSTALL_MIMVOX_WIN10.cmd ({MIMVOX_VERSION})",
            "linux_143_deb": f"https://github.com/tarpetos/mimvox/releases/download/{MIMVOX_VERSION}/mimvox_0.13.3_amd64.deb",
            "docker_headless": "ghcr.io/tarpetos/mimvox",
        },
    }


def build_prepare_ref_cmd(input_path: Path, output_path: Path, *, max_duration_s: int = 25) -> list[str]:
    """Construit la commande ffmpeg pour normaliser un clip de référence voix Lia (mono 24 kHz PCM16)."""
    safe_dur = max(10, min(int(max_duration_s), 60))
    return [
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-t",
        str(safe_dur),
        "-ac",
        "1",
        "-ar",
        "24000",
        "-af",
        "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-c:a",
        "pcm_s16le",
        str(output_path),
    ]


def prepare_reference_clip(input_path: Path, output_path: Path, *, max_duration_s: int = 25) -> dict[str, Any]:
    if not input_path.is_file():
        return {"ok": False, "error": f"Fichier audio source introuvable : {input_path}"}
    if shutil.which("ffmpeg") is None:
        return {"ok": False, "error": "ffmpeg introuvable sur cette machine."}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_prepare_ref_cmd(input_path, output_path, max_duration_s=max_duration_s)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    if proc.returncode != 0 or not output_path.is_file():
        return {"ok": False, "error": (proc.stderr or proc.stdout).strip()[-300:]}
    return {
        "ok": True,
        "output": str(output_path),
        "bytes": output_path.stat().st_size,
        "cmd": cmd,
    }


def synthesize_text(
    text: str,
    output_path: Path,
    *,
    voice: str = DEFAULT_VOICE,
    mimvox_url: str = DEFAULT_MIMVOX_URL,
    piper_url: str = DEFAULT_PIPER_URL,
    api_key: str = "",
    audio_format: str = "mp3",
    allow_fallback_piper: bool = False,
    timeout_s: float = 45.0,
) -> dict[str, Any]:
    """Synthétise un texte via Mimvox (`:8765`), avec repli optionnel vers Piper (`.111:8098`)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fmt = audio_format if audio_format in ("mp3", "wav", "opus", "flac") else "mp3"
    headers = {"Content-Type": "application/json", **_auth_headers(api_key)}
    payload = json.dumps(
        {
            "model": "mimvox",
            "voice": voice,
            "input": text,
            "response_format": fmt,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{mimvox_url.rstrip('/')}/v1/audio/speech",
        data=payload,
        headers=headers,
        method="POST",
    )
    mimvox_err = ""
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            audio = resp.read()
        if audio:
            output_path.write_bytes(audio)
            return {
                "ok": True,
                "provider": "mimvox",
                "voice": voice,
                "output": str(output_path),
                "bytes": len(audio),
            }
        mimvox_err = "mimvox_empty_audio"
    except Exception as exc:
        mimvox_err = f"{type(exc).__name__}: {exc}"

    if not allow_fallback_piper:
        return {"ok": False, "provider": "mimvox", "error": mimvox_err}

    clean_text = strip_expressive_tags(text)
    wav_path = output_path.with_suffix(".wav")
    p_payload = json.dumps({"text": clean_text, "voice": "fr_FR-siwis-medium"}).encode("utf-8")
    p_req = urllib.request.Request(
        f"{piper_url.rstrip('/')}/v1/tts",
        data=p_payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(p_req, timeout=timeout_s) as resp:
            wav_bytes = resp.read()
        if not wav_bytes:
            return {"ok": False, "provider": "piper", "error": "piper_empty_audio", "mimvox_error": mimvox_err}
        wav_path.write_bytes(wav_bytes)
        return {
            "ok": True,
            "provider": "piper",
            "fallback_from": "mimvox",
            "mimvox_error": mimvox_err[:180],
            "voice": "fr_FR-siwis-medium",
            "output": str(wav_path),
            "bytes": len(wav_bytes),
        }
    except Exception as exc:
        return {
            "ok": False,
            "provider": "piper",
            "mimvox_error": mimvox_err[:180],
            "error": f"{type(exc).__name__}: {exc}",
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Outillage Studio Mimvox pour la voix expressive de Lia.")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--prepare-reference", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--speak", default="")
    parser.add_argument("--demo-lia", action="store_true")
    parser.add_argument("--out-dir", default="transfert_temp/lia_voice_demo")
    parser.add_argument("--voice", default=DEFAULT_VOICE)
    parser.add_argument("--mimvox-url", default=DEFAULT_MIMVOX_URL)
    parser.add_argument("--piper-url", default=DEFAULT_PIPER_URL)
    parser.add_argument("--format", default="mp3", choices=["mp3", "wav", "opus", "flac"])
    parser.add_argument("--allow-fallback-piper", action="store_true")
    args = parser.parse_args(argv)

    if args.check:
        res = check_mimvox(mimvox_url=args.mimvox_url, piper_url=args.piper_url)
    elif args.prepare_reference:
        if not args.out:
            res = {"ok": False, "error": "--out est requis avec --prepare-reference."}
        else:
            res = prepare_reference_clip(Path(args.prepare_reference), Path(args.out))
    elif args.demo_lia:
        out_dir = Path(args.out_dir)
        out_file = out_dir / f"lia_demo_expressive.{args.format}"
        res = synthesize_text(
            DEMO_LIA_TEXT,
            out_file,
            voice=args.voice,
            mimvox_url=args.mimvox_url,
            piper_url=args.piper_url,
            audio_format=args.format,
            allow_fallback_piper=args.allow_fallback_piper,
        )
        res["text"] = DEMO_LIA_TEXT
    elif args.speak:
        out_file = Path(args.out) if args.out else Path(args.out_dir) / f"lia_speak.{args.format}"
        res = synthesize_text(
            args.speak,
            out_file,
            voice=args.voice,
            mimvox_url=args.mimvox_url,
            piper_url=args.piper_url,
            audio_format=args.format,
            allow_fallback_piper=args.allow_fallback_piper,
        )
    else:
        res = check_mimvox(mimvox_url=args.mimvox_url, piper_url=args.piper_url)

    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
