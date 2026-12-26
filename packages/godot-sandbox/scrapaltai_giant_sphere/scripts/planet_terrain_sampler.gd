# planet_terrain_sampler.gd — Relief déterministe & biomes 360° Scrapaltaï
# Utilise FastNoiseLite 3D échantillonné sur unit_dir (zéro couture, zéro pincement polaire)
# + macro-relief / albedo dérivés de scrapaltai_planet.jpg + aplatissement des 13 colonies.
extends RefCounted
class_name PlanetTerrainSampler

const PlanetMathRef := preload("res://scripts/planet_math.gd")

const PLANET_TEX_PATH := "res://assets/scrapaltai_planet.jpg"
const PLANET_JSON_PATH := "res://assets/scrapaltai_planet_map.json"

const SETTLEMENT_FLAT_INNER_M: float = 320.0
const SETTLEMENT_FLAT_OUTER_M: float = 650.0
const COS_INNER: float = cos(SETTLEMENT_FLAT_INNER_M / PlanetMathRef.PLANET_RADIUS_M)
const COS_OUTER: float = cos(SETTLEMENT_FLAT_OUTER_M / PlanetMathRef.PLANET_RADIUS_M)

var _noise_macro: FastNoiseLite
var _noise_ridge: FastNoiseLite
var _noise_detail: FastNoiseLite
var _image: Image = null
var _img_w: int = 0
var _img_h: int = 0
var _settlements: Array[Dictionary] = []
var _settlement_pads: Array[Dictionary] = []


func _init() -> void:
	_setup_noise()
	_load_image()
	_load_settlements()


func _setup_noise() -> void:
	_noise_macro = FastNoiseLite.new()
	_noise_macro.seed = 2468787
	_noise_macro.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	_noise_macro.fractal_type = FastNoiseLite.FRACTAL_FBM
	_noise_macro.fractal_octaves = 4
	_noise_macro.frequency = 1.0

	_noise_ridge = FastNoiseLite.new()
	_noise_ridge.seed = 8787246
	_noise_ridge.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	_noise_ridge.fractal_type = FastNoiseLite.FRACTAL_RIDGED
	_noise_ridge.fractal_octaves = 3
	_noise_ridge.frequency = 1.0

	_noise_detail = FastNoiseLite.new()
	_noise_detail.seed = 4074367
	_noise_detail.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	_noise_detail.fractal_type = FastNoiseLite.FRACTAL_FBM
	_noise_detail.fractal_octaves = 2
	_noise_detail.frequency = 1.0


func _load_image() -> void:
	var abs_path := ProjectSettings.globalize_path(PLANET_TEX_PATH)
	if FileAccess.file_exists(abs_path):
		var img := Image.load_from_file(abs_path)
		if img != null and not img.is_empty():
			if img.is_compressed():
				img.decompress()
			_image = img
			_img_w = img.get_width()
			_img_h = img.get_height()
			return
	if ResourceLoader.exists(PLANET_TEX_PATH):
		var res := ResourceLoader.load(PLANET_TEX_PATH)
		if res is Texture2D:
			var img := (res as Texture2D).get_image()
			if img != null and not img.is_empty():
				if img.is_compressed():
					img.decompress()
				_image = img
				_img_w = img.get_width()
				_img_h = img.get_height()


func _load_settlements() -> void:
	_settlements.clear()
	_settlement_pads.clear()
	var abs_path := ProjectSettings.globalize_path(PLANET_JSON_PATH)
	var raw := ""
	if FileAccess.file_exists(abs_path):
		raw = FileAccess.get_file_as_string(abs_path)
	elif FileAccess.file_exists(PLANET_JSON_PATH):
		raw = FileAccess.get_file_as_string(PLANET_JSON_PATH)
	if raw == "":
		return
	var parsed: Variant = JSON.parse_string(raw)
	if not (parsed is Dictionary):
		return
	var items: Variant = (parsed as Dictionary).get("settlements", [])
	if not (items is Array):
		return
	for item in items:
		if not (item is Dictionary):
			continue
		var s: Dictionary = (item as Dictionary).duplicate()
		var wx: float = float(s.get("x", 0.0))
		var wz: float = float(s.get("z", 0.0))
		var dir: Vector3 = PlanetMathRef.world_xz_to_sphere_dir(wx, wz)
		var base_h: float = _sample_raw_height(dir)
		var pad_h: float = clampf(base_h * 0.65, 18.0, 95.0)
		s["unit_dir"] = dir
		s["pad_height_m"] = pad_h
		_settlements.append(s)
		_settlement_pads.append({
			"dir": dir,
			"height_m": pad_h,
			"id": str(s.get("id", "")),
		})


func get_settlements() -> Array[Dictionary]:
	return _settlements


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
	var c0: Color = c00.lerp(c10, tx)
	var c1: Color = c01.lerp(c11, tx)
	return c0.lerp(c1, ty)


func _sample_raw_height(unit_dir: Vector3) -> float:
	var d: Vector3 = unit_dir.normalized()
	var img_col: Color = _sample_image_color(d)
	var lum: float = img_col.r * 0.299 + img_col.g * 0.587 + img_col.b * 0.114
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
		if cos_a > COS_OUTER:
			var pad_h: float = float(pad["height_m"])
			if cos_a >= COS_INNER:
				return pad_h
			var t: float = clampf((cos_a - COS_OUTER) / maxf(1e-8, COS_INNER - COS_OUTER), 0.0, 1.0)
			var smooth_t: float = t * t * (3.0 - 2.0 * t)
			h = lerpf(h, pad_h, smooth_t)
	return h


func sample_radius(unit_dir: Vector3) -> float:
	return PlanetMathRef.PLANET_RADIUS_M + sample_height(unit_dir)


func sample_color(unit_dir: Vector3, height_m: float, slope: float) -> Color:
	var base: Color = _sample_image_color(unit_dir)
	var micro: float = _noise_detail.get_noise_3d(unit_dir.x * 140.0, unit_dir.y * 140.0, unit_dir.z * 140.0)
	var tint: float = 1.0 + micro * 0.08
	var col := Color(
		clampf(base.r * tint, 0.0, 1.0),
		clampf(base.g * tint, 0.0, 1.0),
		clampf(base.b * tint, 0.0, 1.0),
		1.0
	)
	# Pente rocheuse plus sombre / désaturée
	var rock_mix: float = clampf((slope - 0.18) * 2.2, 0.0, 0.72)
	if rock_mix > 0.0:
		var rock := Color(0.36, 0.28, 0.22)
		col = col.lerp(rock, rock_mix)
	# Hauteurs / crêtes légèrement éclaircies (poussière claire / sel)
	if height_m > 160.0:
		var peak_mix: float = clampf((height_m - 160.0) / 220.0, 0.0, 0.45)
		col = col.lerp(Color(0.84, 0.72, 0.56), peak_mix)
	elif height_m < -8.0:
		var basin_mix: float = clampf((-8.0 - height_m) / 36.0, 0.0, 0.35)
		col = col.lerp(Color(0.32, 0.24, 0.19), basin_mix)
	return col
