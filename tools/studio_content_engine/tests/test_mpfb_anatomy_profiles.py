"""Tests unitaires pour les profils morphologie anatomique MPFB2 (Lot A)."""

from __future__ import annotations

import inspect
import sys
import types
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent.parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

MPFB_TARGETS_ROOT = Path("/home/lbg/.config/blender/5.2/extensions/blender_org/mpfb/data/targets")


def _import_worker():
    """Importe blender_vrm_worker en stubbant bpy/mathutils hors environnement Blender."""
    if "bpy" not in sys.modules:
        fake_bpy = types.ModuleType("bpy")
        fake_bpy.types = types.SimpleNamespace(Object=object)
        sys.modules["bpy"] = fake_bpy
    if "mathutils" not in sys.modules:
        fake_mu = types.ModuleType("mathutils")
        fake_mu.Euler = object
        fake_mu.Matrix = object
        fake_mu.Quaternion = object
        fake_mu.Vector = object
        sys.modules["mathutils"] = fake_mu
    import blender_vrm_worker as worker

    return worker


def test_export_profiles_and_runtime_targets_exist() -> None:
    worker = _import_worker()

    assert worker.EXPORT_PROFILES == ("studio_hd", "companion", "mmo_lod")
    assert len(worker.STUDIO_HD_RUNTIME_TARGETS) >= 20

    if MPFB_TARGETS_ROOT.is_dir():
        missing = [
            name
            for name, rel in worker.STUDIO_HD_RUNTIME_TARGETS.items()
            if not (MPFB_TARGETS_ROOT / rel).is_file()
        ]
        assert missing == [], f"Targets MPFB2 manquants: {missing}"


def test_resolve_export_profile_options_defaults_and_overrides() -> None:
    worker = _import_worker()

    hd = worker.resolve_export_profile_options({"export_profile": "studio_hd"})
    assert hd["export_profile"] == "studio_hd"
    assert hd["use_secondary_rig"] is True
    assert hd["rig_name"] == "game_engine_with_breast"
    assert hd["export_body_shapekeys"] is True
    assert hd["keep_intact_body_under_clothes"] is True

    comp = worker.resolve_export_profile_options({"export_profile": "companion"})
    assert comp["export_profile"] == "companion"
    assert comp["use_secondary_rig"] is False
    assert comp["rig_name"] == "game_engine"
    assert comp["export_body_shapekeys"] is False
    assert comp["keep_intact_body_under_clothes"] is False

    mmo = worker.resolve_export_profile_options({"export_profile": "mmo_lod"})
    assert mmo["export_profile"] == "mmo_lod"
    assert mmo["rig_name"] == "game_engine"
    assert mmo["export_body_shapekeys"] is False
    assert mmo["keep_intact_body_under_clothes"] is False

    fallback = worker.resolve_export_profile_options({"export_profile": "inconnu"})
    assert fallback["export_profile"] == "companion"

    override = worker.resolve_export_profile_options(
        {
            "export_profile": "mmo_lod",
            "use_secondary_rig": True,
            "export_body_shapekeys": True,
            "keep_intact_body_under_clothes": True,
        }
    )
    assert override["export_profile"] == "mmo_lod"
    assert override["rig_name"] == "game_engine_with_breast"
    assert override["export_body_shapekeys"] is True
    assert override["keep_intact_body_under_clothes"] is True


def test_resolve_anatomy_target_path_security(tmp_path: Path) -> None:
    worker = _import_worker()

    valid_rel = "torso/measure-bust-circ-incr.target.gz"
    target_file = tmp_path / valid_rel
    target_file.parent.mkdir(parents=True)
    target_file.write_bytes(b"gz")

    # Alias runtime connu
    assert worker.resolve_anatomy_target_path("Body_Bust_Incr", tmp_path) == target_file.resolve()
    # Chemin relatif sûr
    assert worker.resolve_anatomy_target_path(valid_rel, tmp_path) == target_file.resolve()

    # Path traversal / absolu / backslash / inexistant
    outside = tmp_path.parent / "secret.target.gz"
    outside.write_bytes(b"no")
    try:
        assert worker.resolve_anatomy_target_path("../secret.target.gz", tmp_path) is None
        assert worker.resolve_anatomy_target_path("torso/../../secret.target.gz", tmp_path) is None
        assert worker.resolve_anatomy_target_path(str(target_file), tmp_path) is None
        assert worker.resolve_anatomy_target_path(r"torso\measure-bust-circ-incr.target.gz", tmp_path) is None
        assert worker.resolve_anatomy_target_path("", tmp_path) is None
        assert worker.resolve_anatomy_target_path("torso/does-not-exist.target.gz", tmp_path) is None
    finally:
        outside.unlink(missing_ok=True)


def test_factory_and_api_request_signatures() -> None:
    import avatar_studio_manager as asm
    import blender_vrm_factory as factory

    sig = inspect.signature(factory.create_mpfb_vrm_character)
    expected_params = {
        "export_profile",
        "cupsize",
        "firmness",
        "anatomy_targets",
        "export_body_shapekeys",
        "use_secondary_rig",
        "keep_intact_body_under_clothes",
    }
    assert expected_params.issubset(set(sig.parameters.keys()))

    req = asm.BlenderCreateMpfbRequest(name="TestAvatar")
    assert req.export_profile == "companion"
    assert req.anatomy_targets == {}
    assert req.cupsize is None
    assert req.firmness is None
    assert req.export_body_shapekeys is None
    assert req.use_secondary_rig is None
    assert req.keep_intact_body_under_clothes is None
    assert req.body_proxy == ""
    assert req.anatomy_attachment == ""
    assert req.anatomy_skin_auto is None

    for param in ("body_proxy", "anatomy_attachment", "anatomy_skin_auto"):
        assert param in sig.parameters


def test_local_anatomy_assets_and_security(tmp_path: Path) -> None:
    worker = _import_worker()

    (tmp_path / "custom_pelvis.proxy").write_text("obj_file custom_pelvis.obj\n", encoding="utf-8")
    (tmp_path / "addon.mhclo").write_text("name addon\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "piece.glb").write_bytes(b"glTF")

    listed = worker.list_local_anatomy_assets(tmp_path)
    assert listed["proxies"] == ["custom_pelvis.proxy"]
    assert listed["mhclo"] == ["addon.mhclo"]
    assert listed["glb"] == ["sub/piece.glb"]

    assert worker.resolve_local_anatomy_file("custom_pelvis", tmp_path) == (tmp_path / "custom_pelvis.proxy").resolve()
    assert worker.resolve_local_anatomy_file("sub/piece.glb", tmp_path) == (tmp_path / "sub" / "piece.glb").resolve()
    assert worker.resolve_local_anatomy_file("../escape.proxy", tmp_path) is None
    assert worker.resolve_local_anatomy_file("/etc/passwd", tmp_path) is None
    assert worker.resolve_local_anatomy_file(r"sub\piece.glb", tmp_path) is None

    hd = worker.resolve_export_profile_options({"export_profile": "studio_hd", "body_proxy": "auto"})
    assert hd["anatomy_skin_auto"] is True
    assert hd["body_proxy"] == "auto"
    comp = worker.resolve_export_profile_options({"export_profile": "companion"})
    assert comp["anatomy_skin_auto"] is False
    assert comp["body_proxy"] == ""


def test_cc0_installer_guard_and_normalization() -> None:
    import pytest

    import install_mpfb_anatomy_cc0_pack as inst

    # Garde-fou anti-AGPL strict
    with pytest.raises(ValueError, match="AGPL|interdit"):
        inst.assert_cc0_license("85", {"title": "Adult Female Genitalia", "license": "AGPL"})
    with pytest.raises(ValueError, match="licence"):
        inst.assert_cc0_license("999", {"title": "Non CC0", "license": "CC-BY"})
    inst.assert_cc0_license("735", {"title": "Adult Male Genitalia", "license": "CC0"})

    px_out = inst.normalize_proxy_text("name old\nobj_file /bad/path/foo.obj\nversion 110\n", "local.obj", "Nice Proxy")
    assert "obj_file local.obj" in px_out
    assert "name Nice Proxy" in px_out
    assert "version 110" in px_out

    mat_out = inst.normalize_mhmat_text("name skin\ndiffuseTexture textures/old.png\n", "skin_diffuse.png", "Skin CC0")
    assert "diffuseTexture skin_diffuse.png" in mat_out
    assert "name Skin CC0" in mat_out

    # Dry-run complet sur catalogue synthétique
    fake_catalog = {}
    for entry in inst.ASSETS_CC0_CATALOG:
        if entry["kind"] == "proxy":
            fake_catalog[entry["asset_id"]] = {
                "title": entry["title"],
                "license": "CC0",
                "files": {"file": "https://x/a.proxy", "obj_file": "https://x/a.obj"},
            }
        else:
            fake_catalog[entry["asset_id"]] = {
                "title": entry["title"],
                "license": "CC0",
                "files": {"mhmat": "https://x/a.mhmat", "diffuse": "https://x/a.png"},
            }
    res = inst.install_cc0_pack(Path("/tmp/unused_mpfb_test"), apply=False, catalog_data=fake_catalog)
    assert res["ok"] is True
    assert res["proxies_count"] == 5
    assert res["skins_count"] == 6


def test_option3_subrig_and_upgrade_signatures() -> None:
    import math

    import avatar_studio_manager as asm
    import blender_vrm_factory as factory

    worker = _import_worker()

    assert worker.compute_gaussian_weight(0.0, 0.08, 0.45) == 0.45
    assert worker.compute_gaussian_weight(0.08, 0.08, 0.45) == round(0.45 * math.exp(-1.0), 12) or abs(
        worker.compute_gaussian_weight(0.08, 0.08, 0.45) - 0.45 * math.exp(-1.0)
    ) < 1e-9
    assert worker.compute_gaussian_weight(0.5, 0.08, 0.45) == 0.0
    assert worker.compute_gaussian_weight(0.02, 0.0, 0.45) == 0.0

    hd = worker.resolve_export_profile_options({"export_profile": "studio_hd"})
    assert hd["add_anatomical_subrig"] is True
    comp = worker.resolve_export_profile_options({"export_profile": "companion"})
    assert comp["add_anatomical_subrig"] is False
    mmo = worker.resolve_export_profile_options({"export_profile": "mmo_lod"})
    assert mmo["add_anatomical_subrig"] is False

    sig_create = inspect.signature(factory.create_mpfb_vrm_character)
    assert "add_anatomical_subrig" in sig_create.parameters
    sig_up = inspect.signature(factory.upgrade_vrm_anatomy)
    for param in ("source_vrm", "name", "is_male", "add_pelvic_chain", "add_breast_if_missing", "add_body_morphs", "normalize_front"):
        assert param in sig_up.parameters

    req_up = asm.BlenderUpgradeAnatomyRequest(source_vrm="Anna.vrm")
    assert req_up.add_breast_if_missing is True
    assert req_up.add_pelvic_chain is False
    assert req_up.add_body_morphs is False
    assert req_up.normalize_front is True
    req_c = asm.BlenderCreateMpfbRequest(name="TestSubrig")
    assert req_c.add_anatomical_subrig is None


def test_batch_upgrade_helpers_and_backup(tmp_path: Path) -> None:
    import batch_upgrade_vrm_hd as batch

    avatars = tmp_path / "avatars"
    backup = tmp_path / "backup"
    avatars.mkdir()
    (avatars / "Anna.vrm").write_bytes(b"glTF" + b"\x00" * 2048)
    (avatars / "Kael_Ronin.vrm").write_bytes(b"glTF" + b"\x01" * 2048)
    (avatars / "Anna_hd.vrm").write_bytes(b"glTF" + b"\x02" * 2048)

    assert batch.infer_is_male("Kael_Ronin") is True
    assert batch.infer_is_male("Base_FemNeutre_VRoid") is False
    assert batch.infer_is_male("Anna") is False

    sources = batch.discover_source_vrms(avatars)
    assert [p.name for p in sources] == ["Anna.vrm", "Kael_Ronin.vrm"]

    m1 = batch.backup_originals(sources, backup)
    assert m1["count"] == 2 and m1["copied"] == 2 and m1["skipped_already_backed_up"] == 0
    assert (backup / "backup_manifest.json").is_file()
    m2 = batch.backup_originals(sources, backup)
    assert m2["copied"] == 0 and m2["skipped_already_backed_up"] == 2

    dry = batch.run_batch_upgrade(avatars_dir=avatars, backup_dir=backup, apply=False)
    assert dry["ok"] is True and dry["apply"] is False and dry["total"] == 2


def test_clean_vroid_painted_underwear_rgba() -> None:
    import numpy as np

    worker = _import_worker()
    arr = np.zeros((128, 128, 4), dtype=np.float32)
    arr[:, :, 0] = 0.96
    arr[:, :, 1] = 0.88
    arr[:, :, 2] = 0.82
    arr[:, :, 3] = 1.0
    # Sous-vêtement noir peint au centre
    arr[48:80, 40:88, :3] = 0.04

    cleaned, px = worker.clean_vroid_painted_underwear_rgba(arr)
    assert px >= 32 * 48
    # Patch central devenu clair (couleur peau)
    center_lum = float(cleaned[64, 64, :3].mean())
    assert center_lum > 0.78
    # Coins peau 100% intacts
    assert abs(float(cleaned[4, 4, 0]) - 0.96) < 1e-5


def test_enhance_skin_pbr_micro_normal_and_wiring() -> None:
    import numpy as np

    import avatar_studio_manager as asm
    import blender_vrm_factory as factory

    worker = _import_worker()
    nmap = worker.generate_subtle_skin_micro_normal_rgba(size=64, seed=42, strength=0.14)
    assert nmap.shape == (64, 64, 4)
    assert nmap.dtype == np.uint8
    assert int(nmap[:, :, 3].min()) == 255 and int(nmap[:, :, 3].max()) == 255
    assert float(nmap[:, :, 2].mean()) > 200.0
    assert 120.0 < float(nmap[:, :, 0].mean()) < 136.0
    assert 120.0 < float(nmap[:, :, 1].mean()) < 136.0
    assert float(nmap[:, :, 0].std()) > 1.0
    assert float(nmap[:, :, 1].std()) > 1.0

    sig_up = inspect.signature(factory.upgrade_vrm_anatomy)
    assert "enhance_skin_pbr" in sig_up.parameters
    req_up = asm.BlenderUpgradeAnatomyRequest(source_vrm="Compagnon.vrm", enhance_skin_pbr=True)
    assert req_up.enhance_skin_pbr is True
    assert asm.BlenderUpgradeAnatomyRequest(source_vrm="Compagnon.vrm").enhance_skin_pbr is False


def test_repair_skin_alpha_holes_rgba_and_mini_glb(tmp_path: Path) -> None:
    import io
    import json
    import struct

    import numpy as np
    from PIL import Image

    import repair_vrm_skin_alpha as rep

    # Test 1 : image uint8 avec trou alpha=0 central + peau claire autour
    arr = np.full((64, 64, 4), (242, 206, 184, 255), dtype=np.uint8)
    arr[20:44, 20:44] = (0, 0, 0, 0)
    repaired, px = rep.repair_skin_alpha_holes_rgba(arr)
    assert repaired.dtype == np.uint8
    assert px >= 24 * 24
    assert int(repaired[:, :, 3].min()) == 255
    assert float(repaired[32, 32, :3].mean()) > 180.0
    # Coins opaques préservés
    assert tuple(repaired[2, 2, :3]) == (242, 206, 184)

    # Test 2 : image 100% opaque -> 0 modification
    opaque = np.full((32, 32, 4), (200, 160, 140, 255), dtype=np.uint8)
    same, px0 = rep.repair_skin_alpha_holes_rgba(opaque)
    assert px0 == 0
    assert np.array_equal(same, opaque)

    # Test 3 : cas type Greeny (pixels sombres mais alpha=0 partiel) -> alpha=255 sans NaN
    greeny = np.full((32, 32, 4), (8, 8, 8, 255), dtype=np.uint8)
    greeny[8:24, 8:24, 3] = 0
    g_rep, g_px = rep.repair_skin_alpha_holes_rgba(greeny)
    assert g_px > 0 and int(g_rep[:, :, 3].min()) == 255

    # Test 4 : filtres matériaux
    assert rep.is_body_skin_material_name("N00_000_00_Body_00_SKIN") is True
    assert rep.is_body_skin_material_name("F00_002_02_Body_00_SKIN") is True
    assert rep.is_body_skin_material_name("N00_000_00_Face_00_SKIN") is False
    assert rep.is_body_skin_material_name("N00_000_00_Body_00_SKIN (Outline)") is False
    assert rep.is_body_skin_material_name("N00_000_Hair_00_HAIR") is False

    # Test 5 : réparation bout-en-bout sur un mini-GLB synthétique avec texture PNG transparente
    png_buf = io.BytesIO()
    Image.fromarray(arr, mode="RGBA").save(png_buf, format="PNG")
    png_bytes = png_buf.getvalue()
    pad = (-len(png_bytes)) % 4
    bin_data = png_bytes + (b"\x00" * pad)
    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_data)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(png_bytes)}],
        "images": [{"bufferView": 0, "mimeType": "image/png"}],
        "textures": [{"source": 0}],
        "materials": [
            {
                "name": "N00_000_00_Body_00_SKIN",
                "alphaMode": "MASK",
                "alphaCutoff": 0.5,
                "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}},
            }
        ],
    }
    jb = json.dumps(gltf).encode("utf-8")
    jb += b" " * ((-len(jb)) % 4)
    total = 12 + 8 + len(jb) + 8 + len(bin_data)
    glb = struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(jb), 0x4E4F534A) + jb + struct.pack("<II", len(bin_data), 0x004E4942) + bin_data
    vrm_file = tmp_path / "mini_hd.vrm"
    vrm_file.write_bytes(glb)

    dry = rep.repair_vrm_file_skin_alpha(vrm_file, dry_run=True)
    assert dry["ok"] is True and dry["changed"] is True and dry["images_repaired"] == 1

    res = rep.repair_vrm_file_skin_alpha(vrm_file, dry_run=False)
    assert res["ok"] is True and res["changed"] is True and res["images_repaired"] == 1

    # Re-lecture : 0% transparent, alphaMode OPAQUE, alphaCutoff supprimé
    out_bytes = vrm_file.read_bytes()
    out_jl = struct.unpack_from("<I", out_bytes, 12)[0]
    out_j = json.loads(out_bytes[20 : 20 + out_jl])
    out_bin = out_bytes[28 + out_jl :]
    mat0 = out_j["materials"][0]
    assert mat0["alphaMode"] == "OPAQUE" and "alphaCutoff" not in mat0
    bv0 = out_j["bufferViews"][0]
    out_im = np.asarray(Image.open(io.BytesIO(out_bin[bv0["byteOffset"] : bv0["byteOffset"] + bv0["byteLength"]])).convert("RGBA"))
    assert int(out_im[:, :, 3].min()) == 255
    assert float(out_im[32, 32, :3].mean()) > 180.0


def test_clean_painted_garments_with_face_ref() -> None:
    import numpy as np

    import repair_vrm_skin_alpha as rep

    # Visage clair avec bandeau sombre en bas (simule yeux/cils ignorés par percentile 50)
    face = np.full((64, 64, 4), (245, 224, 214, 255), dtype=np.uint8)
    face[50:, :, :3] = (20, 15, 18)
    ref = rep.extract_face_skin_rgb(face)
    assert ref is not None
    assert float(ref[0]) > 0.90 and float(ref[2]) > 0.78

    # Cas Void_Warlock (~55% marron/noir sur peau claire) -> nettoyé en peau claire
    body = np.full((64, 64, 4), (245, 224, 214, 255), dtype=np.uint8)
    body[16:52, 8:56, :3] = (72, 54, 46)
    cleaned, px = rep.clean_painted_garments_with_face_ref(body, ref)
    assert px > 1000
    assert int(cleaned[:, :, 3].min()) == 255
    assert float(cleaned[32, 32, 0]) > 200.0
    assert tuple(cleaned[2, 2, :3]) == (245, 224, 214)

    # Cas peau ébène homogène guidée par un visage ébène -> préservée (0 px touchés)
    dark_face = np.full((32, 32, 4), (82, 52, 38, 255), dtype=np.uint8)
    dark_ref = rep.extract_face_skin_rgb(dark_face)
    assert dark_ref is not None
    dark_body = np.full((32, 32, 4), (84, 54, 40, 255), dtype=np.uint8)
    same_dark, px_d = rep.clean_painted_garments_with_face_ref(dark_body, dark_ref)
    assert px_d == 0
    assert np.array_equal(same_dark, dark_body)

    # Cas corps intégral cyber (>85% différent du visage) -> ignoré par sécurité
    cyber = np.full((32, 32, 4), (15, 20, 45, 255), dtype=np.uint8)
    _, px_c = rep.clean_painted_garments_with_face_ref(cyber, ref)
    assert px_c == 0


def test_make_uniform_body_skin_rgba_and_wiring() -> None:
    import numpy as np

    import avatar_studio_manager as asm
    import blender_vrm_factory as factory
    import repair_vrm_skin_alpha as rep

    body = np.full((64, 64, 4), (180, 220, 250, 255), dtype=np.uint8)  # culotte bleu pastel
    body[40:, :, :3] = (20, 20, 25)  # bas noirs
    face_rgb = np.array([0.96, 0.88, 0.84], dtype=np.float32)

    uni, px = rep.make_uniform_body_skin_rgba(body, face_rgb)
    assert uni.shape == (64, 64, 4) and uni.dtype == np.uint8
    assert px == 64 * 64
    assert int(uni[:, :, 3].min()) == 255
    # Toutes les zones (culotte claire comme bas noirs) convergent vers la teinte visage
    assert abs(float(uni[:, :, 0].mean()) / 255.0 - 0.96) < 0.02
    assert abs(float(uni[:, :, 2].mean()) / 255.0 - 0.84) < 0.02
    assert float(uni[:, :, 0].std()) < 3.0

    assert "uniform_body_skin" in inspect.signature(factory.upgrade_vrm_anatomy).parameters
    assert asm.BlenderUpgradeAnatomyRequest(source_vrm="X.vrm").uniform_body_skin is False
    assert asm.BlenderUpgradeAnatomyRequest(source_vrm="X.vrm", uniform_body_skin=True).uniform_body_skin is True


def test_blender_anatomy_systems_pure_helpers() -> None:
    import avatar_studio_manager as asm
    import blender_anatomy_systems as bas
    import blender_vrm_factory as factory

    assert len(bas.ANAT_BODY_MORPH_NAMES) == 9
    assert len(bas.ANAT_GENITAL_MORPH_NAMES_F) == 7
    assert len(bas.ANAT_GENITAL_MORPH_NAMES_M) == 8
    assert "Anat_Anal_Body_Dilate" in bas.ANAT_BODY_MORPH_NAMES
    assert "Anat_Pelvic_Depth_Bulge" in bas.ANAT_BODY_MORPH_NAMES
    for name in ("Anat_Vaginal_Dilate", "Anat_Anal_Dilate", "Anat_Canal_Depth"):
        assert name in bas.ANAT_GENITAL_MORPH_NAMES_F
    for name in ("Anat_Anal_Dilate", "Anat_Phallus_Angle_Up", "Anat_Phallus_Angle_Down"):
        assert name in bas.ANAT_GENITAL_MORPH_NAMES_M

    # Conversion sRGB -> linéaire cohérente
    assert bas.srgb_to_linear(0.0) == 0.0
    assert abs(bas.srgb_to_linear(1.0) - 1.0) < 1e-6
    assert bas.srgb_to_linear(0.5) < 0.25

    lm = bas.compute_pelvic_landmarks(
        hips_pos=(0.0, 0.0, 0.90),
        thigh_l_pos=(0.08, 0.0, 0.88),
        thigh_r_pos=(-0.08, 0.0, 0.88),
        crotch_z=0.77,
        front_y=-0.09,
        back_y=0.09,
        forward_sign=-1.0,
    )
    assert abs(float(lm["hip_width"]) - 0.08) < 1e-6
    # Pour VRM 1.0 (forward=-Y), phallus/vulva sont devant (Y < 0) et anus derrière (Y > 0)
    assert lm["phallus_root"][1] < lm["crotch_center"][1] < lm["anus_pos"][1]
    assert lm["vulva_pos"][1] < lm["anus_pos"][1]

    assert "functional_anatomy" in inspect.signature(factory.upgrade_vrm_anatomy).parameters
    assert asm.BlenderUpgradeAnatomyRequest(source_vrm="X.vrm").functional_anatomy is False
    assert asm.BlenderUpgradeAnatomyRequest(source_vrm="X.vrm", functional_anatomy=True).functional_anatomy is True
