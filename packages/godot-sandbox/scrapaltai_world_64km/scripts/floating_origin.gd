# floating_origin.gd — Recentrage automatique anti-jitter float32 sur Scrapaltaï 64x64km
extends RefCounted
class_name FloatingOrigin

const WORLD_MIN := -32000.0
const WORLD_MAX := 32000.0
const WORLD_SPAN := 64000.0
const RECENTER_THRESHOLD := 2000.0

var origin_offset: Vector3 = Vector3.ZERO


func clamp_world(world_pos: Vector3) -> Vector3:
	return Vector3(
		clampf(world_pos.x, WORLD_MIN, WORLD_MAX),
		world_pos.y,
		clampf(world_pos.z, WORLD_MIN, WORLD_MAX)
	)


func world_to_local(world_pos: Vector3) -> Vector3:
	return world_pos - origin_offset


func local_to_world(local_pos: Vector3) -> Vector3:
	return local_pos + origin_offset


func maybe_recenter(local_focus: Vector3) -> Vector3:
	var shift := Vector3.ZERO
	if absf(local_focus.x) > RECENTER_THRESHOLD:
		shift.x = floorf(local_focus.x / RECENTER_THRESHOLD) * RECENTER_THRESHOLD
		if shift.x == 0.0:
			shift.x = signf(local_focus.x) * RECENTER_THRESHOLD
	if absf(local_focus.z) > RECENTER_THRESHOLD:
		shift.z = floorf(local_focus.z / RECENTER_THRESHOLD) * RECENTER_THRESHOLD
		if shift.z == 0.0:
			shift.z = signf(local_focus.z) * RECENTER_THRESHOLD
	if shift != Vector3.ZERO:
		origin_offset += shift
	return shift
