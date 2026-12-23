"""CLI showcase runner generating MuJoCo contact sheet and torque/BOM report."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from o4_sim.hal import SimHumanoidHAL
from o4_sim.mjcf_builder import write_mjcf
from o4_sim.profiles import list_profiles
from o4_sim.renderer import compose_showcase_sheet, render_camera_image, render_tracking_camera_image


def _build_markdown_report(report: dict[str, object], title_suffix: str = "") -> str:
    extra_lines: list[str] = []
    if title_suffix:
        extra_lines = [
            f"- **Distance parcourue (X)** : `{report.get('distance_x_m', 0.0)} m`",
            f"- **Vitesse moyenne** : `{report.get('avg_speed_mps', 0.0)} m/s`",
            f"- **Appuis alternés** : `{report.get('alternating_steps', 0)}`",
        ]
    lines: list[str] = [
        f"# O4 Rapport Couples & BOM — {report['label']} (`{report['profile']}`){title_suffix}",
        "",
        f"- **Masse simulée totale** : `{report['total_mass_kg']} kg`",
        f"- **Durée scénario** : `{report['sim_time_s']} s`",
        f"- **Chute détectée** : `{'OUI' if report['ever_fallen'] else 'NON'}`",
        *extra_lines,
        f"- **Hauteur bassin min / nominale** : `{report['min_pelvis_z_m']} m` / `{report['nominal_pelvis_z_m']} m`",
        f"- **Inclinaison max (roll/pitch)** : `{report['max_tilt_rad']} rad`",
        f"- **Utilisation couple max** : `{report['max_utilization_pct']} %`",
        "",
        "## Couples mesurés par articulation (N·m)",
        "",
        "| Articulation | Sous-système | Actionneur | Crête (N·m) | RMS (N·m) | Limite (N·m) | Util. (%) | Fact. sécu (SF) | Sat. steps |",
        "| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    joints = report["joints"]
    assert isinstance(joints, dict)
    for name, info in joints.items():
        peak = float(info["peak_nm"])
        lim = float(info["limit_nm"])
        sf = f"{lim / peak:.2f}×" if peak > 0.05 else "∞"
        lines.append(
            f"| `{name}` | {info['subsystem']} | {info['actuator']} | "
            f"{peak:.2f} | {info['rms_nm']:.2f} | {lim:.1f} | "
            f"{info['utilization_pct']:.1f}% | {sf} | {info['saturated_steps']} |"
        )

    bom = report["bom_comparison"]
    assert isinstance(bom, dict)
    profiles = bom["profiles"]
    assert isinstance(profiles, dict)
    lines.extend(
        [
            "",
            "## Comparatif coûts (où trancher avant achat)",
            "",
            "| Profil | DoF | Taille | Masse | Base | Total est. (€) | Économie vs `full_c` |",
            "| :--- | ---: | ---: | ---: | :--- | ---: | ---: |",
        ]
    )
    for pname in ("full_c", "mini_b", "torso_a"):
        p = profiles[pname]
        base = "Bipède libre" if p["free_base"] else "Socle fixe"
        lines.append(
            f"| `{pname}` ({p['label']}) | {p['dof']} | {p['height_m']:.2f} m | {p['target_mass_kg']:.1f} kg | "
            f"{base} | **{p['total_cost_eur']:.0f} €** | -{p['savings_vs_full_eur']:.0f} € (-{p['savings_vs_full_pct']:.1f}%) |"
        )

    lines.extend(["", "## Recommandations", ""])
    for rec in bom["recommendations"]:
        lines.append(f"- {rec}")
    lines.append("")
    return "\n".join(lines)


def run_showcase(profile_name: str, out_dir: Path, skip_render: bool = False) -> dict[str, object]:
    out_dir.mkdir(parents=True, exist_ok=True)
    hal = SimHumanoidHAL(profile_name)
    write_mjcf(hal.profile, out_dir / f"{profile_name}.xml")

    frames = []

    # 1. Stand (2.0 s)
    hal.run_for(2.0)
    if not skip_render:
        frames.append((f"Stand (t={hal.data.time:.1f}s)", render_camera_image(hal.model, hal.data, "studio_iso")))

    # 2. Wave right (2.5 s)
    hal.set_gesture("wave_right")
    hal.run_for(1.4)
    if not skip_render:
        frames.append((f"Wave Right (t={hal.data.time:.1f}s)", render_camera_image(hal.model, hal.data, "studio_front")))
    hal.run_for(1.1)

    # 3. Squat (2.0 s)
    hal.set_pose("squat", transition_s=0.7)
    hal.run_for(1.5)
    if not skip_render:
        frames.append((f"Squat (t={hal.data.time:.1f}s)", render_camera_image(hal.model, hal.data, "studio_side")))
    hal.run_for(0.5)

    # 4. Return to stand (1.5 s) + head_cam POV
    hal.set_pose("stand", transition_s=0.7)
    hal.run_for(1.5)
    if not skip_render:
        frames.append((f"Head Cam POV (t={hal.data.time:.1f}s)", render_camera_image(hal.model, hal.data, "head_cam")))
        compose_showcase_sheet(frames, out_dir / "showcase_sheet.png")

    report = hal.get_torque_report()
    (out_dir / "torque_bom_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "torque_bom_report.md").write_text(_build_markdown_report(report), encoding="utf-8")
    return report


def run_walk_demo(profile_name: str, out_dir: Path, skip_render: bool = False, target_vx: float = 0.35) -> dict[str, object]:
    out_dir.mkdir(parents=True, exist_ok=True)
    hal = SimHumanoidHAL(profile_name)
    if not hal.profile.free_base:
        raise ValueError(f"Le scénario 'walk' nécessite un profil bipède libre (reçu: '{profile_name}').")
    write_mjcf(hal.profile, out_dir / f"{profile_name}.xml")

    frames = []
    # 1. Stand settle (1.0 s)
    hal.run_for(1.0)
    if not skip_render:
        x_now = float(hal.data.qpos[0])
        frames.append(
            (
                f"t={hal.data.time:.1f}s stand x={x_now:.2f}m",
                render_tracking_camera_image(hal.model, hal.data, distance=2.7, azimuth=90.0, elevation=-10.0),
            )
        )

    # 2. Walk 6.0 s
    hal.start_walk(vx=target_vx)
    for seg_i in range(3):
        hal.run_for(2.0)
        if not skip_render:
            x_now = float(hal.data.qpos[0])
            az = 135.0 if seg_i == 2 else 90.0
            el = -14.0 if seg_i == 2 else -10.0
            frames.append(
                (
                    f"t={hal.data.time:.1f}s walk x={x_now:.2f}m",
                    render_tracking_camera_image(hal.model, hal.data, distance=2.7, azimuth=az, elevation=el),
                )
            )

    # 3. Stop cleanly (1.5 s)
    hal.stop_walk(transition_s=0.65)
    hal.run_for(1.5)

    if not skip_render:
        compose_showcase_sheet(frames, out_dir / "walk_sheet.png")

    report = hal.get_torque_report()
    report["scenario"] = "walk"
    report["policy_metadata"] = hal.walk_policy.metadata
    (out_dir / "walk_torque_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "walk_torque_report.md").write_text(
        _build_markdown_report(report, title_suffix=" — Marche Dynamique"),
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="O4 Humanoid MuJoCo showcase & walk runner")
    parser.add_argument("--profile", default="full_c", choices=list_profiles(), help="Profil humanoïde à simuler")
    parser.add_argument("--scenario", default="showcase", choices=("showcase", "walk", "all"), help="Scénario à exécuter")
    parser.add_argument(
        "--out",
        default="packages/o4-humanoid-sim/artifacts",
        help="Dossier de sortie des rendus et rapports",
    )
    parser.add_argument("--no-render", action="store_true", help="Désactive le rendu EGL/OSMesa")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    reports: list[dict[str, object]] = []
    try:
        if args.scenario in ("showcase", "all"):
            r = run_showcase(args.profile, out_dir, skip_render=args.no_render)
            reports.append(r)
            print(
                f"[o4_sim:showcase] Profil={r['profile']} masse={r['total_mass_kg']}kg "
                f"ever_fallen={r['ever_fallen']} min_z={r['min_pelvis_z_m']}m "
                f"max_tilt={r['max_tilt_rad']}rad max_util={r['max_utilization_pct']}%"
            )
        if args.scenario in ("walk", "all"):
            rw = run_walk_demo(args.profile, out_dir, skip_render=args.no_render)
            reports.append(rw)
            print(
                f"[o4_sim:walk] Profil={rw['profile']} dist_x={rw['distance_x_m']}m "
                f"avg_vx={rw['avg_speed_mps']}m/s alt_steps={rw['alternating_steps']} "
                f"ever_fallen={rw['ever_fallen']} max_tilt={rw['max_tilt_rad']}rad "
                f"max_util={rw['max_utilization_pct']}%"
            )
    except Exception as exc:
        print(f"[o4_sim] ERREUR: {exc}", file=sys.stderr)
        return 1

    print(f"[o4_sim] Sorties écrites dans {out_dir}")
    any_fallen = any(bool(r["ever_fallen"]) for r in reports)
    return 0 if not any_fallen else 2


if __name__ == "__main__":
    raise SystemExit(main())
