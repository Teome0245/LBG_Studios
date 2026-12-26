"""Tests unitaires pour tools/veille_hf_radar_2026.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import veille_hf_radar_2026 as radar  # noqa: E402


def test_inspect_model_statuses() -> None:
    ok_entry = radar.inspect_model(
        "llm",
        "unsloth/Qwen4-35B-A3B-GGUF",
        "test",
        fetch_fn=lambda _u, _t: (
            200,
            {
                "cardData": {"license": "apache-2.0"},
                "downloads": 12345,
                "lastModified": "2026-12-20T10:00:00Z",
                "siblings": [{"rfilename": "Qwen4-35B-A3B-UD-IQ3_XXS.gguf"}],
            },
        ),
    )
    assert ok_entry["status"] == "found"
    assert ok_entry["license"] == "apache-2.0"
    assert ok_entry["downloads"] == 12345
    assert ".10" in ok_entry["hw_fit"]

    assert radar.inspect_model("tts", "org/missing", "t", fetch_fn=lambda _u, _t: (404, {}))["status"] == "not_found"
    assert radar.inspect_model("tts", "org/gated", "t", fetch_fn=lambda _u, _t: (401, {}))["status"] == "gated_or_auth"
    assert radar.inspect_model("stt", "org/down", "t", fetch_fn=lambda _u, _t: (0, {"error": "timeout"}))["status"] == "error"


def test_estimate_hw_fit() -> None:
    assert "ComfyUI" in radar.estimate_hw_fit("image", "black-forest-labs/flux-3-image-klein")
    assert ".111" in radar.estimate_hw_fit("tts", "fishaudio/drama-3")
    assert "12 Go VRAM" in radar.estimate_hw_fit("video", "Wan-AI/Wan2.2-I2V-A14B")
    assert "IQ2_XXS" in radar.estimate_hw_fit("llm", "mistralai/NemoChonk-Nano-95B-A7B-Preview")
    assert "IQ2_XXS" in radar.estimate_hw_fit("llm", "antirez/mistral-5-nano-gguf")
    assert "Hors portée" in radar.estimate_hw_fit("llm", "mistralai/NemoChonk-Flash-422B-A24B-Preview")


def test_run_radar_writes_markdown(tmp_path: Path) -> None:
    out = tmp_path / "veille.md"
    entries = radar.run_radar(
        out_path=out,
        fetch_fn=lambda _u, _t: (200, {"tags": ["license:mit"], "downloads": 10, "siblings": []}),
    )
    assert len(entries) == len(radar.TRACKED_MODELS)
    text = out.read_text(encoding="utf-8")
    assert "black-forest-labs/flux-3-image-klein" in text
    assert "mistralai/NemoChonk-Nano-95B-A7B-Preview" in text
    assert "mit" in text


def test_dry_run_no_network_no_write(capsys: Any, tmp_path: Path) -> None:
    out = tmp_path / "nope.md"
    rc = radar.main(["--dry-run", "--out", str(out)])
    assert rc == 0
    assert not out.exists()
    data = json.loads(capsys.readouterr().out)
    assert data["dry_run"] is True
    assert len(data["models"]) == 10
    repo_ids = [m["repo_id"] for m in data["models"]]
    assert "mistralai/NemoChonk-Nano-95B-A7B-Preview" in repo_ids
    assert "mistralai/NemoChonk-Flash-422B-A24B-Preview" in repo_ids
