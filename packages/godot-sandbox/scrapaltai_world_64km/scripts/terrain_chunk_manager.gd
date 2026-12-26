# terrain_chunk_manager.gd — Streaming dynamique de chunks 3D sur 64 000 x 64 000 m
extends Node3D
class_name TerrainChunkManager

const CHUNK_SIZE := 512.0
const ACTIVE_RADIUS := 3
const LOD_RADIUS := 6
const WORLD_MIN := -32000.0
const WORLD_MAX := 32000.0
const PLANET_IMG_PATH := "res://assets/scrapaltai_planet.jpg"

var _noise: FastNoiseLite
var _detail_noise: FastNoiseLite
var _planet_img: Image = null
var _chunks: Dictionary = {} # Vector2i -> {node: MeshInstance3D, detailed: bool}
var _active_count: int = 0
var _mat_hi: StandardMaterial3D
var _mat_lo: StandardMaterial3D


func _init() -> void:
	_noise = FastNoiseLite.new()
	_noise.seed = 2026
	_noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	_noise.frequency = 0.00018
	_noise.fractal_octaves = 4

	_detail_noise = FastNoiseLite.new()
	_detail_noise.seed = 4242
	_detail_noise.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	_detail_noise.frequency = 0.0022
	_detail_noise.fractal_octaves = 2

	_mat_hi = StandardMaterial3D.new()
	_mat_hi.vertex_color_use_as_albedo = true
	_mat_hi.roughness = 0.94

	_mat_lo = StandardMaterial3D.new()
	_mat_lo.vertex_color_use_as_albedo = true
	_mat_lo.roughness = 0.97

	_try_load_planet_image()


func _try_load_planet_image() -> void:
	if not FileAccess.file_exists(PLANET_IMG_PATH):
		return
	var img := Image.new()
	var err := img.load(ProjectSettings.globalize_path(PLANET_IMG_PATH))
	if err == OK and not img.is_empty():
		_planet_img = img


func sample_height(wx: float, wz: float) -> float:
	var h := _noise.get_noise_2d(wx, wz) * 140.0 + _detail_noise.get_noise_2d(wx, wz) * 14.0
	if _planet_img != null:
		var u := clampf((wx - WORLD_MIN) / (WORLD_MAX - WORLD_MIN), 0.0, 1.0)
		var v := clampf((wz - WORLD_MIN) / (WORLD_MAX - WORLD_MIN), 0.0, 1.0)
		var px := clampi(int(u * float(_planet_img.get_width() - 1)), 0, _planet_img.get_width() - 1)
		var py := clampi(int(v * float(_planet_img.get_height() - 1)), 0, _planet_img.get_height() - 1)
		var c := _planet_img.get_pixel(px, py)
		h += (c.get_luminance() - 0.5) * 65.0
	return h


func sample_biome_color(wx: float, wz: float) -> Color:
	if _planet_img != null:
		var u := clampf((wx - WORLD_MIN) / (WORLD_MAX - WORLD_MIN), 0.0, 1.0)
		var v := clampf((wz - WORLD_MIN) / (WORLD_MAX - WORLD_MIN), 0.0, 1.0)
		var px := clampi(int(u * float(_planet_img.get_width() - 1)), 0, _planet_img.get_width() - 1)
		var py := clampi(int(v * float(_planet_img.get_height() - 1)), 0, _planet_img.get_height() - 1)
		return _planet_img.get_pixel(px, py)
	var h := sample_height(wx, wz)
	var t := clampf((h + 80.0) / 180.0, 0.0, 1.0)
	return Color(0.76, 0.60, 0.42).lerp(Color(0.45, 0.30, 0.22), t)


func _world_to_chunk(wx: float, wz: float) -> Vector2i:
	return Vector2i(int(floorf(wx / CHUNK_SIZE)), int(floorf(wz / CHUNK_SIZE)))


func _chunk_in_bounds(coord: Vector2i) -> bool:
	var min_x := float(coord.x) * CHUNK_SIZE
	var max_x := min_x + CHUNK_SIZE
	var min_z := float(coord.y) * CHUNK_SIZE
	var max_z := min_z + CHUNK_SIZE
	return max_x > WORLD_MIN and min_x < WORLD_MAX and max_z > WORLD_MIN and min_z < WORLD_MAX


func _build_chunk_mesh(coord: Vector2i, detailed: bool) -> MeshInstance3D:
	var segs := 8 if detailed else 2
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var base_x := float(coord.x) * CHUNK_SIZE
	var base_z := float(coord.y) * CHUNK_SIZE
	var step := CHUNK_SIZE / float(segs)

	for gz in range(segs):
		for gx in range(segs):
			var lx0 := float(gx) * step
			var lz0 := float(gz) * step
			var lx1 := lx0 + step
			var lz1 := lz0 + step

			var p00 := Vector3(lx0, sample_height(base_x + lx0, base_z + lz0), lz0)
			var p10 := Vector3(lx1, sample_height(base_x + lx1, base_z + lz0), lz0)
			var p01 := Vector3(lx0, sample_height(base_x + lx0, base_z + lz1), lz1)
			var p11 := Vector3(lx1, sample_height(base_x + lx1, base_z + lz1), lz1)

			var c00 := sample_biome_color(base_x + lx0, base_z + lz0)
			var c10 := sample_biome_color(base_x + lx1, base_z + lz0)
			var c01 := sample_biome_color(base_x + lx0, base_z + lz1)
			var c11 := sample_biome_color(base_x + lx1, base_z + lz1)

			st.set_color(c00); st.add_vertex(p00)
			st.set_color(c10); st.add_vertex(p10)
			st.set_color(c01); st.add_vertex(p01)

			st.set_color(c10); st.add_vertex(p10)
			st.set_color(c11); st.add_vertex(p11)
			st.set_color(c01); st.add_vertex(p01)

	st.generate_normals()
	var mi := MeshInstance3D.new()
	mi.name = "Chunk_%d_%d" % [coord.x, coord.y]
	mi.mesh = st.commit()
	mi.material_override = _mat_hi if detailed else _mat_lo
	return mi


func update_focus(world_focus: Vector3, origin: RefCounted) -> void:
	var center := _world_to_chunk(world_focus.x, world_focus.z)
	var wanted: Dictionary = {}
	var active := 0

	for dz in range(-LOD_RADIUS, LOD_RADIUS + 1):
		for dx in range(-LOD_RADIUS, LOD_RADIUS + 1):
			var c := Vector2i(center.x + dx, center.y + dz)
			if not _chunk_in_bounds(c):
				continue
			var detailed := maxi(absi(dx), absi(dz)) <= ACTIVE_RADIUS
			wanted[c] = detailed
			if detailed:
				active += 1

	for key in _chunks.keys():
		if not wanted.has(key):
			var old_node: Node = _chunks[key]["node"]
			old_node.queue_free()
			_chunks.erase(key)

	for c in wanted.keys():
		var need_detail: bool = wanted[c]
		var world_pos := Vector3(float(c.x) * CHUNK_SIZE, 0.0, float(c.y) * CHUNK_SIZE)
		if _chunks.has(c) and _chunks[c]["detailed"] == need_detail:
			(_chunks[c]["node"] as MeshInstance3D).position = origin.world_to_local(world_pos)
			continue
		if _chunks.has(c):
			(_chunks[c]["node"] as Node).queue_free()
		var node := _build_chunk_mesh(c, need_detail)
		node.position = origin.world_to_local(world_pos)
		add_child(node)
		_chunks[c] = {"node": node, "detailed": need_detail}

	_active_count = active


func get_active_chunk_count() -> int:
	return _active_count


func get_total_chunk_count() -> int:
	return _chunks.size()
