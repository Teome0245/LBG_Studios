"""Tests for O4 walking CPG, RL environment, saved policy, and clean stop."""

from __future__ import annotations

import math

import numpy as np

from o4_sim.hal import SimHumanoidHAL
from o4_sim.locomotion import DEFAULT_POLICY_PATH, GaitParams, WalkPolicy
from o4_sim.rl_env import HumanoidWalkEnv


def test_walk_env_reset_and_step() -> None:
    env = HumanoidWalkEnv(profile="full_c", horizon_s=1.0)
    obs = env.reset()
    assert obs.shape == (env.obs_dim,)
    assert np.all(np.isfinite(obs))

    next_obs, reward, terminated, truncated, info = env.step(np.zeros(env.action_dim))
    assert next_obs.shape == (env.obs_dim,)
    assert math.isfinite(reward)
    assert isinstance(terminated, bool)
    assert isinstance(truncated, bool)
    assert "x_m" in info


def test_saved_walk_policy_walks_without_falling() -> None:
    assert DEFAULT_POLICY_PATH.is_file(), f"Policy manquante: {DEFAULT_POLICY_PATH}"
    policy = WalkPolicy.load_npz(DEFAULT_POLICY_PATH)
    assert isinstance(policy.gait, GaitParams)

    hal = SimHumanoidHAL("full_c")
    hal.run_for(0.5)
    hal.start_walk(vx=0.35, policy=policy)
    hal.run_for(6.0)

    state = hal.get_state()
    assert not hal.ever_fallen, f"Chute pendant marche: {state}"
    assert float(state["distance_x_m"]) >= 0.40, f"Distance trop faible: {state}"
    assert int(state["alternating_steps"]) >= 2

    hal.stop_walk(transition_s=0.6)
    hal.run_for(1.0)
    assert not hal.ever_fallen
    assert hal.controller.walking is False

    report = hal.get_torque_report()
    joints = report["joints"]
    assert isinstance(joints, dict)
    assert float(joints["left_knee_pitch"]["peak_nm"]) > 25.0
