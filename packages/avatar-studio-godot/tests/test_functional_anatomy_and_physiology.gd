extends SceneTree
## Test headless complet du système anatomique génital & digestif fonctionnel :
## - Charge Base_FemNeutre_AnatHD.vrm et Base_MascNeutre_AnatHD.vrm
## - Vérifie orientation VRM 1.0, morphs Anat_* digestifs & génitaux, skin_surfs >= 3, spring bones sans NaN
## - Vérifie le cycle complet : ingestion -> déglutition gorge -> transfert estomac/transit -> vidange anale + arousal

const _Physio := preload("res://scripts/avatar_physiology_controller.gd")
const _Morph := preload("res://scripts/avatar_morph_controller.gd")
const _Skin := preload("res://scripts/skin_shader_manager.gd")
const _Spring := preload("res://scripts/spring_bone_solver.gd")

var _ran: bool = false


func _process(_d: float) -> bool:
	if _ran:
		return false
	_ran = true
	_run_all()
	return false


func _find_bs(h: VrmRuntimeLoader.AvatarHandle, bname: String) -> float:
	for mi in h.morph_meshes:
		if mi != null and mi.mesh is ArrayMesh:
			var idx: int = mi.find_blend_shape_by_name(bname)
			if idx >= 0:
				return mi.get_blend_shape_value(idx)
	return -1.0


func _check_model(path: String, label: String, gen_morph: String) -> bool:
	var h: VrmRuntimeLoader.AvatarHandle = VrmRuntimeLoader.load_from_file(path)
	if h == null:
		printerr("[FAIL] load failed: ", path)
		return false
	root.add_child(h.root)

	if h.is_vrm0_flipped:
		printerr("[FAIL] flipped on ", label)
		return false

	var mc := _Morph.new()
	var info: Dictionary = mc.list_morphs(h)
	var cats: Dictionary = info.get("categories", {})
	var dig_list: Array = cats.get("digestive", [])
	var anat_list: Array = cats.get("anatomy", [])

	var sm := _Skin.new()
	var sr: Dictionary = sm.set_skin_shader(label, h, true, "realistic_warm")
	var skin_surfs: int = int(sr.get("surfaces_updated", 0))

	var sp := _Spring.new()
	var bids: Array[int] = sp.discover_secondary_bones(h.skeleton) if h.skeleton != null else []
	var reg_n: int = sp.register_actor_bones(label, h.skeleton, bids) if h.skeleton != null else 0
	for i in range(60):
		sp.step_actor(label, h, 1.0 / 60.0, float(i) / 60.0)
	var nan_found := false
	if h.skeleton != null:
		for bi in range(h.skeleton.get_bone_count()):
			var q: Quaternion = h.skeleton.get_bone_pose_rotation(bi)
			if is_nan(q.x) or is_nan(q.y) or is_nan(q.z) or is_nan(q.w):
				nan_found = true
				break

	var ph := _Physio.new()
	ph.trigger_ingest(label, 0.7)
	# Déglutition gorge active à t = 0.5s
	for _i in range(5):
		ph.step_actor(label, h, 0.1)
	var throat_mid: float = _find_bs(h, "Anat_Throat_Swallow")
	var stomach_mid: float = _find_bs(h, "Anat_Stomach_Full")

	# Digestion -> transit (15 secondes simulées)
	for _i in range(150):
		ph.step_actor(label, h, 0.1)
	var bowel_after: float = float(ph.get_actor_state(label).get("bowel_load", 0.0))

	# Élimination / vidange anale
	ph.trigger_eliminate(label)
	for _i in range(12):
		ph.step_actor(label, h, 0.1)
	var anal_mid: float = _find_bs(h, "Anat_Anal_Open")
	var sph_mid: float = _find_bs(h, "Anat_Anal_Sphincter_Open")
	for _i in range(20):
		ph.step_actor(label, h, 0.1)
	var bowel_end: float = float(ph.get_actor_state(label).get("bowel_load", -1.0))

	# Arousal / réponse génitale
	ph.set_state(label, {"arousal": 0.9})
	ph.step_actor(label, h, 0.05)
	var gen_val: float = _find_bs(h, gen_morph)

	# Non-écrasement d'un blendshape manuel
	ph.set_state(label, {"arousal": 0.0, "pelvic_open": 0.0, "anal_open": 0.0, "vaginal_dilate": 0.0, "anal_dilate": 0.0, "canal_depth": 0.0})
	ph.step_actor(label, h, 0.05, {"Anat_Anal_Open": 0.77})
	var manual_kept: float = _find_bs(h, "Anat_Anal_Open")

	# Nouveaux morphs dilatation / profondeur / rythme + contact 3D
	ph.set_state(label, {"anal_dilate": 0.85, "vaginal_dilate": 0.8, "canal_depth": 0.75, "rhythm_bpm": 60.0, "rhythm_target": "both"})
	for _i in range(5):
		ph.step_actor(label, h, 0.1)
	var anal_dil_val: float = _find_bs(h, "Anat_Anal_Dilate")
	var anal_body_dil_val: float = _find_bs(h, "Anat_Anal_Body_Dilate")
	var vag_dil_val: float = _find_bs(h, "Anat_Vaginal_Dilate")
	var canal_depth_val: float = _find_bs(h, "Anat_Canal_Depth")
	var contact_res: Dictionary = ph.compute_orifice_contact(h, Vector3(0.0, 0.80, 0.0), "vaginal", 0.5)
	var contact_prox: float = float(contact_res.get("proximity", -1.0))

	print("[ANAT] ", label,
		" | morph_meshes=", h.morph_meshes.size(),
		" | dig=", dig_list.size(),
		" | anat=", anat_list.size(),
		" | skin_surfs=", skin_surfs,
		" | spring=", reg_n,
		" | nan=", nan_found,
		" | throat=", throat_mid,
		" | stomach=", stomach_mid,
		" | bowel=", bowel_after, "->", bowel_end,
		" | anal=", anal_mid, "/", sph_mid,
		" | ", gen_morph, "=", gen_val,
		" | manual_kept=", manual_kept,
		" | anal_dil=", anal_dil_val, "/", anal_body_dil_val,
		" | vag_dil=", vag_dil_val,
		" | depth=", canal_depth_val,
		" | contact=", contact_prox)

	sm.set_skin_shader(label, h, false, "realistic_warm")
	sp.reset_actor(label)
	h.root.queue_free()

	if h.morph_meshes.size() < 2 or dig_list.size() < 5 or anat_list.size() < 3:
		printerr("[FAIL] morph categories incomplete on ", label)
		return false
	if skin_surfs < 3 or reg_n < 4 or nan_found:
		printerr("[FAIL] skin/spring invalid on ", label)
		return false
	if throat_mid < 0.5 or stomach_mid < 0.5 or bowel_after < 0.4:
		printerr("[FAIL] ingestion/digestion cycle failed on ", label)
		return false
	if anal_mid < 0.5 or sph_mid < 0.5 or bowel_end > 0.05:
		printerr("[FAIL] elimination cycle failed on ", label)
		return false
	if gen_val < 0.8:
		printerr("[FAIL] arousal genital morph failed on ", label)
		return false
	if manual_kept < 0.75:
		printerr("[FAIL] manual blendshape was overwritten on ", label, ": ", manual_kept)
		return false
	if anal_dil_val < 0.2 or anal_body_dil_val < 0.2:
		printerr("[FAIL] anal dilate morphs failed on ", label)
		return false
	if gen_morph == "Anat_Vulva_Swelling" and (vag_dil_val < 0.2 or canal_depth_val < 0.2):
		printerr("[FAIL] vaginal dilate / canal depth failed on ", label)
		return false
	if contact_prox < 0.0 or contact_prox > 1.0:
		printerr("[FAIL] compute_orifice_contact out of range on ", label)
		return false
	return true


func _run_all() -> void:
	var ok_f := _check_model(
		"/home/lbg/projects/LBG_Studios/tools/studio_content_engine/assets/avatars/Base_FemNeutre_AnatHD.vrm",
		"FemAnat",
		"Anat_Vulva_Swelling"
	)
	var ok_m := _check_model(
		"/home/lbg/projects/LBG_Studios/tools/studio_content_engine/assets/avatars/Base_MascNeutre_AnatHD.vrm",
		"MascAnat",
		"Anat_Phallus_Erect"
	)
	if not (ok_f and ok_m):
		quit(1)
		return
	print("[PASS] test_functional_anatomy_and_physiology")
	quit(0)
