class_name PostfxLightingManager
extends RefCounted
## Gestionnaire d'éclairage 3-points / presets cinématiques & profondeur de champ (DoF)
## pour Avatar Studio 3D v2 (Godot 4.6, compatible gl_compatibility & headless).

const LIGHTING_PRESETS: Dictionary = {
	"golden_hour": {
		"key_energy": 1.55,
		"amb_energy": 0.55,
		"key_color": "#ffd29e",
		"bg_color": "#2b1d16",
		"glow_intensity": 0.65,
		"exposure": 1.12,
	},
	"neon_club": {
		"key_energy": 1.35,
		"amb_energy": 0.28,
		"key_color": "#ff4fd8",
		"bg_color": "#090616",
		"glow_intensity": 1.25,
		"exposure": 1.05,
	},
	"soft_studio": {
		"key_energy": 1.20,
		"amb_energy": 0.72,
		"key_color": "#f8fbff",
		"bg_color": "#262b33",
		"glow_intensity": 0.35,
		"exposure": 1.00,
	},
	"candle_noir": {
		"key_energy": 0.65,
		"amb_energy": 0.16,
		"key_color": "#ff9e58",
		"bg_color": "#0a0706",
		"glow_intensity": 0.90,
		"exposure": 0.92,
	},
	"cyber_rim": {
		"key_energy": 1.40,
		"amb_energy": 0.36,
		"key_color": "#45f0ff",
		"bg_color": "#07111e",
		"glow_intensity": 1.15,
		"exposure": 1.08,
	},
}

var _active_preset: String = "soft_studio"
var _dof_enabled: bool = false
var _dof_distance: float = 2.6
var _dof_blur: float = 0.08


func list_presets() -> Array[String]:
	var keys: Array[String] = []
	for k in LIGHTING_PRESETS.keys():
		keys.append(String(k))
	keys.sort()
	return keys


func apply_lighting_preset(
	preset_id: String,
	stage_rig: Variant,
	env: Environment,
	intensity: float = 1.0,
	key_color_override: String = ""
) -> Dictionary:
	var pid: String = preset_id.strip_edges().to_lower()
	if not LIGHTING_PRESETS.has(pid):
		return {"ok": false, "error": "preset lighting inconnu: " + preset_id, "available": list_presets()}

	var p: Dictionary = LIGHTING_PRESETS[pid]
	var mult: float = clampf(intensity, 0.1, 3.0)
	var k_energy: float = float(p["key_energy"]) * mult
	var a_energy: float = float(p["amb_energy"]) * clampf(mult, 0.3, 2.0)
	var col_str: String = key_color_override.strip_edges()
	if col_str == "":
		col_str = String(p["key_color"])
	var k_col: Color = Color.html(col_str)
	var bg_col: Color = Color.html(String(p["bg_color"]))
	var glow_i: float = float(p["glow_intensity"])
	var exp_val: float = float(p["exposure"])

	if stage_rig is DirectionalLight3D:
		var dl: DirectionalLight3D = stage_rig as DirectionalLight3D
		dl.light_energy = k_energy
		dl.light_color = k_col
	elif stage_rig != null and stage_rig is Object:
		var obj: Object = stage_rig as Object
		var kl: Variant = obj.get("key_light")
		if kl is DirectionalLight3D:
			var dl2: DirectionalLight3D = kl as DirectionalLight3D
			dl2.light_energy = k_energy
			dl2.light_color = k_col

	if env != null:
		env.background_color = bg_col
		env.ambient_light_energy = a_energy
		env.glow_enabled = glow_i > 0.0
		env.glow_intensity = glow_i
		env.tonemap_mode = Environment.TONE_MAPPER_ACES
		env.tonemap_exposure = exp_val

	_active_preset = pid
	return {
		"ok": true,
		"preset_id": pid,
		"key_energy": snappedf(k_energy, 0.01),
		"amb_energy": snappedf(a_energy, 0.01),
		"key_color": k_col.to_html(false),
		"glow_intensity": glow_i,
		"exposure": exp_val,
	}


func set_dof(
	cam: Camera3D,
	enabled: bool,
	focus_distance: float = 2.6,
	blur_amount: float = 0.08,
	focus_actor_pos: Variant = null
) -> Dictionary:
	var dist: float = clampf(focus_distance, 0.3, 40.0)
	if cam != null and focus_actor_pos is Vector3:
		var actor_p: Vector3 = focus_actor_pos as Vector3
		dist = clampf(cam.global_position.distance_to(actor_p), 0.3, 40.0)
	elif cam != null and focus_actor_pos is Array:
		var arr: Array = focus_actor_pos as Array
		if arr.size() >= 3:
			var actor_p2 := Vector3(float(arr[0]), float(arr[1]), float(arr[2]))
			dist = clampf(cam.global_position.distance_to(actor_p2), 0.3, 40.0)

	var blur_clamped: float = clampf(blur_amount, 0.0, 0.5)
	_dof_enabled = enabled
	_dof_distance = dist
	_dof_blur = blur_clamped

	if cam != null:
		var attrs: CameraAttributesPractical = cam.attributes as CameraAttributesPractical
		if attrs == null:
			attrs = CameraAttributesPractical.new()
			cam.attributes = attrs
		attrs.dof_blur_far_enabled = enabled
		attrs.dof_blur_far_distance = dist
		attrs.dof_blur_far_transition = maxf(0.5, dist * 0.45)
		attrs.dof_blur_amount = blur_clamped if enabled else 0.0

	return {
		"ok": true,
		"enabled": _dof_enabled,
		"focus_distance": snappedf(_dof_distance, 0.01),
		"blur_amount": snappedf(_dof_blur, 0.001),
	}


func get_state() -> Dictionary:
	return {
		"active_preset": _active_preset,
		"dof_enabled": _dof_enabled,
		"dof_distance": snappedf(_dof_distance, 0.01),
		"dof_blur": snappedf(_dof_blur, 0.001),
		"presets": list_presets(),
	}
