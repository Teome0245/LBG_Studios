"""Parametric MJCF XML generator for O4 humanoid profiles."""

from __future__ import annotations

import math
from pathlib import Path
from xml.etree import ElementTree as ET

from o4_sim.profiles import JointSpec, RobotProfile


def _fmt_vec(values: tuple[float, ...] | list[float]) -> str:
    return " ".join(f"{v:.5g}" for v in values)


def _camera_xyaxes(
    pos: tuple[float, float, float],
    target: tuple[float, float, float],
    up: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> str:
    """Compute MuJoCo camera xyaxes so the camera at `pos` looks directly at `target`."""
    fx, fy, fz = target[0] - pos[0], target[1] - pos[1], target[2] - pos[2]
    fn = math.sqrt(fx * fx + fy * fy + fz * fz) or 1.0
    fwd = (fx / fn, fy / fn, fz / fn)
    # MuJoCo camera looks along -Z, so local +Z = -fwd
    rx = fwd[1] * up[2] - fwd[2] * up[1]
    ry = fwd[2] * up[0] - fwd[0] * up[2]
    rz = fwd[0] * up[1] - fwd[1] * up[0]
    rn = math.sqrt(rx * rx + ry * ry + rz * rz) or 1.0
    right = (rx / rn, ry / rn, rz / rn)
    ux = right[1] * fwd[2] - right[2] * fwd[1]
    uy = right[2] * fwd[0] - right[0] * fwd[2]
    uz = right[0] * fwd[1] - right[1] * fwd[0]
    return _fmt_vec((right[0], right[1], right[2], ux, uy, uz))


def _add_joint(parent: ET.Element, spec: JointSpec) -> None:
    ET.SubElement(
        parent,
        "joint",
        {
            "name": spec.name,
            "type": "hinge",
            "axis": _fmt_vec(spec.axis),
            "range": f"{spec.range_rad[0]:.4f} {spec.range_rad[1]:.4f}",
            "damping": f"{spec.actuator.damping:.4f}",
        },
    )


def _add_chain_joint_bodies(
    root_body: ET.Element,
    joint_map: dict[str, JointSpec],
    joint_names: list[str],
) -> ET.Element:
    """Nest intermediate massless carrier bodies for multi-axis joints (e.g. hip yaw -> roll -> pitch)."""
    current = root_body
    for idx, jname in enumerate(joint_names):
        if jname not in joint_map:
            continue
        spec = joint_map[jname]
        if idx < len(joint_names) - 1:
            carrier = ET.SubElement(current, "body", {"name": f"{jname}_carrier", "pos": "0 0 0"})
            _add_joint(carrier, spec)
            ET.SubElement(
                carrier,
                "geom",
                {
                    "type": "sphere",
                    "size": "0.008",
                    "mass": "0.01",
                    "rgba": "0.42 0.47 0.52 0",
                    "contype": "0",
                    "conaffinity": "0",
                },
            )
            current = carrier
        else:
            _add_joint(current, spec)
    return current


def build_mjcf_xml(profile: RobotProfile) -> str:
    """Generate a complete MuJoCo MJCF XML string for the given RobotProfile."""
    jmap = profile.joint_map
    s = profile.limb_radius_scale
    m = profile.masses

    mujoco_el = ET.Element("mujoco", {"model": f"lbg_{profile.name}"})
    ET.SubElement(
        mujoco_el,
        "compiler",
        {"angle": "radian", "coordinate": "local", "inertiafromgeom": "true"},
    )
    ET.SubElement(
        mujoco_el,
        "option",
        {
            "timestep": "0.002",
            "integrator": "implicitfast",
            "gravity": "0 0 -9.81",
            "iterations": "50",
        },
    )

    visual = ET.SubElement(mujoco_el, "visual")
    ET.SubElement(
        visual,
        "headlight",
        {"diffuse": "0.65 0.68 0.72", "ambient": "0.28 0.30 0.34", "specular": "0.25 0.25 0.25"},
    )
    ET.SubElement(visual, "rgba", {"haze": "0.07 0.09 0.12 1"})
    ET.SubElement(visual, "global", {"offwidth": "1280", "offheight": "960"})

    asset = ET.SubElement(mujoco_el, "asset")
    ET.SubElement(
        asset,
        "texture",
        {
            "type": "skybox",
            "builtin": "gradient",
            "rgb1": "0.10 0.13 0.18",
            "rgb2": "0.03 0.04 0.06",
            "width": "512",
            "height": "512",
        },
    )
    ET.SubElement(
        asset,
        "texture",
        {
            "name": "studio_floor_tex",
            "type": "2d",
            "builtin": "checker",
            "rgb1": "0.14 0.17 0.21",
            "rgb2": "0.18 0.22 0.27",
            "width": "512",
            "height": "512",
        },
    )
    ET.SubElement(
        asset,
        "material",
        {
            "name": "mat_floor",
            "texture": "studio_floor_tex",
            "texrepeat": "6 6",
            "reflectance": "0.12",
            "shininess": "0.2",
        },
    )
    ET.SubElement(
        asset,
        "material",
        {"name": "mat_carbon", "rgba": "0.11 0.133 0.169 1", "specular": "0.35", "shininess": "0.4"},
    )
    ET.SubElement(
        asset,
        "material",
        {"name": "mat_titanium", "rgba": "0.42 0.467 0.522 1", "specular": "0.6", "shininess": "0.65"},
    )
    ET.SubElement(
        asset,
        "material",
        {"name": "mat_cyan", "rgba": "0.0 0.851 1.0 1", "emission": "0.45", "specular": "0.8"},
    )
    ET.SubElement(
        asset,
        "material",
        {"name": "mat_sole", "rgba": "0.08 0.09 0.11 1", "specular": "0.1", "shininess": "0.1"},
    )

    default = ET.SubElement(mujoco_el, "default")
    ET.SubElement(
        default,
        "joint",
        {"limited": "true", "armature": f"{profile.armature:.4f}", "damping": "0.5"},
    )
    ET.SubElement(
        default,
        "geom",
        {"condim": "3", "friction": "1.0 0.005 0.0001", "solref": "0.02 1", "solimp": "0.9 0.95 0.001"},
    )

    worldbody = ET.SubElement(mujoco_el, "worldbody")
    # Studio 3-point lighting
    ET.SubElement(
        worldbody,
        "light",
        {"name": "key_light", "pos": "2.4 -1.8 3.2", "dir": "-0.6 0.4 -0.7", "diffuse": "0.95 0.96 1.0"},
    )
    ET.SubElement(
        worldbody,
        "light",
        {"name": "fill_light", "pos": "-2.0 2.2 2.4", "dir": "0.5 -0.6 -0.6", "diffuse": "0.42 0.48 0.58"},
    )
    ET.SubElement(
        worldbody,
        "light",
        {"name": "rim_light", "pos": "-2.2 -1.2 2.6", "dir": "0.7 0.3 -0.6", "diffuse": "0.25 0.55 0.72"},
    )

    ET.SubElement(
        worldbody,
        "geom",
        {
            "name": "floor",
            "type": "plane",
            "size": "6 6 0.05",
            "material": "mat_floor",
            "contype": "1",
            "conaffinity": "1",
            "friction": "1.2 0.01 0.001",
        },
    )
    # Non-colliding studio calibration markers visible from head_cam
    marker_dist = max(1.1, profile.height_m * 1.45)
    marker_h = max(0.18, profile.height_m * 0.45)
    ET.SubElement(
        worldbody,
        "geom",
        {
            "name": "calib_pillar_front",
            "type": "cylinder",
            "pos": f"{marker_dist:.4f} 0.35 {marker_h * 0.5:.4f}",
            "size": f"{max(0.035, 0.06 * s):.4f} {marker_h * 0.5:.4f}",
            "material": "mat_titanium",
            "contype": "0",
            "conaffinity": "0",
        },
    )
    ET.SubElement(
        worldbody,
        "geom",
        {
            "name": "calib_beacon_front",
            "type": "sphere",
            "pos": f"{marker_dist:.4f} 0.35 {marker_h + 0.05 * s:.4f}",
            "size": f"{max(0.03, 0.05 * s):.4f}",
            "material": "mat_cyan",
            "contype": "0",
            "conaffinity": "0",
        },
    )
    ET.SubElement(
        worldbody,
        "geom",
        {
            "name": "calib_block_right",
            "type": "box",
            "pos": f"{marker_dist * 0.92:.4f} -0.45 {marker_h * 0.30:.4f}",
            "size": f"{max(0.05, 0.11 * s):.4f} {max(0.05, 0.11 * s):.4f} {marker_h * 0.30:.4f}",
            "material": "mat_carbon",
            "contype": "0",
            "conaffinity": "0",
        },
    )

    # Studio cameras scaled to robot height
    target_z = profile.height_m * (0.50 if profile.free_base else 0.55)
    target = (0.0, 0.0, target_z)
    dist = max(1.05, profile.height_m * 1.95)
    front_pos = (dist, 0.0, target_z + 0.08 * profile.height_m)
    side_pos = (0.0, -dist, target_z + 0.05 * profile.height_m)
    iso_pos = (dist * 0.78, -dist * 0.76, target_z + 0.40 * profile.height_m)

    ET.SubElement(
        worldbody,
        "camera",
        {"name": "studio_front", "pos": _fmt_vec(front_pos), "xyaxes": _camera_xyaxes(front_pos, target), "fovy": "42"},
    )
    ET.SubElement(
        worldbody,
        "camera",
        {"name": "studio_side", "pos": _fmt_vec(side_pos), "xyaxes": _camera_xyaxes(side_pos, target), "fovy": "42"},
    )
    ET.SubElement(
        worldbody,
        "camera",
        {"name": "studio_iso", "pos": _fmt_vec(iso_pos), "xyaxes": _camera_xyaxes(iso_pos, target), "fovy": "42"},
    )

    # Pelvis / Base
    pelvis_z = profile.nominal_pelvis_z
    pelvis = ET.SubElement(worldbody, "body", {"name": "pelvis", "pos": f"0 0 {pelvis_z:.5f}"})
    if profile.free_base:
        ET.SubElement(pelvis, "freejoint", {"name": "root_free"})
    ET.SubElement(
        pelvis,
        "geom",
        {
            "name": "pelvis_geom",
            "type": "box",
            "size": _fmt_vec(profile.pelvis_half_size),
            "mass": f"{m['pelvis']:.3f}",
            "material": "mat_carbon",
            "contype": "2",
            "conaffinity": "0",
        },
    )
    # Cyan belt accent
    px, py, pz = profile.pelvis_half_size
    ET.SubElement(
        pelvis,
        "geom",
        {
            "name": "pelvis_accent",
            "type": "box",
            "pos": f"0 0 {pz * 0.65:.5f}",
            "size": f"{px * 1.04:.5f} {py * 1.03:.5f} {max(0.004, pz * 0.14):.5f}",
            "mass": "0.01",
            "material": "mat_cyan",
            "contype": "0",
            "conaffinity": "0",
        },
    )

    # Pedestal for fixed torso_a
    if not profile.free_base:
        ET.SubElement(
            worldbody,
            "geom",
            {
                "name": "desk_pedestal",
                "type": "cylinder",
                "pos": "0 0 0.012",
                "size": f"{py * 1.15:.5f} 0.012",
                "material": "mat_titanium",
                "contype": "2",
                "conaffinity": "0",
            },
        )

    # Torso (connected via waist_yaw)
    torso = ET.SubElement(pelvis, "body", {"name": "torso", "pos": f"0 0 {profile.waist_offset_z:.5f}"})
    _add_joint(torso, jmap["waist_yaw"])
    tx, ty, tz = profile.torso_half_size
    ET.SubElement(
        torso,
        "geom",
        {
            "name": "torso_geom",
            "type": "box",
            "pos": f"0 0 {profile.torso_offset_z:.5f}",
            "size": _fmt_vec(profile.torso_half_size),
            "mass": f"{m['torso']:.3f}",
            "material": "mat_carbon",
            "contype": "2",
            "conaffinity": "0",
        },
    )
    # Chest armor + cyan Lia core ring
    ET.SubElement(
        torso,
        "geom",
        {
            "name": "chest_plate",
            "type": "box",
            "pos": f"{tx * 0.85:.5f} 0 {profile.torso_offset_z + tz * 0.20:.5f}",
            "size": f"{tx * 0.28:.5f} {ty * 0.72:.5f} {tz * 0.50:.5f}",
            "mass": "0.05",
            "material": "mat_titanium",
            "contype": "0",
            "conaffinity": "0",
        },
    )
    ET.SubElement(
        torso,
        "geom",
        {
            "name": "chest_core",
            "type": "cylinder",
            "pos": f"{tx * 1.14:.5f} 0 {profile.torso_offset_z + tz * 0.22:.5f}",
            "euler": "0 1.5708 0",
            "size": f"{max(0.015, tz * 0.20):.5f} 0.006",
            "mass": "0.01",
            "material": "mat_cyan",
            "contype": "0",
            "conaffinity": "0",
        },
    )
    ET.SubElement(
        torso,
        "site",
        {"name": "imu_site", "pos": f"0 0 {profile.torso_offset_z:.5f}", "size": "0.01"},
    )

    # Head (neck_yaw -> neck_pitch)
    head_base = ET.SubElement(
        torso,
        "body",
        {"name": "neck_link", "pos": f"0 0 {profile.torso_offset_z + profile.neck_offset_z:.5f}"},
    )
    head_body = _add_chain_joint_bodies(head_base, jmap, ["neck_yaw", "neck_pitch"])
    hr = profile.head_radius
    ET.SubElement(
        head_body,
        "geom",
        {
            "name": "head_shell",
            "type": "ellipsoid",
            "pos": f"0 0 {hr * 0.85:.5f}",
            "size": f"{hr * 1.02:.5f} {hr * 0.86:.5f} {hr * 1.08:.5f}",
            "mass": f"{m['head']:.3f}",
            "material": "mat_carbon",
            "contype": "2",
            "conaffinity": "0",
        },
    )
    # Glowing cyan visor strip on front (+X)
    ET.SubElement(
        head_body,
        "geom",
        {
            "name": "head_visor",
            "type": "box",
            "pos": f"{hr * 0.84:.5f} 0 {hr * 0.90:.5f}",
            "size": f"{hr * 0.26:.5f} {hr * 0.68:.5f} {hr * 0.22:.5f}",
            "mass": "0.01",
            "material": "mat_cyan",
            "contype": "0",
            "conaffinity": "0",
        },
    )
    ET.SubElement(
        head_body,
        "camera",
        {
            "name": "head_cam",
            "pos": f"{hr * 1.15:.5f} 0 {hr * 0.90:.5f}",
            "xyaxes": "0 -1 0 0 0 1",
            "fovy": "58",
        },
    )

    # Arms
    for side in ("left", "right"):
        sign_y = 1.0 if side == "left" else -1.0
        sh_body = ET.SubElement(
            torso,
            "body",
            {
                "name": f"{side}_shoulder_link",
                "pos": f"0 {sign_y * profile.shoulder_offset_y:.5f} {profile.torso_offset_z + profile.shoulder_offset_z:.5f}",
            },
        )
        sh_joints = [f"{side}_shoulder_pitch", f"{side}_shoulder_roll"]
        if f"{side}_shoulder_yaw" in jmap:
            sh_joints.append(f"{side}_shoulder_yaw")
        upper_arm = _add_chain_joint_bodies(sh_body, jmap, sh_joints)
        ET.SubElement(
            upper_arm,
            "geom",
            {
                "name": f"{side}_shoulder_cap",
                "type": "sphere",
                "size": f"{0.044 * s:.5f}",
                "mass": "0.04",
                "material": "mat_titanium",
                "contype": "0",
                "conaffinity": "0",
            },
        )
        ET.SubElement(
            upper_arm,
            "geom",
            {
                "name": f"{side}_upper_arm_geom",
                "type": "capsule",
                "fromto": f"0 0 0 0 0 {-profile.upper_arm_len:.5f}",
                "size": f"{0.036 * s:.5f}",
                "mass": f"{m['upper_arm']:.3f}",
                "material": "mat_carbon",
                "contype": "2",
                "conaffinity": "0",
            },
        )

        forearm = ET.SubElement(
            upper_arm,
            "body",
            {"name": f"{side}_forearm", "pos": f"0 0 {-profile.upper_arm_len:.5f}"},
        )
        _add_joint(forearm, jmap[f"{side}_elbow_pitch"])
        ET.SubElement(
            forearm,
            "geom",
            {
                "name": f"{side}_elbow_cap",
                "type": "sphere",
                "size": f"{0.034 * s:.5f}",
                "mass": "0.02",
                "material": "mat_titanium",
                "contype": "0",
                "conaffinity": "0",
            },
        )
        ET.SubElement(
            forearm,
            "geom",
            {
                "name": f"{side}_forearm_geom",
                "type": "capsule",
                "fromto": f"0 0 0 0 0 {-profile.forearm_len:.5f}",
                "size": f"{0.029 * s:.5f}",
                "mass": f"{m['forearm']:.3f}",
                "material": "mat_carbon",
                "contype": "2",
                "conaffinity": "0",
            },
        )
        ET.SubElement(
            forearm,
            "geom",
            {
                "name": f"{side}_wrist_ring",
                "type": "cylinder",
                "pos": f"0 0 {-profile.forearm_len * 0.85:.5f}",
                "size": f"{0.032 * s:.5f} {0.008 * s:.5f}",
                "mass": "0.01",
                "material": "mat_cyan",
                "contype": "0",
                "conaffinity": "0",
            },
        )
        ET.SubElement(
            forearm,
            "geom",
            {
                "name": f"{side}_hand_geom",
                "type": "sphere",
                "pos": f"0 0 {-profile.forearm_len - profile.hand_radius * 0.45:.5f}",
                "size": f"{profile.hand_radius:.5f}",
                "mass": f"{m['hand']:.3f}",
                "material": "mat_titanium",
                "contype": "2",
                "conaffinity": "0",
            },
        )

    # Legs (biped profiles only)
    has_legs = profile.free_base and profile.thigh_len > 0
    if has_legs:
        fx, fy, fz = profile.foot_half_size
        foot_center_z = -(profile.ankle_to_sole - fz)
        for side in ("left", "right"):
            sign_y = 1.0 if side == "left" else -1.0
            hip_body = ET.SubElement(
                pelvis,
                "body",
                {
                    "name": f"{side}_hip_link",
                    "pos": f"0 {sign_y * profile.hip_offset_y:.5f} {profile.hip_offset_z:.5f}",
                },
            )
            hip_joints = []
            if f"{side}_hip_yaw" in jmap:
                hip_joints.append(f"{side}_hip_yaw")
            hip_joints.extend([f"{side}_hip_roll", f"{side}_hip_pitch"])
            thigh = _add_chain_joint_bodies(hip_body, jmap, hip_joints)
            ET.SubElement(
                thigh,
                "geom",
                {
                    "name": f"{side}_hip_cap",
                    "type": "sphere",
                    "size": f"{0.056 * s:.5f}",
                    "mass": "0.05",
                    "material": "mat_titanium",
                    "contype": "0",
                    "conaffinity": "0",
                },
            )
            ET.SubElement(
                thigh,
                "geom",
                {
                    "name": f"{side}_thigh_geom",
                    "type": "capsule",
                    "fromto": f"0 0 0 0 0 {-profile.thigh_len:.5f}",
                    "size": f"{0.052 * s:.5f}",
                    "mass": f"{m['thigh']:.3f}",
                    "material": "mat_carbon",
                    "contype": "2",
                    "conaffinity": "0",
                },
            )

            shin = ET.SubElement(
                thigh,
                "body",
                {"name": f"{side}_shin", "pos": f"0 0 {-profile.thigh_len:.5f}"},
            )
            _add_joint(shin, jmap[f"{side}_knee_pitch"])
            ET.SubElement(
                shin,
                "geom",
                {
                    "name": f"{side}_knee_cap",
                    "type": "sphere",
                    "size": f"{0.048 * s:.5f}",
                    "mass": "0.04",
                    "material": "mat_titanium",
                    "contype": "0",
                    "conaffinity": "0",
                },
            )
            ET.SubElement(
                shin,
                "geom",
                {
                    "name": f"{side}_shin_geom",
                    "type": "capsule",
                    "fromto": f"0 0 0 0 0 {-profile.shin_len:.5f}",
                    "size": f"{0.042 * s:.5f}",
                    "mass": f"{m['shin']:.3f}",
                    "material": "mat_carbon",
                    "contype": "2",
                    "conaffinity": "0",
                },
            )

            ankle_root = ET.SubElement(
                shin,
                "body",
                {"name": f"{side}_ankle_link", "pos": f"0 0 {-profile.shin_len:.5f}"},
            )
            foot = _add_chain_joint_bodies(ankle_root, jmap, [f"{side}_ankle_pitch", f"{side}_ankle_roll"])
            ET.SubElement(
                foot,
                "geom",
                {
                    "name": f"{side}_foot_geom",
                    "type": "box",
                    "pos": f"{profile.foot_offset_x:.5f} 0 {foot_center_z:.5f}",
                    "size": _fmt_vec(profile.foot_half_size),
                    "mass": f"{m['foot']:.3f}",
                    "material": "mat_sole",
                    "contype": "1",
                    "conaffinity": "1",
                    "friction": "1.2 0.01 0.001",
                },
            )
            ET.SubElement(
                foot,
                "geom",
                {
                    "name": f"{side}_foot_accent",
                    "type": "box",
                    "pos": f"{profile.foot_offset_x:.5f} 0 {foot_center_z + fz * 0.92:.5f}",
                    "size": f"{fx * 0.85:.5f} {fy * 0.85:.5f} {max(0.003, fz * 0.22):.5f}",
                    "mass": "0.01",
                    "material": "mat_titanium",
                    "contype": "0",
                    "conaffinity": "0",
                },
            )
            ET.SubElement(
                foot,
                "site",
                {
                    "name": f"{side}_foot_sensor",
                    "type": "box",
                    "pos": f"{profile.foot_offset_x:.5f} 0 {foot_center_z - fz * 0.5:.5f}",
                    "size": f"{fx * 1.15:.5f} {fy * 1.15:.5f} {max(0.012, fz * 1.2):.5f}",
                },
            )

    # Actuators (direct torque motors in N·m for exact torque profiling)
    actuator_el = ET.SubElement(mujoco_el, "actuator")
    for spec in profile.joints:
        lim = spec.actuator.max_torque_nm
        ET.SubElement(
            actuator_el,
            "motor",
            {
                "name": spec.name,
                "joint": spec.name,
                "gear": "1",
                "ctrllimited": "true",
                "ctrlrange": f"{-lim:.2f} {lim:.2f}",
            },
        )

    # Sensors
    sensor_el = ET.SubElement(mujoco_el, "sensor")
    ET.SubElement(sensor_el, "accelerometer", {"name": "imu_accel", "site": "imu_site"})
    ET.SubElement(sensor_el, "gyro", {"name": "imu_gyro", "site": "imu_site"})
    ET.SubElement(sensor_el, "framequat", {"name": "imu_quat", "objtype": "site", "objname": "imu_site"})
    if has_legs:
        ET.SubElement(sensor_el, "touch", {"name": "left_foot_touch", "site": "left_foot_sensor"})
        ET.SubElement(sensor_el, "touch", {"name": "right_foot_touch", "site": "right_foot_sensor"})

    ET.indent(mujoco_el, space="  ")
    return ET.tostring(mujoco_el, encoding="unicode")


def write_mjcf(profile: RobotProfile, out_path: Path) -> Path:
    """Write MJCF XML for `profile` to `out_path`."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_mjcf_xml(profile), encoding="utf-8")
    return out_path
