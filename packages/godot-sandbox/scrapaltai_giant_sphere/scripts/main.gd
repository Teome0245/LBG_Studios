# main.gd — Scrapaltaï Sphère Géante 3D (Option B : C=128 km, R=20,37 km, D=40,74 km)
# Cube-Sphere Quadtree CDLOD + Floating Origin 64-bit + gravité sphérique + 13 colonies live (.246:8787).
extends Node3D

const PlanetMathRef := preload("res://scripts/planet_math.gd")
const SphereOrigin64Ref := preload("res://scripts/sphere_origin64.gd")
const TerrainSamplerRef := preload("res://scripts/planet_terrain_sampler.gd")
const CubeSphereTerrainRef := preload("res://scripts/cube_sphere_terrain.gd")
const SphericalPlayerRef := preload("res://scripts/spherical_player.gd")

const HUB_BASE_URL := "http://192.168.0.246:8787"
const LOST_HEAVEN_XZ := Vector2(4749.0, -737.0)
const ATMOSPHERE_RADIUS_M: float = PlanetMathRef.PLANET_RADIUS_M * 1.038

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

var _origin: SphereOrigin64Ref
var _sampler: TerrainSamplerRef
var _terrain: CubeSphereTerrainRef
var _player: SphericalPlayerRef
var _env: Environment
var _sun: DirectionalLight3D
var _atmo_mesh: MeshInstance3D
var _stars_mm: MultiMeshInstance3D
var _beacons_root: Node3D
var _beacon_entries: Array[Dictionary] = []

var _hud_stats_label: Label
var _hud_hub_label: Label
var _hud_mode_btn: Button

var _is_headless: bool = false
var _capture_path: String = ""
var _capture_wait_frames: int = -1
var _poll_timer: float = 0.0
var _hud_timer: float = 0.0
var _hub_online: bool = false
var _active_npcs: int = 0
var _game_day: int = 0
var _demographics_by_s: Dictionary = {}


func _ready() -> void:
	_is_headless = (DisplayServer.get_name() == "headless")
	_capture_path = _parse_capture_arg()

	_origin = SphereOrigin64Ref.new()
	_sampler = TerrainSamplerRef.new()

	var lh_dir: Vector3 = PlanetMathRef.world_xz_to_sphere_dir(LOST_HEAVEN_XZ.x, LOST_HEAVEN_XZ.y)
	var lh_h: float = _sampler.sample_height(lh_dir)
	_origin.set_origin_from_dir(lh_dir, PlanetMathRef.PLANET_RADIUS_M + lh_h + 2.0)

	_setup_environment()
	_build_atmosphere()
	_build_starfield()

	_terrain = CubeSphereTerrainRef.new()
	_terrain.name = "CubeSphereTerrain"
	add_child(_terrain)
	_terrain.setup(_sampler, _origin)

	_player = SphericalPlayerRef.new()
	_player.name = "SphericalPlayer"
	add_child(_player)
	_player.setup(_origin, _sampler)
	_player.teleport_to_dir(lh_dir, 2.0)
	_player.mode_changed.connect(func(_m: String) -> void: _update_hud())

	_terrain.update_lod(_player.position, true)
	_build_settlement_beacons()
	_reposition_planet_anchors()

	if not _is_headless:
		_build_hud()
		_update_hud()
		_fetch_live_hub()

	if _capture_path != "":
		_capture_wait_frames = 8


func _parse_capture_arg() -> String:
	var all_args := PackedStringArray()
	all_args.append_array(OS.get_cmdline_user_args())
	all_args.append_array(OS.get_cmdline_args())
	for i in range(all_args.size()):
		var arg: String = all_args[i]
		if arg.begins_with("--capture="):
			return arg.substr(10).strip_edges()
		if arg == "--capture" and i + 1 < all_args.size():
			return all_args[i + 1].strip_edges()
	return ""


func _setup_environment() -> void:
	_env = Environment.new()
	_env.background_mode = Environment.BG_COLOR
	_env.background_color = Color(0.76, 0.56, 0.36)
	_env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	_env.ambient_light_color = Color(0.84, 0.68, 0.52)
	_env.ambient_light_energy = 0.65
	_env.fog_enabled = true
	_env.fog_light_color = Color(0.82, 0.62, 0.42)
	_env.fog_density = 0.00018

	var we := WorldEnvironment.new()
	we.name = "WorldEnvironment"
	we.environment = _env
	add_child(we)

	_sun = DirectionalLight3D.new()
	_sun.name = "SunLight"
	_sun.rotation_degrees = Vector3(-38.0, -42.0, 0.0)
	_sun.light_energy = 1.55
	_sun.light_color = Color(1.0, 0.93, 0.82)
	add_child(_sun)


func _build_atmosphere() -> void:
	var sm := SphereMesh.new()
	sm.radius = ATMOSPHERE_RADIUS_M
	sm.height = ATMOSPHERE_RADIUS_M * 2.0
	sm.radial_segments = 64
	sm.rings = 32

	var mat := StandardMaterial3D.new()
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.cull_mode = BaseMaterial3D.CULL_FRONT
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color(0.95, 0.60, 0.28, 0.16)

	_atmo_mesh = MeshInstance3D.new()
	_atmo_mesh.name = "AtmosphereShell"
	_atmo_mesh.mesh = sm
	_atmo_mesh.material_override = mat
	add_child(_atmo_mesh)


func _build_starfield() -> void:
	var star_mesh := BoxMesh.new()
	star_mesh.size = Vector3(120.0, 120.0, 120.0)

	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color(0.92, 0.95, 1.0, 0.9)

	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = star_mesh
	mm.instance_count = 320

	var rng := RandomNumberGenerator.new()
	rng.seed = 12820371
	for i in range(mm.instance_count):
		var dir := Vector3(
			rng.randf_range(-1.0, 1.0),
			rng.randf_range(-1.0, 1.0),
			rng.randf_range(-1.0, 1.0)
		).normalized()
		var dist: float = rng.randf_range(42000.0, 56000.0)
		var sc: float = rng.randf_range(0.55, 1.65)
		mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3.ONE * sc), dir * dist))

	_stars_mm = MultiMeshInstance3D.new()
	_stars_mm.name = "Starfield"
	_stars_mm.multimesh = mm
	_stars_mm.material_override = mat
	_stars_mm.visible = false
	add_child(_stars_mm)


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


func _build_settlement_beacons() -> void:
	_beacons_root = Node3D.new()
	_beacons_root.name = "SettlementBeacons"
	add_child(_beacons_root)
	_beacon_entries.clear()

	for s in _sampler.get_settlements():
		var sid: String = str(s.get("id", ""))
		var label_txt: String = str(s.get("label", sid))
		var role: String = str(s.get("role", "landmark"))
		var dir: Vector3 = s.get("unit_dir", Vector3.UP)
		var pad_h: float = float(s.get("pad_height_m", 20.0))
		var col: Color = _role_color(role, sid)
		var spire_h: float = 180.0 if sid == "city:lost_heaven" else 110.0

		var anchor := Node3D.new()
		anchor.name = sid.replace(":", "_")
		anchor.basis = PlanetMathRef.basis_from_up(dir)
		_beacons_root.add_child(anchor)

		# Plateforme circulaire tangente locale (compatibilité visuelle colonies)
		var pad := MeshInstance3D.new()
		var pad_cyl := CylinderMesh.new()
		pad_cyl.top_radius = 45.0
		pad_cyl.bottom_radius = 52.0
		pad_cyl.height = 1.6
		pad.mesh = pad_cyl
		var pad_mat := StandardMaterial3D.new()
		pad_mat.albedo_color = Color(0.46, 0.42, 0.36)
		pad_mat.roughness = 0.88
		pad.material_override = pad_mat
		pad.position = Vector3(0.0, 0.4, 0.0)
		anchor.add_child(pad)

		# Balise verticale
		var spire := MeshInstance3D.new()
		var sp_cyl := CylinderMesh.new()
		sp_cyl.top_radius = 2.0
		sp_cyl.bottom_radius = 6.0
		sp_cyl.height = spire_h
		spire.mesh = sp_cyl
		var sp_mat := StandardMaterial3D.new()
		sp_mat.albedo_color = col
		sp_mat.emission_enabled = true
		sp_mat.emission = col
		sp_mat.emission_energy_multiplier = 1.5 if sid == "city:lost_heaven" else 1.1
		spire.material_override = sp_mat
		spire.position = Vector3(0.0, spire_h * 0.5, 0.0)
		anchor.add_child(spire)

		var lbl := Label3D.new()
		lbl.text = label_txt
		lbl.position = Vector3(0.0, spire_h + 24.0, 0.0)
		lbl.font_size = 36
		lbl.pixel_size = 0.85
		lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		lbl.modulate = col.lightened(0.25)
		lbl.outline_modulate = Color(0.02, 0.03, 0.06, 0.92)
		lbl.outline_size = 6
		anchor.add_child(lbl)

		_beacon_entries.append({
			"node": anchor,
			"dir": dir,
			"radius_m": PlanetMathRef.PLANET_RADIUS_M + pad_h,
			"id": sid,
			"base_name": label_txt,
			"label3d": lbl,
		})


func _reposition_planet_anchors() -> void:
	if _atmo_mesh != null:
		_atmo_mesh.position = _origin.planet_center_local()
	if _stars_mm != null and _player != null:
		_stars_mm.position = _player.position
	for entry in _beacon_entries:
		var node: Node3D = entry["node"]
		var d: Vector3 = entry["dir"]
		var r: float = float(entry["radius_m"])
		node.position = _origin.dir_radius_to_local(d, r)


func _update_atmosphere_for_altitude(alt_m: float) -> void:
	if _env == null:
		return
	var t: float = clampf((alt_m - 1500.0) / 10500.0, 0.0, 1.0)
	var sky_ground := Color(0.76, 0.56, 0.36)
	var sky_space := Color(0.01, 0.015, 0.03)
	_env.background_color = sky_ground.lerp(sky_space, t)
	_env.ambient_light_energy = lerpf(0.65, 0.25, t)
	_env.fog_enabled = (t < 0.96)
	_env.fog_density = lerpf(0.00018, 0.0, t)
	if _stars_mm != null:
		_stars_mm.visible = (t > 0.22)
		_stars_mm.position = _player.position


func _teleport_to_settlement(dir: Vector3, alt_m: float) -> void:
	_player.teleport_to_dir(dir, alt_m)
	_terrain.update_lod(_player.position, true)
	_reposition_planet_anchors()
	_update_atmosphere_for_altitude(_player.get_altitude_above_surface())
	_update_hud()


func _teleport_altitude(alt_m: float) -> void:
	var up_dir: Vector3 = _origin.up_at_local(_player.position)
	_teleport_to_settlement(up_dir, alt_m)


func _build_hud() -> void:
	var layer := CanvasLayer.new()
	layer.name = "HUD"
	add_child(layer)

	var panel := PanelContainer.new()
	panel.position = Vector2(14, 14)
	panel.custom_minimum_size = Vector2(360, 0)
	var style := StyleBoxFlat.new()
	style.bg_color = Color(0.04, 0.06, 0.11, 0.84)
	style.border_color = Color(0.95, 0.62, 0.25, 0.7)
	style.set_border_width_all(1)
	style.set_corner_radius_all(8)
	style.set_content_margin_all(10)
	panel.add_theme_stylebox_override("panel", style)
	layer.add_child(panel)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 5)
	panel.add_child(vbox)

	var title := Label.new()
	title.text = "SCRAPALTAÏ · SPHÈRE GÉANTE 3D (OPTION B)"
	title.add_theme_font_size_override("font_size", 14)
	title.add_theme_color_override("font_color", Color(1.0, 0.78, 0.35))
	vbox.add_child(title)

	var dims := Label.new()
	dims.text = "R = %.2f km · C = %.0f km · D = %.2f km (360°)" % [
		PlanetMathRef.PLANET_RADIUS_M / 1000.0,
		PlanetMathRef.PLANET_CIRCUMFERENCE_M / 1000.0,
		PlanetMathRef.PLANET_DIAMETER_M / 1000.0,
	]
	dims.add_theme_font_size_override("font_size", 11)
	dims.add_theme_color_override("font_color", Color(0.72, 0.86, 1.0))
	vbox.add_child(dims)

	_hud_stats_label = Label.new()
	_hud_stats_label.add_theme_font_size_override("font_size", 12)
	_hud_stats_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	vbox.add_child(_hud_stats_label)

	_hud_hub_label = Label.new()
	_hud_hub_label.text = "prime-hub .246:8787 : connexion..."
	_hud_hub_label.add_theme_font_size_override("font_size", 11)
	_hud_hub_label.add_theme_color_override("font_color", Color(0.68, 0.90, 0.75))
	vbox.add_child(_hud_hub_label)

	var alt_row := HBoxContainer.new()
	alt_row.add_theme_constant_override("separation", 4)
	vbox.add_child(alt_row)
	for preset in [
		["Sol 2m", 2.0],
		["400m", 400.0],
		["5km", 5000.0],
		["Orbite 35km", 35000.0],
	]:
		var btn := Button.new()
		btn.text = str(preset[0])
		btn.add_theme_font_size_override("font_size", 11)
		var target_alt: float = float(preset[1])
		btn.pressed.connect(func() -> void: _teleport_altitude(target_alt))
		alt_row.add_child(btn)

	_hud_mode_btn = Button.new()
	_hud_mode_btn.text = "Mode : Marche [F]"
	_hud_mode_btn.add_theme_font_size_override("font_size", 11)
	_hud_mode_btn.pressed.connect(func() -> void: _player.toggle_mode())
	vbox.add_child(_hud_mode_btn)

	var help := Label.new()
	help.text = "ZQSD/WASD · Shift sprint · Ctrl speeder · Espace saut/monter · C desc · F vol"
	help.add_theme_font_size_override("font_size", 10)
	help.add_theme_color_override("font_color", Color(0.7, 0.75, 0.82))
	help.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	vbox.add_child(help)

	vbox.add_child(HSeparator.new())

	var scroll := ScrollContainer.new()
	scroll.custom_minimum_size = Vector2(340, 190)
	vbox.add_child(scroll)

	var list_vbox := VBoxContainer.new()
	list_vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	list_vbox.add_theme_constant_override("separation", 2)
	scroll.add_child(list_vbox)

	for s in _sampler.get_settlements():
		var label_txt: String = str(s.get("label", s.get("id", "POI")))
		var dir: Vector3 = s.get("unit_dir", Vector3.UP)
		var btn := Button.new()
		btn.text = label_txt
		btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
		btn.add_theme_font_size_override("font_size", 11)
		btn.pressed.connect(func() -> void: _teleport_to_settlement(dir, 2.0))
		list_vbox.add_child(btn)


func _update_hud() -> void:
	if _hud_stats_label == null or _player == null or _terrain == null:
		return
	var alt_surf: float = _player.get_altitude_above_surface()
	var up_dir: Vector3 = _origin.up_at_local(_player.position)
	var xz: Vector2 = PlanetMathRef.sphere_dir_to_world_xz(up_dir)
	var st: Dictionary = _terrain.get_stats()
	_hud_stats_label.text = (
		"Mode : %s · Alt sol : %.0f m\n"
		+ "Surface (x, z) ≈ (%.0f, %.0f)\n"
		+ "Patches : %d · Colliders : %d · LOD max : %d · File : %d"
	) % [
		_player.get_mode_name(),
		alt_surf,
		xz.x,
		xz.y,
		int(st["leaf_count"]),
		int(st["collider_count"]),
		int(st["max_depth_active"]),
		int(st["pending_builds"]),
	]
	if _hud_mode_btn != null:
		_hud_mode_btn.text = "Basculer mode (%s) [F]" % _player.get_mode_name()
	if _hud_hub_label != null:
		if _hub_online:
			_hud_hub_label.text = "prime-hub .246:8787 : EN LIGNE (Jour %d · %d PNJ)" % [_game_day, _active_npcs]
		else:
			_hud_hub_label.text = "prime-hub .246:8787 : hors ligne (mode local)"


func _fetch_live_hub() -> void:
	if _is_headless:
		return
	_http_get("/healthz", func(_d: Dictionary) -> void:
		_hub_online = true
		_update_hud()
	)
	_http_get("/v1/world/demographics", func(d: Dictionary) -> void:
		_hub_online = true
		_active_npcs = int(d.get("active_npcs", 0))
		_game_day = int(d.get("game_day", 0))
		var by_s: Variant = d.get("by_settlement", {})
		if by_s is Dictionary:
			_demographics_by_s = by_s
			for entry in _beacon_entries:
				var sid: String = str(entry["id"])
				var key: String = str(SETTLEMENT_LIVE_KEYS.get(sid, ""))
				var lbl: Label3D = entry["label3d"]
				var base_name: String = str(entry["base_name"])
				if key != "" and _demographics_by_s.has(key):
					lbl.text = "%s\n(%d PNJ)" % [base_name, int(_demographics_by_s[key])]
		_update_hud()
	)


func _http_get(path: String, cb: Callable) -> void:
	var req := HTTPRequest.new()
	req.timeout = 3.0
	add_child(req)
	req.request_completed.connect(func(result: int, code: int, _h: PackedStringArray, body: PackedByteArray) -> void:
		req.queue_free()
		if result == HTTPRequest.RESULT_SUCCESS and code >= 200 and code < 300:
			var parsed: Variant = JSON.parse_string(body.get_string_from_utf8())
			if parsed is Dictionary:
				cb.call(parsed)
	)
	var err := req.request(HUB_BASE_URL + path)
	if err != OK:
		req.queue_free()


func _process(delta: float) -> void:
	if _player == null or _terrain == null:
		return

	var shift: Vector3 = _origin.maybe_recenter(_player.position)
	if shift != Vector3.ZERO:
		_player.position -= shift
		_terrain.reposition_patches()
		_reposition_planet_anchors()

	_terrain.update_lod(_player.position, false)
	_update_atmosphere_for_altitude(_player.get_altitude_above_surface())

	if not _is_headless:
		_hud_timer += delta
		if _hud_timer >= 0.25:
			_hud_timer = 0.0
			_update_hud()

		_poll_timer += delta
		if _poll_timer >= 30.0:
			_poll_timer = 0.0
			_fetch_live_hub()

	if _capture_path != "":
		if _capture_wait_frames > 0:
			_capture_wait_frames -= 1
		elif _capture_wait_frames == 0:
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
