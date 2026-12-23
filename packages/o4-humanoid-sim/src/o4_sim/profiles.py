"""Parametric humanoid robot profiles and BOM cost estimation for O4 Sim-to-Real."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ActuatorSpec:
    """Physical and cost specification of a joint actuator."""

    model: str
    max_torque_nm: float
    unit_cost_eur: float
    kp: float
    kv: float
    damping: float


@dataclass(frozen=True)
class JointSpec:
    """Single revolute joint definition mapped to a subsystem and actuator."""

    name: str
    subsystem: str  # legs | torso | arms | head
    axis: tuple[float, float, float]
    range_rad: tuple[float, float]
    actuator: ActuatorSpec


@dataclass(frozen=True)
class RobotProfile:
    """Parametric robot morphology, joints, masses, and subsystem BOM overhead."""

    name: str
    label: str
    description: str
    free_base: bool
    height_m: float
    target_mass_kg: float
    joints: tuple[JointSpec, ...]
    # Geometry (meters)
    pelvis_half_size: tuple[float, float, float]
    torso_half_size: tuple[float, float, float]
    torso_offset_z: float
    waist_offset_z: float
    hip_offset_y: float
    hip_offset_z: float
    thigh_len: float
    shin_len: float
    ankle_to_sole: float
    foot_half_size: tuple[float, float, float]
    foot_offset_x: float
    shoulder_offset_y: float
    shoulder_offset_z: float
    upper_arm_len: float
    forearm_len: float
    hand_radius: float
    neck_offset_z: float
    head_radius: float
    limb_radius_scale: float
    # Simulation stability defaults
    armature: float
    fixed_base_z: float
    # Masses (kg) per segment
    masses: dict[str, float] = field(default_factory=dict)
    # Non-actuator subsystem costs (EUR)
    overhead_cost_eur: dict[str, float] = field(default_factory=dict)

    @property
    def dof(self) -> int:
        return len(self.joints)

    @property
    def joint_map(self) -> dict[str, JointSpec]:
        return {j.name: j for j in self.joints}

    @property
    def nominal_pelvis_z(self) -> float:
        if not self.free_base:
            return self.fixed_base_z
        return self.thigh_len + self.shin_len + self.ankle_to_sole + abs(self.hip_offset_z) + 0.002

    def subsystem_cost_eur(self) -> dict[str, float]:
        costs: dict[str, float] = {
            "legs": 0.0,
            "torso": 0.0,
            "arms": 0.0,
            "head": 0.0,
            "electronics_frame": 0.0,
        }
        for joint in self.joints:
            costs[joint.subsystem] = costs.get(joint.subsystem, 0.0) + joint.actuator.unit_cost_eur
        for sub, val in self.overhead_cost_eur.items():
            costs[sub] = costs.get(sub, 0.0) + val
        return {k: round(v, 2) for k, v in costs.items()}

    def total_cost_eur(self) -> float:
        return round(sum(self.subsystem_cost_eur().values()), 2)


def _build_full_c() -> RobotProfile:
    # QDD brushless actuator classes (Unitree/CubeMars AK-style price envelope)
    qdd_120 = ActuatorSpec("AK80-64 / QDD-120", 120.0, 390.0, kp=420.0, kv=24.0, damping=1.4)
    qdd_90 = ActuatorSpec("AK80-9 / QDD-90", 90.0, 310.0, kp=340.0, kv=20.0, damping=1.2)
    qdd_80 = ActuatorSpec("AK70-10 / QDD-80", 80.0, 270.0, kp=240.0, kv=14.0, damping=1.0)
    qdd_60 = ActuatorSpec("AK60-6 / QDD-60", 60.0, 220.0, kp=220.0, kv=14.0, damping=1.0)
    qdd_45 = ActuatorSpec("QDD-45 Ankle", 45.0, 180.0, kp=260.0, kv=16.0, damping=1.1)
    qdd_35 = ActuatorSpec("QDD-35 Ankle", 35.0, 160.0, kp=200.0, kv=12.0, damping=0.9)
    qdd_36 = ActuatorSpec("AK10-9 / QDD-36", 36.0, 165.0, kp=95.0, kv=7.0, damping=0.5)
    qdd_24 = ActuatorSpec("QDD-24 Arm", 24.0, 130.0, kp=65.0, kv=5.0, damping=0.4)
    neck_srv = ActuatorSpec("STS3215 / Micro-QDD-8", 8.0, 65.0, kp=24.0, kv=2.0, damping=0.2)

    joints: list[JointSpec] = []
    for side in ("left", "right"):
        hip_roll_range = (-0.45, 0.55) if side == "left" else (-0.55, 0.45)
        joints.extend(
            [
                JointSpec(f"{side}_hip_yaw", "legs", (0.0, 0.0, 1.0), (-0.70, 0.70), qdd_80),
                JointSpec(f"{side}_hip_roll", "legs", (1.0, 0.0, 0.0), hip_roll_range, qdd_90),
                JointSpec(f"{side}_hip_pitch", "legs", (0.0, 1.0, 0.0), (-1.45, 0.75), qdd_120),
                JointSpec(f"{side}_knee_pitch", "legs", (0.0, 1.0, 0.0), (0.0, 2.20), qdd_120),
                JointSpec(f"{side}_ankle_pitch", "legs", (0.0, 1.0, 0.0), (-0.85, 0.85), qdd_45),
                JointSpec(f"{side}_ankle_roll", "legs", (1.0, 0.0, 0.0), (-0.45, 0.45), qdd_35),
            ]
        )

    joints.append(JointSpec("waist_yaw", "torso", (0.0, 0.0, 1.0), (-1.20, 1.20), qdd_60))
    joints.append(JointSpec("neck_yaw", "head", (0.0, 0.0, 1.0), (-1.20, 1.20), neck_srv))
    joints.append(JointSpec("neck_pitch", "head", (0.0, 1.0, 0.0), (-0.55, 0.65), neck_srv))

    for side in ("left", "right"):
        sh_roll_range = (-0.30, 2.30) if side == "left" else (-2.30, 0.30)
        joints.extend(
            [
                JointSpec(f"{side}_shoulder_pitch", "arms", (0.0, 1.0, 0.0), (-2.60, 1.20), qdd_36),
                JointSpec(f"{side}_shoulder_roll", "arms", (1.0, 0.0, 0.0), sh_roll_range, qdd_36),
                JointSpec(f"{side}_shoulder_yaw", "arms", (0.0, 0.0, 1.0), (-1.50, 1.50), qdd_24),
                JointSpec(f"{side}_elbow_pitch", "arms", (0.0, 1.0, 0.0), (-2.10, 0.10), qdd_24),
            ]
        )

    return RobotProfile(
        name="full_c",
        label="LBG-H1 (Full C)",
        description="Humanoïde bipède complet ~1,35 m / ~34 kg, 23 DoF QDD brushless (base Sim-to-Real maximale).",
        free_base=True,
        height_m=1.35,
        target_mass_kg=34.0,
        joints=tuple(joints),
        pelvis_half_size=(0.085, 0.125, 0.065),
        torso_half_size=(0.095, 0.155, 0.175),
        torso_offset_z=0.195,
        waist_offset_z=0.075,
        hip_offset_y=0.105,
        hip_offset_z=-0.035,
        thigh_len=0.33,
        shin_len=0.32,
        ankle_to_sole=0.045,
        foot_half_size=(0.125, 0.060, 0.020),
        foot_offset_x=0.040,
        shoulder_offset_y=0.205,
        shoulder_offset_z=0.125,
        upper_arm_len=0.25,
        forearm_len=0.23,
        hand_radius=0.034,
        neck_offset_z=0.205,
        head_radius=0.088,
        limb_radius_scale=1.0,
        armature=0.02,
        fixed_base_z=0.0,
        masses={
            "pelvis": 4.2,
            "torso": 10.6,
            "head": 1.6,
            "thigh": 3.4,
            "shin": 2.2,
            "foot": 0.9,
            "upper_arm": 1.25,
            "forearm": 0.90,
            "hand": 0.15,
        },
        overhead_cost_eur={
            "legs": 340.0,  # CNC aluminum/carbon leg links & bearings
            "torso": 280.0,  # Core frame & IMU mounting
            "arms": 220.0,  # Arm linkages & end-effector shells
            "head": 240.0,  # Depth camera, mic array, OLED visor, speaker
            "electronics_frame": 1850.0,  # Jetson Orin NX, 48V LiFePO4/Li-ion pack, BMS, CAN harness, E-stop
        },
    )


def _build_mini_b() -> RobotProfile:
    # Compact biped (Feetech STS3215 / mini-QDD envelope), hip_yaw & shoulder_yaw removed
    hip_p = ActuatorSpec("Mini-QDD-8", 8.0, 48.0, kp=42.0, kv=2.8, damping=0.18)
    hip_r = ActuatorSpec("Mini-QDD-6", 6.0, 42.0, kp=34.0, kv=2.2, damping=0.15)
    ank_p = ActuatorSpec("STS3215-5", 5.0, 24.0, kp=28.0, kv=2.0, damping=0.15)
    ank_r = ActuatorSpec("STS3215-4", 4.0, 22.0, kp=22.0, kv=1.6, damping=0.12)
    body_s = ActuatorSpec("STS3215-4", 4.0, 22.0, kp=18.0, kv=1.4, damping=0.10)
    arm_s = ActuatorSpec("STS3215-3", 3.0, 19.0, kp=10.0, kv=0.9, damping=0.06)

    joints: list[JointSpec] = []
    for side in ("left", "right"):
        hip_roll_range = (-0.45, 0.55) if side == "left" else (-0.55, 0.45)
        joints.extend(
            [
                JointSpec(f"{side}_hip_roll", "legs", (1.0, 0.0, 0.0), hip_roll_range, hip_r),
                JointSpec(f"{side}_hip_pitch", "legs", (0.0, 1.0, 0.0), (-1.45, 0.75), hip_p),
                JointSpec(f"{side}_knee_pitch", "legs", (0.0, 1.0, 0.0), (0.0, 2.20), hip_p),
                JointSpec(f"{side}_ankle_pitch", "legs", (0.0, 1.0, 0.0), (-0.85, 0.85), ank_p),
                JointSpec(f"{side}_ankle_roll", "legs", (1.0, 0.0, 0.0), (-0.45, 0.45), ank_r),
            ]
        )

    joints.append(JointSpec("waist_yaw", "torso", (0.0, 0.0, 1.0), (-1.20, 1.20), body_s))
    joints.append(JointSpec("neck_yaw", "head", (0.0, 0.0, 1.0), (-1.20, 1.20), arm_s))
    joints.append(JointSpec("neck_pitch", "head", (0.0, 1.0, 0.0), (-0.55, 0.65), arm_s))

    for side in ("left", "right"):
        sh_roll_range = (-0.30, 2.30) if side == "left" else (-2.30, 0.30)
        joints.extend(
            [
                JointSpec(f"{side}_shoulder_pitch", "arms", (0.0, 1.0, 0.0), (-2.60, 1.20), arm_s),
                JointSpec(f"{side}_shoulder_roll", "arms", (1.0, 0.0, 0.0), sh_roll_range, arm_s),
                JointSpec(f"{side}_elbow_pitch", "arms", (0.0, 1.0, 0.0), (-2.10, 0.10), arm_s),
            ]
        )

    return RobotProfile(
        name="mini_b",
        label="Mini-B (Tranché #1)",
        description="Mini-humanoïde bipède ~0,58 m / ~3,8 kg, 19 DoF (sans hip_yaw/shoulder_yaw), budget réduit.",
        free_base=True,
        height_m=0.58,
        target_mass_kg=3.8,
        joints=tuple(joints),
        pelvis_half_size=(0.042, 0.062, 0.032),
        torso_half_size=(0.048, 0.075, 0.080),
        torso_offset_z=0.092,
        waist_offset_z=0.038,
        hip_offset_y=0.052,
        hip_offset_z=-0.018,
        thigh_len=0.140,
        shin_len=0.135,
        ankle_to_sole=0.025,
        foot_half_size=(0.068, 0.036, 0.012),
        foot_offset_x=0.022,
        shoulder_offset_y=0.102,
        shoulder_offset_z=0.056,
        upper_arm_len=0.115,
        forearm_len=0.105,
        hand_radius=0.019,
        neck_offset_z=0.098,
        head_radius=0.052,
        limb_radius_scale=0.52,
        armature=0.004,
        fixed_base_z=0.0,
        masses={
            "pelvis": 0.45,
            "torso": 1.25,
            "head": 0.30,
            "thigh": 0.32,
            "shin": 0.22,
            "foot": 0.14,
            "upper_arm": 0.12,
            "forearm": 0.08,
            "hand": 0.02,
        },
        overhead_cost_eur={
            "legs": 85.0,  # 3D printed PETG/PA-CF + bearings
            "torso": 70.0,
            "arms": 55.0,
            "head": 95.0,  # Pi cam / OLED / micro I2S / speaker
            "electronics_frame": 310.0,  # ESP32-S3 + Raspberry Pi Zero/CM4 or Orange Pi, LiPo 3S, UBEC 5V/7.4V
        },
    )


def _build_torso_a() -> RobotProfile:
    # Fixed desk bust + 2 arms (no legs, zero fall risk)
    waist_s = ActuatorSpec("STS3215-3", 3.0, 22.0, kp=14.0, kv=1.2, damping=0.10)
    arm_s = ActuatorSpec("STS3215-3", 3.0, 19.0, kp=9.0, kv=0.8, damping=0.06)

    joints: list[JointSpec] = [
        JointSpec("waist_yaw", "torso", (0.0, 0.0, 1.0), (-1.40, 1.40), waist_s),
        JointSpec("neck_yaw", "head", (0.0, 0.0, 1.0), (-1.30, 1.30), arm_s),
        JointSpec("neck_pitch", "head", (0.0, 1.0, 0.0), (-0.55, 0.65), arm_s),
    ]
    for side in ("left", "right"):
        sh_roll_range = (-0.30, 2.30) if side == "left" else (-2.30, 0.30)
        joints.extend(
            [
                JointSpec(f"{side}_shoulder_pitch", "arms", (0.0, 1.0, 0.0), (-2.60, 1.20), arm_s),
                JointSpec(f"{side}_shoulder_roll", "arms", (1.0, 0.0, 0.0), sh_roll_range, arm_s),
                JointSpec(f"{side}_shoulder_yaw", "arms", (0.0, 0.0, 1.0), (-1.50, 1.50), arm_s),
                JointSpec(f"{side}_elbow_pitch", "arms", (0.0, 1.0, 0.0), (-2.10, 0.10), arm_s),
            ]
        )

    return RobotProfile(
        name="torso_a",
        label="Torso-A (Tranché #2)",
        description="Buste humanoïde de bureau sur socle fixe ~0,48 m / ~2,2 kg, 11 DoF STS3215 (0 risque de chute).",
        free_base=False,
        height_m=0.48,
        target_mass_kg=2.2,
        joints=tuple(joints),
        pelvis_half_size=(0.085, 0.085, 0.025),
        torso_half_size=(0.055, 0.085, 0.095),
        torso_offset_z=0.115,
        waist_offset_z=0.040,
        hip_offset_y=0.0,
        hip_offset_z=0.0,
        thigh_len=0.0,
        shin_len=0.0,
        ankle_to_sole=0.0,
        foot_half_size=(0.0, 0.0, 0.0),
        foot_offset_x=0.0,
        shoulder_offset_y=0.115,
        shoulder_offset_z=0.068,
        upper_arm_len=0.125,
        forearm_len=0.115,
        hand_radius=0.020,
        neck_offset_z=0.118,
        head_radius=0.056,
        limb_radius_scale=0.56,
        armature=0.003,
        fixed_base_z=0.025,
        masses={
            "pelvis": 0.65,
            "torso": 0.78,
            "head": 0.25,
            "thigh": 0.0,
            "shin": 0.0,
            "foot": 0.0,
            "upper_arm": 0.13,
            "forearm": 0.09,
            "hand": 0.04,
        },
        overhead_cost_eur={
            "legs": 0.0,
            "torso": 45.0,  # Weighted desk pedestal + printed bust
            "arms": 40.0,
            "head": 65.0,  # Screen/LED visor + INMP441 + MAX98357A
            "electronics_frame": 65.0,  # ESP32-S3 N16R8 + PCA9685/serial bus + 5V/7.4V PSU
        },
    )


_PROFILES: dict[str, RobotProfile] = {
    "full_c": _build_full_c(),
    "mini_b": _build_mini_b(),
    "torso_a": _build_torso_a(),
}


def list_profiles() -> list[str]:
    """Return available robot profile names ordered from most ambitious to leanest."""
    return ["full_c", "mini_b", "torso_a"]


def get_profile(name: str = "full_c") -> RobotProfile:
    """Lookup a robot profile by name."""
    if name not in _PROFILES:
        valid = ", ".join(list_profiles())
        raise ValueError(f"Profil inconnu '{name}'. Choix valides: {valid}")
    return _PROFILES[name]


def estimate_bom_comparison(measured_peaks_nm: dict[str, float] | None = None) -> dict[str, object]:
    """Build subsystem cost comparison from full_c down to mini_b and torso_a."""
    full_c = get_profile("full_c")
    full_costs = full_c.subsystem_cost_eur()
    full_total = full_c.total_cost_eur()

    profiles_summary: dict[str, dict[str, object]] = {}
    for name in list_profiles():
        p = get_profile(name)
        sub_costs = p.subsystem_cost_eur()
        total = p.total_cost_eur()
        savings_vs_full = round(full_total - total, 2)
        savings_pct = round((savings_vs_full / full_total) * 100.0, 1) if full_total > 0 else 0.0
        sub_savings = {
            sub: round(full_costs.get(sub, 0.0) - sub_costs.get(sub, 0.0), 2)
            for sub in ("legs", "torso", "arms", "head", "electronics_frame")
        }
        profiles_summary[name] = {
            "label": p.label,
            "dof": p.dof,
            "height_m": p.height_m,
            "target_mass_kg": p.target_mass_kg,
            "free_base": p.free_base,
            "subsystem_cost_eur": sub_costs,
            "total_cost_eur": total,
            "savings_vs_full_eur": savings_vs_full,
            "savings_vs_full_pct": savings_pct,
            "subsystem_savings_vs_full_eur": sub_savings,
        }

    recommendations: list[str] = []
    if measured_peaks_nm:
        oversized = []
        for joint in full_c.joints:
            peak = measured_peaks_nm.get(joint.name, 0.0)
            ratio = peak / joint.actuator.max_torque_nm if joint.actuator.max_torque_nm > 0 else 0.0
            if ratio < 0.30:
                oversized.append((joint.name, round(peak, 2), joint.actuator.max_torque_nm))
        if oversized:
            top_names = ", ".join(f"{n} ({pk}/{lim} N·m)" for n, pk, lim in oversized[:6])
            recommendations.append(
                f"Marge couple importante (<30% en statique/squat) sur {len(oversized)} joints : {top_names}. "
                "En pratique, garder ≥2,5× de marge pour la marche dynamique."
            )
    recommendations.append(
        "Couper les jambes (full_c → torso_a) économise l'essentiel du budget QDD, du risque de chute et de la batterie 48V."
    )

    return {
        "baseline": "full_c",
        "profiles": profiles_summary,
        "recommendations": recommendations,
    }
