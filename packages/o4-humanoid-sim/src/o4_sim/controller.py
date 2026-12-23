"""PD + IMU postural stabilization controller, poses, and gestures for O4 humanoids."""

from __future__ import annotations

import math

import mujoco
import numpy as np

from o4_sim.locomotion import WalkPolicy
from o4_sim.profiles import RobotProfile


POSES: dict[str, dict[str, float]] = {
    "stand": {
        "left_hip_pitch": -0.10,
        "right_hip_pitch": -0.10,
        "left_knee_pitch": 0.20,
        "right_knee_pitch": 0.20,
        "left_ankle_pitch": -0.10,
        "right_ankle_pitch": -0.10,
        "left_shoulder_pitch": 0.08,
        "right_shoulder_pitch": 0.08,
        "left_shoulder_roll": 0.14,
        "right_shoulder_roll": -0.14,
        "left_elbow_pitch": -0.25,
        "right_elbow_pitch": -0.25,
    },
    "ready_arms": {
        "left_hip_pitch": -0.12,
        "right_hip_pitch": -0.12,
        "left_knee_pitch": 0.24,
        "right_knee_pitch": 0.24,
        "left_ankle_pitch": -0.12,
        "right_ankle_pitch": -0.12,
        "left_shoulder_pitch": -0.55,
        "right_shoulder_pitch": -0.55,
        "left_shoulder_roll": 0.22,
        "right_shoulder_roll": -0.22,
        "left_elbow_pitch": -1.15,
        "right_elbow_pitch": -1.15,
    },
    "squat": {
        "left_hip_pitch": -0.52,
        "right_hip_pitch": -0.52,
        "left_knee_pitch": 1.04,
        "right_knee_pitch": 1.04,
        "left_ankle_pitch": -0.52,
        "right_ankle_pitch": -0.52,
        "left_shoulder_pitch": -0.35,
        "right_shoulder_pitch": -0.35,
        "left_shoulder_roll": 0.18,
        "right_shoulder_roll": -0.18,
        "left_elbow_pitch": -0.75,
        "right_elbow_pitch": -0.75,
        "neck_pitch": 0.15,
    },
}

GESTURES: tuple[str, ...] = ("wave_right", "look_around")


def list_poses() -> list[str]:
    return list(POSES.keys())


def list_gestures() -> list[str]:
    return list(GESTURES)


def _smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def quat_to_roll_pitch_yaw(quat: np.ndarray) -> tuple[float, float, float]:
    """Convert MuJoCo (w, x, y, z) quaternion to (roll, pitch, yaw) radians."""
    w, x, y, z = float(quat[0]), float(quat[1]), float(quat[2]), float(quat[3])
    # Roll (X-axis rotation)
    sinr_cosp = 2.0 * (w * x + y * z)
    cosr_cosp = 1.0 - 2.0 * (x * x + y * y)
    roll = math.atan2(sinr_cosp, cosr_cosp)
    # Pitch (Y-axis rotation)
    sinp = 2.0 * (w * y - z * x)
    pitch = math.copysign(math.pi / 2.0, sinp) if abs(sinp) >= 1.0 else math.asin(sinp)
    # Yaw (Z-axis rotation)
    siny_cosp = 2.0 * (w * z + x * y)
    cosy_cosp = 1.0 - 2.0 * (y * y + z * z)
    yaw = math.atan2(siny_cosp, cosy_cosp)
    return roll, pitch, yaw


class HumanoidController:
    """Joint PD controller with smooth transitions, gestures, and IMU balance feedback."""

    def __init__(self, profile: RobotProfile, model: mujoco.MjModel) -> None:
        self.profile = profile
        self.model = model

        self._joint_names = [j.name for j in profile.joints]
        self._qpos_adr = {
            j.name: int(model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, j.name)])
            for j in profile.joints
        }
        self._qvel_adr = {
            j.name: int(model.jnt_dofadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, j.name)])
            for j in profile.joints
        }
        self._act_id = {
            j.name: int(mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, j.name))
            for j in profile.joints
        }
        self._quat_sensor_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SENSOR, "imu_quat")
        self._gyro_sensor_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SENSOR, "imu_gyro")

        # Transition state
        self._start_targets: dict[str, float] = {n: 0.0 for n in self._joint_names}
        self._goal_targets: dict[str, float] = {n: 0.0 for n in self._joint_names}
        self._transition_start_s: float = 0.0
        self._transition_dur_s: float = 0.6

        self.active_pose: str = "stand"
        self.active_gesture: str | None = None
        self._gesture_start_s: float = 0.0
        self._look_target: tuple[float, float] | None = None

        # Walking state (CPG + optional residual policy)
        self.walking: bool = False
        self._walk_start_s: float = 0.0
        self._walk_vx_cmd: float = 0.35
        self._walk_yaw_rate_cmd: float = 0.0
        self._walk_policy: WalkPolicy | None = None
        self._walk_obs: np.ndarray | None = None
        self._walk_extra_action: np.ndarray | None = None
        self._last_targets: dict[str, float] = {n: 0.0 for n in self._joint_names}

        # Balance gains scaled to robot inertia
        if profile.name == "full_c":
            self._bal_ankle_pitch = (0.65, 0.14)
            self._bal_ankle_roll = (0.75, 0.16)
            self._bal_hip_pitch = (0.45, 0.10)
            self._bal_hip_roll = (0.45, 0.10)
        else:
            self._bal_ankle_pitch = (0.55, 0.12)
            self._bal_ankle_roll = (0.65, 0.14)
            self._bal_hip_pitch = (0.35, 0.08)
            self._bal_hip_roll = (0.35, 0.08)

        self.apply_pose_immediate("stand")

    def _filtered_targets(self, pose_dict: dict[str, float]) -> dict[str, float]:
        jmap = self.profile.joint_map
        out = {n: 0.0 for n in self._joint_names}
        for name, value in pose_dict.items():
            if name in jmap:
                lo, hi = jmap[name].range_rad
                out[name] = max(lo, min(hi, float(value)))
        return out

    def apply_pose_immediate(self, pose_name: str) -> None:
        if pose_name not in POSES:
            raise ValueError(f"Pose inconnue '{pose_name}'. Choix valides: {', '.join(list_poses())}")
        targets = self._filtered_targets(POSES[pose_name])
        self._start_targets = dict(targets)
        self._goal_targets = dict(targets)
        self._transition_dur_s = 0.0
        self.active_pose = pose_name
        self.active_gesture = None

    def set_pose(self, pose_name: str, sim_time_s: float, transition_s: float = 0.65) -> None:
        if pose_name not in POSES:
            raise ValueError(f"Pose inconnue '{pose_name}'. Choix valides: {', '.join(list_poses())}")
        current = dict(self._last_targets) if self.walking else self._interpolated_targets(sim_time_s)
        if not self.walking:
            self._apply_gesture_overlay(current, sim_time_s)
        self.walking = False
        self._walk_extra_action = None
        self._start_targets = current
        self._goal_targets = self._filtered_targets(POSES[pose_name])
        self._transition_start_s = sim_time_s
        self._transition_dur_s = max(0.05, float(transition_s))
        self.active_pose = pose_name
        self.active_gesture = None

    def start_walk(
        self,
        vx: float = 0.35,
        yaw_rate: float = 0.0,
        sim_time_s: float = 0.0,
        policy: WalkPolicy | None = None,
    ) -> None:
        if not self.profile.free_base:
            raise ValueError(f"La marche nécessite un profil bipède libre (reçu: '{self.profile.name}').")
        if policy is not None:
            self._walk_policy = policy
        elif self._walk_policy is None:
            self._walk_policy = WalkPolicy()
        self.walking = True
        self.active_gesture = None
        self._walk_start_s = float(sim_time_s)
        self._walk_vx_cmd = float(vx)
        self._walk_yaw_rate_cmd = float(yaw_rate)
        self._walk_extra_action = None

    def stop_walk(self, sim_time_s: float = 0.0, transition_s: float = 0.65) -> None:
        if not self.walking:
            return
        self.set_pose("stand", sim_time_s, transition_s=transition_s)

    def set_walk_obs(self, obs: np.ndarray | None) -> None:
        self._walk_obs = obs

    def set_walk_extra_action(self, action: np.ndarray | None) -> None:
        self._walk_extra_action = action

    def walk_phase_rad(self, sim_time_s: float) -> float:
        if not self.walking or self._walk_policy is None:
            return 0.0
        dt = max(0.0, float(sim_time_s) - self._walk_start_s)
        return 2.0 * math.pi * self._walk_policy.gait.freq_hz * dt

    def set_gesture(self, gesture_name: str, sim_time_s: float) -> None:
        if gesture_name not in GESTURES:
            raise ValueError(f"Geste inconnu '{gesture_name}'. Choix valides: {', '.join(list_gestures())}")
        self.active_gesture = gesture_name
        self._gesture_start_s = sim_time_s

    def look_at(self, yaw: float, pitch: float) -> None:
        self._look_target = (float(yaw), float(pitch))

    def set_joint_targets(self, targets: dict[str, float], sim_time_s: float, transition_s: float = 0.4) -> None:
        current = self._interpolated_targets(sim_time_s)
        self._apply_gesture_overlay(current, sim_time_s)
        goal = dict(self._goal_targets)
        jmap = self.profile.joint_map
        for name, val in targets.items():
            if name in jmap:
                lo, hi = jmap[name].range_rad
                goal[name] = max(lo, min(hi, float(val)))
        self._start_targets = current
        self._goal_targets = goal
        self._transition_start_s = sim_time_s
        self._transition_dur_s = max(0.05, float(transition_s))
        self.active_gesture = None

    def _interpolated_targets(self, sim_time_s: float) -> dict[str, float]:
        if self._transition_dur_s <= 0.0:
            return dict(self._goal_targets)
        alpha = _smoothstep((sim_time_s - self._transition_start_s) / self._transition_dur_s)
        return {
            n: self._start_targets[n] + alpha * (self._goal_targets[n] - self._start_targets[n])
            for n in self._joint_names
        }

    def _apply_gesture_overlay(self, targets: dict[str, float], sim_time_s: float) -> None:
        if not self.active_gesture:
            return
        dt = max(0.0, sim_time_s - self._gesture_start_s)
        ramp = _smoothstep(dt / 0.55)
        if self.active_gesture == "wave_right":
            wave = math.sin(2.0 * math.pi * 1.15 * max(0.0, dt - 0.35))
            overrides = {
                "right_shoulder_pitch": -1.45,
                "right_shoulder_roll": -1.15,
                "right_shoulder_yaw": -0.35,
                "right_elbow_pitch": -1.15 + 0.38 * wave,
                "left_shoulder_roll": 0.24,
                "left_shoulder_pitch": 0.12,
                "neck_yaw": -0.18,
                "neck_pitch": -0.06,
                "waist_yaw": -0.10,
            }
            for name, val in overrides.items():
                if name in targets:
                    targets[name] = targets[name] + ramp * (val - targets[name])
        elif self.active_gesture == "look_around":
            scan = math.sin(2.0 * math.pi * 0.45 * dt)
            nod = math.sin(2.0 * math.pi * 0.90 * dt)
            for name, val in (
                ("neck_yaw", 0.55 * scan),
                ("neck_pitch", 0.14 * nod),
                ("waist_yaw", 0.20 * scan),
            ):
                if name in targets:
                    targets[name] = targets[name] + ramp * (val - targets[name])

    def read_torso_orientation(self, data: mujoco.MjData) -> tuple[float, float, float, float, float]:
        """Return (roll, pitch, yaw, wx, wy) from IMU sensors."""
        qadr = int(self.model.sensor_adr[self._quat_sensor_id])
        gadr = int(self.model.sensor_adr[self._gyro_sensor_id])
        quat = data.sensordata[qadr : qadr + 4]
        gyro = data.sensordata[gadr : gadr + 3]
        roll, pitch, yaw = quat_to_roll_pitch_yaw(quat)
        return roll, pitch, yaw, float(gyro[0]), float(gyro[1])

    def compute_control(self, data: mujoco.MjData) -> dict[str, float]:
        """Compute saturated joint motor torques (N·m) and write them to `data.ctrl`."""
        sim_time_s = float(data.time)
        targets = self._interpolated_targets(sim_time_s)
        if self.walking and self._walk_policy is not None:
            dt_walk = max(0.0, sim_time_s - self._walk_start_s)
            phase = self.walk_phase_rad(sim_time_s)
            ramp = min(1.0, dt_walk / 0.55)
            walk_targets = self._walk_policy.compute_joint_targets(
                phase_rad=phase,
                obs=self._walk_obs,
                vx_cmd=self._walk_vx_cmd,
                yaw_rate_cmd=self._walk_yaw_rate_cmd,
                ramp=ramp,
                extra_action=self._walk_extra_action,
            )
            for name, val in walk_targets.items():
                if name in targets:
                    targets[name] = val
        else:
            self._apply_gesture_overlay(targets, sim_time_s)

        if self._look_target is not None:
            yaw_t, pitch_t = self._look_target
            if "neck_yaw" in targets:
                targets["neck_yaw"] = yaw_t
            if "neck_pitch" in targets:
                targets["neck_pitch"] = pitch_t

        # Save commanded posture (before IMU feedback) for smooth transitions
        self._last_targets = dict(targets)

        # Active IMU postural stabilization for biped profiles
        if self.profile.free_base:
            roll, pitch, _yaw, wx, wy = self.read_torso_orientation(data)
            gain_scale = 0.82 if self.walking else 1.0
            dp_ank = gain_scale * (self._bal_ankle_pitch[0] * pitch + self._bal_ankle_pitch[1] * wy)
            dr_ank = gain_scale * (self._bal_ankle_roll[0] * roll + self._bal_ankle_roll[1] * wx)
            dp_hip = gain_scale * (self._bal_hip_pitch[0] * pitch + self._bal_hip_pitch[1] * wy)
            dr_hip = gain_scale * (self._bal_hip_roll[0] * roll + self._bal_hip_roll[1] * wx)
            for side in ("left", "right"):
                targets[f"{side}_ankle_pitch"] = targets[f"{side}_ankle_pitch"] + dp_ank
                targets[f"{side}_ankle_roll"] = targets[f"{side}_ankle_roll"] + dr_ank
                targets[f"{side}_hip_pitch"] = targets[f"{side}_hip_pitch"] + dp_hip
                targets[f"{side}_hip_roll"] = targets[f"{side}_hip_roll"] + dr_hip

        torques: dict[str, float] = {}
        jmap = self.profile.joint_map
        for name in self._joint_names:
            spec = jmap[name]
            lo, hi = spec.range_rad
            q_des = max(lo, min(hi, targets[name]))
            q = float(data.qpos[self._qpos_adr[name]])
            qd = float(data.qvel[self._qvel_adr[name]])
            tau = spec.actuator.kp * (q_des - q) - spec.actuator.kv * qd
            lim = spec.actuator.max_torque_nm
            tau_sat = max(-lim, min(lim, tau))
            data.ctrl[self._act_id[name]] = tau_sat
            torques[name] = tau_sat
        return torques
