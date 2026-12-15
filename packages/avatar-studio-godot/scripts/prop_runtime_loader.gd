class_name PropRuntimeLoader
extends RefCounted
## Charge des props 3D (.glb / .gltf) ou construit des props natifs de studio de tournage,
## active les ombres PBR et cale automatiquement la base de l'objet sur le sol (y = 0).

const BUILTIN_PROPS := [
	{"id": "builtin:armchair", "label": "🪑 Fauteuil Studio"},
	{"id": "builtin:table", "label": "🛋️ Table Basse"},
	{"id": "builtin:spotlight", "label": "💡 Projecteur Cinéma"},
	{"id": "builtin:plant", "label": "🪴 Plante Déco"},
]

const PROP_SEARCH_DIRS := [
	"/home/lbg/projects/LBG_Studios/tools/studio_content_engine/output/props_3d",
	"/home/lbg/projects/LBG_Studios/tools/studio_content_engine/assets/props",
	"A:/LBG_Studios/tools/studio_content_engine/output/props_3d",
	"A:/LBG_Studios/tools/studio_content_engine/assets/props",
]

static func resolve_prop_path(source: String) -> String:
	var s := source.strip_edges()
	if s == "" or s.begins_with("builtin:"):
		return s
	if FileAccess.file_exists(s):
		return s
	var fname := s.get_file()
	for d in PROP_SEARCH_DIRS:
		var cand: String = d.path_join(fname)
		if FileAccess.file_exists(cand):
			return cand
	return s

static func load_prop(source: String, prop_name: String = "") -> Node3D:
	var resolved := resolve_prop_path(source)
	var holder := Node3D.new()
	holder.name = "Prop_" + (prop_name if prop_name != "" else resolved.get_file().get_basename()).replace(" ", "_")

	if resolved.begins_with("builtin:"):
		var built := _build_builtin(resolved)
		holder.add_child(built)
		return holder

	if not FileAccess.file_exists(resolved):
		push_warning("[PropRuntimeLoader] Fichier GLB introuvable: " + resolved)
		holder.queue_free()
		return null

	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	var err := doc.append_from_file(resolved, state)
	if err != OK:
		push_warning("[PropRuntimeLoader] Échec chargement GLB %s (err=%d)" % [resolved, err])
		holder.queue_free()
		return null

	var scene := doc.generate_scene(state)
	if scene == null:
		holder.queue_free()
		return null

	var model_root := scene as Node3D
	if model_root == null:
		model_root = Node3D.new()
		model_root.add_child(scene)
	holder.add_child(model_root)

	# Activer les ombres et caler la base AABB à y = 0
	var min_y := 1e9
	var found_mesh := false
	for m in model_root.find_children("*", "MeshInstance3D", true, false):
		var mi := m as MeshInstance3D
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		if mi.mesh != null:
			var aabb := mi.mesh.get_aabb()
			min_y = minf(min_y, aabb.position.y + mi.position.y)
			found_mesh = true
	if found_mesh and absf(min_y) < 100.0:
		model_root.position.y -= min_y

	return holder

static func _make_mat(col: Color, rough: float = 0.5, metal: float = 0.1, emit: Color = Color.BLACK, emit_e: float = 0.0) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.roughness = rough
	m.metallic = metal
	if emit_e > 0.0:
		m.emission_enabled = true
		m.emission = emit
		m.emission_energy_multiplier = emit_e
	return m

static func _add_box(parent: Node3D, sz: Vector3, pos: Vector3, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var bx := BoxMesh.new()
	bx.size = sz
	mi.mesh = bx
	mi.position = pos
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	parent.add_child(mi)
	return mi

static func _add_cyl(parent: Node3D, rt: float, rb: float, h: float, pos: Vector3, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var cy := CylinderMesh.new()
	cy.top_radius = rt
	cy.bottom_radius = rb
	cy.height = h
	mi.mesh = cy
	mi.position = pos
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	parent.add_child(mi)
	return mi

static func _build_builtin(kind: String) -> Node3D:
	var root := Node3D.new()
	match kind:
		"builtin:armchair":
			var fabric := _make_mat(Color(0.54, 0.14, 0.22), 0.82, 0.04)
			var wood := _make_mat(Color(0.24, 0.15, 0.10), 0.45, 0.08)
			_add_box(root, Vector3(0.86, 0.22, 0.80), Vector3(0, 0.35, 0), fabric)
			_add_box(root, Vector3(0.86, 0.62, 0.18), Vector3(0, 0.72, -0.32), fabric)
			_add_box(root, Vector3(0.14, 0.36, 0.78), Vector3(-0.38, 0.52, 0), fabric)
			_add_box(root, Vector3(0.14, 0.36, 0.78), Vector3(0.38, 0.52, 0), fabric)
			for lx in [-0.34, 0.34]:
				for lz in [-0.30, 0.30]:
					_add_cyl(root, 0.035, 0.025, 0.24, Vector3(lx, 0.12, lz), wood)
		"builtin:table":
			var top_m := _make_mat(Color(0.28, 0.18, 0.12), 0.32, 0.12)
			var leg_m := _make_mat(Color(0.82, 0.66, 0.30), 0.25, 0.78)
			_add_cyl(root, 0.62, 0.62, 0.06, Vector3(0, 0.46, 0), top_m)
			_add_cyl(root, 0.08, 0.22, 0.44, Vector3(0, 0.22, 0), leg_m)
		"builtin:spotlight":
			var steel := _make_mat(Color(0.12, 0.14, 0.18), 0.30, 0.82)
			var bulb := _make_mat(Color(1.0, 0.96, 0.88), 0.10, 0.0, Color(1.0, 0.94, 0.82), 3.6)
			_add_cyl(root, 0.025, 0.04, 1.85, Vector3(0, 0.925, 0), steel)
			_add_cyl(root, 0.24, 0.26, 0.05, Vector3(0, 0.025, 0), steel)
			var head := _add_box(root, Vector3(0.26, 0.22, 0.30), Vector3(0, 1.92, 0.04), steel)
			head.rotation_degrees.x = -18.0
			var lens := _add_cyl(root, 0.09, 0.09, 0.04, Vector3(0, 1.88, 0.19), bulb)
			lens.rotation_degrees.x = 72.0
			var spot := SpotLight3D.new()
			spot.position = Vector3(0, 1.88, 0.22)
			spot.rotation_degrees = Vector3(-18.0, 180.0, 0.0)
			spot.light_energy = 3.2
			spot.spot_range = 10.0
			spot.spot_angle = 36.0
			root.add_child(spot)
		_: # builtin:plant
			var pot := _make_mat(Color(0.76, 0.42, 0.28), 0.70, 0.04)
			var leaf := _make_mat(Color(0.16, 0.48, 0.22), 0.65, 0.02)
			_add_cyl(root, 0.24, 0.17, 0.40, Vector3(0, 0.20, 0), pot)
			var crown := MeshInstance3D.new()
			var sp := SphereMesh.new()
			sp.radius = 0.36
			sp.height = 0.78
			crown.mesh = sp
			crown.position = Vector3(0, 0.78, 0)
			crown.material_override = leaf
			crown.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
			root.add_child(crown)
	return root


static func get_default_slots_for_prop(
	source: String,
	prop_prefix: String,
	world_pos: Vector3,
	yaw_deg: float,
	prop_scale: float = 1.0
) -> Array[Dictionary]:
	var src: String = source.strip_edges().to_lower()
	var rot_y: Quaternion = Quaternion(Vector3.UP, deg_to_rad(yaw_deg))
	var sc: float = maxf(0.15, prop_scale)
	var out: Array[Dictionary] = []

	if src.contains("armchair") or src.contains("chair") or src.contains("sofa") or src.contains("couch"):
		var off: Vector3 = rot_y * (Vector3(0.0, 0.0, 0.06) * sc)
		out.append({
			"slot_id": "%s_sit" % prop_prefix,
			"kind": "sit",
			"world_pos": world_pos + off,
			"yaw_deg": yaw_deg,
			"pose": "sit",
			"source": prop_prefix,
		})
	elif src.contains("table") or src.contains("desk") or src.contains("bar"):
		var off_a: Vector3 = rot_y * (Vector3(0.0, 0.0, 0.78) * sc)
		var off_b: Vector3 = rot_y * (Vector3(0.0, 0.0, -0.78) * sc)
		out.append({
			"slot_id": "%s_lean_front" % prop_prefix,
			"kind": "lean",
			"world_pos": world_pos + off_a,
			"yaw_deg": wrapf(yaw_deg + 180.0, -180.0, 180.0),
			"pose": "idolPose",
			"source": prop_prefix,
		})
		out.append({
			"slot_id": "%s_lean_back" % prop_prefix,
			"kind": "lean",
			"world_pos": world_pos + off_b,
			"yaw_deg": yaw_deg,
			"pose": "idolPose",
			"source": prop_prefix,
		})
	else:
		var off_s: Vector3 = rot_y * (Vector3(0.0, 0.0, 0.75) * sc)
		out.append({
			"slot_id": "%s_stand" % prop_prefix,
			"kind": "stand",
			"world_pos": world_pos + off_s,
			"yaw_deg": wrapf(yaw_deg + 180.0, -180.0, 180.0),
			"pose": "idle",
			"source": prop_prefix,
		})
	return out
