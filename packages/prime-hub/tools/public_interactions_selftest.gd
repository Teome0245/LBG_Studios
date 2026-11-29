extends SceneTree
## public_interactions_selftest.gd — Validation des Hooks d'Interactions Publiques (Show La Perle & Lost Heaven)

const HubShowScript := preload("res://scripts/hub_show.gd")

func _init() -> void:
	print("[*] Lancement du test des Hooks d'Interactions Publiques du Show La Perle...")

	var show = HubShowScript.new()
	show.clear()
	show.bootstrap(null)

	# 1. Vérification du statut initial
	var initial_st: Dictionary = show.get_public_interaction_status()
	assert(initial_st.get("ok") == true, "Le statut public d'interaction doit être ok")
	assert(int(initial_st.get("public_hype")) >= 100, "La hype initiale doit être >= 100")
	print("[+] PASS: Statut initial des interactions publiques validé (Hype: %s)" % initial_st.get("public_hype"))

	# 2. Acclamation / Cheer du public
	var cheer_res: Dictionary = show.cheer_from_public(null, "Spectateur_Twitch", 5)
	assert(cheer_res.get("ok") == true, "Le cheer du public doit réussir")
	assert(int(cheer_res.get("public_cheers")) == 5, "Total cheers doit être 5")
	assert(int(cheer_res.get("public_hype")) > int(initial_st.get("public_hype")), "La hype doit avoir augmenté")
	print("[+] PASS: Acclamation du public (Cheer +5) validée (Hype: %s)" % cheer_res.get("public_hype"))

	# 3. Déclenchement d'un événement public interactif (Tournée générale)
	var event_res: Dictionary = show.trigger_public_event(null, "drink_round", "Régie_Studio")
	assert(event_res.get("ok") == true, "Déclenchement événement public doit réussir")
	assert(str(event_res.get("broadcast")).find("Tournée générale") >= 0, "Le broadcast doit annoncer la tournée")
	print("[+] PASS: Déclenchement événement public 'drink_round' validé")

	# 4. Déclenchement du show de danse de Lia
	var lia_res: Dictionary = show.trigger_public_event(null, "lia_dance", "Steve_Showrunner")
	assert(lia_res.get("ok") == true, "Le show de danse de Lia doit réussir")
	assert(str(lia_res.get("broadcast")).find("Lia") >= 0, "Le broadcast doit annoncer Lia")
	print("[+] PASS: Hook show Cyber Groove de Lia validé")

	# 5. Validation de la liste des événements récents
	var final_st: Dictionary = show.get_public_interaction_status()
	var rec: Array = final_st.get("recent_public_events", [])
	assert(rec.size() >= 3, "Il doit y avoir au moins 3 événements récents consignés")
	print("[+] PASS: Journalisation des interactions publiques validée (3 événements)")

	print("[+] TOUS LES HOOKS D'INTERACTIONS PUBLIQUES PASSENT AVEC SUCCÈS !")
	quit(0)
