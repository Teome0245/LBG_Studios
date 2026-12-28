extends SceneTree
## Test headless Option 3 — SkinShaderManager (faux-SSS + restauration) & SpringBoneSolver étendu

const VRM_PATH := "/home/lbg/projects/LBG_Studios/packages/compagnon-desktop/overlay/vrm/Compagnon.vrm"

const _SkinMgr := preload("res://scripts/skin_shader_manager.gd")
const _SpringSolver := preload("res://scripts/spring_bone_solver.gd")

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
	print("=== Test Headless Option 3 — SkinShaderManager & Subrig SpringBones ===")
	var host := Node3D.new()
	get_root().add_child(host)

	var h: VrmRuntimeLoader.AvatarHandle = VrmRuntimeLoader.load_from_file(VRM_PATH)
	if h == null:
		_fail("Impossible de charger Compagnon.vrm")
		return
	host.add_child(h.root)

	if h.skin_surface_targets.is_empty():
		_fail("skin_surface_targets vide sur Compagnon.vrm")
		return

	var sm := _SkinMgr.new()
	var presets: Array[String] = sm.list_presets()
	if presets.size() < 5:
		_fail("Attendu 5 presets skin shader, reçu: " + str(presets))
		return

	var r_on: Dictionary = sm.set_skin_shader("1", h, true, "realistic_warm")
	if not bool(r_on.get("ok", false)) or int(r_on.get("surfaces_updated", 0)) < 1:
		_fail("Activation realistic_warm échouée: " + str(r_on))
		return
	var entry0: Dictionary = h.skin_surface_targets[0]
	var mi0: MeshInstance3D = entry0["mesh"] as MeshInstance3D
	var surf0: int = int(entry0["surface"])
	var mat_now: Material = mi0.get_surface_override_material(surf0)
	if not (mat_now is ShaderMaterial):
		_fail("La surface peau devrait être un ShaderMaterial après activation")
		return

	var r_wet: Dictionary = sm.set_skin_shader("1", h, true, "glossy_wet")
	if not bool(r_wet.get("ok", false)):
		_fail("Preset glossy_wet échoué: " + str(r_wet))
		return

	var r_off: Dictionary = sm.set_skin_shader("1", h, false)
	if not bool(r_off.get("ok", false)):
		_fail("Désactivation skin shader échouée: " + str(r_off))
		return
	var mat_restored: Material = mi0.get_surface_override_material(surf0)
	if not (mat_restored is StandardMaterial3D):
		_fail("La surface peau aurait dû être restaurée en StandardMaterial3D")
		return
	print("[+] SkinShaderManager validé (%d surfaces, 5 presets, apply + restore OK)" % int(r_on["surfaces_updated"]))

	# Vérifier détection des 6 os secondaires anatomiques + exclusion pelvis/hips/chest
	var skel := Skeleton3D.new()
	host.add_child(skel)
	var b_pelvis: int = skel.add_bone("pelvis")
	var b_hips: int = skel.add_bone("hips")
	var b_chest: int = skel.add_bone("chest")
	skel.set_bone_parent(b_chest, b_hips)
	var expected_sec: Array[int] = []
	for bn in ["breast_l", "breast_r", "glute_l", "glute_r", "genital_base", "genital_tip"]:
		var bi: int = skel.add_bone(bn)
		skel.set_bone_parent(bi, b_chest if bn.begins_with("breast") else b_pelvis)
		expected_sec.append(bi)

	var sbs := _SpringSolver.new()
	var found: Array[int] = sbs.discover_secondary_bones(skel, [])
	if found.size() != expected_sec.size():
		_fail("Attendu %d os secondaires, reçu %d (%s)" % [expected_sec.size(), found.size(), str(found)])
		return
	for eidx in expected_sec:
		if not found.has(eidx):
			_fail("Os secondaire manquant: " + skel.get_bone_name(eidx))
			return
	for excl_idx in [b_pelvis, b_hips, b_chest]:
		if found.has(excl_idx):
			_fail("Os principal ne doit pas être secondaire: " + skel.get_bone_name(excl_idx))
			return
	skel.queue_free()
	print("[+] SpringBoneSolver subrig anatomique (6/6 os détectés, pelvis/hips/chest exclus) validé")

	print("PASS: Option 3 SkinShaderManager & Subrig SpringBones OK")
	quit(0)
