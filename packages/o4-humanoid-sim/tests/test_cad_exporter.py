"""Tests for parametric URDF, watertight binary STL, BOM CSV, and decision dossier."""

from __future__ import annotations

import csv
import json
import struct
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from o4_sim.cad_exporter import (
    export_bom_csv,
    export_stl_parts,
    export_urdf,
    generate_decision_dossier,
)
from o4_sim.profiles import get_profile


@pytest.mark.parametrize("name", ["full_c", "mini_b", "torso_a"])
def test_export_urdf_stl_and_bom(tmp_path: Path, name: str) -> None:
    profile = get_profile(name)
    out = tmp_path / name
    stls = export_stl_parts(profile, out)
    assert len(stls) >= 6
    for stl_path in stls:
        raw = stl_path.read_bytes()
        assert len(raw) >= 84
        tri_count = struct.unpack("<I", raw[80:84])[0]
        assert tri_count >= 12
        assert len(raw) == 84 + 50 * tri_count

    urdf_path = export_urdf(profile, out)
    root = ET.fromstring(urdf_path.read_text(encoding="utf-8"))
    assert root.tag == "robot"
    assert len(root.findall("joint")) == profile.dof

    bom_path = export_bom_csv(profile, out)
    rows = list(csv.reader(bom_path.open("r", encoding="utf-8")))
    assert rows[0][0] == "subsystem"
    assert rows[-1][0] == "TOTAL"


def test_generate_decision_dossier(tmp_path: Path) -> None:
    static_p = tmp_path / "static.json"
    walk_p = tmp_path / "walk.json"
    static_p.write_text(json.dumps({"joints": {"left_knee_pitch": {"peak_nm": 20.0}}}), encoding="utf-8")
    walk_p.write_text(
        json.dumps(
            {
                "distance_x_m": 2.0,
                "avg_speed_mps": 0.25,
                "ever_fallen": False,
                "max_tilt_rad": 0.08,
                "joints": {
                    "left_knee_pitch": {"peak_nm": 100.0},
                    "left_shoulder_yaw": {"peak_nm": 0.2},
                },
            }
        ),
        encoding="utf-8",
    )
    res = generate_decision_dossier(tmp_path / "cad", static_p, walk_p)
    assert res["decision_json"].is_file()
    assert res["decision_md"].is_file()
    data = json.loads(res["decision_json"].read_text(encoding="utf-8"))
    assert "left_knee_pitch" in data["critical_joints_sf_lt_1_8"]
    assert "left_shoulder_yaw" in data["oversized_joints_sf_ge_4"]
    for pname in ("full_c", "mini_b", "torso_a"):
        assert (tmp_path / "cad" / pname / f"{pname}.urdf").is_file()
        assert (tmp_path / "cad" / pname / f"bom_{pname}.csv").is_file()
