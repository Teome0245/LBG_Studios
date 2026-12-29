"""Tests unitaires pour le routage Mode Turbo GPU (.10) + circuit-breaker + fallback H24."""

from __future__ import annotations

import asyncio
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

_SERVER_OVERLAY = Path(__file__).resolve().parent.parent
if str(_SERVER_OVERLAY) not in sys.path:
    sys.path.insert(0, str(_SERVER_OVERLAY))

import gladys_agent_loop as gal


def _import_local_llm_provider():
    """Importe local_llm_provider avec stubs légers pour src.http_timeouts et src.settings."""
    if "local_llm_provider" in sys.modules:
        return sys.modules["local_llm_provider"]

    fake_src = types.ModuleType("src")
    fake_timeouts = types.ModuleType("src.http_timeouts")
    fake_timeouts.httpx_timeout = lambda read=30.0: read
    fake_timeouts.httpx_timeout_stream = lambda read=30.0: read

    fake_settings = types.ModuleType("src.settings")

    class _Settings:
        ollama_base_url = "http://192.168.0.111:11434"
        httpx_agent_capabilities_read_s = 5.0
        httpx_stream_read_timeout_s = 90.0

    fake_settings.get_settings = lambda: _Settings()

    with patch.dict(
        sys.modules,
        {
            "src": fake_src,
            "src.http_timeouts": fake_timeouts,
            "src.settings": fake_settings,
        },
    ):
        import local_llm_provider as llp

    return llp


class LocalLLMTurboRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.llp = _import_local_llm_provider()

    @patch("httpx.AsyncClient.post")
    @patch("httpx.AsyncClient.get")
    @patch.dict(
        "os.environ",
        {
            "LBG_OLLAMA_TURBO_URL": "http://192.168.0.10:11434",
            "LBG_OLLAMA_TURBO_ENABLED": "1",
            "LBG_OLLAMA_TURBO_KEEP_ALIVE": "5m",
        },
    )
    def test_turbo_online_routes_to_10(self, mock_get: MagicMock, mock_post: MagicMock) -> None:
        r_tags = MagicMock(status_code=200)
        r_tags.json.return_value = {
            "models": [{"name": "huihui_ai/gemma-4-abliterated:E4b-qat"}]
        }
        mock_get.return_value = r_tags

        r_chat = MagicMock(status_code=200)
        r_chat.content = b"ok"
        r_chat.json.return_value = {"message": {"content": "Réponse rapide RTX 3060"}}
        mock_post.return_value = r_chat

        prov = self.llp.LocalLLMProvider(base_url="http://192.168.0.111:11434")
        out = asyncio.run(prov.generate("Salut", model="huihui_ai/gemma-4-abliterated:E4b-qat"))

        self.assertTrue(out.get("turbo"))
        self.assertEqual(out["ollama_host"], "http://192.168.0.10:11434")
        self.assertIn("RTX 3060", out["content"])
        # Vérifie que keep_alive court (5m) est envoyé pour libérer la VRAM de .10
        _, kwargs = mock_post.call_args
        self.assertEqual(kwargs["json"]["keep_alive"], "5m")

    @patch("httpx.AsyncClient.post")
    @patch("httpx.AsyncClient.get")
    @patch.dict(
        "os.environ",
        {
            "LBG_OLLAMA_TURBO_URL": "http://192.168.0.10:11434",
            "LBG_OLLAMA_TURBO_ENABLED": "1",
            "LBG_OLLAMA_TURBO_COOLDOWN_S": "120",
        },
    )
    def test_turbo_timeout_trips_cooldown_and_falls_back_to_111(
        self, mock_get: MagicMock, mock_post: MagicMock
    ) -> None:
        def _fake_get(url: str, *args, **kwargs):
            if "192.168.0.10" in url:
                r = MagicMock(status_code=200)
                r.json.return_value = {"models": [{"name": "huihui_ai/gemma-4-abliterated:E4b-qat"}]}
                return r
            if "192.168.0.110" in url:
                raise ConnectionError("110 ollama off")
            r = MagicMock(status_code=200)
            r.json.return_value = {"models": [{"name": "huihui_ai/gemma-4-abliterated:E4b-qat"}]}
            return r

        def _fake_post(url: str, *args, **kwargs):
            if "192.168.0.10" in url:
                raise TimeoutError("3060 occupée")
            r = MagicMock(status_code=200)
            r.content = b"ok"
            r.json.return_value = {"message": {"content": "Réponse H24 depuis .111"}}
            return r

        mock_get.side_effect = _fake_get
        mock_post.side_effect = _fake_post

        prov = self.llp.LocalLLMProvider(base_url="http://192.168.0.111:11434")
        out1 = asyncio.run(prov.generate("Salut", model="huihui_ai/gemma-4-abliterated:E4b-qat"))

        self.assertFalse(out1.get("turbo", False))
        self.assertEqual(out1["ollama_host"], "http://192.168.0.111:11434")
        self.assertEqual(out1["model_used"], "huihui_ai/gemma-4-abliterated:E4b-qat")
        self.assertIn(".111", out1["content"])
        self.assertTrue(prov._is_turbo_in_cooldown())

        # Deuxième appel : .10 est en cooldown → aucun appel à .10
        mock_post.reset_mock()
        out2 = asyncio.run(prov.generate("Encore", model="huihui_ai/gemma-4-abliterated:E4b-qat"))
        self.assertEqual(out2["ollama_host"], "http://192.168.0.111:11434")
        called_urls = [c.args[0] for c in mock_post.call_args_list]
        self.assertTrue(all("192.168.0.10" not in u for u in called_urls))

    @patch("httpx.AsyncClient.post")
    @patch("httpx.AsyncClient.get")
    @patch.dict(
        "os.environ",
        {
            "LBG_OLLAMA_TURBO_URL": "http://192.168.0.10:8085/v1",
            "LBG_OLLAMA_TURBO_ENABLED": "1",
        },
    )
    def test_turbo_openai_llama_server_routes_to_10_8085(
        self, mock_get: MagicMock, mock_post: MagicMock
    ) -> None:
        r_models = MagicMock(status_code=200)
        r_models.json.return_value = {
            "data": [{"id": "huihui_ai/gemma-4-abliterated:E4b-qat"}]
        }
        mock_get.return_value = r_models

        r_chat = MagicMock(status_code=200)
        r_chat.content = b"ok"
        r_chat.json.return_value = {
            "choices": [{"message": {"role": "assistant", "content": "Réponse CUDA llama-server :8085"}}]
        }
        mock_post.return_value = r_chat

        prov = self.llp.LocalLLMProvider(base_url="http://192.168.0.111:11434")
        out = asyncio.run(prov.generate("Salut", model="huihui_ai/gemma-4-abliterated:E4b-qat"))

        self.assertTrue(out.get("turbo"))
        self.assertEqual(out["ollama_host"], "http://192.168.0.10:8085/v1")
        self.assertIn("llama-server :8085", out["content"])
        self.assertEqual(mock_get.call_args.args[0], "http://192.168.0.10:8085/v1/models")
        self.assertEqual(mock_post.call_args.args[0], "http://192.168.0.10:8085/v1/chat/completions")


class GladysDevAgentTurboTests(unittest.TestCase):
    def setUp(self) -> None:
        gal._TURBO_COOLDOWN_UNTIL = 0.0

    @patch("httpx.AsyncClient.post")
    @patch("httpx.AsyncClient.get")
    @patch.dict(
        "os.environ",
        {
            "LBG_GLADYS_TURBO_URL": "http://192.168.0.10:11434/v1",
            "LBG_GLADYS_TURBO_ENABLED": "1",
        },
        clear=False,
    )
    def test_gladys_skips_turbo_when_no_coder_model_present(
        self, mock_get: MagicMock, mock_post: MagicMock
    ) -> None:
        # .10 ne possède pas de modèle coder → bascule silencieuse sur .110:8085
        r_models = MagicMock(status_code=200)
        r_models.json.return_value = {
            "data": [
                {"id": "prime-npc:custom"},
                {"id": "huihui_ai/gemma-4-abliterated:E4b-qat"},
            ]
        }
        mock_get.return_value = r_models

        r_chat = MagicMock(status_code=200)
        r_chat.json.return_value = {
            "choices": [{"message": {"role": "assistant", "content": "OK depuis .110", "tool_calls": []}}]
        }
        mock_post.return_value = r_chat

        out = asyncio.run(gal.run_gladys_dev_agent("Analyse ce script."))
        self.assertTrue(out["ok"])
        self.assertFalse(out["turbo"])
        self.assertEqual(out["provider"], "llama_server_local")
        self.assertIn("192.168.0.110:8085", mock_post.call_args.args[0])

    @patch("httpx.AsyncClient.post")
    @patch("httpx.AsyncClient.get")
    @patch.dict(
        "os.environ",
        {
            "LBG_GLADYS_TURBO_URL": "http://192.168.0.10:11434/v1",
            "LBG_GLADYS_TURBO_ENABLED": "1",
        },
        clear=False,
    )
    def test_gladys_uses_turbo_coder_and_falls_back_on_error(
        self, mock_get: MagicMock, mock_post: MagicMock
    ) -> None:
        r_models = MagicMock(status_code=200)
        r_models.json.return_value = {
            "data": [{"id": "qwen2.5-coder:14b"}]
        }
        mock_get.return_value = r_models

        # 1er appel (.10) plante en timeout → retry immédiat sur .110:8085
        def _post_side_effect(url: str, *args, **kwargs):
            if "192.168.0.10" in url:
                raise TimeoutError("3060 busy")
            r = MagicMock(status_code=200)
            r.json.return_value = {
                "choices": [{"message": {"role": "assistant", "content": "Sauvé par .110", "tool_calls": []}}]
            }
            return r

        mock_post.side_effect = _post_side_effect

        out = asyncio.run(gal.run_gladys_dev_agent("Vérifie le code."))
        self.assertTrue(out["ok"])
        self.assertFalse(out["turbo"])
        self.assertEqual(out["provider"], "llama_server_local")
        self.assertIn("Sauvé par .110", out["content"])
        self.assertGreater(gal._TURBO_COOLDOWN_UNTIL, 0.0)

    @patch("httpx.AsyncClient.post")
    @patch("httpx.AsyncClient.get")
    @patch.dict(
        "os.environ",
        {
            "LBG_GLADYS_TURBO_URL": "http://192.168.0.10:8080/v1",
            "LBG_GLADYS_TURBO_MODEL": "qwen4-35b-a3b-ud-iq3_xxs",
            "LBG_GLADYS_TURBO_API_KEY": "sk-test-strata",
            "LBG_GLADYS_TURBO_ENABLED": "1",
        },
        clear=False,
    )
    def test_gladys_sends_bearer_auth_to_strata_turbo(
        self, mock_get: MagicMock, mock_post: MagicMock
    ) -> None:
        r_models = MagicMock(status_code=200)
        r_models.json.return_value = {
            "data": [{"id": "qwen4-35b-a3b-ud-iq3_xxs"}]
        }
        mock_get.return_value = r_models

        r_chat = MagicMock(status_code=200)
        r_chat.json.return_value = {
            "choices": [{"message": {"role": "assistant", "content": "OK Strata", "tool_calls": []}}]
        }
        mock_post.return_value = r_chat

        out = asyncio.run(gal.run_gladys_dev_agent("Statut rapide."))
        self.assertTrue(out["ok"])
        self.assertTrue(out["turbo"])
        self.assertEqual(out["provider"], "turbo_gpu_10")
        self.assertEqual(out["model_used"], "qwen4-35b-a3b-ud-iq3_xxs")
        self.assertEqual(mock_get.call_args.args[0], "http://192.168.0.10:8080/v1/models")
        self.assertEqual(
            mock_get.call_args.kwargs.get("headers"),
            {"Authorization": "Bearer sk-test-strata"},
        )
        self.assertEqual(
            mock_post.call_args.args[0],
            "http://192.168.0.10:8080/v1/chat/completions",
        )
        self.assertEqual(
            mock_post.call_args.kwargs.get("headers"),
            {"Authorization": "Bearer sk-test-strata"},
        )

    @patch("httpx.AsyncClient.get")
    @patch.dict(
        "os.environ",
        {
            "LBG_GLADYS_TURBO_URL": "http://192.168.0.10:8085/v1,http://192.168.0.10:8080/v1",
            "LBG_GLADYS_TURBO_MODEL": "qwen4-35b-a3b-ud-iq3_xxs",
            "LBG_GLADYS_TURBO_ENABLED": "1",
        },
        clear=False,
    )
    def test_gladys_multi_url_priority_8085_then_8080_then_cooldown(
        self, mock_get: MagicMock
    ) -> None:
        # Cas 1 : :8085 répond (via alias llama-server) -> choisi en priorité sans sonder :8080
        r_8085 = MagicMock(status_code=200)
        r_8085.json.return_value = {
            "data": [{"id": "qwen4-35b-a3b", "aliases": ["qwen4-35b-a3b", "qwen4-35b-a3b-ud-iq3_xxs"]}]
        }
        mock_get.return_value = r_8085
        res1 = asyncio.run(gal._resolve_gladys_turbo())
        self.assertEqual(res1, ("http://192.168.0.10:8085/v1", "qwen4-35b-a3b-ud-iq3_xxs"))
        self.assertEqual(mock_get.call_count, 1)

        # Cas 2 : :8085 down -> fallback propre sur :8080 sans cooldown
        mock_get.reset_mock()

        def _get_fallback(url: str, *args, **kwargs):
            if ":8085/" in url:
                raise ConnectionError("8085 off")
            r = MagicMock(status_code=200)
            r.json.return_value = {"data": [{"id": "qwen4-35b-a3b-ud-iq3_xxs"}]}
            return r

        mock_get.side_effect = _get_fallback
        res2 = asyncio.run(gal._resolve_gladys_turbo())
        self.assertEqual(res2, ("http://192.168.0.10:8080/v1", "qwen4-35b-a3b-ud-iq3_xxs"))
        self.assertEqual(gal._TURBO_COOLDOWN_UNTIL, 0.0)

        # Cas 3 : :8085 et :8080 down -> cooldown déclenché
        mock_get.side_effect = ConnectionError("all off")
        res3 = asyncio.run(gal._resolve_gladys_turbo())
        self.assertIsNone(res3)
        self.assertGreater(gal._TURBO_COOLDOWN_UNTIL, 0.0)

    @patch("httpx.AsyncClient.get")
    @patch.dict(
        "os.environ",
        {
            "LBG_GLADYS_TURBO_URL": "http://192.168.0.10:8085/v1,http://192.168.0.10:8080/v1",
            "LBG_GLADYS_TURBO_MODEL": "cascade-3-30b-a3b,qwen4-35b-a3b-ud-iq3_xxs",
            "LBG_GLADYS_TURBO_ENABLED": "1",
        },
        clear=False,
    )
    def test_gladys_multi_model_priority_cascade3_then_qwen4_fallback(
        self, mock_get: MagicMock
    ) -> None:
        # Cas 1 : :8085 sert cascade-3-30b-a3b -> sélectionné en priorité
        r_8085 = MagicMock(status_code=200)
        r_8085.json.return_value = {
            "data": [{"id": "cascade3", "aliases": ["cascade-3-30b-a3b"]}]
        }
        mock_get.return_value = r_8085
        res1 = asyncio.run(gal._resolve_gladys_turbo())
        self.assertEqual(res1, ("http://192.168.0.10:8085/v1", "cascade-3-30b-a3b"))

        # Cas 2 : :8085 down -> fallback :8080 sert qwen4-35b-a3b-ud-iq3_xxs
        def _get_fallback(url: str, *args, **kwargs):
            if ":8085/" in url:
                raise ConnectionError("8085 off")
            r = MagicMock(status_code=200)
            r.json.return_value = {"data": [{"id": "qwen4-35b-a3b-ud-iq3_xxs"}]}
            return r

        mock_get.side_effect = _get_fallback
        res2 = asyncio.run(gal._resolve_gladys_turbo())
        self.assertEqual(res2, ("http://192.168.0.10:8080/v1", "qwen4-35b-a3b-ud-iq3_xxs"))

    def test_should_enable_turbo_thinking_cascade3_vs_qwen4(self) -> None:
        self.assertTrue(gal._should_enable_turbo_thinking("cascade-3-30b-a3b", False))
        self.assertTrue(gal._should_enable_turbo_thinking("Nemotron-Labs-Cascade-3-30B-A3B", False))
        self.assertFalse(gal._should_enable_turbo_thinking("qwen4-35b-a3b-ud-iq3_xxs", False))
        self.assertTrue(gal._should_enable_turbo_thinking("qwen4-35b-a3b-ud-iq3_xxs", True))


if __name__ == "__main__":
    unittest.main()
