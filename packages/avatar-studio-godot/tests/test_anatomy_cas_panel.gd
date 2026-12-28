extends SceneTree
## Test headless du panneau modulaire AnatomyCasPanel :
## - introspection des 18 shape keys Body_* sur Base_FemNeutre_StudioHD.vrm
## - propagation slider UI -> AvatarMorphController -> MeshInstance3D
## - Reset Body_* et bascule/restauration SkinShaderManager (bronze_sun)
## - gestion propre d'un avatar null

const TEST_VRM := "/home/lbg/projects/LBG_Studios/tools/studio_content_engine/assets/avatars/Base_FemNeutre_StudioHD.vrm"


var _ran: bool = false


func _process(_delta: float) -> bool:
	if _ran:
		return false
	_ran = true
	_run_all()
	return false


func _run_all() -> void:
	var morph_ctrl := preload("res://scripts/avatar_morph_controller.gd").new()
	var skin_mgr := preload("res://scripts/skin_shader_manager.gd").new()
	var panel := AnatomyCasPanel.new()
	root.add_child(panel)
	panel.setup(morph_ctrl, skin_mgr)

	var h: VrmRuntimeLoader.AvatarHandle = VrmRuntimeLoader.load_from_file(TEST_VRM)
	if h == null:
		printerr("[FAIL] Impossible de charger ", TEST_VRM)
		quit(1)
		return
	root.add_child(h.root)

	panel.refresh_for_actor("1", h)
	var scount: int = panel.get_slider_count()
	print("[TEST] sliders Body_* = ", scount)
	if scount != 18:
		printerr("[FAIL] Attendu 18 sliders Body_*, obtenu ", scount)
		quit(1)
		return

	if not panel.set_body_morph_from_ui("Body_Bust_Incr", 0.75):
		printerr("[FAIL] set_body_morph_from_ui(Body_Bust_Incr) a echoue")
		quit(1)
		return
	var saved_val: float = float(morph_ctrl.get_actor_morphs("1").get("blendshapes", {}).get("Body_Bust_Incr", -1.0))
	var mesh_val: float = -1.0
	for mi in h.morph_meshes:
		if mi != null and mi.mesh is ArrayMesh:
			var idx: int = mi.find_blend_shape_by_name("Body_Bust_Incr")
			if idx >= 0:
				mesh_val = mi.get_blend_shape_value(idx)
				break
	print("[TEST] Body_Bust_Incr saved=", saved_val, " mesh=", mesh_val)
	if absf(saved_val - 0.75) > 0.01 or absf(mesh_val - 0.75) > 0.01:
		printerr("[FAIL] Valeur morph Body_Bust_Incr incorrecte")
		quit(1)
		return

	panel.reset_body_morphs()
	var after_reset: float = float(morph_ctrl.get_actor_morphs("1").get("blendshapes", {}).get("Body_Bust_Incr", -1.0))
	print("[TEST] Body_Bust_Incr after reset=", after_reset)
	if absf(after_reset) > 0.001:
		printerr("[FAIL] Reset morphs n'a pas remis Body_Bust_Incr a 0")
		quit(1)
		return

	var res_on: Dictionary = panel.set_skin_preset_from_ui(true, "bronze_sun")
	print("[TEST] skin shader ON: ", res_on)
	if not bool(res_on.get("ok", false)) or int(res_on.get("surfaces_updated", 0)) < 2:
		printerr("[FAIL] Activation skin shader bronze_sun invalide")
		quit(1)
		return
	var first_entry: Dictionary = h.skin_surface_targets[0]
	var first_mi: MeshInstance3D = first_entry.get("mesh") as MeshInstance3D
	var first_surf: int = int(first_entry.get("surface", 0))
	if not (first_mi.get_surface_override_material(first_surf) is ShaderMaterial):
		printerr("[FAIL] ShaderMaterial non applique sur la surface peau")
		quit(1)
		return

	var res_off: Dictionary = panel.set_skin_preset_from_ui(false, "bronze_sun")
	print("[TEST] skin shader OFF: ", res_off)
	if not bool(res_off.get("ok", false)):
		printerr("[FAIL] Desactivation skin shader invalide")
		quit(1)
		return
	if not (first_mi.get_surface_override_material(first_surf) is StandardMaterial3D):
		printerr("[FAIL] StandardMaterial3D non restaure")
		quit(1)
		return

	# Test Peau Corps Unie (corps sans albedo_texture, visage intact)
	var u_on: Dictionary = panel.set_uniform_body_from_ui(true)
	print("[TEST] uniform body ON: ", u_on)
	if not bool(u_on.get("ok", false)) or int(u_on.get("surfaces_updated", 0)) < 1:
		printerr("[FAIL] Activation peau corps unie invalide")
		quit(1)
		return
	var saw_body_uni := false
	var saw_face_tex := false
	for entry in h.skin_surface_targets:
		var mi_e: MeshInstance3D = entry.get("mesh") as MeshInstance3D
		var sf_e: int = int(entry.get("surface", 0))
		var nm_e: String = String(entry.get("name", "")).to_lower()
		var ov_m: StandardMaterial3D = mi_e.get_surface_override_material(sf_e) as StandardMaterial3D
		if nm_e.contains("face"):
			if ov_m == null or ov_m.albedo_texture != null:
				saw_face_tex = true
		elif ov_m != null and ov_m.albedo_texture == null:
			saw_body_uni = true
	if not saw_body_uni or not saw_face_tex:
		printerr("[FAIL] Attendu corps uni et visage conserve (body_uni=", saw_body_uni, ", face_tex=", saw_face_tex, ")")
		quit(1)
		return
	# Combine avec shader faux-SSS ON puis OFF
	var combo_on: Dictionary = panel.set_skin_preset_from_ui(true, "bronze_sun")
	var combo_off: Dictionary = panel.set_skin_preset_from_ui(false, "bronze_sun")
	if not bool(combo_on.get("ok", false)) or not bool(combo_off.get("ok", false)):
		printerr("[FAIL] Combinaison peau unie + faux-SSS invalide")
		quit(1)
		return
	var u_off: Dictionary = panel.set_uniform_body_from_ui(false)
	print("[TEST] uniform body OFF: ", u_off)
	if not bool(u_off.get("ok", false)):
		printerr("[FAIL] Desactivation peau corps unie invalide")
		quit(1)
		return

	panel.refresh_for_actor("99", null)
	if panel.get_slider_count() != 0:
		printerr("[FAIL] Attendu 0 slider pour handle null")
		quit(1)
		return

	print("[PASS] test_anatomy_cas_panel")
	quit(0)
