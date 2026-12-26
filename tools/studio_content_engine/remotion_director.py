#!/usr/bin/env python3
"""Orchestrateur Remotion Studio (0 EUR via `claude -p` local sur .110:8085).

- Récupère optionnellement les métriques live de `prime-hub` (.246:8787) avec fallback propre.
- Génère `props.json` dans `remotion_studio/`.
- Prépare la commande `claude --bare --strict-mcp-config` (0 EUR) si `--customize` est demandé.
- Exécute `--render` si `node_modules/.bin/remotion` est installé.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
REMOTION_DIR = Path(__file__).resolve().parent / "remotion_studio"
EXAMPLE_PROPS_PATH = REMOTION_DIR / "props.example.json"
CINETIC_EXAMPLE_PROPS_PATH = REMOTION_DIR / "cinetic_props.example.json"
DEFAULT_HUB_URL = "http://192.168.0.246:8787"
CLAUDE_SETTINGS = str(Path.home() / ".claude" / "settings.json")
VALID_TEMPLATES = ("pulse", "cinetic")
VALID_INKS = ("cyan", "amber", "coral", "emerald")


def _http_get_json(url: str, timeout_s: float = 3.0) -> dict[str, Any] | None:
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if 200 <= resp.status < 300:
                parsed = json.loads(resp.read().decode("utf-8"))
                return parsed if isinstance(parsed, dict) else None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None
    return None


def load_fallback_props() -> dict[str, Any]:
    if EXAMPLE_PROPS_PATH.is_file():
        return json.loads(EXAMPLE_PROPS_PATH.read_text(encoding="utf-8"))
    return {
        "title": "SCRAPALTAÏ LIVE",
        "subtitle": "Monde persistant 64×64 km · Simulation temps réel",
        "day": 268,
        "active_npcs": 310,
        "target_npcs": 600,
        "colonies_count": 8,
        "buildings_count": 96,
        "trails_count": 1411,
        "highlights": [
            "8 colonies alignées et reliées par caravanes autonomes",
            "Traces persistantes dans le sable & audio procédural",
            "Avatars 3D VRM animés + bâtiments émergents PNJ",
        ],
    }


def load_fallback_cinetic_props(ink: str = "cyan") -> dict[str, Any]:
    safe_ink = ink if ink in VALID_INKS else "cyan"
    if CINETIC_EXAMPLE_PROPS_PATH.is_file():
        data = json.loads(CINETIC_EXAMPLE_PROPS_PATH.read_text(encoding="utf-8"))
        data["ink"] = safe_ink
        return data
    base = load_fallback_props()
    return {
        "brand": "LBG STUDIOS · CINETIC V3",
        "hook": "Un monde vivant piloté en local",
        "highlightWords": ["vivant", "local", "Scrapaltaï"],
        "subtitle": base["subtitle"],
        "cta": "Scrapaltaï tourne en local avec Lia",
        "ink": safe_ink,
        "bpm": 124,
        "day": base["day"],
        "active_npcs": base["active_npcs"],
        "colonies_count": base["colonies_count"],
        "buildings_count": base["buildings_count"],
        "trails_count": base["trails_count"],
        "featureTitle": "Architecture Cinetic v3 prête",
        "featureLines": list(base["highlights"]),
    }


def fetch_live_prime_props(hub_url: str = DEFAULT_HUB_URL, timeout_s: float = 3.0) -> tuple[dict[str, Any], bool]:
    """Tente de lire les métriques live `.246:8787` avec repli propre sur `props.example.json`."""
    props = load_fallback_props()
    base = hub_url.rstrip("/")
    health = _http_get_json(f"{base}/healthz", timeout_s=timeout_s)
    demo = _http_get_json(f"{base}/v1/world/demographics", timeout_s=timeout_s)
    urb = _http_get_json(f"{base}/v1/world/urbanism", timeout_s=timeout_s)
    trails = _http_get_json(f"{base}/v1/world/trails?limit=1", timeout_s=timeout_s)

    if not any((health, demo, urb, trails)):
        return props, False

    if isinstance(health, dict) and health.get("day") is not None:
        props["day"] = int(health["day"])
    if isinstance(demo, dict):
        if demo.get("active_npcs") is not None:
            props["active_npcs"] = int(demo["active_npcs"])
        if demo.get("target_npcs") is not None:
            props["target_npcs"] = int(demo["target_npcs"])
        if isinstance(demo.get("settlements"), list):
            props["colonies_count"] = len(demo["settlements"])
    if isinstance(urb, dict):
        if urb.get("count") is not None:
            props["buildings_count"] = int(urb["count"])
        elif isinstance(urb.get("structures"), list):
            props["buildings_count"] = len(urb["structures"])
    if isinstance(trails, dict) and trails.get("total_cells") is not None:
        props["trails_count"] = int(trails["total_cells"])
    return props, True


def build_claude_customize_cmd(instruction: str, props_path: Path) -> list[str]:
    """Construit la commande `claude -p` locale (0 EUR, .110:8085) pour adapter la compo Remotion."""
    claude_bin = shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude")
    prompt = (
        f"CONTEXTE : studio Remotion dans `{REMOTION_DIR}` (`src/PrimeWorldPulse.tsx`, `src/Root.tsx`, `{props_path}`).\n"
        f"MANDAT : {instruction.strip()}\n"
        "CONTRAINTE : conserve les types TypeScript stricts et les compositions `PrimeWorldPulsePortrait` / `PrimeWorldPulseLandscape`."
    )
    return [
        claude_bin,
        "--bare",
        "--strict-mcp-config",
        "--settings",
        CLAUDE_SETTINGS,
        "--permission-mode",
        "acceptEdits",
        "--permission-prompts",
        "none",
        "--allowedTools",
        "Read,Edit,Write",
        "--output-format",
        "json",
        "--no-session-persistence",
        "-p",
        prompt,
    ]


def run_director(
    *,
    props_out: Path | None = None,
    fetch_live: bool = False,
    hub_url: str = DEFAULT_HUB_URL,
    customize: str = "",
    fmt: str = "portrait",
    template: str = "pulse",
    ink: str = "cyan",
    dry_run: bool = True,
    render: bool = False,
) -> dict[str, Any]:
    safe_template = template if template in VALID_TEMPLATES else "pulse"
    safe_ink = ink if ink in VALID_INKS else "cyan"
    target_props = props_out or (REMOTION_DIR / "props.json")
    live_used = False
    if fetch_live:
        live_props, live_used = fetch_live_prime_props(hub_url=hub_url)
    else:
        live_props = load_fallback_props()

    if safe_template == "cinetic":
        props = load_fallback_cinetic_props(ink=safe_ink)
        for k in ("day", "active_npcs", "colonies_count", "buildings_count", "trails_count"):
            if k in live_props:
                props[k] = live_props[k]
        comp_id = "CineticShowcasePortrait" if fmt == "portrait" else "CineticShowcaseLandscape"
        out_mp4 = REMOTION_DIR / "out" / f"cinetic_showcase_{fmt}.mp4"
    else:
        props = live_props
        comp_id = "PrimeWorldPulsePortrait" if fmt == "portrait" else "PrimeWorldPulseLandscape"
        out_mp4 = REMOTION_DIR / "out" / f"prime_pulse_{fmt}.mp4"

    target_props.parent.mkdir(parents=True, exist_ok=True)
    target_props.write_text(json.dumps(props, indent=2, ensure_ascii=False), encoding="utf-8")

    remotion_bin = REMOTION_DIR / "node_modules" / ".bin" / "remotion"
    claude_cmd = build_claude_customize_cmd(customize or "Ajuster les highlights et le rythme", target_props)

    res: dict[str, Any] = {
        "ok": True,
        "dry_run": dry_run,
        "template": safe_template,
        "ink": safe_ink,
        "live_metrics_used": live_used,
        "props_path": str(target_props),
        "composition": comp_id,
        "output_mp4": str(out_mp4),
        "remotion_installed": remotion_bin.is_file(),
        "claude_customize_cmd": claude_cmd,
        "render_cmd": [
            "npx",
            "remotion",
            "render",
            "src/index.ts",
            comp_id,
            str(out_mp4),
            f"--props={target_props}",
        ],
    }

    if render and not dry_run:
        if not remotion_bin.is_file():
            res["ok"] = False
            res["error"] = (
                f"Remotion non installé dans {REMOTION_DIR}/node_modules. "
                f"Exécute `cd {REMOTION_DIR} && npm install` puis relance."
            )
            return res
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [str(remotion_bin), "render", "src/index.ts", comp_id, str(out_mp4), f"--props={target_props}"],
            cwd=str(REMOTION_DIR),
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        res["ok"] = proc.returncode == 0
        res["render_rc"] = proc.returncode
        if proc.returncode != 0:
            res["error"] = (proc.stderr or proc.stdout).strip()[-400:]

    return res


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Directeur Remotion Studio (0 EUR `claude -p` local)")
    p.add_argument("--props-out", default=str(REMOTION_DIR / "props.json"))
    p.add_argument("--fetch-live", action="store_true", help="Tente de lire les stats live depuis .246:8787")
    p.add_argument("--hub-url", default=DEFAULT_HUB_URL)
    p.add_argument("--customize", default="", help="Instruction d'adaptation pour `claude -p` local")
    p.add_argument("--print-claude-cmd", action="store_true")
    p.add_argument("--format", choices=["portrait", "landscape"], default="portrait")
    p.add_argument("--template", choices=list(VALID_TEMPLATES), default="pulse")
    p.add_argument("--ink", choices=list(VALID_INKS), default="cyan")
    p.add_argument("--render", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)

    is_dry = args.dry_run or (not args.render)
    res = run_director(
        props_out=Path(args.props_out),
        fetch_live=args.fetch_live,
        hub_url=args.hub_url,
        customize=args.customize,
        fmt=args.format,
        template=args.template,
        ink=args.ink,
        dry_run=is_dry,
        render=args.render,
    )
    if args.print_claude_cmd:
        print(" ".join(res["claude_customize_cmd"]))
        return 0
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
