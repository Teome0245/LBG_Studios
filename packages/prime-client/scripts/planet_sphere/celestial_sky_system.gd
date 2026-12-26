# celestial_sky_system.gd — Soleils (simples/binaires), Lunes, Géante Gazeuse, Anneau Orbital & Étoiles
# Réutilisable dans PlanetSphereExplorer3D (sky_dist = 48 km) et WorldGround3D (local_sky_only = true, sky_dist = 900 m).
extends Node3D
class_name CelestialSkySystem

var _sky_dome_root: Node3D
var _orbital_ring_root: Node3D
var _stars_mm: MultiMeshInstance3D
var _sisters_root: Node3D

var _sun_entries: Array[Dictionary] = []
var _moon_entries: Array[Dictionary] = []
var _has_gas_giant: bool = false
var _has_orbital_ring: bool = false
var _sister_count: int = 0
var _sky_dist: float = 48000.0
var _local_sky_only: bool = false
var _moon_time: float = 0.0


func _ready() -> void:
	_ensure_roots()


func _ensure_roots() -> void:
	if _sky_dome_root == null:
		_sky_dome_root = Node3D.new()
		_sky_dome_root.name = "CelestialDomeRoot"
		add_child(_sky_dome_root)
	if _orbital_ring_root == null:
		_orbital_ring_root = Node3D.new()
		_orbital_ring_root.name = "OrbitalRingRoot"
		add_child(_orbital_ring_root)


func _clear_children(node: Node) -> void:
	if node == null:
		return
	for c in node.get_children():
		c.queue_free()


func configure_for_planet(
	planet_def: Dictionary,
	all_planets: Dictionary,
	local_sky_only: bool = false,
	spawn_lights: bool = true
) -> void:
	_ensure_roots()
	_clear_children(_sky_dome_root)
	_clear_children(_orbital_ring_root)
	_sun_entries.clear()
	_moon_entries.clear()
	_stars_mm = null
	_sisters_root = null
	_has_gas_giant = false
	_has_orbital_ring = false
	_sister_count = 0

	_local_sky_only = local_sky_only
	_sky_dist = 900.0 if local_sky_only else 48000.0
	_moon_time = 0.0

	var active_id: String = str(planet_def.get("id", ""))
	var planet_r: float = float(planet_def.get("radius_m", 128000.0 / TAU))

	# 1. Soleils (simples ou binaires)
	var suns: Array = planet_def.get("suns", [])
	for i in range(suns.size()):
		var sd: Dictionary = suns[i]
		var sdir: Vector3 = (sd.get("dir", Vector3(0.5, 0.6, -0.6)) as Vector3).normalized()
		var scol: Color = sd.get("color", Color(1.0, 0.94, 0.80))
		var s_ang: float = float(sd.get("angular_radius", 0.042))
		var s_energy: float = float(sd.get("energy", 1.2))
		var s_name: String = str(sd.get("name", "Sun_%d" % i))

		var disc_r: float = _sky_dist * sin(s_ang)
		var sun_node := Node3D.new()
		sun_node.name = "Sun_%s" % s_name.replace(" ", "_")
		sun_node.position = sdir * _sky_dist
		_sky_dome_root.add_child(sun_node)

		var disc_mesh := SphereMesh.new()
		disc_mesh.radius = disc_r
		disc_mesh.height = disc_r * 2.0
		disc_mesh.radial_segments = 24
		disc_mesh.rings = 16
		var disc_mat := StandardMaterial3D.new()
		disc_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		disc_mat.albedo_color = scol.lightened(0.28)
		var disc := MeshInstance3D.new()
		disc.mesh = disc_mesh
		disc.material_override = disc_mat
		sun_node.add_child(disc)

		var halo_mesh := SphereMesh.new()
		halo_mesh.radius = disc_r * 1.9
		halo_mesh.height = disc_r * 3.8
		halo_mesh.radial_segments = 20
		halo_mesh.rings = 12
		var halo_mat := StandardMaterial3D.new()
		halo_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		halo_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		halo_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		halo_mat.albedo_color = Color(scol.r, scol.g, scol.b, 0.28)
		var halo := MeshInstance3D.new()
		halo.mesh = halo_mesh
		halo.material_override = halo_mat
		sun_node.add_child(halo)

		var light: DirectionalLight3D = null
		if spawn_lights:
			light = DirectionalLight3D.new()
			light.name = "SunLight_%d" % i
			light.light_color = scol
			light.light_energy = s_energy
			light.shadow_enabled = (i == 0 and not local_sky_only)
			_sky_dome_root.add_child(light)
			_orient_sun_light(light, sdir)

		_sun_entries.append({
			"node": sun_node,
			"light": light,
			"base_dir": sdir,
			"name": s_name,
		})

	# 2. Lunes éclairées (vraies phases solaires + cratères bruit)
	var moons: Array = planet_def.get("moons", [])
	for i in range(moons.size()):
		var md: Dictionary = moons[i]
		var mdir: Vector3 = (md.get("dir", Vector3(-0.5, 0.5, -0.7)) as Vector3).normalized()
		var mcol: Color = md.get("color", Color(0.75, 0.75, 0.78))
		var m_ang: float = float(md.get("angular_radius", 0.04))
		var m_speed: float = float(md.get("orbit_speed", 0.01))
		var m_name: String = str(md.get("name", "Moon_%d" % i))

		var mr: float = _sky_dist * 0.90 * sin(m_ang)
		var sm := SphereMesh.new()
		sm.radius = mr
		sm.height = mr * 2.0
		sm.radial_segments = 24
		sm.rings = 16

		var crater_noise := FastNoiseLite.new()
		crater_noise.seed = 9001 + i * 77
		crater_noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
		crater_noise.fractal_octaves = 3
		crater_noise.frequency = 0.05
		var crater_tex := NoiseTexture2D.new()
		crater_tex.width = 64
		crater_tex.height = 64
		crater_tex.seamless = true
		crater_tex.as_normal_map = true
		crater_tex.bump_strength = 1.8
		crater_tex.noise = crater_noise

		var mat := StandardMaterial3D.new()
		mat.albedo_color = mcol
		mat.roughness = 0.95
		mat.metallic = 0.02
		mat.normal_enabled = true
		mat.normal_texture = crater_tex

		var moon_mi := MeshInstance3D.new()
		moon_mi.name = "Moon_%s" % m_name.replace(" ", "_")
		moon_mi.mesh = sm
		moon_mi.material_override = mat
		moon_mi.position = mdir * (_sky_dist * 0.90)
		_sky_dome_root.add_child(moon_mi)

		var orbit_axis: Vector3 = mdir.cross(Vector3.UP)
		if orbit_axis.length_squared() < 1e-4:
			orbit_axis = mdir.cross(Vector3.RIGHT)
		_moon_entries.append({
			"node": moon_mi,
			"base_dir": mdir,
			"orbit_axis": orbit_axis.normalized(),
			"orbit_speed": m_speed,
			"dist": _sky_dist * 0.90,
		})

	# 3. Géante gazeuse mère (ex. Tana-Prime dans le ciel de Khar'Zuun)
	if planet_def.has("gas_giant") and (planet_def["gas_giant"] is Dictionary):
		var gg: Dictionary = planet_def["gas_giant"]
		_has_gas_giant = true
		var gg_dir: Vector3 = (gg.get("dir", Vector3(-0.35, 0.46, -0.82)) as Vector3).normalized()
		var gg_dist: float = _sky_dist * 0.84
		var gg_r: float = gg_dist * sin(float(gg.get("angular_radius", 0.22)))
		var gg_col: Color = gg.get("color", Color(0.86, 0.64, 0.44))
		var gg_ring_col: Color = gg.get("ring_color", Color(0.92, 0.82, 0.66, 0.55))

		var gg_pivot := Node3D.new()
		gg_pivot.name = "GasGiant_%s" % str(gg.get("name", "Giant"))
		gg_pivot.position = gg_dir * gg_dist
		gg_pivot.rotation_degrees = Vector3(14.0, 22.0, -18.0)
		_sky_dome_root.add_child(gg_pivot)

		var gg_sm := SphereMesh.new()
		gg_sm.radius = gg_r
		gg_sm.height = gg_r * 2.0
		gg_sm.radial_segments = 40
		gg_sm.rings = 24
		var gg_mat := StandardMaterial3D.new()
		gg_mat.albedo_color = gg_col
		gg_mat.roughness = 0.85
		var gg_mi := MeshInstance3D.new()
		gg_mi.mesh = gg_sm
		gg_mi.material_override = gg_mat
		gg_pivot.add_child(gg_mi)

		# Anneau plat semi-transparent
		var ring_mesh := _build_flat_ring_mesh(gg_r * 1.28, gg_r * 2.05, 64)
		var ring_mat := StandardMaterial3D.new()
		ring_mat.albedo_color = gg_ring_col
		ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		ring_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		ring_mat.roughness = 0.7
		var ring_mi := MeshInstance3D.new()
		ring_mi.mesh = ring_mesh
		ring_mi.material_override = ring_mat
		gg_pivot.add_child(ring_mi)

	# 4. Anneau de chantiers orbitaux (Terre-One, mode sphère géante)
	if not local_sky_only and bool(planet_def.get("orbital_ring", false)):
		_has_orbital_ring = true
		var ring_r: float = planet_r * 1.09
		var tor := TorusMesh.new()
		tor.inner_radius = ring_r - 140.0
		tor.outer_radius = ring_r + 140.0
		tor.rings = 96
		tor.ring_segments = 8
		var omat := StandardMaterial3D.new()
		omat.albedo_color = Color(0.62, 0.74, 0.86)
		omat.emission_enabled = true
		omat.emission = Color(0.28, 0.72, 1.0)
		omat.emission_energy_multiplier = 0.75
		omat.roughness = 0.45
		omat.metallic = 0.8
		var omi := MeshInstance3D.new()
		omi.name = "OrbitalShipyardRing"
		omi.mesh = tor
		omi.material_override = omat
		omi.rotation_degrees = Vector3(12.0, 0.0, 8.0)
		_orbital_ring_root.add_child(omi)

	# 5. Planètes sœurs lointaines + Champ d'étoiles (mode sphère géante)
	if not local_sky_only:
		_sisters_root = Node3D.new()
		_sisters_root.name = "SisterPlanets"
		_sisters_root.visible = false
		_sky_dome_root.add_child(_sisters_root)

		var sister_dirs := [
			Vector3(0.76, 0.34, 0.55).normalized(),
			Vector3(-0.78, 0.28, 0.56).normalized(),
			Vector3(0.22, -0.42, 0.88).normalized(),
			Vector3(-0.32, -0.35, -0.88).normalized(),
		]
		var idx: int = 0
		for pid in all_planets.keys():
			if str(pid) == active_id:
				continue
			var other: Dictionary = all_planets[pid]
			var s_dir: Vector3 = sister_dirs[idx % sister_dirs.size()]
			var s_col: Color = other.get("globe_color", Color(0.7, 0.7, 0.75))
			var s_sm := SphereMesh.new()
			s_sm.radius = _sky_dist * 0.018
			s_sm.height = s_sm.radius * 2.0
			s_sm.radial_segments = 16
			s_sm.rings = 10
			var s_mat := StandardMaterial3D.new()
			s_mat.albedo_color = s_col
			s_mat.emission_enabled = true
			s_mat.emission = s_col
			s_mat.emission_energy_multiplier = 0.25
			var s_mi := MeshInstance3D.new()
			s_mi.name = "Sister_%s" % str(pid)
			s_mi.mesh = s_sm
			s_mi.material_override = s_mat
			s_mi.position = s_dir * (_sky_dist * 1.04)
			_sisters_root.add_child(s_mi)
			idx += 1
			_sister_count += 1

		var star_mesh := BoxMesh.new()
		star_mesh.size = Vector3(135.0, 135.0, 135.0)
		var star_mat := StandardMaterial3D.new()
		star_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		star_mat.albedo_color = Color(0.92, 0.96, 1.0, 0.92)
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = star_mesh
		mm.instance_count = 360
		var rng := RandomNumberGenerator.new()
		rng.seed = 12820371
		for i in range(mm.instance_count):
			var d := Vector3(rng.randf_range(-1.0, 1.0), rng.randf_range(-1.0, 1.0), rng.randf_range(-1.0, 1.0)).normalized()
			var dist: float = rng.randf_range(_sky_dist * 0.96, _sky_dist * 1.18)
			var sc: float = rng.randf_range(0.55, 1.65)
			mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3.ONE * sc), d * dist))
		_stars_mm = MultiMeshInstance3D.new()
		_stars_mm.name = "Starfield"
		_stars_mm.multimesh = mm
		_stars_mm.material_override = star_mat
		_stars_mm.visible = false
		_sky_dome_root.add_child(_stars_mm)


func _build_flat_ring_mesh(inner_r: float, outer_r: float, segs: int) -> ArrayMesh:
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var idx := PackedInt32Array()
	verts.resize((segs + 1) * 2)
	norms.resize((segs + 1) * 2)
	idx.resize(segs * 6)
	for i in range(segs + 1):
		var a: float = (float(i) / float(segs)) * TAU
		var ca: float = cos(a)
		var sa: float = sin(a)
		verts[i * 2] = Vector3(ca * inner_r, 0.0, sa * inner_r)
		verts[i * 2 + 1] = Vector3(ca * outer_r, 0.0, sa * outer_r)
		norms[i * 2] = Vector3.UP
		norms[i * 2 + 1] = Vector3.UP
	var ii: int = 0
	for i in range(segs):
		var a0: int = i * 2
		var b0: int = a0 + 1
		var a1: int = a0 + 2
		var b1: int = a0 + 3
		idx[ii] = a0; idx[ii + 1] = b0; idx[ii + 2] = b1
		idx[ii + 3] = a0; idx[ii + 4] = b1; idx[ii + 5] = a1
		ii += 6
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_NORMAL] = norms
	arrays[Mesh.ARRAY_INDEX] = idx
	var m := ArrayMesh.new()
	m.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return m


func _orient_sun_light(light: DirectionalLight3D, sun_dir: Vector3) -> void:
	if light == null:
		return
	var up_ref: Vector3 = Vector3.UP if absf(sun_dir.dot(Vector3.UP)) < 0.96 else Vector3.RIGHT
	light.basis = Basis.looking_at(-sun_dir.normalized(), up_ref)


func update_frame(
	delta: float,
	anchor_pos: Vector3,
	planet_center_local: Vector3,
	altitude_m: float,
	game_hour: float = -1.0
) -> void:
	_ensure_roots()
	_sky_dome_root.position = anchor_pos
	_orbital_ring_root.position = planet_center_local

	_moon_time += delta
	for me in _moon_entries:
		var node: Node3D = me["node"]
		if node == null:
			continue
		var angle: float = _moon_time * float(me["orbit_speed"])
		var dir: Vector3 = (me["base_dir"] as Vector3).rotated(me["orbit_axis"], angle)
		node.position = dir * float(me["dist"])

	var hour_angle: float = 0.0
	if game_hour >= 0.0 and not _local_sky_only:
		hour_angle = ((game_hour - 12.0) / 24.0) * TAU * 0.35
		for se in _sun_entries:
			var s_node: Node3D = se["node"]
			var s_light: DirectionalLight3D = se["light"]
			var d: Vector3 = (se["base_dir"] as Vector3).rotated(Vector3.RIGHT, hour_angle).normalized()
			if s_node != null:
				s_node.position = d * _sky_dist
			if s_light != null:
				_orient_sun_light(s_light, d)

	if not _local_sky_only:
		var show_space: bool = altitude_m > 3000.0
		if _stars_mm != null:
			_stars_mm.visible = show_space or (game_hour >= 0.0 and (game_hour < 6.0 or game_hour > 19.5))
		if _sisters_root != null:
			_sisters_root.visible = show_space


func get_celestial_summary() -> Dictionary:
	return {
		"suns_count": _sun_entries.size(),
		"moons_count": _moon_entries.size(),
		"has_gas_giant": _has_gas_giant,
		"has_orbital_ring": _has_orbital_ring,
		"sister_planets_count": _sister_count,
		"local_sky_only": _local_sky_only,
	}
