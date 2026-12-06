"""Tests unitaires pour le routeur d'intention unifié route_turn."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
if str(_SERVER_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_SERVER_OVERLAY))

from route_turn import route_turn


class RouteTurnTests(unittest.TestCase):
    def test_media_search_spider_man_freebox(self) -> None:
        """« trouve le dernier Spider-Man en VF et lance le téléchargement sur la freebox » -> media_search, pas une carte vide."""
        prompt = "trouve le dernier Spider-Man en VF et lance le téléchargement sur la freebox"
        route = route_turn(prompt, has_pending=False)
        self.assertEqual(route, "media_search")

    def test_oui_apres_tour_assistant_echec_ou_sans_magnet(self) -> None:
        """« oui » après un tour assistant qui est un échec ou une explication sans magnet -> talk, aucune exécution."""
        assistant_failed = "⚠️ Échec de la recherche torrent."
        route = route_turn("oui", has_pending=False, last_assistant=assistant_failed)
        self.assertEqual(route, "talk")

        assistant_explanation = "La Freebox v7 permet de télécharger des fichiers via des magnets."
        route_exp = route_turn("oui", has_pending=False, last_assistant=assistant_explanation)
        self.assertEqual(route_exp, "talk")

    def test_validation_freebox_sans_carte_et_sans_magnet(self) -> None:
        """« je valide le lancement sur la freebox » sans carte et sans magnet -> talk, pas physical_presence, pas d'injection."""
        prompt = "je valide le lancement sur la freebox"
        route = route_turn(prompt, has_pending=False)
        self.assertEqual(route, "talk")

    def test_ok_apres_proposition_travail(self) -> None:
        """« ok » après une proposition de travail substantielle -> talk, pas le court-circuit."""
        last_asst = "Je peux structurer le plan d'action pour le studio et lancer les travaux."
        route = route_turn("ok", has_pending=False, last_assistant=last_asst)
        self.assertEqual(route, "talk")

    def test_code_dev_agent(self) -> None:
        """« lis le fichier route_turn.py » -> dev_agent."""
        route = route_turn("lis le fichier route_turn.py", has_pending=False)
        self.assertEqual(route, "dev_agent")

    def test_bonjour_avec_agent_gladys(self) -> None:
        """« bonjour » avec agent UI = gladys -> talk, pas dev_agent."""
        route = route_turn("bonjour", agent="gladys", has_pending=False)
        self.assertEqual(route, "talk")

        route_dev = route_turn("salut", agent="dev", has_pending=False)
        self.assertEqual(route_dev, "talk")

        route_cline = route_turn("bonjour", agent="cline", has_pending=False)
        self.assertEqual(route_cline, "talk")

    def test_agent_code_route_code(self) -> None:
        """Agent UI = code prend dev_agent s'il y a une demande de code ou prompt non vide non salutation."""
        route = route_turn("peux-tu inspecter ce problème ?", agent="code", has_pending=False)
        self.assertEqual(route, "dev_agent")

    def test_carte_armee_transitions(self) -> None:
        """Carte armée + « oui » -> confirm. Carte armée + « non » -> cancel. Carte armée + nouvel ordre de code -> dev_agent."""
        # Confirm
        self.assertEqual(route_turn("oui", has_pending=True), "confirm")
        self.assertEqual(route_turn("oui s'il te plaît", has_pending=True), "confirm")
        self.assertEqual(route_turn("go", has_pending=True), "confirm")
        self.assertEqual(route_turn("vas-y", has_pending=True), "confirm")

        # Cancel
        self.assertEqual(route_turn("non", has_pending=True), "cancel")
        self.assertEqual(route_turn("annule", has_pending=True), "cancel")
        self.assertEqual(route_turn("stop", has_pending=True), "cancel")

        # Nouvel ordre de code alors qu'une carte était armée -> dev_agent
        self.assertEqual(route_turn("lis le fichier route_turn.py", has_pending=True), "dev_agent")

        # Nouvel ordre média alors qu'une carte était armée -> media_search
        self.assertEqual(route_turn("cherche le torrent de gladiateur 2", has_pending=True), "media_search")

    def test_direct_action_avec_magnet(self) -> None:
        """Ordre avec magnet réel -> direct_action."""
        prompt = "lance le téléchargement sur la freebox magnet:?xt=urn:btih:59048719E8B0982D78C67A005DED0868E0BBB49C"
        route = route_turn(prompt, has_pending=False)
        self.assertEqual(route, "direct_action")

    def test_direct_action_effets_maison(self) -> None:
        """Effets maison réels (cheer, adguard, proxmox) -> direct_action."""
        self.assertEqual(route_turn("Peux-tu envoyer un cheer sur le show de La Perle ?", has_pending=False), "direct_action")
        self.assertEqual(route_turn("Consulte les requêtes bloquées sur AdGuard", has_pending=False), "direct_action")
        self.assertEqual(route_turn("Fais l'inventaire Proxmox des conteneurs", has_pending=False), "direct_action")

    def test_reboot_freebox_direct_action(self) -> None:
        """Redémarrage freebox -> direct_action."""
        self.assertEqual(route_turn("redémarre la freebox", has_pending=False), "direct_action")

    def test_no_false_positive_substrings_and_generic_words(self) -> None:
        """Évite les faux positifs direct_action sur sous-chaînes ('Laura'->'aura') ou mots génériques ('recette', 'avatar VRM')."""
        prompts_talk = [
            "tu peux me preparer un CV pour Laura ?",
            "il aura fini demain matin, on en reparle",
            "peux-tu me donner une recette de crêpes rapide ?",
            "crée-moi un nouvel avatar VRM cyberpunk pour la boutique",
            "la restauration du serveur s'est bien passée",
        ]
        for p in prompts_talk:
            self.assertEqual(route_turn(p, has_pending=False), "talk", msg=f"Faux positif direct_action pour: {p!r}")

    def test_windows_path_routes_to_dev_agent_never_direct_action(self) -> None:
        """Un chemin Windows (C:\\Users\\...) route vers Gladys outillée (dev_agent), jamais direct_action."""
        prompt = r"tu peux regarder les documents ici (C:\Users\sdesh\Documents\Laura) et me preparer un CV pour Laura ?"
        self.assertEqual(route_turn(prompt, has_pending=False), "dev_agent")

    def test_sticky_dev_agent_continuation_and_exits(self) -> None:
        """Un suivi comme 'ok go' reste sur dev_agent si last_source=='gladys_dev_agent', mais sort sur refus/salutation."""
        self.assertEqual(route_turn("ok go", has_pending=False, last_source="gladys_dev_agent"), "dev_agent")
        self.assertEqual(route_turn("vas-y", has_pending=False, last_source="gladys_dev_agent"), "dev_agent")
        self.assertEqual(route_turn("fais plutôt avec wan vace", has_pending=False, last_source="gladys_dev_agent"), "dev_agent")
        self.assertEqual(route_turn("non merci", has_pending=False, last_source="gladys_dev_agent"), "talk")
        self.assertEqual(route_turn("bonjour", has_pending=False, last_source="gladys_dev_agent"), "talk")
        self.assertEqual(route_turn("ok go", has_pending=False, last_source=None), "talk")
        self.assertEqual(route_turn("ok go", has_pending=False, last_source="llm_chat"), "talk")

    def test_video_to_video_routes_to_dev_agent(self) -> None:
        """Les requêtes vidéo vers vidéo / Wan VACE / ComfyUI routent vers dev_agent."""
        self.assertEqual(
            route_turn(r"en video vers video ? ce clip (O:\clip.mp4), c'est possible ?", has_pending=False),
            "dev_agent",
        )
        self.assertEqual(
            route_turn("Peux-tu lancer ce workflow video-to-video sur ComfyUI ?", has_pending=False),
            "dev_agent",
        )


if __name__ == "__main__":
    unittest.main()
