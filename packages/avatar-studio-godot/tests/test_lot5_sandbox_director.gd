extends SceneTree
## Test headless Lot 5 : ActorBehaviorController (humeurs, dialogues, évitement) & SandboxDirector.

const ActorBehaviorCtrlScript = preload("res://scripts/actor_behavior_controller.gd")
const SandboxDirectorScript = preload("res://scripts/sandbox_director.gd")


func _fail(msg: String) -> void:
	push_error("FAIL: " + msg)
	printerr("FAIL: " + msg)
	quit(1)


func _init() -> void:
	var ctrl = ActorBehaviorCtrlScript.new()

	# 1. Humeurs valides et invalide
	for m in ["calm", "playful", "focused", "dramatic"]:
		var mr: Dictionary = ctrl.set_actor_mood("1", m)
		if not bool(mr.get("ok", false)):
			_fail("humeur refusée: " + m)
	var bad_m: Dictionary = ctrl.set_actor_mood("1", "berserk")
	if bool(bad_m.get("ok", true)):
		_fail("humeur invalide aurait dû échouer")

	# 2. Dialogue + lip-sync RMS + expiration
	var sr: Dictionary = ctrl.speak_line("1", "Bienvenue au studio", "", 0.4)
	if not bool(sr.get("ok", false)) or not ctrl.is_speaking("1"):
		_fail("speak_line aurait dû activer is_speaking")
	if ctrl.get_speech_rms("1", 0.1) <= 0.0:
		_fail("get_speech_rms attendu > 0 pendant parole")
	for _t in range(10):
		ctrl.step_actor("1", Vector3.ZERO, {"1": Vector3.ZERO}, [], 0.05, 0.0)
	if ctrl.is_speaking("1"):
		_fail("is_speaking aurait dû expirer après 0.5s")
	var st_after_speak: Dictionary = ctrl.get_actor_state("1")
	if String(st_after_speak.get("speech_text", "")) != "":
		_fail("speech_text devrait être vidé après expiration")

	# 3. Navigation + évitement d'obstacle et d'un second acteur sur 90 ticks
	ctrl.set_actor_mood("1", "playful")
	var gr: Dictionary = ctrl.set_actor_goal("1", "move_to", {"x": 2.0, "z": 0.0})
	if not bool(gr.get("ok", false)):
		_fail("set_actor_goal move_to échoué")

	var pos1 := Vector3(-2.0, 0.0, 0.0)
	var pos2 := Vector3(0.8, 0.0, -0.1)
	var obs_pos := Vector3(0.0, 0.0, 0.05)
	var obstacles: Array[Dictionary] = [{"pos": obs_pos, "radius": 0.5}]
	var min_obs_dist: float = 999.0
	var min_a2_dist: float = 999.0

	for _tick in range(90):
		var actors_map: Dictionary = {"1": pos1, "2": pos2}
		var step_res: Dictionary = ctrl.step_actor("1", pos1, actors_map, obstacles, 0.05, 0.0)
		pos1 = step_res["position"] as Vector3
		min_obs_dist = minf(min_obs_dist, (pos1 - obs_pos).length())
		min_a2_dist = minf(min_a2_dist, (pos1 - pos2).length())
		if pos1.x < -3.81 or pos1.x > 3.81 or pos1.z < -2.01 or pos1.z > 3.41:
			_fail("position hors bornes plateau: " + str(pos1))

	var final_dist: float = (pos1 - Vector3(2.0, 0.0, 0.0)).length()
	if final_dist >= 0.25:
		_fail("acteur 1 n'a pas atteint la cible (dist=%.3f, pos=%s)" % [final_dist, str(pos1)])
	if min_obs_dist <= 0.40:
		_fail("collision obstacle (min_obs_dist=%.3f)" % min_obs_dist)
	if min_a2_dist <= 0.40:
		_fail("collision acteur 2 (min_a2_dist=%.3f)" % min_a2_dist)

	# 4. SandboxDirector : mode + scénario déterministe 4 étapes
	var director = SandboxDirectorScript.new()
	var sm_res: Dictionary = director.set_sandbox_mode(true, 0.6)
	if not bool(sm_res.get("ok", false)) or not bool(director.get_state().get("enabled", false)):
		_fail("set_sandbox_mode échoué")

	var bad_sc: Dictionary = director.run_scenario({"id": "bad", "steps": [{"type": "explode"}]})
	if bool(bad_sc.get("ok", true)):
		_fail("step type invalide aurait dû échouer")

	var scenario: Dictionary = {
		"id": "demo_lot5",
		"steps": [
			{"type": "set_mood", "actor_id": "1", "mood": "dramatic", "duration_s": 0.2},
			{"type": "speak", "actor_id": "1", "text": "Action!", "duration_s": 0.5},
			{"type": "move_to", "actor_id": "1", "x": 1.2, "z": 0.5, "duration_s": 0.5},
			{"type": "wait", "duration_s": 0.2},
		],
	}
	var run_res: Dictionary = director.run_scenario(scenario)
	if not bool(run_res.get("ok", false)) or int(run_res.get("steps_total", 0)) != 4:
		_fail("run_scenario invalide")

	var emitted_actions: Array[String] = []
	for _step_tick in range(30):
		var cmds: Array[Dictionary] = director.step_scenario(0.1)
		for c in cmds:
			emitted_actions.append(String(c.get("action", "")))
		if not director.is_scenario_running():
			break

	var expected_actions: Array[String] = ["set_actor_mood", "speak_line", "set_actor_goal"]
	if emitted_actions != expected_actions:
		_fail("séquence commandes inattendue: %s != %s" % [str(emitted_actions), str(expected_actions)])

	var dstate: Dictionary = director.get_state()
	if bool(dstate.get("scenario_running", true)) or int(dstate.get("completed_count", 0)) != 1:
		_fail("état final scénario invalide: " + str(dstate))

	print("PASS: Lot 5 SandboxDirector & ActorBehavior OK")
	quit(0)
