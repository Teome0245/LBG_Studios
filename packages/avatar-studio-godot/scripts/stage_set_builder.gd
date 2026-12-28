class_name StageSetBuilder
extends RefCounted
## Construit 8 décors 3D PBR natifs Godot 4.6 avec ombres réelles, bloom/glow et particules GPU/CPU :
##   - cyber_viking       : Scène Cyber-Nordic Viking (cercle runique, monolithes, braseros, Algiz néon, neige/braises)
##   - tech_stage         : Plateau TV Tech News LBG Studios
##   - cyber_concert      : Scène Concert Cyberpunk (truss alu & spots rotatifs)
##   - mmo_bridge         : Passerelle Spatiale Scrapaltaï
##   - villa_terrace      : Terrasse Villa (dallage damier, mur pierre, haie verte, piscine & soleil)
##   - lounge_suite       : Salon Lounge (bois sombre, banquettes velours bordeaux, table ronde)
##   - library_candle     : Bibliothèque clair-obscur (étagères livres, bougie animée & lumière chaude)
##   - classroom_studio   : Bureau / Studio clair (tableau vert, mobilier bois clair, éclairage studio)

class StageRig:
	var root: Node3D
	var key_light: DirectionalLight3D = null
	var rune_disc: MeshInstance3D = null
	var flames: Array[MeshInstance3D] = []
	var dynamic_lights: Array[OmniLight3D] = []
	var floor_meshes: Array[MeshInstance3D] = []
	var bg_color: Color = Color(0.025, 0.04, 0.08)
	var ambient_energy: float = 0.42

	func update(t: float, bass: float) -> void:
		if rune_disc != null:
			rune_disc.rotation.y = t * 0.22
		for i in range(flames.size()):
			var f := flames[i]
			var fl := 0.85 + sin(t * 18.0 + float(i) * 2.1) * 0.22 + bass * 0.32
			f.scale = Vector3(1.0, fl, 1.0)
		for i in range(dynamic_lights.size()):
			dynamic_lights[i].light_energy = 2.0 + bass * 2.4 + sin(t * 3.0 + float(i)) * 0.35

static func build_stage(parent: Node3D, set_name: String) -> StageRig:
	for c in parent.get_children():
		c.queue_free()

	var rig := StageRig.new()
	rig.root = Node3D.new()
	rig.root.name = "Stage_" + set_name
	parent.add_child(rig.root)

	# Lumière principale avec ombres réelles portées au sol
	var key := DirectionalLight3D.new()
	key.light_color = Color(0.95, 0.98, 1.0)
	key.light_energy = 1.15
	key.shadow_enabled = true
	key.rotation_degrees = Vector3(-42.0, 28.0, 0.0)
	rig.root.add_child(key)
	rig.key_light = key

	match set_name:
		"cyber_viking":
			_build_cyber_viking(rig)
		"tech_stage":
			_build_tech_stage(rig)
		"cyber_concert":
			_build_cyber_concert(rig)
		"mmo_bridge":
			_build_mmo_bridge(rig)
		"villa_terrace":
			key.light_color = Color(1.0, 0.95, 0.85)
			key.light_energy = 0.88
			_build_villa_terrace(rig)
		"lounge_suite":
			key.light_color = Color(1.0, 0.84, 0.72)
			key.light_energy = 0.95
			_build_lounge_suite(rig)
		"library_candle":
			key.light_color = Color(1.0, 0.62, 0.36)
			key.light_energy = 0.55
			_build_library_candle(rig)
		"classroom_studio":
			key.light_color = Color(1.0, 0.98, 0.93)
			key.light_energy = 1.30
			_build_classroom_studio(rig)
		_:
			_build_cyber_viking(rig)

	return rig

static func _register_floor(rig: StageRig, mi: MeshInstance3D) -> void:
	if mi == null:
		return
	if mi.material_override is StandardMaterial3D:
		mi.material_override = (mi.material_override as StandardMaterial3D).duplicate()
	rig.floor_meshes.append(mi)

static func update_floor_transparency(rig: StageRig, cam_y: float) -> void:
	if rig == null or rig.floor_meshes.is_empty():
		return
	var alpha: float = 1.0
	var is_transp: bool = false
	if cam_y < 0.08:
		var t: float = clampf((cam_y + 0.12) / 0.20, 0.0, 1.0)
		alpha = lerpf(0.06, 1.0, t)
		is_transp = true
	for mi in rig.floor_meshes:
		if mi == null or not (mi.material_override is StandardMaterial3D):
			continue
		var mat: StandardMaterial3D = mi.material_override as StandardMaterial3D
		if is_transp:
			mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
		else:
			mat.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
			mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_OPAQUE_ONLY
		var col: Color = mat.albedo_color
		col.a = alpha
		mat.albedo_color = col

static func _make_mat(col: Color, rough: float = 0.35, metal: float = 0.65, emission: Color = Color.BLACK, emit_energy: float = 0.0) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.roughness = rough
	m.metallic = metal
	if emit_energy > 0.0:
		m.emission_enabled = true
		m.emission = emission
		m.emission_energy_multiplier = emit_energy
	return m

static func _make_rune_circle_texture() -> ImageTexture:
	var sz := 512
	var img := Image.create(sz, sz, false, Image.FORMAT_RGBA8)
	img.fill(Color(0, 0, 0, 0))
	var c := Vector2(sz * 0.5, sz * 0.5)
	for y in range(sz):
		for x in range(sz):
			var d := Vector2(x, y).distance_to(c)
			var ang := atan2(y - c.y, x - c.x)
			# Anneau externe glace cyan
			if absf(d - 228.0) < 4.5 or absf(d - 188.0) < 2.8:
				img.set_pixel(x, y, Color(0.22, 0.96, 1.0, 0.95))
			# Anneau interne or ambre
			elif absf(d - 156.0) < 3.5:
				img.set_pixel(x, y, Color(1.0, 0.68, 0.18, 0.92))
			# 24 marques runiques rythmiques entre les deux anneaux
			elif d > 194.0 and d < 222.0:
				var seg := fmod(ang + PI, TAU / 24.0)
				if absf(seg - (TAU / 48.0)) < 0.025:
					img.set_pixel(x, y, Color(0.55, 0.98, 1.0, 0.88))
			# Étoile nordique 8 branches au centre
			elif d > 36.0 and d < 152.0:
				var spoke := fmod(ang + PI, TAU / 8.0)
				if absf(spoke - (TAU / 16.0)) < 0.018:
					img.set_pixel(x, y, Color(0.22, 0.96, 1.0, 0.45))
	return ImageTexture.create_from_image(img)

static func _make_algiz_banner_texture() -> ImageTexture:
	var sz := 512
	var img := Image.create(sz, sz, false, Image.FORMAT_RGBA8)
	for y in range(sz):
		var t := float(y) / float(sz)
		var bg := Color(0.02, 0.07, 0.15).lerp(Color(0.05, 0.16, 0.25), sin(t * PI))
		for x in range(sz):
			var col := bg
			# Aurore boréale douce en haut
			var aur_y := 130.0 + sin(float(x) * 0.016) * 42.0
			var aur_d := absf(float(y) - aur_y)
			if aur_d < 65.0:
				var a := (1.0 - aur_d / 65.0) * 0.32
				col = col.lerp(Color(0.10, 0.92, 0.78), a)
			# Rune Algiz lumineuse blanche/cyan (ᛉ)
			var dx := absf(float(x) - 256.0)
			if dx < 9.0 and y > 85 and y < 405:
				col = Color(0.92, 0.99, 1.0)
			elif y > 110 and y < 235:
				var target_x := float(y - 110) * 0.72
				if absf(dx - (90.0 - target_x)) < 9.0:
					col = Color(0.92, 0.99, 1.0)
			# Losange doré encadrant la rune
			var manh := absf(float(x) - 256.0) / 145.0 + absf(float(y) - 245.0) / 190.0
			if absf(manh - 1.0) < 0.024:
				col = Color(1.0, 0.68, 0.20)
			img.set_pixel(x, y, col)
	return ImageTexture.create_from_image(img)

static func _build_cyber_viking(rig: StageRig) -> void:
	# 1. Plateforme basalte octogonale sombre + cercle runique
	var deck := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = 4.4
	cyl.bottom_radius = 4.9
	cyl.height = 0.44
	cyl.radial_segments = 12
	deck.mesh = cyl
	deck.position = Vector3(0.0, -0.22, 0.0)
	deck.material_override = _make_mat(Color(0.05, 0.08, 0.13), 0.44, 0.45)
	rig.root.add_child(deck)
	_register_floor(rig, deck)

	var r_disc := MeshInstance3D.new()
	var rp := PlaneMesh.new()
	rp.size = Vector2(3.5, 3.5)
	r_disc.mesh = rp
	r_disc.position = Vector3(0.0, 0.008, 0.0)
	var rmat := StandardMaterial3D.new()
	rmat.albedo_texture = _make_rune_circle_texture()
	rmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	rmat.emission_enabled = true
	rmat.emission_operator = BaseMaterial3D.EMISSION_OP_MULTIPLY
	rmat.emission_texture = rmat.albedo_texture
	rmat.emission = Color(1.0, 1.0, 1.0)
	rmat.emission_energy_multiplier = 1.45
	r_disc.material_override = rmat
	rig.root.add_child(r_disc)
	rig.rune_disc = r_disc

	# 2. Monolithes runiques + braseros feu viking
	var stone_mat := _make_mat(Color(0.09, 0.13, 0.19), 0.55, 0.45)
	var ice_mat := _make_mat(Color(0.22, 0.96, 1.0), 0.15, 0.2, Color(0.22, 0.96, 1.0), 3.0)
	var fire_mat := _make_mat(Color(1.0, 0.58, 0.10), 0.2, 0.0, Color(1.0, 0.52, 0.08), 3.4)

	for cfg in [[-2.6, 1.85, -1.95, 14.0], [2.6, 1.85, -1.95, -14.0]]:
		var mono := MeshInstance3D.new()
		var box := BoxMesh.new()
		box.size = Vector3(0.62, cfg[1] * 2.0, 0.40)
		mono.mesh = box
		mono.position = Vector3(cfg[0], cfg[1], cfg[2])
		mono.rotation_degrees.y = cfg[3]
		mono.material_override = stone_mat
		rig.root.add_child(mono)

		var strip := MeshInstance3D.new()
		var sb := BoxMesh.new()
		sb.size = Vector3(0.06, cfg[1] * 1.55, 0.44)
		strip.mesh = sb
		strip.position = mono.position
		strip.rotation_degrees.y = cfg[3]
		strip.material_override = ice_mat
		rig.root.add_child(strip)

	for bx in [-1.85, 1.85]:
		var stand := MeshInstance3D.new()
		var sc := CylinderMesh.new()
		sc.top_radius = 0.18; sc.bottom_radius = 0.28; sc.height = 0.64; sc.radial_segments = 8
		stand.mesh = sc
		stand.position = Vector3(bx, 0.32, 1.45)
		stand.material_override = stone_mat
		rig.root.add_child(stand)

		var flame := MeshInstance3D.new()
		var fc := CylinderMesh.new()
		fc.top_radius = 0.01; fc.bottom_radius = 0.17; fc.height = 0.44; fc.radial_segments = 8
		flame.mesh = fc
		flame.position = Vector3(bx, 0.84, 1.45)
		flame.material_override = fire_mat
		rig.root.add_child(flame)
		rig.flames.append(flame)

	# 3. Bannière fond Algiz néon & aurore
	var wall := MeshInstance3D.new()
	var wp := QuadMesh.new()
	wp.size = Vector2(7.0, 5.8)
	wall.mesh = wp
	wall.position = Vector3(0.0, 2.55, -2.70)
	var wmat := StandardMaterial3D.new()
	wmat.albedo_texture = _make_algiz_banner_texture()
	wmat.roughness = 0.85
	wmat.emission_enabled = true
	wmat.emission_operator = BaseMaterial3D.EMISSION_OP_MULTIPLY
	wmat.emission_texture = wmat.albedo_texture
	wmat.emission = Color(1.0, 1.0, 1.0)
	wmat.emission_energy_multiplier = 0.75
	wall.material_override = wmat
	rig.root.add_child(wall)

	# 4. Lumières Rim Glace & Feu (réactives audio)
	for lcfg in [[Vector3(-2.3, 2.5, -1.2), Color(0.22, 0.96, 1.0)], [Vector3(2.3, 2.3, -1.0), Color(1.0, 0.56, 0.16)]]:
		var ol := OmniLight3D.new()
		ol.position = lcfg[0]
		ol.light_color = lcfg[1]
		ol.light_energy = 2.6
		ol.omni_range = 9.5
		rig.root.add_child(ol)
		rig.dynamic_lights.append(ol)

	# 5. Particules 3D : neige nordique descendante + braises montantes
	_add_particles(rig.root, Color(0.78, 0.97, 1.0), Vector3(0.0, 3.6, 0.0), Vector3(0.0, -0.55, 0.0), 48)
	_add_particles(rig.root, Color(1.0, 0.62, 0.15), Vector3(0.0, 0.2, 0.5), Vector3(0.0, 0.72, 0.0), 28)

static func _add_particles(parent: Node3D, col: Color, pos: Vector3, gravity_vec: Vector3, amount: int) -> void:
	var pt := CPUParticles3D.new()
	pt.position = pos
	pt.amount = amount
	pt.lifetime = 4.5
	pt.emission_shape = CPUParticles3D.EMISSION_SHAPE_BOX
	pt.emission_box_extents = Vector3(3.2, 0.4, 2.8)
	pt.gravity = gravity_vec
	pt.initial_velocity_min = 0.08
	pt.initial_velocity_max = 0.22
	var sm := SphereMesh.new()
	sm.radius = 0.018; sm.height = 0.036; sm.radial_segments = 6; sm.rings = 4
	sm.material = _make_mat(col, 0.2, 0.0, col, 2.8)
	pt.mesh = sm
	parent.add_child(pt)

static func _build_tech_stage(rig: StageRig) -> void:
	var floor_m := MeshInstance3D.new()
	var fc := CylinderMesh.new()
	fc.top_radius = 4.5; fc.bottom_radius = 4.5; fc.height = 0.16; fc.radial_segments = 48
	floor_m.mesh = fc
	floor_m.position = Vector3(0.0, -0.08, 0.0)
	floor_m.material_override = _make_mat(Color(0.04, 0.07, 0.13), 0.15, 0.85)
	rig.root.add_child(floor_m)
	_register_floor(rig, floor_m)

	var ring := MeshInstance3D.new()
	var tr := TorusMesh.new()
	tr.inner_radius = 1.56; tr.outer_radius = 1.64
	ring.mesh = tr
	ring.position = Vector3(0.0, 0.01, 0.0)
	ring.material_override = _make_mat(Color(0.0, 0.9, 1.0), 0.1, 0.2, Color(0.0, 0.9, 1.0), 2.8)
	rig.root.add_child(ring)

	for cfg in [[-2.3, Color(0.0, 0.9, 1.0)], [2.3, Color(1.0, 0.05, 0.5)]]:
		var col := MeshInstance3D.new()
		var bx := BoxMesh.new(); bx.size = Vector3(0.14, 3.4, 0.14)
		col.mesh = bx
		col.position = Vector3(cfg[0], 1.7, -1.4)
		col.material_override = _make_mat(cfg[1], 0.1, 0.2, cfg[1], 3.0)
		rig.root.add_child(col)

static func _build_cyber_concert(rig: StageRig) -> void:
	var deck := MeshInstance3D.new()
	var dc := CylinderMesh.new(); dc.top_radius = 4.2; dc.bottom_radius = 4.5; dc.height = 0.36; dc.radial_segments = 40
	deck.mesh = dc; deck.position = Vector3(0.0, -0.18, 0.0)
	deck.material_override = _make_mat(Color(0.03, 0.04, 0.08), 0.08, 0.92)
	rig.root.add_child(deck)
	_register_floor(rig, deck)

	var truss_mat := _make_mat(Color(0.55, 0.62, 0.70), 0.22, 0.90)
	for tx in [-2.3, 2.3]:
		var p := MeshInstance3D.new()
		var pc := CylinderMesh.new(); pc.top_radius = 0.05; pc.bottom_radius = 0.05; pc.height = 3.8
		p.mesh = pc; p.position = Vector3(tx, 1.9, -1.6); p.material_override = truss_mat
		rig.root.add_child(p)
	var top := MeshInstance3D.new()
	var tc := CylinderMesh.new(); tc.top_radius = 0.05; tc.bottom_radius = 0.05; tc.height = 4.8
	top.mesh = tc; top.position = Vector3(0.0, 3.8, -1.6); top.rotation_degrees.z = 90.0; top.material_override = truss_mat
	rig.root.add_child(top)

	for lcfg in [[Vector3(-1.8, 3.4, -1.3), Color(1.0, 0.05, 0.45)], [Vector3(1.8, 3.4, -1.3), Color(0.0, 0.92, 1.0)]]:
		var ol := OmniLight3D.new()
		ol.position = lcfg[0]; ol.light_color = lcfg[1]; ol.light_energy = 3.0; ol.omni_range = 10.0
		rig.root.add_child(ol)
		rig.dynamic_lights.append(ol)

static func _build_mmo_bridge(rig: StageRig) -> void:
	var deck := MeshInstance3D.new()
	var dc := CylinderMesh.new(); dc.top_radius = 4.2; dc.bottom_radius = 4.2; dc.height = 0.14; dc.radial_segments = 32
	deck.mesh = dc; deck.position = Vector3(0.0, -0.07, 0.0)
	deck.material_override = _make_mat(Color(0.05, 0.10, 0.18), 0.25, 0.80)
	rig.root.add_child(deck)
	_register_floor(rig, deck)
	_add_particles(rig.root, Color(0.55, 0.88, 1.0), Vector3(0.0, 2.2, -3.5), Vector3(0.0, 0.0, 0.0), 80)

static func _add_box(parent: Node3D, sz: Vector3, pos: Vector3, mat: Material, rot_y: float = 0.0) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var bx := BoxMesh.new()
	bx.size = sz
	mi.mesh = bx
	mi.position = pos
	mi.rotation_degrees.y = rot_y
	mi.material_override = mat
	parent.add_child(mi)
	return mi

static func _add_cyl(parent: Node3D, rt: float, rb: float, h: float, pos: Vector3, mat: Material, segs: int = 24) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var cy := CylinderMesh.new()
	cy.top_radius = rt
	cy.bottom_radius = rb
	cy.height = h
	cy.radial_segments = segs
	mi.mesh = cy
	mi.position = pos
	mi.material_override = mat
	parent.add_child(mi)
	return mi

static func _build_villa_terrace(rig: StageRig) -> void:
	rig.bg_color = Color(0.42, 0.68, 0.90)
	rig.ambient_energy = 0.36
	var tile_light := _make_mat(Color(0.56, 0.52, 0.46), 0.50, 0.05)
	var tile_dark := _make_mat(Color(0.36, 0.33, 0.29), 0.54, 0.05)
	var stone := _make_mat(Color(0.62, 0.58, 0.52), 0.78, 0.02)
	var hedge := _make_mat(Color(0.16, 0.44, 0.20), 0.85, 0.0)
	var wood_gold := _make_mat(Color(0.68, 0.48, 0.28), 0.45, 0.15)
	var water := _make_mat(Color(0.10, 0.64, 0.82), 0.10, 0.22, Color(0.06, 0.36, 0.48), 0.35)

	_register_floor(rig, _add_box(rig.root, Vector3(12.0, 0.20, 10.0), Vector3(0.0, -0.10, 0.0), tile_light))
	for gx in range(-2, 3):
		for gz in range(-2, 3):
			if (gx + gz) % 2 == 0:
				_register_floor(rig, _add_box(rig.root, Vector3(0.95, 0.015, 0.95), Vector3(gx * 1.0, 0.008, gz * 1.0), tile_dark))

	# Muret pierre + haie végétale + colonnes pergola
	_add_box(rig.root, Vector3(10.0, 1.25, 0.34), Vector3(0.0, 0.625, -3.2), stone)
	_add_box(rig.root, Vector3(9.6, 1.05, 0.68), Vector3(0.0, 1.65, -3.55), hedge)
	for px in [-2.8, 2.8]:
		_add_cyl(rig.root, 0.14, 0.16, 3.1, Vector3(px, 1.55, -2.65), stone, 16)
	_add_box(rig.root, Vector3(6.4, 0.22, 0.26), Vector3(0.0, 3.15, -2.65), wood_gold)

	# Bassin piscine azur à l'arrière-droite
	_add_box(rig.root, Vector3(3.6, 0.06, 1.8), Vector3(2.8, 0.03, -1.5), water)

	var sun_bounce := OmniLight3D.new()
	sun_bounce.position = Vector3(2.2, 2.4, 1.6)
	sun_bounce.light_color = Color(1.0, 0.94, 0.82)
	sun_bounce.light_energy = 0.40
	sun_bounce.omni_range = 10.0
	rig.root.add_child(sun_bounce)
	rig.dynamic_lights.append(sun_bounce)

static func _build_lounge_suite(rig: StageRig) -> void:
	rig.bg_color = Color(0.09, 0.05, 0.07)
	rig.ambient_energy = 0.44
	var dark_wood := _make_mat(Color(0.22, 0.13, 0.09), 0.36, 0.14)
	var wall_wine := _make_mat(Color(0.24, 0.09, 0.13), 0.72, 0.05)
	var velvet := _make_mat(Color(0.50, 0.09, 0.16), 0.82, 0.04)
	var brass := _make_mat(Color(0.84, 0.66, 0.28), 0.24, 0.78)
	var lamp_glow := _make_mat(Color(1.0, 0.84, 0.56), 0.20, 0.0, Color(1.0, 0.76, 0.42), 2.4)

	_register_floor(rig, _add_box(rig.root, Vector3(11.0, 0.20, 9.5), Vector3(0.0, -0.10, 0.0), dark_wood))
	_add_box(rig.root, Vector3(11.0, 4.0, 0.24), Vector3(0.0, 2.0, -3.2), wall_wine)
	_add_box(rig.root, Vector3(11.0, 0.10, 0.08), Vector3(0.0, 1.05, -3.05), brass)

	# Banquettes velours bordeaux symétriques + table ronde centrale
	for sx in [-2.1, 2.1]:
		_add_box(rig.root, Vector3(2.6, 0.46, 0.92), Vector3(sx, 0.23, -2.25), velvet)
		_add_box(rig.root, Vector3(2.6, 0.66, 0.24), Vector3(sx, 0.72, -2.62), velvet)
		_add_cyl(rig.root, 0.05, 0.12, 1.55, Vector3(sx * 1.45, 0.78, -2.2), brass, 12)
		_add_cyl(rig.root, 0.18, 0.24, 0.26, Vector3(sx * 1.45, 1.65, -2.2), lamp_glow, 16)

	_add_cyl(rig.root, 0.78, 0.78, 0.07, Vector3(1.55, 0.52, -0.55), dark_wood, 28)
	_add_cyl(rig.root, 0.10, 0.24, 0.48, Vector3(1.55, 0.24, -0.55), brass, 16)

	for lcfg in [[Vector3(-2.4, 2.2, -1.4), Color(1.0, 0.72, 0.46)], [Vector3(2.4, 2.2, -1.4), Color(0.95, 0.52, 0.62)]]:
		var ol := OmniLight3D.new()
		ol.position = lcfg[0]
		ol.light_color = lcfg[1]
		ol.light_energy = 2.0
		ol.omni_range = 9.0
		rig.root.add_child(ol)
		rig.dynamic_lights.append(ol)

static func _build_library_candle(rig: StageRig) -> void:
	rig.bg_color = Color(0.03, 0.018, 0.022)
	rig.ambient_energy = 0.26
	var oak := _make_mat(Color(0.18, 0.10, 0.07), 0.52, 0.08)
	var book_mats := [
		_make_mat(Color(0.56, 0.11, 0.13), 0.75, 0.04),
		_make_mat(Color(0.13, 0.22, 0.44), 0.75, 0.04),
		_make_mat(Color(0.62, 0.46, 0.18), 0.62, 0.18),
		_make_mat(Color(0.14, 0.34, 0.22), 0.75, 0.04),
	]
	var candle_wax := _make_mat(Color(0.84, 0.14, 0.16), 0.35, 0.0)
	var flame_mat := _make_mat(Color(1.0, 0.62, 0.14), 0.15, 0.0, Color(1.0, 0.45, 0.10), 4.0)

	_register_floor(rig, _add_box(rig.root, Vector3(10.5, 0.20, 9.0), Vector3(0.0, -0.10, 0.0), oak))
	_add_box(rig.root, Vector3(9.0, 4.0, 0.36), Vector3(0.0, 2.0, -2.85), oak)
	for row in range(4):
		var ry := 0.55 + float(row) * 0.72
		_add_box(rig.root, Vector3(7.6, 0.06, 0.42), Vector3(0.0, ry, -2.62), oak)
		for b in range(-6, 7):
			var bm: StandardMaterial3D = book_mats[(b + row + 12) % book_mats.size()]
			var bh := 0.44 + float((b * 3 + row) & 3) * 0.04
			_add_box(rig.root, Vector3(0.42, bh, 0.24), Vector3(float(b) * 0.52, ry + bh * 0.5 + 0.03, -2.58), bm)

	# Guéridon + bougie rouge avec flamme dynamique
	_add_cyl(rig.root, 0.34, 0.38, 0.72, Vector3(-1.05, 0.36, 0.55), oak, 20)
	_add_cyl(rig.root, 0.05, 0.055, 0.22, Vector3(-1.05, 0.83, 0.55), candle_wax, 12)
	var flame := _add_cyl(rig.root, 0.006, 0.032, 0.11, Vector3(-1.05, 0.99, 0.55), flame_mat, 10)
	rig.flames.append(flame)

	var candle_light := OmniLight3D.new()
	candle_light.position = Vector3(-1.05, 1.16, 0.55)
	candle_light.light_color = Color(1.0, 0.52, 0.22)
	candle_light.light_energy = 2.4
	candle_light.omni_range = 7.5
	rig.root.add_child(candle_light)
	rig.dynamic_lights.append(candle_light)
	_add_particles(rig.root, Color(1.0, 0.74, 0.36), Vector3(0.0, 1.6, -0.5), Vector3(0.0, 0.06, 0.0), 22)

static func _build_classroom_studio(rig: StageRig) -> void:
	rig.bg_color = Color(0.55, 0.60, 0.64)
	rig.ambient_energy = 0.68
	var light_wood := _make_mat(Color(0.74, 0.58, 0.40), 0.50, 0.04)
	var cream := _make_mat(Color(0.88, 0.86, 0.80), 0.78, 0.0)
	var board_green := _make_mat(Color(0.09, 0.29, 0.19), 0.68, 0.02)

	_register_floor(rig, _add_box(rig.root, Vector3(11.0, 0.20, 9.5), Vector3(0.0, -0.10, 0.0), light_wood))
	_add_box(rig.root, Vector3(11.0, 4.0, 0.24), Vector3(0.0, 2.0, -3.1), cream)
	_add_box(rig.root, Vector3(4.6, 1.75, 0.08), Vector3(0.0, 1.95, -2.92), board_green)
	_add_box(rig.root, Vector3(4.8, 0.09, 0.14), Vector3(0.0, 1.04, -2.88), light_wood)
	_add_box(rig.root, Vector3(1.85, 0.76, 0.88), Vector3(2.0, 0.38, -1.45), light_wood)
	_add_box(rig.root, Vector3(1.3, 2.3, 0.42), Vector3(-3.1, 1.15, -2.75), light_wood)


static func get_stage_slots(set_name: String) -> Array[Dictionary]:
	match set_name:
		"villa_terrace":
			return [
				{"slot_id": "stage_villa_center", "kind": "stand", "world_pos": Vector3(0.0, 0.0, 0.0), "yaw_deg": 0.0, "pose": "idolPose", "source": "stage"},
				{"slot_id": "stage_villa_balustrade", "kind": "lean", "world_pos": Vector3(-1.4, 0.0, -1.35), "yaw_deg": 20.0, "pose": "idle", "source": "stage"},
			]
		"lounge_suite":
			return [
				{"slot_id": "stage_lounge_sofa_l", "kind": "sit", "world_pos": Vector3(-1.2, 0.0, -1.1), "yaw_deg": 18.0, "pose": "sit", "source": "stage"},
				{"slot_id": "stage_lounge_sofa_r", "kind": "sit", "world_pos": Vector3(1.2, 0.0, -1.1), "yaw_deg": -18.0, "pose": "sit", "source": "stage"},
			]
		"library_candle":
			return [
				{"slot_id": "stage_biblio_candle", "kind": "stand", "world_pos": Vector3(-0.35, 0.0, 0.55), "yaw_deg": -35.0, "pose": "idle", "source": "stage"},
				{"slot_id": "stage_biblio_shelf", "kind": "lean", "world_pos": Vector3(0.85, 0.0, -1.8), "yaw_deg": 0.0, "pose": "idolPose", "source": "stage"},
			]
		"classroom_studio":
			return [
				{"slot_id": "stage_classroom_desk", "kind": "lean", "world_pos": Vector3(1.15, 0.0, -1.2), "yaw_deg": -25.0, "pose": "idolPose", "source": "stage"},
				{"slot_id": "stage_classroom_board", "kind": "stand", "world_pos": Vector3(0.0, 0.0, -1.9), "yaw_deg": 0.0, "pose": "idle", "source": "stage"},
			]
		"tech_stage":
			return [
				{"slot_id": "stage_tech_anchor", "kind": "stand", "world_pos": Vector3(0.0, 0.0, 0.0), "yaw_deg": 0.0, "pose": "idolPose", "source": "stage"},
				{"slot_id": "stage_tech_cohost", "kind": "stand", "world_pos": Vector3(1.15, 0.0, 0.15), "yaw_deg": -15.0, "pose": "idle", "source": "stage"},
			]
		"cyber_concert":
			return [
				{"slot_id": "stage_concert_lead", "kind": "stand", "world_pos": Vector3(0.0, 0.0, 0.2), "yaw_deg": 0.0, "pose": "aeysaSinging", "source": "stage"},
				{"slot_id": "stage_concert_side", "kind": "stand", "world_pos": Vector3(-1.35, 0.0, 0.0), "yaw_deg": 18.0, "pose": "cyberGroove", "source": "stage"},
			]
		"mmo_bridge":
			return [
				{"slot_id": "stage_bridge_captain", "kind": "stand", "world_pos": Vector3(0.0, 0.0, -0.35), "yaw_deg": 0.0, "pose": "idle", "source": "stage"},
				{"slot_id": "stage_bridge_helm", "kind": "lean", "world_pos": Vector3(1.1, 0.0, 0.45), "yaw_deg": -22.0, "pose": "idolPose", "source": "stage"},
			]
		_:
			return [
				{"slot_id": "stage_viking_rune", "kind": "stand", "world_pos": Vector3(0.0, 0.0, 0.0), "yaw_deg": 0.0, "pose": "aeysaSinging", "source": "stage"},
				{"slot_id": "stage_viking_flank", "kind": "stand", "world_pos": Vector3(1.25, 0.0, 0.25), "yaw_deg": -20.0, "pose": "idolPose", "source": "stage"},
			]
