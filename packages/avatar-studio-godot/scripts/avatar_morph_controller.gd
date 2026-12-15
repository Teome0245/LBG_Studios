class_name AvatarMorphController
extends RefCounted
## Contrôleur CAS v2 des morphs visage/corps (blendshapes ArrayMesh + proportions d'os bornées)
## pour Avatar Studio 3D v2 (Godot 4.6). Exclut les os des pieds/chevilles pour préserver l'IK.

const SCALE_MIN: float = 0.80
const SCALE_MAX: float = 1.25

const ALLOWED_SCALE_BONES: Array[String] = [
	"height",
	"head",
	"neck",
	"chest",
	"upperChest",
	"hips",
	"leftShoulder",
	"rightShoulder",
	"leftUpperArm",
	"rightUpperArm",
]

var _actor_morphs: Dictionary = {} # actor_id -> {blendshapes: Dictionary, bone_scales: Dictionary}


func list_morphs(h: VrmRuntimeLoader.AvatarHandle) -> Dictionary:
	var blendshape_names: Array[String] = []
	var seen: Dictionary = {}
	if h != null:
		for mi in h.face_meshes:
			if mi != null and mi.mesh is ArrayMesh:
				var am: ArrayMesh = mi.mesh as ArrayMesh
				var cnt: int = am.get_blend_shape_count()
				for i in range(cnt):
					var bname: String = String(am.get_blend_shape_name(i))
					if bname != "" and not seen.has(bname):
						seen[bname] = true
						blendshape_names.append(bname)
	blendshape_names.sort()
	return {
		"ok": true,
		"blendshapes": blendshape_names,
		"allowed_bone_scales": ALLOWED_SCALE_BONES.duplicate(),
		"scale_bounds": [SCALE_MIN, SCALE_MAX],
	}


func set_morphs(
	actor_id: String,
	h: VrmRuntimeLoader.AvatarHandle,
	blendshapes: Dictionary = {},
	bone_scales: Dictionary = {}
) -> Dictionary:
	var aid: String = actor_id.strip_edges()
	if aid == "":
		return {"ok": false, "error": "actor_id requis"}
	var state: Dictionary = _actor_morphs.get(aid, {"blendshapes": {}, "bone_scales": {}})
	var bs_map: Dictionary = (state["blendshapes"] as Dictionary).duplicate()
	var sc_map: Dictionary = (state["bone_scales"] as Dictionary).duplicate()

	for k in blendshapes.keys():
		var bname: String = String(k).strip_edges()
		if bname != "":
			bs_map[bname] = clampf(float(blendshapes[k]), 0.0, 1.0)

	var ignored_bones: Array[String] = []
	for k in bone_scales.keys():
		var bkey: String = String(k).strip_edges()
		if not ALLOWED_SCALE_BONES.has(bkey):
			ignored_bones.append(bkey)
			continue
		sc_map[bkey] = clampf(float(bone_scales[k]), SCALE_MIN, SCALE_MAX)

	_actor_morphs[aid] = {"blendshapes": bs_map, "bone_scales": sc_map}
	if h != null:
		apply_persistent_scales(aid, h)
		apply_blendshapes(aid, h)

	return {
		"ok": true,
		"actor_id": aid,
		"blendshapes": bs_map,
		"bone_scales": sc_map,
		"ignored_bones": ignored_bones,
	}


func apply_blendshapes(actor_id: String, h: VrmRuntimeLoader.AvatarHandle) -> void:
	if h == null or not _actor_morphs.has(actor_id):
		return
	var state: Dictionary = _actor_morphs[actor_id]
	var bs_map: Dictionary = state.get("blendshapes", {})
	if bs_map.is_empty():
		return
	for mi in h.face_meshes:
		if mi == null or not (mi.mesh is ArrayMesh):
			continue
		for k in bs_map.keys():
			var bname: String = String(k)
			var idx: int = mi.find_blend_shape_by_name(bname)
			if idx >= 0:
				mi.set_blend_shape_value(idx, clampf(float(bs_map[k]), 0.0, 1.0))


func apply_persistent_scales(actor_id: String, h: VrmRuntimeLoader.AvatarHandle) -> void:
	if h == null or not _actor_morphs.has(actor_id):
		return
	var state: Dictionary = _actor_morphs[actor_id]
	var sc_map: Dictionary = state.get("bone_scales", {})
	if sc_map.is_empty():
		return
	for k in sc_map.keys():
		var bkey: String = String(k)
		var sc: float = clampf(float(sc_map[k]), SCALE_MIN, SCALE_MAX)
		if bkey == "height":
			if h.model_node != null:
				h.model_node.scale = Vector3(sc, sc, sc)
		elif h.skeleton != null and h.bones.has(bkey):
			var idx: int = int(h.bones[bkey])
			h.skeleton.set_bone_pose_scale(idx, Vector3(sc, sc, sc))


func reset_morphs(actor_id: String, h: VrmRuntimeLoader.AvatarHandle) -> void:
	var aid: String = actor_id.strip_edges()
	_actor_morphs.erase(aid)
	if h == null:
		return
	if h.model_node != null:
		h.model_node.scale = Vector3.ONE
	if h.skeleton != null:
		for bkey in ALLOWED_SCALE_BONES:
			if bkey != "height" and h.bones.has(bkey):
				h.skeleton.set_bone_pose_scale(int(h.bones[bkey]), Vector3.ONE)
	for mi in h.face_meshes:
		if mi != null and mi.mesh is ArrayMesh:
			var am: ArrayMesh = mi.mesh as ArrayMesh
			for i in range(am.get_blend_shape_count()):
				mi.set_blend_shape_value(i, 0.0)


func get_actor_morphs(actor_id: String) -> Dictionary:
	if not _actor_morphs.has(actor_id):
		return {"blendshapes": {}, "bone_scales": {}}
	return (_actor_morphs[actor_id] as Dictionary).duplicate(true)


func get_state() -> Dictionary:
	return {
		"actors_count": _actor_morphs.size(),
		"actors": _actor_morphs.keys(),
	}
