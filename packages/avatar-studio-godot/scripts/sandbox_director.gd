class_name SandboxDirector
extends RefCounted
## Lot 5 — Directeur de bac à sable et exécuteur déterministe de scénarios JSON piloté par Gladys.

const VALID_STEP_TYPES: Array[String] = [
	"wait",
	"move_to",
	"use_slot",
	"release_slot",
	"set_mood",
	"speak",
	"camera_preset",
	"set_pose",
	"look_at_actor",
	"lighting_preset",
]

var _enabled: bool = false
var _autonomy_level: float = 0.5
var _scenario_id: String = ""
var _steps: Array[Dictionary] = []
var _step_idx: int = 0
var _step_elapsed: float = 0.0
var _step_dispatched: bool = false
var _running: bool = false
var _completed_count: int = 0
var _history: Array[Dictionary] = []


func set_sandbox_mode(enabled: bool, autonomy_level: float = 0.5) -> Dictionary:
	_enabled = enabled
	_autonomy_level = clampf(autonomy_level, 0.0, 1.0)
	return {
		"ok": true,
		"enabled": _enabled,
		"autonomy_level": _autonomy_level,
	}


func run_scenario(scenario: Dictionary) -> Dictionary:
	var sid: String = String(scenario.get("scenario_id", scenario.get("id", "gladys_scenario"))).strip_edges()
	if sid == "":
		sid = "gladys_scenario"
	var raw_steps: Variant = scenario.get("steps", [])
	if not (raw_steps is Array) or (raw_steps as Array).is_empty():
		return {"ok": false, "error": "Scénario invalide: 'steps' doit être un tableau non vide"}

	var parsed: Array[Dictionary] = []
	for item in raw_steps as Array:
		if not (item is Dictionary):
			return {"ok": false, "error": "Chaque étape de scénario doit être un objet"}
		var st_dict: Dictionary = item as Dictionary
		var stype: String = String(st_dict.get("type", "")).strip_edges().to_lower()
		if not VALID_STEP_TYPES.has(stype):
			return {"ok": false, "error": "Type d'étape inconnu: %s" % stype}
		var norm: Dictionary = st_dict.duplicate(true)
		norm["type"] = stype
		norm["duration_s"] = maxf(float(st_dict.get("duration_s", 0.0)), 0.0)
		parsed.append(norm)

	_scenario_id = sid
	_steps = parsed
	_step_idx = 0
	_step_elapsed = 0.0
	_step_dispatched = false
	_running = true
	return {
		"ok": true,
		"scenario_id": _scenario_id,
		"steps_total": _steps.size(),
		"running": true,
	}


func stop_scenario() -> Dictionary:
	_running = false
	_step_dispatched = false
	return {
		"ok": true,
		"scenario_id": _scenario_id,
		"running": false,
		"step_index": _step_idx,
	}


func _step_to_command(step: Dictionary) -> Dictionary:
	var stype: String = String(step.get("type", "wait"))
	var aid: String = String(step.get("actor_id", "")).strip_edges()
	match stype:
		"move_to":
			var cmd_mv: Dictionary = {
				"action": "set_actor_goal",
				"goal": "move_to",
				"params": {"x": float(step.get("x", 0.0)), "z": float(step.get("z", 0.0))},
			}
			if aid != "":
				cmd_mv["actor_id"] = aid
			return cmd_mv
		"use_slot":
			var cmd_slot: Dictionary = {
				"action": "assign_actor_slot",
				"slot_id": String(step.get("slot_id", "")),
			}
			if aid != "":
				cmd_slot["actor_id"] = aid
			return cmd_slot
		"release_slot":
			var cmd_rel: Dictionary = {"action": "release_actor_slot"}
			if aid != "":
				cmd_rel["actor_id"] = aid
			return cmd_rel
		"set_mood":
			var cmd_mood: Dictionary = {
				"action": "set_actor_mood",
				"mood": String(step.get("mood", "calm")),
			}
			if aid != "":
				cmd_mood["actor_id"] = aid
			return cmd_mood
		"speak":
			var cmd_spk: Dictionary = {
				"action": "speak_line",
				"text": String(step.get("text", "")),
				"wav_path": String(step.get("wav_path", "")),
				"duration_s": float(step.get("line_duration_s", maxf(float(step.get("duration_s", 3.0)), 0.5))),
			}
			if aid != "":
				cmd_spk["actor_id"] = aid
			return cmd_spk
		"camera_preset":
			return {
				"action": "set_camera_preset",
				"preset": String(step.get("preset", step.get("preset_id", "shot1_34"))),
			}
		"set_pose":
			var cmd_pose: Dictionary = {
				"action": "set_pose",
				"pose": String(step.get("pose", "idle")),
			}
			if aid != "":
				cmd_pose["actor_id"] = aid
			return cmd_pose
		"look_at_actor":
			var cmd_look: Dictionary = {
				"action": "set_actor_goal",
				"goal": "look_at_actor",
				"params": {"target_actor_id": String(step.get("target_actor_id", "1"))},
			}
			if aid != "":
				cmd_look["actor_id"] = aid
			return cmd_look
		"lighting_preset":
			return {
				"action": "apply_lighting_preset",
				"preset_id": String(step.get("preset_id", "soft_studio")),
				"intensity": float(step.get("intensity", 1.0)),
			}
		_:
			return {}


func step_scenario(delta: float) -> Array[Dictionary]:
	var emitted: Array[Dictionary] = []
	if not _running or _step_idx >= _steps.size():
		return emitted

	var remaining_dt: float = maxf(delta, 0.0)
	var guard: int = 0
	while _running and _step_idx < _steps.size() and guard < 8:
		guard += 1
		var step: Dictionary = _steps[_step_idx]
		if not _step_dispatched:
			var cmd: Dictionary = _step_to_command(step)
			if not cmd.is_empty():
				emitted.append(cmd)
				_history.append({"step_index": _step_idx, "type": String(step.get("type", "")), "action": String(cmd.get("action", ""))})
				if _history.size() > 40:
					_history.pop_front()
			_step_dispatched = true

		var step_dur: float = float(step.get("duration_s", 0.0))
		var needed: float = maxf(step_dur - _step_elapsed, 0.0)
		if remaining_dt >= needed and (step_dur <= 0.0 or remaining_dt > 0.0):
			remaining_dt -= needed
			_step_idx += 1
			_step_elapsed = 0.0
			_step_dispatched = false
			if _step_idx >= _steps.size():
				_running = false
				_completed_count += 1
				break
		else:
			_step_elapsed += remaining_dt
			break
	return emitted


func is_enabled() -> bool:
	return _enabled


func get_autonomy_level() -> float:
	return _autonomy_level


func is_scenario_running() -> bool:
	return _running


func get_state() -> Dictionary:
	return {
		"enabled": _enabled,
		"autonomy_level": snappedf(_autonomy_level, 0.01),
		"scenario_id": _scenario_id,
		"scenario_running": _running,
		"step_index": _step_idx,
		"steps_total": _steps.size(),
		"completed_count": _completed_count,
		"history_size": _history.size(),
	}
