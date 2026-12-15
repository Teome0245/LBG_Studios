class_name ActorBehaviorController
extends RefCounted
## Lot 5 — Contrôleur d'état comportemental, humeur, navigation avec évitement et dialogues lip-sync.

const VALID_STATES: Array[String] = ["idle", "stroll", "interact_slot", "converse", "pose_camera"]
const VALID_MOODS: Array[String] = ["calm", "playful", "focused", "dramatic"]
const VALID_GOALS: Array[String] = ["move_to", "use_slot", "follow_actor", "look_at_actor", "idle"]

const MOOD_PROFILES: Dictionary = {
	"calm": {"expression": "neutral", "default_pose": "idle", "move_speed": 1.05},
	"playful": {"expression": "idol", "default_pose": "idolPose", "move_speed": 1.45},
	"focused": {"expression": "neutral", "default_pose": "aeysaSinging", "move_speed": 1.2},
	"dramatic": {"expression": "diva", "default_pose": "cyberGroove", "move_speed": 1.15},
}

const STAGE_X_MIN: float = -3.8
const STAGE_X_MAX: float = 3.8
const STAGE_Z_MIN: float = -2.0
const STAGE_Z_MAX: float = 3.4
const MIN_ACTOR_SEP: float = 0.72
const ARRIVAL_EPS: float = 0.12

var _actors: Dictionary = {} # actor_id -> Dictionary


func _ensure_actor(actor_id: String) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	if aid == "":
		aid = "1"
	if not _actors.has(aid):
		_actors[aid] = {
			"actor_id": aid,
			"mood": "calm",
			"state": "idle",
			"goal": "idle",
			"goal_params": {},
			"speech_text": "",
			"speech_wav_path": "",
			"speech_remaining_s": 0.0,
			"speech_total_s": 0.0,
			"stroll_timer": 1.5,
			"stroll_target": Vector3.ZERO,
			"stroll_active": false,
			"yaw_deg": 0.0,
		}
	return _actors[aid] as Dictionary


func set_actor_mood(actor_id: String, mood: String) -> Dictionary:
	var m: String = mood.strip_edges().to_lower()
	if not VALID_MOODS.has(m):
		return {"ok": false, "error": "Humeur inconnue: %s (attendu: %s)" % [m, ", ".join(VALID_MOODS)]}
	var st: Dictionary = _ensure_actor(actor_id)
	st["mood"] = m
	var profile: Dictionary = (MOOD_PROFILES[m] as Dictionary).duplicate()
	return {
		"ok": true,
		"actor_id": String(st["actor_id"]),
		"mood": m,
		"profile": profile,
	}


func set_actor_goal(actor_id: String, goal: String, params: Dictionary = {}) -> Dictionary:
	var g: String = goal.strip_edges().to_lower()
	if not VALID_GOALS.has(g):
		return {"ok": false, "error": "Goal inconnu: %s (attendu: %s)" % [g, ", ".join(VALID_GOALS)]}
	var st: Dictionary = _ensure_actor(actor_id)
	st["goal"] = g
	st["goal_params"] = params.duplicate(true)
	st["stroll_active"] = false
	match g:
		"move_to", "follow_actor":
			st["state"] = "stroll"
		"use_slot":
			st["state"] = "interact_slot"
		"look_at_actor":
			st["state"] = "converse"
		"idle":
			st["state"] = "idle"
	return {
		"ok": true,
		"actor_id": String(st["actor_id"]),
		"goal": g,
		"state": String(st["state"]),
		"params": (st["goal_params"] as Dictionary).duplicate(true),
	}


func speak_line(actor_id: String, text: String, wav_path: String = "", duration_s: float = 3.5) -> Dictionary:
	var st: Dictionary = _ensure_actor(actor_id)
	var clean_text: String = text.strip_edges()
	var dur: float = clampf(duration_s, 0.3, 30.0)
	st["speech_text"] = clean_text
	st["speech_wav_path"] = wav_path.strip_edges()
	st["speech_remaining_s"] = dur
	st["speech_total_s"] = dur
	if String(st["state"]) == "idle":
		st["state"] = "converse"
	return {
		"ok": true,
		"actor_id": String(st["actor_id"]),
		"text": clean_text,
		"wav_path": String(st["speech_wav_path"]),
		"duration_s": dur,
	}


func is_speaking(actor_id: String) -> bool:
	var aid: String = actor_id.strip_edges()
	if not _actors.has(aid):
		return false
	var st: Dictionary = _actors[aid] as Dictionary
	return float(st.get("speech_remaining_s", 0.0)) > 0.0 and String(st.get("speech_text", "")) != ""


func get_speech_rms(actor_id: String, time_sec: float) -> float:
	if not is_speaking(actor_id):
		return 0.0
	var env: float = 0.52 + 0.28 * sin(time_sec * 16.0) + 0.12 * cos(time_sec * 27.0)
	return clampf(env, 0.20, 0.90)


func compute_steering_step(
	actor_id: String,
	cur_pos: Vector3,
	target_pos: Vector3,
	obstacles: Array[Dictionary],
	other_actors: Dictionary,
	delta: float,
	move_speed: float = 1.25
) -> Dictionary:
	var dt: float = clampf(delta, 0.0, 0.08)
	var cur_xz := Vector3(cur_pos.x, 0.0, cur_pos.z)
	var tgt_xz := Vector3(
		clampf(target_pos.x, STAGE_X_MIN, STAGE_X_MAX),
		0.0,
		clampf(target_pos.z, STAGE_Z_MIN, STAGE_Z_MAX)
	)
	var to_tgt: Vector3 = tgt_xz - cur_xz
	var dist: float = to_tgt.length()
	if dist <= ARRIVAL_EPS or dt <= 0.0:
		var yaw_idle: float = rad_to_deg(atan2(to_tgt.x, to_tgt.z)) if dist > 0.001 else 0.0
		return {
			"position": cur_xz,
			"yaw_deg": yaw_idle,
			"moving": false,
			"arrived": dist <= ARRIVAL_EPS,
			"distance": dist,
		}

	var desired_dir: Vector3 = to_tgt / dist
	var steer: Vector3 = desired_dir

	for obs in obstacles:
		var opos_raw: Variant = obs.get("pos", Vector3.ZERO)
		if not (opos_raw is Vector3):
			continue
		var opos_v: Vector3 = opos_raw as Vector3
		var opos_xz := Vector3(opos_v.x, 0.0, opos_v.z)
		var avoid_r: float = maxf(float(obs.get("radius", 0.45)), 0.2) + 0.40
		var diff: Vector3 = cur_xz - opos_xz
		var d: float = diff.length()
		if d < avoid_r:
			var push: Vector3 = (diff / d) if d > 0.001 else Vector3(-desired_dir.z, 0.0, desired_dir.x)
			var w: float = ((avoid_r - d) / avoid_r) * 2.4
			var tang := Vector3(-push.z, 0.0, push.x)
			var tang_sign: float = 1.0 if tang.dot(desired_dir) >= 0.0 else -1.0
			steer += push * w + tang * (tang_sign * w * 0.85)

	for other_id_raw in other_actors.keys():
		var other_id: String = str(other_id_raw)
		if other_id == actor_id:
			continue
		var apos_raw: Variant = other_actors[other_id_raw]
		if not (apos_raw is Vector3):
			continue
		var apos_v: Vector3 = apos_raw as Vector3
		var apos_xz := Vector3(apos_v.x, 0.0, apos_v.z)
		var diff_a: Vector3 = cur_xz - apos_xz
		var d_a: float = diff_a.length()
		if d_a < MIN_ACTOR_SEP:
			var push_a: Vector3 = (diff_a / d_a) if d_a > 0.001 else Vector3(-desired_dir.z, 0.0, desired_dir.x)
			var w_a: float = ((MIN_ACTOR_SEP - d_a) / MIN_ACTOR_SEP) * 2.2
			var tang_a := Vector3(-push_a.z, 0.0, push_a.x)
			var t_sign_a: float = 1.0 if tang_a.dot(desired_dir) >= 0.0 else -1.0
			steer += push_a * w_a + tang_a * (t_sign_a * w_a * 0.75)

	if steer.length_squared() < 0.0001:
		steer = Vector3(-desired_dir.z, 0.0, desired_dir.x)
	var move_dir: Vector3 = steer.normalized()
	var step_len: float = minf(maxf(move_speed, 0.2) * dt, dist)
	var next_pos: Vector3 = cur_xz + move_dir * step_len
	next_pos.x = clampf(next_pos.x, STAGE_X_MIN, STAGE_X_MAX)
	next_pos.z = clampf(next_pos.z, STAGE_Z_MIN, STAGE_Z_MAX)
	var new_dist: float = (tgt_xz - next_pos).length()
	var yaw_deg: float = rad_to_deg(atan2(move_dir.x, move_dir.z))
	return {
		"position": next_pos,
		"yaw_deg": yaw_deg,
		"moving": true,
		"arrived": new_dist <= ARRIVAL_EPS,
		"distance": new_dist,
	}


func step_actor(
	actor_id: String,
	cur_pos: Vector3,
	actors_positions: Dictionary,
	obstacles: Array[Dictionary],
	delta: float,
	autonomy_level: float = 0.5
) -> Dictionary:
	var st: Dictionary = _ensure_actor(actor_id)
	var aid: String = String(st["actor_id"])
	var dt: float = clampf(delta, 0.0, 0.08)

	var rem: float = float(st.get("speech_remaining_s", 0.0))
	if rem > 0.0:
		rem = maxf(rem - dt, 0.0)
		st["speech_remaining_s"] = rem
		if rem <= 0.0:
			st["speech_text"] = ""
			if String(st["state"]) == "converse" and String(st["goal"]) == "idle":
				st["state"] = "idle"

	var mood: String = String(st.get("mood", "calm"))
	var profile: Dictionary = (MOOD_PROFILES.get(mood, MOOD_PROFILES["calm"]) as Dictionary)
	var move_speed: float = float(profile.get("move_speed", 1.2))
	var goal: String = String(st.get("goal", "idle"))
	var gparams: Dictionary = st.get("goal_params", {}) as Dictionary

	var out_pos: Vector3 = Vector3(cur_pos.x, 0.0, cur_pos.z)
	var out_yaw: float = float(st.get("yaw_deg", 0.0))
	var moving: bool = false
	var arrived: bool = false

	match goal:
		"move_to":
			var tx: float = float(gparams.get("x", out_pos.x))
			var tz: float = float(gparams.get("z", out_pos.z))
			var res: Dictionary = compute_steering_step(aid, out_pos, Vector3(tx, 0.0, tz), obstacles, actors_positions, dt, move_speed)
			out_pos = res["position"] as Vector3
			if bool(res.get("moving", false)):
				out_yaw = float(res.get("yaw_deg", out_yaw))
			moving = bool(res.get("moving", false))
			arrived = bool(res.get("arrived", false))
			if arrived:
				st["goal"] = "idle"
				st["state"] = "idle"
				moving = false
		"follow_actor":
			var target_aid: String = str(gparams.get("target_actor_id", ""))
			if actors_positions.has(target_aid) and actors_positions[target_aid] is Vector3:
				var tpos: Vector3 = actors_positions[target_aid] as Vector3
				var follow_dist: float = maxf(float(gparams.get("distance", 1.1)), 0.75)
				var to_t: Vector3 = Vector3(tpos.x - out_pos.x, 0.0, tpos.z - out_pos.z)
				if to_t.length() > follow_dist:
					var stop_pt: Vector3 = Vector3(tpos.x, 0.0, tpos.z) - to_t.normalized() * follow_dist
					var fres: Dictionary = compute_steering_step(aid, out_pos, stop_pt, obstacles, actors_positions, dt, move_speed)
					out_pos = fres["position"] as Vector3
					if bool(fres.get("moving", false)):
						out_yaw = float(fres.get("yaw_deg", out_yaw))
					moving = bool(fres.get("moving", false))
				elif to_t.length() > 0.05:
					out_yaw = rad_to_deg(atan2(to_t.x, to_t.z))
		"look_at_actor":
			var look_aid: String = str(gparams.get("target_actor_id", ""))
			if actors_positions.has(look_aid) and actors_positions[look_aid] is Vector3:
				var lpos: Vector3 = actors_positions[look_aid] as Vector3
				var dl: Vector3 = Vector3(lpos.x - out_pos.x, 0.0, lpos.z - out_pos.z)
				if dl.length() > 0.05:
					out_yaw = rad_to_deg(atan2(dl.x, dl.z))
		"use_slot":
			st["state"] = "interact_slot"
		"idle":
			if autonomy_level > 0.05:
				if bool(st.get("stroll_active", false)):
					var stgt: Vector3 = st.get("stroll_target", out_pos) as Vector3
					var sres: Dictionary = compute_steering_step(aid, out_pos, stgt, obstacles, actors_positions, dt, move_speed * 0.75)
					out_pos = sres["position"] as Vector3
					if bool(sres.get("moving", false)):
						out_yaw = float(sres.get("yaw_deg", out_yaw))
					moving = bool(sres.get("moving", false))
					if bool(sres.get("arrived", false)):
						st["stroll_active"] = false
						st["state"] = "idle"
						st["stroll_timer"] = clampf(3.0 - autonomy_level * 1.8, 0.8, 4.0)
				else:
					var stimer: float = float(st.get("stroll_timer", 1.5)) - dt * autonomy_level
					st["stroll_timer"] = stimer
					if stimer <= 0.0:
						var phase: float = float(aid.hash() % 360) * 0.0174533 + float(_actors.size())
						st["stroll_target"] = Vector3(
							clampf(sin(phase + out_pos.z) * 1.6, STAGE_X_MIN + 0.5, STAGE_X_MAX - 0.5),
							0.0,
							clampf(cos(phase + out_pos.x) * 1.1, STAGE_Z_MIN + 0.5, STAGE_Z_MAX - 0.5)
						)
						st["stroll_active"] = true
						st["state"] = "stroll"

	st["yaw_deg"] = out_yaw
	var pose_id: String = "walk" if moving else String(profile.get("default_pose", "idle"))
	return {
		"actor_id": aid,
		"position": out_pos,
		"yaw_deg": out_yaw,
		"moving": moving,
		"arrived": arrived,
		"pose": pose_id,
		"expression": String(profile.get("expression", "neutral")),
		"state": String(st.get("state", "idle")),
		"mood": mood,
		"speech_text": String(st.get("speech_text", "")),
		"speaking": is_speaking(aid),
	}


func get_actor_state(actor_id: String) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	if not _actors.has(aid):
		return {}
	return (_actors[aid] as Dictionary).duplicate(true)


func get_state() -> Dictionary:
	var out: Dictionary = {}
	for k in _actors.keys():
		var st: Dictionary = _actors[k] as Dictionary
		var ks: String = str(k)
		out[ks] = {
			"mood": String(st.get("mood", "calm")),
			"state": String(st.get("state", "idle")),
			"goal": String(st.get("goal", "idle")),
			"speaking": is_speaking(ks),
			"speech_text": String(st.get("speech_text", "")),
		}
	return out
