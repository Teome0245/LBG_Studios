# planet_sphere_explorer_3d.gd — Explorateur Sphères Géantes 3D Multi-Planètes (F11)
# SubViewport isolé (own_world_3d = true, UPDATE_DISABLED quand caché → 0 coût en jeu normal).
extends SubViewportContainer
class_name PlanetSphereExplorer3D

signal explorer_closed(planet_id: String, world_xz: Vector2)

const PlanetCatalogRef := preload("res://scripts/planet_sphere/planet_catalog.gd")
const PlanetMathRef := preload("res://scripts/planet_sphere/planet_math.gd")
const SphereOrigin64Ref := preload("res://scripts/planet_sphere/sphere_origin64.gd")
const TerrainSamplerRef := preload("res://scripts/planet_sphere/planet_terrain_sampler.gd")
const CubeSphereTerrainRef := preload("res://scripts/planet_sphere/cube_sphere_terrain.gd")
const CelestialSkyRef := preload("res://scripts/planet_sphere/celestial_sky_system.gd")
const SphericalPlayerRef := preload("res://scripts/planet_sphere/spherical_player.gd")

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

var _viewport: SubViewport = null
var _world_root: Node3D = null
var _origin: SphereOrigin64Ref = null
var _sampler: TerrainSamplerRef = null
var _terrain: CubeSphereTerrainRef = null
var _sky_system: CelestialSkyRef = null
var _player: SphericalPlayerRef = null
var _env: Environment = null
var _atmo_mesh: MeshInstance3D = null
var _beacons_root: Node3D = null
var _beacon_entries: Array[Dictionary] = []

var _hud_layer: Control = null
var _hud_title: Label = null
var _hud_dims: Label = null
var _hud_celestial: Label = null
var _hud_stats: Label = null
var _hud_mode_btn: Button = null
var _hud_sites_vbox: VBoxContainer = null
var _planet_btns: Dictionary = {}

var _built: bool = false
var _active: bool = false
var _is_headless: bool = false
var _current_planet_id: String = "scrapaltai"
var _current_planet_def: Dictionary = {}
var _demographics_by_s: Dictionary = {}
var _game_day: int = 0
var _game_hour: float = 12.0
var _hud_timer: float = 0.0


func _init() -> void:
	name = "PlanetSphereExplorer3D"
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	stretch = true
	visible = false
	mouse_filter = Control.MOUSE_FILTER_STOP


func _ready() -> void:
	_is_headless = (DisplayServer.get_name() == "headless")
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	set_process(false)


func _notification(what: int) -> void:
	if what == NOTIFICATION_RESIZED and _built and _hud_layer != null:
		_hud_layer.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)


func _sync_viewport_size() -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	if _viewport == null or stretch:
		return
	var target := Vector2i(1280, 720)
	var vp := get_viewport()
	if vp != null:
		var vr: Vector2 = vp.get_visible_rect().size
		if vr.x > 16.0 and vr.y > 16.0:
			target = Vector2i(int(vr.x), int(vr.y))
	_viewport.size = target


func _unhandled_input(event: InputEvent) -> void:
	if not _active:
		return
	if event is InputEventKey and event.pressed and not event.echo:
		if (event as InputEventKey).keycode == KEY_ESCAPE:
			set_active(false)
			get_viewport().set_input_as_handled()


func _ensure_built() -> void:
	if _built:
		return
	_built = true
	_is_headless = (DisplayServer.get_name() == "headless")

	_viewport = SubViewport.new()
	_viewport.name = "PlanetSphereViewport"
	_viewport.own_world_3d = true
	_viewport.transparent_bg = false
	_viewport.size = Vector2i(1280, 720)
	_viewport.msaa_3d = Viewport.MSAA_DISABLED
	_viewport.render_target_update_mode = SubViewport.UPDATE_DISABLED
	add_child(_viewport)

	_world_root = Node3D.new()
	_world_root.name = "PlanetSphereWorld"
	_viewport.add_child(_world_root)

	_env = Environment.new()
	_env.background_mode = Environment.BG_COLOR
	_env.background_color = Color(0.84, 0.62, 0.39)
	_env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	_env.ambient_light_color = Color(0.86, 0.70, 0.54)
	_env.ambient_light_energy = 0.65
	_env.fog_enabled = true
	_env.fog_light_color = Color(0.86, 0.65, 0.42)
	_env.fog_density = 0.00018

	var we := WorldEnvironment.new()
	we.name = "WorldEnvironment"
	we.environment = _env
	_world_root.add_child(we)

	_origin = SphereOrigin64Ref.new()
	_sampler = TerrainSamplerRef.new()

	_sky_system = CelestialSkyRef.new()
	_sky_system.name = "CelestialSkySystem"
	_world_root.add_child(_sky_system)

	_atmo_mesh = MeshInstance3D.new()
	_atmo_mesh.name = "AtmosphereShell"
	_world_root.add_child(_atmo_mesh)

	_terrain = CubeSphereTerrainRef.new()
	_terrain.name = "CubeSphereTerrain"
	_world_root.add_child(_terrain)

	_beacons_root = Node3D.new()
	_beacons_root.name = "SettlementBeacons"
	_world_root.add_child(_beacons_root)

	_player = SphericalPlayerRef.new()
	_player.name = "SphericalPlayer"
	_world_root.add_child(_player)
	_player.setup(_origin, _sampler)
	_player.mode_changed.connect(func(_m: String) -> void: _update_hud())

	if not _is_headless:
		_build_hud()


func set_active(active: bool, target_planet_id: String = "", start_xz: Vector2 = Vector2.INF) -> void:
	_ensure_built()
	var was_active: bool = _active
	_active = active
	visible = active
	set_process(active)
	if _viewport != null:
		_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS if active else SubViewport.UPDATE_DISABLED
	if _player != null:
		_player.input_active = active
	if _hud_layer != null:
		_hud_layer.visible = active

	if active:
		_sync_viewport_size()
		var want_id: String = target_planet_id if target_planet_id != "" else _current_planet_id
		if _current_planet_def.is_empty() or want_id != _current_planet_id or start_xz != Vector2.INF:
			switch_planet(want_id, start_xz)
		if _player != null and _player.get_camera() != null:
			_player.get_camera().current = true
		_update_hud()
	elif was_active and _player != null:
		explorer_closed.emit(_current_planet_id, _player.get_world_xz())


func is_active() -> bool:
	return _active


func get_current_planet_id() -> String:
	return _current_planet_id


func get_terrain_stats() -> Dictionary:
	return _terrain.get_stats() if _terrain != null else {}


func get_celestial_summary() -> Dictionary:
	return _sky_system.get_celestial_summary() if _sky_system != null else {}


func set_live_data(demographics: Dictionary, game_day: int, game_hour: float) -> void:
	_demographics_by_s = demographics
	_game_day = game_day
	_game_hour = game_hour
	if _built and _current_planet_id == "scrapaltai":
		_refresh_beacon_labels()


func switch_planet(planet_id: String, start_xz: Vector2 = Vector2.INF) -> void:
	_ensure_built()
	var pdef: Dictionary = PlanetCatalogRef.get_planet(planet_id)
	_current_planet_def = pdef
	_current_planet_id = str(pdef.get("id", "scrapaltai"))

	var radius_m: float = float(pdef.get("radius_m", PlanetMathRef.PLANET_RADIUS_M))
	var gravity_m_s2: float = float(pdef.get("gravity", 18.0))
	var spawn_xz: Vector2 = start_xz if start_xz != Vector2.INF else (pdef.get("default_xz", Vector2.ZERO) as Vector2)

	_origin.set_default_radius(radius_m)
	_sampler.configure_planet(pdef)
	_player.configure_planet(radius_m, gravity_m_s2)

	var start_dir: Vector3 = PlanetMathRef.world_xz_to_sphere_dir(spawn_xz.x, spawn_xz.y)
	var start_h: float = _sampler.sample_height(start_dir)
	_origin.set_origin_from_dir(start_dir, radius_m + start_h + 2.0)

	_rebuild_atmosphere_shell(radius_m, pdef.get("atmo_color", Color(0.95, 0.60, 0.28, 0.18)))
	_sky_system.configure_for_planet(pdef, PlanetCatalogRef.PLANETS, false, true)
	_terrain.setup(_sampler, _origin)
	_player.teleport_to_dir(start_dir, 2.0)
	_terrain.update_lod(_player.position, true)

	_rebuild_beacons()
	_reposition_planet_anchors()
	_update_atmosphere_for_altitude(_player.get_altitude_above_surface())
	_rebuild_sites_list()
	_update_hud()


func teleport_altitude(alt_m: float) -> void:
	if _player == null or _origin == null or _terrain == null:
		return
	var up_dir: Vector3 = _origin.up_at_local(_player.position)
	_teleport_to_dir(up_dir, alt_m)


func _teleport_to_dir(unit_dir: Vector3, alt_m: float) -> void:
	_player.teleport_to_dir(unit_dir, alt_m)
	_terrain.update_lod(_player.position, true)
	_reposition_planet_anchors()
	_update_atmosphere_for_altitude(_player.get_altitude_above_surface())
	_update_hud()


func _rebuild_atmosphere_shell(radius_m: float, atmo_color: Color) -> void:
	if _atmo_mesh == null:
		return
	var sm := SphereMesh.new()
	sm.radius = radius_m * 1.038
	sm.height = sm.radius * 2.0
	sm.radial_segments = 64
	sm.rings = 32
	var mat := StandardMaterial3D.new()
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.cull_mode = BaseMaterial3D.CULL_FRONT
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = atmo_color
	_atmo_mesh.mesh = sm
	_atmo_mesh.material_override = mat


func _role_color(role: String, sid: String) -> Color:
	if sid == "city:lost_heaven" or role == "hub_joueur":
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


func _rebuild_beacons() -> void:
	if _beacons_root == null:
		return
	for c in _beacons_root.get_children():
		c.queue_free()
	_beacon_entries.clear()

	var radius_m: float = float(_current_planet_def.get("radius_m", PlanetMathRef.PLANET_RADIUS_M))
	for s in _sampler.get_settlements():
		var sid: String = str(s.get("id", ""))
		var label_txt: String = str(s.get("label", sid))
		var role: String = str(s.get("role", "landmark"))
		var dir: Vector3 = s.get("unit_dir", Vector3.UP)
		var pad_h: float = float(s.get("pad_height_m", 20.0))
		var col: Color = _role_color(role, sid)
		var spire_h: float = 180.0 if (sid == "city:lost_heaven" or role == "hub_joueur") else 110.0

		var anchor := Node3D.new()
		anchor.name = sid.replace(":", "_")
		anchor.basis = PlanetMathRef.basis_from_up(dir)
		_beacons_root.add_child(anchor)

		var pad := MeshInstance3D.new()
		var pad_cyl := CylinderMesh.new()
		pad_cyl.top_radius = 45.0
		pad_cyl.bottom_radius = 52.0
		pad_cyl.height = 1.6
		pad.mesh = pad_cyl
		var pad_mat := StandardMaterial3D.new()
		pad_mat.albedo_color = Color(0.46, 0.44, 0.42)
		pad_mat.roughness = 0.86
		pad.material_override = pad_mat
		pad.position = Vector3(0.0, 0.4, 0.0)
		anchor.add_child(pad)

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
		sp_mat.emission_energy_multiplier = 1.5 if role == "hub_joueur" else 1.1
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
			"radius_m": radius_m + pad_h,
			"id": sid,
			"base_name": label_txt,
			"label3d": lbl,
		})
	_refresh_beacon_labels()


func _refresh_beacon_labels() -> void:
	for entry in _beacon_entries:
		var sid: String = str(entry["id"])
		var base_name: String = str(entry["base_name"])
		var lbl: Label3D = entry["label3d"]
		var key: String = str(SETTLEMENT_LIVE_KEYS.get(sid, ""))
		if key != "" and _demographics_by_s.has(key):
			lbl.text = "%s\n(%d PNJ)" % [base_name, int(_demographics_by_s[key])]
		else:
			lbl.text = base_name


func _reposition_planet_anchors() -> void:
	if _atmo_mesh != null:
		_atmo_mesh.position = _origin.planet_center_local()
	for entry in _beacon_entries:
		var node: Node3D = entry["node"]
		var d: Vector3 = entry["dir"]
		var r: float = float(entry["radius_m"])
		node.position = _origin.dir_radius_to_local(d, r)
	if _sky_system != null and _player != null:
		_sky_system.update_frame(0.0, _player.position, _origin.planet_center_local(), _player.get_altitude_above_surface(), _game_hour)


func _update_atmosphere_for_altitude(alt_m: float) -> void:
	if _env == null or _current_planet_def.is_empty():
		return
	var t: float = clampf((alt_m - 1500.0) / 10500.0, 0.0, 1.0)
	var sky_ground: Color = _current_planet_def.get("sky_ground", Color(0.76, 0.56, 0.36))
	var fog_col: Color = _current_planet_def.get("fog_color", sky_ground)
	var base_fog: float = float(_current_planet_def.get("fog_density", 0.00018))
	var base_amb: float = float(_current_planet_def.get("ambient_energy", 0.65))
	var amb_col: Color = _current_planet_def.get("ambient_color", Color(0.84, 0.68, 0.52))
	var sky_space := Color(0.01, 0.015, 0.03)
	_env.background_color = sky_ground.lerp(sky_space, t)
	_env.ambient_light_color = amb_col
	_env.ambient_light_energy = lerpf(base_amb, 0.28, t)
	_env.fog_light_color = fog_col
	_env.fog_enabled = (t < 0.96)
	_env.fog_density = lerpf(base_fog, 0.0, t)


func _build_hud() -> void:
	_hud_layer = Control.new()
	_hud_layer.name = "ExplorerHUD"
	_hud_layer.set_anchors_preset(Control.PRESET_FULL_RECT)
	_hud_layer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_hud_layer)

	var panel := PanelContainer.new()
	panel.position = Vector2(14, 14)
	panel.custom_minimum_size = Vector2(390, 0)
	var style := StyleBoxFlat.new()
	style.bg_color = Color(0.04, 0.06, 0.11, 0.86)
	style.border_color = Color(0.95, 0.66, 0.28, 0.72)
	style.set_border_width_all(1)
	style.set_corner_radius_all(8)
	style.set_content_margin_all(10)
	panel.add_theme_stylebox_override("panel", style)
	_hud_layer.add_child(panel)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 5)
	panel.add_child(vbox)

	var header_row := HBoxContainer.new()
	vbox.add_child(header_row)

	_hud_title = Label.new()
	_hud_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_hud_title.add_theme_font_size_override("font_size", 14)
	_hud_title.add_theme_color_override("font_color", Color(1.0, 0.80, 0.36))
	header_row.add_child(_hud_title)

	var close_btn := Button.new()
	close_btn.text = "Fermer [F11]"
	close_btn.add_theme_font_size_override("font_size", 11)
	close_btn.pressed.connect(func() -> void: set_active(false))
	header_row.add_child(close_btn)

	# Barre des 5 planètes du Lore
	var planets_row := HBoxContainer.new()
	planets_row.add_theme_constant_override("separation", 3)
	vbox.add_child(planets_row)
	_planet_btns.clear()
	for pid in PlanetCatalogRef.get_planet_ids():
		var pdef: Dictionary = PlanetCatalogRef.get_planet(pid)
		var pbtn := Button.new()
		pbtn.text = str(pdef.get("name", pid))
		pbtn.add_theme_font_size_override("font_size", 10)
		pbtn.toggle_mode = true
		pbtn.pressed.connect(func() -> void: switch_planet(pid))
		planets_row.add_child(pbtn)
		_planet_btns[pid] = pbtn

	_hud_dims = Label.new()
	_hud_dims.add_theme_font_size_override("font_size", 11)
	_hud_dims.add_theme_color_override("font_color", Color(0.72, 0.86, 1.0))
	vbox.add_child(_hud_dims)

	_hud_celestial = Label.new()
	_hud_celestial.add_theme_font_size_override("font_size", 11)
	_hud_celestial.add_theme_color_override("font_color", Color(0.95, 0.86, 0.56))
	vbox.add_child(_hud_celestial)

	_hud_stats = Label.new()
	_hud_stats.add_theme_font_size_override("font_size", 11)
	_hud_stats.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	vbox.add_child(_hud_stats)

	var alt_row := HBoxContainer.new()
	alt_row.add_theme_constant_override("separation", 4)
	vbox.add_child(alt_row)
	for preset in [["Sol 2m", 2.0], ["400m", 400.0], ["5km", 5000.0], ["Orbite 35km", 35000.0]]:
		var btn := Button.new()
		btn.text = str(preset[0])
		btn.add_theme_font_size_override("font_size", 11)
		var t_alt: float = float(preset[1])
		btn.pressed.connect(func() -> void: teleport_altitude(t_alt))
		alt_row.add_child(btn)

	_hud_mode_btn = Button.new()
	_hud_mode_btn.text = "Basculer mode [F]"
	_hud_mode_btn.add_theme_font_size_override("font_size", 11)
	_hud_mode_btn.pressed.connect(func() -> void: _player.toggle_mode())
	vbox.add_child(_hud_mode_btn)

	var help := Label.new()
	help.text = "ZQSD/WASD · Shift sprint · Ctrl speeder · Espace saut/monter · C desc · F vol"
	help.add_theme_font_size_override("font_size", 10)
	help.add_theme_color_override("font_color", Color(0.7, 0.75, 0.82))
	vbox.add_child(help)

	vbox.add_child(HSeparator.new())

	var scroll := ScrollContainer.new()
	scroll.custom_minimum_size = Vector2(368, 175)
	vbox.add_child(scroll)

	_hud_sites_vbox = VBoxContainer.new()
	_hud_sites_vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_hud_sites_vbox.add_theme_constant_override("separation", 2)
	scroll.add_child(_hud_sites_vbox)


func _rebuild_sites_list() -> void:
	if _hud_sites_vbox == null:
		return
	for c in _hud_sites_vbox.get_children():
		c.queue_free()
	for s in _sampler.get_settlements():
		var label_txt: String = str(s.get("label", s.get("id", "Site")))
		var dir: Vector3 = s.get("unit_dir", Vector3.UP)
		var btn := Button.new()
		btn.text = label_txt
		btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
		btn.add_theme_font_size_override("font_size", 11)
		btn.pressed.connect(func() -> void: _teleport_to_dir(dir, 2.0))
		_hud_sites_vbox.add_child(btn)


func _update_hud() -> void:
	if _hud_stats == null or _player == null or _terrain == null:
		return
	var pname: String = str(_current_planet_def.get("name", "Scrapaltaï"))
	var sub: String = str(_current_planet_def.get("subtitle", ""))
	var r_m: float = float(_current_planet_def.get("radius_m", PlanetMathRef.PLANET_RADIUS_M))
	var c_m: float = float(_current_planet_def.get("circumference_m", PlanetMathRef.PLANET_CIRCUMFERENCE_M))
	if _hud_title != null:
		_hud_title.text = "%s — %s" % [pname.to_upper(), sub]
	if _hud_dims != null:
		_hud_dims.text = "R = %.2f km · C = %.0f km · D = %.2f km" % [r_m / 1000.0, c_m / 1000.0, (r_m * 2.0) / 1000.0]
	if _hud_celestial != null:
		_hud_celestial.text = "Astres : %s" % PlanetCatalogRef.format_celestial_badge(_current_planet_def)
	for pid in _planet_btns.keys():
		(_planet_btns[pid] as Button).set_pressed_no_signal(str(pid) == _current_planet_id)

	var alt_surf: float = _player.get_altitude_above_surface()
	var xz: Vector2 = _player.get_world_xz()
	var st: Dictionary = _terrain.get_stats()
	_hud_stats.text = "Mode : %s · Alt : %.0f m · (%.0f, %.0f)\nPatches : %d · Colliders : %d · LOD : %d · File : %d" % [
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


func _process(delta: float) -> void:
	if not _active or _player == null or _terrain == null:
		return

	var shift: Vector3 = _origin.maybe_recenter(_player.position)
	if shift != Vector3.ZERO:
		_player.position -= shift
		_terrain.reposition_patches()
		_reposition_planet_anchors()

	_terrain.update_lod(_player.position, false)
	var alt_surf: float = _player.get_altitude_above_surface()
	_update_atmosphere_for_altitude(alt_surf)
	if _sky_system != null:
		_sky_system.update_frame(delta, _player.position, _origin.planet_center_local(), alt_surf, _game_hour)

	if not _is_headless:
		_hud_timer += delta
		if _hud_timer >= 0.25:
			_hud_timer = 0.0
			_update_hud()
