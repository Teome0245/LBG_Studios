#!/usr/bin/env python3
"""Gladys Avatar Studio 3D Control — Pilotage temps réel de `packages/avatar-studio-godot/` (:8790).

Permet à Gladys, à Code Mode (`gladys.studio_3d(...)`) et au CLI de piloter la scène 3D
sur `.143` (local) ou `.10` (Windows) sans vol de souris : décor, avatar VRM, position (x, z, yaw),
pose/expression, teintes, caméras 3D posables, timeline et captures PNG.
Inclut un fallback headless `xvfb-run` pour les captures si aucun Studio GUI n'est ouvert.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
GODOT_PROJECT_DIR = REPO_ROOT / "packages" / "avatar-studio-godot"
CANDIDATE_URLS = (
    "http://127.0.0.1:8790",
    "http://192.168.0.10:8790",
)


def _headers() -> dict[str, str]:
    hdrs = {"Content-Type": "application/json", "Accept": "application/json"}
    tok = (os.getenv("LBG_STUDIO_TOKEN") or "").strip()
    if tok:
        hdrs["X-Studio-Token"] = tok
    return hdrs


def _http_get(url: str, timeout_s: float = 2.0) -> dict[str, Any]:
    req = urllib.request.Request(url, headers=_headers(), method="GET")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_post(url: str, payload: dict[str, Any], timeout_s: float = 10.0) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=_headers(), method="POST")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


def resolve_studio_url(explicit_url: str | None = None) -> str | None:
    """Résout l'URL active du serveur HTTP Avatar Studio Godot (:8790)."""
    if explicit_url and explicit_url.strip():
        return explicit_url.strip().rstrip("/")
    env_url = (os.getenv("LBG_AVATAR_STUDIO_URL") or "").strip().rstrip("/")
    candidates = [env_url] if env_url else list(CANDIDATE_URLS)
    for base in candidates:
        if not base:
            continue
        try:
            health = _http_get(f"{base}/health", timeout_s=1.5)
            if isinstance(health, dict) and health.get("ok"):
                return base
        except Exception:
            continue
    return None


def get_studio_status(url: str | None = None) -> dict[str, Any]:
    """Sonde les instances Godot Studio (.143 et .10) et renvoie l'état live si actif."""
    active = resolve_studio_url(url)
    if not active:
        return {
            "ok": False,
            "online": False,
            "checked_urls": list(CANDIDATE_URLS),
            "error": (
                "Aucune instance Avatar Studio Godot joignable sur :8790 (.143 ou .10). "
                "Lance `packages/avatar-studio-godot/launch_studio.sh` ou utilise `snapshot` headless."
            ),
        }
    try:
        state = _http_get(f"{active}/state", timeout_s=3.0)
        return {
            "ok": True,
            "online": True,
            "active_url": active,
            "state": state,
        }
    except Exception as exc:
        return {
            "ok": False,
            "online": False,
            "active_url": active,
            "error": f"Échec lecture /state sur {active}: {type(exc).__name__}: {exc}",
        }


def send_studio_command(
    action: str,
    params: dict[str, Any] | None = None,
    *,
    url: str | None = None,
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    """Envoie une commande ou un batch au Studio 3D actif."""
    active = resolve_studio_url(url)
    if not active:
        return {
            "ok": False,
            "online": False,
            "error": "Avatar Studio Godot hors ligne (:8790). Impossible d'exécuter '" + action + "'.",
        }
    payload: dict[str, Any] = dict(params or {})
    payload["action"] = action
    try:
        res = _http_post(f"{active}/command", payload, timeout_s=timeout_s)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        return {"ok": False, "active_url": active, "error": f"HTTP {exc.code}: {detail}"}
    except Exception as exc:
        return {"ok": False, "active_url": active, "error": f"Erreur /command ({active}): {type(exc).__name__}: {exc}"}

    # Si capture_snapshot planifiée sur un chemin local .143, attendre brièvement l'écriture disque
    if action == "capture_snapshot" and isinstance(res, dict) and res.get("ok") and res.get("path"):
        snap_path = Path(str(res["path"]))
        if active.startswith(("http://127.0.0.1", "http://localhost")):
            deadline = time.time() + 3.0
            while time.time() < deadline:
                if snap_path.is_file() and snap_path.stat().st_size > 0:
                    res["file_ready"] = True
                    res["size_bytes"] = snap_path.stat().st_size
                    break
                time.sleep(0.1)
    if isinstance(res, dict):
        res.setdefault("active_url", active)
    return res


def apply_scene_batch(
    *,
    stage: str | None = None,
    avatar: str | None = None,
    x: float | None = None,
    z: float | None = None,
    yaw_deg: float | None = None,
    pose: str | None = None,
    expression: str | None = None,
    cam_preset: str | None = None,
    place_cam_name: str | None = None,
    hud_visible: bool | None = None,
    snapshot_path: str | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    """Compose et exécute un batch complet de mise en scène 3D en un seul appel."""
    steps: list[dict[str, Any]] = []
    if stage:
        steps.append({"action": "set_stage", "stage": stage})
    if avatar:
        steps.append({"action": "load_avatar", "avatar": avatar})
    if x is not None or z is not None or yaw_deg is not None:
        tr: dict[str, Any] = {"action": "set_transform"}
        if x is not None:
            tr["x"] = float(x)
        if z is not None:
            tr["z"] = float(z)
        if yaw_deg is not None:
            tr["yaw_deg"] = float(yaw_deg)
        steps.append(tr)
    if pose:
        steps.append({"action": "set_pose", "pose": pose})
    if expression:
        steps.append({"action": "set_expression", "expression": expression})
    if cam_preset:
        steps.append({"action": "set_camera_preset", "preset": cam_preset})
    if place_cam_name:
        steps.append({"action": "place_camera", "name": place_cam_name, "activate": True})
    if hud_visible is not None:
        steps.append({"action": "set_hud", "visible": bool(hud_visible)})
    if snapshot_path:
        steps.append({"action": "capture_snapshot", "path": snapshot_path})

    if not steps:
        return {"ok": False, "error": "Aucune directive de mise en scène fournie."}

    res = send_studio_command("batch", {"steps": steps}, url=url)
    if snapshot_path and isinstance(res, dict) and res.get("ok"):
        snap = Path(snapshot_path)
        deadline = time.time() + 3.0
        while time.time() < deadline:
            if snap.is_file() and snap.stat().st_size > 0:
                res["snapshot_ready"] = True
                res["snapshot_size_bytes"] = snap.stat().st_size
                break
            time.sleep(0.1)
    return res


def render_headless_snapshot(
    stage: str = "villa_terrace",
    avatar: str = "Lia_NeonEcho.vrm",
    snapshot_path: str = "/tmp/lia_studio_snapshot.png",
    *,
    mode: str = "cas",
    time_sec: float = 0.0,
    timeout_s: int = 45,
) -> dict[str, Any]:
    """Fallback GPU/Xvfb : lance Godot ponctuellement pour capturer un PNG si le Studio GUI est fermé."""
    godot_bin = os.getenv("GODOT_BIN") or shutil.which("godot") or "/home/lbg/.local/bin/godot"
    if not Path(godot_bin).exists() and not shutil.which(godot_bin):
        return {"ok": False, "error": f"Binaire Godot introuvable : {godot_bin}"}

    out_path = Path(snapshot_path).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    base_cmd = [
        godot_bin,
        "--path",
        str(GODOT_PROJECT_DIR),
        "--rendering-driver",
        "vulkan",
        "--",
        "--no-control-server",
        "--mode",
        mode,
        "--stage",
        stage,
        "--avatar",
        avatar,
        "--time",
        str(time_sec),
        "--snapshot",
        str(out_path),
    ]
    xvfb = shutil.which("xvfb-run")
    cmd = [xvfb, "-a", *base_cmd] if (xvfb and not os.getenv("DISPLAY")) else base_cmd

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=max(10, min(int(timeout_s), 120)), check=False)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Timeout rendu snapshot Godot ({timeout_s}s)"}

    exists = out_path.is_file() and out_path.stat().st_size > 0
    return {
        "ok": proc.returncode == 0 and exists,
        "returncode": proc.returncode,
        "snapshot_path": str(out_path),
        "size_bytes": out_path.stat().st_size if exists else 0,
        "stderr": (proc.stderr or "")[-600:],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Gladys Avatar Studio 3D Control (:8790)")
    parser.add_argument("--url", default=None, help="URL explicite (ex: http://127.0.0.1:8790)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Sonde les instances Godot Studio (.143 / .10) et renvoie l'état")
    sub.add_parser("state", help="Alias de status (retourne /state)")

    p_cmd = sub.add_parser("command", help="Envoie une commande JSON /command")
    p_cmd.add_argument("action", help="Action (set_stage, set_transform, place_camera, batch...)")
    p_cmd.add_argument("--params-json", default="{}", help="Paramètres JSON de la commande")

    p_scene = sub.add_parser("scene", help="Applique une mise en scène complète en 1 batch")
    p_scene.add_argument("--stage", default=None)
    p_scene.add_argument("--avatar", default=None)
    p_scene.add_argument("--x", type=float, default=None)
    p_scene.add_argument("--z", type=float, default=None)
    p_scene.add_argument("--yaw", type=float, default=None)
    p_scene.add_argument("--pose", default=None)
    p_scene.add_argument("--exp", default=None)
    p_scene.add_argument("--cam", default=None)
    p_scene.add_argument("--place-cam", default=None)
    p_scene.add_argument("--hud", choices=["on", "off"], default=None)
    p_scene.add_argument("--snapshot", default=None)

    p_snap = sub.add_parser("snapshot", help="Capture un snapshot (live si Studio ouvert, sinon fallback Godot)")
    p_snap.add_argument("--stage", default="villa_terrace")
    p_snap.add_argument("--avatar", default="Lia_NeonEcho.vrm")
    p_snap.add_argument("--out", default="/tmp/lia_studio_snapshot.png")
    p_snap.add_argument("--mode", default="cas")
    p_snap.add_argument("--time", type=float, default=0.0)

    p_shoot = sub.add_parser("shoot", help="Lance un tournage storyboard multi-plans via studio3d_director")
    p_shoot.add_argument("--preset", default="villa_showcase")
    p_shoot.add_argument("--mode", choices=["dry_run", "live", "render"], default="dry_run")
    p_shoot.add_argument("--stage", default=None)
    p_shoot.add_argument("--avatar", default=None)
    p_shoot.add_argument("--secondary-avatar", default=None)
    p_shoot.add_argument("--horizontal", action="store_true")
    p_shoot.add_argument("--fps", type=int, default=30)

    p_cast = sub.add_parser("cast-prime", help="Rapatrie les acteurs/artistes live de .246 vers le Studio 3D")
    p_cast.add_argument("--hub-url", default=os.getenv("LBG_PRIME_HUB_URL", "http://192.168.0.246:8787"))
    p_cast.add_argument("--focus", choices=["auto", "show", "hub"], default="auto")
    p_cast.add_argument("--max-actors", type=int, default=3)
    p_cast.add_argument("--stage", default=None)
    p_cast.add_argument("--mode", choices=["dry_run", "live", "render"], default="dry_run")

    args = parser.parse_args()
    if args.cmd in ("status", "state"):
        res = get_studio_status(url=args.url)
    elif args.cmd == "command":
        try:
            params = json.loads(args.params_json or "{}")
            if not isinstance(params, dict):
                raise ValueError("params-json doit être un objet JSON")
        except Exception as exc:
            res = {"ok": False, "error": f"JSON invalide : {exc}"}
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 1
        res = send_studio_command(args.action, params, url=args.url)
    elif args.cmd == "scene":
        hud_val = None if args.hud is None else (args.hud == "on")
        res = apply_scene_batch(
            stage=args.stage,
            avatar=args.avatar,
            x=args.x,
            z=args.z,
            yaw_deg=args.yaw,
            pose=args.pose,
            expression=args.exp,
            cam_preset=args.cam,
            place_cam_name=args.place_cam,
            hud_visible=hud_val,
            snapshot_path=args.snapshot,
            url=args.url,
        )
    elif args.cmd == "cast-prime":
        eng_dir = str(REPO_ROOT / "tools" / "studio_content_engine")
        if eng_dir not in sys.path:
            sys.path.insert(0, eng_dir)
        import prime_casting_bridge as pcb  # noqa: PLC0415

        res = pcb.run_prime_casting(
            hub_url=args.hub_url,
            focus=args.focus,
            max_actors=args.max_actors,
            stage=args.stage,
            mode=args.mode,
            studio_url=args.url,
        )
    elif args.cmd == "shoot":
        eng_dir = str(REPO_ROOT / "tools" / "studio_content_engine")
        if eng_dir not in sys.path:
            sys.path.insert(0, eng_dir)
        import studio3d_director as director  # noqa: PLC0415

        res = director.shoot_storyboard(
            args.preset,
            mode=args.mode,
            stage=args.stage,
            avatar=args.avatar,
            secondary_avatar=args.secondary_avatar,
            vertical=not args.horizontal,
            fps=args.fps,
            url=args.url,
        )
    else:
        if resolve_studio_url(args.url):
            res = apply_scene_batch(
                stage=args.stage,
                avatar=args.avatar,
                snapshot_path=args.out,
                url=args.url,
            )
        else:
            res = render_headless_snapshot(
                stage=args.stage,
                avatar=args.avatar,
                snapshot_path=args.out,
                mode=args.mode,
                time_sec=args.time,
            )

    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
