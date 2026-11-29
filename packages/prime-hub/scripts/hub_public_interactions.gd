extends RefCounted
class_name HubPublicInteractions
## Système d'Interactions Publiques en Direct (Show La Perle & Cantina Lost Heaven)
## Permet aux spectateurs / public (Twitch, YouTube, Web Pilot) d'influencer le monde MMO Godot en direct :
## - Votes et Cheer en temps réel (Jauge de Hype Cantina)
## - Déclenchement d'événements publics (Tournée générale, Holo-Show Lia, Musique, Pluie de crédits)
## - Sondages interactifs en jeu pour orienter le gameplay des PNJ et joueurs.

const MAX_HYPE := 1000.0
const HYPE_DECAY_RATE := 2.0 # Perte de 2 points de hype par seconde en l'absence d'interaction

var sim = null
var hype_level: float = 150.0 # Hype de base
var total_cheers: int = 0
var active_poll: Dictionary = {}
var recent_events: Array = []
var last_decay_ts: float = 0.0

const SHOW_EFFECTS := {
	"cheer": {
		"id": "cheer",
		"name": "Acclamation du Public",
		"hype_gain": 15.0,
		"sound": "cheer_crowd",
		"broadcast": "Les spectateurs acclament La Perle !"
	},
	"drink_round": {
		"id": "drink_round",
		"name": "Tournée Générale",
		"hype_gain": 50.0,
		"buff": "morale_boost",
		"broadcast": "Tournée générale offerte par le public à la Cantina !"
	},
	"lia_dance": {
		"id": "lia_dance",
		"name": "Show Cyber Groove de Lia",
		"hype_gain": 80.0,
		"animation": "Cyber Groove Live",
		"broadcast": "Lia monte sur scène pour un show Cyber Groove !"
	},
	"holo_fireworks": {
		"id": "holo_fireworks",
		"name": "Feux d'Artifice Holographiques",
		"hype_gain": 100.0,
		"vfx": "holo_sparks_dome",
		"broadcast": "Le ciel de Lost Heaven s'illumine de feux holographiques !"
	}
}


func setup(sim_svc = null) -> void:
	sim = sim_svc
	last_decay_ts = Time.get_unix_time_from_system()


func tick(now: float) -> void:
	var delta: float = now - last_decay_ts
	if delta > 1.0:
		last_decay_ts = now
		if hype_level > 50.0:
			hype_level = max(50.0, hype_level - (HYPE_DECAY_RATE * delta))


func get_show_status() -> Dictionary:
	return {
		"ok": true,
		"hype_level": round(hype_level),
		"hype_percent": round((hype_level / MAX_HYPE) * 100.0),
		"total_cheers": total_cheers,
		"cantina_atmosphere": _get_atmosphere_label(),
		"active_poll": active_poll,
		"recent_events": recent_events.slice(-5)
	}


func _get_atmosphere_label() -> String:
	if hype_level >= 800.0:
		return "En délire (Fièvre Cyber)"
	elif hype_level >= 500.0:
		return "Survoltée"
	elif hype_level >= 250.0:
		return "Animée"
	else:
		return "Calme"


func process_cheer(viewer_name: String, amount: int = 1) -> Dictionary:
	total_cheers += amount
	var gain: float = float(amount) * 15.0
	hype_level = min(MAX_HYPE, hype_level + gain)

	var event_record := {
		"kind": "cheer",
		"from": viewer_name,
		"amount": amount,
		"ts": Time.get_unix_time_from_system()
	}
	recent_events.append(event_record)

	_broadcast_world("cheer", "%s soutient le show (+%d) !" % [viewer_name, amount], viewer_name)

	return {
		"ok": true,
		"hype_level": round(hype_level),
		"gained": gain,
		"message": "Cheer validé pour %s" % viewer_name
	}


func trigger_show_event(effect_id: String, triggered_by: String = "Public") -> Dictionary:
	if not SHOW_EFFECTS.has(effect_id):
		return {"ok": false, "error": "unknown_effect_id"}

	var effect: Dictionary = SHOW_EFFECTS[effect_id]
	var gain: float = float(effect.get("hype_gain", 20.0))
	hype_level = min(MAX_HYPE, hype_level + gain)

	var record := {
		"kind": effect_id,
		"name": str(effect.get("name", effect_id)),
		"triggered_by": triggered_by,
		"ts": Time.get_unix_time_from_system()
	}
	recent_events.append(record)

	var b_msg: String = str(effect.get("broadcast", "Événement public déclenché"))
	_broadcast_world(effect_id, b_msg, triggered_by)

	return {
		"ok": true,
		"effect": effect,
		"hype_level": round(hype_level),
		"broadcast": b_msg
	}


func start_poll(question: String, options: Array, duration_s: float = 60.0) -> Dictionary:
	var opts_dict := {}
	for opt in options:
		opts_dict[str(opt)] = 0

	active_poll = {
		"question": question,
		"options": opts_dict,
		"ends_at": Time.get_unix_time_from_system() + duration_s,
		"active": true
	}

	_broadcast_world("poll_start", "Nouveau sondage en direct : %s" % question, "Régie")

	return {"ok": true, "poll": active_poll}


func vote_poll(viewer_name: String, option_chosen: String) -> Dictionary:
	if active_poll.is_empty() or not bool(active_poll.get("active", false)):
		return {"ok": false, "error": "no_active_poll"}

	var now: float = Time.get_unix_time_from_system()
	if now > float(active_poll.get("ends_at", 0.0)):
		active_poll["active"] = false
		return {"ok": false, "error": "poll_ended"}

	var opts: Dictionary = active_poll.get("options", {})
	if not opts.has(option_chosen):
		return {"ok": false, "error": "invalid_option"}

	opts[option_chosen] = int(opts[option_chosen]) + 1
	active_poll["options"] = opts

	return {"ok": true, "voted": option_chosen, "current_scores": opts}


func _broadcast_world(kind: String, text: String, actor: String) -> void:
	if sim != null and "events" in sim and sim.events != null:
		if sim.events.has_method("_stream"):
			sim.events._stream("public_show", text, actor, "cantina_perle", {"kind": kind})
