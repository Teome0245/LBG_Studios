# planet_globe_3d.gd — Rendu Globe 3D interactif de Scrapaltai (Ctrl+M)
# Compatible GL Compatibility, isolé via SubViewport.own_world_3d = true (0 coût quand inactif).
extends SubViewportContainer
class_name PlanetGlobe3D

const GLOBE_RADIUS := 5.0
const WORLD_MIN := -32000.0
const WORLD_MAX := 32000.0
const WORLD_SPAN := 64000.0
const HUB := Vector3(4749.0, 0.0, -737.0)

var _viewport: SubViewport
var _world_root: Node3D
var _sun_light: DirectionalLight3D
var _camera_pivot: Node3D
var _camera: Camera3D
var _planet_root: Node3D
var _planet_mesh_inst: MeshInstance3D
var _planet_mat: StandardMaterial3D
var _beacons_root: Node3D
var _trails_mm: MultiMeshInstance3D
var _buildings_mm: MultiMeshInstance3D
var _waypoints_mm: MultiMeshInstance3D
var _stars_mm: MultiMeshInstance3D
var _player_anchor: Node3D
var _player_halo: MeshInstance3D
var _player_label: Label3D

var _built: bool = false
var _active: bool = false
var _auto_rotate: bool = false
var _show_overlays: bool = true

var _yaw: float = 0.0
var _pitch: float = -0.16
var _zoom_dist: float = 15.2
var _dragging: bool = false
var _last_click_ms: int = 0
var _game_hour: float = 12.0


func _ready() -> void:
	stretch = true
	visible = false
	mouse_filter = Control.MOUSE_FILTER_STOP
	_ensure_scene_built()
	set_process(false)


func _ensure_scene_built() -> void:
	if _built:
		return
	_built = true

	_viewport = SubViewport.new()
	_viewport.name = "GlobeViewport"
	_viewport.own_world_3d = true
	_viewport.transparent_bg = false
	_viewport.msaa_3d = Viewport.MSAA_2X
	_viewport.render_target_update_mode = SubViewport.UPDATE_DISABLED
	add_child(_viewport)

	_world_root = Node3D.new()
	_world_root.name = "WorldRoot"
	_viewport.add_child(_world_root)

	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.025, 0.032, 0.055, 1.0)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.36, 0.32, 0.28, 1.0)
	env.ambient_light_energy = 0.55

	var world_env := WorldEnvironment.new()
	world_env.name = "WorldEnvironment"
	world_env.environment = env
	_world_root.add_child(world_env)

	_sun_light = DirectionalLight3D.new()
	_sun_light.name = "SunLight"
	_sun_light.light_color = Color(1.0, 0.92, 0.82, 1.0)
	_sun_light.light_energy = 1.65
	_world_root.add_child(_sun_light)

	var fill_light := DirectionalLight3D.new()
	fill_light.name = "FillLight"
	fill_light.light_color = Color(0.30, 0.48, 0.78, 1.0)
	fill_light.light_energy = 0.30
	fill_light.rotation = Vector3(0.4, PI * 0.75, 0.0)
	_world_root.add_child(fill_light)

	_camera_pivot = Node3D.new()
	_camera_pivot.name = "CameraPivot"
	_world_root.add_child(_camera_pivot)

	_camera = Camera3D.new()
	_camera.name = "Camera3D"
	_camera.fov = 42.0
	_camera.current = true
	_camera_pivot.add_child(_camera)

	_planet_root = Node3D.new()
	_planet_root.name = "PlanetRoot"
	_world_root.add_child(_planet_root)

	_build_starfield()
	_build_globe_mesh()
	_build_atmosphere()
	_build_overlay_multimeshes()
	_build_beacons_and_player()
	_update_sun_direction()
	_apply_camera_transform()


func set_active(active: bool) -> void:
	_ensure_scene_built()
	_active = active
	visible = active
	set_process(active)
	if _viewport:
		_viewport.render_target_update_mode = (
			SubViewport.UPDATE_ALWAYS if active else SubViewport.UPDATE_DISABLED
		)
	if not active:
		_dragging = false


func is_active() -> bool:
	return _active


func is_auto_rotate() -> bool:
	return _auto_rotate


func is_overlays_visible() -> bool:
	return _show_overlays


func toggle_auto_rotate() -> bool:
	_auto_rotate = not _auto_rotate
	return _auto_rotate


func toggle_overlays() -> bool:
	_show_overlays = not _show_overlays
	if _trails_mm:
		_trails_mm.visible = _show_overlays
	if _buildings_mm:
		_buildings_mm.visible = _show_overlays
	if _waypoints_mm:
		_waypoints_mm.visible = _show_overlays
	return _show_overlays


func set_planet_texture(tex: Texture2D) -> void:
	_ensure_scene_built()
	var resolved := tex
	if resolved == null:
		resolved = _load_texture_fallback()
	if resolved != null and _planet_mat != null:
		_planet_mat.albedo_texture = resolved
		_planet_mat.albedo_color = Color.WHITE


func set_game_hour(gh: float) -> void:
	_game_hour = gh
	if _built:
		_update_sun_direction()


func focus_hub() -> void:
	_zoom_dist = 14.5
	focus_world_xz(HUB.x, HUB.z)


func focus_world_xz(wx: float, wz: float) -> void:
	_ensure_scene_built()
	var uv := _world_xz_to_uv(wx, wz)
	_yaw = (uv.x - 0.5) * TAU
	_pitch = clampf((uv.y - 0.5) * PI, -1.35, 1.35)
	_apply_camera_transform()


func get_camera_state() -> Dictionary:
	return {
		"yaw": _yaw,
		"pitch": _pitch,
		"zoom_dist": _zoom_dist,
		"auto_rotate": _auto_rotate,
		"overlays": _show_overlays,
		"active": _active,
	}


func set_settlements(settlements: Array) -> void:
	_ensure_scene_built()
	if _beacons_root == null:
		return
	for child in _beacons_root.get_children():
		child.queue_free()

	for item: Variant in settlements:
		if not (item is Dictionary):
			continue
		var s: Dictionary = item
		var sid := str(s.get("id", ""))
		var label_txt := str(s.get("label", sid))
		var role := str(s.get("role", "landmark"))
		var wx := float(s.get("x", 0.0))
		var wz := float(s.get("z", 0.0))

		var surface_pos := _world_xz_to_sphere_pos(wx, wz, 0.0)
		var normal := surface_pos.normalized()
		var col := _role_color(role, sid)
		var pillar_h := 0.34 if sid == "city:lost_heaven" else 0.22

		var anchor := Node3D.new()
		anchor.name = sid.replace(":", "_")
		anchor.position = surface_pos
		anchor.basis = _basis_from_normal(normal)
		_beacons_root.add_child(anchor)

		var cyl := CylinderMesh.new()
		cyl.top_radius = 0.018
		cyl.bottom_radius = 0.042
		cyl.height = pillar_h

		var mat := StandardMaterial3D.new()
		mat.albedo_color = col
		mat.emission_enabled = true
		mat.emission = col
		mat.emission_energy_multiplier = 1.5 if sid == "city:lost_heaven" else 1.05

		var spire := MeshInstance3D.new()
		spire.mesh = cyl
		spire.material_override = mat
		spire.position = Vector3(0.0, pillar_h * 0.5, 0.0)
		anchor.add_child(spire)

		var lbl := Label3D.new()
		lbl.text = label_txt
		lbl.position = Vector3(0.0, pillar_h + 0.14, 0.0)
		lbl.font_size = 28 if sid == "city:lost_heaven" else 22
		lbl.pixel_size = 0.0042
		lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		lbl.modulate = col.lightened(0.25)
		lbl.outline_modulate = Color(0.02, 0.03, 0.06, 0.92)
		lbl.outline_size = 6
		anchor.add_child(lbl)


func set_live_overlays(buildings: Array, trails: Array) -> void:
	_ensure_scene_built()
	if _trails_mm and _trails_mm.multimesh:
		var trail_pts: Array[Vector2] = []
		for tr_v: Variant in trails:
			if not (tr_v is Dictionary):
				continue
			var tr: Dictionary = tr_v
			var tx: float
			var tz: float
			if tr.has("world_x") or tr.has("x"):
				tx = float(tr.get("world_x", tr.get("x", 0.0)))
				tz = float(tr.get("world_z", tr.get("z", 0.0)))
			else:
				var cell_m := float(tr.get("cell_size_m", 25.0))
				tx = float(tr.get("grid_x", 0.0)) * cell_m
				tz = float(tr.get("grid_z", 0.0)) * cell_m
			trail_pts.append(Vector2(tx, tz))

		var t_mm := _trails_mm.multimesh
		t_mm.instance_count = trail_pts.size()
		for i in range(trail_pts.size()):
			var pt := trail_pts[i]
			var pos := _world_xz_to_sphere_pos(pt.x, pt.y, 0.022)
			t_mm.set_instance_transform(i, Transform3D(_basis_from_normal(pos.normalized()), pos))

	if _buildings_mm and _buildings_mm.multimesh:
		var b_pts: Array[Vector2] = []
		for b_v: Variant in buildings:
			if not (b_v is Dictionary):
				continue
			var bd: Dictionary = b_v
			if not bool(bd.get("active", true)):
				continue
			b_pts.append(Vector2(float(bd.get("pos_x", 0.0)), float(bd.get("pos_z", 0.0))))

		var b_mm := _buildings_mm.multimesh
		b_mm.instance_count = b_pts.size()
		for i in range(b_pts.size()):
			var bp := b_pts[i]
			var pos := _world_xz_to_sphere_pos(bp.x, bp.y, 0.045)
			b_mm.set_instance_transform(i, Transform3D(_basis_from_normal(pos.normalized()), pos))


func set_waypoints(waypoints: Array) -> void:
	_ensure_scene_built()
	if _waypoints_mm == null or _waypoints_mm.multimesh == null:
		return
	var valid: Array[Vector2] = []
	for item: Variant in waypoints:
		if item is Dictionary:
			var wp: Dictionary = item
			valid.append(Vector2(float(wp.get("x", 0.0)), float(wp.get("z", 0.0))))

	var w_mm := _waypoints_mm.multimesh
	w_mm.instance_count = valid.size()
	for i in range(valid.size()):
		var pt := valid[i]
		var pos := _world_xz_to_sphere_pos(pt.x, pt.y, 0.14)
		w_mm.set_instance_transform(i, Transform3D(_basis_from_normal(pos.normalized()), pos))


func update_player_marker(px: float, pz: float, display_name: String) -> void:
	_ensure_scene_built()
	if _player_anchor == null:
		return
	var pos := _world_xz_to_sphere_pos(px, pz, 0.0)
	_player_anchor.position = pos
	_player_anchor.basis = _basis_from_normal(pos.normalized())
	if _player_label:
		_player_label.text = "● %s (Vous)" % display_name


func _world_xz_to_uv(wx: float, wz: float) -> Vector2:
	var u := clampf((wx - WORLD_MIN) / WORLD_SPAN, 0.0, 1.0)
	var v_img := clampf((WORLD_MAX - wz) / WORLD_SPAN, 0.02, 0.98)
	return Vector2(u, v_img)


func _uv_to_sphere_dir(u: float, v_img: float) -> Vector3:
	var lon := (u - 0.5) * TAU
	var lat := (0.5 - v_img) * PI
	var cos_lat := cos(lat)
	return Vector3(cos_lat * sin(lon), sin(lat), cos_lat * cos(lon)).normalized()


func _world_xz_to_sphere_pos(wx: float, wz: float, height_offset: float = 0.0) -> Vector3:
	var uv := _world_xz_to_uv(wx, wz)
	return _uv_to_sphere_dir(uv.x, uv.y) * (GLOBE_RADIUS + height_offset)


func _basis_from_normal(up_dir: Vector3) -> Basis:
	var n := up_dir.normalized()
	var ref := Vector3.UP if absf(n.dot(Vector3.UP)) < 0.94 else Vector3.RIGHT
	var x_axis := ref.cross(n).normalized()
	var z_axis := n.cross(x_axis).normalized()
	return Basis(x_axis, n, z_axis)


func _role_color(role: String, sid: String) -> Color:
	if sid == "city:lost_heaven":
		return Color(0.18, 0.92, 1.0)
	match role:
		"capital":
			return Color(0.82, 0.48, 1.0)
		"village":
			return Color(1.0, 0.80, 0.28)
		"outpost":
			return Color(1.0, 0.44, 0.26)
		_:
			return Color(0.65, 0.90, 0.55)


func _build_globe_mesh() -> void:
	var seg_lon := 72
	var seg_lat := 36
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)

	for j in range(seg_lat):
		var v0 := float(j) / float(seg_lat)
		var v1 := float(j + 1) / float(seg_lat)
		for i in range(seg_lon):
			var u0 := float(i) / float(seg_lon)
			var u1 := float(i + 1) / float(seg_lon)

			var d00 := _uv_to_sphere_dir(u0, v0)
			var d10 := _uv_to_sphere_dir(u1, v0)
			var d01 := _uv_to_sphere_dir(u0, v1)
			var d11 := _uv_to_sphere_dir(u1, v1)

			st.set_normal(d00)
			st.set_uv(Vector2(u0, v0))
			st.add_vertex(d00 * GLOBE_RADIUS)

			st.set_normal(d10)
			st.set_uv(Vector2(u1, v0))
			st.add_vertex(d10 * GLOBE_RADIUS)

			st.set_normal(d11)
			st.set_uv(Vector2(u1, v1))
			st.add_vertex(d11 * GLOBE_RADIUS)

			st.set_normal(d00)
			st.set_uv(Vector2(u0, v0))
			st.add_vertex(d00 * GLOBE_RADIUS)

			st.set_normal(d11)
			st.set_uv(Vector2(u1, v1))
			st.add_vertex(d11 * GLOBE_RADIUS)

			st.set_normal(d01)
			st.set_uv(Vector2(u0, v1))
			st.add_vertex(d01 * GLOBE_RADIUS)

	_planet_mat = StandardMaterial3D.new()
	_planet_mat.roughness = 0.88
	_planet_mat.metallic = 0.04
	_planet_mat.albedo_color = Color(0.78, 0.58, 0.36)

	_planet_mesh_inst = MeshInstance3D.new()
	_planet_mesh_inst.name = "PlanetMesh"
	_planet_mesh_inst.mesh = st.commit()
	_planet_mesh_inst.material_override = _planet_mat
	_planet_root.add_child(_planet_mesh_inst)


func _load_texture_fallback() -> Texture2D:
	for res_path in ["res://assets/maps/scrapaltai_planet.png", "res://assets/maps/scrapaltai_planet.jpg"]:
		if ResourceLoader.exists(res_path):
			var loaded := ResourceLoader.load(res_path)
			if loaded is Texture2D:
				return loaded
		var abs_path := ProjectSettings.globalize_path(res_path)
		if FileAccess.file_exists(abs_path):
			var img := Image.load_from_file(abs_path)
			if img != null and not img.is_empty():
				return ImageTexture.create_from_image(img)
	return null


func _build_atmosphere() -> void:
	var atmo := SphereMesh.new()
	atmo.radius = GLOBE_RADIUS * 1.032
	atmo.height = atmo.radius * 2.0
	atmo.radial_segments = 48
	atmo.rings = 24

	var mat := StandardMaterial3D.new()
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.cull_mode = BaseMaterial3D.CULL_FRONT
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color(0.95, 0.58, 0.24, 0.16)

	var atmo_inst := MeshInstance3D.new()
	atmo_inst.name = "Atmosphere"
	atmo_inst.mesh = atmo
	atmo_inst.material_override = mat
	_planet_root.add_child(atmo_inst)


func _build_starfield() -> void:
	var star_mesh := SphereMesh.new()
	star_mesh.radius = 0.075
	star_mesh.height = 0.15
	star_mesh.radial_segments = 6
	star_mesh.rings = 4

	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color(0.92, 0.95, 1.0, 0.88)

	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = star_mesh
	mm.instance_count = 260

	var rng := RandomNumberGenerator.new()
	rng.seed = 2468787
	for i in range(mm.instance_count):
		var dir := Vector3(rng.randf_range(-1.0, 1.0), rng.randf_range(-1.0, 1.0), rng.randf_range(-1.0, 1.0)).normalized()
		var dist := rng.randf_range(36.0, 68.0)
		var sc := rng.randf_range(0.45, 1.3)
		mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3.ONE * sc), dir * dist))

	_stars_mm = MultiMeshInstance3D.new()
	_stars_mm.name = "Starfield"
	_stars_mm.multimesh = mm
	_stars_mm.material_override = mat
	_world_root.add_child(_stars_mm)


func _build_overlay_multimeshes() -> void:
	var trail_mesh := BoxMesh.new()
	trail_mesh.size = Vector3(0.032, 0.032, 0.032)
	var trail_mat := StandardMaterial3D.new()
	trail_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	trail_mat.albedo_color = Color(1.0, 0.72, 0.22, 0.92)
	var t_mm := MultiMesh.new()
	t_mm.transform_format = MultiMesh.TRANSFORM_3D
	t_mm.mesh = trail_mesh
	t_mm.instance_count = 0

	_trails_mm = MultiMeshInstance3D.new()
	_trails_mm.name = "TrailsOverlay"
	_trails_mm.multimesh = t_mm
	_trails_mm.material_override = trail_mat
	_planet_root.add_child(_trails_mm)

	var bldg_mesh := BoxMesh.new()
	bldg_mesh.size = Vector3(0.055, 0.09, 0.055)
	var bldg_mat := StandardMaterial3D.new()
	bldg_mat.albedo_color = Color(0.95, 0.45, 0.62, 1.0)
	bldg_mat.emission_enabled = true
	bldg_mat.emission = Color(0.85, 0.32, 0.48)
	bldg_mat.emission_energy_multiplier = 0.9
	var b_mm := MultiMesh.new()
	b_mm.transform_format = MultiMesh.TRANSFORM_3D
	b_mm.mesh = bldg_mesh
	b_mm.instance_count = 0

	_buildings_mm = MultiMeshInstance3D.new()
	_buildings_mm.name = "BuildingsOverlay"
	_buildings_mm.multimesh = b_mm
	_buildings_mm.material_override = bldg_mat
	_planet_root.add_child(_buildings_mm)

	var wp_mesh := SphereMesh.new()
	wp_mesh.radius = 0.055
	wp_mesh.height = 0.11
	wp_mesh.radial_segments = 8
	wp_mesh.rings = 6
	var wp_mat := StandardMaterial3D.new()
	wp_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	wp_mat.albedo_color = Color(1.0, 0.35, 0.85, 1.0)
	var w_mm := MultiMesh.new()
	w_mm.transform_format = MultiMesh.TRANSFORM_3D
	w_mm.mesh = wp_mesh
	w_mm.instance_count = 0

	_waypoints_mm = MultiMeshInstance3D.new()
	_waypoints_mm.name = "WaypointsOverlay"
	_waypoints_mm.multimesh = w_mm
	_waypoints_mm.material_override = wp_mat
	_planet_root.add_child(_waypoints_mm)


func _build_beacons_and_player() -> void:
	_beacons_root = Node3D.new()
	_beacons_root.name = "SettlementBeacons"
	_planet_root.add_child(_beacons_root)

	_player_anchor = Node3D.new()
	_player_anchor.name = "PlayerMarker"
	_planet_root.add_child(_player_anchor)

	var core_sphere := SphereMesh.new()
	core_sphere.radius = 0.075
	core_sphere.height = 0.15
	core_sphere.radial_segments = 12
	core_sphere.rings = 8
	var p_mat := StandardMaterial3D.new()
	p_mat.albedo_color = Color(0.18, 1.0, 0.48, 1.0)
	p_mat.emission_enabled = true
	p_mat.emission = Color(0.18, 1.0, 0.48)
	p_mat.emission_energy_multiplier = 2.0

	var dot := MeshInstance3D.new()
	dot.mesh = core_sphere
	dot.material_override = p_mat
	dot.position = Vector3(0.0, 0.09, 0.0)
	_player_anchor.add_child(dot)

	var ring := TorusMesh.new()
	ring.inner_radius = 0.11
	ring.outer_radius = 0.145
	ring.rings = 16
	ring.ring_segments = 8
	var h_mat := StandardMaterial3D.new()
	h_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	h_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	h_mat.albedo_color = Color(0.24, 1.0, 0.55, 0.85)

	_player_halo = MeshInstance3D.new()
	_player_halo.mesh = ring
	_player_halo.material_override = h_mat
	_player_halo.position = Vector3(0.0, 0.05, 0.0)
	_player_anchor.add_child(_player_halo)

	_player_label = Label3D.new()
	_player_label.text = "● Joueur (Vous)"
	_player_label.position = Vector3(0.0, 0.36, 0.0)
	_player_label.font_size = 26
	_player_label.pixel_size = 0.0042
	_player_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_player_label.modulate = Color(0.75, 1.0, 0.82, 1.0)
	_player_label.outline_modulate = Color(0.02, 0.08, 0.04, 0.95)
	_player_label.outline_size = 6
	_player_anchor.add_child(_player_label)


func _update_sun_direction() -> void:
	if _sun_light == null:
		return
	var u_noon := fposmod(0.5 + (12.0 - _game_hour) / 24.0, 1.0)
	var sun_lon := (u_noon - 0.5) * TAU
	var sun_dir := Vector3(sin(sun_lon), 0.32, cos(sun_lon)).normalized()
	_sun_light.look_at_from_position(sun_dir * 12.0, Vector3.ZERO, Vector3.UP)


func _apply_camera_transform() -> void:
	if _camera_pivot == null or _camera == null:
		return
	_camera_pivot.rotation = Vector3(_pitch, _yaw, 0.0)
	_camera.position = Vector3(0.0, 0.0, _zoom_dist)


func _gui_input(event: InputEvent) -> void:
	if not _active:
		return
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_WHEEL_UP and mb.pressed:
			_zoom_dist = maxf(6.8, _zoom_dist - 0.8)
			_apply_camera_transform()
			accept_event()
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and mb.pressed:
			_zoom_dist = minf(22.0, _zoom_dist + 0.8)
			_apply_camera_transform()
			accept_event()
		elif mb.button_index == MOUSE_BUTTON_LEFT:
			if mb.pressed:
				var now := Time.get_ticks_msec()
				if now - _last_click_ms < 320:
					focus_hub()
				_last_click_ms = now
				_dragging = true
				_auto_rotate = false
			else:
				_dragging = false
			accept_event()
	elif event is InputEventMouseMotion and _dragging:
		var mm := event as InputEventMouseMotion
		_yaw -= mm.relative.x * 0.0075
		_pitch = clampf(_pitch - mm.relative.y * 0.0075, -1.42, 1.42)
		_apply_camera_transform()
		accept_event()


func _process(delta: float) -> void:
	if not _active:
		return
	if _auto_rotate and not _dragging:
		_yaw += delta * 0.08
		_apply_camera_transform()
	if _player_halo:
		var pulse := 1.0 + 0.28 * ((sin(float(Time.get_ticks_msec()) * 0.007) + 1.0) * 0.5)
		_player_halo.scale = Vector3(pulse, 1.0, pulse)
