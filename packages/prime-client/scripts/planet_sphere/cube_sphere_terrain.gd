# cube_sphere_terrain.gd — Cube-Sphere Quadtree CDLOD 6 faces multi-rayons
# Surface 0 : grille terrain + normal map triplanaire. Surface 1 : jupes CULL_DISABLED anti-fissures.
extends Node3D
class_name CubeSphereTerrain

const PlanetMathRef := preload("res://scripts/planet_sphere/planet_math.gd")
const SphereOrigin64Ref := preload("res://scripts/planet_sphere/sphere_origin64.gd")
const TerrainSamplerRef := preload("res://scripts/planet_sphere/planet_terrain_sampler.gd")

const MAX_DEPTH: int = 9
const PATCH_RES: int = 12
const SPLIT_FACTOR: float = 1.15
const MERGE_FACTOR: float = 1.55
const COLLIDER_MAX_DIST_M: float = 150.0
const COLLIDER_MIN_DEPTH: int = 8
const MAX_BUILDS_PER_FRAME: int = 1

# 6 faces : [normal, u_axis, v_axis]
const CUBE_FACES: Array[Array] = [
	[Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, -1.0), Vector3(0.0, 1.0, 0.0)],   # +X
	[Vector3(-1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0), Vector3(0.0, 1.0, 0.0)],   # -X
	[Vector3(0.0, 1.0, 0.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)],    # +Y
	[Vector3(0.0, -1.0, 0.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, -1.0)],  # -Y
	[Vector3(0.0, 0.0, 1.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 1.0, 0.0)],    # +Z
	[Vector3(0.0, 0.0, -1.0), Vector3(-1.0, 0.0, 0.0), Vector3(0.0, 1.0, 0.0)],  # -Z
]


class QuadNode:
	var face_idx: int
	var depth: int
	var u0: float
	var v0: float
	var u1: float
	var v1: float
	var arc_m: float
	var center_dir: Vector3
	var anchor_x: float
	var anchor_y: float
	var anchor_z: float
	var children: Array = []
	var mesh_inst: MeshInstance3D = null
	var body: StaticBody3D = null
	var collider_faces: PackedVector3Array = PackedVector3Array()
	var built: bool = false
	var queued: bool = false

	func is_leaf() -> bool:
		return children.is_empty()


var _sampler: TerrainSamplerRef = null
var _origin: SphereOrigin64Ref = null
var _material: StandardMaterial3D = null
var _skirt_material: StandardMaterial3D = null
var _planet_radius_m: float = PlanetMathRef.PLANET_RADIUS_M
var _face_arc_m: float = PlanetMathRef.PLANET_RADIUS_M * PI * 0.5
var _roots: Array[QuadNode] = []
var _face_flip_winding: Array[bool] = []
var _build_queue: Array[QuadNode] = []
var _active_leaves: Array[QuadNode] = []
var enable_colliders: bool = true


func _init() -> void:
	# Grain de sol léger triplanaire (compatible gl_compatibility & headless sans .get_image())
	var grain_noise := FastNoiseLite.new()
	grain_noise.seed = 4074367
	grain_noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	grain_noise.fractal_type = FastNoiseLite.FRACTAL_FBM
	grain_noise.fractal_octaves = 3
	grain_noise.frequency = 0.08

	var grain_norm := NoiseTexture2D.new()
	grain_norm.width = 128
	grain_norm.height = 128
	grain_norm.seamless = true
	grain_norm.as_normal_map = true
	grain_norm.bump_strength = 1.6
	grain_norm.noise = grain_noise

	_material = StandardMaterial3D.new()
	_material.vertex_color_use_as_albedo = true
	_material.roughness = 0.90
	_material.metallic = 0.02
	_material.cull_mode = BaseMaterial3D.CULL_BACK
	_material.normal_enabled = true
	_material.normal_texture = grain_norm
	_material.uv1_triplanar = true
	_material.uv1_scale = Vector3(0.14, 0.14, 0.14)

	_skirt_material = StandardMaterial3D.new()
	_skirt_material.vertex_color_use_as_albedo = true
	_skirt_material.roughness = 0.92
	_skirt_material.metallic = 0.02
	_skirt_material.cull_mode = BaseMaterial3D.CULL_DISABLED

	_compute_face_windings()


func _compute_face_windings() -> void:
	_face_flip_winding.clear()
	for f in CUBE_FACES:
		var n: Vector3 = f[0]
		var u: Vector3 = f[1]
		var v: Vector3 = f[2]
		var p0: Vector3 = PlanetMathRef.spherify_cube_point(n)
		var p1: Vector3 = PlanetMathRef.spherify_cube_point(n + u * 0.1)
		var p2: Vector3 = PlanetMathRef.spherify_cube_point(n + v * 0.1)
		var outward_dot: float = (p2 - p0).cross(p1 - p0).dot(n)
		_face_flip_winding.append(outward_dot < 0.0)


func setup(sampler: TerrainSamplerRef, origin: SphereOrigin64Ref) -> void:
	clear_terrain()
	_sampler = sampler
	_origin = origin
	_planet_radius_m = sampler.get_planet_radius() if sampler != null else PlanetMathRef.PLANET_RADIUS_M
	_face_arc_m = _planet_radius_m * PI * 0.5
	_roots.clear()
	for i in range(CUBE_FACES.size()):
		var node := _create_node(i, 0, -1.0, -1.0, 1.0, 1.0)
		_roots.append(node)


func clear_terrain() -> void:
	for r in _roots:
		_free_subtree(r)
	_roots.clear()
	_build_queue.clear()
	_active_leaves.clear()


func _create_node(face_idx: int, depth: int, u0: float, v0: float, u1: float, v1: float) -> QuadNode:
	var n := QuadNode.new()
	n.face_idx = face_idx
	n.depth = depth
	n.u0 = u0
	n.v0 = v0
	n.u1 = u1
	n.v1 = v1
	n.arc_m = _face_arc_m / pow(2.0, float(depth))

	var uc: float = (u0 + u1) * 0.5
	var vc: float = (v0 + v1) * 0.5
	var f: Array = CUBE_FACES[face_idx]
	var cube_pt: Vector3 = (f[0] as Vector3) + (f[1] as Vector3) * uc + (f[2] as Vector3) * vc
	var dir: Vector3 = PlanetMathRef.spherify_cube_point(cube_pt)
	n.center_dir = dir
	var r: float = _sampler.sample_radius(dir) if _sampler != null else _planet_radius_m
	n.anchor_x = float(dir.x) * r
	n.anchor_y = float(dir.y) * r
	n.anchor_z = float(dir.z) * r
	return n


func _free_node_visuals(node: QuadNode) -> void:
	if node.body != null:
		node.body.queue_free()
		node.body = null
	if node.mesh_inst != null:
		node.mesh_inst.queue_free()
		node.mesh_inst = null
	node.collider_faces = PackedVector3Array()
	node.built = false
	node.queued = false


func _free_subtree(node: QuadNode) -> void:
	for c in node.children:
		_free_subtree(c)
	node.children.clear()
	_free_node_visuals(node)


func update_lod(focus_local_pos: Vector3, force_sync: bool = false) -> void:
	if _sampler == null or _origin == null or _roots.is_empty():
		return

	_active_leaves.clear()
	for r in _roots:
		_traverse_lod(r, focus_local_pos)

	_build_queue.sort_custom(func(a: QuadNode, b: QuadNode) -> bool:
		var pa: Vector3 = _origin.planet_to_local(a.anchor_x, a.anchor_y, a.anchor_z)
		var pb: Vector3 = _origin.planet_to_local(b.anchor_x, b.anchor_y, b.anchor_z)
		return pa.distance_squared_to(focus_local_pos) < pb.distance_squared_to(focus_local_pos)
	)

	var budget: int = _build_queue.size() if force_sync else MAX_BUILDS_PER_FRAME
	var built_now: int = 0
	var remaining: Array[QuadNode] = []
	for node in _build_queue:
		if not node.is_leaf() or node.built:
			node.queued = false
			continue
		if built_now < budget:
			_build_patch(node)
			node.queued = false
			built_now += 1
		else:
			remaining.append(node)
	_build_queue = remaining

	for leaf in _active_leaves:
		if not leaf.built:
			continue
		var local_pos: Vector3 = _origin.planet_to_local(leaf.anchor_x, leaf.anchor_y, leaf.anchor_z)
		if leaf.mesh_inst != null:
			leaf.mesh_inst.position = local_pos
		var dist: float = local_pos.distance_to(focus_local_pos)
		var need_collider: bool = enable_colliders and leaf.depth >= COLLIDER_MIN_DEPTH and (dist - leaf.arc_m * 0.72) <= COLLIDER_MAX_DIST_M
		if need_collider and leaf.body == null:
			_attach_collider(leaf)
		elif not need_collider and leaf.body != null:
			leaf.body.queue_free()
			leaf.body = null


func _traverse_lod(node: QuadNode, focus_local_pos: Vector3) -> void:
	var local_pos: Vector3 = _origin.planet_to_local(node.anchor_x, node.anchor_y, node.anchor_z)
	var half_diag: float = node.arc_m * 0.72
	var eff_dist: float = maxf(0.0, local_pos.distance_to(focus_local_pos) - half_diag)

	if node.is_leaf():
		if node.depth < MAX_DEPTH and eff_dist < node.arc_m * SPLIT_FACTOR:
			_split_node(node)
			for c in node.children:
				_traverse_lod(c, focus_local_pos)
			return
		_active_leaves.append(node)
		if not node.built and not node.queued:
			node.queued = true
			_build_queue.append(node)
	else:
		if eff_dist > node.arc_m * MERGE_FACTOR:
			for c in node.children:
				_free_subtree(c)
			node.children.clear()
			_active_leaves.append(node)
			if not node.built and not node.queued:
				node.queued = true
				_build_queue.append(node)
			return
		for c in node.children:
			_traverse_lod(c, focus_local_pos)


func _split_node(node: QuadNode) -> void:
	var um: float = (node.u0 + node.u1) * 0.5
	var vm: float = (node.v0 + node.v1) * 0.5
	node.children = [
		_create_node(node.face_idx, node.depth + 1, node.u0, node.v0, um, vm),
		_create_node(node.face_idx, node.depth + 1, um, node.v0, node.u1, vm),
		_create_node(node.face_idx, node.depth + 1, node.u0, vm, um, node.v1),
		_create_node(node.face_idx, node.depth + 1, um, vm, node.u1, node.v1),
	]
	_free_node_visuals(node)


func _build_patch(node: QuadNode) -> void:
	var f: Array = CUBE_FACES[node.face_idx]
	var face_n: Vector3 = f[0]
	var face_u: Vector3 = f[1]
	var face_v: Vector3 = f[2]
	var flip: bool = _face_flip_winding[node.face_idx]

	var res: int = PATCH_RES
	var stride: int = res + 1
	var grid_count: int = stride * stride
	var skirt_depth: float = maxf(node.arc_m * 0.08, 12.0)

	var verts := PackedVector3Array()
	var dirs := PackedVector3Array()
	var heights := PackedFloat32Array()
	var normals := PackedVector3Array()
	var colors := PackedColorArray()
	var indices := PackedInt32Array()

	verts.resize(grid_count)
	dirs.resize(grid_count)
	heights.resize(grid_count)
	normals.resize(grid_count)
	colors.resize(grid_count)

	var ax: float = node.anchor_x
	var ay: float = node.anchor_y
	var az: float = node.anchor_z

	var du: float = (node.u1 - node.u0) / float(res)
	var dv: float = (node.v1 - node.v0) / float(res)

	for iv in range(stride):
		var cv: float = node.v0 + float(iv) * dv
		for iu in range(stride):
			var cu: float = node.u0 + float(iu) * du
			var idx: int = iv * stride + iu
			var d: Vector3 = PlanetMathRef.spherify_cube_point(face_n + face_u * cu + face_v * cv)
			var h: float = _sampler.sample_height(d)
			var r: float = _planet_radius_m + h
			var vx: float = float(d.x) * r - ax
			var vy: float = float(d.y) * r - ay
			var vz: float = float(d.z) * r - az
			verts[idx] = Vector3(vx, vy, vz)
			dirs[idx] = d
			heights[idx] = h

	for iv in range(stride):
		var iv0: int = maxi(0, iv - 1)
		var iv1: int = mini(res, iv + 1)
		for iu in range(stride):
			var iu0: int = maxi(0, iu - 1)
			var iu1: int = mini(res, iu + 1)
			var idx: int = iv * stride + iu
			var d: Vector3 = dirs[idx]
			var tu: Vector3 = verts[iv * stride + iu1] - verts[iv * stride + iu0]
			var tv: Vector3 = verts[iv1 * stride + iu] - verts[iv0 * stride + iu]
			var n: Vector3 = tv.cross(tu)
			if n.length_squared() < 1e-8:
				n = d
			else:
				n = n.normalized()
			if n.dot(d) < 0.0:
				n = -n
			normals[idx] = n
			var slope: float = 1.0 - clampf(n.dot(d), 0.0, 1.0)
			colors[idx] = _sampler.sample_color(d, heights[idx], slope)

	# Surface 0 : grille principale du terrain
	var keep_collider_tris: bool = enable_colliders and node.depth >= COLLIDER_MIN_DEPTH
	var col_tris := PackedVector3Array()
	if keep_collider_tris:
		col_tris.resize(res * res * 6)
	var ci: int = 0

	indices.resize(res * res * 6)
	var ii: int = 0
	for iv in range(res):
		for iu in range(res):
			var v00: int = iv * stride + iu
			var v10: int = v00 + 1
			var v01: int = v00 + stride
			var v11: int = v01 + 1
			if not flip:
				indices[ii] = v00; indices[ii + 1] = v10; indices[ii + 2] = v11
				indices[ii + 3] = v00; indices[ii + 4] = v11; indices[ii + 5] = v01
			else:
				indices[ii] = v00; indices[ii + 1] = v11; indices[ii + 2] = v10
				indices[ii + 3] = v00; indices[ii + 4] = v01; indices[ii + 5] = v11
			if keep_collider_tris:
				col_tris[ci] = verts[indices[ii]]
				col_tris[ci + 1] = verts[indices[ii + 1]]
				col_tris[ci + 2] = verts[indices[ii + 2]]
				col_tris[ci + 3] = verts[indices[ii + 3]]
				col_tris[ci + 4] = verts[indices[ii + 4]]
				col_tris[ci + 5] = verts[indices[ii + 5]]
				ci += 6
			ii += 6

	var arr_mesh := ArrayMesh.new()
	var surf0 := []
	surf0.resize(Mesh.ARRAY_MAX)
	surf0[Mesh.ARRAY_VERTEX] = verts
	surf0[Mesh.ARRAY_NORMAL] = normals
	surf0[Mesh.ARRAY_COLOR] = colors
	surf0[Mesh.ARRAY_INDEX] = indices
	arr_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, surf0)
	arr_mesh.surface_set_material(0, _material)

	# Surface 1 : 4 jupes descendantes (CULL_DISABLED → zéro fissure inter-LOD)
	var skirt_verts := PackedVector3Array()
	var skirt_norms := PackedVector3Array()
	var skirt_cols := PackedColorArray()
	var skirt_idx := PackedInt32Array()
	skirt_verts.resize(8 * stride)
	skirt_norms.resize(8 * stride)
	skirt_cols.resize(8 * stride)
	skirt_idx.resize(res * 4 * 6)

	var edge_defs := [
		[0, 1],            # top (v=0)
		[res * stride, 1], # bot (v=res)
		[0, stride],       # left (u=0)
		[res, stride],     # right (u=res)
	]
	var si: int = 0
	for edge_i in range(4):
		var start_i: int = edge_defs[edge_i][0]
		var step_i: int = edge_defs[edge_i][1]
		var v_base: int = edge_i * stride * 2
		for k in range(stride):
			var src: int = start_i + k * step_i
			var top_v: int = v_base + k
			var bot_v: int = v_base + stride + k
			skirt_verts[top_v] = verts[src]
			skirt_verts[bot_v] = verts[src] - dirs[src] * skirt_depth
			skirt_norms[top_v] = normals[src]
			skirt_norms[bot_v] = normals[src]
			skirt_cols[top_v] = colors[src]
			skirt_cols[bot_v] = colors[src].darkened(0.06)
		for k in range(res):
			var t0: int = v_base + k
			var t1: int = v_base + k + 1
			var b0: int = v_base + stride + k
			var b1: int = v_base + stride + k + 1
			skirt_idx[si] = t0; skirt_idx[si + 1] = t1; skirt_idx[si + 2] = b1
			skirt_idx[si + 3] = t0; skirt_idx[si + 4] = b1; skirt_idx[si + 5] = b0
			si += 6

	var surf1 := []
	surf1.resize(Mesh.ARRAY_MAX)
	surf1[Mesh.ARRAY_VERTEX] = skirt_verts
	surf1[Mesh.ARRAY_NORMAL] = skirt_norms
	surf1[Mesh.ARRAY_COLOR] = skirt_cols
	surf1[Mesh.ARRAY_INDEX] = skirt_idx
	arr_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, surf1)
	arr_mesh.surface_set_material(1, _skirt_material)

	var mi := MeshInstance3D.new()
	mi.name = "P_f%d_d%d" % [node.face_idx, node.depth]
	mi.mesh = arr_mesh
	mi.position = _origin.planet_to_local(ax, ay, az)
	add_child(mi)

	node.mesh_inst = mi
	node.collider_faces = col_tris
	node.built = true


func _attach_collider(node: QuadNode) -> void:
	if node.mesh_inst == null or node.collider_faces.is_empty():
		return
	var sb := StaticBody3D.new()
	sb.name = "Collider"
	var cs := CollisionShape3D.new()
	var shape := ConcavePolygonShape3D.new()
	shape.set_faces(node.collider_faces)
	cs.shape = shape
	sb.add_child(cs)
	node.mesh_inst.add_child(sb)
	node.body = sb


func reposition_patches() -> void:
	if _origin == null:
		return
	for leaf in _active_leaves:
		if leaf.mesh_inst != null:
			leaf.mesh_inst.position = _origin.planet_to_local(leaf.anchor_x, leaf.anchor_y, leaf.anchor_z)


func get_stats() -> Dictionary:
	var collider_count: int = 0
	var max_d: int = 0
	var surf_count_sample: int = 0
	var skirt_cull_ok: bool = (_skirt_material.cull_mode == BaseMaterial3D.CULL_DISABLED)
	for leaf in _active_leaves:
		if leaf.body != null:
			collider_count += 1
		if leaf.depth > max_d:
			max_d = leaf.depth
		if surf_count_sample == 0 and leaf.mesh_inst != null and leaf.mesh_inst.mesh != null:
			surf_count_sample = leaf.mesh_inst.mesh.get_surface_count()
	return {
		"leaf_count": _active_leaves.size(),
		"collider_count": collider_count,
		"max_depth_active": max_d,
		"pending_builds": _build_queue.size(),
		"surface_count": surf_count_sample,
		"skirt_cull_disabled": skirt_cull_ok,
	}


func verify_outward_winding() -> bool:
	for face_idx in range(CUBE_FACES.size()):
		var f: Array = CUBE_FACES[face_idx]
		var face_n: Vector3 = f[0]
		var face_u: Vector3 = f[1]
		var face_v: Vector3 = f[2]
		var flip: bool = _face_flip_winding[face_idx]
		var p00: Vector3 = PlanetMathRef.spherify_cube_point(face_n)
		var p10: Vector3 = PlanetMathRef.spherify_cube_point(face_n + face_u * 0.1)
		var p11: Vector3 = PlanetMathRef.spherify_cube_point(face_n + face_u * 0.1 + face_v * 0.1)
		var a: Vector3 = p00
		var b: Vector3 = p11 if flip else p10
		var c: Vector3 = p10 if flip else p11
		if (c - a).cross(b - a).dot(face_n) <= 0.0:
			push_error("Winding inversé sur face %d" % face_idx)
			return false
	for leaf in _active_leaves:
		if not leaf.built or leaf.mesh_inst == null or leaf.mesh_inst.mesh == null:
			continue
		var arr: Array = leaf.mesh_inst.mesh.surface_get_arrays(0)
		var norms: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
		if norms.is_empty():
			return false
		var center_n: Vector3 = norms[norms.size() / 4]
		if center_n.dot(leaf.center_dir) <= 0.25:
			push_error("Normale feuille inversée face=%d" % leaf.face_idx)
			return false
	return true
