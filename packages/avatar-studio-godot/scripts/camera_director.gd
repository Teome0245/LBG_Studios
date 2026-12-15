class_name CameraDirector
extends RefCounted
## Directeur photo/vidéo multi-pistes à keyframes pour Avatar Studio 3D v2 (Godot 4.6).
## Gère pistes 'camera', 'pose', 'expression', 'lighting' avec courbes d'interpolation
## (step, linear, ease_in_out, cubic) et planification de rendu batch PNG.

const VALID_TRACKS: Array[String] = ["camera", "pose", "expression", "lighting"]
const VALID_EASINGS: Array[String] = ["step", "linear", "ease_in_out", "cubic"]

var _tracks: Dictionary = {
	"camera": [],
	"pose": [],
	"expression": [],
	"lighting": [],
}
var _playing: bool = false
var _loop: bool = true
var _cur_time: float = 0.0
var _duration_s: float = 1.0


func set_timeline_keyframe(
	t: float,
	track: String,
	data: Dictionary,
	easing: String = "ease_in_out"
) -> Dictionary:
	var tr: String = track.strip_edges().to_lower()
	if not VALID_TRACKS.has(tr):
		return {"ok": false, "error": "track invalide (attendu: camera|pose|expression|lighting)"}
	var es: String = easing.strip_edges().to_lower()
	if not VALID_EASINGS.has(es):
		es = "ease_in_out"
	var ts: float = maxf(0.0, snappedf(t, 0.001))

	var kf: Dictionary = {
		"t": ts,
		"data": data.duplicate(true),
		"easing": es,
	}
	var arr: Array = _tracks[tr]
	var replaced: bool = false
	for i in range(arr.size()):
		var cur: Dictionary = arr[i]
		if absf(float(cur["t"]) - ts) < 0.0005:
			arr[i] = kf
			replaced = true
			break
	if not replaced:
		arr.append(kf)

	arr.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return float(a["t"]) < float(b["t"])
	)
	_tracks[tr] = arr
	_recompute_duration()
	return {
		"ok": true,
		"track": tr,
		"t": ts,
		"easing": es,
		"keyframes_count": arr.size(),
		"duration_s": _duration_s,
	}


func clear_timeline() -> void:
	for tr in VALID_TRACKS:
		_tracks[tr] = []
	_cur_time = 0.0
	_duration_s = 1.0
	_playing = false


func _recompute_duration() -> void:
	var max_t: float = 1.0
	for tr in VALID_TRACKS:
		var arr: Array = _tracks[tr]
		if not arr.is_empty():
			var last: Dictionary = arr[arr.size() - 1]
			max_t = maxf(max_t, float(last["t"]))
	_duration_s = maxf(0.1, max_t)


func play_timeline(
	playing: bool,
	t: float = -1.0,
	duration_s: float = -1.0,
	loop: bool = true
) -> Dictionary:
	_playing = playing
	_loop = loop
	if duration_s > 0.0:
		_duration_s = maxf(0.1, duration_s)
	if t >= 0.0:
		_cur_time = clampf(t, 0.0, _duration_s)
	return get_state()


static func _apply_easing(u: float, easing: String) -> float:
	var x: float = clampf(u, 0.0, 1.0)
	match easing:
		"step":
			return 0.0 if x < 1.0 else 1.0
		"linear":
			return x
		"cubic":
			return x * x * x
		_:
			return x * x * (3.0 - 2.0 * x)


static func _interp_value(v0: Variant, v1: Variant, alpha: float) -> Variant:
	if (v0 is float or v0 is int) and (v1 is float or v1 is int):
		return lerpf(float(v0), float(v1), alpha)
	if v0 is Vector3 and v1 is Vector3:
		return (v0 as Vector3).lerp(v1 as Vector3, alpha)
	if v0 is Array and v1 is Array:
		var a0: Array = v0
		var a1: Array = v1
		if a0.size() == 3 and a1.size() == 3:
			return [
				lerpf(float(a0[0]), float(a1[0]), alpha),
				lerpf(float(a0[1]), float(a1[1]), alpha),
				lerpf(float(a0[2]), float(a1[2]), alpha),
			]
	return v0 if alpha < 1.0 else v1


func sample_track(track: String, t: float) -> Dictionary:
	var tr: String = track.strip_edges().to_lower()
	if not _tracks.has(tr):
		return {}
	var arr: Array = _tracks[tr]
	if arr.is_empty():
		return {}
	var ts: float = maxf(0.0, t)
	var first: Dictionary = arr[0]
	if arr.size() == 1 or ts <= float(first["t"]):
		return (first["data"] as Dictionary).duplicate(true)
	var last: Dictionary = arr[arr.size() - 1]
	if ts >= float(last["t"]):
		return (last["data"] as Dictionary).duplicate(true)

	var k0: Dictionary = first
	var k1: Dictionary = last
	for i in range(arr.size() - 1):
		var a: Dictionary = arr[i]
		var b: Dictionary = arr[i + 1]
		if ts >= float(a["t"]) and ts <= float(b["t"]):
			k0 = a
			k1 = b
			break

	var span: float = maxf(0.0001, float(k1["t"]) - float(k0["t"]))
	var raw_u: float = (ts - float(k0["t"])) / span
	var alpha: float = _apply_easing(raw_u, String(k1.get("easing", "ease_in_out")))

	var d0: Dictionary = k0["data"]
	var d1: Dictionary = k1["data"]
	var out: Dictionary = {}
	for k in d0.keys():
		var key_s: String = String(k)
		if d1.has(key_s):
			out[key_s] = _interp_value(d0[key_s], d1[key_s], alpha)
		else:
			out[key_s] = d0[key_s]
	for k in d1.keys():
		var key_s: String = String(k)
		if not out.has(key_s):
			out[key_s] = d1[key_s]
	return out


func step(delta: float) -> Dictionary:
	if _playing:
		var dt: float = clampf(delta, 0.0, 0.1)
		_cur_time += dt
		if _cur_time >= _duration_s:
			if _loop:
				_cur_time = fmod(_cur_time, _duration_s)
			else:
				_cur_time = _duration_s
				_playing = false

	return {
		"playing": _playing,
		"time": _cur_time,
		"duration_s": _duration_s,
		"tracks": {
			"camera": sample_track("camera", _cur_time),
			"pose": sample_track("pose", _cur_time),
			"expression": sample_track("expression", _cur_time),
			"lighting": sample_track("lighting", _cur_time),
		},
	}


func build_shot_list_plan(shots: Array, output_dir: String = "user://captures") -> Dictionary:
	var base_dir: String = output_dir.strip_edges()
	if base_dir == "":
		base_dir = "user://captures"
	base_dir = base_dir.replace("..", "_")
	var plan: Array[Dictionary] = []
	for i in range(shots.size()):
		var raw: Variant = shots[i]
		if not (raw is Dictionary):
			continue
		var s: Dictionary = raw
		var raw_name: String = String(s.get("name", "shot_%02d" % (i + 1))).strip_edges()
		var safe_name: String = raw_name.replace("/", "_").replace("\\", "_").replace("..", "_")
		if safe_name == "":
			safe_name = "shot_%02d" % (i + 1)
		if not safe_name.to_lower().ends_with(".png"):
			safe_name += ".png"
		var cam_d: Dictionary = s.get("camera", {}) if s.get("camera") is Dictionary else {}
		plan.append({
			"index": i,
			"name": raw_name,
			"t": maxf(0.0, float(s.get("t", float(i) * 1.0))),
			"stage": String(s.get("stage", "")),
			"pose": String(s.get("pose", "")),
			"camera": cam_d.duplicate(true),
			"output_path": base_dir.path_join(safe_name),
		})
	return {
		"ok": true,
		"output_dir": base_dir,
		"shots_count": plan.size(),
		"shots": plan,
	}


func get_state() -> Dictionary:
	var counts: Dictionary = {}
	for tr in VALID_TRACKS:
		counts[tr] = (_tracks[tr] as Array).size()
	return {
		"playing": _playing,
		"loop": _loop,
		"time": snappedf(_cur_time, 0.001),
		"duration_s": snappedf(_duration_s, 0.001),
		"keyframes": counts,
	}
