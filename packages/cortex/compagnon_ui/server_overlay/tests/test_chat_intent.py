"""Tests — chat_intent (identité / causerie / audit)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_OVERLAY = Path(__file__).resolve().parents[1]
if str(_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_OVERLAY))

import chat_intent as ci  # noqa: E402


class ChatIntentTests(unittest.TestCase):
    def test_identity_true(self) -> None:
        for p in (
            "Bonjour, tu peux me dire quoi sur toi.",
            "dis moi quelque chose d interessant sur toi",
            "qui es-tu ?",
            "parle-moi de toi",
            "présente-toi",
            "raconte-moi quelque chose d'intéressant",
            "c'est quoi Gladys ?",
            "qui est Gladys ?",
            "tu connais Gladys ?",
            "parle-moi de Gladys",
            "qui est Lia ?",
        ):
            self.assertTrue(ci.is_companion_chat(p), p)

    def test_exploratory_true(self) -> None:
        for p in (
            "pour le moment je voudrai Chatter, échanger, confondre",
            "discutons maturité et MMORPG",
            "on peut brainstormer l'écosystème LBG",
            "discutons comme entre collègues ou amis au sujet du projet",
            "ce qui me frustre c'est le manque de fluidité",
        ):
            self.assertTrue(ci.is_companion_chat(p), p)
            self.assertTrue(ci.wants_exploratory_chat(p), p)

    def test_greeting_causerie(self) -> None:
        for p in (
            "Bonjour, comment ça va aujourd'hui ?",
            "salut",
            "bien merci, et toi ?",
            "ça va ?",
        ):
            self.assertTrue(ci.is_greeting_chat(p), p)
            self.assertTrue(ci.is_companion_chat(p), p)
            self.assertTrue(ci.wants_sticky_causerie(p), p)

    def test_colleague_open_a2(self) -> None:
        import router_prompts as rp  # noqa: E402

        for p in (
            "Discutons comme collègues du projet",
            "discutons comme entre collègues",
            "on peut discuter comme collègues du projet ?",
        ):
            self.assertTrue(ci.is_colleague_open(p), p)
            reply = rp.colleague_open_reply(p)
            self.assertIsNotNone(reply, p)
            self.assertRegex(reply or "", r"(?i)avis")
            self.assertNotRegex(
                reply or "",
                r"(?i)pr[ée]occupe|t['\u2019]?am[èe]ne|quel point",
            )
        # Avec sujet / frustration → laisser le LLM (V6), pas le fixed
        self.assertFalse(
            ci.is_colleague_open(
                "Discutons comme collègues du projet — qu'est-ce qui te frustre le plus sur O1 ?"
            )
        )
        self.assertIsNone(
            rp.colleague_open_reply(
                "Discutons comme collègues — qu'est-ce qui te frustre sur O1 ?"
            )
        )

    def test_plan_delivery_intent(self) -> None:
        self.assertTrue(
            ci.wants_plan_delivery(
                "tu pourrais préparer le plan d'action pour le soumettre au studio, "
                "et commencer à travailler dessus ?"
            )
        )
        self.assertTrue(ci.is_go_ahead("allons y"))
        self.assertTrue(ci.is_go_ahead("Allons-y."))
        ctx = [
            {
                "role": "user",
                "content": "prépare le plan d'action pour le studio et commence",
            },
            {"role": "assistant", "content": "Je peux structurer…"},
        ]
        self.assertTrue(ci.has_pending_work(ctx))
        self.assertTrue(ci.wants_deliverable_turn("allons y", ctx))
        self.assertFalse(ci.wants_deliverable_turn("allons y", None))

    def test_ops_false(self) -> None:
        for p in (
            "team: status campus",
            "dis moi le status pilot",
            "qui es-tu et status team",
            "smoke lan",
            "tu pourrais faire un auto audit ?",
        ):
            self.assertFalse(ci.is_companion_chat(p), p)

    def test_design_brainstorm_barrier(self) -> None:
        """1.1 — zone d'entraînement / lore = causerie ; impératif ops = hors barrrière."""
        t5 = (
            "pour moi l'environnement jeu doit rester une zone d'entraînement "
            "des personas, pas un dump ops"
        )
        self.assertTrue(ci.is_design_brainstorm(t5), t5)
        self.assertTrue(ci.is_companion_chat(t5), t5)
        self.assertTrue(ci.wants_exploratory_chat(t5), t5)
        self.assertTrue(ci.wants_sticky_causerie(t5))

        for p in (
            "on parle lore Scrapaltai et feeling présence",
            "l'incarnation des joueurs IA dans Lost Heaven",
            "gameplay de la zone d'entraînement",
        ):
            self.assertTrue(ci.is_design_brainstorm(p), p)
            self.assertTrue(ci.is_companion_chat(p), p)

        # Handoff bureau/Team d'un plan factions ≠ ops
        handoff = (
            "répartition des factions sur scrapaltai, deux villes (POI) pour PNJ ; "
            "prepaprer un plan et le soumettre au bureau/Team"
        )
        self.assertTrue(ci.wants_plan_delivery(handoff), handoff)
        self.assertTrue(ci.is_design_brainstorm(handoff), handoff)

        # Impératif / override ops → pas de brainstorm « pur »
        for p in (
            "déploie la zone d'entraînement sur le hub",
            "zone d'entraînement : status campus",
            "vérifie l'IP du serveur pour la zone d'entraînement",
            "fais un diagnostic zone d'entraînement",
        ):
            self.assertFalse(ci.is_design_brainstorm(p), p)
            self.assertFalse(ci.is_companion_chat(p), p)

    def test_causerie_lab_nudge(self) -> None:
        import router_prompts as rp  # noqa: E402

        nudge = rp.causerie_lab_nudge(
            "discutons comme entre collègues du projet", lab=True
        )
        # A2 : invite collègue → nudge C2 (avis), sinon « avance le fil »
        self.assertTrue(
            "collègue c2" in nudge.lower() or "avance le fil" in nudge.lower(),
            nudge,
        )
        self.assertIn("avis", nudge.lower())
        self.assertEqual(rp.causerie_lab_nudge("discutons", lab=False), "")
        self.assertEqual(rp.causerie_lab_nudge("smoke lan", lab=True), "")
        # Fil sticky avec sujet → nudge générique avance le fil
        sticky_nudge = rp.causerie_lab_nudge(
            "tu inventes ou tu as investigué ?",
            lab=True,
            short_ctx=[
                {"role": "user", "content": "discutons comme collègues du projet LBG"},
                {"role": "assistant", "content": "Mon avis : …"},
            ],
        )
        self.assertIn("avance le fil", sticky_nudge.lower())
        # Sticky : follow-up sans mot-clé, mais fil causerie
        ctx = [
            {"role": "user", "content": "discutons comme collègues du projet LBG"},
            {"role": "assistant", "content": "Mon avis : …"},
        ]
        self.assertTrue(
            rp.wants_lab_causerie_prompt("tu inventes ou tu as investigué ?", short_ctx=ctx)
        )
        self.assertTrue(
            rp.wants_lab_causerie_prompt(
                "tu te sens prêt pour m'aider à faire évoluer tout ça ?", short_ctx=ctx
            )
        )
        self.assertFalse(
            rp.wants_lab_causerie_prompt("team: status campus", short_ctx=ctx)
        )
        causerie = rp.resolve_lab_system_prompt(
            "discutons comme entre collègues du projet"
        )
        self.assertIn("avis", causerie.lower())
        self.assertIn("hypoth", causerie.lower())
        self.assertEqual(rp.lab_short_ctx_cap(), 6)

    def test_d65_short_social_and_plan_nudge(self) -> None:
        import router_prompts as rp  # noqa: E402

        # A1 — greeting chaud, pas ops
        greet = rp.short_social_reply("Bonjour, comment ça va aujourd'hui ?")
        self.assertIsNotNone(greet)
        self.assertNotRegex(greet or "", r"(?i)agir|dry-run|\.143|deploy")
        self.assertIn("écoute", (greet or "").lower())

        # A3 — allons-y après demande de plan → pas de short_social
        work_ctx = [
            {
                "role": "user",
                "content": "prépare le plan d'action pour le soumettre au studio",
            },
            {"role": "assistant", "content": "Je peux structurer…"},
        ]
        self.assertIsNone(rp.short_social_reply("allons y", short_ctx=work_ctx))
        # Sans contexte : short_social OK
        alone = rp.short_social_reply("allons y", short_ctx=None)
        self.assertEqual(alone, "Allons-y. Je te suis.")

        # A4 — nudge livrable
        pn = rp.plan_delivery_nudge(
            "tu pourrais préparer le plan d'action pour le soumettre au studio",
            lab=True,
        )
        self.assertIn("livrable", pn.lower())
        self.assertIn("markdown", pn.lower())
        self.assertEqual(
            rp.plan_delivery_nudge("allons y", lab=True, short_ctx=work_ctx).lower().count(
                "livrable"
            ),
            1,
        )
        self.assertEqual(rp.plan_delivery_nudge("allons y", lab=True, short_ctx=None), "")
        self.assertEqual(rp.plan_delivery_nudge("prépare un plan", lab=False), "")

    def test_openclaw_not_on_causerie_evoluer(self) -> None:
        import openclaw_markers as oc  # noqa: E402

        self.assertFalse(
            oc.prompt_has_openclaw_substrings(
                "tu te sens prêt pour m'aider à faire évoluer tout ça ?"
            )
        )
        self.assertFalse(
            oc.prompt_has_openclaw_substrings("que pense tu du rôle de Lyra ?")
        )
        self.assertTrue(oc.prompt_has_openclaw_substrings("lance openclaw repair"))
        self.assertTrue(oc.prompt_has_openclaw_substrings("auto-évolution du module"))

    def test_team_routing_campus_concept(self) -> None:
        import team_routing as tr  # noqa: E402

        self.assertFalse(
            tr.should_route_to_team(
                prompt="pour toi, qu'est ce que le campus lbg",
                intent_v2={"intent": "conversation", "confidence": 0.9},
                enabled=True,
            )
        )
        self.assertTrue(
            tr.should_route_to_team(
                prompt="status campus",
                intent_v2={"intent": "devops_request", "confidence": 0.9},
                enabled=True,
            )
        )


    def test_studio_audit(self) -> None:
        self.assertTrue(ci.wants_studio_team_audit("audit Team, studio pour l'état actuel"))
        self.assertTrue(ci.wants_broad_audit("tu pourrais faire un auto audit ?"))
        self.assertFalse(ci.wants_ollama_only_audit("audit Team studio"))
        self.assertTrue(ci.wants_ollama_only_audit("audit Ollama .110 .111"))

    def test_lab_route_profile_l1_l2(self) -> None:
        import router_prompts as rp  # noqa: E402

        self.assertEqual(rp.lab_route_profile("salut"), "fast")
        self.assertEqual(rp.lab_route_tier("fast"), "light")
        self.assertEqual(rp.lab_route_tier("code"), "heavy")
        # Agir / média → code heavy
        pref = rp.lab_preferred_model("ouvre Agir dry-run sur le poste")
        self.assertIn("12b", pref.lower())
        self.assertEqual(rp.lab_route_profile("ouvre Agir dry-run sur le poste"), "code")

    def test_infra_ops_route_heavy(self) -> None:
        import router_prompts as rp  # noqa: E402

        for p in (
            "tu pourrais mettre en service un serveurs DNS sur ton Infra (Gladys) ?",
            "déploie un conteneur lxc sur le proxmox",
            "installer un serveur dnsmasq sur le réseau local",
            "peux-tu configurer le serveur adguard ?",
        ):
            self.assertTrue(rp.wants_lab_quality_route(p), p)
            self.assertEqual(rp.lab_route_profile(p), "code", p)
            self.assertEqual(rp.lab_route_tier(rp.lab_route_profile(p)), "heavy", p)
            pref = rp.lab_preferred_model(p)
            self.assertTrue(
                "12b" in pref.lower() or "14b" in pref.lower() or "coder" in pref.lower(),
                f"Modèle inattendu (devrait être heavy): {pref}",
            )

    def test_clean_meta_leak(self) -> None:
        import character_layer as cl  # noqa: E402

        dirty = (
            "Voici une proposition de réponse, respectant strictement la structure et le ton définis précédemment : "
            "**Dials d'expression :** - politesse → poli (0.75) - humour → léger (0.25) "
            "**Consigne :** Réponses courtes, reste net et poli. "
            "**Formules signature :** « À votre service. » "
            "**Réponse finale :** « Voyons la suite ensemble. »"
        )
        cleaned = cl.clean_meta_leak(dirty)
        self.assertEqual(cleaned, "Voyons la suite ensemble.")

    def test_ollama_audit_model_available(self) -> None:
        import ollama_audit as oa  # noqa: E402

        installed = {
            "lbg-compagnon-e4b-v1:latest",
            "huihui_ai/gemma-4-abliterated:12b-qat",
            "huihui_ai/qwen3.5-abliterated:2b",
        }
        # Doit matcher sans le tag :latest implicite
        self.assertTrue(oa.model_available("lbg-compagnon-e4b-v1", installed))
        self.assertTrue(oa.model_available("lbg-compagnon-e4b-v1:latest", installed))
        # Alias 12b ↔ 12b-qat
        self.assertTrue(oa.model_available("huihui_ai/gemma-4-abliterated:12b", installed))
        self.assertTrue(oa.model_available("huihui_ai/gemma-4-abliterated:12b-qat", installed))
        # Modèle absent
        self.assertFalse(oa.model_available("unknown-model:latest", installed))

    def test_media_refusal_and_anti_divagation(self) -> None:
        import router_prompts as rp  # noqa: E402

        prompt = "tu peux me trouver ou télécharger le dernier Spiderman en torrent ?"
        self.assertTrue(rp._MEDIA_CUE_RE.search(prompt))
        nudge = rp.media_lab_action_nudge(prompt, lab=True)
        self.assertIn("Refuse SOBREMENT", nudge)
        self.assertIn("INTERDICTION FORMELLE", nudge)

        # Simulation d'une hallucination LLM avec posture prétentieuse / méta-analyse
        bad_reply = (
            "C'est une excellente question pour tester la rigueur opérationnelle. "
            "Je ne te propose pas de riper un Spiderman existant via un torrent pirate. "
            "Action L2 : vérifie si le pack studio_brain_v1 est prêt pour monter un film."
        )
        reshaped = rp.reshape_media_lab_reply(prompt, bad_reply, lab=True)
        self.assertIsNotNone(reshaped)
        self.assertIn("Je ne télécharge pas de torrents", reshaped)
        self.assertNotIn("rigueur opérationnelle", reshaped)
        self.assertNotIn("Caravane marchande", reshaped)


if __name__ == "__main__":
    unittest.main()
