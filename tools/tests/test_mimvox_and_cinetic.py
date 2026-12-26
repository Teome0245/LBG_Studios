"""Tests unitaires Lot 3 : Mimvox Lia Voice + Cinetic v3 dans Remotion Studio."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDIO_DIR = REPO_ROOT / "tools" / "studio_content_engine"
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import mimvox_lia_voice as mlv  # noqa: E402
import remotion_director as rd  # noqa: E402


def test_strip_expressive_tags() -> None:
    txt = "Bonjour [sigh] ! Tout va bien [laugh] ? [whisper] chuuut."
    clean = mlv.strip_expressive_tags(txt)
    assert "[sigh]" not in clean
    assert "[laugh]" not in clean
    assert "[whisper]" not in clean
    assert "Bonjour" in clean and "chuuut." in clean


def test_build_prepare_ref_cmd() -> None:
    cmd = mlv.build_prepare_ref_cmd(Path("/tmp/in.mp3"), Path("/tmp/out.wav"), max_duration_s=20)
    assert cmd[0] == "ffmpeg"
    assert "24000" in cmd
    assert "pcm_s16le" in cmd


def test_cinetic_files_and_director_template(tmp_path: Path) -> None:
    rem_dir = STUDIO_DIR / "remotion_studio"
    for rel in (
        "cinetic_props.example.json",
        "src/cineticPrimitives.tsx",
        "src/CineticShowcase.tsx",
    ):
        assert (rem_dir / rel).is_file(), f"Fichier Cinetic manquant : {rel}"

    props_out = tmp_path / "cinetic_props.json"
    res = rd.run_director(
        props_out=props_out,
        fetch_live=False,
        template="cinetic",
        ink="coral",
        fmt="portrait",
        dry_run=True,
    )
    assert res["ok"] is True
    assert res["template"] == "cinetic"
    assert res["ink"] == "coral"
    assert res["composition"] == "CineticShowcasePortrait"
    loaded = json.loads(props_out.read_text(encoding="utf-8"))
    assert loaded["ink"] == "coral"
    assert "hook" in loaded and "featureLines" in loaded
