"""Tests for O4 parametric profiles and MJCF XML generation."""

from __future__ import annotations

import mujoco
import pytest

from o4_sim.mjcf_builder import build_mjcf_xml
from o4_sim.profiles import estimate_bom_comparison, get_profile, list_profiles


def test_list_and_dof_counts() -> None:
    assert list_profiles() == ["full_c", "mini_b", "torso_a"]
    assert get_profile("full_c").dof == 23
    assert get_profile("mini_b").dof == 19
    assert get_profile("torso_a").dof == 11


@pytest.mark.parametrize("name", ["full_c", "mini_b", "torso_a"])
def test_mjcf_loads_and_matches_specs(name: str) -> None:
    profile = get_profile(name)
    xml = build_mjcf_xml(profile)
    model = mujoco.MjModel.from_xml_string(xml)

    assert model.nu == profile.dof
    total_mass = float(model.body_mass.sum())
    assert total_mass == pytest.approx(profile.target_mass_kg, rel=0.18)

    for cam in ("studio_front", "studio_side", "studio_iso", "head_cam"):
        assert mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_CAMERA, cam) >= 0

    for sensor in ("imu_accel", "imu_gyro", "imu_quat"):
        assert mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SENSOR, sensor) >= 0

    if profile.free_base:
        assert mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SENSOR, "left_foot_touch") >= 0
        assert mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SENSOR, "right_foot_touch") >= 0

    for idx, joint in enumerate(profile.joints):
        lim = joint.actuator.max_torque_nm
        assert float(model.actuator_ctrlrange[idx, 0]) == pytest.approx(-lim)
        assert float(model.actuator_ctrlrange[idx, 1]) == pytest.approx(lim)


def test_bom_comparison_ordering() -> None:
    comp = estimate_bom_comparison({"left_hip_pitch": 30.0, "right_shoulder_pitch": 4.0})
    profiles = comp["profiles"]
    assert isinstance(profiles, dict)
    assert profiles["full_c"]["total_cost_eur"] > profiles["mini_b"]["total_cost_eur"] > profiles["torso_a"]["total_cost_eur"]
    assert profiles["full_c"]["savings_vs_full_eur"] == 0.0
    assert profiles["torso_a"]["savings_vs_full_pct"] > 70.0
