"""RL walking environment wrapping SimHumanoidHAL (no mandatory gymnasium dependency)."""

from __future__ import annotations

import math

import numpy as np

from o4_sim.hal import SimHumanoidHAL
from o4_sim.locomotion import OBS_DIM, RESIDUAL_JOINTS, WalkPolicy


class HumanoidWalkEnv:
    """50 Hz biped walking environment compatible with ARS and PPO loops."""

    def __init__(
        self,
        profile: str = "full_c",
        target_vx: float = 0.35,
        horizon_s: float = 6.0,
        policy: WalkPolicy | None = None,
        control_hz: float = 50.0,
    ) -> None:
        self.profile_name = profile
        self.target_vx = float(target_vx)
        self.horizon_s = float(horizon_s)
        self.control_hz = float(control_hz)

        self.hal = SimHumanoidHAL(profile)
        if not self.hal.profile.free_base:
            raise ValueError(f"HumanoidWalkEnv nécessite un profil bipède libre (reçu: '{profile}').")

        self.policy = policy or WalkPolicy()
        self.substeps = max(1, int(round((1.0 / self.control_hz) / float(self.hal.model.opt.timestep))))
        self.max_steps = max(1, int(round(self.horizon_s * self.control_hz)))
        self.obs_dim = OBS_DIM
        self.action_dim = len(RESIDUAL_JOINTS)

        self._step_count = 0
        self._last_x = 0.0
        self._prev_contact = 0  # 0=none/both, 1=left, 2=right
        self._alternating_steps = 0

    def _build_obs(self) -> np.ndarray:
        data = self.hal.data
        roll, pitch, _yaw, wx, wy = self.hal.controller.read_torso_orientation(data)
        pelvis_z = float(data.qpos[2])
        vx = float(data.qvel[0])
        vy = float(data.qvel[1])
        phase = self.hal.controller.walk_phase_rad(float(data.time))
        lt = (
            float(data.sensordata[int(self.hal.model.sensor_adr[self.hal._left_touch_id])])
            if self.hal._left_touch_id >= 0
            else 0.0
        )
        rt = (
            float(data.sensordata[int(self.hal.model.sensor_adr[self.hal._right_touch_id])])
            if self.hal._right_touch_id >= 0
            else 0.0
        )
        weight_n = max(1.0, float(self.hal.model.body_mass.sum()) * 9.81)
        lt_n = min(2.0, max(0.0, lt / weight_n))
        rt_n = min(2.0, max(0.0, rt / weight_n))

        obs = [
            pelvis_z / max(0.1, self.hal.profile.nominal_pelvis_z),
            roll,
            pitch,
            wx * 0.25,
            wy * 0.25,
            vx,
            vy,
            math.sin(phase),
            math.cos(phase),
            lt_n,
            rt_n,
        ]
        for jname in RESIDUAL_JOINTS:
            adr = self.hal._qpos_adr.get(jname)
            obs.append(float(data.qpos[adr]) if adr is not None else 0.0)
        for jname in RESIDUAL_JOINTS:
            dof = self.hal.controller._qvel_adr.get(jname)
            obs.append(float(data.qvel[dof]) * 0.2 if dof is not None else 0.0)
        return np.asarray(obs, dtype=np.float32)

    def reset(self, policy: WalkPolicy | None = None, settle_s: float = 0.25) -> np.ndarray:
        if policy is not None:
            self.policy = policy
        self.hal.reset()
        self.hal.run_for(settle_s)
        self.hal.profiler.reset()
        self.hal.max_tilt_rad = 0.0
        self.hal.min_pelvis_z = self.hal._get_pelvis_z()
        self.hal.ever_fallen = False
        self.hal.fallen = False
        self.hal.controller.start_walk(
            vx=self.target_vx,
            yaw_rate=0.0,
            sim_time_s=float(self.hal.data.time),
            policy=self.policy,
        )
        self._step_count = 0
        self._last_x = float(self.hal.data.qpos[0])
        self._prev_contact = 0
        self._alternating_steps = 0
        return self._build_obs()

    def step(self, action: np.ndarray | None = None) -> tuple[np.ndarray, float, bool, bool, dict[str, float | int | bool]]:
        self._step_count += 1
        self.hal.controller.set_walk_extra_action(action)
        self.hal.step(self.substeps)

        obs = self._build_obs()
        x = float(self.hal.data.qpos[0])
        y = float(self.hal.data.qpos[1])
        pelvis_z = float(self.hal.data.qpos[2])
        vx = float(self.hal.data.qvel[0])
        roll, pitch, yaw, _wx, _wy = self.hal.controller.read_torso_orientation(self.hal.data)

        # Contact alternation tracking
        lt = float(obs[9])
        rt = float(obs[10])
        step_bonus = 0.0
        cur_contact = 0
        if lt > 0.15 and rt < 0.08:
            cur_contact = 1
        elif rt > 0.15 and lt < 0.08:
            cur_contact = 2
        if cur_contact != 0 and cur_contact != self._prev_contact:
            if self._prev_contact != 0:
                self._alternating_steps += 1
                step_bonus = 0.35
            self._prev_contact = cur_contact

        # Torque effort penalty
        tau_sq = float(np.sum(np.square(self.hal.data.ctrl)))
        tau_max_sq = max(1.0, float(np.sum(np.square(self.hal.model.actuator_ctrlrange[:, 1]))))
        effort_pen = 0.08 * (tau_sq / tau_max_sq)

        # Velocity tracking + forward progress + posture
        dx = x - self._last_x
        self._last_x = x
        vel_err = abs(vx - self.target_vx)
        alive_bonus = 0.25
        forward_r = 2.4 * math.exp(-3.0 * vel_err * vel_err) + 4.0 * dx
        posture_pen = 1.6 * (roll * roll + pitch * pitch) + 0.35 * abs(y) + 0.25 * (yaw * yaw)
        height_pen = 1.2 * max(0.0, 0.80 - pelvis_z / max(0.1, self.hal.profile.nominal_pelvis_z))

        reward = alive_bonus + forward_r + step_bonus - posture_pen - height_pen - effort_pen
        terminated = bool(self.hal.fallen)
        if terminated:
            reward -= 20.0
        truncated = (not terminated) and (self._step_count >= self.max_steps)

        info: dict[str, float | int | bool] = {
            "x_m": round(x, 4),
            "y_m": round(y, 4),
            "vx_mps": round(vx, 4),
            "pelvis_z_m": round(pelvis_z, 4),
            "roll_rad": round(roll, 4),
            "pitch_rad": round(pitch, 4),
            "alternating_steps": self._alternating_steps,
            "fallen": terminated,
        }
        return obs, float(reward), terminated, truncated, info
