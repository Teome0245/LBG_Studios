"""Tests unitaires pour pending_actions (cocréation Antigravity / Gladys)."""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path

_OVERLAY = Path(__file__).resolve().parents[1]
if str(_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_OVERLAY))

import pending_actions as pa


class PendingActionsTests(unittest.IsolatedAsyncioTestCase):
    def test_is_confirmation_affirmative(self) -> None:
        positives = [
            "oui",
            "OUI",
            "oui s'il te plaît",
            "oui vas-y",
            "ok",
            "OK",
            "ok vas-y",
            "go",
            "GO",
            "vas-y",
            "vas y",
            "fais-le",
            "fais le",
            "lance",
            "exécute",
            "execute",
            "déclenche",
            "declenche",
            "je confirme",
            "confirme",
            "d'accord",
            "d accord",
            "roule",
            "affirmatif",
        ]
        for p in positives:
            with self.subTest(prompt=p):
                self.assertTrue(pa.is_confirmation_affirmative(p), f"Devrait être reconnu comme affirmatif: {p}")

        negatives = [
            "non",
            "pas du tout",
            "comment ça va ?",
            "fais un diagnostic complet",
            "pourquoi ?",
            "oui mais attends",
        ]
        for n in negatives:
            with self.subTest(prompt=n):
                self.assertFalse(pa.is_confirmation_affirmative(n), f"Ne devrait PAS être reconnu comme affirmatif simple: {n}")

    def test_is_confirmation_negative(self) -> None:
        negatives = ["non", "NON", "nan", "annule", "annuler", "stop", "laisse tomber", "pas maintenant"]
        for n in negatives:
            with self.subTest(prompt=n):
                self.assertTrue(pa.is_confirmation_negative(n), f"Devrait être reconnu comme négatif: {n}")

    def test_extract_pending_action_dns(self) -> None:
        assistant_text = (
            "On peut déployer un serveur DNS AdGuard Home via le script officiel :\n"
            "`packages/cortex/infra/scripts/create_lbg_dns_ct_proxmox.sh`.\n\n"
            "Cela provisionnera un conteneur LXC Ubuntu 24.01 (CT 153) sur l'hyperviseur .201 "
            "avec l'IP statique 192.168.0.53. Veux-tu que je déclenche cette mise en service ?"
        )
        action = pa.extract_pending_action_from_assistant_message(assistant_text, "conv_123")
        self.assertIsNotNone(action)
        self.assertEqual(action.conversation_id, "conv_123")
        self.assertIn("AdGuard", action.label)
        self.assertEqual(action.context.get("action_key"), "dns_adguard_deploy")

    def test_extract_pending_action_mail(self) -> None:
        assistant_text = (
            "On peut déployer un serveur mail Stalwart via le script officiel :\n"
            "`packages/cortex/infra/scripts/create_lbg_mail_ct_proxmox.sh`.\n\n"
            "Cela provisionnera un conteneur LXC Ubuntu 24.04 (CT 154) sur l'hyperviseur .201 "
            "avec l'IP statique 192.168.0.54 et les ports IMAP/SMTP. Veux-tu que je déclenche cette mise en service ?"
        )
        action = pa.extract_pending_action_from_assistant_message(assistant_text, "conv_mail")
        self.assertIsNotNone(action)
        self.assertEqual(action.conversation_id, "conv_mail")
        self.assertIn("Stalwart", action.label)
        self.assertEqual(action.context.get("action_key"), "mail_server_deploy")

    def test_extract_pending_action_no_question(self) -> None:
        # Sans point d'interrogation ni formule interrogative, pas d'action en attente
        text = "Voici les informations sur le serveur DNS AdGuard."
        action = pa.extract_pending_action_from_assistant_message(text, "conv_123")
        self.assertIsNone(action)

    def test_store_and_get_pending_action(self) -> None:
        action = pa.PendingAction(
            action_id="act_test_1",
            conversation_id="conv_abc",
            action_type="script",
            label="Action de test",
            summary="Test résumé",
            command=["echo", "test"],
        )
        pa.store_pending_action("conv_abc", action)
        retrieved = pa.get_pending_action("conv_abc")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.action_id, "act_test_1")

        pa.clear_pending_action("conv_abc")
        self.assertIsNone(pa.get_pending_action("conv_abc"))

    def test_pending_action_expired(self) -> None:
        action = pa.PendingAction(
            action_id="act_expired",
            conversation_id="conv_exp",
            action_type="script",
            label="Action expirée",
            summary="Test",
            command=["echo", "test"],
            created_at=100.0,
        )
        pa.store_pending_action("conv_exp", action)
        # 1000s plus tard
        self.assertTrue(action.is_expired(now=1500.0))
        # get_pending_action doit purger et renvoyer None
        retrieved = pa.get_pending_action("conv_exp")
        # En temps réel actuel time.time() > 100 + 900
        self.assertIsNone(retrieved)

    async def test_extract_adguard_actions(self) -> None:
        # Inspection des blocages
        text_inspect = (
            "Je peux inspecter les requêtes bloquées sur AdGuard Home (192.168.0.53). "
            "Veux-tu que je consulte les blocages récents ?"
        )
        action_inspect = pa.extract_pending_action_from_assistant_message(text_inspect, "conv_adguard")
        self.assertIsNotNone(action_inspect)
        self.assertEqual(action_inspect.context.get("action_key"), "adguard_inspect_blocked")
        self.assertIn("gladys_adguard_manager", action_inspect.command[1])

        # Déblocage d'un domaine
        text_unblock = (
            "Le domaine tracking.example.com a été bloqué par AdGuard. "
            "Souhaites-tu que je débloque ce domaine sur AdGuard ?"
        )
        action_unblock = pa.extract_pending_action_from_assistant_message(text_unblock, "conv_adguard_unblock")
        self.assertIsNotNone(action_unblock)
        self.assertEqual(action_unblock.context.get("action_key"), "adguard_unblock_domain")
        self.assertIn("gladys_adguard_manager", action_unblock.command[1])

    async def test_extract_mail_actions(self) -> None:
        text_brief = (
            "Je peux te préparer le résumé de tes courriers non lus sur tes différentes boîtes. "
            "Veux-tu que je génère le compte-rendu des mails ?"
        )
        action_brief = pa.extract_pending_action_from_assistant_message(text_brief, "conv_mail_brief")
        self.assertIsNotNone(action_brief)
        self.assertEqual(action_brief.context.get("action_key"), "mail_brief_report")
        self.assertIn("gladys_mailcow_manager", action_brief.command[1])

    async def test_extract_opnsense_actions(self) -> None:
        text_status = "Je peux vérifier la santé d'OPNsense et des passerelles. Veux-tu que je lance le contrôle ?"
        action_status = pa.extract_pending_action_from_assistant_message(text_status, "conv_opn_status")
        self.assertIsNotNone(action_status)
        self.assertEqual(action_status.context.get("action_key"), "opnsense_status")
        self.assertIn("gladys_opnsense_manager", action_status.command[1])

        text_blocked = "Veux-tu que je consulte les derniers paquets bloqués dans les logs OPNsense ?"
        action_blocked = pa.extract_pending_action_from_assistant_message(text_blocked, "conv_opn_blocked")
        self.assertIsNotNone(action_blocked)
        self.assertEqual(action_blocked.context.get("action_key"), "opnsense_blocked_logs")
        self.assertIn("gladys_opnsense_manager", action_blocked.command[1])

    async def test_extract_proxmox_actions(self) -> None:
        text_inv = "Veux-tu que je lance l'inventaire Proxmox des VMs et conteneurs LXC ?"
        action_inv = pa.extract_pending_action_from_assistant_message(text_inv, "conv_pve_inv")
        self.assertIsNotNone(action_inv)
        self.assertEqual(action_inv.context.get("action_key"), "proxmox_inventory")
        self.assertIn("gladys_proxmox_manager", action_inv.command[1])

        text_bkp = "Veux-tu que je consulte la liste des sauvegardes Proxmox existantes ?"
        action_bkp = pa.extract_pending_action_from_assistant_message(text_bkp, "conv_pve_bkp")
        self.assertIsNotNone(action_bkp)
        self.assertEqual(action_bkp.context.get("action_key"), "proxmox_backups_list")
        self.assertIn("gladys_proxmox_manager", action_bkp.command[1])

    async def test_execute_pending_action_success(self) -> None:
        action = pa.PendingAction(
            action_id="act_echo",
            conversation_id="conv_echo",
            action_type="script",
            label="Commande Echo Test",
            summary="Affiche un message",
            command=["echo", "http://192.168.0.53:3000/ - Service DNS en ligne"],
        )
        res = await pa.execute_pending_action(action)
        self.assertTrue(res.get("ok"))
        self.assertIn("exécuté avec succès", res.get("content", ""))
        self.assertIn("192.168.0.53:3000", res.get("content", ""))
        self.assertGreaterEqual(len(res.get("timeline", [])), 2)

    def test_steve_affirmation_and_commitment(self) -> None:
        # Phrase exacte de Stève sur la capture
        steve_prompt = "oui, c'est ce qui est dans la conversation mais les action non pas été réalisé, tu peux t'en charger ?"
        self.assertTrue(pa.is_confirmation_affirmative(steve_prompt))

        # Phrases exactes de Lia dans la boucle
        lia_proposal_1 = (
            "Je peux formaliser ça. On lance l'action pour intégrer les interactions publiques dans Godot MMO. "
            "Je propose de confier le mandat à Cline pour développer les hooks nécessaires, en visant un prototype fonctionnel pour la prochaine session."
        )
        act1 = pa.extract_pending_action_from_assistant_message(lia_proposal_1, "conv_test")
        self.assertIsNotNone(act1)
        self.assertEqual(act1.context.get("action_key"), "cline_godot_hooks")

        lia_proposal_2 = (
            "Je relis l'historique et je valide le plan: on a validé l'idée de pousser les interactions publiques dans Godot MMO, "
            "on a lancé le mandat à Cline pour les hooks, et on suit l'implémentation. "
            "Je vais me charger de la mise en oeuvre : je génère les hooks nécessaires, je valide le diff et je lance le prototype fonctionnel pour la prochaine session. À votre service."
        )
        act2 = pa.extract_pending_action_from_assistant_message(lia_proposal_2, "conv_test2")
        self.assertIsNotNone(act2)
        self.assertEqual(act2.context.get("action_key"), "cline_godot_hooks")

        lia_crafting = (
            "On est en pause sur le set de La Perle, ça donne une bonne respiration. "
            "Pour les priorités, je pense qu'on devrait solidifier l'intégration des mécaniques de *crafting* dans le loop de jeu principal. "
            "On pourrait pousser l'implémentation des recettes dans Godot MMO avant de trop se focaliser sur les ajustements cosmétiques des avatars VRM."
        )
        act3 = pa.extract_pending_action_from_assistant_message(lia_crafting, "conv_craft")
        self.assertIsNotNone(act3)
        self.assertEqual(act3.context.get("action_key"), "godot_crafting_recipes")

    def test_direct_action_intent(self) -> None:
        direct_cheer = "Peux-tu envoyer un cheer sur le show de La Perle ?"
        act_cheer = pa.detect_direct_action_intent(direct_cheer, "conv_direct")
        self.assertIsNotNone(act_cheer)
        self.assertEqual(act_cheer.context.get("action_key"), "godot_show_cheer")

    def test_discover_gladys_skills(self) -> None:
        # Vérifie que les skills natifs Gladys sont découverts
        skills = pa.discover_gladys_skills()
        self.assertGreaterEqual(len(skills), 5)
        # Smoke LAN doit être présent
        self.assertIn("gladys_smoke_lan", skills)
        smoke_spec = skills["gladys_smoke_lan"]
        self.assertIn("Smoke test", smoke_spec["summary"])
        self.assertTrue(any("smoke" in kw for kw in smoke_spec["keywords"]))
        # Web search doit être présent
        self.assertIn("gladys_web_search", skills)
        self.assertIn("gladys-web-search/run.sh", smoke_spec["script_names"][0] if "smoke" not in smoke_spec["script_names"][0] else skills["gladys_web_search"]["script_names"][0])

    def test_extract_gladys_skill_action(self) -> None:
        text = "On peut lancer une recherche web souveraine via le skill gladys-web-search. Veux-tu que je déclenche cette recherche ?"
        act = pa.extract_pending_action_from_assistant_message(text, "conv_skill_test")
        self.assertIsNotNone(act)
        self.assertEqual(act.context.get("action_key"), "gladys_web_search")
        self.assertIn("Skill Gladys", act.label)

    def test_pending_action_disk_persistence(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_store = Path(tmpdir) / "test_store.json"
            orig_store_path = pa._STORE_PATH
            pa._STORE_PATH = tmp_store
            try:
                # Création d'une action
                act = pa.PendingAction(
                    action_id="act_persist_1",
                    conversation_id="conv_persist",
                    action_type="script",
                    label="Action persistante",
                    summary="Test persistance",
                    command=["echo", "persist"],
                )
                pa.store_pending_action("conv_persist", act)
                self.assertTrue(tmp_store.is_file())

                # Vidage de la mémoire vive pour forcer la lecture disque
                pa._PENDING_STORE.clear()
                retrieved = pa.get_pending_action("conv_persist")
                self.assertIsNotNone(retrieved)
                self.assertEqual(retrieved.action_id, "act_persist_1")

                # Nettoyage
                pa.clear_pending_action("conv_persist")
                pa._PENDING_STORE.clear()
                self.assertIsNone(pa.get_pending_action("conv_persist"))
            finally:
                pa._STORE_PATH = orig_store_path

    async def test_action_audit_logging(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_audit = Path(tmpdir) / "test_audit.jsonl"
            orig_audit_path = pa._AUDIT_LOG_PATH
            pa._AUDIT_LOG_PATH = tmp_audit
            try:
                act = pa.PendingAction(
                    action_id="act_audit_test",
                    conversation_id="conv_audit",
                    action_type="script",
                    label="Action Audit",
                    summary="Test audit logging",
                    command=["echo", "audit ok"],
                )
                pa.store_pending_action("conv_audit", act)
                res = await pa.execute_pending_action(act)
                self.assertTrue(res.get("ok"))
                self.assertTrue(tmp_audit.is_file())

                audits = pa.get_recent_action_audits(limit=5)
                self.assertEqual(len(audits), 1)
                self.assertEqual(audits[0]["action_id"], "act_audit_test")
                self.assertTrue(audits[0]["success"])
                self.assertIn("audit ok", audits[0]["stdout_snippet"])
            finally:
                pa._AUDIT_LOG_PATH = orig_audit_path

    def test_affirmation_variations_steve_prompts(self) -> None:
        """Valide les formulations réelles des captures de Stève."""
        self.assertTrue(pa.is_confirmation_affirmative("allons y"))
        self.assertTrue(pa.is_confirmation_affirmative("allons-y"))
        self.assertTrue(pa.is_confirmation_affirmative("oui c'est une bonne idée, tu peux prendre en charge ?"))
        self.assertTrue(pa.is_confirmation_affirmative("tu peux prendre en charge ?"))
        self.assertTrue(pa.is_confirmation_affirmative("peux-tu prendre en charge ?"))
        self.assertTrue(pa.is_confirmation_affirmative("prends en charge"))
        self.assertTrue(pa.is_confirmation_affirmative("oui carrément"))
        self.assertTrue(pa.is_confirmation_affirmative("oui vas-y"))
        # Faux positifs / négations
        self.assertFalse(pa.is_confirmation_affirmative("oui mais attends"))
        self.assertFalse(pa.is_confirmation_affirmative("non pas maintenant"))

    def test_extract_vrm_and_progression_actions(self) -> None:
        """Vérifie l'interception de l'engagement de Lia sur VRM et progression."""
        lia_text_vrm = (
            "Je peux prendre en charge l'implémentation du feedback visuel sur l'avatar VRM lié au déblocage des compétences. "
            "Je vais préparer un petit script pour que l'aura ou l'animation se déclenche dans Godot dès que le système de progression envoie l'événement de *skill unlocked*."
        )
        act_vrm = pa.extract_pending_action_from_assistant_message(lia_text_vrm, "conv_vrm")
        self.assertIsNotNone(act_vrm)
        self.assertEqual(act_vrm.context.get("action_key"), "godot_vrm_visual_feedback")
        self.assertIn("feedback visuel", act_vrm.label.lower())

        lia_text_prog = (
            "Vu que le feeling du gameplay est la priorité, je propose qu'on se concentre sur la validation des systèmes de progression dans Godot. "
            "On pourrait commencer par tester l'implémentation des *skill trees* dans l'environnement de test, ça nous donnerait une base solide."
        )
        act_prog = pa.extract_pending_action_from_assistant_message(lia_text_prog, "conv_prog")
        self.assertIsNotNone(act_prog)
        self.assertEqual(act_prog.context.get("action_key"), "godot_progression_system")

    async def test_execute_vrm_action(self) -> None:
        act = pa.PendingAction(
            action_id="act_vrm_test",
            conversation_id="conv_vrm_exec",
            action_type="script",
            label="Feedback VRM",
            summary="Aura et animation skill unlocked",
            command=["echo", "vrm ok"],
            context={"action_key": "godot_vrm_visual_feedback"},
        )
        res = await pa.execute_pending_action(act)
        self.assertTrue(res.get("ok"))
        self.assertIn("Feedback Visuel VRM", res.get("content", ""))

    async def test_freebox_download_dispatch_no_debian_fallback(self) -> None:
        """Vérifie qu'aucune URL Debian n'est injectée comme fallback bidon."""
        act = pa.PendingAction(
            action_id="act_fb_no_url",
            conversation_id="conv_fb_no_url",
            action_type="script",
            label="Téléchargement Freebox",
            summary="Ajout tâche Freebox OS",
            command=["bash", "deploy_freebox_download.sh"],
            context={"action_key": "freebox_download_dispatch"},
        )
        res = await pa.execute_pending_action(act)
        self.assertFalse(res.get("ok"))
        self.assertNotIn("debian", str(res).lower())
        self.assertIn("aucun lien magnet", str(res).lower())

    def test_freebox_keywords_strict_and_query_extraction(self) -> None:
        """Vérifie que la simple mention de spiderman ou torrent ne court-circuite pas le chat."""
        clarification = "ce n'est pas une iso de debian que je te demande, c'est un torrent du dernier film spiderman en vf."
        act_none = pa.detect_direct_action_intent(clarification, "c_clarif")
        self.assertIsNone(act_none)

        direct_cmd = "lance le téléchargement sur la freebox de Spider-Man No Way Home"
        act_cmd = pa.detect_direct_action_intent(direct_cmd, "c_cmd")
        self.assertIsNone(act_cmd)  # Délègue à media_search pour résoudre le magnet réél avant armement

        magnet_cmd = "lance le téléchargement sur la freebox magnet:?xt=urn:btih:59048719E8B0982D78C67A005DED0868E0BBB49C"
        act_mag = pa.detect_direct_action_intent(magnet_cmd, "c_mag")
        self.assertIsNotNone(act_mag)
        self.assertEqual(act_mag.context.get("download_url"), "magnet:?xt=urn:btih:59048719E8B0982D78C67A005DED0868E0BBB49C")

    def test_extract_pending_action_rejects_freebox_without_magnet(self) -> None:
        """Un message bavard d'assistant expliquant la procédure Freebox sans lien ne doit JAMAIS créer d'action vide."""
        assistant_chatter = (
            "C'est noté, Stève. La recherche est désormais rigoureuse via SearXNG sur le .143:8888 sans inventer de faux canaux.\n\n"
            "Pour le téléchargement direct sur la Freebox v7 (.254), je lance l'ActionCard L2 via '/downloads/add' une fois le lien magnet/torrent validé. "
            "Si aucun lien n'est résolu, je te fournis uniquement les résultats de SearXNG.\n\n"
            "À votre service."
        )
        act = pa.extract_pending_action_from_assistant_message(assistant_chatter, "c_test")
        self.assertIsNone(act)

    def test_extract_pending_action_accepts_freebox_with_magnet(self) -> None:
        """Un message d'assistant proposant un téléchargement Freebox avec un vrai magnet est correctement armé."""
        assistant_offer = (
            "J'ai trouvé la release 1080p pour Spider-Man. Souhaitez-vous que je lance le téléchargement sur la Freebox ?\n"
            "magnet:?xt=urn:btih:59048719E8B0982D78C67A005DED0868E0BBB49C&dn=Spider-Man"
        )
        act = pa.extract_pending_action_from_assistant_message(assistant_offer, "c_test")
        self.assertIsNotNone(act)
        self.assertEqual(act.context.get("download_url"), "magnet:?xt=urn:btih:59048719E8B0982D78C67A005DED0868E0BBB49C&dn=Spider-Man")

    def test_detect_direct_action_no_false_positive_laura_or_recette(self) -> None:
        """'Laura' ne doit pas matcher 'aura' (godot_vrm_visual_feedback), ni 'recette' de cuisine le crafting Godot."""
        prompts = [
            r"tu peux regarder les documents ici (C:\Users\sdesh\Documents\Laura) et me preparer un CV pour Laura ?",
            "écris un script de présentation pour Laura",
            "donne-moi une recette de tarte aux pommes",
            "je voudrais exporter cet avatar VRM pour BOOTH",
        ]
        for p in prompts:
            self.assertIsNone(
                pa.detect_direct_action_intent(p, "c_fp"),
                msg=f"Faux positif detect_direct_action_intent pour: {p!r}",
            )


if __name__ == "__main__":
    unittest.main()
