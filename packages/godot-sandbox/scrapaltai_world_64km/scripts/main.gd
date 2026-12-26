# main.gd — Prototype Scrapaltaï 3D 64x64km (Floating Origin + chunks + transition orbitale + colonies .246)
extends Node3D

const MAP_JSON_PATH := "res://assets/scrapaltai_planet_map.json"
const FloatingOriginScript := preload("res://scripts/floating_origin.gd")
const TerrainChunkManagerScript := preload("res://scripts/terrain_chunk_manager.gd")
const OrbitalTransitionScript := preload("res://scripts/orbital_transition.gd")

var _origin: RefCounted = FloatingOriginScript.new()
var _chunks: Node3D
var _orbit: Node3D
var _beacons_root: Node3D
var _camera: Camera3D
var _hud_label: Label

var _focus_world := Vector3(4749.0, 120.0, -737.0)
var _settlements: Array[Dictionary] = []
var _beacon_nodes: Array[Dictionary] = []


func _ready() -> void:
	_setup_env()
	_chunks = TerrainChunkManagerScript.new()
	_chunks.name = "TerrainChunkManager"
	add_child(_chunks)

	_orbit = OrbitalTransitionScript.new()
	_orbit.name = "OrbitalTransition"
	add_child(_orbit)

	_beacons_root = Node3D.new()
	_beacons_root.name = "SettlementBeacons"
	add_child(_beacons_root)

	_camera = Camera3D.new()
	_camera.name = "FreeCamera"
	_camera.far = 25000.0
	_camera.current = true
	add_child(_camera)

	_load_settlements()
	_build_beacons()
	_setup_hud()
	_refresh_world()


func _setup_env() -> void:
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.55, 0.68, 0.84)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.75, 0.68, 0.58)
	env.ambient_light_energy = 0.7

	var we := WorldEnvironment.new()
	we.environment = env
	add_child(we)

	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-42.0, -35.0, 0.0)
	sun.light_energy = 1.4
	add_child(sun)


func _load_settlements() -> void:
	_settlements.clear()
	if not FileAccess.file_exists(MAP_JSON_PATH):
		return
	var raw := FileAccess.get_file_as_string(MAP_JSON_PATH)
	var parsed: Variant = JSON.parse_string(raw)
	if typeof(parsed) != TYPE_DICTIONARY:
		return
	var items: Variant = (parsed as Dictionary).get("settlements", [])
	if typeof(items) != TYPE_ARRAY:
		return
	for s in items:
		if typeof(s) == TYPE_DICTIONARY:
			_settlements.append(s)


func _build_beacons() -> void:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.0, 0.9, 1.0)
	mat.emission_enabled = true
	mat.emission = Color(0.0, 0.9, 1.0)
	mat.emission_energy_multiplier = 1.5

	for s in _settlements:
		var wx := float(s.get("x", 0.0))
		var wz := float(s.get("z", 0.0))
		var wy := _chunks.sample_height(wx, wz)
		var pillar := MeshInstance3D.new()
		var cyl := CylinderMesh.new()
		cyl.top_radius = 6.0
		cyl.bottom_radius = 12.0
		cyl.height = 180.0
		pillar.mesh = cyl
		pillar.material_override = mat

		var lbl := Label3D.new()
		lbl.text = str(s.get("label", s.get("id", "POI")))
		lbl.position = Vector3(0.0, 120.0, 0.0)
		lbl.pixel_size = 1.4
		lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		pillar.add_child(lbl)

		_beacons_root.add_child(pillar)
		_beacon_nodes.append({"node": pillar, "world_pos": Vector3(wx, wy + 90.0, wz)})


func _setup_hud() -> void:
	if DisplayServer.get_name() == "headless":
		return
	var layer := CanvasLayer.new()
	add_child(layer)

	var panel := PanelContainer.new()
	panel.position = Vector2(12, 12)
	layer.add_child(panel)

	var vb := VBoxContainer.new()
	panel.add_child(vb)

	_hud_label = Label.new()
	vb.add_child(_hud_label)

	var hb := HBoxContainer.new()
	vb.add_child(hb)

	for s in _settlements.slice(0, 4):
		var btn := Button.new()
		btn.text = str(s.get("label", "POI"))
		var tx := float(s.get("x", 0.0))
		var tz := float(s.get("z", 0.0))
		btn.pressed.connect(func() -> void:
			_focus_world = _origin.clamp_world(Vector3(tx, maxf(140.0, _chunks.sample_height(tx, tz) + 120.0), tz))
			_refresh_world()
		)
		hb.add_child(btn)

	var orb_btn := Button.new()
	orb_btn.text = "Vue Orbitale"
	orb_btn.pressed.connect(func() -> void:
		_focus_world.y = 6000.0 if _focus_world.y < 3000.0 else 160.0
		_refresh_world()
	)
	hb.add_child(orb_btn)


func _refresh_world() -> void:
	var local_focus := _origin.world_to_local(_focus_world)
	_origin.maybe_recenter(local_focus)
	_chunks.update_focus(_focus_world, _origin)
	var orb := _orbit.evaluate(_focus_world.y)
	_chunks.visible = String(orb["mode"]) != "orbit"

	for b in _beacon_nodes:
		var bn: Node3D = b["node"]
		bn.position = _origin.world_to_local(b["world_pos"])

	var cam_local := _origin.world_to_local(_focus_world)
	_camera.position = cam_local + Vector3(0.0, 45.0, 260.0)
	_camera.look_at(cam_local, Vector3.UP)

	if _hud_label != null:
		_hud_label.text = (
			"Scrapaltaï 64×64km | Logic: (%.0f, %.0f, %.0f) | Origin: (%.0f, %.0f) | Chunks: %d/%d | Mode: %s"
			% [
				_focus_world.x, _focus_world.y, _focus_world.z,
				_origin.origin_offset.x, _origin.origin_offset.z,
				_chunks.get_active_chunk_count(), _chunks.get_total_chunk_count(),
				orb["mode"],
			]
		)


func _process(delta: float) -> void:
	var move := Vector3.ZERO
	if Input.is_key_pressed(KEY_W) or Input.is_key_pressed(KEY_UP):
		move.z -= 1.0
	if Input.is_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN):
		move.z += 1.0
	if Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT):
		move.x -= 1.0
	if Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT):
		move.x += 1.0
	if Input.is_key_pressed(KEY_E):
		move.y += 1.0
	if Input.is_key_pressed(KEY_Q):
		move.y -= 1.0

	if move != Vector3.ZERO:
		var speed := 900.0 if Input.is_key_pressed(KEY_SHIFT) else 320.0
		_focus_world = _origin.clamp_world(_focus_world + move.normalized() * speed * delta)
		_focus_world.y = clampf(_focus_world.y, 40.0, 8000.0)
		_refresh_world()
