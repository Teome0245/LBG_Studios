class_name SkinShaderManager
extends RefCounted
## Gestionnaire du shader peau faux-SSS (`skin_faux_sss.gdshader`) compatible gl_compatibility,
## Forward+ et headless. Applicable à chaud sur tout modèle existant (MPFB2, CC0, VRoid) avec restauration.

const SKIN_SHADER := preload("res://shaders/skin_faux_sss.gdshader")

const SKIN_PRESETS: Dictionary = {
	"realistic_warm": {
		"sss_color": "#f25c40",
		"sss_strength": 0.38,
		"wrap_amount": 0.35,
		"roughness_value": 0.44,
		"specular_value": 0.50,
		"rim_strength": 0.16,
		"normal_scale": 1.0,
	},
	"soft_porcelain": {
		"sss_color": "#ff8f80",
		"sss_strength": 0.45,
		"wrap_amount": 0.44,
		"roughness_value": 0.38,
		"specular_value": 0.48,
		"rim_strength": 0.20,
		"normal_scale": 0.85,
	},
	"bronze_sun": {
		"sss_color": "#e04a26",
		"sss_strength": 0.34,
		"wrap_amount": 0.30,
		"roughness_value": 0.36,
		"specular_value": 0.62,
		"rim_strength": 0.18,
		"normal_scale": 1.1,
	},
	"studio_matte": {
		"sss_color": "#e8644c",
		"sss_strength": 0.22,
		"wrap_amount": 0.26,
		"roughness_value": 0.62,
		"specular_value": 0.28,
		"rim_strength": 0.10,
		"normal_scale": 0.9,
	},
	"glossy_wet": {
		"sss_color": "#f26146",
		"sss_strength": 0.36,
		"wrap_amount": 0.32,
		"roughness_value": 0.16,
		"specular_value": 0.90,
		"rim_strength": 0.24,
		"normal_scale": 1.15,
	},
}

var _actor_states: Dictionary = {} # actor_id -> {enabled, preset, surfaces_updated}
var _uniform_body_actors: Dictionary = {} # actor_id -> {enabled, color_hex}


func _is_body_skin_entry(entry: Dictionary) -> bool:
	var n: String = String(entry.get("name", "")).to_lower()
	return not n.contains("face") and not n.contains("head") and not n.contains("outline")


func sample_face_skin_color(h: VrmRuntimeLoader.AvatarHandle) -> Color:
	if h != null:
		for entry in h.skin_surface_targets:
			var n: String = String(entry.get("name", "")).to_lower()
			if not n.contains("face"):
				continue
			var orig_mat: StandardMaterial3D = entry.get("material") as StandardMaterial3D
			if orig_mat == null or orig_mat.albedo_texture == null:
				continue
			var img: Image = orig_mat.albedo_texture.get_image()
			if img == null or img.is_empty():
				continue
			var samples: Array[Dictionary] = []
			var step_x: int = maxi(1, img.get_width() / 24)
			var step_y: int = maxi(1, img.get_height() / 24)
			for y in range(0, img.get_height(), step_y):
				for x in range(0, img.get_width(), step_x):
					var c: Color = img.get_pixel(x, y)
					if c.a < 0.8:
						continue
					var lum: float = 0.299 * c.r + 0.587 * c.g + 0.114 * c.b
					samples.append({"c": c, "lum": lum})
			if samples.size() >= 8:
				samples.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["lum"]) < float(b["lum"]))
				var start_idx: int = samples.size() / 2
				var r_sum := 0.0
				var g_sum := 0.0
				var b_sum := 0.0
				var cnt := 0
				for i in range(start_idx, samples.size()):
					var col: Color = samples[i]["c"]
					r_sum += col.r
					g_sum += col.g
					b_sum += col.b
					cnt += 1
				if cnt > 0:
					return Color(r_sum / cnt, g_sum / cnt, b_sum / cnt, 1.0)
	return Color(0.95, 0.86, 0.80, 1.0)


func set_uniform_body_skin(
	actor_id: String,
	h: VrmRuntimeLoader.AvatarHandle,
	enabled: bool = true,
	custom_color_hex: String = ""
) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	if aid == "":
		return {"ok": false, "error": "actor_id requis"}
	if h == null:
		return {"ok": false, "error": "avatar introuvable: " + aid}

	var skin_col: Color = Color.html(custom_color_hex) if custom_color_hex.strip_edges() != "" else sample_face_skin_color(h)
	var hex_str: String = "#" + skin_col.to_html(false)

	if enabled:
		_uniform_body_actors[aid] = {"enabled": true, "color_hex": hex_str}
	else:
		_uniform_body_actors.erase(aid)

	# Si le shader faux-SSS est actif, le ré-appliquer pour intégrer/retirer la peau unie corps
	if _actor_states.has(aid):
		var st: Dictionary = _actor_states[aid]
		var res: Dictionary = set_skin_shader(aid, h, true, String(st.get("preset", "realistic_warm")))
		res["color"] = hex_str
		res["enabled"] = enabled
		return res

	var updated: int = 0
	for entry in h.skin_surface_targets:
		if not _is_body_skin_entry(entry):
			continue
		var mi: MeshInstance3D = entry.get("mesh") as MeshInstance3D
		var orig_mat: StandardMaterial3D = entry.get("material") as StandardMaterial3D
		var surf: int = int(entry.get("surface", 0))
		if mi == null or orig_mat == null:
			continue
		if enabled:
			var uni_mat: StandardMaterial3D = orig_mat.duplicate() as StandardMaterial3D
			uni_mat.albedo_texture = null
			uni_mat.albedo_color = skin_col
			uni_mat.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
			uni_mat.roughness = 0.48
			mi.set_surface_override_material(surf, uni_mat)
		else:
			mi.set_surface_override_material(surf, orig_mat)
		updated += 1

	return {
		"ok": true,
		"actor_id": aid,
		"enabled": enabled,
		"color": hex_str,
		"surfaces_updated": updated,
	}


func list_presets() -> Array[String]:
	var keys: Array[String] = []
	for k in SKIN_PRESETS.keys():
		keys.append(String(k))
	keys.sort()
	return keys


func set_skin_shader(
	actor_id: String,
	h: VrmRuntimeLoader.AvatarHandle,
	enabled: bool = true,
	preset: String = "realistic_warm",
	overrides: Dictionary = {}
) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	if aid == "":
		return {"ok": false, "error": "actor_id requis"}
	if h == null:
		return {"ok": false, "error": "avatar introuvable: " + aid}

	var preset_id: String = preset.strip_edges().to_lower()
	if preset_id == "":
		preset_id = "realistic_warm"
	if enabled and not SKIN_PRESETS.has(preset_id):
		return {"ok": false, "error": "preset skin shader inconnu: " + preset_id, "available": list_presets()}

	var updated: int = 0
	var targets: Array[Dictionary] = h.skin_surface_targets
	if targets.is_empty():
		return {"ok": true, "actor_id": aid, "enabled": enabled, "preset": preset_id, "surfaces_updated": 0}

	if not enabled:
		var uni_off: Dictionary = _uniform_body_actors.get(aid, {})
		var uni_on: bool = bool(uni_off.get("enabled", false))
		var uni_col: Color = Color.html(String(uni_off.get("color_hex", "#f2dccd"))) if uni_on else Color.WHITE
		for entry in targets:
			var mi: MeshInstance3D = entry.get("mesh") as MeshInstance3D
			var orig_mat: StandardMaterial3D = entry.get("material") as StandardMaterial3D
			var surf: int = int(entry.get("surface", 0))
			if mi != null and orig_mat != null:
				if uni_on and _is_body_skin_entry(entry):
					var uni_mat: StandardMaterial3D = orig_mat.duplicate() as StandardMaterial3D
					uni_mat.albedo_texture = null
					uni_mat.albedo_color = uni_col
					uni_mat.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
					uni_mat.roughness = 0.48
					mi.set_surface_override_material(surf, uni_mat)
				else:
					mi.set_surface_override_material(surf, orig_mat)
				updated += 1
		_actor_states.erase(aid)
		return {"ok": true, "actor_id": aid, "enabled": false, "preset": preset_id, "surfaces_updated": updated}

	var cfg: Dictionary = (SKIN_PRESETS[preset_id] as Dictionary).duplicate()
	for k in overrides.keys():
		cfg[String(k)] = overrides[k]

	var sss_col: Color = Color.html(String(cfg.get("sss_color", "#f25c40")))
	var sss_str: float = clampf(float(cfg.get("sss_strength", 0.38)), 0.0, 1.0)
	var wrap_amt: float = clampf(float(cfg.get("wrap_amount", 0.35)), 0.0, 0.8)
	var rough_val: float = clampf(float(cfg.get("roughness_value", 0.44)), 0.05, 1.0)
	var spec_val: float = clampf(float(cfg.get("specular_value", 0.50)), 0.0, 1.0)
	var rim_str: float = clampf(float(cfg.get("rim_strength", 0.16)), 0.0, 0.6)
	var n_scale: float = clampf(float(cfg.get("normal_scale", 1.0)), 0.0, 2.0)

	var uni_cfg: Dictionary = _uniform_body_actors.get(aid, {})
	var uni_enabled: bool = bool(uni_cfg.get("enabled", false))
	var uni_col: Color = Color.html(String(uni_cfg.get("color_hex", "#f2dccd"))) if uni_enabled else Color.WHITE

	for entry in targets:
		var mi: MeshInstance3D = entry.get("mesh") as MeshInstance3D
		var orig_mat: StandardMaterial3D = entry.get("material") as StandardMaterial3D
		var surf: int = int(entry.get("surface", 0))
		if mi == null or orig_mat == null:
			continue
		var smat := ShaderMaterial.new()
		smat.shader = SKIN_SHADER
		if uni_enabled and _is_body_skin_entry(entry):
			smat.set_shader_parameter("albedo_color", uni_col)
			smat.set_shader_parameter("use_albedo_texture", 0.0)
		else:
			smat.set_shader_parameter("albedo_color", orig_mat.albedo_color)
			if orig_mat.albedo_texture != null:
				smat.set_shader_parameter("albedo_texture", orig_mat.albedo_texture)
				smat.set_shader_parameter("use_albedo_texture", 1.0)
			else:
				smat.set_shader_parameter("use_albedo_texture", 0.0)

		if orig_mat.normal_enabled and orig_mat.normal_texture != null:
			smat.set_shader_parameter("normal_texture", orig_mat.normal_texture)
			smat.set_shader_parameter("use_normal_texture", 1.0)
			smat.set_shader_parameter("normal_scale", n_scale)
		elif orig_mat.normal_texture != null:
			smat.set_shader_parameter("normal_texture", orig_mat.normal_texture)
			smat.set_shader_parameter("use_normal_texture", 1.0)
			smat.set_shader_parameter("normal_scale", n_scale)
		else:
			smat.set_shader_parameter("use_normal_texture", 0.0)

		if orig_mat.roughness_texture != null:
			smat.set_shader_parameter("roughness_texture", orig_mat.roughness_texture)
			smat.set_shader_parameter("use_roughness_texture", 1.0)
		else:
			smat.set_shader_parameter("use_roughness_texture", 0.0)

		smat.set_shader_parameter("roughness_value", rough_val)
		smat.set_shader_parameter("specular_value", spec_val)
		smat.set_shader_parameter("sss_color", sss_col)
		smat.set_shader_parameter("sss_strength", sss_str)
		smat.set_shader_parameter("wrap_amount", wrap_amt)
		smat.set_shader_parameter("rim_strength", rim_str)

		mi.set_surface_override_material(surf, smat)
		updated += 1

	_actor_states[aid] = {"enabled": true, "preset": preset_id, "surfaces_updated": updated}
	return {"ok": true, "actor_id": aid, "enabled": true, "preset": preset_id, "surfaces_updated": updated}


func get_state() -> Dictionary:
	return {
		"presets": list_presets(),
		"actors": _actor_states.duplicate(true),
		"uniform_body": _uniform_body_actors.duplicate(true),
	}
