"""O4 Humanoid Simulation package (top-down Sim-to-Real with MuJoCo)."""

from o4_sim.controller import HumanoidController, list_gestures, list_poses
from o4_sim.hal import SimHumanoidHAL, TorqueProfiler
from o4_sim.mjcf_builder import build_mjcf_xml, write_mjcf
from o4_sim.profiles import (
    ActuatorSpec,
    JointSpec,
    RobotProfile,
    estimate_bom_comparison,
    get_profile,
    list_profiles,
)

__all__ = [
    "ActuatorSpec",
    "HumanoidController",
    "JointSpec",
    "RobotProfile",
    "SimHumanoidHAL",
    "TorqueProfiler",
    "build_mjcf_xml",
    "estimate_bom_comparison",
    "get_profile",
    "list_gestures",
    "list_poses",
    "list_profiles",
    "write_mjcf",
]
