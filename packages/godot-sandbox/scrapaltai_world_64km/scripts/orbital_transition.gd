# orbital_transition.gd — Transition fluide terrain chunké 64x64km <-> globe orbital Scrapaltaï
extends Node3D
class_name OrbitalTransition

const ORBIT_START_ALT := 2500.0
const ORBIT_FULL_ALT := 5500.0
const GLOBE_RADIUS := 1800.0
const PLANET_TEX_PATH := "res://assets/scrapaltai_planet.jpg"

var _globe: MeshInstance3D = null


func _init() -> void:
	_globe = MeshInstance3D.new()
	_globe.name = "ScrapaltaiOrbitalGlobe"
	var sphere := SphereMesh.new()
	sphere.radius = GLOBE_RADIUS
	sphere.height = GLOBE_RADIUS * 2.0
	sphere.radial_segments = 48
	sphere.rings = 24
	_globe.mesh = sphere

	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.76, 0.56, 0.38)
	mat.roughness = 0.88
	if FileAccess.file_exists(PLANET_TEX_PATH):
		var img := Image.new()
		if img.load(ProjectSettings.globalize_path(PLANET_TEX_PATH)) == OK and not img.is_empty():
			mat.albedo_texture = ImageTexture.create_from_image(img)
			mat.albedo_color = Color.WHITE
	_globe.material_override = mat
	_globe.visible = false
	add_child(_globe)


func evaluate(altitude_m: float) -> Dictionary:
	var blend := clampf((altitude_m - ORBIT_START_ALT) / (ORBIT_FULL_ALT - ORBIT_START_ALT), 0.0, 1.0)
	var mode := "surface"
	if altitude_m >= ORBIT_FULL_ALT:
		mode = "orbit"
	elif altitude_m >= ORBIT_START_ALT:
		mode = "transition"
	if _globe != null:
		_globe.visible = blend > 0.01
		_globe.position = Vector3(0.0, -GLOBE_RADIUS * 0.65, 0.0)
	return {"blend": blend, "mode": mode}
