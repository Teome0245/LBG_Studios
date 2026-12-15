extends SceneTree
## Test headless Lot 4 — Studio Photo/Vidéo Avancé (CameraDirector + PostfxLightingManager)

const _CameraDirector := preload("res://scripts/camera_director.gd")
const _PostfxMgr := preload("res://scripts/postfx_lighting_manager.gd")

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
	print("=== Test Headless Lot 4 — CameraDirector & PostfxLighting ===")
	var host := Node3D.new()
	get_root().add_child(host)

	# 1. CameraDirector : keyframes linear & ease_in_out + play/step + shot_list
	var cd := _CameraDirector.new()
	var k1: Dictionary = cd.set_timeline_keyframe(0.0, "camera", {"fov": 25.0, "yaw": 0.0}, "linear")
	var k2: Dictionary = cd.set_timeline_keyframe(2.0, "camera", {"fov": 45.0, "yaw": 1.0}, "linear")
	if not bool(k1.get("ok", false)) or not bool(k2.get("ok", false)):
		_fail("set_timeline_keyframe linear échoué")
		return
	var s_mid: Dictionary = cd.sample_track("camera", 1.0)
	if absf(float(s_mid.get("fov", 0.0)) - 35.0) > 0.05 or absf(float(s_mid.get("yaw", 0.0)) - 0.5) > 0.01:
		_fail("sample_track linear(1.0) invalide: %s" % str(s_mid))
		return

	cd.clear_timeline()
	cd.set_timeline_keyframe(0.0, "camera", {"fov": 20.0}, "ease_in_out")
	cd.set_timeline_keyframe(2.0, "camera", {"fov": 60.0}, "ease_in_out")
	var s_qtr: Dictionary = cd.sample_track("camera", 0.5) # u=0.25 -> ease=0.15625 -> 20 + 40*0.15625 = 26.25
	if absf(float(s_qtr.get("fov", 0.0)) - 26.25) > 0.1:
		_fail("sample_track ease_in_out(0.5) attendu ~26.25, reçu %s" % str(s_qtr))
		return

	cd.play_timeline(true, 0.0, 2.0, true)
	var step_res: Dictionary = cd.step(0.1)
	if not bool(step_res.get("playing", false)) or float(step_res.get("time", 0.0)) <= 0.0:
		_fail("play_timeline + step échoué: %s" % str(step_res))
		return

	var plan: Dictionary = cd.build_shot_list_plan([
		{"name": "intro_01", "t": 0.0, "stage": "villa_terrace", "pose": "idolPose"},
		{"name": "close_02", "t": 1.5, "stage": "neon_club", "pose": "cyberGroove"},
	], "/tmp/lbg_shots")
	if not bool(plan.get("ok", false)) or int(plan.get("shots_count", 0)) != 2:
		_fail("build_shot_list_plan invalide: %s" % str(plan))
		return
	print("[+] CameraDirector (keyframes linear/ease_in_out, step, shot_list) validé")

	# 2. PostfxLightingManager : 5 presets + DoF CameraAttributesPractical
	var pm := _PostfxMgr.new()
	var env := Environment.new()
	var key_light := DirectionalLight3D.new()
	host.add_child(key_light)

	for pid in pm.list_presets():
		var p_res: Dictionary = pm.apply_lighting_preset(pid, key_light, env, 1.0)
		if not bool(p_res.get("ok", false)) or not env.glow_enabled:
			_fail("apply_lighting_preset(%s) échoué: %s" % [pid, str(p_res)])
			return

	var cam := Camera3D.new()
	cam.position = Vector3(0.0, 1.2, 3.0)
	host.add_child(cam)
	var d_on: Dictionary = pm.set_dof(cam, true, 2.5, 0.12, Vector3(0.0, 1.2, 0.0))
	var attrs: CameraAttributesPractical = cam.attributes as CameraAttributesPractical
	if not bool(d_on.get("ok", false)) or attrs == null or not attrs.dof_blur_far_enabled:
		_fail("set_dof(enabled=true) échoué")
		return
	if absf(attrs.dof_blur_far_distance - 3.0) > 0.05:
		_fail("focus_actor_pos distance attendue=3.0, reçu=%.3f" % attrs.dof_blur_far_distance)
		return
	var d_off: Dictionary = pm.set_dof(cam, false)
	if not bool(d_off.get("ok", false)) or attrs.dof_blur_far_enabled:
		_fail("set_dof(enabled=false) n'a pas désactivé DoF")
		return
	print("[+] PostfxLightingManager (5 presets + DoF enabled/disabled) validé")

	print("PASS: Lot 4 CameraDirector & PostfxLighting OK")
	quit(0)
