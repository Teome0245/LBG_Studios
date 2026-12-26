# spherical_player.gd — Avatar explorateur sphérique multi-planètes (marche + vol orbital continu)
extends CharacterBody3D
class_name SphericalPlayer

const PlanetMathRef := preload("res://scripts/planet_sphere/planet_math.gd")
const SphereOrigin64Ref := preload("res://scripts/planet_sphere/sphere_origin64.gd")
const TerrainSamplerRef := preload("res://scripts/planet_sphere/planet_terrain_sampler.gd")

signal mode_changed(mode_name: String)

enum Mode {
	WALK,
	FLIGHT,
}

const WALK_SPEED: float = 9.0
const SPRINT_SPEED: float = 28.0
const SPEEDER_SPEED: float = 180.0
const JUMP_SPEED: float = 8.5
const EYE_HEIGHT_M: float = 1.65

var input_active: bool = false

var _origin: SphereOrigin64Ref = null
var _sampler: TerrainSamplerRef = null
var _planet_radius_m: float = PlanetMathRef.PLANET_RADIUS_M
var _gravity_accel: float = 18.0
var _mode: Mode = Mode.WALK

var _avatar_root: Node3D
var _cam_pivot: Node3D
var _camera: Camera3D

var _cam_yaw: float = 0.0
var _cam_pitch: float = -0.22
var _zoom_dist: float = 7.5
var _dragging: bool = false


func _ready() -> void:
	_ensure_nodes()


func _ensure_nodes() -> void:
	if _cam_pivot == null:
		_build_collider()
		_build_avatar()
		_build_camera()


func setup(origin: SphereOrigin64Ref, sampler: TerrainSamplerRef) -> void:
	_origin = origin
	_sampler = sampler
	if sampler != null:
		_planet_radius_m = sampler.get_planet_radius()
	_ensure_nodes()


func configure_planet(radius_m: float, gravity_m_s2: float) -> void:
	_planet_radius_m = radius_m
	_gravity_accel = gravity_m_s2


func _build_collider() -> void:
	var cs := CollisionShape3D.new()
	var cap := CapsuleShape3D.new()
	cap.radius = 0.42
	cap.height = 1.8
	cs.shape = cap
	cs.position = Vector3(0.0, 0.9, 0.0)
	add_child(cs)


func _build_avatar() -> void:
	_avatar_root = Node3D.new()
	_avatar_root.name = "ExplorerAvatar"
	add_child(_avatar_root)

	var suit_mat := StandardMaterial3D.new()
	suit_mat.albedo_color = Color(0.82, 0.86, 0.90)
	suit_mat.roughness = 0.55

	var body := MeshInstance3D.new()
	var cap_mesh := CapsuleMesh.new()
	cap_mesh.radius = 0.34
	cap_mesh.height = 1.72
	body.mesh = cap_mesh
	body.material_override = suit_mat
	body.position = Vector3(0.0, 0.88, 0.0)
	_avatar_root.add_child(body)

	var visor_mat := StandardMaterial3D.new()
	visor_mat.albedo_color = Color(0.15, 0.90, 1.0)
	visor_mat.emission_enabled = true
	visor_mat.emission = Color(0.10, 0.85, 1.0)
	visor_mat.emission_energy_multiplier = 1.4

	var visor := MeshInstance3D.new()
	var box_v := BoxMesh.new()
	box_v.size = Vector3(0.42, 0.16, 0.24)
	visor.mesh = box_v
	visor.material_override = visor_mat
	visor.position = Vector3(0.0, 1.48, -0.26)
	_avatar_root.add_child(visor)

	var pack_mat := StandardMaterial3D.new()
	pack_mat.albedo_color = Color(0.28, 0.32, 0.38)
	pack_mat.roughness = 0.65

	var pack := MeshInstance3D.new()
	var box_p := BoxMesh.new()
	box_p.size = Vector3(0.44, 0.56, 0.22)
	pack.mesh = box_p
	pack.material_override = pack_mat
	pack.position = Vector3(0.0, 1.08, 0.30)
	_avatar_root.add_child(pack)


func _build_camera() -> void:
	_cam_pivot = Node3D.new()
	_cam_pivot.name = "CameraPivot"
	_cam_pivot.position = Vector3(0.0, EYE_HEIGHT_M, 0.0)
	add_child(_cam_pivot)

	_camera = Camera3D.new()
	_camera.name = "PlayerCamera"
	_camera.near = 0.25
	_camera.far = 90000.0
	_camera.current = true
	_cam_pivot.add_child(_camera)
	_apply_camera_rig()


func _apply_camera_rig() -> void:
	if _cam_pivot == null or _camera == null:
		return
	_cam_pivot.rotation = Vector3(_cam_pitch, _cam_yaw, 0.0)
	_camera.position = Vector3(0.0, 0.0, _zoom_dist)


func get_mode() -> Mode:
	return _mode


func get_mode_name() -> String:
	return "Marche" if _mode == Mode.WALK else "Vol orbital"


func toggle_mode() -> void:
	if _mode == Mode.WALK:
		_mode = Mode.FLIGHT
		_zoom_dist = maxf(_zoom_dist, 12.0)
	else:
		_mode = Mode.WALK
		_zoom_dist = clampf(_zoom_dist, 4.0, 28.0)
	velocity = Vector3.ZERO
	_apply_camera_rig()
	mode_changed.emit(get_mode_name())


func set_mode(new_mode: Mode) -> void:
	if _mode == new_mode:
		return
	_mode = new_mode
	velocity = Vector3.ZERO
	_apply_camera_rig()
	mode_changed.emit(get_mode_name())


func get_altitude_above_surface() -> float:
	if _origin == null or _sampler == null:
		return 0.0
	var up_dir: Vector3 = _origin.up_at_local(position)
	var ground_h: float = _sampler.sample_height(up_dir)
	return _origin.altitude_at_local(position, _planet_radius_m) - ground_h


func get_world_xz() -> Vector2:
	if _origin == null:
		return Vector2.ZERO
	var up_dir: Vector3 = _origin.up_at_local(position)
	return PlanetMathRef.sphere_dir_to_world_xz(up_dir)


func get_camera() -> Camera3D:
	_ensure_nodes()
	return _camera


func teleport_to_dir(unit_dir: Vector3, altitude_above_surface: float) -> void:
	if _origin == null or _sampler == null:
		return
	var d: Vector3 = unit_dir.normalized()
	var ground_h: float = _sampler.sample_height(d)
	var target_r: float = _planet_radius_m + ground_h + altitude_above_surface
	_origin.set_origin_from_dir(d, target_r)
	position = Vector3.ZERO
	transform.basis = PlanetMathRef.basis_from_up(d)
	velocity = Vector3.ZERO
	if altitude_above_surface > 25.0:
		set_mode(Mode.FLIGHT)
		_zoom_dist = clampf(altitude_above_surface * 0.08, 12.0, 120.0)
	else:
		set_mode(Mode.WALK)
		_zoom_dist = 7.5
	_cam_pitch = -0.10 if altitude_above_surface < 1000.0 else -0.65
	_apply_camera_rig()


func _unhandled_input(event: InputEvent) -> void:
	if not input_active:
		return
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT or mb.button_index == MOUSE_BUTTON_RIGHT:
			_dragging = mb.pressed
		elif mb.button_index == MOUSE_BUTTON_WHEEL_UP and mb.pressed:
			var step: float = maxf(1.2, _zoom_dist * 0.14)
			_zoom_dist = maxf(3.0, _zoom_dist - step)
			_apply_camera_rig()
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and mb.pressed:
			var max_z: float = 4000.0 if _mode == Mode.FLIGHT else 300.0
			var step: float = maxf(1.2, _zoom_dist * 0.16)
			_zoom_dist = minf(max_z, _zoom_dist + step)
			_apply_camera_rig()
	elif event is InputEventMouseMotion and _dragging:
		var mm := event as InputEventMouseMotion
		_cam_yaw -= mm.relative.x * 0.0055
		_cam_pitch = clampf(_cam_pitch - mm.relative.y * 0.0055, -1.45, 1.35)
		_apply_camera_rig()
	elif event is InputEventKey and event.pressed and not event.echo:
		var ke := event as InputEventKey
		if ke.keycode == KEY_F:
			toggle_mode()


func _read_move_input() -> Vector2:
	var fwd: float = 0.0
	var strafe: float = 0.0
	if Input.is_physical_key_pressed(KEY_W) or Input.is_key_pressed(KEY_Z) or Input.is_key_pressed(KEY_UP):
		fwd += 1.0
	if Input.is_physical_key_pressed(KEY_S) or Input.is_key_pressed(KEY_DOWN):
		fwd -= 1.0
	if Input.is_physical_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT):
		strafe += 1.0
	if Input.is_physical_key_pressed(KEY_A) or Input.is_key_pressed(KEY_Q) or Input.is_key_pressed(KEY_LEFT):
		strafe -= 1.0
	var v := Vector2(strafe, fwd)
	if v.length() > 1.0:
		v = v.normalized()
	return v


func _align_basis_to_up(up_dir: Vector3, delta: float) -> void:
	var cur_up: Vector3 = transform.basis.y.normalized()
	var dot_val: float = clampf(cur_up.dot(up_dir), -1.0, 1.0)
	if dot_val > 0.99999:
		return
	if dot_val < -0.999:
		transform.basis = PlanetMathRef.basis_from_up(up_dir)
		return
	var align_q := Quaternion(cur_up, up_dir)
	var target_b: Basis = Basis(align_q) * transform.basis
	var t: float = clampf(delta * 14.0, 0.0, 1.0)
	transform.basis = transform.basis.orthonormalized().slerp(target_b.orthonormalized(), t)


func _physics_process(delta: float) -> void:
	if not input_active or _origin == null or _sampler == null:
		return

	var up_dir: Vector3 = _origin.up_at_local(position)
	up_direction = up_dir
	_align_basis_to_up(up_dir, delta)

	var move_in: Vector2 = _read_move_input()
	var basis_cam: Basis = _cam_pivot.global_transform.basis
	var right_vec: Vector3 = (basis_cam.x - up_dir * basis_cam.x.dot(up_dir))
	if right_vec.length_squared() > 1e-6:
		right_vec = right_vec.normalized()
	else:
		right_vec = transform.basis.x
	var fwd_vec: Vector3 = up_dir.cross(right_vec).normalized()
	var move_dir: Vector3 = fwd_vec * move_in.y + right_vec * move_in.x

	var alt_surf: float = get_altitude_above_surface()
	if _camera != null:
		if alt_surf < 50.0:
			_camera.near = 0.25
			_camera.far = 70000.0
		else:
			_camera.near = clampf(alt_surf * 0.015, 0.25, 250.0)
			_camera.far = maxf(75000.0, alt_surf + 75000.0)

	if _mode == Mode.WALK:
		var speed: float = WALK_SPEED
		if Input.is_key_pressed(KEY_CTRL):
			speed = SPEEDER_SPEED
		elif Input.is_key_pressed(KEY_SHIFT):
			speed = SPRINT_SPEED
		var horiz_vel: Vector3 = move_dir * speed
		var vert_speed: float = velocity.dot(up_dir)
		vert_speed -= _gravity_accel * delta
		if is_on_floor() and Input.is_key_pressed(KEY_SPACE):
			vert_speed = JUMP_SPEED
		velocity = horiz_vel + up_dir * vert_speed
		move_and_slide()

		var post_up: Vector3 = _origin.up_at_local(position)
		var ground_r: float = _planet_radius_m + _sampler.sample_height(post_up)
		var cur_r: float = _planet_radius_m + _origin.altitude_at_local(position, _planet_radius_m)
		if cur_r < ground_r + 0.05:
			position = _origin.dir_radius_to_local(post_up, ground_r + 0.05)
			var vn: float = velocity.dot(post_up)
			if vn < 0.0:
				velocity -= post_up * vn
	else:
		var flight_speed: float = clampf(maxf(alt_surf, 20.0) * 0.85, 25.0, 12000.0)
		if Input.is_key_pressed(KEY_SHIFT):
			flight_speed *= 2.5
		elif Input.is_key_pressed(KEY_CTRL):
			flight_speed *= 6.0
		var v_move: Vector3 = move_dir * flight_speed
		var climb: float = 0.0
		if Input.is_key_pressed(KEY_SPACE):
			climb += 1.0
		if Input.is_key_pressed(KEY_C):
			climb -= 1.0
		v_move += up_dir * (climb * flight_speed * 0.75)
		velocity = v_move
		position += velocity * delta
		var post_up_f: Vector3 = _origin.up_at_local(position)
		var min_r: float = _planet_radius_m + _sampler.sample_height(post_up_f) + 1.5
		var cur_r_f: float = _planet_radius_m + _origin.altitude_at_local(position, _planet_radius_m)
		if cur_r_f < min_r:
			position = _origin.dir_radius_to_local(post_up_f, min_r)
