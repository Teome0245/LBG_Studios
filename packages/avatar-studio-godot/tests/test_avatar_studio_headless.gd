extends SceneTree
## Test headless CI — LBG Avatar & Choreo Studio 3D (Godot 4.6)

const VRM_PATH := "/home/lbg/projects/LBG_Studios/packages/compagnon-desktop/overlay/vrm/Compagnon.vrm"
const WAV_PATH := "/home/lbg/projects/LBG_Studios/tools/studio_content_engine/output/lia_tiktok_7710865158939102486/tiktok_master_stereo.wav"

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
	print("=== Test Headless LBG Avatar Studio Godot 4.6 ===")
	var host := Node3D.new()
	get_root().add_child(host)

	# 1. Test VrmRuntimeLoader
	var h := VrmRuntimeLoader.load_from_file(VRM_PATH)
	if h == null:
		_fail("Impossible de charger Compagnon.vrm")
		return
	host.add_child(h.root)

	print("Avatar chargé: %s | is_inside_tree=%s | os mappés=%d | face_meshes=%d | hair_mats=%d | body_mats=%d" % [
		h.filename, h.skeleton.is_inside_tree(), h.bones.size(), h.face_meshes.size(), h.hair_materials.size(), h.body_materials.size()
	])
	if not h.skeleton.is_inside_tree():
		_fail("Skeleton3D pas dans SceneTree !")
		return
	if h.bones.size() < 18:
		_fail("Trop peu d'os mappés: %d" % h.bones.size())
		return
	if h.face_meshes.size() < 1:
		_fail("Aucun mesh blendshapes visage trouvé")
		return
	if h.mic_node == null:
		_fail("CyberMic3D absent de main droite")
		return
	if h.body_materials.is_empty():
		_fail("Aucun matériau corps collecté pour CAS")
		return

	# Vérifier qu'aucun matériau du micro (CyberMic3D) ne pollue body_materials
	var mic_mats: Array = []
	for mc in h.mic_node.find_children("*", "MeshInstance3D", true, false):
		var mi := mc as MeshInstance3D
		if mi.material_override != null:
			mic_mats.append(mi.material_override)
	for bm in h.body_materials:
		if mic_mats.has(bm):
			_fail("Matériau du micro trouvé dans body_materials !")
			return

	# 2. Test GroundedIKAnimator sur Beat 1 (t=0.316 -> talon D levé, G au sol) & Beat 2 (t=0.948 -> talon G levé, D au sol)
	var anim := GroundedIKAnimator.new()
	anim.active_pose = "aeysaSinging"

	var l_foot_idx: int = h.bones["leftFoot"]
	var r_foot_idx: int = h.bones["rightFoot"]
	var foot_len := 0.135
	var expected_heel := 0.54

	# Beat 1 : s = +1 -> heel_l = 0, heel_r = 0.54
	anim.apply(h, 0.316, 0.65, "diva")
	var lw1 := h.skeleton.global_transform * h.skeleton.get_bone_global_pose(l_foot_idx).origin
	var rw1 := h.skeleton.global_transform * h.skeleton.get_bone_global_pose(r_foot_idx).origin
	var exp_l1 := Vector3(0.185, h.rest_ankle_y_l, 0.015)
	var exp_r1 := Vector3(-0.185 - foot_len * (1.0 - cos(expected_heel)) * 0.20, h.rest_ankle_y_r + foot_len * sin(expected_heel), -0.015 + foot_len * (1.0 - cos(expected_heel)) * 0.97)
	var err_l1 := lw1.distance_to(exp_l1)
	var err_r1 := rw1.distance_to(exp_r1)
	print("Beat 1 (t=0.316): L=%s exp=%s (err=%.4fm) | R=%s exp=%s (err=%.4fm)" % [lw1, exp_l1, err_l1, rw1, exp_r1, err_r1])
	if err_l1 > 0.025 or err_r1 > 0.025:
		_fail("Écart IK Beat 1 trop grand: err_l=%.4fm, err_r=%.4fm" % [err_l1, err_r1])
		return

	# Beat 2 : s = -1 -> heel_l = 0.54, heel_r = 0
	anim.apply(h, 0.9475789, 0.70, "climax")
	var lw2 := h.skeleton.global_transform * h.skeleton.get_bone_global_pose(l_foot_idx).origin
	var rw2 := h.skeleton.global_transform * h.skeleton.get_bone_global_pose(r_foot_idx).origin
	var exp_l2 := Vector3(0.185 + foot_len * (1.0 - cos(expected_heel)) * 0.20, h.rest_ankle_y_l + foot_len * sin(expected_heel), 0.015 + foot_len * (1.0 - cos(expected_heel)) * 0.97)
	var exp_r2 := Vector3(-0.185, h.rest_ankle_y_r, -0.015)
	var err_l2 := lw2.distance_to(exp_l2)
	var err_r2 := rw2.distance_to(exp_r2)
	print("Beat 2 (t=0.948): L=%s (err=%.4fm) | R=%s (err=%.4fm)" % [lw2, err_l2, rw2, err_r2])
	if err_l2 > 0.025 or err_r2 > 0.025:
		_fail("Écart IK Beat 2 trop grand: err_l=%.4fm, err_r=%.4fm" % [err_l2, err_r2])
		return

	# 2b. Test teintes + luminosité CAS (VrmRuntimeLoader)
	h.set_hair_tint(Color(0.9, 0.6, 0.8), 1.30)
	h.set_outfit_tint(Color(0.8, 0.85, 1.0), 0.80)
	h.set_hair_tint(Color.WHITE, 1.0)
	h.set_outfit_tint(Color.WHITE, 1.0)

	# 3. Test StageSetBuilder sur les 8 décors (4 scéniques + 4 Villa/Lounge/Biblio/Studio)
	var stage_parent := Node3D.new()
	host.add_child(stage_parent)
	var stages := [
		"cyber_viking", "tech_stage", "cyber_concert", "mmo_bridge",
		"villa_terrace", "lounge_suite", "library_candle", "classroom_studio",
	]
	for st in stages:
		var rig := StageSetBuilder.build_stage(stage_parent, st)
		if rig == null or rig.root == null:
			_fail("Échec StageSetBuilder pour %s" % st)
			return
		rig.update(1.5, 0.6)
	print("StageSetBuilder : %d/%d décors validés OK" % [stages.size(), stages.size()])

	# 4. Test multi-VRM (VRM 0.x Aurora / Anna / Greeny + marche + déplacement plateau)
	var vrm_dir := "/home/lbg/projects/LBG_Studios/tools/studio_content_engine/assets/avatars"
	for extra_fn in ["Aurora.vrm", "Anna.vrm", "Greeny.vrm"]:
		var full_p := vrm_dir.path_join(extra_fn)
		if not FileAccess.file_exists(full_p):
			continue
		var slot := Node3D.new()
		slot.position = Vector3(1.4, 0.0, -0.8)
		slot.rotation_degrees.y = 35.0
		host.add_child(slot)
		var eh := VrmRuntimeLoader.load_from_file(full_p)
		if eh == null:
			_fail("Échec chargement VRM 0.x: " + extra_fn)
			return
		slot.add_child(eh.root)
		if eh.bones.size() < 18:
			_fail("%s : trop peu d'os mappés (%d)" % [extra_fn, eh.bones.size()])
			return
		if not eh.is_vrm0_flipped:
			_fail("%s : devrait être détecté VRM 0.x retourné face caméra" % extra_fn)
			return
		anim.active_pose = "idle"
		anim.apply(eh, 0.5, 0.1, "neutral")
		var lu_y := (eh.skeleton.global_transform * eh.skeleton.get_bone_global_pose(eh.bones["leftUpperArm"]).origin).y
		var lh_y := (eh.skeleton.global_transform * eh.skeleton.get_bone_global_pose(eh.bones["leftHand"]).origin).y
		var ru_y := (eh.skeleton.global_transform * eh.skeleton.get_bone_global_pose(eh.bones["rightUpperArm"]).origin).y
		var rh_y := (eh.skeleton.global_transform * eh.skeleton.get_bone_global_pose(eh.bones["rightHand"]).origin).y
		print("VRM 0.x %s : os=%d flipped=%s L(arm=%.2f -> hand=%.2f) R(arm=%.2f -> hand=%.2f)" % [
			extra_fn, eh.bones.size(), eh.is_vrm0_flipped, lu_y, lh_y, ru_y, rh_y
		])
		if lh_y >= lu_y - 0.20 or rh_y >= ru_y - 0.20:
			_fail("%s : bras non baissés en idle (L: %.2f->%.2f, R: %.2f->%.2f)" % [extra_fn, lu_y, lh_y, ru_y, rh_y])
			return
		anim.active_pose = "walk"
		anim.apply(eh, 0.72, 0.2, "neutral")
		var walk_lf_y := (eh.skeleton.global_transform * eh.skeleton.get_bone_global_pose(eh.bones["leftFoot"]).origin).y
		var walk_rf_y := (eh.skeleton.global_transform * eh.skeleton.get_bone_global_pose(eh.bones["rightFoot"]).origin).y
		if walk_lf_y < eh.rest_ankle_y_l - 0.035 or walk_rf_y < eh.rest_ankle_y_r - 0.035:
			_fail("%s : pied sous le sol en marche IK (L=%.3f R=%.3f)" % [extra_fn, walk_lf_y, walk_rf_y])
			return
		slot.free()

	# 5. Test StudioApiClient WAV parser si fichier présent
	if FileAccess.file_exists(WAV_PATH):
		var bytes := FileAccess.get_file_as_bytes(WAV_PATH)
		var wav := StudioApiClient.parse_wav_bytes(bytes)
		if wav == null or wav.data.is_empty():
			_fail("Échec parse_wav_bytes sur %s" % WAV_PATH)
			return
		print("StudioApiClient WAV OK : rate=%d Hz stereo=%s bytes=%d" % [wav.mix_rate, wav.stereo, wav.data.size()])

	# 6. Test StudioRemoteServer + API pilotage scène 3D (StudioMain)
	var RemoteSrv := preload("res://scripts/studio_remote_server.gd")
	var srv = RemoteSrv.new()
	host.add_child(srv)
	var started: bool = srv.start_server(18799)
	if not started or not srv.is_listening():
		_fail("StudioRemoteServer n'a pas pu écouter sur 18799")
		return
	srv.stop_server()

	var studio_scene: PackedScene = load("res://scenes/studio_main.tscn")
	if studio_scene == null:
		_fail("Impossible de charger res://scenes/studio_main.tscn")
		return
	var studio := studio_scene.instantiate()
	studio.set("_control_enabled", false)
	get_root().add_child(studio)
	var batch_res: Dictionary = studio.apply_remote_command({
		"action": "batch",
		"steps": [
			{"action": "set_stage", "stage": "villa_terrace"},
			{"action": "set_transform", "x": 1.25, "z": -0.6, "yaw_deg": 42.0},
			{"action": "set_pose", "pose": "walk"},
			{"action": "set_expression", "expression": "idol"},
			{"action": "place_camera", "name": "CAM TEST", "pos": [0.0, 1.5, 3.2], "target": [1.25, 1.0, -0.6], "activate": true},
			{"action": "add_actor", "avatar": "Compagnon.vrm", "x": -1.1, "z": 0.4, "yaw_deg": -25.0, "pose": "idle", "name": "Acteur 2"},
			{"action": "select_actor", "index": 0},
			{"action": "spawn_prop", "source": "builtin:armchair", "name": "Fauteuil 1", "x": 2.0, "y": 0.0, "z": 1.0, "yaw_deg": -35.0, "scale": 1.0},
			{"action": "transform_prop", "index": 0, "x": 2.4, "y": 0.0, "z": 0.8, "yaw_deg": -40.0, "scale": 1.05},
			{"action": "sit_on_prop", "prop_index": 0, "actor_index": 0},
			{"action": "set_lighting", "key_energy": 1.85, "ambient_energy": 0.62, "key_color": "#ffe4cc"},
		]
	})
	if not bool(batch_res.get("ok", false)):
		_fail("Échec batch apply_remote_command: " + str(batch_res))
		return
	var st_remote: Dictionary = studio.get_remote_state()
	if String(st_remote.get("stage", "")) != "villa_terrace":
		_fail("Stage distant attendu villa_terrace, reçu: " + str(st_remote.get("stage")))
		return
	if String(st_remote.get("pose", "")) != "sit":
		_fail("Pose attendue sit après sit_on_prop, reçu: " + str(st_remote.get("pose")))
		return
	var lg_st: Dictionary = st_remote.get("lighting", {})
	if absf(float(lg_st.get("key_energy", 0.0)) - 1.85) > 0.02:
		_fail("Lighting key_energy inattendu: " + str(lg_st))
		return
	var cam_st: Dictionary = st_remote.get("camera", {})
	if int(cam_st.get("active_placed_cam_idx", -1)) != 0:
		_fail("Caméra posée non activée: " + str(cam_st))
		return
	var actors_st: Array = st_remote.get("actors", [])
	if actors_st.size() != 2:
		_fail("Attendu 2 acteurs, reçu: %d" % actors_st.size())
		return
	var props_st: Array = st_remote.get("props", [])
	if props_st.size() != 1 or absf(float(props_st[0].get("x", 0.0)) - 2.4) > 0.01:
		_fail("Prop inattendu: " + str(props_st))
		return
	var sb_res: Dictionary = studio.apply_remote_command({
		"action": "load_storyboard",
		"stage": "lounge_suite",
		"shots": [
			{"start": 0.0, "end": 2.0, "cam_preset": "shot1_34", "actor_idx": 0, "from_pos": [-1.0, 0.5], "to_pos": [0.5, 0.5], "pose": "walk"},
			{"start": 2.0, "end": 4.0, "cam_preset": "bust", "actor_idx": 0, "pose": "idolPose", "expression": "idol"},
		]
	})
	if not bool(sb_res.get("ok", false)) or int(sb_res.get("shots_count", 0)) != 2:
		_fail("Échec load_storyboard: " + str(sb_res))
		return
	var cp_res: Dictionary = studio.apply_remote_command({"action": "reload_custom_poses"})
	if not bool(cp_res.get("ok", false)) or int(cp_res.get("custom_poses_count", 0)) < 1:
		_fail("Échec reload_custom_poses: " + str(cp_res))
		return
	var set_cp: Dictionary = studio.apply_remote_command({"action": "set_pose", "pose": "custom_studio_wave"})
	if not bool(set_cp.get("ok", false)):
		_fail("Échec set_pose custom_studio_wave: " + str(set_cp))
		return
	studio.free()
	print("StudioRemoteServer + Multi-acteurs (2) + Props + Sit + Lighting + Storyboard + CustomPoses JSON OK")

	# Nettoyage mémoire propre (zéro RID leak)
	host.free()
	print("PASS: LBG Avatar Studio Godot 4.6 headless OK")
	quit(0)
