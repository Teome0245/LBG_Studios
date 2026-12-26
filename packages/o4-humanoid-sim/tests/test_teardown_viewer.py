"""Tests d'intégrité du visualiseur 3D éclaté O4 (`viewer/lbg_h1_teardown.html`)."""

from __future__ import annotations

from pathlib import Path

VIEWER_HTML = Path(__file__).resolve().parents[1] / "viewer" / "lbg_h1_teardown.html"


def test_teardown_viewer_exists_and_contains_verified_o4_data() -> None:
    assert VIEWER_HTML.is_file(), f"Visualiseur manquant : {VIEWER_HTML}"
    html = VIEWER_HTML.read_text(encoding="utf-8")
    for token in (
        "full_c",
        "mini_b",
        "torso_a",
        "7860",
        "1157",
        "427",
        "102.45",
        "73.67",
        "32.45",
        "22.73",
        "knee_pitch",
        "hip_pitch",
        "ankle_pitch",
        "ankle_roll",
        "explode",
        "X-Ray",
        "O4_DATA",
    ):
        assert token in html, f"Token O4 manquant dans le visualiseur teardown : {token}"
