"""Stability and torque profiling tests for O4 simulated humanoids."""

from __future__ import annotations

import math

from o4_sim.hal import SimHumanoidHAL


def test_full_c_showcase_stability() -> None:
    hal = SimHumanoidHAL("full_c")

    hal.run_for(2.5)
    assert not hal.ever_fallen, f"Chute pendant stand: {hal.get_state()}"

    hal.set_gesture("wave_right")
    hal.run_for(2.0)
    assert not hal.ever_fallen, f"Chute pendant wave_right: {hal.get_state()}"

    hal.set_pose("squat", transition_s=0.7)
    hal.run_for(2.0)
    assert not hal.ever_fallen, f"Chute pendant squat: {hal.get_state()}"

    hal.set_pose("stand", transition_s=0.7)
    hal.run_for(1.5)
    assert not hal.ever_fallen, f"Chute au retour stand: {hal.get_state()}"

    state = hal.get_state()
    assert state["min_pelvis_z_m"] >= 0.55 * state["nominal_pelvis_z_m"]
    assert state["max_tilt_rad"] < 0.35

    report = hal.get_torque_report()
    joints = report["joints"]
    assert isinstance(joints, dict)
    for leg_joint in ("left_hip_pitch", "right_hip_pitch", "left_knee_pitch", "right_knee_pitch"):
        info = joints[leg_joint]
        assert math.isfinite(float(info["peak_nm"]))
        assert float(info["peak_nm"]) > 0.5


def test_mini_b_stand_stability() -> None:
    hal = SimHumanoidHAL("mini_b")
    hal.run_for(2.0)
    state = hal.get_state()
    assert not hal.ever_fallen, f"mini_b tombé: {state}"
    assert state["min_pelvis_z_m"] >= 0.55 * state["nominal_pelvis_z_m"]
    assert state["max_tilt_rad"] < 0.35


def test_torso_a_wave_motion() -> None:
    hal = SimHumanoidHAL("torso_a")
    init_state = hal.get_state()
    init_sh = init_state["joints"]["right_shoulder_pitch"]

    hal.set_gesture("wave_right")
    hal.run_for(2.0)
    end_state = hal.get_state()
    end_sh = end_state["joints"]["right_shoulder_pitch"]

    assert not end_state["fallen"]
    assert abs(end_sh - init_sh) > 0.5
