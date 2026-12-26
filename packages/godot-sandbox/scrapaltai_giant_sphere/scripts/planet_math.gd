# planet_math.gd — Constantes & projections sphériques Scrapaltaï Géante (Option B)
# Circonférence 128 km, Rayon 20 371,83 m, Diamètre 40 743,67 m, projection 360° immédiate.
extends RefCounted
class_name PlanetMath

const PLANET_CIRCUMFERENCE_M: float = 128000.0
const PLANET_RADIUS_M: float = PLANET_CIRCUMFERENCE_M / TAU
const PLANET_DIAMETER_M: float = PLANET_RADIUS_M * 2.0

const WORLD_MIN: float = -32000.0
const WORLD_MAX: float = 32000.0
const WORLD_SPAN: float = 64000.0


static func world_xz_to_uv(wx: float, wz: float) -> Vector2:
	var u: float = fposmod((wx - WORLD_MIN) / WORLD_SPAN, 1.0)
	var v_img: float = clampf((WORLD_MAX - wz) / WORLD_SPAN, 0.01, 0.99)
	return Vector2(u, v_img)


static func uv_to_sphere_dir(u: float, v_img: float) -> Vector3:
	var lon: float = (u - 0.5) * TAU
	var lat: float = (0.5 - v_img) * PI
	var cos_lat: float = cos(lat)
	return Vector3(cos_lat * sin(lon), sin(lat), cos_lat * cos(lon)).normalized()


static func world_xz_to_sphere_dir(wx: float, wz: float) -> Vector3:
	var uv: Vector2 = world_xz_to_uv(wx, wz)
	return uv_to_sphere_dir(uv.x, uv.y)


static func sphere_dir_to_uv(dir: Vector3) -> Vector2:
	var d: Vector3 = dir.normalized()
	var lon: float = atan2(d.x, d.z)
	var lat: float = asin(clampf(d.y, -1.0, 1.0))
	var u: float = fposmod(lon / TAU + 0.5, 1.0)
	var v_img: float = clampf(0.5 - lat / PI, 0.0, 1.0)
	return Vector2(u, v_img)


static func sphere_dir_to_world_xz(dir: Vector3) -> Vector2:
	var uv: Vector2 = sphere_dir_to_uv(dir)
	var wx: float = WORLD_MIN + uv.x * WORLD_SPAN
	var wz: float = WORLD_MAX - uv.y * WORLD_SPAN
	return Vector2(wx, wz)


static func spherify_cube_point(p: Vector3) -> Vector3:
	var x2: float = p.x * p.x
	var y2: float = p.y * p.y
	var z2: float = p.z * p.z
	var sx: float = p.x * sqrt(maxf(0.0, 1.0 - y2 * 0.5 - z2 * 0.5 + (y2 * z2) / 3.0))
	var sy: float = p.y * sqrt(maxf(0.0, 1.0 - z2 * 0.5 - x2 * 0.5 + (z2 * x2) / 3.0))
	var sz: float = p.z * sqrt(maxf(0.0, 1.0 - x2 * 0.5 - y2 * 0.5 + (x2 * y2) / 3.0))
	return Vector3(sx, sy, sz).normalized()


## Base orthonormée main droite (determinant == +1.0) dont Y pointe selon up_dir.
static func basis_from_up(up_dir: Vector3) -> Basis:
	var n: Vector3 = up_dir.normalized()
	if n.length_squared() < 1e-8:
		n = Vector3.UP
	var ref: Vector3 = Vector3.UP if absf(n.dot(Vector3.UP)) < 0.96 else Vector3.RIGHT
	var x_axis: Vector3 = ref.cross(n).normalized()
	var z_axis: Vector3 = x_axis.cross(n).normalized()
	return Basis(x_axis, n, z_axis)
