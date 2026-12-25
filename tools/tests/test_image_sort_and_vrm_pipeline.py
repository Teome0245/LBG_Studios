"""Tests unitaires pour win10_image_sorter.py et image_to_vrm_pipeline.py."""

from __future__ import annotations

import base64
import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINE_DIR = REPO_ROOT / "tools" / "studio_content_engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import image_to_vrm_pipeline as i2v  # noqa: E402
import win10_image_sorter as wis  # noqa: E402


def _make_test_jpg(path: Path, color: tuple[int, int, int] = (40, 120, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format="JPEG")
    raw = buf.getvalue()
    path.write_bytes(raw)
    return raw


def test_sort_local_dry_run_and_apply(tmp_path: Path) -> None:
    folder = tmp_path / "insp"
    folder.mkdir()
    report_dir = tmp_path / "reports"
    _make_test_jpg(folder / "hero.jpg", (200, 40, 40))
    _make_test_jpg(folder / "city.jpg", (40, 180, 90))

    fake_responses = {
        "hero.jpg": {
            "category": "01_personnages_vrm",
            "confidence": 0.92,
            "vrm_suitability": 0.88,
            "subject_fr": "Guerrière cyber",
            "vrm_hints": {"gender": "female", "style": "cyber_scifi", "attachments": ["visor", "not_a_real_part"]},
        },
        "city.jpg": {
            "category": "04_decors_architecture",
            "confidence": 0.95,
            "vrm_suitability": 0.1,
            "subject_fr": "Ville néon désertique",
        },
    }

    def _fake_vlm(img_b64, *, mime="image/jpeg", system_prompt="", user_prompt="", **kwargs):
        for fname, payload in fake_responses.items():
            if fname in user_prompt:
                return payload, "http://mock:11434", "mock-vlm"
        return {"category": "05_ui_concepts_divers"}, "http://mock:11434", "mock-vlm"

    with patch.object(wis, "call_local_vlm_json", side_effect=_fake_vlm):
        dry = wis.sort_images_folder(str(folder), limit=10, dry_run=True, report_dir=report_dir)
        assert dry["ok"] is True
        assert dry["dry_run"] is True
        assert dry["processed"] == 2
        assert dry["moved"] == 0
        assert (folder / "hero.jpg").is_file()
        assert (folder / "city.jpg").is_file()
        assert dry["counts_by_category"]["01_personnages_vrm"] == 1
        assert dry["counts_by_category"]["04_decors_architecture"] == 1
        assert dry["vrm_candidates"][0]["vrm_hints"]["attachments"] == ["visor"]

        applied = wis.sort_images_folder(str(folder), limit=10, dry_run=False, report_dir=report_dir)
        assert applied["ok"] is True
        assert applied["moved"] == 2
        assert not (folder / "hero.jpg").exists()
        assert (folder / "01_personnages_vrm" / "hero.jpg").is_file()
        assert (folder / "04_decors_architecture" / "city.jpg").is_file()
        manifest = json.loads((report_dir / "latest_manifest.json").read_text(encoding="utf-8"))
        assert len(manifest["vrm_candidates"]) == 1
        assert manifest["vrm_candidates"][0]["file"] == "hero.jpg"


def test_sort_win10_detects_outdated_agent(tmp_path: Path) -> None:
    def _fake_win10(action, **kwargs):
        if action["kind"] == "list_dir":
            return {
                "ok": True,
                "entries": [{"name": "a.jpg", "path": r"O:\insp\a.jpg", "is_dir": False, "ext": ".jpg"}],
                "truncated": False,
            }
        if action["kind"] == "read_image_b64":
            return {"ok": False, "outcome": "bad_request", "error": "Action inconnue : read_image_b64"}
        raise AssertionError(f"Unexpected action: {action}")

    with patch.object(wis, "invoke_win10_desktop", side_effect=_fake_win10):
        res = wis.sort_images_folder(r"O:\insp", limit=10, dry_run=True, report_dir=tmp_path)
    assert res["ok"] is False
    assert res["needs_win10_agent_update"] is True
    assert "MAJ_AGENT_IA.cmd" in res["update_cmd"]


def test_extract_vrm_brief_sanitizes_invalid_colors_and_attachments(tmp_path: Path) -> None:
    avatars_dir = tmp_path / "avatars"
    avatars_dir.mkdir()
    (avatars_dir / "Base_Vita_CC0.vrm").write_bytes(b"vrm")
    (avatars_dir / "Base_Shibu_CC0.vrm").write_bytes(b"vrm")

    raw = {
        "suggested_name": "Cyber Warrior!!",
        "description_fr": "Héroïne cyber test",
        "gender_label": "female",
        "style": "cyber_scifi",
        "primary_color": "not-a-color",
        "accent_color": "#00ffaa",
        "hair_color": "#12345",
        "outfit_style": "invented_outfit",
        "attachments": ["visor", "wings", "fake_jetpack", "halo", "cape", "crown"],
    }
    brief = i2v.sanitize_vrm_brief(raw, source_name="test.jpg", avatars_dir=avatars_dir)
    assert brief["base_model"] == "Base_Vita_CC0.vrm"
    assert brief["suggested_name"].startswith("Insp_")
    assert brief["primary_color"] == "#1E293B"
    assert brief["accent_color"] == "#00FFAA"
    assert brief["hair_color"] == "#1E293B"
    assert brief["outfit_style"] == "sport_cyber"
    assert brief["attachments"] == ["visor", "wings", "halo", "cape"]
    assert brief["include_visor"] is True


def test_image_to_vrm_dry_run_and_remix_call(tmp_path: Path) -> None:
    img_path = tmp_path / "ref_hero.jpg"
    raw = _make_test_jpg(img_path, (30, 80, 140))
    pack_dir = tmp_path / "pack_out"

    fake_brief_json = {
        "suggested_name": "Vega_Test",
        "description_fr": "Pilote cyber bleue",
        "gender_label": "female",
        "style": "cyber_scifi",
        "primary_color": "#102030",
        "accent_color": "#00E5FF",
        "attachments": ["visor", "headset"],
    }

    with (
        patch.object(i2v, "call_local_vlm_json", return_value=(fake_brief_json, "http://mock:11434", "gemma4")),
        patch.object(
            i2v.bvf,
            "remix_vrm_character",
            return_value={"ok": True, "pack_dir": str(pack_dir), "vrm": str(pack_dir / "Vega_Test.vrm")},
        ) as mock_remix,
    ):
        dry = i2v.generate_vrm_from_image(str(img_path), name="Vega_Test", mode="remix", dry_run=True)
        assert dry["ok"] is True
        assert dry["dry_run"] is True
        assert mock_remix.call_count == 0
        assert dry["blender_params"]["attachments"] == ["visor", "headset"]

        real = i2v.generate_vrm_from_image(str(img_path), name="Vega_Test", mode="remix", dry_run=False)
        assert real["ok"] is True
        assert mock_remix.call_count == 1
        assert (pack_dir / "source_ref.jpg").is_file()
        assert (pack_dir / "vlm_brief.json").is_file()
        brief_saved = json.loads((pack_dir / "vlm_brief.json").read_text(encoding="utf-8"))
        assert brief_saved["suggested_name"] == "Vega_Test"
        assert len(base64.b64encode(raw)) > 10


def test_continuous_sort_completes_and_respects_stop_flag(tmp_path: Path) -> None:
    folder = tmp_path / "insp_bg"
    folder.mkdir()
    report_dir = tmp_path / "bg_reports"
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        _make_test_jpg(folder / name, (80, 120, 160))

    with (
        patch.object(
            wis,
            "call_local_vlm_json",
            return_value=({"category": "01_personnages_vrm", "confidence": 0.9, "vrm_suitability": 0.8}, "http://mock:11434", "mock"),
        ),
        patch.object(wis, "_emit_bg_webhook_best_effort"),
    ):
        final = wis.run_continuous_sort(str(folder), batch_size=2, report_dir=report_dir)
    assert final["ok"] is True
    assert final["state"] == "completed"
    assert final["moved_total"] == 3
    assert final["batches_done"] >= 2
    assert (report_dir / "bg_job_status.json").is_file()
    saved = json.loads((report_dir / "bg_job_status.json").read_text(encoding="utf-8"))
    assert saved["state"] == "completed"
    assert saved["moved_total"] == 3

    # Test arrêt propre par stop flag posé pendant le 1er lot
    _make_test_jpg(folder / "d.jpg", (20, 40, 60))
    stop_dir = tmp_path / "bg_stop"
    stop_dir.mkdir()

    def _mock_sort_then_stop(*args, **kwargs):
        (stop_dir / "bg_job_stop.flag").write_text("stop", encoding="utf-8")
        return {
            "ok": True,
            "processed": 1,
            "moved": 1,
            "errors_count": 0,
            "remaining_in_root": 5,
            "total_images_found_root": 6,
            "root_listing_truncated": False,
            "counts_by_category": {"01_personnages_vrm": 1},
        }

    with (
        patch.object(wis, "_emit_bg_webhook_best_effort"),
        patch.object(wis, "sort_images_folder", side_effect=_mock_sort_then_stop) as mock_sort,
    ):
        stopped = wis.run_continuous_sort(str(folder), batch_size=2, report_dir=stop_dir)
    assert stopped["state"] == "stopped_by_user"
    assert mock_sort.call_count == 1


def test_batch_skips_already_generated_sources(tmp_path: Path) -> None:
    folder = tmp_path / "sorted_chars"
    folder.mkdir()
    _make_test_jpg(folder / "img1.jpg", (10, 20, 30))
    _make_test_jpg(folder / "img2.jpg", (40, 50, 60))
    _make_test_jpg(folder / "img3.jpg", (70, 80, 90))

    factory_out = tmp_path / "vrm_factory"
    done_pack = factory_out / "Insp_Existing"
    done_pack.mkdir(parents=True)
    # Chemin Windows volontaire pour valider la normalisation par basename insensible à la casse
    (done_pack / "vlm_brief.json").write_text(
        json.dumps({"source_path": r"O:\OneDrive\Photos\01_personnages_vrm\IMG1.JPG"}),
        encoding="utf-8",
    )

    seen_sources: list[str] = []

    def _fake_gen(src, **kwargs):
        seen_sources.append(Path(src).name)
        return {"ok": True, "source_path": src}

    with patch.object(i2v, "generate_vrm_from_image", side_effect=_fake_gen):
        res_skip = i2v.generate_vrm_batch(
            str(folder),
            batch_limit=3,
            dry_run=True,
            skip_generated=True,
            factory_out_dir=factory_out,
        )
        assert res_skip["ok"] is True
        assert res_skip["skipped_already_generated"] == 1
        assert res_skip["requested"] == 2
        assert seen_sources == ["img2.jpg", "img3.jpg"]

        seen_sources.clear()
        res_all = i2v.generate_vrm_batch(
            str(folder),
            batch_limit=3,
            dry_run=True,
            skip_generated=False,
            factory_out_dir=factory_out,
        )
        assert res_all["ok"] is True
        assert res_all["skipped_already_generated"] == 0
        assert res_all["requested"] == 3
        assert seen_sources == ["img1.jpg", "img2.jpg", "img3.jpg"]

        # Cas où toutes les images ont déjà été converties
        only_done = tmp_path / "only_done"
        only_done.mkdir()
        _make_test_jpg(only_done / "img1.jpg", (10, 20, 30))
        res_empty = i2v.generate_vrm_batch(
            str(only_done),
            batch_limit=3,
            dry_run=True,
            skip_generated=True,
            factory_out_dir=factory_out,
        )
        assert res_empty["ok"] is False
        assert res_empty["skipped_already_generated"] == 1
        assert "déjà été converties" in res_empty["error"]
