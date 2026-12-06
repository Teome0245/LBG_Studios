"""Tests unitaires pour les 4 chantiers d'efficacité (A + B + C + D)."""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
if str(_SERVER_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_SERVER_OVERLAY))

import command_batch_dispatch as cbd
import gladys_agent_loop as gal
import multi_block_dispatch as mbd
import ollama_audit as oa
import router_prompts as rp


class BrainUpgradeABCDTests(unittest.TestCase):
    def test_chantier_a_contextual_ops_blocks(self) -> None:
        # Question neutre -> zéro bloc infra parasite (NAS, vzdump, AdGuard, etc.)
        self.assertEqual(rp.select_relevant_ops_blocks("Bonjour, qui es-tu et comment peux-tu m'aider ?"), "")
        self.assertNotIn("vzdump", rp.lab_ops_system_prompt())
        self.assertNotIn("312 fichiers", rp.lab_ops_system_prompt())

        # Question NAS/Proxmox -> fiche NAS injectée à la demande
        nas_block = rp.select_relevant_ops_blocks("Le NAS .51 est offline, que faire pour Proxmox ?")
        self.assertIn("vzdump", nas_block)
        self.assertIn("nas-lun-backup", nas_block)

        # Question DNS/AdGuard -> fiche réseau injectée à la demande
        dns_block = rp.select_relevant_ops_blocks("Peux-tu débloquer un domaine sur AdGuard ?")
        self.assertIn("gladys_adguard_manager", dns_block)

        # Question ComfyUI/VRM -> fiche Studio injectée à la demande
        studio_block = rp.select_relevant_ops_blocks("Lance un rendu Wan 2.2 sur ComfyUI")
        self.assertIn("ComfyUI", studio_block)

    def test_chantier_a_ollama_audit_supports_llama_server_8085(self) -> None:
        r_ok = MagicMock(status_code=200)
        r_ok.raise_for_status = MagicMock()
        r_ok.json.return_value = {
            "models": [{"name": "huihui_ai/qwen3-coder-abliterated:30b"}]
        }

        async def _fake_get(_self, url: str, **kwargs):
            self.assertTrue(url.endswith("/v1/models"), url)
            return r_ok

        with patch("httpx.AsyncClient.get", new=_fake_get):
            out = asyncio.run(
                oa.fetch_ollama_host("http://192.168.0.110:8085", tier="heavy", read_timeout_s=5.0)
            )
        self.assertTrue(out["ok"])
        self.assertIn("huihui_ai/qwen3-coder-abliterated:30b", out["names"])

    def test_chantier_b_no_explosion_on_pasted_conversations(self) -> None:
        # Collage d'une conversation multi-lignes (façon Mode Épuré.txt) -> JAMAIS un command_batch
        transcript = "\n".join(
            [
                "Bonjour",
                "Bonjour ! Comment puis-je vous aider ?",
                "Peux-tu me dire qui tu es ?",
                "Je suis Qwen, un modèle de langage.",
                "Connais-tu Gladys ?",
                "Voici une description complète de Gladys :",
                "1. Outil rigoureux et opérationnel pour tout l'écosystème LBG Studios, avec de nombreux détails techniques et explications longues sur l'architecture.",
                "2. Gestion de la mémoire et des flux de travail complexes sur plusieurs machines du réseau local sans aucune ambiguïté ni invention.",
                "3. Intégration de l'infrastructure Proxmox, NAS, Freebox et ComfyUI avec validation humaine obligatoire.",
                "4. Réflexion sur les capacités d'orchestration et la continuité de session entre les différents outils.",
            ]
        )
        self.assertFalse(cbd.is_command_batch(transcript))
        self.assertFalse(mbd.is_numbered_multi_block(transcript))

        # 2 lignes de chat libres -> JAMAIS un command_batch
        self.assertFalse(cbd.is_command_batch("Salut Lia\nTu peux résumer ce texte ?"))

        # 2 vraies commandes explicites -> OK command_batch
        real_batch = "team: status orchestrateur\ndiagnostic complet LAN"
        self.assertTrue(cbd.is_command_batch(real_batch))

        # 2 blocs courts numérotés avec team: -> OK multi_block
        real_multi = "1) team: état du campus\n2) donne un résumé court"
        self.assertTrue(mbd.is_numbered_multi_block(real_multi))

    def test_chantier_d_dynamic_tool_groups(self) -> None:
        t_win = gal.select_tools_for_prompt(r"Lis le fichier C:\Users\sdesh\Documents\notes.docx")
        self.assertIn("pc_read_document", t_win)
        self.assertLessEqual(len(t_win), 6)

        t_agy = gal.select_tools_for_prompt("Vérifie les sessions Antigravity récentes et le handoff")
        self.assertIn("antigravity_list_sessions", t_agy)
        self.assertIn("antigravity_read_transcript", t_agy)
        self.assertLessEqual(len(t_agy), 8)

        t_3d = gal.select_tools_for_prompt("Génère un avatar VRM CC0 dans Blender")
        self.assertIn("create_vrm_avatar_blender", t_3d)
        self.assertLessEqual(len(t_3d), 12)

        t_dev = gal.select_tools_for_prompt("Corrige le bug dans route_turn.py et lance pytest")
        self.assertIn("read_file", t_dev)
        self.assertIn("edit_file", t_dev)
        self.assertIn("run_command", t_dev)
        self.assertLessEqual(len(t_dev), 12)
        self.assertNotIn("create_vrm_avatar_blender", t_dev)

    def test_monitoring_llm_cache_and_bounded_sql(self) -> None:
        import asyncio
        import types
        from unittest.mock import AsyncMock

        # Stubs légers pour importer monitoring_llm hors conteneur CT .100
        src_mod = sys.modules.setdefault("src", types.ModuleType("src"))
        if "src.http_timeouts" not in sys.modules:
            ht = types.ModuleType("src.http_timeouts")
            ht.httpx_timeout = lambda **kw: 5.0
            sys.modules["src.http_timeouts"] = ht
            setattr(src_mod, "http_timeouts", ht)
        if "src.observability" not in sys.modules:
            obs = types.ModuleType("src.observability")
            obs.ExceptionThrottler = lambda **kw: object()
            obs.log_exception_throttled = lambda *a, **kw: None
            sys.modules["src.observability"] = obs
            setattr(src_mod, "observability", obs)
        if "src.settings" not in sys.modules:
            st = types.ModuleType("src.settings")
            st.get_settings = lambda: types.SimpleNamespace(httpx_probe_read_s=5.0)
            sys.modules["src.settings"] = st
            setattr(src_mod, "settings", st)

        import monitoring_llm as mllm

        svc = mllm.LLMMonitoringService(interval_seconds=30, cache_ttl_seconds=30.0)
        fake_conn = types.SimpleNamespace(
            execute=AsyncMock(),
            fetch=AsyncMock(return_value=[]),
            close=AsyncMock(),
        )
        svc._connect = AsyncMock(return_value=fake_conn)

        # 1) record() alimente le cache -> get_latest() répond sans toucher Postgres
        asyncio.run(svc.record(mllm.LLMCheck(provider="ollama_heavy", status="up", latency_ms=12.5)))
        latest = asyncio.run(svc.get_latest())
        self.assertEqual(latest["ollama_heavy"]["status"], "up")
        fake_conn.fetch.assert_not_called()

        # 2) force_refresh=True utilise la requête bornée par PK (ORDER BY id DESC LIMIT 200)
        asyncio.run(svc.get_latest(force_refresh=True))
        fake_conn.fetch.assert_called_once()
        sql_used = fake_conn.fetch.call_args.args[0]
        self.assertIn("ORDER BY id DESC", sql_used)
        self.assertIn("LIMIT 200", sql_used)

        # 3) prune_old() supprime par lots selon la rétention 10 jours et parse le tag DELETE N
        fake_conn.execute = AsyncMock(return_value="DELETE 1234")
        deleted = asyncio.run(svc.prune_old(retention_days=10, batch_limit=50000))
        self.assertEqual(deleted, 1234)
        prune_sql, days_arg, limit_arg = fake_conn.execute.call_args.args
        self.assertIn("DELETE FROM llm_monitor_checks", prune_sql)
        self.assertEqual(days_arg, 10)
        self.assertEqual(limit_arg, 50000)

        # 4) retention_days=0 désactive la purge
        fake_conn.execute.reset_mock()
        self.assertEqual(asyncio.run(svc.prune_old(retention_days=0)), 0)
        fake_conn.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
