class_name AvatarPhysiologyController
extends RefCounted
## Contrôleur physiologique temps réel (respiration, déglutition, digestion, transit,
## évacuation anale, arousal/érection et ouverture pelvienne) pour Avatar Studio 3D v2.
## 100 % déterministe (zéro LLM), compatible headless & gl_compatibility.

const SWALLOW_DURATION_S: float = 1.2
const ELIMINATE_DURATION_S: float = 2.5

var _states: Dictionary = {} # actor_id -> Dictionary


func _ensure_actor(actor_id: String) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	if aid == "":
		aid = "1"
	if not _states.has(aid):
		_states[aid] = {
			"breathing_enabled": true,
			"breath_rate_hz": 0.24,
			"breath_depth": 0.55,
			"breath_phase": 0.0,
			"stomach_fill": 0.0,
			"bowel_load": 0.0,
			"digestion_rate": 0.06,
			"swallow_timer": 0.0,
			"elimination_timer": 0.0,
			"arousal": 0.0,
			"pelvic_open": 0.0,
			"anal_open": 0.0,
			"vaginal_dilate": 0.0,
			"anal_dilate": 0.0,
			"canal_depth": 0.0,
			"rhythm_bpm": 0.0,
			"rhythm_target": "none",
			"rhythm_phase": 0.0,
			"phallus_angle": 0.0,
			"last_applied": {},
		}
	return _states[aid] as Dictionary


func set_state(actor_id: String, params: Dictionary) -> Dictionary:
	var st: Dictionary = _ensure_actor(actor_id)
	if params.has("breathing_enabled"):
		st["breathing_enabled"] = bool(params["breathing_enabled"])
	if params.has("breath_rate_hz"):
		st["breath_rate_hz"] = clampf(float(params["breath_rate_hz"]), 0.05, 1.2)
	if params.has("breath_depth"):
		st["breath_depth"] = clampf(float(params["breath_depth"]), 0.0, 1.0)
	if params.has("stomach_fill"):
		st["stomach_fill"] = clampf(float(params["stomach_fill"]), 0.0, 1.0)
	if params.has("bowel_load"):
		st["bowel_load"] = clampf(float(params["bowel_load"]), 0.0, 1.0)
	if params.has("digestion_rate"):
		st["digestion_rate"] = clampf(float(params["digestion_rate"]), 0.0, 0.5)
	if params.has("arousal"):
		st["arousal"] = clampf(float(params["arousal"]), 0.0, 1.0)
	if params.has("pelvic_open"):
		st["pelvic_open"] = clampf(float(params["pelvic_open"]), 0.0, 1.0)
	if params.has("anal_open"):
		st["anal_open"] = clampf(float(params["anal_open"]), 0.0, 1.0)
	if params.has("vaginal_dilate"):
		st["vaginal_dilate"] = clampf(float(params["vaginal_dilate"]), 0.0, 1.0)
	if params.has("anal_dilate"):
		st["anal_dilate"] = clampf(float(params["anal_dilate"]), 0.0, 1.0)
	if params.has("canal_depth"):
		st["canal_depth"] = clampf(float(params["canal_depth"]), 0.0, 1.0)
	if params.has("rhythm_bpm"):
		st["rhythm_bpm"] = clampf(float(params["rhythm_bpm"]), 0.0, 120.0)
	if params.has("rhythm_target"):
		var rt: String = String(params["rhythm_target"]).strip_edges().to_lower()
		if rt in ["none", "vaginal", "anal", "both"]:
			st["rhythm_target"] = rt
	if params.has("phallus_angle"):
		st["phallus_angle"] = clampf(float(params["phallus_angle"]), -1.0, 1.0)
	return {"ok": true, "actor_id": actor_id.strip_edges(), "state": get_actor_state(actor_id)}


func trigger_ingest(actor_id: String, amount: float = 0.35) -> Dictionary:
	var st: Dictionary = _ensure_actor(actor_id)
	var amt: float = clampf(amount, 0.05, 1.0)
	st["swallow_timer"] = SWALLOW_DURATION_S
	st["stomach_fill"] = clampf(float(st["stomach_fill"]) + amt, 0.0, 1.0)
	return {
		"ok": true,
		"actor_id": actor_id.strip_edges(),
		"swallow_timer": st["swallow_timer"],
		"stomach_fill": st["stomach_fill"],
	}


func trigger_eliminate(actor_id: String) -> Dictionary:
	var st: Dictionary = _ensure_actor(actor_id)
	st["elimination_timer"] = ELIMINATE_DURATION_S
	return {
		"ok": true,
		"actor_id": actor_id.strip_edges(),
		"elimination_timer": st["elimination_timer"],
		"bowel_load": st["bowel_load"],
	}


func compute_orifice_contact(
	receiver_h: VrmRuntimeLoader.AvatarHandle,
	source_world_pos: Vector3,
	target: String = "vaginal",
	max_radius: float = 0.14
) -> Dictionary:
	var rad: float = maxf(0.01, max_radius)
	var anchor := Vector3.ZERO
	var found_anchor := false
	if receiver_h != null and receiver_h.skeleton != null:
		var sk: Skeleton3D = receiver_h.skeleton
		var bone_name := "anal_sphincter" if target.strip_edges().to_lower() == "anal" else "vaginal_canal"
		var bi: int = sk.find_bone(bone_name)
		if bi < 0:
			bi = sk.find_bone("hips")
		if bi < 0 and receiver_h.bones.has("hips"):
			bi = int(receiver_h.bones["hips"])
		if bi >= 0:
			anchor = sk.global_transform * sk.get_bone_global_pose(bi).origin
			found_anchor = true
	if not found_anchor and receiver_h != null and receiver_h.root != null:
		anchor = receiver_h.root.global_position + Vector3(0.0, 0.80, 0.0)
	var dist: float = source_world_pos.distance_to(anchor)
	var prox: float = clampf(1.0 - (dist / rad), 0.0, 1.0)
	return {"proximity": prox, "depth": prox, "dilate": prox, "distance": dist}


func step_actor(
	actor_id: String,
	h: VrmRuntimeLoader.AvatarHandle,
	delta: float,
	manual_blendshapes: Dictionary = {}
) -> Dictionary:
	var st: Dictionary = _ensure_actor(actor_id)
	var dt: float = clampf(delta, 0.0, 0.25)

	var arousal: float = float(st["arousal"])
	var r_bpm: float = float(st["rhythm_bpm"])
	var r_target: String = String(st["rhythm_target"])

	# 1. Respiration cyclique (accélérée sous arousal / rythme)
	var chest_val: float = 0.0
	var belly_breath: float = 0.0
	if bool(st["breathing_enabled"]):
		var rate_boost: float = 1.0 + arousal * 0.65 + (minf(0.8, r_bpm / 140.0) if r_bpm > 0.0 else 0.0)
		var phase: float = float(st["breath_phase"]) + dt * float(st["breath_rate_hz"]) * rate_boost * TAU
		phase = fmod(phase, TAU)
		st["breath_phase"] = phase
		var wave: float = 0.5 - 0.5 * cos(phase)
		var depth: float = float(st["breath_depth"])
		chest_val = clampf(wave * (depth + 0.18 * arousal), 0.0, 1.0)
		belly_breath = clampf(wave * (depth * 0.72 + 0.12 * arousal), 0.0, 1.0)

	# 2. Déglutition (onde gorge 1,2 s)
	var throat_val: float = 0.0
	var mouth_o: float = 0.0
	var sw_t: float = float(st["swallow_timer"])
	if sw_t > 0.0:
		var prog: float = 1.0 - (sw_t / SWALLOW_DURATION_S)
		throat_val = clampf(sin(clampf(prog, 0.0, 1.0) * PI), 0.0, 1.0)
		mouth_o = throat_val * 0.35
		st["swallow_timer"] = maxf(0.0, sw_t - dt)

	# 3. Digestion progressive (stomach_fill -> bowel_load)
	var stomach: float = float(st["stomach_fill"])
	var bowel: float = float(st["bowel_load"])
	var dig_rate: float = float(st["digestion_rate"])
	if stomach > 0.0 and dig_rate > 0.0:
		var transfer: float = minf(stomach, dig_rate * dt)
		stomach -= transfer
		bowel = clampf(bowel + transfer * 0.92, 0.0, 1.0)
		st["stomach_fill"] = stomach
		st["bowel_load"] = bowel

	# 4. Élimination / vidange digestive (2,5 s)
	var elim_wave: float = 0.0
	var el_t: float = float(st["elimination_timer"])
	if el_t > 0.0:
		var e_prog: float = 1.0 - (el_t / ELIMINATE_DURATION_S)
		elim_wave = clampf(sin(clampf(e_prog, 0.0, 1.0) * PI), 0.0, 1.0)
		var drain: float = (dt / ELIMINATE_DURATION_S) * 1.25
		bowel = maxf(0.0, bowel - drain)
		st["bowel_load"] = bowel
		st["elimination_timer"] = maxf(0.0, el_t - dt)

	# 5. Oscillation rythmique (BPM) sur cible d'orifice
	var vag_dil: float = float(st["vaginal_dilate"])
	var an_dil: float = float(st["anal_dilate"])
	var c_depth: float = float(st["canal_depth"])
	var mod_wave: float = 1.0
	if r_bpm > 0.0 and r_target != "none":
		var rp: float = fmod(float(st["rhythm_phase"]) + dt * (r_bpm / 60.0) * TAU, TAU)
		st["rhythm_phase"] = rp
		mod_wave = 0.25 + 0.75 * (0.5 - 0.5 * cos(rp))
		if r_target == "vaginal" or r_target == "both":
			vag_dil *= mod_wave
		if r_target == "anal" or r_target == "both":
			an_dil *= mod_wave
		c_depth *= mod_wave
	else:
		st["rhythm_phase"] = 0.0

	# 6. Synthèse des poids anatomiques & digestifs
	var p_ang: float = float(st["phallus_angle"])
	var pelv_open: float = maxf(maxf(float(st["pelvic_open"]), elim_wave * 0.65), maxf(vag_dil, an_dil) * 0.7)
	var anal_open: float = maxf(maxf(float(st["anal_open"]), elim_wave * 0.95), an_dil)
	var depth_bulge: float = clampf(maxf(c_depth, maxf(vag_dil, an_dil) * 0.85), 0.0, 1.0)

	var weights: Dictionary = {
		"Anat_Breathing_Chest": chest_val,
		"Anat_Breathing_Belly": belly_breath,
		"Anat_Throat_Swallow": throat_val,
		"Anat_Stomach_Full": stomach,
		"Anat_Belly_Distend": bowel,
		"Anat_Pelvic_Relax": pelv_open,
		"Anat_Anal_Open": anal_open,
		"Anat_Anal_Sphincter_Open": anal_open,
		"Anat_Anal_Dilate": an_dil,
		"Anat_Anal_Body_Dilate": an_dil * 0.95,
		"Anat_Vulva_Open": maxf(maxf(pelv_open, arousal * 0.45), vag_dil),
		"Anat_Vaginal_Dilate": vag_dil,
		"Anat_Canal_Depth": maxf(c_depth, maxf(vag_dil, an_dil) * 0.9),
		"Anat_Pelvic_Depth_Bulge": depth_bulge,
		"Anat_Vulva_Swelling": arousal,
		"Anat_Clit_Expose": arousal * 0.9,
		"Anat_Phallus_Erect": arousal,
		"Anat_Phallus_Length": arousal * 0.6,
		"Anat_Phallus_Girth": arousal * 0.5,
		"Anat_Phallus_Angle_Up": clampf(p_ang, 0.0, 1.0),
		"Anat_Phallus_Angle_Down": clampf(-p_ang, 0.0, 1.0),
	}
	var m_o: float = maxf(mouth_o, arousal * 0.22)
	if m_o > 0.001:
		weights["Fcl_MTH_O"] = m_o
	st["last_applied"] = weights

	if h != null:
		var meshes: Array[MeshInstance3D] = h.morph_meshes if not h.morph_meshes.is_empty() else h.face_meshes
		for mi in meshes:
			if mi == null or not (mi.mesh is ArrayMesh):
				continue
			for k in weights.keys():
				var ks: String = String(k)
				var idx: int = mi.find_blend_shape_by_name(ks)
				if idx >= 0:
					var w_val: float = float(weights[ks])
					var m_val: float = float(manual_blendshapes.get(ks, 0.0))
					var final_v: float = clampf(m_val + w_val, 0.0, 1.0) if (ks == "Anat_Breathing_Chest" or ks == "Anat_Breathing_Belly") else clampf(maxf(m_val, w_val), 0.0, 1.0)
					mi.set_blend_shape_value(idx, final_v)

	return weights


func step_all(actors_map: Dictionary, delta: float, morph_ctrl: AvatarMorphController = null) -> void:
	for aid in actors_map.keys():
		var h: VrmRuntimeLoader.AvatarHandle = actors_map[aid] as VrmRuntimeLoader.AvatarHandle
		if h != null:
			var manual_bs: Dictionary = {}
			if morph_ctrl != null:
				manual_bs = morph_ctrl.get_actor_morphs(String(aid)).get("blendshapes", {})
			step_actor(String(aid), h, delta, manual_bs)


func get_actor_state(actor_id: String) -> Dictionary:
	return _ensure_actor(actor_id).duplicate(true)


func get_state() -> Dictionary:
	var out: Dictionary = {}
	for k in _states.keys():
		out[String(k)] = (_states[k] as Dictionary).duplicate(true)
	return out
