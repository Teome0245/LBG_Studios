"""Multi-core ARS trainer (CPU .143) and optional PyTorch PPO trainer (GPU .10) for O4 walking."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

from o4_sim.locomotion import DEFAULT_POLICY_PATH, GaitParams, WalkPolicy
from o4_sim.profiles import list_profiles
from o4_sim.rl_env import HumanoidWalkEnv


def _evaluate_candidate(args: tuple[str, np.ndarray, float, float]) -> dict[str, float | bool]:
    profile_name, gait_vec, target_vx, horizon_s = args
    gait = GaitParams.from_vector(gait_vec)
    policy = WalkPolicy(gait=gait)
    env = HumanoidWalkEnv(profile=profile_name, target_vx=target_vx, horizon_s=horizon_s, policy=policy)
    obs = env.reset(policy=policy)
    total_reward = 0.0
    alt_steps = 0
    done = False
    while not done:
        env.hal.controller.set_walk_obs(obs)
        obs, reward, terminated, truncated, info = env.step()
        total_reward += reward
        alt_steps = int(info["alternating_steps"])
        done = terminated or truncated

    dist_x = float(env.hal.data.qpos[0])
    sim_dur = max(0.1, float(env.hal.data.time))
    avg_speed = dist_x / sim_dur
    fallen = bool(env.hal.ever_fallen)
    # Extra shaping on final score to prefer real forward progress with alternation and zero fall
    score = total_reward + (12.0 * dist_x if not fallen else -15.0) + 0.5 * alt_steps
    return {
        "score": float(score),
        "total_reward": float(total_reward),
        "distance_m": float(dist_x),
        "avg_speed_mps": float(avg_speed),
        "alternating_steps": int(alt_steps),
        "max_tilt_rad": float(env.hal.max_tilt_rad),
        "ever_fallen": fallen,
    }


def train_ars(
    profile: str = "full_c",
    iterations: int = 18,
    pop: int = 16,
    horizon_s: float = 6.0,
    target_vx: float = 0.35,
    workers: int | None = None,
    seed: int = 42,
    out_path: Path = DEFAULT_POLICY_PATH,
) -> dict[str, object]:
    """Train GaitParams via elitist Augmented Random Search using multi-core CPU workers."""
    rng = np.random.default_rng(seed)
    n_workers = workers or max(1, min(os.cpu_count() or 1, 8))
    lo, hi = GaitParams.bounds()
    span = hi - lo

    best_vec = GaitParams().to_vector()
    base_res = _evaluate_candidate((profile, best_vec, target_vx, horizon_s))
    best_score = float(base_res["score"])
    best_metrics = dict(base_res)

    history: list[dict[str, object]] = [{"iter": 0, **base_res}]
    t0 = time.time()
    print(
        f"[ars] init score={best_score:.2f} dist={best_metrics['distance_m']:.3f}m "
        f"alt={best_metrics['alternating_steps']} fallen={best_metrics['ever_fallen']} workers={n_workers}"
    )

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as pool:
        for it in range(1, iterations + 1):
            sigma_frac = max(0.035, 0.22 * (0.90 ** (it - 1)))
            half = max(2, pop // 2)
            noise = rng.normal(0.0, 1.0, size=(half, best_vec.size))
            deltas = noise * (sigma_frac * span)
            candidates: list[np.ndarray] = []
            for d in deltas:
                candidates.append(np.clip(best_vec + d, lo, hi))
                candidates.append(np.clip(best_vec - d, lo, hi))

            tasks = [(profile, vec, target_vx, horizon_s) for vec in candidates]
            results = list(pool.map(_evaluate_candidate, tasks))

            # Update mean from top-performing half pairs (ARS-style)
            scores = np.array([float(r["score"]) for r in results], dtype=np.float64)
            top_idx = int(np.argmax(scores))
            if scores[top_idx] > best_score:
                best_score = float(scores[top_idx])
                best_vec = candidates[top_idx].copy()
                best_metrics = dict(results[top_idx])

            # Compute small elitist shift along top-4 vectors
            order = np.argsort(scores)[::-1]
            elite_k = min(4, len(order))
            elite_vecs = np.array([candidates[i] for i in order[:elite_k]])
            elite_mean = np.mean(elite_vecs, axis=0)
            cand_mean = np.clip(0.65 * best_vec + 0.35 * elite_mean, lo, hi)
            mean_res = _evaluate_candidate((profile, cand_mean, target_vx, horizon_s))
            if float(mean_res["score"]) > best_score:
                best_score = float(mean_res["score"])
                best_vec = cand_mean.copy()
                best_metrics = dict(mean_res)

            row = {"iter": it, "sigma_frac": round(sigma_frac, 4), **best_metrics}
            history.append(row)
            print(
                f"[ars] it={it:02d}/{iterations} sigma={sigma_frac:.3f} best_score={best_score:.2f} "
                f"dist={best_metrics['distance_m']:.3f}m speed={best_metrics['avg_speed_mps']:.3f}m/s "
                f"alt={best_metrics['alternating_steps']} fallen={best_metrics['ever_fallen']}"
            )

    elapsed_s = round(time.time() - t0, 2)
    best_gait = GaitParams.from_vector(best_vec)
    metadata: dict[str, float | bool | str] = {
        "algo": "ars",
        "profile": profile,
        "iterations": iterations,
        "pop": pop,
        "horizon_s": horizon_s,
        "target_vx": target_vx,
        "elapsed_s": elapsed_s,
        "best_score": round(best_score, 3),
        "distance_m": round(float(best_metrics["distance_m"]), 4),
        "avg_speed_mps": round(float(best_metrics["avg_speed_mps"]), 4),
        "alternating_steps": int(best_metrics["alternating_steps"]),
        "max_tilt_rad": round(float(best_metrics["max_tilt_rad"]), 4),
        "ever_fallen": bool(best_metrics["ever_fallen"]),
    }
    policy = WalkPolicy(gait=best_gait, metadata=metadata)
    policy.save_npz(out_path)

    log_path = out_path.with_name("training_log.json")
    log_payload = {"policy_path": str(out_path), "metadata": metadata, "gait": best_gait.__dict__, "history": history}
    log_path.write_text(json.dumps(log_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[ars] Saved policy to {out_path} ({elapsed_s}s)")
    return log_payload


def train_ppo_torch(
    profile: str = "full_c",
    iterations: int = 40,
    horizon_s: float = 6.0,
    target_vx: float = 0.35,
    out_path: Path = DEFAULT_POLICY_PATH,
) -> dict[str, object]:
    """Optional PyTorch PPO residual trainer (recommended for GPU RTX 3060 on Win .10)."""
    try:
        import torch
        import torch.nn as nn
    except ImportError as exc:
        print(
            "[ppo-torch] PyTorch non installé dans cet environnement. "
            "Utiliser `--algo ars` sur .143 ou `scripts/train_rl_win10.ps1` sur .10 (RTX 3060).",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    env = HumanoidWalkEnv(profile=profile, target_vx=target_vx, horizon_s=horizon_s)
    obs_dim, act_dim = env.obs_dim, env.action_dim

    # Linear residual policy maps cleanly to pure-NumPy WalkPolicy (.npz)
    actor = nn.Linear(obs_dim, act_dim).to(device)
    nn.init.zeros_(actor.weight)
    nn.init.zeros_(actor.bias)
    log_std = nn.Parameter(torch.full((act_dim,), -1.6, device=device))
    critic = nn.Sequential(nn.Linear(obs_dim, 64), nn.Tanh(), nn.Linear(64, 1)).to(device)
    optim = torch.optim.Adam(list(actor.parameters()) + [log_std] + list(critic.parameters()), lr=3e-4)

    gamma = 0.99
    lam = 0.95
    clip_eps = 0.2
    best_dist = -1e9
    best_w = np.zeros((act_dim, obs_dim), dtype=np.float64)
    best_b = np.zeros(act_dim, dtype=np.float64)
    t0 = time.time()

    for it in range(1, iterations + 1):
        obs_buf, act_buf, logp_buf, rew_buf, val_buf, done_buf = [], [], [], [], [], []
        obs = env.reset()
        done = False
        while not done:
            obs_t = torch.tensor(obs, dtype=torch.float32, device=device)
            with torch.no_grad():
                mean = torch.tanh(actor(obs_t))
                std = torch.exp(log_std.clamp(-3.0, 0.0))
                dist = torch.distributions.Normal(mean, std)
                act_t = dist.sample().clamp(-1.0, 1.0)
                logp_t = dist.log_prob(act_t).sum()
                val_t = critic(obs_t).squeeze(-1)
            next_obs, rew, terminated, truncated, _info = env.step(act_t.cpu().numpy())
            obs_buf.append(obs_t)
            act_buf.append(act_t)
            logp_buf.append(logp_t)
            rew_buf.append(rew)
            val_buf.append(val_t)
            done = terminated or truncated
            done_buf.append(1.0 if done else 0.0)
            obs = next_obs

        # Compute GAE
        adv = np.zeros(len(rew_buf), dtype=np.float32)
        last_gae = 0.0
        for t in reversed(range(len(rew_buf))):
            next_val = 0.0 if done_buf[t] else float(val_buf[t + 1].item())
            delta = rew_buf[t] + gamma * next_val - float(val_buf[t].item())
            last_gae = delta + gamma * lam * (0.0 if done_buf[t] else 1.0) * last_gae
            adv[t] = last_gae

        obs_mat = torch.stack(obs_buf)
        act_mat = torch.stack(act_buf)
        old_logp = torch.stack(logp_buf)
        adv_t = torch.tensor(adv, dtype=torch.float32, device=device)
        ret_t = adv_t + torch.stack(val_buf)
        adv_t = (adv_t - adv_t.mean()) / (adv_t.std() + 1e-6)

        for _ in range(4):
            mean = torch.tanh(actor(obs_mat))
            std = torch.exp(log_std.clamp(-3.0, 0.0))
            dist = torch.distributions.Normal(mean, std)
            new_logp = dist.log_prob(act_mat).sum(dim=-1)
            ratio = torch.exp(new_logp - old_logp)
            s1 = ratio * adv_t
            s2 = torch.clamp(ratio, 1.0 - clip_eps, 1.0 + clip_eps) * adv_t
            pi_loss = -torch.min(s1, s2).mean()
            v_loss = ((critic(obs_mat).squeeze(-1) - ret_t) ** 2).mean()
            loss = pi_loss + 0.5 * v_loss
            optim.zero_grad()
            loss.backward()
            optim.step()

        dist_x = float(env.hal.data.qpos[0])
        if (not env.hal.ever_fallen) and dist_x > best_dist:
            best_dist = dist_x
            best_w = actor.weight.detach().cpu().numpy().astype(np.float64)
            best_b = actor.bias.detach().cpu().numpy().astype(np.float64)
        if it % 5 == 0 or it == 1:
            print(f"[ppo] it={it:03d}/{iterations} device={device} dist={dist_x:.3f}m fallen={env.hal.ever_fallen}")

    meta: dict[str, float | bool | str] = {
        "algo": "ppo-torch",
        "device": str(device),
        "profile": profile,
        "iterations": iterations,
        "elapsed_s": round(time.time() - t0, 2),
        "distance_m": round(best_dist, 4),
    }
    policy = WalkPolicy(gait=GaitParams(), residual_w=best_w, residual_b=best_b, metadata=meta)
    policy.save_npz(out_path)
    return {"policy_path": str(out_path), "metadata": meta}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="O4 biped walk policy trainer (ARS CPU / PPO PyTorch GPU)")
    parser.add_argument("--profile", default="full_c", choices=[p for p in list_profiles() if p != "torso_a"])
    parser.add_argument("--algo", default="ars", choices=("ars", "ppo-torch"))
    parser.add_argument("--iterations", type=int, default=18)
    parser.add_argument("--pop", type=int, default=16)
    parser.add_argument("--horizon-s", type=float, default=6.0)
    parser.add_argument("--target-vx", type=float, default=0.35)
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", default=str(DEFAULT_POLICY_PATH))
    args = parser.parse_args(argv)

    out_path = Path(args.out)
    if args.algo == "ars":
        train_ars(
            profile=args.profile,
            iterations=args.iterations,
            pop=args.pop,
            horizon_s=args.horizon_s,
            target_vx=args.target_vx,
            workers=args.workers,
            seed=args.seed,
            out_path=out_path,
        )
    else:
        train_ppo_torch(
            profile=args.profile,
            iterations=args.iterations,
            horizon_s=args.horizon_s,
            target_vx=args.target_vx,
            out_path=out_path,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
