extends SceneTree
## Test headless Lot 3 — CAS v2 (AvatarMorphController + WardrobeManager)

const VRM_PATH := "/home/lbg/projects/LBG_Studios/packages/compagnon-desktop/overlay/vrm/Compagnon.vrm"
const TMP_PROFILE_DIR := "/tmp/lbg_test_cas_v2"

const _MorphCtrl := preload("res://scripts/avatar_morph_controller.gd")
const _WardrobeMgr := preload("res://scripts/wardrobe_manager.gd")

var _ran: bool = false


func _fail(msg: String) -> void:
	push_error("[FAIL] " + msg)
	printerr("[FAIL] " + msg)
	quit(1)


func _process(_delta: float) -> bool:
	if _ran:
		return false
	_ran = true
	_run_all()
	return false


func _run_all() -> void:
	print("=== Test Headless Lot 3 — CAS v2 Morphs & Wardrobe ===")
	var host := Node3D.new()
	get_root().add_child(host)

	var h: VrmRuntimeLoader.AvatarHandle = VrmRuntimeLoader.load_from_file(VRM_PATH)
	if h == null:
		_fail("Impossible de charger Compagnon.vrm")
		return
	host.add_child(h.root)

	# 1. AvatarMorphController : list_morphs + set_morphs bornage + persistance
	var mc := _MorphCtrl.new()
	var listed: Dictionary = mc.list_morphs(h)
	var bshapes: Array = listed.get("blendshapes", [])
	if bshapes.is_empty():
		_fail("Aucun blendshape listé sur Compagnon.vrm")
		return
	var first_bs: String = String(bshapes[0])
	var m_res: Dictionary = mc.set_morphs("1", h, {first_bs: 0.75}, {"head": 2.5, "hips": 0.2, "leftFoot": 1.3})
	if not bool(m_res.get("ok", false)):
		_fail("set_morphs a échoué: %s" % str(m_res))
		return
	var sc_applied: Dictionary = m_res.get("bone_scales", {})
	if absf(float(sc_applied.get("head", 0.0)) - 1.25) > 0.001 or absf(float(sc_applied.get("hips", 0.0)) - 0.80) > 0.001:
		_fail("Bornage bone_scales invalide: %s" % str(sc_applied))
		return
	var ignored: Array = m_res.get("ignored_bones", [])
	if not ignored.has("leftFoot"):
		_fail("leftFoot aurait dû être ignoré pour protéger l'IK: %s" % str(ignored))
		return
	h.skeleton.reset_bone_poses()
	mc.apply_persistent_scales("1", h)
	var head_sc: Vector3 = h.skeleton.get_bone_pose_scale(int(h.bones["head"]))
	if absf(head_sc.x - 1.25) > 0.001:
		_fail("apply_persistent_scales n'a pas restauré head=1.25: %s" % str(head_sc))
		return
	print("[+] AvatarMorphController validé (%d blendshapes, bornage & persistance OK)" % bshapes.size())

	# 2. WardrobeManager : equip / replace / unequip + set_material_params
	var wm := _WardrobeMgr.new()
	var eq1: Dictionary = wm.equip_item("1", h, "head", "builtin:glasses", Vector3(0.0, 0.01, 0.0), Vector3.ZERO, 1.0)
	if not bool(eq1.get("ok", false)):
		_fail("equip_item glasses échoué: %s" % str(eq1))
		return
	var eq2: Dictionary = wm.equip_item("1", h, "head", "builtin:crown", Vector3.ZERO, Vector3.ZERO, 1.1)
	if not bool(eq2.get("ok", false)):
		_fail("equip_item crown remplacement échoué")
		return
	var mat_res: Dictionary = wm.set_material_params("1", h, "hair", {
		"albedo_color": "#22ccff",
		"roughness": 0.25,
		"metallic": 0.60,
		"emission_energy": 1.4,
	})
	if not bool(mat_res.get("ok", false)) or int(mat_res.get("materials_updated", 0)) < 1:
		_fail("set_material_params hair échoué: %s" % str(mat_res))
		return
	print("[+] WardrobeManager equip + materials PBR validés")

	# 3. Save / Reset / Load aller-retour CAS v2 JSON
	var saved: Dictionary = wm.save_avatar_profile("1", h, mc, "test_v2", TMP_PROFILE_DIR)
	if not bool(saved.get("ok", false)):
		_fail("save_avatar_profile échoué: %s" % str(saved))
		return
	mc.reset_morphs("1", h)
	wm.unequip_item("1", "head")
	var loaded: Dictionary = wm.load_avatar_profile("1", h, mc, "test_v2", TMP_PROFILE_DIR)
	if not bool(loaded.get("ok", false)):
		_fail("load_avatar_profile échoué: %s" % str(loaded))
		return
	var restored_morphs: Dictionary = mc.get_actor_morphs("1")
	var r_scales: Dictionary = restored_morphs.get("bone_scales", {})
	var r_wardrobe: Dictionary = wm.get_actor_wardrobe("1")
	var r_eq: Dictionary = r_wardrobe.get("equipped", {})
	if absf(float(r_scales.get("head", 0.0)) - 1.25) > 0.001 or not r_eq.has("head"):
		_fail("Restauration profil CAS v2 incomplète: morphs=%s eq=%s" % [str(r_scales), str(r_eq)])
		return
	var saved_path: String = String(saved.get("path", ""))
	if FileAccess.file_exists(saved_path):
		DirAccess.remove_absolute(saved_path)
	print("[+] Profil CAS v2 save/load aller-retour validé")

	# 4. Garde-robe modulaire Lia (O-LIA-WARDROBE)
	var presets_res: Dictionary = wm.list_wardrobe_presets()
	var presets_map: Dictionary = presets_res.get("presets", {})
	if not bool(presets_res.get("ok", false)) or presets_map.size() < 4:
		_fail("list_wardrobe_presets invalide: %s" % str(presets_res))
		return
	for expected_preset in ["android_raw", "techwear_cyber", "studio_engineer", "stealth_night"]:
		if not presets_map.has(expected_preset):
			_fail("Preset manquant: " + expected_preset)
			return

	var techwear_kinds: Array[String] = [
		"builtin:cyber_visor",
		"builtin:tech_collar",
		"builtin:shoulder_rig",
		"builtin:holo_wrist",
		"builtin:utility_belt",
		"builtin:studio_headset",
	]
	for kind in techwear_kinds:
		var acc: Node3D = _WardrobeMgr._build_builtin_accessory(kind)
		if acc == null:
			_fail("Accessoire null pour " + kind)
			return
		var meshes: Array[Node] = acc.find_children("*", "MeshInstance3D", true, false)
		acc.queue_free()
		if meshes.is_empty():
			_fail("Aucun MeshInstance3D pour " + kind)
			return

	var ap_tech: Dictionary = wm.apply_wardrobe_preset("lia", h, "techwear_cyber")
	var tech_slots: Array = ap_tech.get("equipped_slots", [])
	if not bool(ap_tech.get("ok", false)) or tech_slots.size() != 4:
		_fail("apply_wardrobe_preset techwear_cyber invalide: %s" % str(ap_tech))
		return

	var ap_raw: Dictionary = wm.apply_wardrobe_preset("lia", h, "android_raw")
	var raw_slots: Array = ap_raw.get("equipped_slots", [])
	if not bool(ap_raw.get("ok", false)) or not raw_slots.is_empty():
		_fail("apply_wardrobe_preset android_raw invalide: %s" % str(ap_raw))
		return

	var ap_bad: Dictionary = wm.apply_wardrobe_preset("lia", h, "inexistant")
	if bool(ap_bad.get("ok", true)):
		_fail("Preset inconnu aurait dû échouer: %s" % str(ap_bad))
		return
	print("[+] Garde-robe modulaire Lia (6 pièces techwear + 4 presets) validée")

	# 5. Catégorisation morphs anatomiques & SpringBoneSolver sur os secondaires breast_l/breast_r
	var cats_dict: Dictionary = listed.get("categories", {})
	if not (cats_dict is Dictionary) or not cats_dict.has("breast") or not cats_dict.has("anatomy"):
		_fail("list_morphs devrait exposer categories anatomiques: %s" % str(cats_dict.keys()))
		return
	if _MorphCtrl.categorize_blendshape("Body_Bust_Incr") != "breast":
		_fail("categorize_blendshape(Body_Bust_Incr) != breast")
		return
	if _MorphCtrl.categorize_blendshape("Body_Waist_Incr") != "torso":
		_fail("categorize_blendshape(Body_Waist_Incr) != torso")
		return
	if _MorphCtrl.categorize_blendshape("Body_Buttocks_Incr") != "hips_buttocks":
		_fail("categorize_blendshape(Body_Buttocks_Incr) != hips_buttocks")
		return
	if _MorphCtrl.categorize_blendshape("Body_PelvisBulge_Incr") != "stomach_pelvis":
		_fail("categorize_blendshape(Body_PelvisBulge_Incr) != stomach_pelvis")
		return
	if _MorphCtrl.categorize_blendshape("Body_GenitalLength_Incr") != "anatomy":
		_fail("categorize_blendshape(Body_GenitalLength_Incr) != anatomy")
		return
	if _MorphCtrl.categorize_blendshape("Fcl_MTH_A") != "face":
		_fail("categorize_blendshape(Fcl_MTH_A) != face")
		return

	var test_skel := Skeleton3D.new()
	host.add_child(test_skel)
	var b_hips: int = test_skel.add_bone("hips")
	var b_chest: int = test_skel.add_bone("chest")
	test_skel.set_bone_parent(b_chest, b_hips)
	var b_bl: int = test_skel.add_bone("breast_l")
	test_skel.set_bone_parent(b_bl, b_chest)
	var b_br: int = test_skel.add_bone("breast_r")
	test_skel.set_bone_parent(b_br, b_chest)

	var sbs := preload("res://scripts/spring_bone_solver.gd").new()
	var discovered: Array[int] = sbs.discover_secondary_bones(test_skel, [])
	if discovered.size() != 2 or not discovered.has(b_bl) or not discovered.has(b_br):
		_fail("discover_secondary_bones invalide: attendu [%d, %d], reçu %s" % [b_bl, b_br, str(discovered)])
		return
	if discovered.has(b_hips) or discovered.has(b_chest):
		_fail("hips ou chest ne doivent pas être classés comme os secondaires")
		return
	test_skel.queue_free()
	print("[+] Catégorisation morphs anatomiques + SpringBoneSolver (breast_l/breast_r) validés")

	print("PASS: Lot 3 CAS v2 Morphs & Wardrobe OK")
	quit(0)
