"""Parametric CAD exporter (URDF, watertight binary STL in mm, BOM CSV) and O4 decision dossier."""

from __future__ import annotations

import argparse
import csv
import json
import math
import struct
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from o4_sim.profiles import RobotProfile, estimate_bom_comparison, get_profile, list_profiles


def _tri_normal(v0: np.ndarray, v1: np.ndarray, v2: np.ndarray) -> np.ndarray:
    n = np.cross(v1 - v0, v2 - v0)
    norm = float(np.linalg.norm(n))
    if norm < 1e-12:
        return np.array([0.0, 0.0, 1.0], dtype=np.float32)
    return (n / norm).astype(np.float32)


def _box_triangles(hx: float, hy: float, hz: float, cx: float = 0.0, cy: float = 0.0, cz: float = 0.0) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Generate 12 outward-wound triangles for an axis-aligned box."""
    p = [
        np.array([cx - hx, cy - hy, cz - hz], dtype=np.float32),
        np.array([cx + hx, cy - hy, cz - hz], dtype=np.float32),
        np.array([cx + hx, cy + hy, cz - hz], dtype=np.float32),
        np.array([cx - hx, cy + hy, cz - hz], dtype=np.float32),
        np.array([cx - hx, cy - hy, cz + hz], dtype=np.float32),
        np.array([cx + hx, cy - hy, cz + hz], dtype=np.float32),
        np.array([cx + hx, cy + hy, cz + hz], dtype=np.float32),
        np.array([cx - hx, cy + hy, cz + hz], dtype=np.float32),
    ]
    faces = (
        (0, 2, 1), (0, 3, 2),  # -Z
        (4, 5, 6), (4, 6, 7),  # +Z
        (0, 1, 5), (0, 5, 4),  # -Y
        (2, 3, 7), (2, 7, 6),  # +Y
        (1, 2, 6), (1, 6, 5),  # +X
        (3, 0, 4), (3, 4, 7),  # -X
    )
    return [(p[a], p[b], p[c]) for a, b, c in faces]


def _cylinder_triangles(radius: float, length: float, segments: int = 24, cz: float = 0.0) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Generate watertight closed cylinder triangles along Z centered at (0, 0, cz)."""
    hz = length * 0.5
    top_c = np.array([0.0, 0.0, cz + hz], dtype=np.float32)
    bot_c = np.array([0.0, 0.0, cz - hz], dtype=np.float32)
    tris: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    for i in range(segments):
        a0 = 2.0 * math.pi * i / segments
        a1 = 2.0 * math.pi * (i + 1) / segments
        b0 = np.array([radius * math.cos(a0), radius * math.sin(a0), cz - hz], dtype=np.float32)
        b1 = np.array([radius * math.cos(a1), radius * math.sin(a1), cz - hz], dtype=np.float32)
        t0 = np.array([radius * math.cos(a0), radius * math.sin(a0), cz + hz], dtype=np.float32)
        t1 = np.array([radius * math.cos(a1), radius * math.sin(a1), cz + hz], dtype=np.float32)
        # Side
        tris.append((b0, b1, t1))
        tris.append((b0, t1, t0))
        # Caps
        tris.append((top_c, t0, t1))
        tris.append((bot_c, b1, b0))
    return tris


def _ellipsoid_triangles(rx: float, ry: float, rz: float, rings: int = 10, segments: int = 20, cz: float = 0.0) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Generate watertight closed ellipsoid triangles centered at (0, 0, cz)."""
    tris: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    north = np.array([0.0, 0.0, cz + rz], dtype=np.float32)
    south = np.array([0.0, 0.0, cz - rz], dtype=np.float32)

    def _pt(phi: float, theta: float) -> np.ndarray:
        return np.array(
            [
                rx * math.sin(phi) * math.cos(theta),
                ry * math.sin(phi) * math.sin(theta),
                cz + rz * math.cos(phi),
            ],
            dtype=np.float32,
        )

    for r in range(rings):
        phi0 = math.pi * r / rings
        phi1 = math.pi * (r + 1) / rings
        for s in range(segments):
            th0 = 2.0 * math.pi * s / segments
            th1 = 2.0 * math.pi * (s + 1) / segments
            if r == 0:
                tris.append((north, _pt(phi1, th0), _pt(phi1, th1)))
            elif r == rings - 1:
                tris.append((south, _pt(phi0, th1), _pt(phi0, th0)))
            else:
                p00 = _pt(phi0, th0)
                p10 = _pt(phi1, th0)
                p11 = _pt(phi1, th1)
                p01 = _pt(phi0, th1)
                tris.append((p00, p10, p11))
                tris.append((p00, p11, p01))
    return tris


def _write_binary_stl(path: Path, triangles_m: list[tuple[np.ndarray, np.ndarray, np.ndarray]], label: str) -> Path:
    """Write a binary STL scaled from meters to millimeters (standard for slicers / CAD)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    header = f"LBG O4 {label} (units: mm)".encode("ascii", errors="ignore")[:80].ljust(80, b" ")
    scale = np.float32(1000.0)
    with path.open("wb") as fh:
        fh.write(header)
        fh.write(struct.pack("<I", len(triangles_m)))
        for v0, v1, v2 in triangles_m:
            a, b, c = v0 * scale, v1 * scale, v2 * scale
            n = _tri_normal(a, b, c)
            fh.write(
                struct.pack(
                    "<12fH",
                    float(n[0]), float(n[1]), float(n[2]),
                    float(a[0]), float(a[1]), float(a[2]),
                    float(b[0]), float(b[1]), float(b[2]),
                    float(c[0]), float(c[1]), float(c[2]),
                    0,
                )
            )
    return path


def export_stl_parts(profile: RobotProfile, out_dir: Path) -> list[Path]:
    """Export structural watertight binary STL parts (mm) for the given profile."""
    meshes_dir = out_dir / "meshes"
    meshes_dir.mkdir(parents=True, exist_ok=True)
    s = profile.limb_radius_scale
    px, py, pz = profile.pelvis_half_size
    tx, ty, tz = profile.torso_half_size
    hr = profile.head_radius

    parts: dict[str, list[tuple[np.ndarray, np.ndarray, np.ndarray]]] = {
        "pelvis_chassis.stl": _box_triangles(px, py, pz),
        "torso_shell.stl": _box_triangles(tx, ty, tz, cz=profile.torso_offset_z),
        "head_visor_shell.stl": _ellipsoid_triangles(hr * 1.02, hr * 0.86, hr * 1.08, cz=hr * 0.85),
        "upper_arm_link.stl": _cylinder_triangles(0.036 * s, profile.upper_arm_len, cz=-profile.upper_arm_len * 0.5),
        "forearm_link.stl": _cylinder_triangles(0.029 * s, profile.forearm_len, cz=-profile.forearm_len * 0.5),
    }

    if profile.free_base and profile.thigh_len > 0:
        fx, fy, fz = profile.foot_half_size
        foot_cz = -(profile.ankle_to_sole - fz)
        parts["thigh_link.stl"] = _cylinder_triangles(0.052 * s, profile.thigh_len, cz=-profile.thigh_len * 0.5)
        parts["shin_link.stl"] = _cylinder_triangles(0.042 * s, profile.shin_len, cz=-profile.shin_len * 0.5)
        parts["foot_plate.stl"] = _box_triangles(fx, fy, fz, cx=profile.foot_offset_x, cz=foot_cz)
    else:
        parts["desk_pedestal.stl"] = _cylinder_triangles(py * 1.15, 0.024, cz=0.012)

    written: list[Path] = []
    for fname, tris in parts.items():
        written.append(_write_binary_stl(meshes_dir / fname, tris, f"{profile.name}/{fname}"))
    return written


def _box_inertia(mass: float, hx: float, hy: float, hz: float) -> tuple[float, float, float]:
    lx, ly, lz = 2.0 * hx, 2.0 * hy, 2.0 * hz
    return (
        max(1e-6, mass * (ly * ly + lz * lz) / 12.0),
        max(1e-6, mass * (lx * lx + lz * lz) / 12.0),
        max(1e-6, mass * (lx * lx + ly * ly) / 12.0),
    )


def _cyl_inertia(mass: float, r: float, length: float) -> tuple[float, float, float]:
    ix = max(1e-6, mass * (3.0 * r * r + length * length) / 12.0)
    iz = max(1e-6, 0.5 * mass * r * r)
    return ix, ix, iz


def _add_urdf_link(
    robot: ET.Element,
    name: str,
    mass: float,
    inertia: tuple[float, float, float],
    mesh_file: str,
    origin_xyz: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rgba: str = "0.14 0.17 0.22 1",
) -> None:
    link = ET.SubElement(robot, "link", {"name": name})
    inertial = ET.SubElement(link, "inertial")
    ET.SubElement(inertial, "origin", {"xyz": f"{origin_xyz[0]:.4f} {origin_xyz[1]:.4f} {origin_xyz[2]:.4f}"})
    ET.SubElement(inertial, "mass", {"value": f"{mass:.4f}"})
    ET.SubElement(
        inertial,
        "inertia",
        {
            "ixx": f"{inertia[0]:.6f}",
            "ixy": "0",
            "ixz": "0",
            "iyy": f"{inertia[1]:.6f}",
            "iyz": "0",
            "izz": f"{inertia[2]:.6f}",
        },
    )
    visual = ET.SubElement(link, "visual")
    geom = ET.SubElement(visual, "geometry")
    ET.SubElement(geom, "mesh", {"filename": f"meshes/{mesh_file}", "scale": "0.001 0.001 0.001"})
    mat = ET.SubElement(visual, "material", {"name": f"mat_{name}"})
    ET.SubElement(mat, "color", {"rgba": rgba})

    collision = ET.SubElement(link, "collision")
    cgeom = ET.SubElement(collision, "geometry")
    ET.SubElement(cgeom, "mesh", {"filename": f"meshes/{mesh_file}", "scale": "0.001 0.001 0.001"})


def _add_dummy_link(robot: ET.Element, name: str) -> None:
    link = ET.SubElement(robot, "link", {"name": name})
    inertial = ET.SubElement(link, "inertial")
    ET.SubElement(inertial, "mass", {"value": "0.01"})
    ET.SubElement(inertial, "inertia", {"ixx": "1e-5", "ixy": "0", "ixz": "0", "iyy": "1e-5", "iyz": "0", "izz": "1e-5"})


def _add_urdf_joint_chain(
    robot: ET.Element,
    parent_link: str,
    joint_names: list[str],
    jmap: dict[str, object],
    origin_xyz: tuple[float, float, float],
    final_child: str,
) -> None:
    cur_parent = parent_link
    cur_xyz = origin_xyz
    present = [jn for jn in joint_names if jn in jmap]
    for idx, jn in enumerate(present):
        spec = jmap[jn]
        child = final_child if idx == len(present) - 1 else f"{jn}_carrier"
        if idx < len(present) - 1:
            _add_dummy_link(robot, child)
        joint = ET.SubElement(robot, "joint", {"name": spec.name, "type": "revolute"})
        ET.SubElement(joint, "parent", {"link": cur_parent})
        ET.SubElement(joint, "child", {"link": child})
        ET.SubElement(joint, "origin", {"xyz": f"{cur_xyz[0]:.4f} {cur_xyz[1]:.4f} {cur_xyz[2]:.4f}"})
        ET.SubElement(joint, "axis", {"xyz": f"{spec.axis[0]:.1f} {spec.axis[1]:.1f} {spec.axis[2]:.1f}"})
        ET.SubElement(
            joint,
            "limit",
            {
                "lower": f"{spec.range_rad[0]:.4f}",
                "upper": f"{spec.range_rad[1]:.4f}",
                "effort": f"{spec.actuator.max_torque_nm:.2f}",
                "velocity": "6.0",
            },
        )
        cur_parent = child
        cur_xyz = (0.0, 0.0, 0.0)


def export_urdf(profile: RobotProfile, out_dir: Path) -> Path:
    """Generate a standard URDF referencing exported STL meshes in mm."""
    out_dir.mkdir(parents=True, exist_ok=True)
    robot = ET.Element("robot", {"name": f"lbg_{profile.name}"})
    m = profile.masses
    s = profile.limb_radius_scale
    jmap = profile.joint_map

    _add_urdf_link(robot, "base_link", m["pelvis"], _box_inertia(m["pelvis"], *profile.pelvis_half_size), "pelvis_chassis.stl")
    _add_urdf_link(
        robot,
        "torso_link",
        m["torso"],
        _box_inertia(m["torso"], *profile.torso_half_size),
        "torso_shell.stl",
        origin_xyz=(0.0, 0.0, profile.torso_offset_z),
    )
    _add_urdf_joint_chain(robot, "base_link", ["waist_yaw"], jmap, (0.0, 0.0, profile.waist_offset_z), "torso_link")

    hr = profile.head_radius
    _add_urdf_link(
        robot,
        "head_link",
        m["head"],
        _box_inertia(m["head"], hr, hr, hr),
        "head_visor_shell.stl",
        origin_xyz=(0.0, 0.0, hr * 0.85),
        rgba="0.0 0.85 1.0 1",
    )
    _add_urdf_joint_chain(
        robot,
        "torso_link",
        ["neck_yaw", "neck_pitch"],
        jmap,
        (0.0, 0.0, profile.torso_offset_z + profile.neck_offset_z),
        "head_link",
    )

    for side in ("left", "right"):
        sign_y = 1.0 if side == "left" else -1.0
        _add_urdf_link(
            robot,
            f"{side}_upper_arm",
            m["upper_arm"],
            _cyl_inertia(m["upper_arm"], 0.036 * s, profile.upper_arm_len),
            "upper_arm_link.stl",
            origin_xyz=(0.0, 0.0, -profile.upper_arm_len * 0.5),
        )
        _add_urdf_joint_chain(
            robot,
            "torso_link",
            [f"{side}_shoulder_pitch", f"{side}_shoulder_roll", f"{side}_shoulder_yaw"],
            jmap,
            (0.0, sign_y * profile.shoulder_offset_y, profile.torso_offset_z + profile.shoulder_offset_z),
            f"{side}_upper_arm",
        )
        _add_urdf_link(
            robot,
            f"{side}_forearm",
            m["forearm"] + m["hand"],
            _cyl_inertia(m["forearm"] + m["hand"], 0.029 * s, profile.forearm_len),
            "forearm_link.stl",
            origin_xyz=(0.0, 0.0, -profile.forearm_len * 0.5),
        )
        _add_urdf_joint_chain(
            robot,
            f"{side}_upper_arm",
            [f"{side}_elbow_pitch"],
            jmap,
            (0.0, 0.0, -profile.upper_arm_len),
            f"{side}_forearm",
        )

    if profile.free_base and profile.thigh_len > 0:
        for side in ("left", "right"):
            sign_y = 1.0 if side == "left" else -1.0
            _add_urdf_link(
                robot,
                f"{side}_thigh",
                m["thigh"],
                _cyl_inertia(m["thigh"], 0.052 * s, profile.thigh_len),
                "thigh_link.stl",
                origin_xyz=(0.0, 0.0, -profile.thigh_len * 0.5),
            )
            _add_urdf_joint_chain(
                robot,
                "base_link",
                [f"{side}_hip_yaw", f"{side}_hip_roll", f"{side}_hip_pitch"],
                jmap,
                (0.0, sign_y * profile.hip_offset_y, profile.hip_offset_z),
                f"{side}_thigh",
            )
            _add_urdf_link(
                robot,
                f"{side}_shin",
                m["shin"],
                _cyl_inertia(m["shin"], 0.042 * s, profile.shin_len),
                "shin_link.stl",
                origin_xyz=(0.0, 0.0, -profile.shin_len * 0.5),
            )
            _add_urdf_joint_chain(
                robot,
                f"{side}_thigh",
                [f"{side}_knee_pitch"],
                jmap,
                (0.0, 0.0, -profile.thigh_len),
                f"{side}_shin",
            )
            fx, fy, fz = profile.foot_half_size
            _add_urdf_link(
                robot,
                f"{side}_foot",
                m["foot"],
                _box_inertia(m["foot"], fx, fy, fz),
                "foot_plate.stl",
                origin_xyz=(profile.foot_offset_x, 0.0, -(profile.ankle_to_sole - fz)),
            )
            _add_urdf_joint_chain(
                robot,
                f"{side}_shin",
                [f"{side}_ankle_pitch", f"{side}_ankle_roll"],
                jmap,
                (0.0, 0.0, -profile.shin_len),
                f"{side}_foot",
            )

    ET.indent(robot, space="  ")
    urdf_path = out_dir / f"{profile.name}.urdf"
    urdf_path.write_text(ET.tostring(robot, encoding="unicode"), encoding="utf-8")
    return urdf_path


def export_bom_csv(profile: RobotProfile, out_dir: Path) -> Path:
    """Export detailed line-by-line BOM CSV for a robot profile."""
    out_dir.mkdir(parents=True, exist_ok=True)
    grouped: dict[tuple[str, str, float, float], int] = {}
    for j in profile.joints:
        key = (j.subsystem, j.actuator.model, j.actuator.max_torque_nm, j.actuator.unit_cost_eur)
        grouped[key] = grouped.get(key, 0) + 1

    csv_path = out_dir / f"bom_{profile.name}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["subsystem", "item", "spec", "qty", "unit_eur", "subtotal_eur", "sourcing_note"])
        total = 0.0
        for (sub, model, torque, unit_eur), qty in sorted(grouped.items()):
            subtotal = qty * unit_eur
            total += subtotal
            writer.writerow([sub, model, f"{torque:.0f} N·m max", qty, f"{unit_eur:.2f}", f"{subtotal:.2f}", "Actionneur articulaire"])
        for sub, cost in profile.overhead_cost_eur.items():
            if cost <= 0:
                continue
            total += cost
            writer.writerow([sub, f"Pack {sub}", f"Profil {profile.name}", 1, f"{cost:.2f}", f"{cost:.2f}", "Structure / capteurs / électronique"])
        writer.writerow(["TOTAL", profile.label, f"{profile.dof} DoF / {profile.height_m:.2f} m", "", "", f"{total:.2f}", "Estimation TTC indicative"])
    return csv_path


def generate_decision_dossier(
    out_dir: Path,
    static_report_path: Path | None = None,
    walk_report_path: Path | None = None,
) -> dict[str, Path]:
    """Export URDF + STL + BOM CSV for all 3 profiles and write dynamic torque/cost decision dossier."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for pname in list_profiles():
        p = get_profile(pname)
        pdir = out_dir / pname
        export_stl_parts(p, pdir)
        export_urdf(p, pdir)
        export_bom_csv(p, pdir)

    static_data = json.loads(static_report_path.read_text(encoding="utf-8")) if static_report_path and static_report_path.is_file() else {}
    walk_data = json.loads(walk_report_path.read_text(encoding="utf-8")) if walk_report_path and walk_report_path.is_file() else {}

    static_joints = static_data.get("joints", {}) if isinstance(static_data, dict) else {}
    walk_joints = walk_data.get("joints", {}) if isinstance(walk_data, dict) else {}

    full_c = get_profile("full_c")
    joint_rows: list[dict[str, object]] = []
    oversized: list[str] = []
    critical: list[str] = []

    for j in full_c.joints:
        pk_static = float(static_joints.get(j.name, {}).get("peak_nm", 0.0))
        pk_walk = float(walk_joints.get(j.name, {}).get("peak_nm", 0.0))
        lim = j.actuator.max_torque_nm
        ref_peak = max(pk_static, pk_walk)
        sf_dyn = round(lim / ref_peak, 2) if ref_peak > 0.05 else 99.9
        joint_rows.append(
            {
                "joint": j.name,
                "subsystem": j.subsystem,
                "actuator": j.actuator.model,
                "limit_nm": lim,
                "peak_static_nm": round(pk_static, 2),
                "peak_walk_nm": round(pk_walk, 2),
                "safety_factor": sf_dyn,
            }
        )
        if ref_peak > 0 and sf_dyn >= 4.0:
            oversized.append(j.name)
        elif ref_peak > 0 and sf_dyn < 1.8:
            critical.append(j.name)

    peaks_for_bom = {r["joint"]: max(float(r["peak_static_nm"]), float(r["peak_walk_nm"])) for r in joint_rows}
    bom_comp = estimate_bom_comparison(peaks_for_bom)

    dossier_json = {
        "walk_metrics": {
            "distance_x_m": walk_data.get("distance_x_m", 0.0),
            "avg_speed_mps": walk_data.get("avg_speed_mps", 0.0),
            "ever_fallen": walk_data.get("ever_fallen", False),
            "max_tilt_rad": walk_data.get("max_tilt_rad", 0.0),
        },
        "joint_safety": joint_rows,
        "oversized_joints_sf_ge_4": oversized,
        "critical_joints_sf_lt_1_8": critical,
        "bom_comparison": bom_comp,
    }
    json_path = out_dir / "decision_dossier.json"
    json_path.write_text(json.dumps(dossier_json, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        "# O4 — Dossier d'Arbitrage Budget & CAO (`full_c` vs `mini_b` vs `torso_a`)",
        "",
        "## 1. Synthèse Sim-to-Real (Statique Lot 1 vs Marche Dynamique Lot 2)",
        "",
        f"- **Distance marche `full_c`** : `{walk_data.get('distance_x_m', 0.0)} m` · **Vitesse moy.** : `{walk_data.get('avg_speed_mps', 0.0)} m/s` · **Chute** : `{'OUI' if walk_data.get('ever_fallen') else 'NON'}`",
        f"- **Joints sur-dimensionnés (`SF ≥ 4,0×`)** : `{len(oversized)}` / `{len(joint_rows)}`",
        f"- **Joints critiques (`SF < 1,8×`)** : `{len(critical)}` ({', '.join(critical) if critical else 'aucun'})",
        "",
        "| Articulation | Actionneur | Limite | Crête Statique | Crête Marche | SF Dynamique |",
        "| :--- | :--- | ---: | ---: | ---: | ---: |",
    ]
    for r in joint_rows:
        md_lines.append(
            f"| `{r['joint']}` | {r['actuator']} | {r['limit_nm']:.0f} N·m | "
            f"{r['peak_static_nm']:.2f} N·m | {r['peak_walk_nm']:.2f} N·m | **{r['safety_factor']:.2f}×** |"
        )

    profiles = bom_comp["profiles"]
    assert isinstance(profiles, dict)
    md_lines.extend(
        [
            "",
            "## 2. Comparatif des 3 paliers budgétaires",
            "",
            "| Profil | DoF | Taille | Masse | Total est. | Économie vs `full_c` | Exports CAO |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | :--- |",
        ]
    )
    for pname in ("full_c", "mini_b", "torso_a"):
        p = profiles[pname]
        md_lines.append(
            f"| `{pname}` ({p['label']}) | {p['dof']} | {p['height_m']:.2f} m | {p['target_mass_kg']:.1f} kg | "
            f"**{p['total_cost_eur']:.0f} €** | -{p['savings_vs_full_eur']:.0f} € (-{p['savings_vs_full_pct']:.1f}%) | "
            f"`cad/{pname}/` (URDF + STL + CSV) |"
        )

    md_lines.extend(
        [
            "",
            "## 3. Trois options concrètes pour trancher",
            "",
            "1. **Option A — Incarnation immédiate (`torso_a`, ~427 €)** : couper les jambes et démarrer sur le buste 11 DoF posé sur le bureau. Zéro risque de chute, branché direct sur Lia/Gladys, **−94,6 %** du budget.",
            "2. **Option B — Compagnon bipède atelier (`mini_b`, ~1 157 €)** : descendre en échelle 0,58 m / 3,8 kg (19 DoF STS3215/mini-QDD, pièces imprimées 3D PETG/PA-CF), **−85,3 %** tout en gardant la locomotion.",
            "3. **Option C — Humanoïde complet allégé (`full_c`, base ~7 860 € → ~5 500–6 500 €)** : garder le châssis 1,35 m mais rétrograder d'un cran les actionneurs sur-dimensionnés (`SF ≥ 4×`, ex. bras/hanche yaw/cheville roll) avant commande.",
            "",
        ]
    )
    md_path = out_dir / "decision_dossier.md"
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    return {"decision_json": json_path, "decision_md": md_path}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="O4 parametric CAD / URDF / STL / BOM exporter")
    parser.add_argument("--all-profiles", action="store_true", help="Exporte full_c, mini_b et torso_a")
    parser.add_argument("--profile", default="full_c", choices=list_profiles())
    parser.add_argument("--static-report", default=None)
    parser.add_argument("--walk-report", default=None)
    parser.add_argument("--out", default="packages/o4-humanoid-sim/artifacts/cad")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    if args.all_profiles:
        res = generate_decision_dossier(
            out_dir,
            Path(args.static_report) if args.static_report else None,
            Path(args.walk_report) if args.walk_report else None,
        )
        print(f"[o4_cad] Export complet 3 profils + dossier : {res['decision_md']}")
    else:
        p = get_profile(args.profile)
        pdir = out_dir / p.name
        stls = export_stl_parts(p, pdir)
        urdf = export_urdf(p, pdir)
        bom = export_bom_csv(p, pdir)
        print(f"[o4_cad] {p.name}: {len(stls)} STL + {urdf.name} + {bom.name} -> {pdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
