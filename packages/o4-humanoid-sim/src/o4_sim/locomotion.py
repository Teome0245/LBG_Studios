"""Pure-NumPy biped CPG + residual walk policy for O4 simulated humanoids."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

DEFAULT_POLICY_PATH = Path(__file__).resolve().parents[2] / "policies" / "full_c_walk_policy.npz"

# Order of residual action joints (symmetrical legs for full_c / mini_b)
RESIDUAL_JOINTS: tuple[str, ...] = (
    "left_hip_roll",
    "left_hip_pitch",
    "left_knee_pitch",
    "left_ankle_pitch",
    "left_ankle_roll",
    "right_hip_roll",
    "right_hip_pitch",
    "right_knee_pitch",
    "right_ankle_pitch",
    "right_ankle_roll",
)

# Observation dimension produced by HumanoidWalkEnv (11 base + 2 * len(RESIDUAL_JOINTS))
OBS_DIM = 11 + 2 * len(RESIDUAL_JOINTS)

_GAIT_BOUNDS: tuple[tuple[str, float, float], ...] = (
    ("freq_hz", 0.55, 1.45),
    ("hip_stride_rad", 0.08, 0.42),
    ("knee_lift_rad", 0.12, 0.65),
    ("sway_roll_rad", 0.01, 0.14),
    ("hip_roll_comp_rad", 0.0, 0.12),
    ("ankle_push_rad", 0.0, 0.22),
    ("torso_pitch_bias_rad", -0.05, 0.12),
    ("arm_swing_rad", 0.05, 0.50),
    ("stance_knee_rad", 0.18, 0.60),
    ("phase_lead_rad", -0.35, 0.35),
)


@dataclass
class GaitParams:
    """Bounded parameters for a 2-phase biped walking CPG."""

    freq_hz: float = 0.85
    hip_stride_rad: float = 0.22
    knee_lift_rad: float = 0.38
    sway_roll_rad: float = 0.065
    hip_roll_comp_rad: float = 0.02
    ankle_push_rad: float = 0.08
    torso_pitch_bias_rad: float = 0.03
    arm_swing_rad: float = 0.24
    stance_knee_rad: float = 0.32
    phase_lead_rad: float = 0.0

    def clamp(self) -> "GaitParams":
        data = asdict(self)
        for name, lo, hi in _GAIT_BOUNDS:
            data[name] = float(max(lo, min(hi, data[name])))
        return GaitParams(**data)

    def to_vector(self) -> np.ndarray:
        return np.array([getattr(self, name) for name, _lo, _hi in _GAIT_BOUNDS], dtype=np.float64)

    @classmethod
    def from_vector(cls, vec: np.ndarray) -> "GaitParams":
        data: dict[str, float] = {}
        for idx, (name, lo, hi) in enumerate(_GAIT_BOUNDS):
            raw = float(vec[idx]) if idx < len(vec) else getattr(cls(), name)
            data[name] = max(lo, min(hi, raw))
        return cls(**data)

    @staticmethod
    def bounds() -> tuple[np.ndarray, np.ndarray]:
        lo = np.array([b[1] for b in _GAIT_BOUNDS], dtype=np.float64)
        hi = np.array([b[2] for b in _GAIT_BOUNDS], dtype=np.float64)
        return lo, hi


def _smoothstep(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


class WalkPolicy:
    """CPG gait generator plus bounded linear residual policy (pure NumPy inference)."""

    def __init__(
        self,
        gait: GaitParams | None = None,
        residual_w: np.ndarray | None = None,
        residual_b: np.ndarray | None = None,
        residual_scale: float = 0.12,
        metadata: dict[str, float | bool | str] | None = None,
    ) -> None:
        self.gait = (gait or GaitParams()).clamp()
        self.n_actions = len(RESIDUAL_JOINTS)
        self.obs_dim = OBS_DIM
        self.residual_scale = float(max(0.0, min(0.25, residual_scale)))
        if residual_w is not None:
            self.residual_w = np.asarray(residual_w, dtype=np.float64).reshape(self.n_actions, self.obs_dim)
        else:
            self.residual_w = np.zeros((self.n_actions, self.obs_dim), dtype=np.float64)
        if residual_b is not None:
            self.residual_b = np.asarray(residual_b, dtype=np.float64).reshape(self.n_actions)
        else:
            self.residual_b = np.zeros(self.n_actions, dtype=np.float64)
        self.metadata: dict[str, float | bool | str] = dict(metadata or {})

    def compute_residual(self, obs: np.ndarray | None) -> np.ndarray:
        if obs is None or self.residual_scale <= 0.0:
            return np.zeros(self.n_actions, dtype=np.float64)
        arr = np.asarray(obs, dtype=np.float64).reshape(-1)
        if arr.size != self.obs_dim:
            return np.zeros(self.n_actions, dtype=np.float64)
        raw = self.residual_w @ np.clip(arr, -5.0, 5.0) + self.residual_b
        return np.tanh(raw) * self.residual_scale

    def compute_joint_targets(
        self,
        phase_rad: float,
        obs: np.ndarray | None = None,
        vx_cmd: float = 0.35,
        yaw_rate_cmd: float = 0.0,
        ramp: float = 1.0,
        extra_action: np.ndarray | None = None,
    ) -> dict[str, float]:
        """Compute absolute joint angle targets for a walking cycle phase."""
        g = self.gait
        r = _smoothstep(ramp)
        speed_scale = max(-1.0, min(1.5, float(vx_cmd) / 0.35))

        # Swing phase: sin(phi) > 0 => left leg swings, right leg is stance.
        # Pelvis shifts toward stance foot: +hip_roll tilts leg left / shifts pelvis right.
        s_sway = math.sin(phase_rad + g.phase_lead_rad)
        swing_l = max(0.0, math.sin(phase_rad))
        swing_r = max(0.0, -math.sin(phase_rad))

        # Forward-back sweep: -cos(phi) goes from -1 (rear lift-off) to +1 (front touch-down).
        sweep_l = -math.cos(phase_rad) * speed_scale
        sweep_r = math.cos(phase_rad) * speed_scale

        # Stance push-off peaks in second half of stance
        push_l = max(0.0, -math.sin(phase_rad)) * max(0.0, math.cos(phase_rad)) * max(0.0, speed_scale)
        push_r = max(0.0, math.sin(phase_rad)) * max(0.0, -math.cos(phase_rad)) * max(0.0, speed_scale)

        base_hip = -0.5 * g.stance_knee_rad - g.torso_pitch_bias_rad
        base_knee = g.stance_knee_rad

        # Smooth hip pitch trajectory
        hip_l = base_hip - g.hip_stride_rad * sweep_l * r - 0.14 * g.knee_lift_rad * swing_l * r
        hip_r = base_hip - g.hip_stride_rad * sweep_r * r - 0.14 * g.knee_lift_rad * swing_r * r

        knee_l = base_knee + g.knee_lift_rad * (swing_l ** 0.85) * r
        knee_r = base_knee + g.knee_lift_rad * (swing_r ** 0.85) * r

        # Keep swing foot parallel to the ground + add gentle stance push-off
        ank_l = -(hip_l + knee_l) - g.torso_pitch_bias_rad + g.ankle_push_rad * push_l * r
        ank_r = -(hip_r + knee_r) - g.torso_pitch_bias_rad + g.ankle_push_rad * push_r * r

        # Lateral weight transfer over the stance foot
        sway = g.sway_roll_rad * s_sway * r
        # Subtle hip abduction compensation on swing side to prevent foot scuff
        hip_roll_l = sway + g.hip_roll_comp_rad * swing_l * r
        hip_roll_r = sway - g.hip_roll_comp_rad * swing_r * r
        ank_roll_l = -sway
        ank_roll_r = -sway

        # Yaw steering
        turn = max(-0.5, min(0.5, float(yaw_rate_cmd))) * 0.25 * r

        targets: dict[str, float] = {
            "left_hip_yaw": turn * max(0.0, sweep_l),
            "right_hip_yaw": turn * max(0.0, sweep_r),
            "left_hip_roll": hip_roll_l,
            "right_hip_roll": hip_roll_r,
            "left_hip_pitch": hip_l,
            "right_hip_pitch": hip_r,
            "left_knee_pitch": knee_l,
            "right_knee_pitch": knee_r,
            "left_ankle_pitch": ank_l,
            "right_ankle_pitch": ank_r,
            "left_ankle_roll": ank_roll_l,
            "right_ankle_roll": ank_roll_r,
            "waist_yaw": -0.35 * turn - 0.08 * math.cos(phase_rad) * r,
            "left_shoulder_pitch": 0.08 + g.arm_swing_rad * sweep_l * r,
            "right_shoulder_pitch": 0.08 + g.arm_swing_rad * sweep_r * r,
            "left_shoulder_roll": 0.16,
            "right_shoulder_roll": -0.16,
            "left_elbow_pitch": -0.35 - 0.15 * max(0.0, -sweep_l) * r,
            "right_elbow_pitch": -0.35 - 0.15 * max(0.0, -sweep_r) * r,
        }

        res = self.compute_residual(obs)
        if extra_action is not None:
            ext = np.asarray(extra_action, dtype=np.float64).reshape(-1)
            if ext.size == self.n_actions:
                res = np.clip(res + np.clip(ext, -1.0, 1.0) * 0.12, -0.22, 0.22)

        for idx, jname in enumerate(RESIDUAL_JOINTS):
            targets[jname] = targets[jname] + float(res[idx]) * r

        return targets

    def save_npz(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        meta_json = np.array(str(self.metadata), dtype=object)
        import json

        meta_json = np.array(json.dumps(self.metadata, ensure_ascii=False))
        np.savez(
            path,
            gait_vec=self.gait.to_vector(),
            residual_w=self.residual_w,
            residual_b=self.residual_b,
            residual_scale=np.array(self.residual_scale, dtype=np.float64),
            metadata_json=meta_json,
        )
        return path

    @classmethod
    def load_npz(cls, path: Path) -> "WalkPolicy":
        import json

        data = np.load(Path(path), allow_pickle=False)
        gait = GaitParams.from_vector(data["gait_vec"])
        residual_w = data["residual_w"]
        residual_b = data["residual_b"]
        residual_scale = float(data["residual_scale"]) if "residual_scale" in data else 0.12
        metadata: dict[str, float | bool | str] = {}
        if "metadata_json" in data:
            try:
                parsed = json.loads(str(data["metadata_json"].item()))
                if isinstance(parsed, dict):
                    metadata = parsed
            except Exception:
                metadata = {}
        return cls(
            gait=gait,
            residual_w=residual_w,
            residual_b=residual_b,
            residual_scale=residual_scale,
            metadata=metadata,
        )
