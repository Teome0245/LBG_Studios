"""Tests unitaires pour tools/bench_qwen4_mtp_runner.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import bench_qwen4_mtp_runner as bmr  # noqa: E402


def test_build_llama_mtp_args() -> None:
    args = bmr.build_llama_mtp_args(r"E:\llama_models\qwen4\model.gguf", port=8086, moe_cache_mib=7000)
    assert "--cpu-moe" in args
    assert args[args.index("--moe-cache-mib") + 1] == "7000"
    assert args[args.index("-b") + 1] == "512"
    assert args[args.index("-ub") + 1] == "512"
    assert args[args.index("-fa") + 1] == "on"
    assert "--spec-type" in args
    assert args[args.index("--spec-type") + 1] == "draft-mtp"
    assert args[args.index("--port") + 1] == "8086"

    args_no_mtp = bmr.build_llama_mtp_args("m.gguf", use_mtp=False, flash_attn=False)
    assert "--spec-type" not in args_no_mtp
    assert "-fa" not in args_no_mtp


def test_validate_json_tool_response() -> None:
    assert bmr.validate_json_tool_response('{"tool":"ping","target":"192.168.0.110"}') is True
    assert bmr.validate_json_tool_response('```json\n{"tool":"ping"}\n```') is True
    assert bmr.validate_json_tool_response("not json") is False
    assert bmr.validate_json_tool_response('{"foo":"bar"}') is False


def test_win10_offline_writes_report_and_no_secret(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("LBG_GLADYS_TURBO_API_KEY", "SUPER_SECRET_SHOULD_NOT_APPEAR")
    report = tmp_path / "bench.md"
    res = bmr.run_benchmark(
        agent_url="http://192.0.2.1:5005",
        strata_url="http://192.0.2.1:8080",
        report_path=report,
        http_fn=lambda *_a, **_kw: (False, 0, {"error": "offline"}),
    )
    assert res["status"] == "win10_offline"
    txt = report.read_text(encoding="utf-8")
    assert "win10_offline" in txt
    assert "BENCH_QWEN4_MTP_WIN10.cmd" in txt
    assert "SUPER_SECRET_SHOULD_NOT_APPEAR" not in txt


def test_strata_not_ready_avoids_fake_zero_rows(tmp_path: Path) -> None:
    def fake_http(url: str, **_kw: Any) -> tuple[bool, int, Any]:
        if url.endswith("/healthz"):
            return True, 200, {"desktop": {"approval_gate_active": True}}
        if url.endswith("/strata/status"):
            return True, 200, {"active": True, "comfyui_busy": False}
        if url.endswith("/v1/models"):
            return False, 401, {"error": "Unauthorized"}
        return False, 0, {}

    report = tmp_path / "bench_nr.md"
    res = bmr.run_benchmark(
        agent_url="http://fake:5005",
        strata_url="http://fake:8080",
        report_path=report,
        http_fn=fake_http,
        ready_timeout_s=0.1,
    )
    assert res["status"] == "strata_not_ready"
    assert res["strata_results"] == []


def test_merge_win10_json(tmp_path: Path) -> None:
    wjson = tmp_path / "win10.json"
    wjson.write_text(
        json.dumps(
            {
                "model": "Qwen4-35B-A3B-UD-IQ3_XXS.gguf",
                "recommended_profile": "moe8500_mtp_on",
                "profiles": [
                    {"name": "moe7000_mtp_off", "moe_cache_mib": 7000, "flash_attn": True, "use_mtp": False, "avg_eval_tok_s": 54.2, "json_valid": True},
                    {"name": "moe8500_mtp_on", "moe_cache_mib": 8500, "flash_attn": True, "use_mtp": True, "avg_eval_tok_s": 68.5, "json_valid": True},
                ],
                "results": [
                    {"name": "discussion", "latency_s": 2.4, "completion_tokens": 120, "tok_s": 50.0, "eval_tok_s": 68.5, "json_valid": None},
                ],
            }
        ),
        encoding="utf-8",
    )
    report = tmp_path / "merged.md"
    out = bmr.merge_win10_json(
        wjson,
        report_path=report,
        strata_results=[{"name": "discussion", "latency_s": 4.0, "completion_tokens": 120, "tok_s": 30.0, "eval_tok_s": 30.0, "json_valid": None}],
    )
    assert out["ok"] is True
    txt = report.read_text(encoding="utf-8")
    assert "moe8500_mtp_on" in txt
    assert "×2.28" in txt


def test_dry_run_no_network_no_write(capsys: Any, tmp_path: Path) -> None:
    report = tmp_path / "should_not_exist.md"
    rc = bmr.main(["--dry-run", "--report", str(report)])
    assert rc == 0
    assert not report.exists()
    out = json.loads(capsys.readouterr().out)
    assert out["dry_run"] is True
    assert "draft-mtp" in out["llama_mtp_args"]
