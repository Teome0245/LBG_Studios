"""Routeur d'intention unifié pour le Compagnon (route_turn).

Fonction pure, aucun effet de bord, aucun import réseau.
Détermine la route unique pour un tour utilisateur :
Route = "confirm" | "cancel" | "media_search" | "direct_action" | "learned_intent" | "dev_agent" | "talk"
"""

from __future__ import annotations

import re
from typing import Literal

Route = Literal[
    "confirm",
    "cancel",
    "media_search",
    "direct_action",
    "learned_intent",
    "dev_agent",
    "talk",
]

# Salutations / politesses pures (sortie propre du mode sticky)
_PURE_GREETING_RE = re.compile(
    r"(?i)^\s*(?:bonjour|salut|hello|coucou|bonsoir|hey|yo|merci(?:\s+beaucoup)?|au\s+revoir|bonne\s+nuit|bye)[\s.!?]*$"
)


def _is_pure_greeting(text: str) -> bool:
    return bool(_PURE_GREETING_RE.match((text or "").strip()))


# Détection dev agent : lecture, édition, tests, diagnostics repo
_DEV_AGENT_TRIGGERS_RE = re.compile(
    r"(?i)("
    r"\b(lis|affiche|regarde|inspecte|examine)\s+(?:le\s+fichier|le\s+code|dans|les\s+logs)\b|"
    r"\b(édite|edite|modifie|écris|ecris|crée|cree|ajoute|corrige|supprime|refactore|mets\s+[àa]\s+jour)\s+(?:le\s+fichier|le\s+code|la\s+fonction|la\s+classe|le\s+script)\b|"
    r"\b(lance|ex[ée]cute|run)\s+(?:les\s+tests|pytest|ruff|git\s+status|git\s+diff|la\s+commande)\b|"
    r"\b(trouve|cherche|grep)\s+(?:dans\s+le\s+projet|dans\s+les\s+fichiers|le\s+fichier|la\s+fonction|le\s+pattern)\b|"
    r"\b(impl[ée]mente|implemente|d[ée]veloppe|developpe|fais\s+le\s+code|peux[- ]tu\s+coder|code[- ]moi)\b|"
    r"\b(analyse\s+(?:le\s+d[ée]p[ôo]t|le\s+repo|ce\s+projet|cette\s+erreur|ce\s+bug|ce\s+code))\b|"
    r"\b(cursor|antigravity)\s+local\b|"
    r"\b(?:vid[ée]o\s+(?:vers|to|en)\s+vid[ée]o|video[- ]to[- ]video|comfyui|wan\s*2\.?2|wan\s*vace|ffmpeg)\b|"
    r"(?:^|[\s(\"'«])/(?:home|opt|var|etc)/[^\s\"')\]>]+|"
    r"(?:^|[\s(\"'«])[A-Za-z]:\\[^\s\"')\]>]+|"
    r"\b(?:read_file|edit_file|write_file|list_dir|pc_list_dir|pc_read_document|pc_write_document|"
    r"antigravity_(?:list_sessions|read_transcript|run_task|write_relay_handoff))\b|"
    r"\b(?:relais\s+antigravity|prends?\s+le\s+relais(?:\s+d['’]antigravity)?|"
    r"suis\s+antigravity|orchestre\s+antigravity|relay_handoff|sessions?\s+antigravity|"
    r"claude\s+code|local_coder_run|codeur\s+local)\b|"
    r"\b(?:v[eé]rifie\s+(?:sur\s+le\s+d[eé]p[oô]t|le\s+d[eé]p[oô]t|les\s+sessions?\s+antigravity|les\s+fichiers\s+modifi[eé]s)|"
    r"audit\s+du\s+repo|cherche\s+sur\s+le\s+web|recherche\s+web)\b|"
    r"\b(?:rea_analyze|reverse[- ]?engineer(?:ing)?|r[eé]tro[- ]?ing[eé]nierie|d[eé]compil\w*|inspect[- ]artifact|analyze[- ]javascript[- ]application|inspect[- ]binary[- ]layout|inspect[- ]sqlite[- ]database|inspect[- ]pe[- ]resources|inspect[- ]android[- ]package|inspect[- ]wasm[- ]artifact)\b|"
    r"\brea\b\s+(?:doctor|providers|status|commands|inspect|analyze|decompile|binaire|apk|asar|electron)\b|"
    r"\b(?:godot[- ]?mcp|godot[- ]?forge|godot_game_forge|gltfpack|meshoptimizer|terrain3d|limboai|effekseer|jolt\s+physics|godot[- ]?sandbox)\b"
    r"|\b(?:o4_humanoid|lbg[- ]?h1|humano[ïi]de|mujoco|robot\s+simul[ée]|walk_policy)\b"
    r"|\b(?:gemini_assist|demande\s+[àa]\s+gemini|second\s+avis(?:\s+[àa])?\s+gemini|avis\s+(?:de\s+)?gemini)\b|https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch|shorts)|youtu\.be/)[^\s]+"
    r"|\b(?:skill[_ -]?distill|distill(?:er|e|ation)\s+(?:(?:un|une|ce|cette|le|la|des)\s+)?(?:t[aâ]che|session|skill))\b"
    r"|\b(?:briefing\s+matinal|point\s+du\s+matin|r[eé]sum[eé]\s+matinal|morning\s+briefing)\b"
    r"|\b(?:sculta|forge_3d_prop_sculta|prop\s+sculta)\b"
    r"|\b(?:cross_review(?:_output)?|relecture\s+crois[ée]e|action_ledger|liste\s+de\s+suivi|anti[- ]?doublon(?:s)?)\b"
    r")"
)

# Recherche média / torrent
_MEDIA_SEARCH_RE = re.compile(
    r"(?i)("
    r"c['’]est\s+[aà]\s+toi\s+de\s+(?:me\s+)?trouver|"
    r"trouve(?:r)?(?:\s+moi|\s+le|\s+un|\s+les)?\s+.*(?:lien|torrent|magnet|film|download)|"
    r"cherche(?:r)?(?:\s+moi|\s+le|\s+un|\s+les)?\s+.*(?:lien|torrent|magnet|film|download)|"
    r"donne(?:-moi)?\s+.*(?:lien|torrent|magnet)|"
    r"peux[- ]tu\s+(?:me\s+)?(?:trouver|chercher|t[ée]l[ée]charger).*(?:torrent|magnet|film)|"
    r"tu\s+peux\s+(?:me\s+)?(?:trouver|chercher|t[ée]l[ée]charger).*(?:torrent|magnet|film)|"
    r"trouve.*(?:spider[- ]?man|film|s[ée]rie)|"
    r"torrent.*(?:spider[- ]?man|vf|vostfr|film)|"
    r"(?:spider[- ]?man).*(?:torrent|magnet|download)|"
    r"(?:torrent|magnet|download).*(?:spider[- ]?man)"
    r")"
)

# Confirmation affirmative stricte
_AFFIRMATIVE_STRICT_RE = re.compile(
    r"(?i)^\s*("
    r"oui(?:\s+(?:s['’]il\s+te\s+pla[îi]t|svp|bien\s+s[ûu]r|vas[- ]y|go|fais[- ]le|c['’]est\s+parti|on\s+y\s+va|c['’]est\s+une\s+bonne\s+id[ée]e|carr[ée]ment|absolument|parfait))?|"
    r"ouais|"
    r"yes|"
    r"yep|"
    r"ok(?:\s+(?:vas[- ]y|go|fais[- ]le|c['’]est\s+parti|roule|lance|c['’]est\s+bon))?|"
    r"go|"
    r"vas[- ]y|"
    r"on\s+y\s+va|"
    r"allons[- ]y|"
    r"allons\s+y|"
    r"allez|"
    r"c['’]est\s+parti|"
    r"fais[- ]le|"
    r"fais|"
    r"lance|"
    r"ex[ée]cute|"
    r"d[ée]clenche|"
    r"valide|"
    r"je\s+confirme|"
    r"confirme|"
    r"d['’ ]?accord|"
    r"roule|"
    r"affirmatif|"
    r"absolument|"
    r"exactement|"
    r"parfait"
    r")[\s.!?]*$"
)

# Refus / annulation strict
_NEGATIVE_STRICT_RE = re.compile(
    r"(?i)^\s*("
    r"non(?:\s+(?:merci|pas\s+maintenant))?|"
    r"nan|"
    r"no|"
    r"nope|"
    r"annule(?:r)?|"
    r"laisse\s+tomber|"
    r"stop|"
    r"pas\s+maintenant|"
    r"plus\s+tard|"
    r"annuler\s+l['’]action"
    r")[\s.!?]*$"
)

# Keywords des actions canoniques directes (effet sur la maison / LAN / hub)
_DIRECT_ACTION_KEYWORDS = [
    # Freebox download direct AVEC magnet ou url
    r"freebox.*(?:torrent|download|t[ée]l[ée]chargement|lancement)",
    r"(?:lancer?|t[ée]l[ée]charger?|injecter?|ajouter?).*(?:sur|vers|dans).*(?:la\s+)?freebox",
    r"lancement.*freebox",
    r"t[ée]l[ée]chargement.*freebox",
    # Reboot / restart / relance Freebox ou CT
    r"red[ée]marre.*freebox",
    r"reboot.*freebox",
    r"red[ée]marr(?:er|e).*proxmox",
    # Déploiements et infrastructure LAN
    r"create_lbg_dns_ct_proxmox\.sh",
    r"d[ée]ploiement\s+serveur\s+dns",
    r"d[ée]ployer\s+adguard",
    r"create_lbg_mail_ct_proxmox\.sh",
    r"d[ée]ploiement\s+serveur\s+mail",
    r"d[ée]ployer\s+stalwart",
    r"deploy_showcase_ovh\.py",
    r"d[ée]ploiement\s+site",
    r"d[ée]ployer\s+le\s+site",
    r"mise\s+en\s+ligne\s+site",
    r"ensure_ia_bots_online_vm\.sh",
    r"bots?\s+de\s+prime",
    r"remets?\s+en\s+ligne\s+les\s+bots",
    r"toggle_proxmox_nas_storage\.sh",
    r"d[ée]sactive.*nas[-_]lun[-_]backup",
    # Adguard
    r"d[ée]bloqu(?:er|e|age)?.*adguard",
    r"adguard.*d[ée]bloqu",
    r"whitelist.*adguard",
    r"autoris(?:er|e).*adguard",
    r"(?<!d[ée])bloqu(?:age|es|er|e)?.*adguard",
    r"adguard.*(?<!d[ée])bloqu",
    r"logs.*adguard",
    r"dns.*bloqu",
    r"requ[êe]tes?\s+bloqu[ée]es?",
    # Mailcow
    r"sant[ée].*mail(?:cow)?",
    r"serveur.*mail.*(?:ok|sant[ée]|marche)",
    r"mailq",
    r"queue.*postfix",
    r"compte[- ]rendu.*mail",
    r"brief.*mail",
    r"r[ée]sum[ée].*mail",
    r"courriers?.*non\s+lus?",
    r"mails?.*non\s+lus?",
    r"bo[îi]te.*mail",
    # OPNsense
    r"opnsense.*(?:sant[ée]|statut|status|[ée]tat|passerelle)",
    r"(?:sant[ée]|statut|[ée]tat).*opnsense",
    r"pare[- ]feu.*(?:sant[ée]|statut|[ée]tat)",
    r"opnsense.*bloqu",
    r"bloqu.*opnsense",
    r"logs?.*opnsense",
    r"paquets?\s+bloqu[ée]s?",
    # Proxmox
    r"inventaire.*proxmox",
    r"proxmox.*(?:vm|lxc|conteneur|[ée]tat|sant[ée])",
    r"lbgr720.*(?:[ée]tat|inventaire|vm|lxc)",
    r"backups?.*proxmox",
    r"proxmox.*backups?",
    r"sauvegardes?.*proxmox",
    r"proxmox.*sauvegardes?",
    r"sauvegardes?.*(?:ct|lxc|vm)\s*\d+",
    # Godot MMO (.246)
    r"\bcheer\b",
    r"\bacclamations?\b",
    r"\bapplaud",
    r"voter.*show",
    r"soutenir.*artiste",
    r"lia_dance",
    r"cyber\s*groove",
    r"drink_round",
    r"tourn[ée]e\s+g[ée]n[ée]rale",
    r"holo_fireworks",
    r"feux.*holograph",
    r"encore_bis",
    r"statut.*show",
    r"jauge.*hype",
    r"ambiance.*cantina",
    # CI / Git
    r"\bci\b.*godot",
    r"tests?.*headless",
    r"validation\s+ci",
    r"ci_godot_headless\.sh",
    r"git\s+status",
    r"git\s+diff",
    r"fichiers\s+modifi[ée]s",
    r"valider\s+le\s+diff",
    # Godot hooks / progression / vrm
    r"mandat.*cline",
    r"hooks?.*public",
    r"interaction.*public",
    r"hooks?.*godot",
    r"show.*godot",
    r"la\s+perle.*show",
    r"g[ée]n[èe]re\s+les\s+hooks",
    r"\bcrafting\b",
    r"\brecettes?\b.*(?:crafting|godot|mmo|prime|jeu|atelier)",
    r"(?:crafting|godot|mmo).*\brecettes?\b",
    r"\bartisanat\b.*(?:godot|mmo|prime|jeu|crafting)",
    r"loop.*jeu.*principal",
    r"feedback\s+visuel.*(?:vrm|godot|comp[ée]tence|aura|skill)",
    r"\baura\b.*(?:vrm|godot|comp[ée]tence|skill)",
    r"(?:vrm|godot).*\baura\b",
    r"avatar\s+vrm.*(?:feedback|aura|comp[ée]tence|skill\s+unlocked)",
    r"vrm.*comp[ée]tence",
    r"animation.*comp[ée]tence",
    r"skill\s+unlocked",
    r"d[ée]blocage\s+des\s+comp[ée]tences?",
    r"syst[èe]mes?\s+de\s+progression",
    r"skill\s*trees?",
    r"arbres?\s+de\s+comp[ée]tences?",
    r"m[ée]caniques?\s+de\s+progression",
]

_DIRECT_ACTION_RE = re.compile(
    r"(?i)(" + "|".join(_DIRECT_ACTION_KEYWORDS) + r")"
)


def _is_direct_action(prompt: str) -> bool:
    """Détermine si le prompt commande une action directe canonique.

    Attention aux exceptions :
    - Téléchargement Freebox sans magnet/URL -> doit aller en media_search ou talk, pas direct_action.
    - Clarification ("ce n'est pas une iso...") -> pas direct_action.
    """
    p_low = prompt.lower()
    if len(p_low.strip()) < 4:
        return False

    # Clarification explicite
    if "ce n'est pas" in p_low or "c'est pas" in p_low:
        return False

    # Cas Freebox : s'il s'agit d'une demande de téléchargement Freebox
    if "freebox" in p_low and any(w in p_low for w in ("télécharge", "telecharge", "download", "lancement", "lance", "ajoute")):
        # N'est direct_action que si un magnet ou url réel est présent
        has_magnet = bool(re.search(r"magnet:\?[^\s\"'<>]+", prompt))
        has_url = bool(re.search(r"https?://[^\s\"'<>]+\.(?:torrent|iso|zip|mkv|mp4)[^\s\"'<>]?", prompt))
        if not (has_magnet or has_url):
            return False

    # Ne pas intercepter les commandes de dev agent génériques
    if _is_dev_agent(prompt, agent=None):
        return False

    return bool(_DIRECT_ACTION_RE.search(prompt))


def _is_dev_agent(prompt: str, agent: str | None = None) -> bool:
    """Vérifie si la requête relève du rôle dev_agent."""
    if not prompt:
        return False
    p_strip = prompt.strip().lower()
    if p_strip in ("oui", "non", "ok", "annule", "bonjour", "salut", "merci"):
        return False

    # Le nom de l'agent ne suffit pas : il faut soit une route explicite "code",
    # soit un ordre de code correspondant au pattern.
    ag = (agent or "").strip().lower()
    if ag == "code":
        return True

    return bool(_DEV_AGENT_TRIGGERS_RE.search(prompt))


def _is_media_search(prompt: str) -> bool:
    """Vérifie si la requête relève d'une recherche média/torrent."""
    if not prompt or len(prompt.strip()) < 4:
        return False
    return bool(_MEDIA_SEARCH_RE.search(prompt))


def route_turn(
    prompt: str,
    *,
    agent: str | None = None,
    has_pending: bool = False,
    last_assistant: str | None = None,
    last_source: str | None = None,
) -> Route:
    """Détermine la route unique pour un tour utilisateur.

    Ordre cible (Phase 2) :
    1. Carte en attente (has_pending) :
       - Affirmation nette -> "confirm"
       - Négation nette -> "cancel"
       - Tout nouvel ordre (code, média, action directe) -> annule la carte et prend la route de cet ordre.
       - « oui » ne reconstruit plus rien depuis la prose de l'assistant (last_assistant ignoré pour armer).
    2. Sticky dev_agent (last_source == "gladys_dev_agent" sans carte en attente) :
       - Négation / salutation pure -> "talk"
       - Action directe / média explicite -> route correspondante
       - Affirmation / suivi court contextuel (ex. "ok go", "vas-y") -> "dev_agent"
    3. Action directe sur la maison (Freebox avec magnet, reboot, CT/LXC, hub .246) -> "direct_action"
    4. Recherche média (recherche de torrent/film) -> "media_search"
    5. Code (lire, éditer, tester, ruff, pytest, grep) -> "dev_agent"
    6. Parole par défaut -> "talk"
    """
    p_strip = (prompt or "").strip()
    if not p_strip:
        return "talk"

    # 1. Gestion de la carte en attente (has_pending)
    if has_pending:
        if _AFFIRMATIVE_STRICT_RE.match(p_strip):
            return "confirm"
        if _NEGATIVE_STRICT_RE.match(p_strip):
            return "cancel"

        # Si ce n'est ni oui net ni non net, on vérifie si un ordre nouveau est donné
        if _is_media_search(p_strip):
            return "media_search"
        if _is_direct_action(p_strip):
            return "direct_action"
        if _is_dev_agent(p_strip, agent=agent):
            return "dev_agent"

        # Sinon, simple causerie
        return "talk"

    # 2. Continuité sticky avec Gladys Dev Agent (évite les détournements sur "ok go" / suivi)
    if (last_source or "").strip().lower() == "gladys_dev_agent":
        if _NEGATIVE_STRICT_RE.match(p_strip) or _is_pure_greeting(p_strip):
            return "talk"
        if _is_direct_action(p_strip):
            return "direct_action"
        if _is_media_search(p_strip):
            return "media_search"
        if _AFFIRMATIVE_STRICT_RE.match(p_strip) or len(p_strip) <= 220:
            return "dev_agent"

    # Sans carte en attente ni sticky dev_agent, « oui » / affirmations ne confirment rien -> talk
    if _AFFIRMATIVE_STRICT_RE.match(p_strip) or _NEGATIVE_STRICT_RE.match(p_strip):
        return "talk"

    # 3. Action canonique directe sur la maison / LAN / hub
    if _is_direct_action(p_strip):
        return "direct_action"

    # 4. Recherche média
    if _is_media_search(p_strip):
        return "media_search"

    # 5. Code (dev_agent)
    if _is_dev_agent(p_strip, agent=agent):
        return "dev_agent"

    # 6. Parole par défaut
    return "talk"
