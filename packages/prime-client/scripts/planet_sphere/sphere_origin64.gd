# sphere_origin64.gd — Floating Origin 64-bit multi-rayons pour sphères géantes LBG
extends RefCounted
class_name SphereOrigin64

const PlanetMathRef := preload("res://scripts/planet_sphere/planet_math.gd")

const RECENTER_THRESHOLD_M: float = 500.0

var origin_x: float = 0.0
var origin_y: float = 0.0
var origin_z: float = 0.0
var default_radius_m: float = PlanetMathRef.PLANET_RADIUS_M


func set_default_radius(radius_m: float) -> void:
	default_radius_m = radius_m


func set_origin_f64(ox: float, oy: float, oz: float) -> void:
	origin_x = ox
	origin_y = oy
	origin_z = oz


func set_origin_from_dir(unit_dir: Vector3, radius_m: float) -> void:
	var d: Vector3 = unit_dir.normalized()
	origin_x = float(d.x) * radius_m
	origin_y = float(d.y) * radius_m
	origin_z = float(d.z) * radius_m


func planet_to_local(px: float, py: float, pz: float) -> Vector3:
	return Vector3(px - origin_x, py - origin_y, pz - origin_z)


func dir_radius_to_local(unit_dir: Vector3, radius_m: float) -> Vector3:
	var d: Vector3 = unit_dir.normalized()
	var px: float = float(d.x) * radius_m
	var py: float = float(d.y) * radius_m
	var pz: float = float(d.z) * radius_m
	return planet_to_local(px, py, pz)


func local_to_planet_f64(local_pos: Vector3) -> PackedFloat64Array:
	var out := PackedFloat64Array()
	out.resize(3)
	out[0] = origin_x + float(local_pos.x)
	out[1] = origin_y + float(local_pos.y)
	out[2] = origin_z + float(local_pos.z)
	return out


func up_at_local(local_pos: Vector3) -> Vector3:
	var px: float = origin_x + float(local_pos.x)
	var py: float = origin_y + float(local_pos.y)
	var pz: float = origin_z + float(local_pos.z)
	var dist: float = sqrt(px * px + py * py + pz * pz)
	if dist < 1e-6:
		return Vector3.UP
	return Vector3(px / dist, py / dist, pz / dist)


func altitude_at_local(local_pos: Vector3, base_radius: float = -1.0) -> float:
	var r_ref: float = default_radius_m if base_radius <= 0.0 else base_radius
	var px: float = origin_x + float(local_pos.x)
	var py: float = origin_y + float(local_pos.y)
	var pz: float = origin_z + float(local_pos.z)
	var dist: float = sqrt(px * px + py * py + pz * pz)
	return dist - r_ref


func planet_center_local() -> Vector3:
	return Vector3(-origin_x, -origin_y, -origin_z)


func maybe_recenter(local_focus: Vector3, threshold: float = RECENTER_THRESHOLD_M) -> Vector3:
	if local_focus.length() > threshold:
		origin_x += float(local_focus.x)
		origin_y += float(local_focus.y)
		origin_z += float(local_focus.z)
		return local_focus
	return Vector3.ZERO
