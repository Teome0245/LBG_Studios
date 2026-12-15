extends Node3D
## Scrapaltai Sphere 3D — Prototype Godot 4.6 (Gladys Sandbox)
## Projette la planète Scrapaltaï (64x64 km) et les données live de prime-hub (.246:8787)
## sur un globe 3D interactif avec Jolt Physics, balises de colonies, bâtiments et pistes.

const GLOBE_RADIUS := 5.0
const WORLD_MIN := -32000.0
const WORLD_MAX := 32000.0
const WORLD_SPAN := 64000.0
const HUB_BASE_URL := "http://192.168.0.246:8787"

const PLANET_JSON_PATH := "res://assets/scrapaltai_planet_map.json"
const PLANET_TEX_PATH := "res://assets/scrapaltai_planet.jpg"

const SETTLEMENT_LIVE_KEYS := {
	"city:lost_heaven": "lost_heaven",
	"city:anchor_ridge": "anchor_ridge",
	"city:canyon_epaves": "canyon_camp",
	"city:ferme_humidite": "moisture_farm",
	"city:mos_espa_bazar": "mos_eisley",
	"city:oasis_al_khali": "nomad_red_wind",
	"city:ksar_nomade": "outpost_ksar",
	"city:avant_poste_zalem": "outpost_zalem",
}

@onready var _camera_pivot: Node3D = $CameraPivot
@onready var _camera: Camera3D = $CameraPivot/Camera3D
@onready var _planet_root: Node3D = $PlanetRoot

var _planet_mesh_inst: MeshInstance3D
var _atmo_mesh_inst: MeshInstance3D
var _beacons_root: Node3D
var _buildings_mm: MultiMeshInstance3D
var _trails_mm: MultiMeshInstance3D
var _stars_mm: MultiMeshInstance3D

var _settlements: Array[Dictionary] = []
var _beacon_labels: Dictionary = {}
var _demographics_by_settlement: Dictionary = {}
var _active_npcs: int = 0
var _population_cap: int = 600
var _game_day: int = 0
var _event_title: String = ""
var _urbanism_count: int = 0
var _trails_count: int = 0

var _yaw: float = 0.0
var _pitch: float = -0.18
var _zoom_dist: float = 15.5
var _dragging: bool = false
var _auto_rotate: bool = true
var _show_overlays: bool = true

var _hud_status_label: Label
var _hud_event_label: Label
var _hud_list_vbox: VBoxContainer

var _capture_path: String = ""
var _capture_pending_http: int = 0
var _capture_elapsed: float = 0.0
var _capture_wait_frames: int = -1
var _poll_timer: float = 0.0


func _ready() -> void:
	_capture_path = _parse_capture_arg()
	_build_starfield()
	_build_globe_mesh()
	_build_atmosphere()
	_build_overlay_multimeshes()
	_load_planet_json()
	_build_beacons()
	_build_hud()
	_focus_world_coords(4749.0, -737.0)
	_apply_camera_transform()

	if _capture_path != "":
		_auto_rotate = false

	_fetch_live_world()


func _parse_capture_arg() -> String:
	var all_args := PackedStringArray()
	all_args.append_array(OS.get_cmdline_user_args())
	all_args.append_array(OS.get_cmdline_args())
	for i in range(all_args.size()):
		var arg := all_args[i]
		if arg.begins_with("--capture="):
			return arg.substr(10).strip_edges()
		if arg == "--capture" and i + 1 < all_args.size():
			return all_args[i + 1].strip_edges()
	return ""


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


func _build_globe_mesh() -> void:
	var seg_lon := 96
	var seg_lat := 48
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

			# Triangle 1 (sens horaire vu de l'extérieur = face avant Godot)
			st.set_normal(d00)
			st.set_uv(Vector2(u0, v0))
			st.add_vertex(d00 * GLOBE_RADIUS)

			st.set_normal(d10)
			st.set_uv(Vector2(u1, v0))
			st.add_vertex(d10 * GLOBE_RADIUS)

			st.set_normal(d11)
			st.set_uv(Vector2(u1, v1))
			st.add_vertex(d11 * GLOBE_RADIUS)

			# Triangle 2
			st.set_normal(d00)
			st.set_uv(Vector2(u0, v0))
			st.add_vertex(d00 * GLOBE_RADIUS)

			st.set_normal(d11)
			st.set_uv(Vector2(u1, v1))
			st.add_vertex(d11 * GLOBE_RADIUS)

			st.set_normal(d01)
			st.set_uv(Vector2(u0, v1))
			st.add_vertex(d01 * GLOBE_RADIUS)

	var globe_mesh := st.commit()
	var mat := StandardMaterial3D.new()
	mat.roughness = 0.88
	mat.metallic = 0.04
	var tex := _load_texture_direct(PLANET_TEX_PATH)
	if tex != null:
		mat.albedo_texture = tex
	else:
		mat.albedo_color = Color(0.76, 0.56, 0.36)

	_planet_mesh_inst = MeshInstance3D.new()
	_planet_mesh_inst.name = "PlanetMesh"
	_planet_mesh_inst.mesh = globe_mesh
	_planet_mesh_inst.material_override = mat
	_planet_root.add_child(_planet_mesh_inst)


func _load_texture_direct(res_path: String) -> Texture2D:
	var abs_path := ProjectSettings.globalize_path(res_path)
	if FileAccess.file_exists(abs_path):
		var img := Image.load_from_file(abs_path)
		if img != null and not img.is_empty():
			return ImageTexture.create_from_image(img)
	if ResourceLoader.exists(res_path):
		var loaded := ResourceLoader.load(res_path)
		if loaded is Texture2D:
			return loaded
	return null


func _build_atmosphere() -> void:
	var atmo := SphereMesh.new()
	atmo.radius = GLOBE_RADIUS * 1.032
	atmo.height = atmo.radius * 2.0
	atmo.radial_segments = 64
	atmo.rings = 32

	var mat := StandardMaterial3D.new()
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.cull_mode = BaseMaterial3D.CULL_FRONT
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color(0.95, 0.58, 0.24, 0.16)

	_atmo_mesh_inst = MeshInstance3D.new()
	_atmo_mesh_inst.name = "Atmosphere"
	_atmo_mesh_inst.mesh = atmo
	_atmo_mesh_inst.material_override = mat
	_planet_root.add_child(_atmo_mesh_inst)


func _build_starfield() -> void:
	var star_mesh := SphereMesh.new()
	star_mesh.radius = 0.08
	star_mesh.height = 0.16
	star_mesh.radial_segments = 6
	star_mesh.rings = 4

	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color(0.92, 0.95, 1.0, 0.88)

	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = star_mesh
	mm.instance_count = 360

	var rng := RandomNumberGenerator.new()
	rng.seed = 2468787
	for i in range(mm.instance_count):
		var dir := Vector3(rng.randf_range(-1.0, 1.0), rng.randf_range(-1.0, 1.0), rng.randf_range(-1.0, 1.0)).normalized()
		var dist := rng.randf_range(38.0, 72.0)
		var sc := rng.randf_range(0.45, 1.35)
		var xform := Transform3D(Basis.IDENTITY.scaled(Vector3.ONE * sc), dir * dist)
		mm.set_instance_transform(i, xform)

	_stars_mm = MultiMeshInstance3D.new()
	_stars_mm.name = "Starfield"
	_stars_mm.multimesh = mm
	_stars_mm.material_override = mat
	add_child(_stars_mm)


func _build_overlay_multimeshes() -> void:
	# Pistes / caravanes (points lumineux ambre)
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

	# Bâtiments émergents PNJ (blocs terracotta orientés selon la normale)
	var bldg_mesh := BoxMesh.new()
	bldg_mesh.size = Vector3(0.055, 0.09, 0.055)
	var bldg_mat := StandardMaterial3D.new()
	bldg_mat.albedo_color = Color(0.95, 0.42, 0.28, 1.0)
	bldg_mat.emission_enabled = true
	bldg_mat.emission = Color(0.85, 0.3, 0.16)
	bldg_mat.emission_energy_multiplier = 0.85
	var b_mm := MultiMesh.new()
	b_mm.transform_format = MultiMesh.TRANSFORM_3D
	b_mm.mesh = bldg_mesh
	b_mm.instance_count = 0

	_buildings_mm = MultiMeshInstance3D.new()
	_buildings_mm.name = "BuildingsOverlay"
	_buildings_mm.multimesh = b_mm
	_buildings_mm.material_override = bldg_mat
	_planet_root.add_child(_buildings_mm)


func _load_planet_json() -> void:
	_settlements.clear()
	var abs_path := ProjectSettings.globalize_path(PLANET_JSON_PATH)
	if not FileAccess.file_exists(abs_path):
		return
	var raw := FileAccess.get_file_as_string(abs_path)
	var parsed: Variant = JSON.parse_string(raw)
	if not (parsed is Dictionary):
		return
	var raw_list: Variant = parsed.get("settlements", [])
	if raw_list is Array:
		for item in raw_list:
			if item is Dictionary:
				_settlements.append(item)


func _role_color(role: String, sid: String) -> Color:
	if sid == "city:lost_heaven":
		return Color(0.18, 0.92, 1.0)
	match role:
		"capital":
			return Color(0.82, 0.48, 1.0)
		"village":
			return Color(1.0, 0.8, 0.28)
		"outpost":
			return Color(1.0, 0.44, 0.26)
		_:
			return Color(0.65, 0.9, 0.55)


func _basis_from_normal(up_dir: Vector3) -> Basis:
	var n := up_dir.normalized()
	var ref := Vector3.UP if absf(n.dot(Vector3.UP)) < 0.94 else Vector3.RIGHT
	var x_axis := ref.cross(n).normalized()
	var z_axis := n.cross(x_axis).normalized()
	return Basis(x_axis, n, z_axis)


func _build_beacons() -> void:
	_beacons_root = Node3D.new()
	_beacons_root.name = "SettlementBeacons"
	_planet_root.add_child(_beacons_root)
	_beacon_labels.clear()

	for s in _settlements:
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
		mat.emission_energy_multiplier = 1.6 if sid == "city:lost_heaven" else 1.1

		var spire := MeshInstance3D.new()
		spire.mesh = cyl
		spire.material_override = mat
		spire.position = Vector3(0, pillar_h * 0.5, 0)
		anchor.add_child(spire)

		var lbl := Label3D.new()
		lbl.text = label_txt
		lbl.position = Vector3(0, pillar_h + 0.14, 0)
		lbl.font_size = 28 if sid == "city:lost_heaven" else 22
		lbl.pixel_size = 0.0042
		lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		lbl.no_depth_test = false
		lbl.modulate = col.lightened(0.25)
		lbl.outline_modulate = Color(0.02, 0.03, 0.06, 0.92)
		lbl.outline_size = 6
		anchor.add_child(lbl)
		_beacon_labels[sid] = {"label3d": lbl, "base_name": label_txt}


func _build_hud() -> void:
	var layer := CanvasLayer.new()
	layer.name = "HUD"
	add_child(layer)

	var panel := PanelContainer.new()
	panel.position = Vector2(16, 16)
	panel.custom_minimum_size = Vector2(360, 0)
	var style := StyleBoxFlat.new()
	style.bg_color = Color(0.04, 0.06, 0.11, 0.82)
	style.border_color = Color(0.95, 0.62, 0.25, 0.65)
	style.set_border_width_all(1)
	style.set_corner_radius_all(8)
	style.set_content_margin_all(12)
	panel.add_theme_stylebox_override("panel", style)
	layer.add_child(panel)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 6)
	panel.add_child(vbox)

	var title := Label.new()
	title.text = "SCRAPALTAÏ · GLOBE 3D LIVE (.246:8787)"
	title.add_theme_font_size_override("font_size", 15)
	title.add_theme_color_override("font_color", Color(1.0, 0.78, 0.35))
	vbox.add_child(title)

	_hud_status_label = Label.new()
	_hud_status_label.text = "Connexion prime-hub .246:8787..."
	_hud_status_label.add_theme_font_size_override("font_size", 13)
	_hud_status_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	vbox.add_child(_hud_status_label)

	_hud_event_label = Label.new()
	_hud_event_label.text = "Souris: orbite/zoom · Espace: rotation · R: Lost Heaven · T: calques"
	_hud_event_label.add_theme_font_size_override("font_size", 11)
	_hud_event_label.add_theme_color_override("font_color", Color(0.68, 0.82, 0.96))
	_hud_event_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	vbox.add_child(_hud_event_label)

	var sep := HSeparator.new()
	vbox.add_child(sep)

	var scroll := ScrollContainer.new()
	scroll.custom_minimum_size = Vector2(336, 220)
	vbox.add_child(scroll)

	_hud_list_vbox = VBoxContainer.new()
	_hud_list_vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_hud_list_vbox.add_theme_constant_override("separation", 3)
	scroll.add_child(_hud_list_vbox)

	for s in _settlements:
		var sid := str(s.get("id", ""))
		var label_txt := str(s.get("label", sid))
		var wx := float(s.get("x", 0.0))
		var wz := float(s.get("z", 0.0))
		var btn := Button.new()
		btn.text = label_txt
		btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
		btn.add_theme_font_size_override("font_size", 12)
		btn.pressed.connect(func() -> void:
			_auto_rotate = false
			_focus_world_coords(wx, wz)
		)
		_hud_list_vbox.add_child(btn)


func _refresh_hud_text() -> void:
	if _hud_status_label == null:
		return
	_hud_status_label.text = (
		"Jour %d · PNJ actifs : %d / %d\n"
		+ "Bâtiments émergents : %d · Cellules pistes : %d"
	) % [_game_day, _active_npcs, _population_cap, _urbanism_count, _trails_count]
	if _event_title != "":
		_hud_event_label.text = "Événement monde : %s" % _event_title

	for sid in _beacon_labels.keys():
		var info: Dictionary = _beacon_labels[sid]
		var lbl3d: Label3D = info["label3d"]
		var base_name: String = info["base_name"]
		var live_key := str(SETTLEMENT_LIVE_KEYS.get(sid, ""))
		if live_key != "" and _demographics_by_settlement.has(live_key):
			var pop := int(_demographics_by_settlement[live_key])
			lbl3d.text = "%s\n(%d PNJ)" % [base_name, pop]
		else:
			lbl3d.text = base_name


func _fetch_live_world() -> void:
	_capture_pending_http = 4 if _capture_path != "" else 0
	_http_get("/healthz", _on_healthz_done)
	_http_get("/v1/world/demographics", _on_demographics_done)
	_http_get("/v1/world/urbanism", _on_urbanism_done)
	_http_get("/v1/world/trails?limit=1200", _on_trails_done)


func _http_get(path: String, cb: Callable) -> void:
	var req := HTTPRequest.new()
	req.timeout = 4.0
	add_child(req)
	req.request_completed.connect(func(result: int, code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
		req.queue_free()
		if _capture_pending_http > 0:
			_capture_pending_http -= 1
		if result == HTTPRequest.RESULT_SUCCESS and code >= 200 and code < 300:
			var parsed: Variant = JSON.parse_string(body.get_string_from_utf8())
			if parsed is Dictionary:
				cb.call(parsed)
	)
	var err := req.request(HUB_BASE_URL + path)
	if err != OK:
		req.queue_free()
		if _capture_pending_http > 0:
			_capture_pending_http -= 1


func _on_healthz_done(data: Dictionary) -> void:
	var ev: Variant = data.get("active_event", {})
	if ev is Dictionary and bool(ev.get("active", false)):
		_event_title = str(ev.get("title", ""))
	_refresh_hud_text()


func _on_demographics_done(data: Dictionary) -> void:
	_active_npcs = int(data.get("active_npcs", 0))
	_population_cap = int(data.get("population_cap", 600))
	_game_day = int(data.get("game_day", 0))
	var by_s: Variant = data.get("by_settlement", {})
	if by_s is Dictionary:
		_demographics_by_settlement = by_s
	_refresh_hud_text()


func _on_urbanism_done(data: Dictionary) -> void:
	var structs: Variant = data.get("structures", [])
	if not (structs is Array):
		return
	var valid: Array[Dictionary] = []
	for item in structs:
		if item is Dictionary:
			valid.append(item)
	_urbanism_count = valid.size()
	var mm := _buildings_mm.multimesh
	mm.instance_count = valid.size()
	for i in range(valid.size()):
		var b := valid[i]
		var wx := float(b.get("pos_x", 0.0))
		var wz := float(b.get("pos_z", 0.0))
		var pos := _world_xz_to_sphere_pos(wx, wz, 0.045)
		var basis := _basis_from_normal(pos.normalized())
		mm.set_instance_transform(i, Transform3D(basis, pos))
	_refresh_hud_text()


func _on_trails_done(data: Dictionary) -> void:
	var cell_size := float(data.get("cell_size_m", 25.0))
	var trails: Variant = data.get("trails", [])
	if not (trails is Array):
		return
	var valid: Array[Dictionary] = []
	for item in trails:
		if item is Dictionary:
			valid.append(item)
	_trails_count = valid.size()
	var mm := _trails_mm.multimesh
	mm.instance_count = valid.size()
	for i in range(valid.size()):
		var t := valid[i]
		var wx := float(t.get("grid_x", 0.0)) * cell_size
		var wz := float(t.get("grid_z", 0.0)) * cell_size
		var pos := _world_xz_to_sphere_pos(wx, wz, 0.022)
		var basis := _basis_from_normal(pos.normalized())
		mm.set_instance_transform(i, Transform3D(basis, pos))
	_refresh_hud_text()


func _focus_world_coords(wx: float, wz: float) -> void:
	var uv := _world_xz_to_uv(wx, wz)
	_yaw = (uv.x - 0.5) * TAU
	_pitch = (uv.y - 0.5) * PI
	_pitch = clampf(_pitch, -1.35, 1.35)
	_apply_camera_transform()


func _apply_camera_transform() -> void:
	_camera_pivot.rotation = Vector3(_pitch, _yaw, 0.0)
	_camera.position = Vector3(0.0, 0.0, _zoom_dist)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT:
			_dragging = mb.pressed
			if mb.pressed:
				_auto_rotate = false
		elif mb.button_index == MOUSE_BUTTON_WHEEL_UP and mb.pressed:
			_zoom_dist = maxf(6.8, _zoom_dist - 0.8)
			_apply_camera_transform()
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and mb.pressed:
			_zoom_dist = minf(22.0, _zoom_dist + 0.8)
			_apply_camera_transform()
	elif event is InputEventMouseMotion and _dragging:
		var mm := event as InputEventMouseMotion
		_yaw -= mm.relative.x * 0.0075
		_pitch = clampf(_pitch - mm.relative.y * 0.0075, -1.42, 1.42)
		_apply_camera_transform()
	elif event is InputEventKey and event.pressed and not event.echo:
		var ke := event as InputEventKey
		if ke.keycode == KEY_SPACE:
			_auto_rotate = not _auto_rotate
		elif ke.keycode == KEY_R:
			_auto_rotate = false
			_zoom_dist = 15.5
			_focus_world_coords(4749.0, -737.0)
		elif ke.keycode == KEY_T:
			_show_overlays = not _show_overlays
			_trails_mm.visible = _show_overlays
			_buildings_mm.visible = _show_overlays


func _process(delta: float) -> void:
	if _auto_rotate and not _dragging:
		_yaw += delta * 0.08
		_apply_camera_transform()

	_poll_timer += delta
	if _poll_timer >= 30.0 and _capture_path == "":
		_poll_timer = 0.0
		_fetch_live_world()

	if _capture_path != "":
		_capture_elapsed += delta
		if _capture_wait_frames < 0:
			if _capture_pending_http <= 0 or _capture_elapsed >= 2.5:
				_capture_wait_frames = 4
		elif _capture_wait_frames > 0:
			_capture_wait_frames -= 1
		else:
			_save_capture_and_quit()


func _save_capture_and_quit() -> void:
	var vp_tex := get_viewport().get_texture()
	if vp_tex != null:
		var img := vp_tex.get_image()
		if img != null and not img.is_empty():
			var err := img.save_png(_capture_path)
			print("CAPTURE_SAVED path=%s err=%d size=%dx%d" % [_capture_path, err, img.get_width(), img.get_height()])
	_capture_path = ""
	get_tree().quit(0)
