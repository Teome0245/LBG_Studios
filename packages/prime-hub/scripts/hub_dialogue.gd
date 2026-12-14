extends RefCounted
class_name HubDialogue
const _HubPaths = preload("res://scripts/hub_paths.gd")
const HubWikiScript = preload("res://scripts/hub_wiki.gd")
const HubGenerativeMemoryScript = preload("res://scripts/hub_generative_memory.gd")

## Dialogue PNJ — stubs + LLM Ollama optionnel (timeout court).

const GREETINGS := {
	"npc:core3_daan_oth": "Daan Oth. Bureau des missions — contrats de survie, chasse, courses. Dis-moi ce que tu cherches.",
	"npc:core3_barman_jax": "Bienvenue à La Perle. Jax au comptoir — un verre, une rumeur, ou juste t'asseoir ?",
	"npc:guide_quartier": "Guide de quartier. Starport à l'ouest, marché au sud, porte est vers le désert. Tu te perds, tu cries.",
	"npc:core3_medic_trainer_c": "Odo Merr — clinique. Kits de terrain, stabilisation. Tu saignes, tu rentres.",
	"npc:core3_scout_trainer_c": "Yara Nis. Prospection et pistes hors remparts. Le désert ne pardonne pas.",
	"npc:core3_artisan_trainer_c": "Kell Asa. Atelier — outils, kits, pièces. Rien de neuf ici, tout se récupère.",
	"npc:core3_talen_ress": "Talen Ress. Formation scène à l'auberge — danse, musique, moral. Après un show à La Perle, demande une courte formation.",
	"npc:core3_artiste_scene": "Artiste de scène. La Perle — sets live, bis, pause. Tip si ça te parle.",
	"npc:scribe": "Scribe de la mairie. Dis « chronique » — j'archive ta session. Pas de légendes inventées.",
	"npc:habitue_cantina": "Toujours la même table à La Perle. Je cherche des voyageurs et des joueurs fiables — tu as des nouvelles des pistes et des caravanes ?",
	"npc:videur": "Pas de bagarre devant La Perle. Jax s'occupe du verre, moi de la porte.",
	"npc:sergent_rue": "Sergent de rue. Porte est sous surveillance — meute ou pas.",
	"npc:rumeuriste": "Au marché on entend tout. Tu veux une rumeur… ou un prix ?",
	"npc:capitaine_vael": "Capitaine Vael. Avant-poste Zalem. Route ouest sous contrôle de la milice — papiers ou laissez-passer, voyageur.",
	"npc:mecanicien_soren": "Soren Kray. Si ça roule, ça casse. Si ça fume, je répare. Parle vite, j'ai les mains dans le carbu.",
	"npc:ancien_nadir": "Ancien Nadir. Paix sur ta route. Le Ksar Nomade accueille ceux qui respectent l'eau et le silence des dunes.",
	"npc:guerisseur_miran": "Miran Sael. Tente des soins. Le soleil brûle et les venins guettent. Que puis-je soigner pour ta caravane ?",
	"npc:prospecteur_durn": "Durn Vane. Anchor-Ridge. Si tu n'as pas peur de la poussière et du pic, parle de minerai ou de galeries.",
	"npc:chimiste_sela": "Sela Kore. Laboratoire d'Anchor-Ridge. Je filtre ce que le désert crache. Tu veux parler alchimie ou catalyseurs ?",
	"npc:fermier_valen": "Valen Lars. Ferme d'humidité. Garde les mains loin des vannes et dis-moi ce que tu veux savoir sur l'eau.",
	"npc:ferrailleur_kliktik": "Klik'Tik. Utini ! Pièces, processeurs, accumulateurs ! Tu as de la bonne ferraille à troquer ?",
	"npc:chamane_uror": "U'Ror'K. Le souffle du Vent Rouge porte la mémoire des sables. Écoute les esprits ou subis le désert.",
	"npc:armurier_kane": "Kane Rill. Mos Espa. Blindage lourd pour bolides et chasseurs. Qu'est-ce qu'on renforce aujourd'hui ?",
}

const DEFAULT_MOVES := {
	"npc:core3_daan_oth": [
		{"id": "move:daan_offres", "label": "Voir les offres", "utterance": "Quelles missions as-tu ?", "kind": "ui", "action": {"name": "open_mission_board"}},
		{"id": "move:daan_desert", "label": "Survivre au désert", "utterance": "Un conseil pour tenir hors des murs ?", "kind": "info"},
	],
	"npc:core3_barman_jax": [
		{"id": "move:perle_eau", "label": "Eau filtrée (8)", "utterance": "Une eau filtrée, prix affiché.", "kind": "ui", "action": {"name": "trade_offer", "sku_id": "drink:eau_filtree", "offer_price": 8}},
		{"id": "move:perle_nego", "label": "Cactus à 22", "utterance": "Le Cactus Noir à 22 Cr ?", "kind": "ui", "action": {"name": "trade_offer", "sku_id": "drink:cactus_noir", "offer_price": 22}},
		{"id": "move:perle_show", "label": "Spectacle ce soir", "utterance": "Il y a un spectacle à La Perle ce soir ?", "kind": "info"},
	],
	"npc:core3_talen_ress": [
		{"id": "move:talen_form", "label": "Courte formation", "utterance": "Tu peux me donner une courte formation scène ?", "kind": "ui", "action": {"name": "show_train"}},
		{"id": "move:talen_perle", "label": "Voir un show", "utterance": "Où voir un spectacle ?", "kind": "info"},
	],
	"npc:core3_artiste_scene": [
		{"id": "move:artiste_tip", "label": "Tip scène", "utterance": "Je tippe pour le set.", "kind": "ui", "action": {"name": "tip_stage"}},
	],
	"npc:guide_quartier": [
		{"id": "move:guide_map", "label": "Orientation", "utterance": "Où est le marché ?", "kind": "info"},
		{"id": "move:guide_wiki", "label": "Wiki hub", "utterance": "Tu as un guide du hub ?", "kind": "ui", "action": {"name": "open_wiki"}},
	],
	"npc:capitaine_vael": [
		{"id": "move:vael_patrouille", "label": "Mission route", "utterance": "Une mission pour sécuriser la route ouest ?", "kind": "info"},
		{"id": "move:vael_convois", "label": "État des convois", "utterance": "Des nouvelles des liaisons avec la capitale ?", "kind": "info"},
	],
	"npc:mecanicien_soren": [
		{"id": "move:soren_pieces", "label": "Besoins d'atelier", "utterance": "Tu cherches des pièces pour l'atelier ?", "kind": "info"},
		{"id": "move:soren_astuce", "label": "Conseil moteur", "utterance": "Comment éviter la surchauffe dans les dunes ?", "kind": "info"},
	],
	"npc:ancien_nadir": [
		{"id": "move:nadir_source", "label": "Veille de la source", "utterance": "Comment aider à préserver l'oasis du Ksar ?", "kind": "info"},
		{"id": "move:nadir_dunes", "label": "Sagesse des dunes", "utterance": "Raconte-moi l'histoire des nomades d'Altai.", "kind": "info"},
	],
	"npc:guerisseur_miran": [
		{"id": "move:miran_herbes", "label": "Cueillette de remèdes", "utterance": "Quelles herbes des sables cherches-tu ?", "kind": "info"},
		{"id": "move:miran_soins", "label": "Demander un soin", "utterance": "J'ai besoin d'un baume ou d'un antidote.", "kind": "info"},
	],
	"npc:habitue_cantina": [
		{"id": "move:habitue_caravanes", "label": "Caravanes Al-Khali", "utterance": "Tu as des nouvelles de la caravane vers l'Oasis d'Al-Khali ?", "kind": "info"},
		{"id": "move:habitue_convois", "label": "Convois Zalem", "utterance": "Qu'est-ce qui circule sur la route ouest vers Zalem en ce moment ?", "kind": "info"},
		{"id": "move:habitue_alliance", "label": "Alliances Joueurs", "utterance": "Tu cherches des alliancés fiables parmi les joueurs ?", "kind": "info"},
	],
	"npc:prospecteur_durn": [
		{"id": "move:durn_minerai", "label": "Gisements de la faille", "utterance": "Quels minerais trouve-t-on dans la faille nord ?", "kind": "info"},
		{"id": "move:durn_krayt", "label": "Mise en garde", "utterance": "Le Gouffre du Krayt est-il dangereux ?", "kind": "info"},
	],
	"npc:chimiste_sela": [
		{"id": "move:sela_catalyseur", "label": "Formules de filtrage", "utterance": "Quels réactifs utilises-tu pour affiner les poudres ?", "kind": "info"},
		{"id": "move:sela_filtre", "label": "Filtres à sable", "utterance": "Comment entretenir son masque de survie ?", "kind": "info"},
	],
	"npc:fermier_valen": [
		{"id": "move:valen_eau", "label": "Réserve de rosée", "utterance": "Comment fonctionnent vos condenseurs d'humidité ?", "kind": "info"},
		{"id": "move:valen_pillards", "label": "Razzias du désert", "utterance": "Les pillards attaquent souvent la ferme ?", "kind": "info"},
	],
	"npc:ferrailleur_kliktik": [
		{"id": "move:kliktik_troc", "label": "Processeur droïde", "utterance": "Tu as des composants pour droïde astromécano ?", "kind": "info"},
		{"id": "move:kliktik_epave", "label": "Dernières épaves", "utterance": "Où est tombé le dernier convoi ?", "kind": "info"},
	],
	"npc:chamane_uror": [
		{"id": "move:uror_esprits", "label": "Murmures du vent", "utterance": "Que disent les esprits de la Mer de Dunes ?", "kind": "info"},
		{"id": "move:uror_karma", "label": "Épreuve de l'âme", "utterance": "Comment juges-tu la valeur d'un étranger ?", "kind": "info"},
	],
	"npc:armurier_kane": [
		{"id": "move:kane_blindage", "label": "Blindage de bolide", "utterance": "Tu as du duracier renforcé pour la carrosserie ?", "kind": "info"},
		{"id": "move:kane_arene", "label": "Duels de Mos Espa", "utterance": "Qui est le champion actuel de l'arène ?", "kind": "info"},
	],
}

## Mots-clés thématiques par PNJ (Système de dialogue inspiré de La 4ème Prophétie / T4C)
const T4C_NPC_KEYWORDS := {
	"npc:prospecteur_durn": {
		"minerai": "Le duracier brut et l'obsidienne des failles dorment sous les roches nord. Sans bon pic, tu n'extrais que de la poussière.",
		"galerie": "Nos galeries s'enfoncent à 200 mètres sous Anchor-Ridge. Gare aux éboulements quand la terre tremble !",
		"krayt": "Le Grand Gouffre n'est pas loin. Si tu entends un râle métallique dans la gorge, jette ta pioche et cours !",
		"prophétie": "Les anciens mineurs parlaient d'une source d'eau vive enfouie sous le manteau rocheux... la prophétie des sables.",
		"prophetie": "Les anciens mineurs parlaient d'une source d'eau vive enfouie sous le manteau rocheux... la prophétie des sables.",
		"anchor": "Anchor-Ridge est le dernier bastion civil avant les falaises hostiles. Reste sur les pistes balisées.",
	},
	"npc:chimiste_sela": {
		"alchimie": "Rien de magique, tout est réaction chimique. Les sels alcalins du désert distillés forment nos meilleurs stabilisateurs.",
		"catalyseur": "J'ai besoin de soufre volcanique et de cristaux bleus pour mes solvants industriels de haute pureté.",
		"filtre": "Un filtre de respiration encrassé et tes poumons se transforment en pierre ponce en trois jours de tempête.",
		"poudre": "Les poudres d'épice rouge raffinées stimulent l'endurance, mais leur commerce est surveillé par la milice.",
	},
	"npc:fermier_valen": {
		"eau": "Une pinte d'eau pure vaut dix fois son poids en crédits sur Scrapaltai. Chaque goutte compte.",
		"humidité": "Nos 24 vaporisateurs captent la rosée nocturne. À midi, le moindre joint défectueux évapore la récolte.",
		"humidite": "Nos 24 vaporisateurs captent la rosée nocturne. À midi, le moindre joint défectueux évapore la récolte.",
		"sécheresse": "Les deux soleils pompent la terre jusqu'à la moelle. Sans nos fermes, les villes meurent de soif.",
		"secheresse": "Les deux soleils pompent la terre jusqu'à la moelle. Sans nos fermes, les villes meurent de soif.",
		"pillards": "Le clan du Vent Rouge rôde la nuit pour siphonner nos réservoirs. On dort le blaster armé.",
	},
	"npc:ferrailleur_kliktik": {
		"troc": "Utini ! Pas de monnaie dévaluée ici, que du troc honnête ! Puces, condensateurs, servos de propulseurs !",
		"jawa": "Nous connaissons chaque épave tombée du ciel. Si un boulon a touché le sable, il nous appartient !",
		"droïde": "Astromécano révisé, droïde de protocole cabossé, unité de combat rouillée... tout se reprogramme !",
		"droide": "Astromécano révisé, droïde de protocole cabossé, unité de combat rouillée... tout se reprogramme !",
		"pièces": "Cherche dans le Grand Canyon : les carcasses de speeders regorgent de bobines magnétiques intactes.",
		"pieces": "Cherche dans le Grand Canyon : les carcasses de speeders regorgent de bobines magnétiques intactes.",
	},
	"npc:chamane_uror": {
		"esprits": "Le vent chante dans les failles de pierre. Il réclame le respect du silence et l'offrande de la bravoure.",
		"karma": "Tes actes te devancent comme ton ombre au couchant. Qui sème la trahison récolte les crocs du krayt.",
		"dunes": "La Mer de Dunes n'a pas de frontière. Seuls les initiés savent lire les ondulations du sable rouge.",
		"rituel": "Prouve ta pureté d'intention : rapporte une relique intacte du canyon sans verser de sang innocent.",
		"foi": "Notre foi est gravée dans le roc. Les citadins de Lost Heaven ont oublié le langage des deux soleils.",
	},
	"npc:armurier_kane": {
		"blindage": "Plastron de duracier ou plaques mécatroniques composites. Si un pillard tire, tu veux que le plasma ricoche !",
		"arène": "Mos Espa vit au rythme des courses et des duels. La foule veut de la vitesse et de la tôle froissée.",
		"arene": "Mos Espa vit au rythme des courses et des duels. La foule veut de la vitesse et de la tôle froissée.",
		"bolide": "Un injecteur suralimenté te donne 300 km/h en ligne droite sur le lac salé.",
		"arme": "Un bon blaster lourd calibré pour la chaleur du désert ne s'enraye jamais au moment critique.",
	}
}

const FALLBACK_REPLIES := [
	["mission", "Le board a des offres près du bureau. Daan Oth te dira lesquelles tiennent."],
	["désert", "Hors murs : eau, ombre, et ne reste pas seul après le crépuscule."],
	["desert", "Hors murs : eau, ombre, et ne reste pas seul après le crépuscule."],
	["boisson", "À La Perle, Jax sert ce qu'on a — chaud, amer, honnête."],
	["verre", "Un verre ? Jax te fixe ça au comptoir de La Perle."],
	["spectacle", "Show live à La Perle (artiste sur scène) ; formation courte chez Talen à l'auberge après."],
	["formation", "Talen Ress à l'auberge — courte formation après un passage au show."],
	["talen", "Talen Ress forme à l'auberge. Le spectacle public, c'est La Perle."],
	["craft", "Kell Asa à l'atelier : combine ce que tu ramasses."],
	["soin", "Clinique, Odo Merr. Pas de miracle — des kits."],
	["porte", "Porte est = désert. Porte ouest = Zalem. Les remparts tiennent… pour l'instant."],
	["ferraille", "Si le board parle de débris de convoi, sors porte est — pile de scrap avant les chacals."],
	["scrap", "Ferraille hors palissade : board Daan quand l'event tourne. Sinon, rien à ramasser."],
	["convoi", "Convoi Zalem — frein lâché. Board des missions si l'offre est encore affichée."],
	["rumeur", "Au marché et à La Perle on en parle — mais le board tranche."],
	["chronique", "Le Scribe à la mairie archive ta session — demande-lui une chronique."],
	["archive", "Archives à la mairie. Le Scribe note les faits, pas les légendes."],
	["wiki", "Le Guide de quartier ouvre le wiki hub — PNJ, POI, métiers M10. Menu → Wiki."],
	["guide", "Guide de quartier au starport — orientation et wiki Lost Heaven."],
	["zalem", "L'Avant-poste Zalem surveille la passe ouest. Capitaine Vael ne rigole pas avec la sécurité."],
	["ksar", "Le Ksar Nomade borde les grandes dunes au sud. L'Ancien Nadir et Miran Sael y veillent sur l'oasis."],
	["oasis", "L'oasis du Ksar est sacrée. Ne polluez pas la nappe phréatique."],
	["vael", "Capitaine Vael commande le détachement de la milice à l'Avant-poste Zalem."],
	["soren", "Soren Kray tient l'atelier relais à Zalem. Un as de la mécanique avec un franc-parler de ferrailleur."],
	["nadir", "L'Ancien Nadir connaît chaque souffle de vent et chaque point d'eau du désert sud."],
	["miran", "Miran Sael soigne les caravaniers au Ksar avec ses filtres et décoctions des dunes."],
	["caravane", "Les caravanes entre Lost Heaven et Al-Khali prennent des risques énormes — les habitués guettent leur arrivée."],
	["al-khali", "L'Oasis d'Al-Khali — la caravane tarde, et entre les pillards et la chaleur, chaque info vaut de l'eau."],
	["joueur", "À La Perle, les habitués cherchent des joueurs prêts à lier observation du terrain et discrétion."],
	["anchor", "Anchor-Ridge au nord : village de mineurs au pied des falaises. Durn Vane supervise l'extraction."],
	["ridge", "Anchor-Ridge au nord : gisements de métaux bruts et de cristaux, mais gare aux bêtes du canyon."],
	["ferme", "Ferme d'Humidité Lars-Val : condenseurs de rosée vitaux pour tout le secteur central."],
	["eau", "Sur Scrapaltai, l'eau est la vraie monnaie. Les fermes d'humidité et les oasis dictent la survie."],
	["jawa", "Les Jawas du Grand Canyon : ferrailleurs hors pair, troquent composants droïdes et pièces de navette."],
	["maraudeur", "Camp des Maraudeurs : troc de pièces détachées au fond du canyon avec Klik'Tik."],
	["vent rouge", "Le clan du Vent Rouge : pillards des dunes est, menés par le chamane U'Ror'K."],
	["tusken", "Les nomades du Vent Rouge considèrent les sables comme leur domaine sacré — approche avec prudence."],
	["krayt", "Le Gouffre du Krayt : repaire d'un léviathan des sables au nord. Seuls les fous ou les héros y vont."],
	["dragon", "Légende du Dragon Krayt : une perle précieuse dans son estomac et des crocs capables de broyer un speeder."],
	["mos espa", "Mos Espa : cité marchande de l'ouest, connue pour ses arènes de vitesse et ses armuriers."],
	["arene", "L'Arène de Mos Espa : courses de bolides effrénées et paris clandestins sur les pilotes locaux."],
	["t4c", "L'héritage de la 4ème Prophétie : liberté totale de stats (FOR/DEX/END/INT/SAG) et karma réactif."],
	["prophetie", "La prophétie raconte que les actes de bravoure débloqueront les ailes du Séraphin des sables."],
	["prophétie", "La prophétie raconte que les actes de bravoure débloqueront les ailes du Séraphin des sables."],
	["karma", "Ton karma évolue à chaque choix : de Terreur des Sables (-1000) à Séraphin de l'Ordre (+1000)."],
	["alignement", "L'alignement moral influence comment les gardes, les pillards et les marchands te traitent."],
	["stats", "Cinq caractéristiques fondamentales : Force, Dextérité, Endurance, Intelligence et Sagesse."],
	["attributs", "Cinq caractéristiques fondamentales : Force, Dextérité, Endurance, Intelligence et Sagesse."],
]

var _registry: Dictionary = {}  # id -> entry
var events = null
var economy = null
var sim = null

const POI_LABELS := {
	"board": "au Bureau des missions",
	"clinic": "à la Clinique médicale",
	"train": "au Centre d'entraînement",
	"craft": "à l'Atelier d'artisanat",
	"inn": "à l'Auberge de Lost Heaven",
	"market": "sur la Place du marché",
	"cantina": "à La Perle de Scrapaltai",
	"apron": "au Spatioport",
	"hall": "à la Mairie",
}


func setup() -> void:
	_registry.clear()
	var raw: Variant = _HubPaths.read_json(_HubPaths.data_file("npc_registry.json"))
	if typeof(raw) != TYPE_DICTIONARY:
		return
	var npcs = raw.get("npcs", [])
	if typeof(npcs) != TYPE_ARRAY:
		return
	for n in npcs:
		if typeof(n) == TYPE_DICTIONARY and str(n.get("id", "")) != "":
			_registry[str(n["id"])] = n


func attach_events(events_svc) -> void:
	events = events_svc


func attach_economy(economy_svc) -> void:
	economy = economy_svc


func attach_sim(sim_svc) -> void:
	sim = sim_svc


func _check_leisure_redirect(npc_id: String, npc_name: String) -> Dictionary:
	if sim == null or not ("life" in sim) or sim.life == null:
		return {}
	var sch: Dictionary = sim.life._sched.get(npc_id, {})
	if sch.is_empty() or str(sch.get("kind", "")) != "triplon":
		return {}
	var cur_phase := str(sch.get("phase", ""))
	if cur_phase != "leisure":
		return {}

	# Ce PNJ est en loisir : trouver le membre du triplon actuellement actif en poste (phase == "work")
	var tid := str(sch.get("triplon_id", ""))
	var work_poi := str(sch.get("work_poi", "plaza"))
	var poi_name := str(POI_LABELS.get(work_poi, "à son poste officiel"))
	var active_name := ""
	var active_eid := ""

	for eid in sim.life._sched.keys():
		var other: Dictionary = sim.life._sched[eid]
		if str(other.get("triplon_id", "")) == tid and str(other.get("phase", "")) == "work":
			active_eid = eid
			active_name = str(other.get("meta", {}).get("name", eid))
			break

	var my_name := npc_name
	if my_name.is_empty():
		my_name = str(sch.get("meta", {}).get("name", "Moi"))

	var activity := str(sch.get("meta", {}).get("leisure", "prendre un moment de repos"))

	var reply := ""
	if not active_name.is_empty():
		reply = "%s : Je suis en quartier libre en ce moment (%s), je ne suis pas de service ! Si tu as besoin d'une formation, d'un contrat ou de soins, adresse-toi à %s %s." % [
			my_name, activity, active_name, poi_name
		]
	else:
		reply = "%s : Je suis actuellement en pause détente (%s), pas de service officiel pour l'instant." % [
			my_name, activity
		]

	return {
		"is_leisure": true,
		"reply": reply,
		"worker_name": active_name,
		"worker_eid": active_eid,
		"poi_name": poi_name,
		"activity": activity,
		"my_name": my_name,
	}


func _event_rumor() -> String:
	if events == null or not events.has_method("is_active") or not bool(events.is_active()):
		return ""
	if events.has_method("rumor_hint"):
		return str(events.rumor_hint()).strip_edges()
	return ""


func _travel_rumor(origin_filter: String = "") -> Dictionary:
	return HubWikiScript.get_latest_rumor(origin_filter)


func _normalize_npc_id(raw: String) -> String:
	var s := raw.strip_edges()
	while s.begins_with("npc:npc:"):
		s = "npc:" + s.substr(8)
	if s.begins_with("core3_") and not s.begins_with("npc:"):
		s = "npc:" + s
	return s


func _suggested_moves(npc_id: String) -> Array:
	var l_info := _check_leisure_redirect(npc_id, "")
	if bool(l_info.get("is_leisure", false)):
		var wname := str(l_info.get("worker_name", ""))
		var pname := str(l_info.get("poi_name", ""))
		var moves: Array = []
		if not wname.is_empty():
			moves.append({
				"id": "move:ask_worker_location",
				"label": "Où trouver %s ?" % wname,
				"utterance": "Où puis-je trouver %s exactement ?" % wname,
				"kind": "info",
			})
		moves.append({
			"id": "move:enjoy_break",
			"label": "Bonne pause !",
			"utterance": "Profite bien de ton quartier libre !",
			"kind": "info",
		})
		return moves

	var out: Array = []
	var entry = _registry.get(npc_id, {})
	if typeof(entry) == TYPE_DICTIONARY:
		var raw = entry.get("suggestion_templates", [])
		if typeof(raw) == TYPE_ARRAY:
			for item in raw:
				if typeof(item) != TYPE_DICTIONARY:
					continue
				var mid := str(item.get("id", "")).strip_edges()
				var label := str(item.get("label", "")).strip_edges()
				if mid.is_empty() or label.is_empty():
					continue
				var move := {
					"id": mid,
					"label": label.substr(0, mini(28, label.length())),
					"utterance": str(item.get("utterance", label)).strip_edges().substr(0, 160),
				}
				var kind := str(item.get("kind", "")).strip_edges()
				if not kind.is_empty():
					move["kind"] = kind
				if typeof(item.get("action", null)) == TYPE_DICTIONARY:
					move["action"] = item["action"]
				out.append(move)
				if out.size() >= 3:
					break
	if not out.is_empty():
		return out
	var fb = DEFAULT_MOVES.get(npc_id, [])
	if typeof(fb) == TYPE_ARRAY:
		for item in fb:
			out.append((item as Dictionary).duplicate(true))
			if out.size() >= 3:
				break
	return out


func _session_memory_line(ss: Dictionary, npc_name: String) -> String:
	## C2 — uniquement des faits utiles (quête, autre PNJ, demande joueur).
	## Pas de « on s'est déjà croisés » ni de recycle de la réplique PNJ.
	var bits: Array = []
	var last := str(ss.get("last_npc", "")).strip_edges()
	var quest := str(ss.get("tracked_quest", "")).strip_edges()
	var note := str(ss.get("player_note", ss.get("memory_hint", ""))).strip_edges()
	var same_npc := not last.is_empty() and last.to_lower() == npc_name.to_lower()
	# Autre PNJ croisé récemment — utile pour orientation sociale.
	if not last.is_empty() and not same_npc:
		bits.append("vient de voir %s" % last)
	# Quête suivie — toujours pertinent.
	if not quest.is_empty():
		var qlabel := quest
		if qlabel.begins_with("lh_"):
			qlabel = qlabel.substr(3).replace("_", " ")
		bits.append("piste « %s »" % qlabel.substr(0, 40))
	# Note = dernière demande JOUEUR (ignorer anciens dumps « Dernier échange : »).
	if not note.is_empty() and not note.to_lower().begins_with("dernier échange"):
		# Même PNJ : ne rappeler la demande que si ce n'est pas un simple salut.
		bits.append("a dit : « %s »" % note.substr(0, 56))
	if bits.is_empty():
		return ""
	return " · ".join(bits)


func _history_for_llm(history: Variant, max_turns: int = 4) -> Array:
	## Derniers tours client → messages Ollama (user/assistant). Cap court (budget 600 ms).
	var out: Array = []
	if typeof(history) != TYPE_ARRAY:
		return out
	var start := maxi(0, history.size() - max_turns)
	for i in range(start, history.size()):
		var turn = history[i]
		if typeof(turn) != TYPE_DICTIONARY:
			continue
		var role := str(turn.get("role", "")).strip_edges().to_lower()
		var content := str(turn.get("content", turn.get("text", ""))).strip_edges()
		if content.is_empty():
			continue
		if content.length() > 160:
			content = content.substr(0, 157) + "…"
		if role in ["assistant", "npc", "bot"]:
			out.append({"role": "assistant", "content": content})
		else:
			out.append({"role": "user", "content": content})
	return out


func _enrich_session_summary(ss: Dictionary, player: String) -> Dictionary:
	## C2 léger : injecte tracked_quest depuis l'économie hub si le client ne l'a pas.
	var out := ss.duplicate(true)
	if str(out.get("tracked_quest", "")).strip_edges() != "":
		return out
	if economy == null or not economy.has_method("status"):
		return out
	var st: Dictionary = economy.status(player)
	var active = st.get("active", [])
	if typeof(active) != TYPE_ARRAY or active.is_empty():
		return out
	var first = active[0]
	if typeof(first) != TYPE_DICTIONARY:
		return out
	var title := str(first.get("title", first.get("id", ""))).strip_edges()
	if not title.is_empty():
		out["tracked_quest"] = title
	return out


func _is_tier1_npc(npc_id: String, role_hint: String) -> bool:
	## Détermine si le PNJ relève du Tier 1 (1/3 : LFM3 structuré) ou du Tier 2/3 (2/3 : Mini LLM).
	var id_low := npc_id.to_lower()
	var role_low := role_hint.to_lower()
	var key_roles := [
		"artisan", "forgeron", "mecanicien", "barman", "aubergiste",
		"capitaine", "chef", "garde_elite", "chimiste", "rumeuriste",
		"trainer", "scribe", "medecin", "guerisseur"
	]
	for k in key_roles:
		if k in id_low or k in role_low:
			return true
	# Répartition déterministe 1/3 pour les citoyens et passants ordinaires
	return (absi(npc_id.hash()) % 3) == 0


func _llm_line(
	npc_name: String,
	role_hint: String,
	player_text: String,
	place: String,
	memory: String = "",
	history: Array = [],
	npc_id: String = ""
) -> String:
	var disabled := OS.get_environment("LBG_HUB_LLM_DISABLED").strip_edges().to_lower()
	if disabled in ["1", "true", "yes"]:
		return ""

	var is_tier1 := _is_tier1_npc(npc_id, role_hint)
	var base := ""
	var model := ""

	if is_tier1:
		# Tier 1 (1/3 des PNJ — Métiers, Artisans, Piliers, Quêtes) : modèle fine-tuné prime-npc:custom sur cluster (.111)
		base = OS.get_environment("LBG_HUB_LLM_TIER1_BASE_URL").strip_edges()
		if base.is_empty():
			base = "http://192.168.0.111:11434"
		model = OS.get_environment("LBG_HUB_LLM_TIER1_MODEL").strip_edges()
		if model.is_empty():
			model = "prime-npc:custom"
	else:
		# Tier 2/3 (2/3 des PNJ — Ambiance, Ouvriers, Foule) : micro-modèle local frugal (prime-npc:25m)
		base = OS.get_environment("LBG_HUB_LLM_BASE_URL").strip_edges()
		if base.is_empty():
			base = OS.get_environment("LBG_DIALOGUE_LLM_BASE_URL").strip_edges()
		if base.is_empty():
			base = "http://192.168.0.111:11434"
		model = OS.get_environment("LBG_HUB_LLM_MODEL").strip_edges()
		if model.is_empty():
			model = OS.get_environment("LBG_DIALOGUE_LLM_MODEL").strip_edges()
		if model.is_empty():
			model = "prime-npc:25m"

	base = base.rstrip("/")
	if base.ends_with("/v1"):
		base = base.substr(0, base.length() - 3)
	var system := (
		"Tu es %s, %s à %s (Lost Heaven). Réponds en français, 1 phrase courte, ton PNJ, pas de markdown."
		% [npc_name, role_hint, place]
	)
	if not memory.is_empty():
		system += (
			" Contexte utile (une allusion max, naturelle, jamais recopier mot à mot) : %s."
			% memory.substr(0, 140)
		)
	var messages: Array = [{"role": "system", "content": system}]
	for h in history:
		messages.append(h)
	messages.append({
		"role": "user",
		"content": player_text if not player_text.is_empty() else "bonjour",
	})
	var body := JSON.stringify({
		"model": model,
		"messages": messages,
		"stream": false,
		"think": false,
		"options": {"num_predict": 45 if is_tier1 else 80, "temperature": 0.7},
	})
	var http := HTTPClient.new()
	var host := base.replace("http://", "").replace("https://", "").split("/")[0]
	var port := 80
	if ":" in host:
		var hp := host.split(":")
		host = hp[0]
		port = int(hp[1])
	elif base.begins_with("https://"):
		port = 443
	else:
		port = 11434 if port == 80 else port
	if http.connect_to_host(host, port) != OK:
		return ""
	# Budget d'inférence : 8000ms pour Tier 1 (1.5B prime-npc:custom sur CPU .110), 1200ms pour Tier 2 (25M prime-npc:25m sur .111)
	var budget_ms := 8000 if is_tier1 else 1200
	var env_budget := OS.get_environment("LBG_HUB_LLM_TIMEOUT_MS").strip_edges()
	if not env_budget.is_empty():
		budget_ms = int(env_budget)
	var deadline := Time.get_ticks_msec() + budget_ms
	while http.get_status() == HTTPClient.STATUS_CONNECTING or http.get_status() == HTTPClient.STATUS_RESOLVING:
		http.poll()
		if Time.get_ticks_msec() > deadline:
			return ""
		OS.delay_usec(500)
	if http.get_status() != HTTPClient.STATUS_CONNECTED:
		return ""
	var err := http.request(
		HTTPClient.METHOD_POST,
		"/api/chat",
		PackedStringArray(["Content-Type: application/json"]),
		body
	)
	if err != OK:
		return ""
	while http.get_status() == HTTPClient.STATUS_REQUESTING:
		http.poll()
		if Time.get_ticks_msec() > deadline:
			return ""
		OS.delay_usec(500)
	if not http.has_response():
		return ""
	var rb := PackedByteArray()
	while http.get_status() == HTTPClient.STATUS_BODY:
		http.poll()
		var chunk := http.read_response_body_chunk()
		if chunk.size() == 0:
			OS.delay_usec(500)
		else:
			rb.append_array(chunk)
		if Time.get_ticks_msec() > deadline:
			break
	var parsed: Variant = JSON.parse_string(rb.get_string_from_utf8())
	if typeof(parsed) != TYPE_DICTIONARY:
		return ""
	var msg = parsed.get("message", {})
	var text := ""
	if typeof(msg) == TYPE_DICTIONARY:
		text = str(msg.get("content", "")).strip_edges()
	if text.is_empty():
		return ""
	text = text.replace("\n", " ").strip_edges()
	if text.length() > 200:
		text = text.substr(0, 197) + "…"
	return text


func _scribe_chronicle_line(player: String) -> String:
	if economy == null or not economy.has_method("chronicle"):
		return ""
	var ch: Dictionary = economy.chronicle(player if not player.is_empty() else "Voyageur", true)
	var lines = ch.get("lines", [])
	if typeof(lines) != TYPE_ARRAY or lines.is_empty():
		return ""
	var title := str(ch.get("title", "")).strip_edges()
	var body_bits: PackedStringArray = PackedStringArray()
	var n := mini(4, lines.size())
	for i in range(n):
		body_bits.append(str(lines[i]))
	var more := ""
	if lines.size() > n:
		more = " (+%d lignes — GET /v1/chronicle)" % (lines.size() - n)
	if not title.is_empty():
		return "Scribe — « %s ». %s%s" % [title, " ".join(body_bits), more]
	return "Scribe — %s%s" % [" ".join(body_bits), more]


func _pick_reply(
	npc_id: String,
	npc_name: String,
	player_text: String,
	memory: String = "",
	player: String = "Voyageur",
	history: Array = []
) -> String:
	var t := player_text.strip_edges().to_lower()
	var entry = _registry.get(npc_id, {})
	var role := "habitant hub"
	var place := "Lost Heaven"
	if typeof(entry) == TYPE_DICTIONARY:
		role = str(entry.get("role", entry.get("summary", role)))
		place = str(entry.get("zone", place))
		if npc_name.is_empty():
			npc_name = str(entry.get("name", ""))

	# --- Redirection automatique des PNJ en quartier libre (leisure) ---
	var l_info := _check_leisure_redirect(npc_id, npc_name)
	if bool(l_info.get("is_leisure", false)):
		var wname := str(l_info.get("worker_name", ""))
		var pname := str(l_info.get("poi_name", ""))
		var who_l := str(l_info.get("my_name", npc_name if not npc_name.is_empty() else "Citoyen"))
		if ("où" in t or "ou est" in t or "ou se trouve" in t or "trouver" in t or "poste" in t or "direction" in t) and not wname.is_empty():
			return "%s : %s assure le service en ce moment %s. Tu le trouveras facilement sur place !" % [
				who_l, wname, pname
			]
		if "pause" in t or "repos" in t or "santé" in t or "sante" in t or "merci" in t:
			return "%s : Merci ! Ça fait du bien de souffler un peu avant ma prochaine relève." % who_l
		return str(l_info.get("reply", ""))
	var is_greet := t.is_empty() or t in ["bonjour", "bonjour.", "salut", "hello", "hey"] or t.begins_with("bonjour")
	# C5 — Scribe avant LLM : chronique de session.
	if npc_id == "npc:scribe":
		var wants_ch := (
			is_greet or "chronique" in t or "archive" in t or "session" in t
			or "noter" in t or "écrire" in t or "ecrire" in t or "lire" in t
		)
		if wants_ch:
			var ch_line := _scribe_chronicle_line(player)
			if not ch_line.is_empty():
				return ch_line

	# --- Moteur de Mots-Clés T4C Spécifiques au PNJ (La 4ème Prophétie Dialogue Engine) ---
	if T4C_NPC_KEYWORDS.has(npc_id):
		var kw_dict: Dictionary = T4C_NPC_KEYWORDS[npc_id]
		for kw in kw_dict.keys():
			if str(kw) in t:
				var reply_text: String = str(kw_dict[kw])
				var who := npc_name if not npc_name.is_empty() else "PNJ"
				return "%s : %s" % [who, reply_text]

	var rumor := _event_rumor()
	var tr := _travel_rumor()
	var rumor_npcs := [
		"npc:core3_daan_oth", "npc:core3_barman_jax", "npc:rumeuriste", "npc:sergent_rue",
	]
	var wants_rumor := (
		"rumeur" in t or "scrap" in t or "ferraille" in t or "convoi" in t
		or "débris" in t or "debris" in t or "nouvelle" in t or "bruit" in t
	)
	if not rumor.is_empty() and npc_id in rumor_npcs and wants_rumor:
		if npc_id == "npc:core3_daan_oth":
			return "Daan Oth : %s Prends « Débris de convoi » au board tant que ça tient." % rumor
		if npc_id == "npc:sergent_rue":
			return "Sergent : %s Porte est, puis pile de ferraille — ne traîne pas." % rumor
		return "%s : %s" % [npc_name if not npc_name.is_empty() else "PNJ", rumor]
	# Rumeurs spécifiques par village / destination
	if ("zalem" in t or "passe" in t) and npc_id in ["npc:core3_barman_jax", "npc:rumeuriste", "npc:guide_quartier"]:
		var tz := _travel_rumor("outpost_zalem")
		if not tz.is_empty():
			return "%s : Échos de Zalem (via %s) : %s" % [npc_name if not npc_name.is_empty() else "PNJ", tz.get("source_bot"), tz.get("text")]
	if ("ksar" in t or "oasis" in t or "nomade" in t) and npc_id in ["npc:core3_barman_jax", "npc:rumeuriste", "npc:guide_quartier"]:
		var tk := _travel_rumor("outpost_ksar")
		if not tk.is_empty():
			return "%s : Échos du Ksar Nomade (via %s) : %s" % [npc_name if not npc_name.is_empty() else "PNJ", tk.get("source_bot"), tk.get("text")]

	if not tr.is_empty() and npc_id in rumor_npcs and wants_rumor:
		var orig := str(tr.get("origin_label", tr.get("origin", "l'extérieur")))
		var sbot := str(tr.get("source_bot", "un voyageur"))
		var txt := str(tr.get("text", ""))
		if npc_id == "npc:core3_barman_jax":
			return "Jax : %s rentre tout juste de %s. Il dit : %s" % [sbot, orig, txt]
		if npc_id == "npc:rumeuriste":
			return "Rumeuriste : Les échos de %s rapportés par %s : %s" % [orig, sbot, txt]
		return "%s : D'après %s (%s) : %s" % [npc_name if not npc_name.is_empty() else "PNJ", sbot, orig, txt]

	# --- Mots-Clés Transversaux Universels (T4C Fallbacks lore / orientation) ---
	for pair in FALLBACK_REPLIES:
		if str(pair[0]) in t:
			return str(pair[1])

	# Salutation initiale déterministe instantanée (évite un appel réseau bloquant sur "bonjour")
	if is_greet and history.is_empty() and GREETINGS.has(npc_id):
		var greet_fast := str(GREETINGS[npc_id])
		if "piste" in memory:
			return "%s Pour ta piste en cours : dis-moi ce dont tu as besoin ici." % greet_fast
		if "vient de voir" in memory:
			return "%s Tu tournes sur le hub — je t'écoute." % greet_fast
		if not rumor.is_empty() and npc_id in ["npc:core3_barman_jax", "npc:rumeuriste"]:
			return "%s On dit : %s" % [greet_fast, rumor]
		if not tr.is_empty() and npc_id in ["npc:core3_barman_jax", "npc:rumeuriste"]:
			var orig_f := str(tr.get("origin_label", tr.get("origin", "l'extérieur")))
			var sbot_f := str(tr.get("source_bot", "un voyageur"))
			var txt_f := str(tr.get("text", ""))
			return "%s Un mot frais de %s via %s : %s" % [greet_fast, orig_f, sbot_f, txt_f]
		return greet_fast

	# --- Inférence LLM générative locale (Tier 1: LFM3 / Tier 2/3: prime-npc:25m) ---
	var llm := _llm_line(
		npc_name if not npc_name.is_empty() else "PNJ",
		role.substr(0, 120),
		player_text,
		place,
		memory,
		history,
		npc_id
	)
	if not llm.is_empty():
		return llm

	if is_greet and GREETINGS.has(npc_id):
		var greet := str(GREETINGS[npc_id])
		# Salut : une accroche utile max — jamais de parenthèse « au fait » ni de recycle.
		if "piste" in memory:
			return "%s Pour ta piste en cours : dis-moi ce dont tu as besoin ici." % greet
		if "vient de voir" in memory:
			return "%s Tu tournes sur le hub — je t'écoute." % greet
		if not rumor.is_empty() and npc_id in ["npc:core3_barman_jax", "npc:rumeuriste"]:
			return "%s On dit : %s" % [greet, rumor]
		if not tr.is_empty() and npc_id in ["npc:core3_barman_jax", "npc:rumeuriste"]:
			var orig := str(tr.get("origin_label", tr.get("origin", "l'extérieur")))
			var sbot := str(tr.get("source_bot", "un voyageur"))
			var txt := str(tr.get("text", ""))
			return "%s Un mot frais de %s via %s : %s" % [greet, orig, sbot, txt]
		return greet
	var who := npc_name if not npc_name.is_empty() else "PNJ"
	if "a dit" in memory:
		return "%s : oui — à ce sujet, dis-moi ce qu'il te faut concrètement." % who
	return "%s : je suis là. Qu'est-ce qu'il te faut à Lost Heaven ?" % who


func invoke(body: Dictionary) -> Dictionary:
	var ctx = body.get("context", {})
	if typeof(ctx) != TYPE_DICTIONARY:
		ctx = {}
	var npc_id := _normalize_npc_id(str(ctx.get("world_npc_id", body.get("world_npc_id", ""))))
	var npc_name := str(ctx.get("npc_name", body.get("npc_name", ""))).strip_edges()
	var player_text := str(body.get("text", "")).strip_edges()
	var player := str(ctx.get("player", body.get("player", "Voyageur"))).strip_edges()
	if player.is_empty():
		player = "Voyageur"
	var ss = ctx.get("session_summary", {})
	if typeof(ss) != TYPE_DICTIONARY:
		ss = {}
	ss = _enrich_session_summary(ss, player)
	var history := _history_for_llm(ctx.get("history", body.get("history", [])))
	if npc_name.is_empty() and _registry.has(npc_id):
		npc_name = str((_registry[npc_id] as Dictionary).get("name", ""))
	if npc_id.is_empty() and not npc_name.is_empty():
		for eid in _registry.keys():
			var ent: Dictionary = _registry[eid]
			if str(ent.get("name", "")).to_lower() == npc_name.to_lower():
				npc_id = str(eid)
				break
	var memory := _session_memory_line(ss, npc_name)
	# Stanford Generative Agents — Retrieval mémoire épisodique & réflexions (Ticket Stanford)
	var gen_mem_svc = HubGenerativeMemoryScript.get_shared()
	var gen_mems: Array = []
	if gen_mem_svc != null and gen_mem_svc.is_npc_eligible(npc_id):
		gen_mems = gen_mem_svc.retrieve_memories(npc_id, player_text, 2)
		if not gen_mems.is_empty():
			var gen_hint := ""
			for gm in gen_mems:
				var c := str(gm.get("content", ""))
				if not c.is_empty():
					gen_hint += (", " if not gen_hint.is_empty() else "") + c
			if not gen_hint.is_empty():
				memory = ("%s · [Souvenirs: %s]" % [memory, gen_hint]) if not memory.is_empty() else ("[Souvenirs: %s]" % gen_hint)

	# C2 — mémoire relations persistée (tip / quête / don / rencontre).
	var rel_hint := ""
	if economy != null and economy.has_method("relation_memory_hint") and not npc_id.is_empty():
		rel_hint = str(economy.relation_memory_hint(player, npc_id)).strip_edges()
		if not rel_hint.is_empty():
			if memory.is_empty():
				memory = rel_hint
			else:
				memory = "%s · %s" % [rel_hint, memory]
		# Première adresse → kind=met (dédup côté store).
		if economy.has_method("remember_relation"):
			var who := npc_name if not npc_name.is_empty() else npc_id
			economy.remember_relation(
				player,
				npc_id,
				"met",
				"Tu as déjà croisé %s à Lost Heaven." % who.substr(0, 40)
			)
	var reply := _pick_reply(npc_id, npc_name, player_text, memory, player, history)
	# Stanford Memory Stream — Enregistrement continu de l'échange
	if gen_mem_svc != null and gen_mem_svc.is_npc_eligible(npc_id):
		if not player_text.is_empty():
			gen_mem_svc.record_event(npc_id, "%s a dit : %s" % [player, player_text], 4, "dialogue", "player,chat")
		if not reply.is_empty():
			gen_mem_svc.record_event(npc_id, "J'ai répondu à %s : %s" % [player, reply], 3, "dialogue", "reply")
	var moves := _suggested_moves(npc_id)
	var t4c_kws: Array = []
	if T4C_NPC_KEYWORDS.has(npc_id):
		t4c_kws = (T4C_NPC_KEYWORDS[npc_id] as Dictionary).keys()

	var meta := {
		"lyra_engagement_resolved": "prime_hub",
		"dialogue_profile_resolved": "prime_hub_native",
		"suggested_moves_source": "registry_template" if not moves.is_empty() else "none",
		"world_npc_id": npc_id,
		"npc_name": npc_name,
		"source": "prime_hub",
		"session_memory": memory,
		"session_memory_used": not memory.is_empty(),
		"relation_memory_hint": rel_hint,
		"history_turns": history.size(),
		"tracked_quest": str(ss.get("tracked_quest", "")),
		"t4c_keywords": t4c_kws,
		"generative_memories": gen_mems,
		"generative_memory_active": gen_mem_svc != null and gen_mem_svc.is_npc_eligible(npc_id),
	}
	if npc_id == "npc:scribe" and economy != null and economy.has_method("chronicle"):
		meta["chronicle"] = economy.chronicle(player, true)
	var structured := {
		"reply": reply,
		"suggested_moves": moves,
		"world_npc_id": npc_id,
		"npc_name": npc_name,
		"session_summary": ss,
		"source": "prime_hub",
		"t4c_keywords": t4c_kws,
		"generative_memories": gen_mems,
	}
	return {
		"ok": true,
		"reply": reply,
		"result": reply,
		"suggested_moves": moves,
		"structuredContent": structured,
		"meta": meta,
	}
