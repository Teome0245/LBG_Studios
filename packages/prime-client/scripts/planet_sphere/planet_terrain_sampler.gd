# planet_terrain_sampler.gd — Relief & biomes déterministes 360° multi-planètes LBG
extends RefCounted
class_name PlanetTerrainSampler

const PlanetMathRef := preload("res://scripts/planet_sphere/planet_math.gd")
const PlanetCatalogRef := preload("res://scripts/planet_sphere/planet_catalog.gd")

const SETTLEMENT_FLAT_INNER_M: float = 420.0
const SETTLEMENT_FLAT_OUTER_M: float = 800.0
const HUB_FLAT_INNER_M: float = 850.0
const HUB_FLAT_OUTER_M: float = 1350.0

var planet_id: String = "scrapaltai"
var planet_radius_m: float = PlanetMathRef.PLANET_RADIUS_M
var biome: String = "desert_scrap"
var has_ocean: bool = false

var _cos_inner: float = cos(SETTLEMENT_FLAT_INNER_M / PlanetMathRef.PLANET_RADIUS_M)
var _cos_outer: float = cos(SETTLEMENT_FLAT_OUTER_M / PlanetMathRef.PLANET_RADIUS_M)
var _noise_macro: FastNoiseLite
var _noise_ridge: FastNoiseLite
var _noise_detail: FastNoiseLite
var _image: Image = null
var _img_w: int = 0
var _img_h: int = 0
var _settlements: Array[Dictionary] = []
var _settlement_pads: Array[Dictionary] = []


func _init(initial_planet: Dictionary = {}) -> void:
	if initial_planet.is_empty():
		configure_planet(PlanetCatalogRef.get_planet("scrapaltai"))
	else:
		configure_planet(initial_planet)


func configure_planet(planet_def: Dictionary) -> void:
	planet_id = str(planet_def.get("id", "scrapaltai"))
	planet_radius_m = float(planet_def.get("radius_m", PlanetMathRef.PLANET_RADIUS_M))
	biome = str(planet_def.get("biome", "desert_scrap"))
	has_ocean = bool(planet_def.get("has_ocean", false))
	_cos_inner = cos(SETTLEMENT_FLAT_INNER_M / planet_radius_m)
	_cos_outer = cos(SETTLEMENT_FLAT_OUTER_M / planet_radius_m)

	var seed_val: int = int(planet_def.get("seed", 2468787))
	_setup_noise(seed_val)

	_image = null
	_img_w = 0
	_img_h = 0
	var tex_path: String = str(planet_def.get("texture_path", ""))
	if tex_path != "":
		_load_image(tex_path)

	_settlements.clear()
	_settlement_pads.clear()
	var map_json_path: String = str(planet_def.get("map_json_path", ""))
	if map_json_path != "":
		_load_settlements_from_json(map_json_path)
	else:
		_load_settlements_from_list(planet_def.get("sites", []))


func _setup_noise(seed_val: int) -> void:
	_noise_macro = FastNoiseLite.new()
	_noise_macro.seed = seed_val
	_noise_macro.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	_noise_macro.fractal_type = FastNoiseLite.FRACTAL_FBM
	_noise_macro.fractal_octaves = 4
	_noise_macro.frequency = 1.0

	_noise_ridge = FastNoiseLite.new()
	_noise_ridge.seed = seed_val + 6318459
	_noise_ridge.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	_noise_ridge.fractal_type = FastNoiseLite.FRACTAL_RIDGED
	_noise_ridge.fractal_octaves = 3
	_noise_ridge.frequency = 1.0

	_noise_detail = FastNoiseLite.new()
	_noise_detail.seed = seed_val + 1605580
	_noise_detail.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	_noise_detail.fractal_type = FastNoiseLite.FRACTAL_FBM
	_noise_detail.fractal_octaves = 2
	_noise_detail.frequency = 1.0


func _load_image(res_path: String) -> void:
	var abs_path := ProjectSettings.globalize_path(res_path)
	if FileAccess.file_exists(abs_path):
		var img := Image.load_from_file(abs_path)
		if img != null and not img.is_empty():
			if img.is_compressed():
				img.decompress()
			_image = img
			_img_w = img.get_width()
			_img_h = img.get_height()
			return
	if ResourceLoader.exists(res_path):
		var res := ResourceLoader.load(res_path)
		if res is Texture2D:
			var img := (res as Texture2D).get_image()
			if img != null and not img.is_empty():
				if img.is_compressed():
					img.decompress()
				_image = img
				_img_w = img.get_width()
				_img_h = img.get_height()


func _load_settlements_from_json(res_path: String) -> void:
	var abs_path := ProjectSettings.globalize_path(res_path)
	var raw := ""
	if FileAccess.file_exists(abs_path):
		raw = FileAccess.get_file_as_string(abs_path)
	elif FileAccess.file_exists(res_path):
		raw = FileAccess.get_file_as_string(res_path)
	if raw == "":
		return
	var parsed: Variant = JSON.parse_string(raw)
	if not (parsed is Dictionary):
		return
	var items: Variant = (parsed as Dictionary).get("settlements", [])
	if items is Array:
		_load_settlements_from_list(items)


func _load_settlements_from_list(items: Array) -> void:
	for item in items:
		if not (item is Dictionary):
			continue
		var s: Dictionary = (item as Dictionary).duplicate()
		var sid: String = str(s.get("id", ""))
		var role: String = str(s.get("role", ""))
		var wx: float = float(s.get("x", 0.0))
		var wz: float = float(s.get("z", 0.0))
		var dir: Vector3 = PlanetMathRef.world_xz_to_sphere_dir(wx, wz)
		var base_h: float = _sample_raw_height(dir)
		var min_pad: float = 18.0
		var pad_h: float = clampf(base_h * 0.65, min_pad, 110.0)
		var is_major: bool = (sid == "city:lost_heaven" or role == "hub_joueur" or role == "capital")
		var inner_m: float = HUB_FLAT_INNER_M if is_major else SETTLEMENT_FLAT_INNER_M
		var outer_m: float = HUB_FLAT_OUTER_M if is_major else SETTLEMENT_FLAT_OUTER_M
		s["unit_dir"] = dir
		s["pad_height_m"] = pad_h
		_settlements.append(s)
		_settlement_pads.append({
			"dir": dir,
			"height_m": pad_h,
			"id": sid,
			"cos_inner": cos(inner_m / planet_radius_m),
			"cos_outer": cos(outer_m / planet_radius_m),
		})


func get_settlements() -> Array[Dictionary]:
	return _settlements


func get_planet_radius() -> float:
	return planet_radius_m


func _sample_image_color(unit_dir: Vector3) -> Color:
	if _image == null or _img_w <= 0 or _img_h <= 0:
		return Color(0.76, 0.56, 0.36)
	var uv: Vector2 = PlanetMathRef.sphere_dir_to_uv(unit_dir)
	var fx: float = fposmod(uv.x, 1.0) * float(_img_w - 1)
	var fy: float = clampf(uv.y, 0.0, 1.0) * float(_img_h - 1)
	var x0: int = int(floorf(fx))
	var y0: int = int(floorf(fy))
	var x1: int = (x0 + 1) % _img_w
	var y1: int = mini(y0 + 1, _img_h - 1)
	var tx: float = fx - float(x0)
	var ty: float = fy - float(y0)
	var c00: Color = _image.get_pixel(x0, y0)
	var c10: Color = _image.get_pixel(x1, y0)
	var c01: Color = _image.get_pixel(x0, y1)
	var c11: Color = _image.get_pixel(x1, y1)
	return c00.lerp(c10, tx).lerp(c01.lerp(c11, tx), ty)


func _is_ui_marker_pixel(c: Color) -> bool:
	var lum: float = c.r * 0.299 + c.g * 0.587 + c.b * 0.114
	if lum < 0.16:
		return true
	if c.g > c.r * 0.88 or c.b > c.r * 0.78:
		return true
	if c.r - c.g > 0.45:
		return true
	return false


func _sample_raw_height(unit_dir: Vector3) -> float:
	var d: Vector3 = unit_dir.normalized()
	match biome:
		"emerald_ocean":
			var cont: float = _noise_macro.get_noise_3d(d.x * 3.8, d.y * 3.8, d.z * 3.8)
			var ridge_e: float = pow(clampf(_noise_ridge.get_noise_3d(d.x * 12.0, d.y * 12.0, d.z * 12.0) * 0.5 + 0.5, 0.0, 1.0), 2.0)
			var detail_e: float = _noise_detail.get_noise_3d(d.x * 75.0, d.y * 75.0, d.z * 75.0) * 14.0
			var h_e: float = (cont + 0.14) * 240.0 + ridge_e * 150.0 + detail_e
			return clampf(maxf(0.0, h_e), 0.0, 360.0)
		"titan_canopy":
			var macro_k: float = _noise_macro.get_noise_3d(d.x * 5.2, d.y * 5.2, d.z * 5.2) * 170.0
			var ridge_k: float = pow(clampf(_noise_ridge.get_noise_3d(d.x * 14.0, d.y * 14.0, d.z * 14.0) * 0.5 + 0.5, 0.0, 1.0), 1.8) * 240.0
			var detail_k: float = _noise_detail.get_noise_3d(d.x * 85.0, d.y * 85.0, d.z * 85.0) * 24.0
			return clampf(macro_k + ridge_k - 50.0 + detail_k, -50.0, 420.0)
		"crimson_badlands":
			var macro_m: float = _noise_macro.get_noise_3d(d.x * 6.0, d.y * 6.0, d.z * 6.0) * 145.0
			var ridge_m: float = pow(clampf(_noise_ridge.get_noise_3d(d.x * 18.0, d.y * 18.0, d.z * 18.0) * 0.5 + 0.5, 0.0, 1.0), 2.5) * 320.0
			var detail_m: float = _noise_detail.get_noise_3d(d.x * 110.0, d.y * 110.0, d.z * 110.0) * 18.0
			return clampf(macro_m + ridge_m - 80.0 + detail_m, -80.0, 440.0)
		"temperate_naval":
			var cont_t: float = _noise_macro.get_noise_3d(d.x * 4.2, d.y * 4.2, d.z * 4.2)
			var ridge_t: float = pow(clampf(_noise_ridge.get_noise_3d(d.x * 14.0, d.y * 14.0, d.z * 14.0) * 0.5 + 0.5, 0.0, 1.0), 2.1)
			var detail_t: float = _noise_detail.get_noise_3d(d.x * 82.0, d.y * 82.0, d.z * 82.0) * 15.0
			var h_t: float = (cont_t + 0.08) * 230.0 + ridge_t * 170.0 + detail_t
			return clampf(maxf(0.0, h_t), 0.0, 380.0)
		_:
			# desert_scrap (Scrapaltaï canon — ignore les pixels d'icônes/texte UI)
			var img_col: Color = _sample_image_color(d)
			var lum: float = 0.45 if _is_ui_marker_pixel(img_col) else (img_col.r * 0.299 + img_col.g * 0.587 + img_col.b * 0.114)
			var macro_img: float = (lum - 0.42) * 180.0
			var macro_n: float = _noise_macro.get_noise_3d(d.x * 6.5, d.y * 6.5, d.z * 6.5) * 120.0
			var ridge_n: float = _noise_ridge.get_noise_3d(d.x * 16.0, d.y * 16.0, d.z * 16.0)
			var mountain: float = pow(clampf(ridge_n * 0.5 + 0.5, 0.0, 1.0), 2.2) * 190.0 - 40.0
			var detail_n: float = _noise_detail.get_noise_3d(d.x * 95.0, d.y * 95.0, d.z * 95.0) * 16.0
			return clampf(macro_img * 0.45 + macro_n + mountain * 0.55 + detail_n, -40.0, 380.0)


func sample_height(unit_dir: Vector3) -> float:
	var d: Vector3 = unit_dir.normalized()
	var h: float = _sample_raw_height(d)
	for pad in _settlement_pads:
		var p_dir: Vector3 = pad["dir"]
		var cos_a: float = d.dot(p_dir)
		var p_cos_outer: float = float(pad.get("cos_outer", _cos_outer))
		var p_cos_inner: float = float(pad.get("cos_inner", _cos_inner))
		if cos_a > p_cos_outer:
			var pad_h: float = float(pad["height_m"])
			if cos_a >= p_cos_inner:
				return pad_h
			var t: float = clampf((cos_a - p_cos_outer) / maxf(1e-8, p_cos_inner - p_cos_outer), 0.0, 1.0)
			var smooth_t: float = t * t * (3.0 - 2.0 * t)
			h = lerpf(h, pad_h, smooth_t)
	return h


func sample_radius(unit_dir: Vector3) -> float:
	return planet_radius_m + sample_height(unit_dir)


func sample_color(unit_dir: Vector3, height_m: float, slope: float) -> Color:
	var micro: float = _noise_detail.get_noise_3d(unit_dir.x * 140.0, unit_dir.y * 140.0, unit_dir.z * 140.0)
	var tint: float = 1.0 + micro * 0.09
	match biome:
		"emerald_ocean":
			if height_m <= 0.5:
				return Color(0.10, 0.44, 0.62)
			var col_e: Color = Color(0.22, 0.56, 0.30).lerp(Color(0.38, 0.68, 0.36), clampf(height_m / 120.0, 0.0, 1.0))
			if height_m < 8.0:
				col_e = Color(0.84, 0.80, 0.64).lerp(col_e, height_m / 8.0)
			if slope > 0.22:
				col_e = col_e.lerp(Color(0.82, 0.81, 0.76), clampf((slope - 0.22) * 2.6, 0.0, 0.82))
			if height_m > 210.0:
				col_e = col_e.lerp(Color(0.90, 0.90, 0.88), clampf((height_m - 210.0) / 140.0, 0.0, 0.65))
			return Color(clampf(col_e.r * tint, 0.0, 1.0), clampf(col_e.g * tint, 0.0, 1.0), clampf(col_e.b * tint, 0.0, 1.0))
		"titan_canopy":
			var deep := Color(0.08, 0.16, 0.11)
			var moss := Color(0.18, 0.38, 0.20)
			var canopy := Color(0.24, 0.50, 0.26)
			var col_k: Color = deep.lerp(moss, clampf((height_m + 50.0) / 180.0, 0.0, 1.0))
			col_k = col_k.lerp(canopy, clampf((height_m - 120.0) / 240.0, 0.0, 1.0))
			if slope > 0.24:
				col_k = col_k.lerp(Color(0.28, 0.22, 0.16), clampf((slope - 0.24) * 2.4, 0.0, 0.72))
			return Color(clampf(col_k.r * tint, 0.0, 1.0), clampf(col_k.g * tint, 0.0, 1.0), clampf(col_k.b * tint, 0.0, 1.0))
		"crimson_badlands":
			var obsidian := Color(0.16, 0.11, 0.12)
			var ash := Color(0.36, 0.16, 0.14)
			var rust := Color(0.58, 0.20, 0.14)
			var col_m: Color = obsidian.lerp(ash, clampf((height_m + 80.0) / 200.0, 0.0, 1.0))
			col_m = col_m.lerp(rust, clampf((height_m - 120.0) / 280.0, 0.0, 1.0))
			if height_m < -28.0:
				var glow_t: float = clampf((-28.0 - height_m) / 50.0, 0.0, 0.75)
				col_m = col_m.lerp(Color(0.88, 0.24, 0.10), glow_t)
			return Color(clampf(col_m.r * tint, 0.0, 1.0), clampf(col_m.g * tint, 0.0, 1.0), clampf(col_m.b * tint, 0.0, 1.0))
		"temperate_naval":
			if height_m <= 0.5:
				return Color(0.12, 0.30, 0.48)
			var col_t: Color = Color(0.26, 0.46, 0.28).lerp(Color(0.42, 0.48, 0.40), clampf(height_m / 180.0, 0.0, 1.0))
			if height_m < 6.0:
				col_t = Color(0.68, 0.64, 0.54).lerp(col_t, height_m / 6.0)
			if slope > 0.24:
				col_t = col_t.lerp(Color(0.42, 0.44, 0.48), clampf((slope - 0.24) * 2.5, 0.0, 0.80))
			if height_m > 220.0:
				col_t = col_t.lerp(Color(0.90, 0.93, 0.96), clampf((height_m - 220.0) / 140.0, 0.0, 0.82))
			return Color(clampf(col_t.r * tint, 0.0, 1.0), clampf(col_t.g * tint, 0.0, 1.0), clampf(col_t.b * tint, 0.0, 1.0))
		_:
			# Palette désertique canon Scrapaltaï (filtre les icônes vertes/bleues/rouges/texte de la carte)
			var raw: Color = _sample_image_color(unit_dir)
			var desert_base := Color(0.70, 0.50, 0.32)
			var base: Color = desert_base if _is_ui_marker_pixel(raw) else raw.lerp(desert_base, 0.55)
			var dune_light := Color(0.74, 0.54, 0.34)
			var plateau_low := Color(0.56, 0.38, 0.24)
			var h_t: float = clampf((height_m + 30.0) / 220.0, 0.0, 1.0)
			var height_col: Color = plateau_low.lerp(dune_light, h_t)
			var col: Color = base.lerp(height_col, 0.55)
			col = Color(
				clampf(col.r * tint, 0.0, 1.0),
				clampf(col.g * tint, 0.0, 1.0),
				clampf(col.b * tint, 0.0, 1.0),
				1.0
			)
			var rock_mix: float = clampf((slope - 0.18) * 2.2, 0.0, 0.72)
			if rock_mix > 0.0:
				col = col.lerp(Color(0.38, 0.28, 0.22), rock_mix)
			if height_m > 160.0:
				col = col.lerp(Color(0.80, 0.64, 0.46), clampf((height_m - 160.0) / 220.0, 0.0, 0.40))
			elif height_m < -8.0:
				col = col.lerp(Color(0.46, 0.31, 0.21), clampf((-8.0 - height_m) / 36.0, 0.0, 0.35))
			return col
