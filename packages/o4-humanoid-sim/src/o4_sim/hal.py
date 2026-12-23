"""Hardware Abstraction Layer (HAL) and torque profiler for O4 simulated humanoids."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import mujoco

from o4_sim.controller import HumanoidController
from o4_sim.locomotion import WalkPolicy
from o4_sim.mjcf_builder import build_mjcf_xml
from o4_sim.profiles import RobotProfile, estimate_bom_comparison, get_profile


@dataclass
class _JointTorqueStats:
    peak_nm: float = 0.0
    sum_sq_nm: float = 0.0
    samples: int = 0
    saturated_steps: int = 0


class TorqueProfiler:
    """Tracks per-joint peak and RMS torques (N·m) across a simulation run."""

    def __init__(self, profile: RobotProfile) -> None:
        self.profile = profile
        self._stats: dict[str, _JointTorqueStats] = {j.name: _JointTorqueStats() for j in profile.joints}

    def reset(self) -> None:
        self._stats = {j.name: _JointTorqueStats() for j in self.profile.joints}

    def record(self, torques_nm: dict[str, float]) -> None:
        jmap = self.profile.joint_map
        for name, tau in torques_nm.items():
            stat = self._stats.get(name)
            if stat is None:
                continue
            abs_tau = abs(float(tau))
            if abs_tau > stat.peak_nm:
                stat.peak_nm = abs_tau
            stat.sum_sq_nm += abs_tau * abs_tau
            stat.samples += 1
            lim = jmap[name].actuator.max_torque_nm
            if abs_tau >= lim * 0.995:
                stat.saturated_steps += 1

    def peak_map(self) -> dict[str, float]:
        return {name: round(st.peak_nm, 3) for name, st in self._stats.items()}

    def summary(self) -> dict[str, dict[str, float | int | str]]:
        out: dict[str, dict[str, float | int | str]] = {}
        for joint in self.profile.joints:
            st = self._stats[joint.name]
            rms = math.sqrt(st.sum_sq_nm / st.samples) if st.samples > 0 else 0.0
            lim = joint.actuator.max_torque_nm
            util = (st.peak_nm / lim) * 100.0 if lim > 0 else 0.0
            out[joint.name] = {
                "subsystem": joint.subsystem,
                "actuator": joint.actuator.model,
                "peak_nm": round(st.peak_nm, 3),
                "rms_nm": round(rms, 3),
                "limit_nm": lim,
                "utilization_pct": round(util, 1),
                "saturated_steps": st.saturated_steps,
                "samples": st.samples,
            }
        return out


class SimHumanoidHAL:
    """Simulated HAL matching the future physical robot control interface."""

    def __init__(self, profile: RobotProfile | str = "full_c") -> None:
        self.profile: RobotProfile = get_profile(profile) if isinstance(profile, str) else profile
        self.xml: str = build_mjcf_xml(self.profile)
        self.model: mujoco.MjModel = mujoco.MjModel.from_xml_string(self.xml)
        self.data: mujoco.MjData = mujoco.MjData(self.model)
        self.controller = HumanoidController(self.profile, self.model)
        self.profiler = TorqueProfiler(self.profile)

        self._qpos_adr = {
            j.name: int(self.model.jnt_qposadr[mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, j.name)])
            for j in self.profile.joints
        }
        self._left_touch_id = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SENSOR, "left_foot_touch")
        self._right_touch_id = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SENSOR, "right_foot_touch")

        self.fallen: bool = False
        self.ever_fallen: bool = False
        self.min_pelvis_z: float = self.profile.nominal_pelvis_z
        self.max_tilt_rad: float = 0.0
        self.walk_policy: WalkPolicy = self._load_default_walk_policy()
        self._walk_prev_contact: int = 0
        self.alternating_steps: int = 0
        self.reset()

    def _load_default_walk_policy(self) -> WalkPolicy:
        policies_dir = Path(__file__).resolve().parents[2] / "policies"
        candidate = policies_dir / f"{self.profile.name}_walk_policy.npz"
        if candidate.is_file():
            try:
                return WalkPolicy.load_npz(candidate)
            except Exception:
                return WalkPolicy()
        return WalkPolicy()

    def reset(self) -> None:
        mujoco.mj_resetData(self.model, self.data)
        self.controller.apply_pose_immediate("stand")
        self.controller.walking = False
        self.controller.set_walk_extra_action(None)
        for name, q_val in self.controller._goal_targets.items():
            self.data.qpos[self._qpos_adr[name]] = q_val
        mujoco.mj_forward(self.model, self.data)
        self.profiler.reset()
        self.fallen = False
        self.ever_fallen = False
        self.min_pelvis_z = self._get_pelvis_z()
        self.max_tilt_rad = 0.0
        self._walk_prev_contact = 0
        self.alternating_steps = 0

    def _get_pelvis_z(self) -> float:
        if self.profile.free_base:
            return float(self.data.qpos[2])
        return self.profile.fixed_base_z

    def _update_stability_metrics(self) -> None:
        pelvis_z = self._get_pelvis_z()
        if pelvis_z < self.min_pelvis_z:
            self.min_pelvis_z = pelvis_z
        roll, pitch, _yaw, _wx, _wy = self.controller.read_torso_orientation(self.data)
        tilt = max(abs(roll), abs(pitch))
        if tilt > self.max_tilt_rad:
            self.max_tilt_rad = tilt
        if self.profile.free_base:
            if (
                pelvis_z < 0.55 * self.profile.nominal_pelvis_z
                or abs(pitch) > 0.65
                or abs(roll) > 0.65
            ):
                self.fallen = True
                self.ever_fallen = True
            # Track alternating single-foot contacts during walking
            if self.controller.walking and self._left_touch_id >= 0 and self._right_touch_id >= 0:
                weight_n = max(1.0, float(self.model.body_mass.sum()) * 9.81)
                lt = float(self.data.sensordata[int(self.model.sensor_adr[self._left_touch_id])]) / weight_n
                rt = float(self.data.sensordata[int(self.model.sensor_adr[self._right_touch_id])]) / weight_n
                cur = 0
                if lt > 0.15 and rt < 0.08:
                    cur = 1
                elif rt > 0.15 and lt < 0.08:
                    cur = 2
                if cur != 0 and cur != self._walk_prev_contact:
                    if self._walk_prev_contact != 0:
                        self.alternating_steps += 1
                    self._walk_prev_contact = cur
        else:
            self.fallen = False

    def start_walk(self, vx: float = 0.35, yaw_rate: float = 0.0, policy: WalkPolicy | None = None) -> None:
        self.controller.start_walk(
            vx=vx,
            yaw_rate=yaw_rate,
            sim_time_s=float(self.data.time),
            policy=policy or self.walk_policy,
        )

    def stop_walk(self, transition_s: float = 0.65) -> None:
        self.controller.stop_walk(sim_time_s=float(self.data.time), transition_s=transition_s)

    def step(self, n_steps: int = 1) -> None:
        for _ in range(max(1, int(n_steps))):
            torques = self.controller.compute_control(self.data)
            mujoco.mj_step(self.model, self.data)
            self.profiler.record(torques)
            self._update_stability_metrics()

    def run_for(self, seconds: float) -> int:
        n_steps = max(1, int(round(float(seconds) / float(self.model.opt.timestep))))
        self.step(n_steps)
        return n_steps

    def set_pose(self, name: str, transition_s: float = 0.65) -> None:
        self.controller.set_pose(name, float(self.data.time), transition_s=transition_s)

    def set_gesture(self, name: str) -> None:
        self.controller.set_gesture(name, float(self.data.time))

    def look_at(self, yaw: float, pitch: float) -> None:
        self.controller.look_at(yaw, pitch)

    def set_joint_targets(self, targets: dict[str, float], transition_s: float = 0.4) -> None:
        self.controller.set_joint_targets(targets, float(self.data.time), transition_s=transition_s)

    def get_state(self) -> dict[str, object]:
        roll, pitch, yaw, wx, wy = self.controller.read_torso_orientation(self.data)
        left_touch = float(self.data.sensordata[int(self.model.sensor_adr[self._left_touch_id])]) if self._left_touch_id >= 0 else 0.0
        right_touch = float(self.data.sensordata[int(self.model.sensor_adr[self._right_touch_id])]) if self._right_touch_id >= 0 else 0.0
        joints_pos = {name: round(float(self.data.qpos[adr]), 4) for name, adr in self._qpos_adr.items()}
        pelvis_xy = (
            [round(float(self.data.qpos[0]), 4), round(float(self.data.qpos[1]), 4)]
            if self.profile.free_base
            else [0.0, 0.0]
        )
        vx_mps = round(float(self.data.qvel[0]), 4) if self.profile.free_base else 0.0
        return {
            "profile": self.profile.name,
            "dof": self.profile.dof,
            "sim_time_s": round(float(self.data.time), 4),
            "active_pose": self.controller.active_pose,
            "active_gesture": self.controller.active_gesture,
            "walking": self.controller.walking,
            "pelvis_xy_m": pelvis_xy,
            "distance_x_m": pelvis_xy[0],
            "vx_mps": vx_mps,
            "alternating_steps": self.alternating_steps,
            "pelvis_z_m": round(self._get_pelvis_z(), 4),
            "nominal_pelvis_z_m": round(self.profile.nominal_pelvis_z, 4),
            "min_pelvis_z_m": round(self.min_pelvis_z, 4),
            "roll_rad": round(roll, 4),
            "pitch_rad": round(pitch, 4),
            "yaw_rad": round(yaw, 4),
            "gyro_xy": [round(wx, 4), round(wy, 4)],
            "max_tilt_rad": round(self.max_tilt_rad, 4),
            "foot_touch_n": {"left": round(left_touch, 2), "right": round(right_touch, 2)},
            "fallen": self.fallen,
            "ever_fallen": self.ever_fallen,
            "total_mass_kg": round(float(self.model.body_mass.sum()), 3),
            "joints": joints_pos,
        }

    def get_torque_report(self) -> dict[str, object]:
        joint_stats = self.profiler.summary()
        peaks = self.profiler.peak_map()
        max_util = max((float(v["utilization_pct"]) for v in joint_stats.values()), default=0.0)
        dist_x = round(float(self.data.qpos[0]), 4) if self.profile.free_base else 0.0
        sim_t = max(0.001, float(self.data.time))
        return {
            "profile": self.profile.name,
            "label": self.profile.label,
            "sim_time_s": round(float(self.data.time), 4),
            "total_mass_kg": round(float(self.model.body_mass.sum()), 3),
            "fallen": self.fallen,
            "ever_fallen": self.ever_fallen,
            "walking": self.controller.walking,
            "distance_x_m": dist_x,
            "avg_speed_mps": round(dist_x / sim_t, 4),
            "alternating_steps": self.alternating_steps,
            "min_pelvis_z_m": round(self.min_pelvis_z, 4),
            "nominal_pelvis_z_m": round(self.profile.nominal_pelvis_z, 4),
            "max_tilt_rad": round(self.max_tilt_rad, 4),
            "max_utilization_pct": round(max_util, 1),
            "joints": joint_stats,
            "bom_comparison": estimate_bom_comparison(peaks),
        }
